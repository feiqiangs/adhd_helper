package com.adhd.shell.sync

import android.content.Context
import android.util.Log
import com.adhd.shell.BuildConfig
import com.adhd.shell.util.Prefs
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.concurrent.TimeUnit

/** 普通提醒：用户点掉后告诉服务端 dismissed，避免一直 pending。 */
object ReminderAck {
    private const val TAG = "ReminderAck"
    private val client = OkHttpClient.Builder()
        .connectTimeout(8, TimeUnit.SECONDS)
        .readTimeout(8, TimeUnit.SECONDS)
        .build()

    fun parseId(raw: String): Int? {
        val n = raw.trim().toIntOrNull() ?: return null
        return n.takeIf { it > 0 }
    }

    fun dismissAsync(ctx: Context, reminderId: String) {
        val id = parseId(reminderId) ?: return
        val app = ctx.applicationContext
        Thread({
            repeat(3) { attempt ->
                if (patchDismissed(app, id)) return@Thread
                try {
                    Thread.sleep(400L * (attempt + 1))
                } catch (_: InterruptedException) {
                    return@Thread
                }
            }
        }, "reminder-ack").start()
    }

    private fun patchDismissed(ctx: Context, id: Int): Boolean {
        return try {
            val token = Prefs.getToken(ctx)?.takeIf { it.isNotBlank() } ?: return false
            val base = Prefs.getServer(ctx, BuildConfig.SERVER_BASE_URL).trimEnd('/')
            if (base.isBlank()) return false
            val req = Request.Builder()
                .url("$base/api/v1/reminders/$id?status=dismissed")
                .addHeader("Authorization", "Bearer $token")
                .method("PATCH", ByteArray(0).toRequestBody(null))
                .build()
            client.newCall(req).execute().use { resp ->
                Log.d(TAG, "dismiss $id → ${resp.code}")
                resp.isSuccessful
            }
        } catch (e: Exception) {
            Log.w(TAG, "dismiss failed: ${e.message}")
            false
        }
    }
}
