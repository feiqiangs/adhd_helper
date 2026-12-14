package com.adhd.shell.reminder

import java.util.Calendar

/** 静默期（硬约束，与服务端一致）：21:00 后、10:00 前、12:00-14:00。
 *  静默期内不弹强提醒，改为静默通知，等静默期结束后再补呈现。 */
object QuietHours {
    data class Window(val startHour: Int, val endHour: Int)

    // start > end 表示跨午夜（如 21:00-10:00）
    private val WINDOWS = listOf(
        Window(21, 10), // 晚上9点 → 次日10点
        Window(12, 14), // 午休
    )

    fun isQuiet(calendar: Calendar): Boolean {
        val h = calendar.get(Calendar.HOUR_OF_DAY)
        return WINDOWS.any { w ->
            if (w.startHour > w.endHour) {
                h >= w.startHour || h < w.endHour
            } else {
                h >= w.startHour && h < w.endHour
            }
        }
    }

    fun isQuietNow(): Boolean = isQuiet(Calendar.getInstance())
}
