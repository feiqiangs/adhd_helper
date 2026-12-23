package com.adhd.shell.reminder

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.adhd.shell.overlay.OverlayService
import com.adhd.shell.sync.WsClient
import com.adhd.shell.util.Prefs

/** 开机后恢复长连接和灵动球。HyperOS 还需用户打开自启动。 */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent?) {
        if (intent?.action != Intent.ACTION_BOOT_COMPLETED) return
        if (!Prefs.getToken(ctx).isNullOrBlank()) {
            WsClient.ensureConnected(ctx)
        }
        OverlayService.ensureRunning(ctx)
    }
}
