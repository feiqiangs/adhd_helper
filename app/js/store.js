/**
 * 本地缓存 + 版本号 + 失败操作队列。
 * - 待办列表带版本号；与服务端不一致时以服务端为准整体替换
 * - 断网时读缓存；写操作失败入队，恢复后重放（不丢操作）
 * - 令牌不存这里（在 httpOnly Cookie 里），这里只存业务数据
 */
(function (global) {
  'use strict';

  const KEY = 'adhd_cache_v1';
  const QUEUE_KEY = 'adhd_pending_ops_v1';

  function load() {
    try { return JSON.parse(localStorage.getItem(KEY)) || {}; }
    catch { return {}; }
  }
  function save(cache) {
    try { localStorage.setItem(KEY, JSON.stringify(cache)); } catch {}
  }

  const store = {
    getTasks() { return load().tasks || []; },
    getVersion() { return (load().version !== undefined) ? load().version : -1; },

    /** 用服务端数据覆盖缓存（以服务端为准）。 */
    replaceTasks(version, tasks) {
      const c = load();
      c.version = version;
      c.tasks = tasks;
      c.updatedAt = Date.now();
      save(c);
    },

    /** 乐观更新单个任务（写完服务端成功后调用，或失败时先本地占位）。 */
    patchTask(taskId, patch) {
      const c = load();
      c.tasks = (c.tasks || []).map((t) => t.id === taskId ? { ...t, ...patch } : t);
      save(c);
    },

    // ---- 失败操作队列 ----
    getQueue() {
      try { return JSON.parse(localStorage.getItem(QUEUE_KEY)) || []; }
      catch { return []; }
    },
    enqueue(op) {
      const q = this.getQueue();
      q.push({ ...op, ts: Date.now() });
      try { localStorage.setItem(QUEUE_KEY, JSON.stringify(q)); } catch {}
    },
    dequeue(id) {
      const q = this.getQueue().filter((x) => x.ts !== id);
      try { localStorage.setItem(QUEUE_KEY, JSON.stringify(q)); } catch {}
    },
    clearQueue() {
      try { localStorage.removeItem(QUEUE_KEY); } catch {}
    },

    getCheers() {
      const list = load().cheers;
      return Array.isArray(list) ? list : null;
    },
    saveCheers(list) {
      const c = load();
      c.cheers = list;
      save(c);
    },

    /** 休息区收藏。没存过是 null，存过空列表也要保留，避免被默认链接盖回去。 */
    getRestSites() {
      const list = load().restSites;
      return Array.isArray(list) ? list : null;
    },
    saveRestSites(list) {
      const c = load();
      c.restSites = list;
      save(c);
    },

    getDailyStats() {
      const c = load();
      return c.dailyStats || { days: {}, sync: { day: '', count: 0, lastAt: 0 }, backfilled: false };
    },
    saveDailyStats(stats) {
      const c = load();
      c.dailyStats = stats;
      save(c);
    },
  };

  global.Store = store;
})(window);
