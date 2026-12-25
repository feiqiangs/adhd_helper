package com.adhd.shell.reminder

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build
import android.util.Log
import java.util.Calendar

/**
 * 精确闹钟到点触发：交给 ReminderEngine 决定强提醒/静默。
 * 也负责「推迟10分钟」的重新调度。
 */
class AlarmReceiver : BroadcastReceiver() {
    companion object {
        const val EXTRA_ID = "alarm_id"
        const val EXTRA_TITLE = "alarm_title"
        const val EXTRA_BODY = "alarm_body"
        const val EXTRA_TASK_ID = "alarm_task_id"
        const val EXTRA_SNOOZE = "alarm_snooze"

        /** 安排一条精确提醒。delayMinutes=0 表示按 triggerAtMs。 */
        fun schedule(
            ctx: Context,
            id: String,
            title: String,
            body: String,
            taskId: Int?,
            triggerAtMs: Long = 0L,
            delayMinutes: Int = 0,
        ) {
            val am = ctx.getSystemService(Context.ALARM_SERVICE) as AlarmManager
            val whenMs = if (delayMinutes > 0) {
                System.currentTimeMillis() + delayMinutes * 60_000L
            } else if (triggerAtMs > 0) triggerAtMs else System.currentTimeMillis()

            val intent = Intent(ctx, AlarmReceiver::class.java).apply {
                putExtra(EXTRA_ID, id)
                putExtra(EXTRA_TITLE, title)
                putExtra(EXTRA_BODY, body)
                putExtra(EXTRA_TASK_ID, taskId ?: -1)
                putExtra(EXTRA_SNOOZE, delayMinutes)
            }
            val pi = PendingIntent.getBroadcast(
                ctx, id.hashCode(), intent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && !am.canScheduleExactAlarms()) {
                    // 无精确闹钟权限时退化为粗略闹钟（ proximity：允许少量延迟）
                    am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, whenMs, pi)
                } else {
                    am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, whenMs, pi)
                }
            } catch (e: SecurityException) {
                am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, whenMs, pi)
            }
        }

        fun cancel(ctx: Context, id: String) {
            val am = ctx.getSystemService(Context.ALARM_SERVICE) as AlarmManager
            val intent = Intent(ctx, AlarmReceiver::class.java)
            val pi = PendingIntent.getBroadcast(
                ctx, id.hashCode(), intent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            am.cancel(pi)
            pi.cancel()
        }
    }

    override fun onReceive(ctx: Context, intent: Intent) {
        val title = intent.getStringExtra(EXTRA_TITLE) ?: "该回到待办啦"
        val body = intent.getStringExtra(EXTRA_BODY) ?: ""
        val id = intent.getStringExtra(EXTRA_ID) ?: "alarm-${Calendar.getInstance().timeInMillis}"
        val tid = intent.getIntExtra(EXTRA_TASK_ID, -1).takeIf { it > 0 }
        val snooze = intent.getIntExtra(EXTRA_SNOOZE, 0)

        if (id.startsWith("session:")) {
            ReminderEngine.fireSession(ctx, id.removePrefix("session:"))
            return
        }
        if (com.adhd.shell.util.Prefs.isReminderDismissed(ctx, id)) {
            Log.d("AlarmReceiver", "skip dismissed reminder: $id")
            return
        }

        ReminderEngine.handle(
            ctx,
            ReminderRequest(
                id = id,
                title = title,
                body = body,
                taskId = tid,
                strong = true,
                snoozeCount = snooze,
            ),
        )
        Log.d("AlarmReceiver", "fired: $id")
    }
}
