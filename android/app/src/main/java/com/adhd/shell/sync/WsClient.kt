package com.adhd.shell.sync

import android.content.Context
import android.util.Log
import com.adhd.shell.BuildConfig
import com.adhd.shell.reminder.ReminderEngine
import com.adhd.shell.reminder.ReminderRequest
import com.adhd.shell.util.Prefs
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlin.coroutines.resume
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/**
 * 与服务端 /ws 的长连接：接收任务变更与提醒推送。
 * - 心跳 ping/pong、断线指数退避重连（呼应方案「长连接为主 + 本地缓存兜底」）
 * - reminder 事件 → ReminderEngine；task_updated → 通知 WebView 刷新
 */
object WsClient {
    private const val TAG = "WsClient"
    private val client = OkHttpClient.Builder()
        .pingInterval(25, TimeUnit.SECONDS)
        .readTimeout(0, TimeUnit.MILLISECONDS) // WS 长连接不因空闲断开
        .build()

    private var ws: WebSocket? = null
    private var job: Job? = null
    private var retry = 0
    @Volatile private var stopped = true
    private var onEvent: ((String, JSONObject) -> Unit)? = null

    fun ensureConnected(ctx: Context) {
        if (job?.isActive == true) return
        stopped = false
        retry = 0
        val app = ctx.applicationContext
        job = CoroutineScope(Dispatchers.IO).launch { loop(app) }
    }

    fun setEventListener(listener: (event: String, payload: JSONObject) -> Unit) {
        onEvent = listener
    }

    fun disconnect() {
        stopped = true
        ws?.cancel()
        job?.cancel()
    }

    private suspend fun loop(ctx: Context) {
        while (!stopped) {
            val token = Prefs.getToken(ctx)
            if (token.isNullOrBlank()) return
            // http->ws / https->wss（Kotlin replace 是字面替换，不是正则）
            val base = Prefs.getServer(ctx, BuildConfig.SERVER_BASE_URL)
                .replace("https://", "wss://")
                .replace("http://", "ws://")
            val req = Request.Builder().url("$base/ws?token=$token").build()
            Log.d(TAG, "connecting")
            val closed = CompletableDeferred<Unit>()
            var socket: WebSocket? = null
            val connected = kotlinx.coroutines.suspendCancellableCoroutine<Boolean> { cont ->
                val listener = object : WebSocketListener() {
                    override fun onOpen(webSocket: WebSocket, response: Response) {
                        retry = 0
                        if (cont.isActive) cont.resume(true) {}
                    }
                    override fun onMessage(webSocket: WebSocket, text: String) = handleMessage(ctx, text)
                    override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                        Log.w(TAG, "ws failure: ${t.message}")
                        if (ws === webSocket) ws = null
                        if (cont.isActive) cont.resume(false) {}
                        else closed.complete(Unit)
                    }
                    override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                        Log.d(TAG, "ws closed: $code")
                        if (ws === webSocket) ws = null
                        closed.complete(Unit)
                    }
                }
                socket = client.newWebSocket(req, listener)
                ws = socket
                cont.invokeOnCancellation { runCatching { socket?.cancel() } }
            }
            try {
                // 连着就停在这里，直到对方断开或本机取消。不再每秒醒一次。
                if (connected && !stopped) closed.await()
            } finally {
                socket?.cancel()
                if (ws === socket) ws = null
            }
            if (!stopped) {
                val backoff = minOf(1000L * (1 shl retry.coerceAtMost(5)), 30_000L)
                retry++
                delay(backoff)
            }
        }
    }

    private fun handleMessage(ctx: Context, text: String) {
        try {
            val msg = JSONObject(text)
            val event = msg.optString("event", "")
            val payload = msg.optJSONObject("payload") ?: JSONObject()
            onEvent?.invoke(event, payload)
            when (event) {
                "reminder" -> {
                    // 站内页由 H5 自己弹；外链/后台走原生，避免叠两层。
                    if (ReminderEngine.shouldDeferToInAppUi()) {
                        Log.d(TAG, "in-app UI active, skip native reminder for ${payload.optString("id")}")
                    } else {
                        ReminderEngine.handle(
                            ctx,
                            ReminderRequest(
                                id = payload.optString("id", "ws-${System.currentTimeMillis()}"),
                                title = "任务提醒",
                                body = payload.optString("content", "该看看待办啦"),
                                taskId = payload.optInt("task_id", -1).takeIf { it > 0 },
                                strong = true,
                                snoozeCount = payload.optInt("snooze_count", 0),
                            ),
                        )
                    }
                }
                "rest_nudge" -> {
                    // 专注计时：原生统一顺延。站内非专注由 H5 弹；外链/后台由壳弹。
                    val text = payload.optString("content", "").ifBlank { "回到电脑上看看" }
                    val id = payload.optString("id", "nudge-${System.currentTimeMillis()}")
                    if (Prefs.inFocus(ctx)) {
                        ReminderEngine.handleNudge(ctx, id, text)
                    } else if (ReminderEngine.shouldDeferToInAppUi()) {
                        Log.d(TAG, "in-app UI active, H5 handles rest_nudge $id")
                    } else {
                        ReminderEngine.handleNudge(ctx, id, text)
                    }
                }
                "task_updated", "task_deleted" -> {
                    // H5 有自己的 WS 与同步；原生层只需在收到时确保悬浮服务在
                    onEvent?.invoke("refresh_hint", payload)
                }
            }
        } catch (e: Exception) {
            Log.w(TAG, "bad ws message: ${e.message}")
        }
    }
}
