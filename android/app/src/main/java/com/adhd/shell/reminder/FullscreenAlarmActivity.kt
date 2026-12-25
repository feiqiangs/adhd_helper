package com.adhd.shell.reminder

import android.app.KeyguardManager
import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.Ringtone
import android.media.RingtoneManager
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.os.VibrationEffect
import android.os.Vibrator
import android.util.Log
import android.view.WindowManager
import android.widget.Button
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import com.adhd.shell.MainActivity
import com.adhd.shell.R

/**
 * 锁屏全屏强提醒：点亮屏幕、显示在锁屏之上、响铃+震动。
 * 点击统一回到待办列表（与产品方案「提醒点击去向统一」一致）。
 */
class FullscreenAlarmActivity : AppCompatActivity() {
    companion object {
        const val EXTRA_TITLE = "title"
        const val EXTRA_BODY = "body"
        const val EXTRA_ID = "id"
        const val EXTRA_TASK_ID = "task_id"
        const val EXTRA_KIND = "kind"
        const val KIND_REMINDER = "reminder"
        const val KIND_NUDGE = "nudge"
    }

    private var wakeLock: PowerManager.WakeLock? = null
    private var ringtone: Ringtone? = null
    private var ringing = false
    private var alarmId: String = ""
    private var alarmKind: String = KIND_REMINDER
    private var taskId: Int? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_fullscreen_alarm)

        alarmId = intent.getStringExtra(EXTRA_ID) ?: "alarm"
        alarmKind = intent.getStringExtra(EXTRA_KIND) ?: KIND_REMINDER
        taskId = intent.getIntExtra(EXTRA_TASK_ID, -1).takeIf { it > 0 }
        val title = intent.getStringExtra(EXTRA_TITLE) ?: getString(R.string.alarm_title)
        val body = intent.getStringExtra(EXTRA_BODY) ?: ""

        findViewById<TextView>(R.id.alarmTitle).text = title
        findViewById<TextView>(R.id.alarmBody).text = body

        // 锁屏之上显示 + 点亮屏幕（API 27+ 用 window 标志）
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O_MR1) {
            setShowWhenLocked(true)
            setTurnScreenOn(true)
        } else {
            @Suppress("DEPRECATION")
            window.addFlags(
                WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or
                    WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON or
                    WindowManager.LayoutParams.FLAG_DISMISS_KEYGUARD
            )
        }
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        // API 26+ 请求解锁（用户仍可取消；不是强制绕过密码）
        val kgm = getSystemService(Context.KEYGUARD_SERVICE) as KeyguardManager
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && kgm.isKeyguardLocked) {
            kgm.requestDismissKeyguard(this, null)
        }

        acquireWakeLock()
        startRinging()

        findViewById<Button>(R.id.btnGoto).setOnClickListener {
            acknowledgeAlarm()
            gotoHomeAndTodo()
        }
        findViewById<Button>(R.id.btnSnooze).setOnClickListener {
            stopRinging()
            AlarmReceiver.schedule(this, alarmId, title, body, taskId, delayMinutes = 10)
            finish()
        }
        findViewById<Button>(R.id.btnDismiss).setOnClickListener {
            stopRinging()
            acknowledgeAlarm()
            finish()
        }
    }

    private fun acquireWakeLock() {
        val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
        @Suppress("DEPRECATION")
        wakeLock = pm.newWakeLock(
            PowerManager.SCREEN_BRIGHT_WAKE_LOCK or PowerManager.ACQUIRE_CAUSES_WAKEUP,
            "adhd:alarm_activity"
        ).apply { acquire(60 * 1000L) }
    }

    private fun startRinging() {
        if (ringing) return
        ringing = true
        try {
            val uri = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM)
                ?: RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION)
            ringtone = RingtoneManager.getRingtone(this, uri)?.apply {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                    audioAttributes = AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_ALARM)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                        .build()
                }
                play()
            }
            val vib = getSystemService(Context.VIBRATOR_SERVICE) as Vibrator
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                vib.vibrate(VibrationEffect.createWaveform(longArrayOf(0, 500, 300, 500), 0))
            } else {
                @Suppress("DEPRECATION")
                vib.vibrate(longArrayOf(0, 500, 300, 500), 0)
            }
        } catch (e: Exception) {
            Log.w("FullscreenAlarm", "ring failed: ${e.message}")
        }
    }

    private fun stopRinging() {
        ringing = false
        try {
            ringtone?.takeIf { it.isPlaying }?.stop()
            (getSystemService(Context.VIBRATOR_SERVICE) as Vibrator).cancel()
        } catch (_: Exception) {}
    }

    private fun acknowledgeAlarm() {
        if (alarmKind == KIND_NUDGE) {
            ReminderEngine.dismissNudge(this)
            return
        }
        ReminderEngine.dismissReminder(this, alarmId)
    }

    private fun gotoHomeAndTodo() {
        stopRinging()
        startActivity(
            Intent(this, MainActivity::class.java).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
                putExtra(MainActivity.EXTRA_GOTO, MainActivity.EXTRA_GOTO_TODO)
            }
        )
        finish()
    }

    override fun onDestroy() {
        stopRinging()
        wakeLock?.let { if (it.isHeld) it.release() }
        super.onDestroy()
    }
}
