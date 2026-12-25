/**
 * 原生桥适配层：H5 在 Android 原生壳里运行时，把关键能力转发给原生。
 * 在普通浏览器里 window.Android 不存在，所有调用自动降级为空操作（no-op），
 * 保证 H5 原型可独立在浏览器调试。
 *
 * 原生侧契约见 android/.../bridge/WebAppInterface.kt
 */
(function (global) {
  'use strict';

  var native = global.Android;

  function call(name) {
    var args = Array.prototype.slice.call(arguments, 1);
    if (!native || typeof native[name] !== 'function') return false;
    try { native[name].apply(native, args); return true; }
    catch (e) { console.warn('native bridge ' + name + ' failed:', e); return false; }
  }

  function isNative() { return !!native; }

  var NativeBridge = {
    isNative: isNative,
    /** 登录后把访问令牌交给原生，用于 WebSocket 鉴权。 */
    setToken: function (token) { return call('setToken', token); },
    /** 开始专注：原生进入「专注期不打断」，回来前的提醒顺延。 */
    startFocus: function (minutes) { return call('startFocus', minutes); },
    /** 结束专注：补呈现顺延的提醒。 */
    endFocus: function () { return call('endFocus'); },
    /** 按用户点的时长安排后台精确闹钟。kind 为 focus 或 rest。 */
    scheduleSession: function (kind, minutes) { return call('scheduleSession', String(kind), minutes | 0); },
    cancelSession: function (kind) { return call('cancelSession', String(kind)); },
    /** 这次休息里最后打开的网页。没有则空字符串。 */
    restReturnUrl: function () {
      if (!native || typeof native.restReturnUrl !== 'function') return '';
      try {
        var url = native.restReturnUrl();
        return typeof url === 'string' ? url : '';
      } catch (e) { return ''; }
    },
    /** 有可以跳回去的网页。 */
    hasRestReturn: function () {
      if (!native || typeof native.hasRestReturn !== 'function') return false;
      try { return !!native.hasRestReturn(); }
      catch (e) { return false; }
    },
    /** 忘掉这次休息打开过的网页。 */
    clearRestReturnUrl: function () { return call('clearRestReturnUrl'); },
    /** 外链结账已由壳上报时为 true（读一次即清）。 */
    consumeRestRemoteLogged: function () {
      if (!native || typeof native.consumeRestRemoteLogged !== 'function') return false;
      try { return !!native.consumeRestRemoteLogged(); }
      catch (e) { return false; }
    },
    hasPendingFocusSessions: function () {
      if (!native || typeof native.hasPendingFocusSessions !== 'function') return false;
      try { return !!native.hasPendingFocusSessions(); }
      catch (e) { return false; }
    },
    /** 回到刚才的网页。历史还在就退一页，否则打开记下的网址。 */
    reopenRestPage: function (url) { return call('reopenRestPage', url || ''); },
    /** 安排精确提醒（JSON: id/title/body/ts/taskId）。 */
    scheduleReminder: function (payload) {
      return call('scheduleReminder', JSON.stringify(payload));
    },
    /** 打开原生权限引导页。 */
    openPermissionGuide: function () { return call('openPermissionGuide'); },
    getServerBase: function () {
      if (native && typeof native.getServerBase === 'function') return native.getServerBase();
      return null;
    },
    setServer: function (url) { return call('setServer', url); },
    /** 退出登录时清掉壳里的访问令牌。 */
    clearToken: function () { return call('clearToken'); },
    /** 壳里是否已经有一份本地收藏。没有时页面会从现有列表拷一份过来。 */
    restSitesReady: function () {
      if (!native || typeof native.restSitesReady !== 'function') return false;
      try { return !!native.restSitesReady(); }
      catch (e) { return false; }
    },
    getRestSites: function () {
      if (!native || typeof native.getRestSites !== 'function') return null;
      try {
        var raw = native.getRestSites();
        return typeof raw === 'string' ? raw : null;
      } catch (e) { return null; }
    },
    saveRestSites: function (json) { return call('saveRestSites', json); },
    dismissedNudgeIds: function () {
      if (!native || typeof native.dismissedNudgeIds !== 'function') return '';
      try {
        var raw = native.dismissedNudgeIds();
        return typeof raw === 'string' ? raw : '';
      } catch (e) { return ''; }
    },
    dismissedReminderIds: function () {
      if (!native || typeof native.dismissedReminderIds !== 'function') return '';
      try {
        var raw = native.dismissedReminderIds();
        return typeof raw === 'string' ? raw : '';
      } catch (e) { return ''; }
    },
    dismissReminder: function (id) { return call('dismissReminder', String(id || '')); },
  };

  global.NativeBridge = NativeBridge;
})(window);
