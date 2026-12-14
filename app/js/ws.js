/**
 * WebSocket 长连接：自动重连（指数退避）+ 心跳 + 事件派发。
 * 收到 task_updated / task_deleted / reminder 事件后，由 app.js 处理刷新/弹窗。
 * 令牌用 URL query 传递（WS 无法设自定义 header），服务端校验签名令牌。
 */
(function (global) {
  'use strict';

  function tokenFromCookie() {
    const m = document.cookie.match(/(?:^|;\s*)adhd_token=([^;]*)/);
    return m ? decodeURIComponent(m[1]) : '';
  }

  class WSClient {
    constructor(token) {
      this.token = token || '';
      this.ws = null;
      this.retry = 0;
      this.maxRetryMs = 30000;
      this.closedByUser = false;
      this.heartbeat = null;
      this.handlers = {};
    }
    on(event, fn) { (this.handlers[event] ||= []).push(fn); }
    emit(event, data) { (this.handlers[event] || []).forEach((fn) => fn(data)); }

    connect() {
      if (this.closedByUser) return;
      const token = this.token || tokenFromCookie();
      if (!token) return;
      const proto = location.protocol === 'https:' ? 'wss' : 'ws';
      const url = `${proto}://${location.host}/ws?token=${encodeURIComponent(token)}`;
      try {
        this.ws = new WebSocket(url);
      } catch { this._scheduleReconnect(); return; }

      this.ws.onopen = () => {
        this.retry = 0;
        this.emit('status', 'online');
        // 连接建立后请求一次权威同步，修复离线期间的缓存偏差
        this.emit('connected');
        this._startHeartbeat();
      };
      this.ws.onmessage = (e) => {
        let msg;
        try { msg = JSON.parse(e.data); } catch { return; }
        if (msg.event === 'pong') return;
        this.emit(msg.event, msg.payload);
      };
      this.ws.onclose = () => {
        this._stopHeartbeat();
        this.emit('status', 'offline');
        this._scheduleReconnect();
      };
      this.ws.onerror = () => { try { this.ws.close(); } catch {} };
    }

    _startHeartbeat() {
      this._stopHeartbeat();
      this.heartbeat = setInterval(() => {
        if (this.ws && this.ws.readyState === WebSocket.OPEN) this.ws.send('ping');
      }, 25000);
    }
    _stopHeartbeat() { if (this.heartbeat) clearInterval(this.heartbeat); }

    _scheduleReconnect() {
      const delay = Math.min(1000 * Math.pow(2, this.retry), this.maxRetryMs);
      this.retry++;
      setTimeout(() => this.connect(), delay);
    }

    send(text) {
      if (this.ws && this.ws.readyState === WebSocket.OPEN) this.ws.send(text);
    }

    close() {
      this.closedByUser = true;
      this._stopHeartbeat();
      if (this.ws) this.ws.close();
    }
  }

  global.WSClient = WSClient;
})(window);
