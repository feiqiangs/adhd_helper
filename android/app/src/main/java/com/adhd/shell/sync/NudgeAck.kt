package com.adhd.shell.sync

import android.content.Context
import android.util.Log
import com.adhd.shell.BuildConfig
import com.adhd.shell.util.Prefs
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/** 强制通知：确认已处理，并在需要时补拉 pending。 */
object NudgeAck {
    private const val TAG = "NudgeAck"
    private val client = OkHttpClient.Builder()
        .connectTimeout(8, TimeUnit.SECONDS)
        .readTimeout(8, TimeUnit.SECONDS)
        .build()

    fun parseId(raw: String): Int? {
        val n = raw.trim().toIntOrNull() ?: return null
        return n.takeIf { it > 0 }
    }

    fun ackAsync(ctx: Context, nudgeId: String) {
        val id = parseId(nudgeId) ?: return
        val app = ctx.applicationContext
        Thread({ ackWithRetry(app, id) }, "nudge-ack").start()
    }

    fun dismissAndAck(ctx: Context, nudgeId: String) {
        if (nudgeId.isBlank()) return
        Prefs.markNudgeDismissed(ctx, nudgeId)
        ackAsync(ctx, nudgeId)
    }

    /** 回到前台时：已点过的补 ack；未处理的再呈现一次。 */
    fun syncPendingAsync(ctx: Context) {
        val app = ctx.applicationContext
        Thread({
            val nudge = fetchPending(app) ?: return@Thread
            val id = nudge.optInt("id", 0)
            val text = nudge.optString("content", "")
            if (id <= 0) return@Thread
            val sid = id.toString()
            if (Prefs.isNudgeDismissed(app, sid)) {
                ackWithRetry(app, id)
                return@Thread
            }
            com.adhd.shell.reminder.ReminderEngine.handleNudge(app, sid, text)
        }, "nudge-pending").start()
    }

    private fun ackWithRetry(ctx: Context, id: Int) {
        repeat(3) { attempt ->
            if (postAck(ctx, id)) return
            try {
                Thread.sleep(400L * (attempt + 1))
            } catch (_: InterruptedException) {
                return
            }
        }
    }

    private fun postAck(ctx: Context, id: Int): Boolean {
        return try {
            val token = Prefs.getToken(ctx)?.takeIf { it.isNotBlank() } ?: return false
            val base = Prefs.getServer(ctx, BuildConfig.SERVER_BASE_URL).trimEnd('/')
            if (base.isBlank()) return false
            val req = Request.Builder()
                .url("$base/api/v1/nudges/$id/ack")
                .addHeader("Authorization", "Bearer $token")
                .post(ByteArray(0).toRequestBody(null))
                .build()
            client.newCall(req).execute().use { resp ->
                Log.d(TAG, "ack $id → ${resp.code}")
                resp.isSuccessful
            }
        } catch (e: Exception) {
            Log.w(TAG, "ack failed: ${e.message}")
            false
        }
    }

    private fun fetchPending(ctx: Context): JSONObject? {
        return try {
            val token = Prefs.getToken(ctx)?.takeIf { it.isNotBlank() } ?: return null
            val base = Prefs.getServer(ctx, BuildConfig.SERVER_BASE_URL).trimEnd('/')
            if (base.isBlank()) return null
            val req = Request.Builder()
                .url("$base/api/v1/nudges/pending")
                .addHeader("Authorization", "Bearer $token")
                .get()
                .build()
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                val body = resp.body?.string().orEmpty()
                val root = JSONObject(body)
                if (root.isNull("nudge")) null else root.optJSONObject("nudge")
            }
        } catch (e: Exception) {
            Log.w(TAG, "pending failed: ${e.message}")
            null
        }
    }
}
