package com.adhd.shell.sync

import android.content.Context
import android.util.Log
import com.adhd.shell.BuildConfig
import com.adhd.shell.util.Prefs
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.concurrent.TimeUnit

/** 告诉服务端：强制通知已经展示，可以清掉 pending。 */
object NudgeAck {
    private const val TAG = "NudgeAck"
    private val client = OkHttpClient.Builder()
        .connectTimeout(8, TimeUnit.SECONDS)
        .readTimeout(8, TimeUnit.SECONDS)
        .build()

    fun ackAsync(ctx: Context, nudgeId: String) {
        val id = nudgeId.toIntOrNull() ?: return
        if (id <= 0) return
        val app = ctx.applicationContext
        Thread({
            try {
                val token = Prefs.getToken(app)?.takeIf { it.isNotBlank() } ?: return@Thread
                val base = Prefs.getServer(app, BuildConfig.SERVER_BASE_URL).trimEnd('/')
                if (base.isBlank()) return@Thread
                val req = Request.Builder()
                    .url("$base/api/v1/nudges/$id/ack")
                    .addHeader("Authorization", "Bearer $token")
                    .post(ByteArray(0).toRequestBody(null))
                    .build()
                client.newCall(req).execute().use { resp ->
                    Log.d(TAG, "ack $id → ${resp.code}")
                }
            } catch (e: Exception) {
                Log.w(TAG, "ack failed: ${e.message}")
            }
        }, "nudge-ack").start()
    }
}
