package com.adhd.shell.overlay

import android.animation.ObjectAnimator
import android.animation.ValueAnimator
import android.app.Notification
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.graphics.PixelFormat
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.provider.Settings
import android.util.Log
import android.view.Gravity
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.view.animation.AccelerateDecelerateInterpolator
import android.widget.TextView
import android.widget.Toast
import androidx.core.app.NotificationCompat
import com.adhd.shell.MainActivity
import com.adhd.shell.R
import com.adhd.shell.reminder.ReminderChannels
import com.adhd.shell.util.Prefs
import kotlin.math.abs

/**
 * 常驻灵动球：其它 APP 在前台时仍浮在屏幕边缘。
 * 提醒出现时再叠一张卡片，卡片收起后球继续留着。
 *
 * 权限：SYSTEM_ALERT_WINDOW（TYPE_APPLICATION_OVERLAY）。
 */
class OverlayService : Service() {
    companion object {
        private const val TAG = "OverlayService"
        private const val NOTI_ID = 1001
        private const val LONG_PRESS_MS = 550L

        fun canDraw(ctx: Context): Boolean =
            Build.VERSION.SDK_INT < Build.VERSION_CODES.M || Settings.canDrawOverlays(ctx)

        /** 已授权且用户没关掉时，把灵动球挂上。 */
        fun ensureRunning(ctx: Context) {
            if (!Prefs.orbEnabled(ctx) || !canDraw(ctx)) return
            startAsForeground(ctx, Intent(ctx, OverlayService::class.java).setAction(ACTION_SHOW_ORB))
        }

        fun refreshState(ctx: Context) {
            if (!canDraw(ctx)) return
            startAsForeground(ctx, Intent(ctx, OverlayService::class.java).setAction(ACTION_REFRESH))
        }

        fun hideOrb(ctx: Context) {
            Prefs.setOrbEnabled(ctx, false)
            startAsForeground(ctx, Intent(ctx, OverlayService::class.java).setAction(ACTION_HIDE_ORB))
        }

        fun showBanner(
            ctx: Context,
            title: String,
            body: String,
            taskId: Int?,
            sessionKind: String? = null,
        ) {
            val i = Intent(ctx, OverlayService::class.java).apply {
                action = ACTION_SHOW_BANNER
                putExtra(EXTRA_TITLE, title)
                putExtra(EXTRA_BODY, body)
                putExtra(EXTRA_TASK_ID, taskId ?: -1)
                if (!sessionKind.isNullOrBlank()) putExtra(EXTRA_SESSION, sessionKind)
            }
            startAsForeground(ctx, i)
        }

        fun showDeferred(ctx: Context) {
            val i = Intent(ctx, OverlayService::class.java).apply { action = ACTION_SHOW_DEFERRED }
            startAsForeground(ctx, i)
        }

        private fun startAsForeground(ctx: Context, i: Intent) {
            try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) ctx.startForegroundService(i)
                else ctx.startService(i)
            } catch (e: Exception) {
                Log.w(TAG, "overlay start failed: ${e.message}")
            }
        }

        private const val ACTION_SHOW_ORB = "com.adhd.shell.SHOW_ORB"
        private const val ACTION_HIDE_ORB = "com.adhd.shell.HIDE_ORB"
        private const val ACTION_REFRESH = "com.adhd.shell.REFRESH_ORB"
        private const val ACTION_SHOW_BANNER = "com.adhd.shell.SHOW_BANNER"
        private const val ACTION_SHOW_DEFERRED = "com.adhd.shell.SHOW_DEFERRED"
        private const val EXTRA_TITLE = "title"
        private const val EXTRA_BODY = "body"
        private const val EXTRA_TASK_ID = "task_id"
        private const val EXTRA_SESSION = "session_kind"
    }

    private lateinit var wm: WindowManager
    private val handler = Handler(Looper.getMainLooper())

    private var orbView: View? = null
    private var orbParams: WindowManager.LayoutParams? = null
    private var orbBreath: ObjectAnimator? = null
    private var snapAnim: ValueAnimator? = null

    private var bannerView: View? = null
    private var bannerParams: WindowManager.LayoutParams? = null
    private var bannerAutoHide: Runnable? = null
    private var bannerSessionKind: String? = null
    private var alertUntil = 0L

    override fun onCreate() {
        super.onCreate()
        wm = getSystemService(WINDOW_SERVICE) as WindowManager
        startForeground(NOTI_ID, buildForegroundNotification())
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (!canDraw(this)) {
            stopSelf()
            return START_NOT_STICKY
        }
        when (intent?.action) {
            ACTION_SHOW_BANNER -> {
                showOrbIfEnabled()
                pulseAlert()
                showBannerInternal(
                    intent.getStringExtra(EXTRA_TITLE) ?: "提醒",
                    intent.getStringExtra(EXTRA_BODY) ?: "",
                    sessionKind = intent.getStringExtra(EXTRA_SESSION),
                )
            }
            ACTION_SHOW_DEFERRED -> {
                showOrbIfEnabled()
                applyOrbLook()
                showBannerInternal("专注中", getString(R.string.overlay_focus_hint), autoHideMs = 2500)
            }
            ACTION_HIDE_ORB -> {
                removeOrb()
                if (bannerView == null) stopSelf()
            }
            ACTION_REFRESH, ACTION_SHOW_ORB, null -> {
                showOrbIfEnabled()
                applyOrbLook()
                if (orbView == null && bannerView == null) stopSelf()
            }
        }
        return if (Prefs.orbEnabled(this) || bannerView != null) START_STICKY else START_NOT_STICKY
    }

    private fun buildForegroundNotification(): Notification {
        val open = PendingIntent.getActivity(
            this, 0,
            Intent(this, MainActivity::class.java).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            },
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        return NotificationCompat.Builder(this, ReminderChannels.OVERLAY)
            .setSmallIcon(R.drawable.ic_stat_reminder)
            .setContentTitle(getString(R.string.orb_notification_title))
            .setContentText(getString(R.string.orb_notification_text))
            .setContentIntent(open)
            .setOngoing(true)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .build()
    }

    private fun overlayParams(w: Int, h: Int, x: Int, y: Int): WindowManager.LayoutParams {
        val type = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        } else {
            @Suppress("DEPRECATION")
            WindowManager.LayoutParams.TYPE_PHONE
        }
        return WindowManager.LayoutParams(
            w, h, type,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            this.x = x
            this.y = y
        }
    }

    private fun orbSizePx(): Int = (80 * resources.displayMetrics.density).toInt()

    private fun showOrbIfEnabled() {
        if (!Prefs.orbEnabled(this) || !canDraw(this)) {
            removeOrb()
            return
        }
        if (orbView != null) {
            applyOrbLook()
            return
        }
        val size = orbSizePx()
        val screenW = resources.displayMetrics.widthPixels
        val screenH = resources.displayMetrics.heightPixels
        val savedX = Prefs.getOrbX(this)
        val savedY = Prefs.getOrbY(this)
        val side = Prefs.getOrbSide(this)
        val x = if (savedX != Int.MIN_VALUE) savedX else dockedX(side, size, screenW)
        val y = if (savedY != Int.MIN_VALUE) savedY.coerceIn(80, screenH - size - 80) else screenH / 3
        val view = LayoutInflater.from(this).inflate(R.layout.overlay_bubble, null)
        val params = overlayParams(size, size, x, y)
        attachOrbTouch(view, params)
        try {
            wm.addView(view, params)
            orbView = view
            orbParams = params
            applyOrbLook()
            startBreath()
        } catch (e: Exception) {
            Log.w(TAG, "add orb failed: ${e.message}")
        }
    }

    private fun applyOrbLook() {
        val view = orbView ?: return
        val core = view.findViewById<TextView>(R.id.orbCore)
        val alerting = System.currentTimeMillis() < alertUntil || bannerView != null
        when {
            alerting -> {
                core.setBackgroundResource(R.drawable.bg_orb_alert)
                core.text = "!"
            }
            Prefs.inFocus(this) -> {
                core.setBackgroundResource(R.drawable.bg_orb_focus)
                core.text = "注"
            }
            Prefs.isRestSessionActive(this) -> {
                core.setBackgroundResource(R.drawable.bg_orb_rest)
                core.text = "歇"
            }
            else -> {
                core.setBackgroundResource(R.drawable.bg_overlay_bubble)
                core.text = "专"
            }
        }
        startBreath()
    }

    private fun pulseAlert() {
        alertUntil = System.currentTimeMillis() + 8000L
        applyOrbLook()
        handler.postDelayed({ applyOrbLook() }, 8100L)
    }

    private fun startBreath() {
        val view = orbView ?: return
        orbBreath?.cancel()
        val alerting = System.currentTimeMillis() < alertUntil || bannerView != null
        val duration = when {
            alerting -> 520L
            Prefs.inFocus(this) -> 1600L
            else -> 1100L
        }
        orbBreath = ObjectAnimator.ofFloat(view, View.SCALE_X, 1f, 1.08f, 1f).apply {
            this.duration = duration
            repeatCount = ValueAnimator.INFINITE
            interpolator = AccelerateDecelerateInterpolator()
            addUpdateListener { view.scaleY = view.scaleX }
            start()
        }
    }

    private fun attachOrbTouch(view: View, params: WindowManager.LayoutParams) {
        var downX = 0f
        var downY = 0f
        var startX = 0
        var startY = 0
        var moved = false
        var longFired = false
        val longPress = Runnable {
            if (!moved) {
                longFired = true
                hideOrbFromUser()
            }
        }
        view.setOnTouchListener { v, event ->
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    downX = event.rawX
                    downY = event.rawY
                    startX = params.x
                    startY = params.y
                    moved = false
                    longFired = false
                    undockForDrag()
                    handler.postDelayed(longPress, LONG_PRESS_MS)
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = (event.rawX - downX).toInt()
                    val dy = (event.rawY - downY).toInt()
                    if (abs(dx) + abs(dy) > 8) {
                        moved = true
                        handler.removeCallbacks(longPress)
                    }
                    params.x = startX + dx
                    params.y = startY + dy
                    runCatching { wm.updateViewLayout(v, params) }
                    true
                }
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                    handler.removeCallbacks(longPress)
                    if (longFired) return@setOnTouchListener true
                    if (!moved && event.actionMasked == MotionEvent.ACTION_UP) {
                        openTodos()
                    } else {
                        snapToEdge()
                    }
                    true
                }
                else -> false
            }
        }
    }

    private fun undockForDrag() {
        val params = orbParams ?: return
        val view = orbView ?: return
        val size = orbSizePx()
        val screenW = resources.displayMetrics.widthPixels
        params.x = params.x.coerceIn(0, screenW - size)
        runCatching { wm.updateViewLayout(view, params) }
    }

    private fun snapToEdge() {
        val params = orbParams ?: return
        val view = orbView ?: return
        val size = orbSizePx()
        val screenW = resources.displayMetrics.widthPixels
        val screenH = resources.displayMetrics.heightPixels
        val side = if (params.x + size / 2 < screenW / 2) "left" else "right"
        val targetX = dockedX(side, size, screenW)
        val targetY = params.y.coerceIn(80, screenH - size - 80)
        snapAnim?.cancel()
        val startX = params.x
        val startY = params.y
        snapAnim = ValueAnimator.ofFloat(0f, 1f).apply {
            duration = 180
            addUpdateListener {
                val t = it.animatedValue as Float
                params.x = (startX + (targetX - startX) * t).toInt()
                params.y = (startY + (targetY - startY) * t).toInt()
                runCatching { wm.updateViewLayout(view, params) }
            }
            start()
        }
        Prefs.setOrbPosition(this, targetX, targetY, side)
        handler.postDelayed({
            params.x = targetX
            params.y = targetY
            runCatching { wm.updateViewLayout(view, params) }
        }, 200)
    }

    private fun dockedX(side: String, size: Int, screenW: Int): Int {
        val hide = size / 3
        return if (side == "left") -hide else screenW - size + hide
    }

    private fun hideOrbFromUser() {
        Prefs.setOrbEnabled(this, false)
        removeOrb()
        Toast.makeText(this, R.string.orb_hidden, Toast.LENGTH_SHORT).show()
        if (bannerView == null) stopSelf()
    }

    private fun removeOrb() {
        snapAnim?.cancel()
        orbBreath?.cancel()
        orbBreath = null
        orbView?.let { runCatching { wm.removeView(it) } }
        orbView = null
        orbParams = null
    }

    private fun showBannerInternal(
        title: String,
        body: String,
        autoHideMs: Long = 8000L,
        sessionKind: String? = null,
    ) {
        if (!canDraw(this)) {
            stopSelf()
            return
        }
        bannerView?.let { runCatching { wm.removeView(it) } }
        bannerAutoHide?.let { handler.removeCallbacks(it) }
        bannerSessionKind = sessionKind

        val view = LayoutInflater.from(this).inflate(R.layout.overlay_banner, null)
        view.findViewById<TextView>(R.id.overlayTitle).text = title
        view.findViewById<TextView>(R.id.overlayBody).text = body
        view.findViewById<TextView>(R.id.overlayHint).text = getString(
            if (sessionKind == "rest") R.string.overlay_rest_hint else R.string.overlay_click_hint,
        )
        val width = minOf(resources.displayMetrics.widthPixels - 32, 720)
        bannerParams = overlayParams(width, WindowManager.LayoutParams.WRAP_CONTENT, 16, 100)
        view.setOnClickListener { openTodos() }
        attachBannerDrag(view, bannerParams!!)
        try {
            wm.addView(view, bannerParams)
            bannerView = view
            applyOrbLook()
            bannerAutoHide = Runnable {
                bannerView?.let { runCatching { wm.removeView(it) } }
                bannerView = null
                bannerSessionKind = null
                applyOrbLook()
                if (!Prefs.orbEnabled(this) || orbView == null) stopSelf()
            }.also { handler.postDelayed(it, autoHideMs) }
        } catch (e: Exception) {
            Log.w(TAG, "add banner failed: ${e.message}")
            if (orbView == null) stopSelf()
        }
    }

    private fun attachBannerDrag(view: View, params: WindowManager.LayoutParams) {
        var downX = 0f
        var downY = 0f
        var startX = 0
        var startY = 0
        var moved = false
        view.setOnTouchListener { v, event ->
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    downX = event.rawX
                    downY = event.rawY
                    startX = params.x
                    startY = params.y
                    moved = false
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = (event.rawX - downX).toInt()
                    val dy = (event.rawY - downY).toInt()
                    if (abs(dx) + abs(dy) > 8) moved = true
                    params.x = startX + dx
                    params.y = startY + dy
                    runCatching { wm.updateViewLayout(v, params) }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    if (!moved) v.performClick()
                    true
                }
                else -> false
            }
        }
    }

    private fun openTodos() {
        bannerAutoHide?.let { handler.removeCallbacks(it) }
        bannerView?.let { runCatching { wm.removeView(it) } }
        bannerView = null
        val session = bannerSessionKind
        bannerSessionKind = null
        applyOrbLook()
        startActivity(
            Intent(this, MainActivity::class.java).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
                if (session == "rest" || session == "focus") {
                    putExtra(MainActivity.EXTRA_SESSION, session)
                } else {
                    putExtra(MainActivity.EXTRA_GOTO, MainActivity.EXTRA_GOTO_TODO)
                }
            }
        )
    }

    override fun onDestroy() {
        removeOrb()
        bannerView?.let { runCatching { wm.removeView(it) } }
        bannerAutoHide?.let { handler.removeCallbacks(it) }
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
