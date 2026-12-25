package com.adhd.shell

import android.annotation.SuppressLint
import android.content.Intent
import android.graphics.Color
import android.graphics.PorterDuff
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Message
import android.util.Log
import android.view.View
import android.webkit.CookieManager
import android.webkit.JsResult
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.lifecycle.lifecycleScope
import com.adhd.shell.bridge.WebAppInterface
import com.adhd.shell.overlay.OverlayService
import com.adhd.shell.permission.PermissionGuideActivity
import com.adhd.shell.reminder.AlarmReceiver
import com.adhd.shell.reminder.ReminderEngine
import com.adhd.shell.reminder.ReminderSurface
import com.adhd.shell.sync.FocusSessionSync
import com.adhd.shell.sync.WsClient
import com.adhd.shell.util.Prefs
import com.adhd.shell.util.RestSites
import com.adhd.shell.util.ServerAddress
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject

/**
 * 原生薄壳：只加载 H5 界面（/app），并把原生能力（悬浮窗/强提醒/计时）经 JS Bridge 暴露给 H5。
 * 系统级的事（悬浮窗、亮屏、后台计时、长连接）留在这里；可见交互都随服务端 H5 更新。
 */
class MainActivity : AppCompatActivity() {
    companion object {
        const val EXTRA_GOTO = "goto"
        const val EXTRA_GOTO_TODO = "todo"
        const val EXTRA_SESSION = "session_kind"
        /** Debug only: am start … --es open_url https://example.com */
        const val EXTRA_OPEN_URL = "open_url"
        private const val TAG = "MainActivity"
        private val APP_PAGES = setOf("todo", "pomodoro", "rest", "history", "milestone")
    }

    private lateinit var webView: WebView
    private lateinit var progress: ProgressBar
    private lateinit var externalBar: View
    private lateinit var externalHost: TextView
    private lateinit var pageBack: View
    private lateinit var externalStar: TextView
    private lateinit var externalNav: LinearLayout
    private val savedPageUrls = mutableSetOf<String>()
    private lateinit var serverSetup: View
    private lateinit var serverHost: EditText
    private lateinit var serverPort: EditText
    private lateinit var serverError: TextView
    private lateinit var serverConnect: Button
    private var clearHistoryOnAppReturn = false
    private var pendingPage: String? = null
    private var pendingSession: String? = null
    private lateinit var shellReminder: View
    private lateinit var shellReminderBody: TextView
    private lateinit var shellReminderIco: TextView
    private lateinit var shellReminderDismiss: Button
    private lateinit var shellReminderGoto: Button
    /** reminder = 普通待办提醒；session-rest = 休息到点（外链上不切页）。 */
    private var shellOverlayMode: String = "reminder"
    private var shellReminderId: String = ""

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        webView = findViewById(R.id.webview)
        progress = findViewById(R.id.progress)
        externalBar = findViewById(R.id.external_bar)
        externalHost = findViewById(R.id.external_host)
        pageBack = findViewById(R.id.external_page_back)
        pageBack.setOnClickListener { goBackOnePage() }
        externalStar = findViewById(R.id.external_star)
        externalStar.setOnClickListener { toggleSavedPage() }
        findViewById<View>(R.id.external_back).setOnClickListener { returnToApp(null) }
        externalNav = findViewById(R.id.external_nav)
        serverSetup = findViewById(R.id.server_setup)
        serverHost = findViewById(R.id.server_host)
        serverPort = findViewById(R.id.server_port)
        serverError = findViewById(R.id.server_error)
        serverConnect = findViewById(R.id.server_connect)
        serverConnect.setOnClickListener { connectServer() }
        serverPort.setOnEditorActionListener { _, _, _ ->
            connectServer()
            true
        }
        shellReminder = findViewById(R.id.shell_reminder)
        shellReminderBody = findViewById(R.id.shell_reminder_body)
        shellReminderIco = findViewById(R.id.shell_reminder_ico)
        shellReminderDismiss = findViewById(R.id.shell_reminder_dismiss)
        shellReminderGoto = findViewById(R.id.shell_reminder_goto)
        shellReminderDismiss.setOnClickListener { onShellOverlayDismiss() }
        shellReminderGoto.setOnClickListener { onShellOverlayGoto() }
        for (i in 0 until externalNav.childCount) {
            val item = externalNav.getChildAt(i)
            item.setOnClickListener {
                val page = item.tag as? String
                if (page in APP_PAGES) returnToApp(page)
            }
        }
        val root = findViewById<View>(R.id.root)
        ViewCompat.setOnApplyWindowInsetsListener(root) { v, insets ->
            val top = insets.getInsets(WindowInsetsCompat.Type.statusBars()).top
            val bottom = insets.getInsets(WindowInsetsCompat.Type.navigationBars()).bottom
            v.setPadding(v.paddingLeft, top, v.paddingRight, v.paddingBottom)
            val pad = (8 * resources.displayMetrics.density).toInt()
            externalNav.setPadding(0, pad, 0, bottom + pad)
            insets
        }
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                if (serverSetup.visibility == View.VISIBLE) {
                    if (baseUrl().isNotBlank() && !webView.url.isNullOrBlank()) {
                        serverSetup.visibility = View.GONE
                        return
                    }
                    isEnabled = false
                    onBackPressedDispatcher.onBackPressed()
                    isEnabled = true
                    return
                }
                if (::shellReminder.isInitialized && shellReminder.visibility == View.VISIBLE) {
                    // 休息到点：返回键等同「延迟休息」，继续留在当前网页。
                    if (shellOverlayMode == "session-rest") onShellOverlayDismiss()
                    else shellReminder.visibility = View.GONE
                    return
                }
                if (isExternalPage()) {
                    if (canGoBackToPage()) goBackOnePage() else returnToApp(null)
                    return
                }
                // 外链留在历史里，只等「延迟休息」回去。系统返回不把人送回网页。
                if (canGoBackToPage()) return
                if (webView.canGoBack()) {
                    webView.goBack()
                    return
                }
                isEnabled = false
                onBackPressedDispatcher.onBackPressed()
                isEnabled = true
            }
        })
        configureWebView()
        ReminderEngine.setInAppDelivery { req ->
            runOnUiThread { deliverInAppReminder(req) }
        }
        ReminderEngine.setNudgeDelivery { text ->
            runOnUiThread { showShellNudge(text) }
        }
        ReminderEngine.setReminderPresentedListener { id ->
            runOnUiThread { hideH5Reminder(id) }
        }
        startContent()
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun configureWebView() {
        val s = webView.settings
        if (BuildConfig.DEBUG) WebView.setWebContentsDebuggingEnabled(true)
        s.javaScriptEnabled = true
        s.domStorageEnabled = true
        s.databaseEnabled = true
        s.cacheMode = WebSettings.LOAD_DEFAULT   // H5 常换常新，走默认缓存策略
        s.mediaPlaybackRequiresUserGesture = false
        s.mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW
        s.userAgentString = s.userAgentString + " ADHD-Shell/0.1"
        // target=_blank 的休息区外链走 onCreateWindow，仍拉回当前 WebView
        s.setSupportMultipleWindows(true)
        s.javaScriptCanOpenWindowsAutomatically = true

        CookieManager.getInstance().setAcceptCookie(true)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
            CookieManager.getInstance().setAcceptThirdPartyCookies(webView, true)
        }

        webView.addJavascriptInterface(WebAppInterface(this), "Android")
        webView.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                val uri = request.url ?: return false
                // 非网页协议不在壳里打开
                if (uri.scheme != "http" && uri.scheme != "https") return true
                // 休息区外链留在当前 WebView。交给系统浏览器时，模拟器上的 Chrome
                // 首次启动会进入 Google 登录，返回键回不到本应用。
                updateExternalBar(uri.toString())
                return false
            }
            override fun onPageStarted(view: WebView?, url: String?, favicon: android.graphics.Bitmap?) {
                updateExternalBar(url)
            }
            override fun onPageFinished(view: WebView?, url: String?) {
                syncAuthFromCookie()
                updateExternalBar(url)
                if (!isExternalUrl(url)) {
                    if (clearHistoryOnAppReturn) {
                        webView.clearHistory()
                        clearHistoryOnAppReturn = false
                        Prefs.setRestHistoryHeld(this@MainActivity, false)
                    }
                    openPendingPage()
                    FocusSessionSync.flushAsync(this@MainActivity)
                    deliverLocalRestAcks()
                    deliverSessionBridge()
                    deliverPendingSession()
                }
            }
            override fun doUpdateVisitedHistory(view: WebView?, url: String?, isReload: Boolean) {
                // 站内 pushState 不会走 onPageFinished，返回按钮要跟着历史记录更新。
                updateExternalBar(url ?: view?.url)
            }
            override fun onReceivedError(
                view: WebView,
                request: WebResourceRequest,
                error: WebResourceError,
            ) {
                if (!request.isForMainFrame) return
                val failed = request.url?.toString().orEmpty()
                val base = baseUrl()
                if (base.isBlank() || !failed.startsWith(base)) return
                showServerSetup(base, getString(R.string.server_unreachable))
            }
        }
        webView.webChromeClient = object : WebChromeClient() {
            override fun onProgressChanged(view: WebView?, newProgress: Int) {
                progress.visibility = if (newProgress >= 100) View.GONE else View.VISIBLE
                progress.progress = newProgress
            }
            override fun onJsAlert(view: WebView?, url: String?, message: String?, result: JsResult?): Boolean {
                result?.confirm(); return true
            }
            override fun onCreateWindow(
                view: WebView, isDialog: Boolean, isUserGesture: Boolean, resultMsg: Message
            ): Boolean {
                val popup = WebView(view.context)
                popup.webViewClient = object : WebViewClient() {
                    override fun shouldOverrideUrlLoading(v: WebView, request: WebResourceRequest): Boolean {
                        val target = request.url?.toString() ?: return true
                        view.loadUrl(target)
                        updateExternalBar(target)
                        return true
                    }
                }
                val transport = resultMsg.obj as WebView.WebViewTransport
                transport.webView = popup
                resultMsg.sendToTarget()
                return true
            }
        }
    }

    /** 模拟器调试包自带宿主机地址。真机安装包要等用户填上云服务器。 */
    private fun startContent() {
        val saved = Prefs.savedServer(this)
        if (!saved.isNullOrBlank() || BuildConfig.SERVER_BASE_URL.isNotBlank()) {
            loadApp()
        } else {
            showServerSetup("", null)
        }
    }

    private fun showServerSetup(prefill: String, error: String?) {
        serverSetup.visibility = View.VISIBLE
        refreshInAppReminderGate()
        if (serverHost.text.isNullOrBlank() && prefill.isNotBlank()) {
            fillServerFields(prefill)
        } else if (serverPort.text.isNullOrBlank()) {
            serverPort.setText(getString(R.string.server_port_default))
        }
        if (error.isNullOrBlank()) {
            serverError.text = ""
            serverError.visibility = View.GONE
        } else {
            serverError.text = error
            serverError.visibility = View.VISIBLE
        }
    }

    private fun fillServerFields(raw: String) {
        val fields = ServerAddress.fieldsFromSaved(raw)
        serverHost.setText(fields.host)
        serverHost.setSelection(serverHost.text?.length ?: 0)
        serverPort.setText(fields.port)
    }

    private fun connectServer() {
        val hostRaw = serverHost.text?.toString().orEmpty()
        val portRaw = serverPort.text?.toString().orEmpty()
        val normalized = ServerAddress.normalize(hostRaw, portRaw)
        if (normalized == null) {
            showServerSetup(
                "",
                if (hostRaw.isBlank()) "请填写域名或 IP" else "请检查地址和端口。端口应是 1 到 65535。",
            )
            return
        }
        fillServerFields(normalized)
        serverConnect.isEnabled = false
        serverConnect.text = getString(R.string.server_connecting)
        lifecycleScope.launch {
            val message = withContext(Dispatchers.IO) { ServerAddress.probe(normalized) }
            serverConnect.isEnabled = true
            serverConnect.text = getString(R.string.server_connect)
            if (message == null) {
                Prefs.setServer(this@MainActivity, normalized)
                loadApp()
            } else {
                showServerSetup(normalized, message)
            }
        }
    }

    private fun baseUrl(): String {
        val saved = Prefs.savedServer(this)
        if (!saved.isNullOrBlank()) return saved
        return BuildConfig.SERVER_BASE_URL.trimEnd('/')
    }

    fun loadApp() {
        val base = baseUrl()
        if (base.isBlank()) {
            showServerSetup("", "请先填写服务器地址")
            return
        }
        serverSetup.visibility = View.GONE
        refreshInAppReminderGate()
        // 查询串用来避开 WebView 里缓存的旧首页，页面本身仍是 /app。
        webView.loadUrl(base + "/app?shell=6")
    }

    private fun appHost(): String? = Uri.parse(baseUrl()).host

    private fun isExternalUrl(url: String?): Boolean {
        if (url.isNullOrBlank()) return false
        val uri = Uri.parse(url)
        if (uri.scheme != "http" && uri.scheme != "https") return false
        return uri.host != null && uri.host != appHost()
    }

    private fun isExternalPage(): Boolean = isExternalUrl(webView.url)

    /** 上一条历史是网页时才能退回；上一条是应用本身时只保留「返回应用」。 */
    private fun canGoBackToPage(): Boolean {
        val list = webView.copyBackForwardList()
        val index = list.currentIndex
        if (index <= 0) return false
        return isExternalUrl(list.getItemAtIndex(index - 1)?.url)
    }

    private fun goBackOnePage() {
        if (!canGoBackToPage()) return
        webView.goBack()
    }

    private fun updateExternalBar(url: String?) {
        val external = isExternalUrl(url)
        val opening = external && externalBar.visibility != View.VISIBLE
        externalBar.visibility = if (external) View.VISIBLE else View.GONE
        externalNav.visibility = if (external) View.VISIBLE else View.GONE
        pageBack.visibility = if (external && canGoBackToPage()) View.VISIBLE else View.GONE
        if (external) {
            externalHost.text = Uri.parse(url).host.orEmpty()
            styleExternalNav("rest")
            paintStar(url)
            if (opening) refreshSavedPages()
            if (Prefs.isRestSessionActive(this) && !url.isNullOrBlank()) {
                Prefs.setRestReturnUrl(this, url)
            }
        }
        refreshInAppReminderGate()
    }

    /** 站内页 → IN_APP；休息区外链 → EXTERNAL；其余由 onPause/onStop 标成 BACKGROUND。 */
    private fun refreshInAppReminderGate() {
        if (!::webView.isInitialized) {
            ReminderEngine.setSurface(ReminderSurface.BACKGROUND)
            return
        }
        if (serverSetup.visibility == View.VISIBLE) {
            ReminderEngine.setSurface(ReminderSurface.BACKGROUND)
            return
        }
        ReminderEngine.setSurface(
            if (isExternalPage()) ReminderSurface.EXTERNAL else ReminderSurface.IN_APP,
        )
    }

    private fun deliverInAppReminder(req: com.adhd.shell.reminder.ReminderRequest) {
        if (!::webView.isInitialized) return
        val msg = req.body.ifBlank { req.title }.ifBlank { "该看看待办啦" }
        // 外链页：盖在网页上弹壳内卡，不整页切到待办；忽略后继续看网页。
        if (isExternalPage()) {
            showShellReminder(req.id, msg)
            return
        }
        val payload = JSONObject.quote(msg)
        val idArg = JSONObject.quote(req.id)
        webView.evaluateJavascript(
            "if(window.__adhdShowReminder) window.__adhdShowReminder($payload, $idArg)",
            null,
        )
    }

    private fun hideH5Reminder(id: String) {
        if (!::webView.isInitialized) return
        val idArg = JSONObject.quote(id)
        webView.evaluateJavascript(
            "if(window.__adhdNativeReminderHandled) window.__adhdNativeReminderHandled($idArg)",
            null,
        )
    }

    private fun showShellReminder(id: String, text: String) {
        if (!::shellReminder.isInitialized) return
        shellOverlayMode = "reminder"
        shellReminderId = id
        Prefs.setActiveReminderId(this, id)
        shellReminderIco.text = "⏰"
        shellReminderBody.text = text
        shellReminderDismiss.text = getString(R.string.shell_reminder_dismiss)
        shellReminderGoto.text = getString(R.string.shell_reminder_goto)
        shellReminder.visibility = View.VISIBLE
    }

    private fun acknowledgeReminderFromShell() {
        val id = shellReminderId.ifBlank { Prefs.activeReminderId(this) }
        if (id.isNotBlank()) ReminderEngine.dismissReminder(this, id)
        shellReminderId = ""
        hideH5Reminder(id)
    }

    private fun acknowledgeNudgeFromShell() {
        val id = Prefs.activeNudgeId(this)
        ReminderEngine.dismissNudge(this)
        if (id.isNotBlank() && ::webView.isInitialized) {
            webView.evaluateJavascript(
                "if(window.__adhdAckNudge) window.__adhdAckNudge(${JSONObject.quote(id)})",
                null,
            )
        }
    }

    /** AI 召回：盖在当前页（含休息区外链）上；再歇一会留页，去电脑才回站内。 */
    private fun showShellNudge(text: String) {
        if (!::shellReminder.isInitialized) return
        shellOverlayMode = "nudge"
        shellReminderIco.text = "💻"
        shellReminderBody.text = text.ifBlank { "回到电脑上看看" }
        shellReminderDismiss.text = getString(R.string.shell_nudge_dismiss)
        shellReminderGoto.text = getString(R.string.shell_nudge_goto)
        shellReminder.visibility = View.VISIBLE
    }

    /** 休息到点且仍在外链：盖在当前网页上，不切回 /app。 */
    private fun showShellRestDone() {
        if (!::shellReminder.isInitialized) return
        shellOverlayMode = "session-rest"
        shellReminderIco.text = "☕"
        shellReminderBody.text = getString(R.string.shell_session_rest_body)
        shellReminderDismiss.text = getString(R.string.shell_session_rest_dismiss)
        shellReminderGoto.text = getString(R.string.shell_session_rest_goto)
        shellReminder.visibility = View.VISIBLE
    }

    private fun onShellOverlayDismiss() {
        if (!::shellReminder.isInitialized) return
        shellReminder.visibility = View.GONE
        when (shellOverlayMode) {
            "session-rest" -> {
                // 延迟休息：重开一段计时，网页不动。
                extendRestOnExternal()
            }
            "nudge" -> {
                // 用户确认后立刻 ack，同一条强制通知不再补弹。
                acknowledgeNudgeFromShell()
            }
            "reminder" -> acknowledgeReminderFromShell()
        }
        shellOverlayMode = "reminder"
    }

    private fun onShellOverlayGoto() {
        if (!::shellReminder.isInitialized) return
        shellReminder.visibility = View.GONE
        val mode = shellOverlayMode
        shellOverlayMode = "reminder"
        if (mode == "session-rest") {
            // 返回工作：这时才离开当前网页；远程已在到点时由壳上报，H5 只清本地。
            val minutes = Prefs.getRestLastMinutes(this)
            Prefs.setRestSessionActive(this, false)
            Prefs.setRestReturnUrl(this, null)
            Prefs.setRestHistoryHeld(this, false)
            FocusSessionSync.flushAsync(this)
            Prefs.setSessionBridge(
                this,
                JSONObject()
                    .put("action", "finish_silent")
                    .put("kind", "rest")
                    .put("minutes", minutes)
                    .put("skipRemote", true)
                    .put("skipLocal", true)
                    .toString(),
            )
            returnToApp("pomodoro")
            return
        }
        if (mode == "nudge") {
            acknowledgeNudgeFromShell()
            Prefs.setRestReturnUrl(this, null)
            Prefs.setRestHistoryHeld(this, false)
            returnToApp("pomodoro")
            return
        }
        if (mode == "reminder") acknowledgeReminderFromShell()
        Prefs.setRestReturnUrl(this, null)
        Prefs.setRestHistoryHeld(this, false)
        returnToApp("todo")
    }

    private fun extendRestOnExternal() {
        // 上一段已在到点时入队上报；这里只开下一段。
        val minutes = Prefs.getRestLastMinutes(this)
        val now = System.currentTimeMillis()
        val ends = now + minutes * 60_000L
        Prefs.setRestSessionActive(this, true)
        Prefs.setFocusUntil(this, 0L)
        Prefs.setRestStartedAt(this, now)
        Prefs.setRestRemoteLogged(this, false)
        AlarmReceiver.cancel(this, "session:rest")
        AlarmReceiver.schedule(
            this,
            id = "session:rest",
            title = "休息时间到了",
            body = "可以再歇一会，或回到工作",
            taskId = null,
            triggerAtMs = ends,
        )
        FocusSessionSync.flushAsync(this)
        OverlayService.refreshState(this)
        Prefs.setSessionBridge(
            this,
            JSONObject()
                .put("action", "resume")
                .put("kind", "rest")
                .put("minutes", minutes)
                .put("startedAt", now)
                .put("endsAt", ends)
                .toString(),
        )
        webView.url?.takeIf { isExternalUrl(it) }?.let { Prefs.setRestReturnUrl(this, it) }
    }

    /** 外链上休息到点：先把这一段记到服务端（或入队），再弹窗。 */
    private fun logRestSegmentEnded() {
        val minutes = Prefs.getRestLastMinutes(this)
        val ended = System.currentTimeMillis()
        val started = Prefs.getRestStartedAt(this).takeIf { it > 0 } ?: (ended - minutes * 60_000L)
        FocusSessionSync.enqueueRestSegment(this, minutes, started, ended)
    }

    private fun paintStar(url: String?) {
        val saved = RestSites.normalize(url.orEmpty())?.let { savedPageUrls.contains(it) } == true
        externalStar.text = if (saved) "★" else "☆"
        externalStar.setTextColor(if (saved) Color.parseColor("#FFE08A") else Color.WHITE)
    }

    private fun refreshSavedPages() {
        lifecycleScope.launch {
            val urls = withContext(Dispatchers.IO) { RestSites.savedUrls(this@MainActivity) }
            savedPageUrls.clear()
            savedPageUrls.addAll(urls)
            if (isExternalPage()) paintStar(webView.url)
        }
    }

    private fun toggleSavedPage() {
        val pageUrl = webView.url ?: return
        if (!isExternalUrl(pageUrl) || !externalStar.isEnabled) return
        val title = webView.title
        externalStar.isEnabled = false
        lifecycleScope.launch {
            val result = withContext(Dispatchers.IO) { RestSites.toggle(this@MainActivity, pageUrl, title) }
            externalStar.isEnabled = true
            when (result) {
                is RestSites.Toggle.Saved -> {
                    savedPageUrls.clear()
                    savedPageUrls.addAll(result.urls)
                    toast(getString(R.string.external_star_saved))
                }
                is RestSites.Toggle.Removed -> {
                    savedPageUrls.clear()
                    savedPageUrls.addAll(result.urls)
                    toast(getString(R.string.external_star_removed))
                }
                RestSites.Toggle.Full -> toast(getString(R.string.external_star_full))
                is RestSites.Toggle.Failed -> toast(result.message)
            }
            if (isExternalPage()) paintStar(webView.url)
        }
    }

    private fun toast(text: String) {
        Toast.makeText(this, text, Toast.LENGTH_SHORT).show()
    }

    /** 清掉留在应用页后面的外链历史。当前如果就在网页上，不动。 */
    fun discardRestHistory() {
        if (!::webView.isInitialized || isExternalPage()) return
        if (canGoBackToPage()) webView.clearHistory()
    }

    /** 延迟休息：退回刚才那一页；历史没了就打开记下的网址。 */
    fun reopenRestPage(fallbackUrl: String?) {
        if (canGoBackToPage()) {
            webView.goBack()
            return
        }
        val target = listOf(fallbackUrl, Prefs.getRestReturnUrl(this)).firstOrNull { isExternalUrl(it) }
        if (target != null) webView.loadUrl(target)
    }

    private fun styleExternalNav(selected: String) {
        val active = Color.parseColor("#6D5EFC")
        val idle = Color.parseColor("#9AA0B0")
        for (i in 0 until externalNav.childCount) {
            val item = externalNav.getChildAt(i) as? LinearLayout ?: continue
            val color = if (item.tag == selected) active else idle
            val icon = item.getChildAt(0) as? ImageView
            val label = item.getChildAt(1) as? TextView
            icon?.setColorFilter(color, PorterDuff.Mode.SRC_IN)
            label?.setTextColor(color)
        }
    }

    private fun returnToApp(page: String?, keepHistory: Boolean = false) {
        pendingPage = page?.takeIf { it in APP_PAGES }
        clearHistoryOnAppReturn = !keepHistory
        externalBar.visibility = View.GONE
        externalNav.visibility = View.GONE
        webView.stopLoading()
        loadApp()
    }

    private fun openPendingPage() {
        val page = pendingPage ?: return
        pendingPage = null
        if (page == "todo") return
        webView.evaluateJavascript(
            "if(window.__adhdGoto) window.__adhdGoto('$page')",
            null
        )
    }

    private fun deliverPendingSession() {
        val kind = pendingSession ?: return
        pendingSession = null
        val nm = getSystemService(android.app.NotificationManager::class.java)
        nm?.cancel("session:$kind".hashCode())
        webView.evaluateJavascript(
            "if(window.__adhdSessionDone) window.__adhdSessionDone('$kind')",
            null
        )
    }

    /** 外链结过的休息段补进 H5 本地历史。 */
    private fun deliverLocalRestAcks() {
        val acks = Prefs.consumeLocalRestAcks(this)
        if (acks.length() == 0) return
        val payload = JSONObject.quote(acks.toString())
        webView.evaluateJavascript(
            """
            (function(){
              try {
                var rows = JSON.parse($payload);
                if (window.__adhdRecordRestSessions) window.__adhdRecordRestSessions(rows);
              } catch (e) {}
            })()
            """.trimIndent(),
            null,
        )
    }

    /** 外链上点过延迟/返回后，回到 /app 时把计时状态交给 H5。 */
    private fun deliverSessionBridge() {
        val raw = Prefs.getSessionBridge(this) ?: return
        Prefs.setSessionBridge(this, null)
        val payload = JSONObject.quote(raw)
        webView.evaluateJavascript(
            """
            (function(){
              try {
                var p = JSON.parse($payload);
                if (p && p.action === 'finish_silent') {
                  try { localStorage.removeItem('adhd_active_session'); } catch (e) {}
                }
                if (window.__adhdApplyNativeSession) window.__adhdApplyNativeSession(p);
              } catch (e) {}
            })()
            """.trimIndent(),
            null,
        )
    }

    private fun takeSessionIntent(i: Intent?) {
        val kind = i?.getStringExtra(EXTRA_SESSION)?.takeIf { it == "rest" || it == "focus" } ?: return
        i.removeExtra(EXTRA_SESSION)
        if (!::webView.isInitialized) {
            pendingSession = kind
            return
        }
        if (isExternalPage()) {
            if (kind == "rest") {
                // 外链上休息到点：先上报这一段，再弹壳内卡，不切走页面。
                webView.url?.takeIf { isExternalUrl(it) }?.let { Prefs.setRestReturnUrl(this, it) }
                Prefs.setRestSessionActive(this, false)
                pendingSession = null
                val nm = getSystemService(android.app.NotificationManager::class.java)
                nm?.cancel("session:rest".hashCode())
                logRestSegmentEnded()
                showShellRestDone()
            } else {
                pendingSession = kind
                returnToApp("pomodoro")
            }
        } else {
            pendingSession = kind
            if (!webView.url.isNullOrBlank()) deliverPendingSession()
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        takeSessionIntent(intent)
    }

    /** 从 Cookie 中提取访问令牌交给原生 WS（登录在 H5 完成，token 在 httpOnly Cookie）。 */
    private fun syncAuthFromCookie() {
        val cookie = CookieManager.getInstance().getCookie(baseUrl()) ?: return
        cookie.split(";").map { it.trim() }.firstOrNull { it.startsWith("adhd_token=") }
            ?.removePrefix("adhd_token=")?.let { token ->
                if (token.isNotBlank()) {
                    Prefs.setToken(this, token)
                    WsClient.ensureConnected(this)
                }
            }
    }

    override fun onResume() {
        super.onResume()
        if (::webView.isInitialized) webView.onResume()
        if (Prefs.getToken(this) != null) {
            WsClient.ensureConnected(this)
            com.adhd.shell.sync.NudgeAck.syncPendingAsync(this)
        }
        OverlayService.ensureRunning(this)
        OverlayService.refreshState(this)
        FocusSessionSync.flushAsync(this)
        handleIntent(intent)
        takeSessionIntent(intent)
        refreshInAppReminderGate()
    }

    override fun onPause() {
        ReminderEngine.setSurface(ReminderSurface.BACKGROUND)
        if (::webView.isInitialized) webView.onPause()
        super.onPause()
    }

    /** 进后台仍保持原生长连接，强制通知才能稳定送达。 */
    override fun onStop() {
        ReminderEngine.setSurface(ReminderSurface.BACKGROUND)
        super.onStop()
    }

    private fun handleIntent(i: Intent?) {
        if (i?.getStringExtra(EXTRA_GOTO) == EXTRA_GOTO_TODO) {
            webView.evaluateJavascript(
                "window.location.hash='#todo'; if(window.__adhdGotoTodo) window.__adhdGotoTodo();", null
            )
        }
        if (BuildConfig.DEBUG) {
            if (i?.getBooleanExtra("demo_orb_banner", false) == true) {
                i.removeExtra("demo_orb_banner")
                OverlayService.showBanner(this, "回电脑看看", "灵动球提醒演示", null)
            }
            if (i?.getBooleanExtra("demo_rest_end", false) == true) {
                i.removeExtra("demo_rest_end")
                ReminderEngine.fireSession(this, "rest")
            }
            val openUrl = i?.getStringExtra(EXTRA_OPEN_URL)?.takeIf { isExternalUrl(it) }
            if (openUrl != null) {
                i.removeExtra(EXTRA_OPEN_URL)
                Prefs.setRestSessionActive(this, true)
                Prefs.setRestReturnUrl(this, openUrl)
                webView.loadUrl(openUrl)
            }
        }
    }

    fun openPermissionGuide() {
        startActivity(Intent(this, PermissionGuideActivity::class.java))
    }

    override fun onDestroy() {
        ReminderEngine.setSurface(ReminderSurface.BACKGROUND)
        ReminderEngine.setInAppDelivery(null)
        ReminderEngine.setNudgeDelivery(null)
        ReminderEngine.setReminderPresentedListener(null)
        WsClient.setEventListener { _, _ -> }
        super.onDestroy()
    }
}
