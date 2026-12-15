package com.adhd.shell.sync

import android.content.Context
import android.util.Log
import com.adhd.shell.BuildConfig
import com.adhd.shell.util.Prefs
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.util.concurrent.TimeUnit

/**
 * 把专注/休息会话报到服务端。外链上 H5 已卸掉，到点只能由壳直接 POST。
 * 失败的会进本地队列，回到站内或下次启动再刷。
 */
object FocusSessionSync {
    private const val TAG = "FocusSessionSync"
    private val jsonType = "application/json; charset=utf-8".toMediaType()
    private val client = OkHttpClient.Builder()
        .connectTimeout(12, TimeUnit.SECONDS)
        .readTimeout(12, TimeUnit.SECONDS)
        .build()

    /** 休息到点：先入队再异步刷；成功后 H5 用 restRemoteLogged 跳过二次 POST。 */
    fun enqueueRestSegment(ctx: Context, minutes: Int, startedAtMs: Long, endedAtMs: Long) {
        val mins = minutes.coerceIn(1, 180)
        val ended = if (endedAtMs > 0) endedAtMs else System.currentTimeMillis()
        val started = if (startedAtMs > 0 && startedAtMs < ended) {
            startedAtMs
        } else {
            ended - mins * 60_000L
        }
        val row = JSONObject()
            .put("kind", "rest")
            .put("duration_s", mins * 60)
            .put("started_at", Instant.ofEpochMilli(started).toString())
            .put("ended_at", Instant.ofEpochMilli(ended).toString())
        Prefs.appendPendingFocusSession(ctx, row)
        Prefs.appendLocalRestAck(ctx, row)
        Prefs.setRestRemoteLogged(ctx, true) // 远程由壳负责；H5 只记本地，避免双报
        flushAsync(ctx)
    }

    fun flushAsync(ctx: Context) {
        val app = ctx.applicationContext
        Thread({ flush(app) }, "focus-session-flush").start()
    }

    @Synchronized
    fun flush(ctx: Context) {
        val token = Prefs.getToken(ctx)?.takeIf { it.isNotBlank() } ?: return
        val base = Prefs.getServer(ctx, BuildConfig.SERVER_BASE_URL).trimEnd('/')
        if (base.isBlank()) return
        val pending = Prefs.getPendingFocusSessions(ctx)
        if (pending.length() == 0) return
        val remain = JSONArray()
        for (i in 0 until pending.length()) {
            val row = pending.optJSONObject(i) ?: continue
            if (!postOne(base, token, row)) remain.put(row)
        }
        Prefs.setPendingFocusSessions(ctx, remain)
        if (remain.length() > 0) {
            Log.w(TAG, "pending focus sessions left: ${remain.length()}")
        }
    }

    private fun postOne(base: String, token: String, row: JSONObject): Boolean {
        return try {
            val body = row.toString().toRequestBody(jsonType)
            val req = Request.Builder()
                .url("$base/api/v1/focus/sessions")
                .addHeader("Authorization", "Bearer $token")
                .addHeader("Content-Type", "application/json")
                .post(body)
                .build()
            client.newCall(req).execute().use { resp ->
                if (resp.isSuccessful) {
                    true
                } else {
                    Log.w(TAG, "log session HTTP ${resp.code}")
                    false
                }
            }
        } catch (e: Exception) {
            Log.w(TAG, "log session failed: ${e.message}")
            false
        }
    }
}
