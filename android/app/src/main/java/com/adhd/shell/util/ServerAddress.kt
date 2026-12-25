package com.adhd.shell.util

import okhttp3.OkHttpClient
import okhttp3.Request
import java.net.IDN
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLException

/** 把手机上填的地址和端口收成「协议 + 主机 + 端口」，并确认那是这套服务。 */
object ServerAddress {
    const val DEFAULT_SCHEME = "http"
    const val DEFAULT_PORT = 8443

    data class Fields(val host: String, val port: String, val scheme: String)

    /** 把已保存的完整地址拆回两个输入框。拆不开时只回填原文。 */
    fun fieldsFromSaved(raw: String): Fields {
        val parsed = parse(raw, portOverride = null)
        if (parsed == null) {
            return Fields(raw.trim(), DEFAULT_PORT.toString(), DEFAULT_SCHEME)
        }
        return Fields(parsed.hostForInput, parsed.port.toString(), parsed.scheme)
    }

    /**
     * 地址栏只收域名或 IP。若用户仍贴进 http://主机:端口，也认。
     * 端口栏为空时：地址里带了端口就用那个，否则 http 用 8443、https 用 443。
     */
    fun normalize(hostRaw: String, portRaw: String): String? {
        val portOverride = portRaw.trim().takeIf { it.isNotEmpty() }
        val parsed = parse(hostRaw, portOverride) ?: return null
        val hostPart = if (parsed.host.contains(':')) "[${parsed.host}]" else parsed.host
        return "${parsed.scheme}://$hostPart:${parsed.port}"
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
            "证书校验失败。还没配域名证书时，请用 http，端口填 8443。"
        } catch (_: Exception) {
            "连不上这个地址。请检查 IP、端口，以及云服务器安全组是否放行。"
        }
    }

    private data class Parsed(
        val scheme: String,
        val host: String,
        val hostForInput: String,
        val port: Int,
    )

    private fun parse(raw: String, portOverride: String?): Parsed? {
        var text = raw.trim()
        if (text.isEmpty()) return null

        var scheme = DEFAULT_SCHEME
        val lower = text.lowercase()
        when {
            lower.startsWith("https://") -> {
                scheme = "https"
                text = text.substring(8)
            }
            lower.startsWith("http://") -> {
                scheme = "http"
                text = text.substring(7)
            }
            lower.contains("://") -> return null
        }

        text = text.substringBefore("/").substringBefore("?").substringBefore("#").trim()
        if (text.isEmpty()) return null

        val host: String
        var embeddedPort: String? = null
        if (text.startsWith("[")) {
            val end = text.indexOf(']')
            if (end <= 1) return null
            host = text.substring(1, end)
            val rest = text.substring(end + 1)
            when {
                rest.isEmpty() -> Unit
                rest.startsWith(":") -> embeddedPort = rest.substring(1)
                else -> return null
            }
        } else if (text.count { it == ':' } == 1) {
            host = text.substringBefore(":")
            embeddedPort = text.substringAfter(":")
        } else {
            host = text
        }

        val cleanHost = cleanHost(host) ?: return null
        val port = resolvePort(portOverride, embeddedPort, scheme) ?: return null
        return Parsed(scheme, cleanHost, cleanHost, port)
    }

    private fun resolvePort(portOverride: String?, embeddedPort: String?, scheme: String): Int? {
        // 地址里自带端口时以地址为准，避免默认 8443 盖住用户贴进来的完整地址。
        val chosen = when {
            !embeddedPort.isNullOrBlank() -> embeddedPort
            !portOverride.isNullOrBlank() -> portOverride
            scheme == "https" -> "443"
            else -> DEFAULT_PORT.toString()
        }
        val port = chosen.toIntOrNull() ?: return null
        return port.takeIf { it in 1..65535 }
    }

    private fun cleanHost(raw: String): String? {
        val host = raw.trim().trimEnd('.').lowercase()
        if (host.isEmpty() || host.any { it.isWhitespace() }) return null
        if (host.contains('/') || host.contains('\\') || host.contains('@')) return null
        if (host.contains(':')) {
            // IPv6：只允许十六进制、冒号和可选的 IPv4 尾段。
            if (!host.matches(Regex("^[0-9a-f:.]+$"))) return null
            return host
        }
        return try {
            val ascii = IDN.toASCII(host)
            if (ascii.isBlank() || ascii.any { it == ' ' }) null else ascii
        } catch (_: Exception) {
            null
        }
    }
}
