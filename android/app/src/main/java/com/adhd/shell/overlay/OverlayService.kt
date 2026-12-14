package com.adhd.shell.overlay

import android.app.Notification
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.graphics.PixelFormat
import android.os.Build
import android.os.IBinder
import android.provider.Settings
import android.util.Log
import android.view.Gravity
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.TextView
import androidx.core.app.NotificationCompat
import com.adhd.shell.MainActivity
import com.adhd.shell.R
import com.adhd.shell.reminder.ReminderChannels

/**
 * 悬浮窗前台服务：常驻一个可拖动的「专」悬浮球，收到提醒时展开提醒卡片。
 *
 * 权限：SYSTEM_ALERT_WINDOW（TYPE_APPLICATION_OVERLAY）。
 * 前台服务保证进程优先级，小米上还需用户加电池白名单 + 自启动（在权限引导页申请）。
 */
class OverlayService : Service() {
    companion object {
        private const val TAG = "OverlayService"
        private const val NOTI_ID = 1001

        fun canDraw(ctx: Context): Boolean =
            Build.VERSION.SDK_INT < Build.VERSION_CODES.M || Settings.canDrawOverlays(ctx)

        fun ensureRunning(ctx: Context) {
            if (!canDraw(ctx)) return
            val intent = Intent(ctx, OverlayService::class.java)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                ctx.startForegroundService(intent)
            } else {
                ctx.startService(intent)
            }
        }

        fun stop(ctx: Context) = ctx.stopService(Intent(ctx, OverlayService::class.java))

        /** 显示提醒卡片（由 ReminderEngine 调用）。 */
        fun showBanner(ctx: Context, title: String, body: String, taskId: Int?) {
            val i = Intent(ctx, OverlayService::class.java).apply {
                action = ACTION_SHOW_BANNER
                putExtra(EXTRA_TITLE, title)
                putExtra(EXTRA_BODY, body)
                putExtra(EXTRA_TASK_ID, taskId ?: -1)
            }
            startAsForeground(ctx, i)
        }

        fun showDeferred(ctx: Context) {
            val i = Intent(ctx, OverlayService::class.java).apply { action = ACTION_SHOW_DEFERRED }
            startAsForeground(ctx, i)
        }

        private fun startAsForeground(ctx: Context, i: Intent) {
            // Android 8+ 后台启动服务必须用 startForegroundService
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) ctx.startForegroundService(i)
            else ctx.startService(i)
        }

        private const val ACTION_SHOW_BANNER = "com.adhd.shell.SHOW_BANNER"
        private const val ACTION_SHOW_DEFERRED = "com.adhd.shell.SHOW_DEFERRED"
        private const val EXTRA_TITLE = "title"
        private const val EXTRA_BODY = "body"
        private const val EXTRA_TASK_ID = "task_id"
    }

    private lateinit var wm: WindowManager
    private var bubbleView: View? = null
    private var bannerView: View? = null
    private var bubbleParams: WindowManager.LayoutParams? = null
    private var bannerParams: WindowManager.LayoutParams? = null
    private var bannerAutoHide: Runnable? = null
    private val handler = android.os.Handler(android.os.Looper.getMainLooper())

    override fun onCreate() {
        super.onCreate()
        wm = getSystemService(WINDOW_SERVICE) as WindowManager
        startForeground(NOTI_ID, buildForegroundNotification())
        if (canDraw(this)) addBubble()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_SHOW_BANNER -> showBannerInternal(
                intent.getStringExtra(EXTRA_TITLE) ?: "提醒",
                intent.getStringExtra(EXTRA_BODY) ?: "",
            )
            ACTION_SHOW_DEFERRED -> showBannerInternal("专注中", getString(R.string.overlay_focus_hint), autoHideMs = 2500)
        }
        return START_STICKY // 被系统杀掉后自动重建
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
            .setContentTitle("专注提醒已就绪")
            .setContentText("悬浮窗会在提醒时浮现在其它应用之上")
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

    private fun addBubble() {
        if (bubbleView != null) return
        val view = LayoutInflater.from(this).inflate(R.layout.overlay_bubble, null)
        bubbleParams = overlayParams(140, 140, 40, 200)
        view.setOnClickListener { openTodos() }
        attachDrag(view, bubbleParams!!)
        try {
            wm.addView(view, bubbleParams)
            bubbleView = view
        } catch (e: Exception) {
            Log.w(TAG, "add bubble failed: ${e.message}")
        }
    }

    private fun showBannerInternal(title: String, body: String, autoHideMs: Long = 8000L) {
        if (!canDraw(this)) return
        bannerView?.let { runCatching { wm.removeView(it) } }
        bannerAutoHide?.let { handler.removeCallbacks(it) }

        val view = LayoutInflater.from(this).inflate(R.layout.overlay_banner, null)
        view.findViewById<TextView>(R.id.overlayTitle).text = title
        view.findViewById<TextView>(R.id.overlayBody).text = body
        val dm = wm.defaultDisplay
        val width = minOf(dm.width - 32, 720)
        bannerParams = overlayParams(width, WindowManager.LayoutParams.WRAP_CONTENT, 16, 100)
        view.setOnClickListener { openTodos() }
        attachDrag(view, bannerParams!!)
        try {
            wm.addView(view, bannerParams)
            bannerView = view
            bannerAutoHide = Runnable {
                bannerView?.let { runCatching { wm.removeView(it) } }
                bannerView = null
            }.also { handler.postDelayed(it, autoHideMs) }
        } catch (e: Exception) {
            Log.w(TAG, "add banner failed: ${e.message}")
        }
    }

    /** 拖动：把 View 变成可跟手移动的悬浮窗；短按(<200ms 且位移小)仍触发点击。 */
    private fun attachDrag(view: View, params: WindowManager.LayoutParams) {
        var downX = 0f; var downY = 0f
        var startX = 0; var startY = 0
        var moved = false
        view.setOnTouchListener { v, event ->
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    downX = event.rawX; downY = event.rawY
                    startX = params.x; startY = params.y
                    moved = false
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = (event.rawX - downX).toInt()
                    val dy = (event.rawY - downY).toInt()
                    if (kotlin.math.abs(dx) + kotlin.math.abs(dy) > 8) moved = true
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
        bannerView?.let { runCatching { wm.removeView(it) } }
        bannerView = null
        startActivity(
            Intent(this, MainActivity::class.java).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
                putExtra(MainActivity.EXTRA_GOTO, MainActivity.EXTRA_GOTO_TODO)
            }
        )
    }

    override fun onDestroy() {
        bubbleView?.let { runCatching { wm.removeView(it) } }
        bannerView?.let { runCatching { wm.removeView(it) } }
        bannerAutoHide?.let { handler.removeCallbacks(it) }
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
