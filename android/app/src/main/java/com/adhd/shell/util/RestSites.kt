package com.adhd.shell.util

import android.content.Context
import android.net.Uri
import org.json.JSONArray
import org.json.JSONObject

/** 休息区收藏只存在这台手机上，不回写服务器。 */
object RestSites {
    const val MAX_URL_BYTES = 2048
    const val MAX_NAME_CHARS = 10
    private const val MAX_SITES = 20

    data class Site(val url: String, val name: String)

    sealed class Toggle {
        data class Saved(val urls: Set<String>) : Toggle()
        data class Removed(val urls: Set<String>) : Toggle()
        data object Full : Toggle()
        data class Failed(val message: String) : Toggle()
    }

    /** 和页面同一套收法：首页只留源，文档页保留路径。 */
    fun normalize(raw: String): String? {
        val text = raw.trim()
        if (text.isEmpty()) return null
        val withScheme = if (text.startsWith("http://") || text.startsWith("https://")) text else "https://$text"
        val uri = Uri.parse(withScheme)
        val scheme = uri.scheme ?: return null
        if (scheme != "http" && scheme != "https") return null
        val host = uri.host?.takeIf { it.isNotBlank() && "." in it && " " !in it } ?: return null
        val path = uri.path ?: ""
        if ((path.isEmpty() || path == "/") && uri.query.isNullOrEmpty() && uri.fragment.isNullOrEmpty()) {
            val port = if (uri.port > 0) ":${uri.port}" else ""
            return "$scheme://$host$port"
        }
        return withScheme
    }

    fun ready(ctx: Context): Boolean = Prefs.hasRestSites(ctx)

    fun savedUrls(ctx: Context): Set<String> =
        list(ctx).mapNotNull { normalize(it.url) }.toSet()

    fun toJson(ctx: Context): String = encode(list(ctx))

    fun replace(ctx: Context, raw: String) {
        val next = parse(raw).mapNotNull { present(it.url, it.name) }.take(MAX_SITES)
        Prefs.setRestSitesJson(ctx, encode(next))
    }

    fun toggle(ctx: Context, pageUrl: String, title: String?): Toggle {
        val url = normalize(pageUrl) ?: return Toggle.Failed("这个页面没法收藏")
        if (url.toByteArray(Charsets.UTF_8).size > MAX_URL_BYTES) {
            return Toggle.Failed("这个网址超过 2048 字节，没法收藏")
        }
        if (Prefs.getToken(ctx).isNullOrBlank()) return Toggle.Failed("请先登录后再收藏")
        val current = list(ctx).toMutableList()
        val existing = current.indexOfFirst { normalize(it.url) == url }
        val removed = existing >= 0
        if (removed) {
            current.removeAt(existing)
        } else if (current.size >= MAX_SITES) {
            return Toggle.Full
        } else {
            val site = present(url, title) ?: return Toggle.Failed("这个页面没法收藏")
            current.add(site)
        }
        Prefs.setRestSitesJson(ctx, encode(current))
        val urls = current.mapNotNull { normalize(it.url) }.toSet()
        return if (removed) Toggle.Removed(urls) else Toggle.Saved(urls)
    }

    private fun list(ctx: Context): List<Site> = parse(Prefs.getRestSitesJson(ctx))

    private fun present(url: String, title: String?): Site? {
        val normalized = normalize(url) ?: return null
        if (normalized.toByteArray(Charsets.UTF_8).size > MAX_URL_BYTES) return null
        return Site(normalized, clipName(title, normalized))
    }

    private fun clipName(title: String?, url: String): String {
        val host = Uri.parse(url).host?.removePrefix("www.").orEmpty().ifBlank { "链接" }
        val text = title?.trim()?.replace(Regex("\\s+"), " ").orEmpty()
        val picked = if (text.isEmpty() || text.startsWith("http://") || text.startsWith("https://")) host else text
        return clipChars(picked, MAX_NAME_CHARS)
    }

    private fun clipChars(text: String, max: Int): String {
        var count = 0
        var end = 0
        val points = text.codePoints().iterator()
        while (points.hasNext() && count < max) {
            end += Character.charCount(points.nextInt())
            count++
        }
        return text.substring(0, end)
    }

    private fun encode(sites: List<Site>): String {
        val array = JSONArray()
        sites.forEach { site ->
            array.put(JSONObject().put("url", site.url).put("name", site.name))
        }
        return array.toString()
    }

    private fun parse(raw: String): List<Site> {
        val array = try {
            JSONArray(raw.ifBlank { "[]" })
        } catch (_: Exception) {
            JSONArray()
        }
        val sites = mutableListOf<Site>()
        for (i in 0 until array.length()) {
            val item = array.optJSONObject(i) ?: continue
            val url = item.optString("url")
            if (url.isBlank()) continue
            sites.add(Site(url, item.optString("name")))
        }
        return sites
    }
}
