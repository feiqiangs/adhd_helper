/**
 * 专注（番茄）计时器与休息计时器。
 * 说明：H5 原型用 setInterval 计时；原生壳里这块放后台服务，页面切走也不失准。
 * 结束时会把会话上报服务端（统计/奖励/月报都基于此）。
 */
(function (global) {
  'use strict';

  class Timer {
    constructor({ durationMin, onTick, onComplete }) {
      this.durationMin = durationMin;
      this.onTick = onTick;
      this.onComplete = onComplete;
      this.remaining = durationMin * 60;
      this.running = false;
      this.startedAt = null;
      this.tickHandle = null;
      this.lastTs = null;
    }
    setDuration(min) {
      if (this.running) return;
      this.durationMin = min;
      this.remaining = min * 60;
      this.onTick(this.remaining, this.durationMin * 60);
    }
    start() {
      if (this.running) return;
      this.running = true;
      this.startedAt = Date.now();
      this.lastTs = this.startedAt;
      this.onTick(this.remaining, this.durationMin * 60);
      this.tickHandle = setInterval(() => this._tick(), 250);
    }
    pause() {
      if (!this.running) return;
      this.running = false;
      clearInterval(this.tickHandle);
    }
    reset() {
      this.pause();
      this.remaining = this.durationMin * 60;
      this.startedAt = null;
      this.onTick(this.remaining, this.durationMin * 60);
    }
    _tick() {
      const now = Date.now();
      // 用真实时间差计算，页面被节流也不漂移
      const elapsed = (now - this.lastTs) / 1000;
      this.lastTs = now;
      this.remaining = Math.max(0, this.remaining - elapsed);
      this.onTick(this.remaining, this.durationMin * 60);
      if (this.remaining <= 0) {
        clearInterval(this.tickHandle);
        this.running = false;
        const endedAt = Date.now();
        this.onComplete({
          duration_s: Math.round(this.durationMin * 60),
          started_at: new Date(this.startedAt).toISOString(),
          ended_at: new Date(endedAt).toISOString(),
        });
        this.remaining = this.durationMin * 60;
        this.onTick(this.remaining, this.durationMin * 60);
      }
    }
    get isRunning() { return this.running; }
  }

  function fmt(seconds) {
    const s = Math.ceil(seconds);
    const m = Math.floor(s / 60);
    const sec = s % 60;
    return `${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}`;
  }

  global.Timer = Timer;
  global.fmtTime = fmt;
})(window);
