package com.adhd.shell

import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.os.Build
import com.adhd.shell.overlay.OverlayService
import com.adhd.shell.reminder.ReminderChannels
import com.adhd.shell.sync.WsClient
import com.adhd.shell.util.Prefs

class AdhdApp : Application() {
    override fun onCreate() {
        super.onCreate()
        createChannels()
        // 强制通知是核心能力：进程起来就恢复原生长连接，不依赖某个 Activity。
        if (!Prefs.getToken(this).isNullOrBlank()) {
            WsClient.ensureConnected(this)
        }
        OverlayService.ensureRunning(this)
    }

    private fun createChannels() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val channels = listOf(
            NotificationChannel(
                ReminderChannels.REMINDER,
                getString(R.string.channel_reminder_name),
                NotificationManager.IMPORTANCE_HIGH, // heads-up + 可全屏
            ).apply {
                description = getString(R.string.channel_reminder_desc)
                enableVibration(true)
            },
            NotificationChannel(
                ReminderChannels.OVERLAY,
                getString(R.string.channel_overlay_name),
                NotificationManager.IMPORTANCE_LOW, // 常驻通知，不响铃
            ).apply { description = getString(R.string.channel_overlay_desc) },
        )
        channels.forEach { nm.createNotificationChannel(it) }
    }
}
