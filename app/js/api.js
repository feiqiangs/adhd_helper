/**
 * 类型化 API 客户端封装。
 * - Base URL 同源（/api/v1），凭据走 httpOnly Cookie（credentials: same-origin）
 * - 4xx 不重试；5xx / 网络失败自动重试（最多 3 次，指数退避）
 * - 后端错误映射为可读文案；离线抛 OfflineError
 */
(function (global) {
  'use strict';

  const BASE = '/api/v1';

  class ApiError extends Error {
    constructor(message, { code, status } = {}) {
      super(message);
      this.name = 'ApiError';
      this.code = code;
      this.status = status;
    }
  }
  class OfflineError extends Error {
    constructor() {
      super('当前离线，已保存到本地，恢复后会自动同步');
      this.name = 'OfflineError';
    }
  }

  const FRIENDLY = {
    // UNAUTHORIZED：保留服务端原文（如「用户名或密码错误」「请先登录」），
    // 不要一律改成「登录已过期」，否则未登录打开页面 / 密码错误也会误报。
    VALIDATION_ERROR: '填写的内容有点问题，请检查一下',
    NOT_FOUND: '没有找到这条记录',
    CONFLICT: '状态冲突，请刷新后再试',
  };

  function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }

  async function request(method, path, { body, params, retries = 3 } = {}) {
    let url = BASE + path;
    if (params) {
      const q = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null) q.append(k, v);
      });
      url += '?' + q.toString();
    }
    const opts = {
      method,
      credentials: 'same-origin',
      headers: {},
    };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }

    let lastErr;
    for (let attempt = 0; attempt <= retries; attempt++) {
      try {
        const resp = await fetch(url, opts);
        if (resp.status === 204) return null;
        let data;
        try { data = await resp.json(); } catch { data = null; }
        if (!resp.ok) {
          const err = data && data.error ? data.error : {};
          const apiErr = new ApiError(
            FRIENDLY[err.code] || err.message || '操作失败，请重试',
            { code: err.code, status: resp.status }
          );
          // 启动时 /auth/me 探测、以及登录失败也会是 401；不要当成会话过期踢回登录页。
          if (resp.status === 401 && path !== '/auth/me' && path !== '/auth/login') {
            global.dispatchEvent(new CustomEvent('auth:expired'));
          }
          // 4xx 不重试
          if (resp.status >= 400 && resp.status < 500) throw apiErr;
          lastErr = apiErr;
        } else {
          return data;
        }
      } catch (e) {
        if (e instanceof ApiError && e.status && e.status < 500) throw e;
        lastErr = e;
      }
      if (attempt < retries) await sleep(300 * Math.pow(2, attempt));
    }
    // 网络层失败（非 HTTP 错误）
    if (lastErr instanceof ApiError) throw lastErr;
    throw new OfflineError();
  }

  const api = {
    ApiError, OfflineError,
    // 认证。不开放自行注册，账号由服务器上的 scripts/account 添加。
    login: (username, password) => request('POST', '/auth/login', { body: { username, password } }),
    logout: () => request('POST', '/auth/logout'),
    me: () => request('GET', '/auth/me'),
    wsToken: () => request('GET', '/auth/ws-token'),
    // 任务
    listTasks: () => request('GET', '/tasks'),
    getTask: (id) => request('GET', `/tasks/${id}`),
    complete: (id, feedback, tag) => request('POST', `/tasks/${id}/complete`, { body: { feedback, tag } }),
    postpone: (id, reason) => request('POST', `/tasks/${id}/postpone`, { body: { reason } }),
    notDone: (id) => request('POST', `/tasks/${id}/not-done`, { body: {} }),
    // 同步
    syncTasks: (version) => request('GET', '/sync/tasks', { params: { version } }),
    // 专注
    logSession: (payload) => request('POST', '/focus/sessions', { body: payload }),
    // 统计
    stats: () => request('GET', '/stats'),
    history: (days) => request('GET', '/history', { params: { days } }),
    dailyStats: (days) => request('GET', '/stats/daily', { params: { days } }),
    putDailyStats: (days) => request('PUT', '/stats/daily', { body: { days } }),
    operationLogs: (limit) => request('GET', '/tasks/meta/operation-logs', { params: { limit } }),
    // 设置
    getSettings: () => request('GET', '/settings'),
    patchSettings: (patch) => request('PATCH', '/settings', { body: patch }),
    // 提醒
    listReminders: (status) => request('GET', '/reminders', { params: { status } }),
    dismissReminder: (id) => request('PATCH', `/reminders/${id}`, { params: { status: 'dismissed' } }),
    reportZone: (zone) => request('POST', '/presence', { body: { zone } }),
    pendingNudge: () => request('GET', '/nudges/pending'),
    ackNudge: (id) => request('POST', `/nudges/${id}/ack`),
    restLinks: () => request('GET', '/rest-links'),
    deleteRestLink: (id) => request('DELETE', `/rest-links/${id}`),
  };

  global.API = api;
})(window);
