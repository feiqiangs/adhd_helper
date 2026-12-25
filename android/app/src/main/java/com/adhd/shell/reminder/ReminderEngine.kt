package com.adhd.shell.reminder

import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.PowerManager
import android.util.Log
import androidx.core.app.NotificationCompat
import com.adhd.shell.MainActivity
import com.adhd.shell.R
import com.adhd.shell.overlay.OverlayService
import com.adhd.shell.util.Prefs
import java.util.Calendar

/** 一条提醒请求（来自 WS 推送 / 本地休息计时器 / 精确闹钟）。 */
data class ReminderRequest(
    val id: String,
    val title: String,
    val body: String,
    val taskId: Int? = null,
    val strong: Boolean = true,     // 是否强提醒（锁屏全屏）；false 仅普通通知
    val snoozeCount: Int = 0,
)

/** 壳层当前可见面：决定提醒走页面内卡还是原生强提醒。 */
enum class ReminderSurface {
    /** 站内 todo/app 页：只交给 H5 弹窗。 */
    IN_APP,
    /** 休息区外链网页：拉回站内弹同一张卡（不叠 FullscreenAlarm）。 */
    EXTERNAL,
    /** 应用不在前台：走全屏闹钟 / 通知；可受静默期约束。 */
    BACKGROUND,
}

/**
 * 提醒引擎：决定一条提醒「怎么呈现」。
 *
 * 优先级与产品方案一致：
 * 1. 专注期（番茄计时中）绝不打断 —— 顺延到结束后（这里落库到 pending，计时结束再触发）。
 * 2. 静默期（21后/10前/12-14）不发强提醒 —— 仅当应用不在前台时降级为静默通知。
 *    人正在壳里（站内页或休息区外链）仍要能看见弹窗。
 * 3. 提醒疲劳：同一任务打扰 2 次没回应 → 静默（由服务端 snooze_count + 本地计数共同约束）。
 * 4. 站内 app 页前台：只交给页面内弹窗，不叠 FullscreenAlarm / 悬浮条。
 * 5. 休息区外链前台：盖在网页上弹壳内卡（忽略继续看网页；查看待办才切走）。
 * 6. 其余：强提醒 = 全屏锁屏 Activity + 高优先级通知 + 悬浮窗卡片。
 */
object ReminderEngine {
    private const val TAG = "ReminderEngine"
    private const val MAX_DISTURB = 2
    private val pending = mutableListOf<ReminderRequest>() // 专注期顺延队列（进程内，够原型用）

    @Volatile private var surface: ReminderSurface = ReminderSurface.BACKGROUND
    @Volatile private var inAppDelivery: ((ReminderRequest) -> Unit)? = null
    @Volatile private var nudgeDelivery: ((String) -> Unit)? = null
    @Volatile private var reminderPresented: ((String) -> Unit)? = null
    private data class PendingNudge(val id: String, val body: String)
    private val pendingNudges = mutableListOf<PendingNudge>()
    @Volatile private var showingNudgeId: String = ""

    /** 站内页可自己弹提醒时，原生 WS 应跳过 ReminderEngine，避免与 H5 弹窗叠两次。 */
    fun shouldDeferToInAppUi(): Boolean = surface == ReminderSurface.IN_APP

    fun setSurface(next: ReminderSurface) {
        surface = next
        Log.d(TAG, "surface=$next")
    }

    /** 兼容旧调用：true=IN_APP，false=BACKGROUND（外链请改用 setSurface）。 */
    fun setInAppUiActive(active: Boolean) {
        setSurface(if (active) ReminderSurface.IN_APP else ReminderSurface.BACKGROUND)
    }

    /** 本地闹钟 / 外链回站内：把文案交给 MainActivity 弹 H5 卡。 */
    fun setInAppDelivery(listener: ((ReminderRequest) -> Unit)?) {
        inAppDelivery = listener
    }

    /** 休息召回：外链/后台由壳弹；站内也可直接弹壳卡，避免必须停在休息页。 */
    fun setNudgeDelivery(listener: ((String) -> Unit)?) {
        nudgeDelivery = listener
    }

    /** 原生已经接手这条普通提醒：让 H5 收起同内容弹窗，避免关掉闹钟后又冒出来。 */
    fun setReminderPresentedListener(listener: ((String) -> Unit)?) {
        reminderPresented = listener
    }

    /**
     * 强制通知。只有番茄专注计时中才顺延；其余多通道齐发，避免单一弹窗路径失败。
     */
    fun handleNudge(ctx: Context, id: String, text: String) {
        val body = text.ifBlank { "回到电脑上看看" }
        if (Prefs.isNudgeDismissed(ctx, id)) {
            Log.d(TAG, "召回已确认，不再呈现: $id")
            com.adhd.shell.sync.NudgeAck.ackAsync(ctx, id)
            return
        }
        if (Prefs.inFocus(ctx)) {
            Log.d(TAG, "专注期，顺延召回: $id")
            if (pendingNudges.none { it.id == id }) pendingNudges.add(PendingNudge(id, body))
            OverlayService.showDeferred(ctx)
            return
        }
        if (id.isNotBlank() && id == showingNudgeId) {
            Log.d(TAG, "同一条召回已在呈现，跳过重复弹窗: $id")
            return
        }
        Log.d(TAG, "呈现召回 surface=$surface id=$id")
        showingNudgeId = id
        Prefs.setActiveNudgeId(ctx, id)
        val req = ReminderRequest(id = id, title = "回电脑看看", body = body, strong = true)
        // 多通道：壳内卡 + 悬浮条 + 系统通知；后台再加全屏闹钟。
        // 服务端保持 pending，直到用户点掉后再 ack，避免「弹了但没看到」丢消息。
        wakeUp(ctx)
        runCatching { nudgeDelivery?.invoke(body) }
        OverlayService.showBanner(ctx, req.title, req.body, null)
        postNotification(ctx, req, silent = false, fullScreen = true)
        if (surface == ReminderSurface.BACKGROUND || nudgeDelivery == null) {
            launchAlarmActivity(ctx, req, kind = FullscreenAlarmActivity.KIND_NUDGE)
        }
        // 展示后先尝试 ack；失败则保持 pending，用户点掉时再补一次。
        com.adhd.shell.sync.NudgeAck.ackAsync(ctx, id)
    }

    fun dismissNudge(ctx: Context) {
        val id = showingNudgeId.ifBlank { Prefs.activeNudgeId(ctx) }
        showingNudgeId = ""
        if (id.isNotBlank()) {
            com.adhd.shell.sync.NudgeAck.dismissAndAck(ctx, id)
        }
    }

    fun dismissReminder(ctx: Context, id: String) {
        if (id.isBlank()) return
        Prefs.markReminderDismissed(ctx, id)
        val nm = ctx.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        nm.cancel(id.hashCode())
        com.adhd.shell.sync.ReminderAck.dismissAsync(ctx, id)
        runCatching { reminderPresented?.invoke(id) }
    }

    fun handle(ctx: Context, req: ReminderRequest) {
        if (Prefs.isReminderDismissed(ctx, req.id)) {
            Log.d(TAG, "提醒已确认，不再呈现: ${req.id}")
            return
        }
        when {
            Prefs.inFocus(ctx) -> {
                Log.d(TAG, "专注期，顺延提醒: ${req.id}")
                pending.add(req)
                // 通知悬浮窗切换为「专注中，已顺延」提示
                OverlayService.showDeferred(ctx)
            }
            // 人还在壳里（站内或外链）时不因静默期吞掉可见弹窗
            QuietHours.isQuietNow() && Prefs.quietEnabled(ctx) && surface == ReminderSurface.BACKGROUND -> {
                Log.d(TAG, "静默期且在后台，降级为静默通知: ${req.id}")
                postNotification(ctx, req, silent = true, fullScreen = false)
            }
            req.snoozeCount >= MAX_DISTURB -> {
                Log.d(TAG, "提醒疲劳，静默: ${req.id}")
                postNotification(ctx, req, silent = true, fullScreen = false)
            }
            else -> strong(ctx, req)
        }
    }

    private fun strong(ctx: Context, req: ReminderRequest) {
        Prefs.setActiveReminderId(ctx, req.id)
        when (surface) {
            ReminderSurface.IN_APP -> {
                Log.d(TAG, "站内页可见，仅页面内弹窗: ${req.id}")
                inAppDelivery?.invoke(req)
            }
            ReminderSurface.EXTERNAL -> {
                // 盖在当前网页上弹壳内卡：忽略继续看网页，查看待办才切走。
                Log.d(TAG, "外链浏览中，网页上弹壳内提醒: ${req.id}")
                inAppDelivery?.invoke(req)
                runCatching { reminderPresented?.invoke(req.id) }
            }
            ReminderSurface.BACKGROUND -> {
                wakeUp(ctx)
                OverlayService.showBanner(ctx, req.title, req.body, req.taskId)
                postNotification(ctx, req, silent = false, fullScreen = req.strong)
                if (req.strong) launchAlarmActivity(ctx, req, kind = FullscreenAlarmActivity.KIND_REMINDER)
                // H5 自己的 WS 也会收到同一条；先让页面收起，避免关掉全屏闹钟后又看到卡片。
                runCatching { reminderPresented?.invoke(req.id) }
            }
        }
    }

    /** 专注或休息计时到点：拉回主界面弹出选择。休息到点同时走灵动球提醒。 */
    fun fireSession(ctx: Context, kind: String) {
        val safe = if (kind == "rest") "rest" else "focus"
        if (safe == "focus") Prefs.setFocusUntil(ctx, 0L)
        val title = if (safe == "rest") "休息时间到了" else "专注时间到了"
        val body = if (safe == "rest") "可以再歇一会，或回到工作" else "可以再专注一会，或去休息"
        if (safe == "rest") {
            // 先清休息标记，球才能从「歇」切到红色「!」；后台拉不起页面时也要让人看见。
            Prefs.setRestSessionActive(ctx, false)
            OverlayService.showBanner(ctx, title, body, null, sessionKind = "rest")
        }
        val launch = Intent(ctx, MainActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            putExtra(MainActivity.EXTRA_SESSION, safe)
        }
        val pi = PendingIntent.getActivity(
            ctx, safe.hashCode(), launch,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val nm = ctx.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val b = NotificationCompat.Builder(ctx, ReminderChannels.REMINDER)
            .setSmallIcon(R.drawable.ic_stat_reminder)
            .setContentTitle(title)
            .setContentText(body)
            .setContentIntent(pi)
            .setFullScreenIntent(pi, true)
            .setAutoCancel(true)
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_ALARM)
            .setVibrate(longArrayOf(0, 400, 200, 400))
        nm.notify("session:$safe".hashCode(), b.build())
        try {
            ctx.startActivity(launch)
        } catch (e: Exception) {
            Log.d(TAG, "session activity start deferred: ${e.message}")
        }
    }

    /** 专注结束后调用：把顺延的提醒补呈现。 */
    fun flushDeferred(ctx: Context) {
        if (pending.isNotEmpty()) {
            val pendingCopy = pending.toList()
            pending.clear()
            pendingCopy.forEach { strong(ctx, it) }
        }
        if (pendingNudges.isNotEmpty()) {
            val nudges = pendingNudges.toList()
            pendingNudges.clear()
            nudges.forEach { handleNudge(ctx, it.id, it.body) }
        }
    }

    private fun wakeUp(ctx: Context) {
        val pm = ctx.getSystemService(Context.POWER_SERVICE) as PowerManager
        @Suppress("DEPRECATION")
        val wl = pm.newWakeLock(
            PowerManager.SCREEN_BRIGHT_WAKE_LOCK or PowerManager.ACQUIRE_CAUSES_WAKEUP or PowerManager.ON_AFTER_RELEASE,
            "adhd:reminder_wake"
        )
        // acquire(timeout) 会自动释放，不要手动 release
        wl.acquire(10 * 1000L)
    }

    private fun launchAlarmActivity(ctx: Context, req: ReminderRequest, kind: String) {
        val intent = Intent(ctx, FullscreenAlarmActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            putExtra(FullscreenAlarmActivity.EXTRA_TITLE, req.title)
            putExtra(FullscreenAlarmActivity.EXTRA_BODY, req.body)
            putExtra(FullscreenAlarmActivity.EXTRA_ID, req.id)
            putExtra(FullscreenAlarmActivity.EXTRA_TASK_ID, req.taskId)
            putExtra(FullscreenAlarmActivity.EXTRA_KIND, kind)
        }
        ctx.startActivity(intent)
    }

    private fun postNotification(ctx: Context, req: ReminderRequest, silent: Boolean, fullScreen: Boolean) {
        val nm = ctx.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val openTodo = PendingIntent.getActivity(
            ctx, req.id.hashCode(),
            Intent(ctx, MainActivity::class.java).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                putExtra(MainActivity.EXTRA_GOTO, MainActivity.EXTRA_GOTO_TODO)
            },
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val channel = if (silent) ReminderChannels.OVERLAY else ReminderChannels.REMINDER
        val b = NotificationCompat.Builder(ctx, channel)
            .setSmallIcon(R.drawable.ic_stat_reminder)
            .setContentTitle(req.title)
            .setContentText(req.body)
            .setContentIntent(openTodo)
            .setAutoCancel(true)
            .setPriority(if (silent) NotificationCompat.PRIORITY_LOW else NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_REMINDER)
        if (!silent) {
            b.setVibrate(longArrayOf(0, 400, 200, 400))
                .setDefaults(NotificationCompat.DEFAULT_SOUND)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                // Android 14+ 全屏意图需用户授权 USE_FULL_SCREEN_INTENT；未授权时降级为 heads-up
                b.setFullScreenIntent(openTodo, true)
            }
        }
        nm.notify(req.id.hashCode(), b.build())
    }
}
