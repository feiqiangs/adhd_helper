package com.adhd.shell.permission

import android.Manifest
import android.app.AlarmManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.widget.Button
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import com.adhd.shell.MainActivity
import com.adhd.shell.R
import com.adhd.shell.overlay.OverlayService
import com.adhd.shell.util.Prefs

/** 权限引导：逐项申请悬浮窗/通知/精确闹钟/电池白名单/小米自启动。 */
class PermissionGuideActivity : AppCompatActivity() {
    private val notifLauncher = registerForActivityResult(ActivityResultContracts.RequestPermission()) {}

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_permission_guide)

        findViewById<Button>(R.id.btnOverlay).setOnClickListener {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !Settings.canDrawOverlays(this)) {
                startActivity(Intent(
                    Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                    Uri.parse("package:$packageName"),
                ))
            } else {
                toast("悬浮窗权限已开启")
                OverlayService.ensureRunning(this)
            }
        }

        findViewById<Button>(R.id.btnOrb).setOnClickListener {
            if (!OverlayService.canDraw(this)) {
                toast(getString(R.string.orb_need_overlay))
                startActivity(Intent(
                    Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                    Uri.parse("package:$packageName"),
                ))
                return@setOnClickListener
            }
            Prefs.setOrbEnabled(this, true)
            OverlayService.ensureRunning(this)
            refreshOrbButton()
            toast("灵动球已显示")
        }

        findViewById<Button>(R.id.btnNotification).setOnClickListener {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
                    != PackageManager.PERMISSION_GRANTED
                ) notifLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
                else toast("通知权限已开启")
            } else toast("当前系统无需通知权限申请")
        }

        findViewById<Button>(R.id.btnAlarm).setOnClickListener {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                val am = getSystemService(Context.ALARM_SERVICE) as AlarmManager
                if (!am.canScheduleExactAlarms()) {
                    startActivity(Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, Uri.parse("package:$packageName")))
                } else toast("精确闹钟已开启")
            } else toast("当前系统默认支持精确闹钟")
        }

        findViewById<Button>(R.id.btnBattery).setOnClickListener {
            val pm = getSystemService(Context.POWER_SERVICE) as android.os.PowerManager
            if (!pm.isIgnoringBatteryOptimizations(packageName)) {
                try {
                    startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))
                } catch (_: Exception) {
                    startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
                }
            } else toast("已在电池优化白名单")
        }

        findViewById<Button>(R.id.btnAutostart).setOnClickListener {
            // 小米没有公开的自启动权限 API，跳到应用详情，提示用户手动打开「自启动」
            try {
                val i = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName"))
                startActivity(i)
                toast("请在「自启动」中打开本应用")
            } catch (_: Exception) {
                toast("请在系统设置 → 应用 → 自启动 中手动开启")
            }
        }

        findViewById<Button>(R.id.btnDone).setOnClickListener {
            startActivity(Intent(this, MainActivity::class.java).apply {
                addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            })
            finish()
        }
        refreshOrbButton()
    }

    override fun onResume() {
        super.onResume()
        if (OverlayService.canDraw(this) && Prefs.orbEnabled(this)) {
            OverlayService.ensureRunning(this)
        }
        refreshOrbButton()
    }

    private fun refreshOrbButton() {
        val btn = findViewById<Button>(R.id.btnOrb) ?: return
        val on = OverlayService.canDraw(this) && Prefs.orbEnabled(this)
        btn.text = getString(if (on) R.string.permission_orb_on else R.string.permission_orb_off)
    }

    private fun toast(msg: String) = Toast.makeText(this, msg, Toast.LENGTH_SHORT).show()
}
