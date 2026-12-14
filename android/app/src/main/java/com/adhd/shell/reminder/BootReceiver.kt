package com.adhd.shell.reminder

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.adhd.shell.overlay.OverlayService
import com.adhd.shell.sync.WsClient

/** 开机 / 应用更新后：恢复悬浮窗服务与长连接。
 *  小米需在「自启动」中允许本应用，否则广播可能收不到。 */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) {
        OverlayService.ensureRunning(ctx)
        WsClient.ensureConnected(ctx)
    }
}
