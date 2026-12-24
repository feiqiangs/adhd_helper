package com.adhd.shell.bridge

import android.content.Context
import android.webkit.JavascriptInterface
import com.adhd.shell.MainActivity
import com.adhd.shell.overlay.OverlayService
import com.adhd.shell.reminder.AlarmReceiver
import com.adhd.shell.reminder.ReminderEngine
import com.adhd.shell.sync.WsClient
import com.adhd.shell.util.Prefs
import com.adhd.shell.util.RestSites

/**
 * JS Bridge：H5 通过 window.Android 调用原生能力。
 * 方法运行在 WebView 的后台线程，涉及 UI/权限的需 post 到主线程。
 *
 * 契约（H5 侧）：
 *  - Android.setToken(token)              登录后把访问令牌交给原生用于 WS 鉴权
 *  - Android.startFocus(minutes)          开始专注 → 原生开启「专注期不打断」
 *  - Android.endFocus()                   结束专注 → 顺延的提醒补呈现
 *  - Android.scheduleReminder(json)       安排提醒（JSON: title/body/ts/taskId）
 *  - Android.openPermissionGuide()        打开权限引导页
 *  - Android.getServerBase()              返回当前服务端地址
 */
class WebAppInterface(private val activity: MainActivity) {
    private val ctx: Context get() = activity

    @JavascriptInterface
    fun setToken(token: String) {
        Prefs.setToken(ctx, token)
        WsClient.ensureConnected(ctx)
    }

    @JavascriptInterface
    fun clearToken() {
        Prefs.clearToken(ctx)
        WsClient.disconnect()
    }

    @JavascriptInterface
    fun restSitesReady(): Boolean = RestSites.ready(ctx)

    @JavascriptInterface
    fun getRestSites(): String = RestSites.toJson(ctx)

    @JavascriptInterface
    fun saveRestSites(json: String) {
        RestSites.replace(ctx, json)
    }

    @JavascriptInterface
    fun setServer(url: String) {
        Prefs.setServer(ctx, url)
    }

    @JavascriptInterface
    fun getServerBase(): String =
        Prefs.getServer(ctx, com.adhd.shell.BuildConfig.SERVER_BASE_URL)

    /** 用户已点掉的强制通知 id，逗号分隔。H5 用来避免确认后再次弹同一条。 */
    @JavascriptInterface
    fun dismissedNudgeIds(): String = Prefs.dismissedNudgeIds(ctx)

    @JavascriptInterface
    fun dismissedReminderIds(): String = Prefs.dismissedReminderIds(ctx)

    @JavascriptInterface
    fun dismissReminder(id: String) {
        ReminderEngine.dismissReminder(ctx, id)
    }

    @JavascriptInterface
    fun startFocus(minutes: Int) {
        val until = System.currentTimeMillis() + minutes * 60_000L
        Prefs.setFocusUntil(ctx, until)
        OverlayService.refreshState(ctx)
    }

    @JavascriptInterface
    fun endFocus() {
        Prefs.setFocusUntil(ctx, 0L)
        OverlayService.refreshState(ctx)
        activity.runOnUiThread { ReminderEngine.flushDeferred(ctx) }
    }

    /** 用户点了时长后，用精确闹钟在后台计到点。页面切走或打开外链也不会丢。 */
    @JavascriptInterface
    fun scheduleSession(kind: String, minutes: Int) {
        val safe = if (kind == "rest") "rest" else "focus"
        val mins = minutes.coerceIn(1, 180)
        val ends = System.currentTimeMillis() + mins * 60_000L
        if (safe == "focus") {
            Prefs.setFocusUntil(ctx, ends)
            Prefs.setRestSessionActive(ctx, false)
        } else {
            Prefs.setFocusUntil(ctx, 0L)
            Prefs.setRestSessionActive(ctx, true)
            Prefs.setRestLastMinutes(ctx, mins)
            Prefs.setRestStartedAt(ctx, System.currentTimeMillis())
            Prefs.setRestRemoteLogged(ctx, false)
        }
        AlarmReceiver.cancel(ctx, "session:$safe")
        AlarmReceiver.schedule(
            ctx,
            id = "session:$safe",
            title = if (safe == "rest") "休息时间到了" else "专注时间到了",
            body = if (safe == "rest") "可以再歇一会，或回到工作" else "可以再专注一会，或去休息",
            taskId = null,
            triggerAtMs = ends,
        )
        OverlayService.refreshState(ctx)
    }

    @JavascriptInterface
    fun cancelSession(kind: String) {
        val safe = if (kind == "rest") "rest" else "focus"
        AlarmReceiver.cancel(ctx, "session:$safe")
        if (safe == "focus") Prefs.setFocusUntil(ctx, 0L)
        else Prefs.setRestSessionActive(ctx, false)
        OverlayService.refreshState(ctx)
    }

    /** 这次休息里最后打开的网页。没有则空字符串。 */
    @JavascriptInterface
    fun restReturnUrl(): String = Prefs.getRestReturnUrl(ctx).orEmpty()

    /** 有可返回的网页：历史栈里还留着，或者记下了网址。 */
    @JavascriptInterface
    fun hasRestReturn(): Boolean =
        Prefs.restHistoryHeld(ctx) || !Prefs.getRestReturnUrl(ctx).isNullOrBlank()

    /** 忘掉这次休息的网页。新的休息、停止、返回工作时调用。 */
    @JavascriptInterface
    fun clearRestReturnUrl() {
        Prefs.setRestReturnUrl(ctx, null)
        Prefs.setRestHistoryHeld(ctx, false)
        activity.runOnUiThread { activity.discardRestHistory() }
    }

    /** 外链结账已由壳上报时返回 true，并清掉标记，避免 H5 再 POST 一次。 */
    @JavascriptInterface
    fun consumeRestRemoteLogged(): Boolean = Prefs.consumeRestRemoteLogged(ctx)

    @JavascriptInterface
    fun hasPendingFocusSessions(): Boolean =
        Prefs.getPendingFocusSessions(ctx).length() > 0

    /** 回到刚才的网页。历史还在就退一页，否则打开记下的网址。 */
    @JavascriptInterface
    fun reopenRestPage(url: String?) {
        activity.runOnUiThread { activity.reopenRestPage(url) }
    }

    @JavascriptInterface
    fun scheduleReminder(json: String) {
        try {
            val o = org.json.JSONObject(json)
            val ts = o.optLong("ts", 0L)
            val title = o.optString("title", "任务提醒")
            val body = o.optString("body", "")
            val taskId = o.optInt("taskId", -1).takeIf { it > 0 }
            val id = o.optString("id", "h5-${System.currentTimeMillis()}")
            AlarmReceiver.schedule(ctx, id, title, body, taskId, triggerAtMs = ts)
        } catch (_: Exception) {}
    }

    @JavascriptInterface
    fun openPermissionGuide() {
        activity.runOnUiThread { activity.openPermissionGuide() }
    }
}
