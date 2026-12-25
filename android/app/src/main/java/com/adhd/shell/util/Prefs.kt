package com.adhd.shell.util

import android.content.Context

/** 轻量本地配置：服务端地址 + WS 令牌 + 专注状态。
 *  令牌来自 H5 登录后经 JS Bridge 传入（服务端把 token 也放进了登录响应体）。
 *  注意：这里存的是短期有效的访问令牌，不是隐私合规级方案，第一版从轻。 */
object Prefs {
    private const val NAME = "adhd_shell_prefs"
    private const val K_SERVER = "server_base"
    private const val K_TOKEN = "access_token"
    private const val K_FOCUS_UNTIL = "focus_until_ms"
    private const val K_QUIET_ENABLED = "quiet_enabled"
    private const val K_REST_ACTIVE = "rest_session_active"
    private const val K_REST_URL = "rest_return_url"
    private const val K_REST_HISTORY = "rest_history_held"
    private const val K_REST_MINUTES = "rest_last_minutes"
    private const val K_REST_STARTED = "rest_started_at_ms"
    private const val K_SESSION_BRIDGE = "session_bridge_json"
    private const val K_PENDING_FOCUS = "pending_focus_sessions_json"
    private const val K_LOCAL_REST_ACKS = "local_rest_acks_json"
    private const val K_REST_REMOTE_LOGGED = "rest_remote_logged"
    private const val K_REST_SITES = "rest_sites_local"
    private const val K_ORB_ENABLED = "orb_enabled"
    private const val K_ORB_X = "orb_x"
    private const val K_ORB_Y = "orb_y"
    private const val K_ORB_SIDE = "orb_side"
    private const val K_DISMISSED_NUDGES = "dismissed_nudge_ids"
    private const val K_ACTIVE_NUDGE = "active_nudge_id"
    private const val K_DISMISSED_REMINDERS = "dismissed_reminder_ids"
    private const val K_ACTIVE_REMINDER = "active_reminder_id"

    private fun sp(ctx: Context) = ctx.applicationContext.getSharedPreferences(NAME, Context.MODE_PRIVATE)

    /** 用户在手机上保存过的地址。没填过就是 null，不能拿模拟器地址冒充。 */
    fun savedServer(ctx: Context): String? =
        sp(ctx).getString(K_SERVER, null)?.trim()?.trimEnd('/')?.takeIf { it.isNotEmpty() }

    fun getServer(ctx: Context, default: String): String =
        savedServer(ctx) ?: default

    fun setServer(ctx: Context, url: String) {
        sp(ctx).edit().putString(K_SERVER, url.trimEnd('/')).apply()
    }

    fun getToken(ctx: Context): String? = sp(ctx).getString(K_TOKEN, null)
    fun setToken(ctx: Context, token: String) = sp(ctx).edit().putString(K_TOKEN, token).apply()
    fun clearToken(ctx: Context) = sp(ctx).edit().remove(K_TOKEN).apply()

    /** 专注截止时间戳（毫秒）；0 表示当前不在专注。 */
    fun getFocusUntil(ctx: Context): Long = sp(ctx).getLong(K_FOCUS_UNTIL, 0L)
    fun setFocusUntil(ctx: Context, untilMs: Long) =
        sp(ctx).edit().putLong(K_FOCUS_UNTIL, untilMs).apply()

    fun inFocus(ctx: Context): Boolean = getFocusUntil(ctx) > System.currentTimeMillis()

    fun quietEnabled(ctx: Context): Boolean = sp(ctx).getBoolean(K_QUIET_ENABLED, true)
    fun setQuietEnabled(ctx: Context, enabled: Boolean) =
        sp(ctx).edit().putBoolean(K_QUIET_ENABLED, enabled).apply()

    /** 休息计时进行中。用来决定要不要记住这段时间里打开的网页。 */
    fun isRestSessionActive(ctx: Context): Boolean = sp(ctx).getBoolean(K_REST_ACTIVE, false)
    fun setRestSessionActive(ctx: Context, active: Boolean) =
        sp(ctx).edit().putBoolean(K_REST_ACTIVE, active).apply()

    /** 这次休息里最后打开的外链。返回工作时清掉；延迟休息不再靠它切页。 */
    fun getRestReturnUrl(ctx: Context): String? = sp(ctx).getString(K_REST_URL, null)?.takeIf { it.isNotBlank() }
    fun setRestReturnUrl(ctx: Context, url: String?) {
        val edit = sp(ctx).edit()
        if (url.isNullOrBlank()) edit.remove(K_REST_URL) else edit.putString(K_REST_URL, url)
        edit.apply()
    }

    /** 到点被拉回应用时，网页还留在 WebView 历史里，可以 goBack 回去。 */
    fun restHistoryHeld(ctx: Context): Boolean = sp(ctx).getBoolean(K_REST_HISTORY, false)
    fun setRestHistoryHeld(ctx: Context, held: Boolean) =
        sp(ctx).edit().putBoolean(K_REST_HISTORY, held).apply()

    /** 最近一次休息时长，壳内「延迟休息」按这个重开。 */
    fun getRestLastMinutes(ctx: Context): Int = sp(ctx).getInt(K_REST_MINUTES, 5).coerceIn(1, 180)
    fun setRestLastMinutes(ctx: Context, minutes: Int) =
        sp(ctx).edit().putInt(K_REST_MINUTES, minutes.coerceIn(1, 180)).apply()

    /** 当前这段休息的开始时间。到点上报和延迟重开都靠它。 */
    fun getRestStartedAt(ctx: Context): Long = sp(ctx).getLong(K_REST_STARTED, 0L)
    fun setRestStartedAt(ctx: Context, startedAtMs: Long) =
        sp(ctx).edit().putLong(K_REST_STARTED, startedAtMs).apply()

    /**
     * 外链上处理完休息到点后，回到 /app 时交给 H5 的指令。
     * JSON：action=resume|finish_silent，附带 kind/minutes/startedAt/endsAt。
     */
    fun getSessionBridge(ctx: Context): String? =
        sp(ctx).getString(K_SESSION_BRIDGE, null)?.takeIf { it.isNotBlank() }
    fun setSessionBridge(ctx: Context, json: String?) {
        val edit = sp(ctx).edit()
        if (json.isNullOrBlank()) edit.remove(K_SESSION_BRIDGE) else edit.putString(K_SESSION_BRIDGE, json)
        edit.apply()
    }

    /** 外链结账时壳已 POST 成功：H5 再 finish 时跳过远程，避免双记。 */
    fun restRemoteLogged(ctx: Context): Boolean = sp(ctx).getBoolean(K_REST_REMOTE_LOGGED, false)
    fun setRestRemoteLogged(ctx: Context, logged: Boolean) =
        sp(ctx).edit().putBoolean(K_REST_REMOTE_LOGGED, logged).apply()
    fun consumeRestRemoteLogged(ctx: Context): Boolean {
        val v = restRemoteLogged(ctx)
        if (v) setRestRemoteLogged(ctx, false)
        return v
    }

    fun getPendingFocusSessions(ctx: Context): org.json.JSONArray {
        val raw = sp(ctx).getString(K_PENDING_FOCUS, null) ?: return org.json.JSONArray()
        return try {
            org.json.JSONArray(raw)
        } catch (_: Exception) {
            org.json.JSONArray()
        }
    }

    fun setPendingFocusSessions(ctx: Context, arr: org.json.JSONArray) {
        sp(ctx).edit().putString(K_PENDING_FOCUS, arr.toString()).apply()
    }

    fun appendPendingFocusSession(ctx: Context, row: org.json.JSONObject) {
        val arr = getPendingFocusSessions(ctx)
        arr.put(row)
        setPendingFocusSessions(ctx, arr)
    }

    /** 外链结账后给 H5 补本地休息统计（历史页读本地 ledger）。 */
    fun appendLocalRestAck(ctx: Context, row: org.json.JSONObject) {
        val arr = getLocalRestAcks(ctx)
        arr.put(row)
        sp(ctx).edit().putString(K_LOCAL_REST_ACKS, arr.toString()).apply()
    }

    fun getLocalRestAcks(ctx: Context): org.json.JSONArray {
        val raw = sp(ctx).getString(K_LOCAL_REST_ACKS, null) ?: return org.json.JSONArray()
        return try {
            org.json.JSONArray(raw)
        } catch (_: Exception) {
            org.json.JSONArray()
        }
    }

    fun consumeLocalRestAcks(ctx: Context): org.json.JSONArray {
        val arr = getLocalRestAcks(ctx)
        sp(ctx).edit().remove(K_LOCAL_REST_ACKS).apply()
        return arr
    }

    /** 休息区收藏。键不存在表示还没在这台手机上建立本地列表。 */
    fun hasRestSites(ctx: Context): Boolean = sp(ctx).contains(K_REST_SITES)
    fun getRestSitesJson(ctx: Context): String = sp(ctx).getString(K_REST_SITES, "[]") ?: "[]"
    fun setRestSitesJson(ctx: Context, json: String) =
        sp(ctx).edit().putString(K_REST_SITES, json).apply()

    /** 灵动球默认开启；长按收起后关掉，权限页可再打开。 */
    fun orbEnabled(ctx: Context): Boolean = sp(ctx).getBoolean(K_ORB_ENABLED, true)
    fun setOrbEnabled(ctx: Context, enabled: Boolean) =
        sp(ctx).edit().putBoolean(K_ORB_ENABLED, enabled).apply()

    fun getOrbX(ctx: Context): Int = sp(ctx).getInt(K_ORB_X, Int.MIN_VALUE)
    fun getOrbY(ctx: Context): Int = sp(ctx).getInt(K_ORB_Y, Int.MIN_VALUE)
    fun getOrbSide(ctx: Context): String = sp(ctx).getString(K_ORB_SIDE, "right") ?: "right"
    fun setOrbPosition(ctx: Context, x: Int, y: Int, side: String) {
        sp(ctx).edit()
            .putInt(K_ORB_X, x)
            .putInt(K_ORB_Y, y)
            .putString(K_ORB_SIDE, side)
            .apply()
    }

    fun activeNudgeId(ctx: Context): String = sp(ctx).getString(K_ACTIVE_NUDGE, "") ?: ""
    fun setActiveNudgeId(ctx: Context, id: String) =
        sp(ctx).edit().putString(K_ACTIVE_NUDGE, id).apply()

    fun dismissedNudgeIds(ctx: Context): String =
        sp(ctx).getString(K_DISMISSED_NUDGES, "") ?: ""

    fun isNudgeDismissed(ctx: Context, id: String): Boolean {
        if (id.isBlank()) return false
        val raw = sp(ctx).getString(K_DISMISSED_NUDGES, "") ?: ""
        return raw.split(',').any { it == id }
    }

    fun markNudgeDismissed(ctx: Context, id: String) {
        if (id.isBlank()) return
        val kept = ((sp(ctx).getString(K_DISMISSED_NUDGES, "") ?: "")
            .split(',')
            .filter { it.isNotBlank() && it != id } + id)
            .takeLast(20)
        sp(ctx).edit()
            .putString(K_DISMISSED_NUDGES, kept.joinToString(","))
            .putString(K_ACTIVE_NUDGE, "")
            .apply()
    }

    fun activeReminderId(ctx: Context): String = sp(ctx).getString(K_ACTIVE_REMINDER, "") ?: ""
    fun setActiveReminderId(ctx: Context, id: String) =
        sp(ctx).edit().putString(K_ACTIVE_REMINDER, id).apply()

    fun dismissedReminderIds(ctx: Context): String =
        sp(ctx).getString(K_DISMISSED_REMINDERS, "") ?: ""

    fun isReminderDismissed(ctx: Context, id: String): Boolean {
        if (id.isBlank()) return false
        val raw = sp(ctx).getString(K_DISMISSED_REMINDERS, "") ?: ""
        return raw.split(',').any { it == id }
    }

    fun markReminderDismissed(ctx: Context, id: String) {
        if (id.isBlank()) return
        val kept = ((sp(ctx).getString(K_DISMISSED_REMINDERS, "") ?: "")
            .split(',')
            .filter { it.isNotBlank() && it != id } + id)
            .takeLast(40)
        sp(ctx).edit()
            .putString(K_DISMISSED_REMINDERS, kept.joinToString(","))
            .putString(K_ACTIVE_REMINDER, "")
            .apply()
    }
}
