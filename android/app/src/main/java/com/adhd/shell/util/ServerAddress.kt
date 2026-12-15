package com.adhd.shell.util

import android.net.Uri
import okhttp3.OkHttpClient
import okhttp3.Request
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLException

/** 把手机上填的地址收成「协议 + 主机 + 端口」，并确认那是这套服务。 */
object ServerAddress {
    fun normalize(raw: String): String? {
        var text = raw.trim()
        if (text.isEmpty()) return null
        if (!text.startsWith("http://") && !text.startsWith("https://")) {
            text = "http://$text"
        }
        val uri = Uri.parse(text)
        val scheme = uri.scheme ?: return null
        if (scheme != "http" && scheme != "https") return null
        val host = uri.host?.takeIf { it.isNotBlank() } ?: return null
        val port = when {
            uri.port != -1 -> ":${uri.port}"
            scheme == "http" -> ":8443"
            else -> ""
        }
        return "$scheme://$host$port"
    }

    /** 成功返回 null。失败返回给用户看的一句话。必须在后台线程调用。 */
    fun probe(base: String): String? {
        val client = OkHttpClient.Builder()
            .connectTimeout(8, TimeUnit.SECONDS)
            .readTimeout(8, TimeUnit.SECONDS)
            .callTimeout(12, TimeUnit.SECONDS)
            .build()
        val request = Request.Builder().url(base.trimEnd('/') + "/health").get().build()
        return try {
            client.newCall(request).execute().use { resp ->
                val body = resp.body?.string().orEmpty()
                if (resp.isSuccessful && body.contains("\"ok\"")) null
                else "这个地址有响应，但不是专注一下的服务"
            }
        } catch (_: SSLException) {
            "证书校验失败。还没配域名证书时，请用 http://phaedon.ltd:8443"
        } catch (_: Exception) {
            "连不上这个地址。请检查 IP、端口，以及云服务器安全组是否放行。"
        }
    }
}
