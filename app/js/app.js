/**
 * 应用主控：视图路由、页面渲染、交互、同步编排。
 */
(function (global) {
  'use strict';

  const $ = (s, root = document) => root.querySelector(s);
  const $$ = (s, root = document) => Array.from(root.querySelectorAll(s));

  const state = {
    tasks: [],
    version: -1,
    settings: null,
    stats: null,
    ws: null,
    currentTaskId: null,
    selectedTag: '',
    page: 'todo',
    shownNudgeId: 0,
    ackedNudgeIds: {},
    shownReminderId: 0,
    dismissedReminderIds: {},
    handledReminderIds: {},
    restSites: null,
    restLinks: [],
    focusMin: 25,
    restMin: 5,
    historyDays: 7,
  };

  const QUICK_TAGS = ['顺利做完', '卡了但完成了', '拆得不错', '再来一次'];

  const STATUS_LABEL = {
    pending: '', reviewing: '审核中', done: '已完成', rejected: '未完成', invalid: '已失效',
  };

  // ---------- toast ----------
  let toastTimer;
  function toast(msg) {
    const el = $('#toast');
    el.textContent = msg;
    el.classList.remove('hidden');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add('hidden'), 2200);
  }

  // ---------- 认证 ----------
  async function checkAuth() {
    try {
      await API.me();
      enterApp();
    } catch {
      $('#login-view').classList.remove('hidden');
      $('#app-view').classList.add('hidden');
    }
  }

  async function logout() {
    const btn = $('#logout-link');
    if (btn) btn.disabled = true;
    try {
      await API.logout();
    } catch (ex) {
      if (btn) btn.disabled = false;
      toast(ex.message || '退出失败');
      return;
    }
    if (state.ws) {
      state.ws.close();
      state.ws = null;
    }
    stopSession();
    NativeBridge.clearToken();
    $('#login-pass').value = '';
    $('#login-error').textContent = '';
    $('#app-view').classList.add('hidden');
    $('#login-view').classList.remove('hidden');
    if (btn) btn.disabled = false;
  }

  function enterApp() {
    $('#login-view').classList.add('hidden');
    $('#app-view').classList.remove('hidden');
    loadAckedNudges();
    loadDismissedReminders();
    loadSettings().then(() => {
      resumeActiveSession();
      refreshAll();
      connectWS();
      reportZone(state.page);
      replayQueue();
      maybeSyncDaily();
    });
  }

  async function loadSettings() {
    try {
      state.settings = await API.getSettings();
      state.focusMin = state.settings.focus_minutes || 25;
      state.restMin = state.settings.rest_minutes || 5;
      loadRestLinks();
    } catch {}
    adoptRestSites();
    paintRestDefault();
  }

  // ---------- 同步 ----------
  async function refreshAll() {
    // 打开应用时拉全量，避免本地缓存被写成空列表后，版本号却已经是最新、再也补不回来
    await Promise.allSettled([syncTasks(true), loadStats(), renderHistory(), checkRestAvailability()]);
  }

  async function syncTasks(force = false) {
    setSyncStatus('同步中');
    $('#sync-btn').classList.add('spinning');
    try {
      // 版本一致时服务端会省略列表，tasks 是空数组，表示「没变化」而不是「没有任务」。
      // 手动刷新要传 -1 才会拿到全量，不能把那份空数组写进界面。
      const data = await API.syncTasks(force ? -1 : state.version);
      if (data.changed) {
        state.tasks = data.tasks;
        state.version = data.version;
        Store.replaceTasks(data.version, data.tasks);
      } else {
        state.version = data.version;
      }
      renderTodo();
      setSyncStatus('已同步');
    } catch (e) {
      // 离线：读本地缓存
      state.tasks = Store.getTasks();
      state.version = Store.getVersion();
      renderTodo();
      setSyncStatus(e instanceof API.OfflineError ? '离线' : '同步失败');
    } finally {
      $('#sync-btn').classList.remove('spinning');
    }
  }

  function setSyncStatus(text) { $('#sync-status').textContent = text; }

  // ---------- 待办渲染 ----------
  function renderTodo() {
    const list = $('#todo-list');
    const empty = $('#todo-empty');
    const active = state.tasks.filter((t) => !t.deleted && ['pending', 'reviewing', 'rejected'].includes(t.status));
    if (!active.length) {
      list.innerHTML = '';
      empty.classList.remove('hidden');
      return;
    }
    empty.classList.add('hidden');
    const recommended = active.filter((t) => t.recommended);
    const intro = $('#todo-intro');
    if (recommended.length) {
      intro.textContent = recommended.length === 1
        ? '今天，先做好这一件就够了。其他任务可以先不管。'
        : '今天聚焦这两件，做完就是胜利。';
    } else {
      intro.textContent = '看看今天要做什么，一次专注一件就好。';
    }
    list.innerHTML = active.map((t) => taskCardHtml(t)).join('');
  }

  function taskCardHtml(t) {
    const badge = t.recommended ? '<span class="rec-badge">今日聚焦</span>' : '';
    const status = STATUS_LABEL[t.status]
      ? `<span class="status-badge status-${t.status}">${STATUS_LABEL[t.status]}</span>` : '';
    const desc = t.description ? `<div class="task-desc">${esc(t.description)}</div>` : '';
    const reject = t.status === 'rejected' && t.reject_reason
      ? `<div class="reject-note">${esc(t.reject_reason)}</div>` : '';
    return `<div class="task-card ${t.recommended ? 'recommended' : ''}" data-id="${t.id}">
      <div class="task-top">${badge}${status}</div>
      <div class="task-title">${esc(t.title)}</div>
      ${desc}${reject}
      <div class="task-meta"><span>点开查看详情</span></div>
      ${dueLine(t.due_at)}
    </div>`;
  }

  // ---------- 任务详情弹层 ----------
  function openTaskSheet(id) {
    const t = state.tasks.find((x) => x.id === id);
    if (!t) return;
    state.currentTaskId = id;
    state.selectedTag = '';
    const status = STATUS_LABEL[t.status]
      ? `<span class="status-badge status-${t.status}">${STATUS_LABEL[t.status]}</span>` : '';
    const reject = t.status === 'rejected' && t.reject_reason
      ? `<div class="reject-note">${esc(t.reject_reason)}</div>` : '';
    const feedback = t.completion_feedback
      ? `<div class="sheet-feedback">你的反馈：${esc(t.completion_feedback)}</div>` : '';
    $('#task-detail').innerHTML = `
      <div class="sheet-title">${esc(t.title)} ${status}</div>
      ${t.description ? `<div class="sheet-desc">${esc(t.description)}</div>` : ''}
      ${reject}${feedback}
      <div style="font-size:13px;color:var(--ink-soft);margin-bottom:6px">完成反馈（一句话就好，可语音转文字）</div>
      <div class="feedback-tags">
        ${QUICK_TAGS.map((tag) => `<button class="feedback-tag" data-tag="${tag}">${tag}</button>`).join('')}
      </div>
      <input id="feedback-input" type="text" maxlength="200" placeholder="也可以自己写一句…">
      <div class="sheet-actions">
        <button class="btn-primary action-complete" id="act-complete">✓ 已完成</button>
        <button class="btn-secondary action-postpone" id="act-postpone">推迟一下</button>
        <button class="action-not-done" id="act-notdone">这次没完成（诚实记录）</button>
      </div>`;

    $$('.feedback-tag').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.selectedTag = state.selectedTag === btn.dataset.tag ? '' : btn.dataset.tag;
        $$('.feedback-tag').forEach((b) => b.classList.toggle('selected', b.dataset.tag === state.selectedTag));
      });
    });
    $('#act-complete').addEventListener('click', () => doAction('complete'));
    $('#act-postpone').addEventListener('click', () => doAction('postpone'));
    $('#act-notdone').addEventListener('click', () => doAction('notDone'));
    $('#task-sheet').classList.remove('hidden');
  }

  function closeSheet() { $('#task-sheet').classList.add('hidden'); }

  async function doAction(action) {
    const id = state.currentTaskId;
    if (!id) return;
    const inputVal = ($('#feedback-input') && $('#feedback-input').value) || '';
    const text = inputVal || state.selectedTag;
    if (action === 'complete') recordDaily('completed', 1);
    else if (action === 'postpone') recordDaily('postponed', 1);
    try {
      if (action === 'complete') await API.complete(id, text, state.selectedTag);
      else if (action === 'postpone') await API.postpone(id, text || '想晚点再做');
      else await API.notDone(id);
      closeSheet();
      toast(action === 'complete' ? '已提交完成，等 AI 核验 ✓' : action === 'postpone' ? '已推迟，理由已记录' : '已记录，没关系');
      await syncTasks();
    } catch (e) {
      // 失败入队，不丢操作
      Store.enqueue({ action, taskId: id, text, tag: state.selectedTag });
      closeSheet();
      toast('已离线保存，恢复后自动同步');
      // 本地乐观反馈
      const patch = action === 'complete' ? { status: 'reviewing' } : {};
      Store.patchTask(id, patch);
      await syncTasks();
    }
  }

  async function replayQueue() {
    const q = Store.getQueue();
    if (!q.length) return;
    for (const op of q) {
      try {
        if (op.action === 'complete') await API.complete(op.taskId, op.text, op.tag);
        else if (op.action === 'postpone') await API.postpone(op.taskId, op.text);
        else if (op.action === 'logSession' && op.payload) await API.logSession(op.payload);
        else await API.notDone(op.taskId);
        Store.dequeue(op.ts);
      } catch { break; } // 仍离线，下次再试
    }
    await syncTasks();
  }

  // ---------- 统计 / 里程碑 ----------
  // 数字在手机上按「作息日」累计。一天最多把有变化的日统计同步两次，两次之间至少隔 12 小时。
  const SYNC_GAP_MS = 12 * 60 * 60 * 1000;
  let dailySyncing = null;

  function dayStartSetting() {
    return (state.settings && state.settings.day_start) || '04:00';
  }

  function dayKey(date, dayStart) {
    const [h, m] = String(dayStart || '04:00').split(':').map(Number);
    const d = new Date(date.getTime());
    if (d.getHours() * 60 + d.getMinutes() < h * 60 + (m || 0)) d.setDate(d.getDate() - 1);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }

  function shiftDayKey(key, delta) {
    const [y, m, d] = key.split('-').map(Number);
    const dt = new Date(y, m - 1, d);
    dt.setDate(dt.getDate() + delta);
    return dayKey(new Date(dt.getFullYear(), dt.getMonth(), dt.getDate(), 12, 0, 0), '00:00');
  }

  function emptyDay() {
    return { focus: 0, rest: 0, completed: 0, postponed: 0, updatedAt: 0, syncedAt: 0 };
  }

  function loadLedger() {
    const stats = Store.getDailyStats();
    stats.days = stats.days || {};
    stats.sessions = stats.sessions || [];
    stats.sync = stats.sync || { day: '', count: 0, lastAt: 0 };
    const today = dayKey(new Date(), dayStartSetting());
    const keep = shiftDayKey(today, -28);
    const cutoff = Date.now() - 28 * 24 * 60 * 60 * 1000;
    let changed = false;
    Object.keys(stats.days).forEach((key) => {
      if (key < keep) { delete stats.days[key]; changed = true; }
    });
    const kept = stats.sessions.filter((s) => (s.at || 0) >= cutoff);
    if (kept.length !== stats.sessions.length) changed = true;
    stats.sessions = kept;
    if (changed) Store.saveDailyStats(stats);
    return stats;
  }

  function sumDays(days, endKey, count) {
    const total = emptyDay();
    for (let i = 0; i < count; i++) {
      const row = days[shiftDayKey(endKey, -i)];
      if (!row) continue;
      total.focus += row.focus || 0;
      total.rest += row.rest || 0;
      total.completed += row.completed || 0;
      total.postponed += row.postponed || 0;
    }
    return total;
  }

  function localSummary() {
    const ledger = loadLedger();
    const today = dayKey(new Date(), dayStartSetting());
    const current = ledger.days[today] || emptyDay();
    const yesterday = ledger.days[shiftDayKey(today, -1)] || emptyDay();
    const week = sumDays(ledger.days, today, 7);
    const prevWeek = sumDays(ledger.days, shiftDayKey(today, -7), 7);
    return { today: current, yesterday, week, prevWeek };
  }

  function recordDaily(field, amount) {
    const n = Math.round(Number(amount) || 0);
    if (n <= 0) return;
    const ledger = loadLedger();
    const key = dayKey(new Date(), dayStartSetting());
    const row = ledger.days[key] || emptyDay();
    row[field] = (row[field] || 0) + n;
    row.updatedAt = Date.now();
    ledger.days[key] = row;
    Store.saveDailyStats(ledger);
    if (state.page === 'milestone') renderMilestone();
  }

  function deltaPhrase(n, unit) {
    if (n > 0) return { cls: 'delta-up', text: `↑ ${n} ${unit}` };
    if (n < 0) return { cls: 'delta-down', text: `↓ ${Math.abs(n)} ${unit}` };
    return { cls: 'delta-flat', text: '持平' };
  }

  function compareBlock(title, current, baseline) {
    const rows = [
      ['完成数', current.completed - baseline.completed, '件'],
      ['专注时间', current.focus - baseline.focus, '分钟'],
      ['休息时间', current.rest - baseline.rest, '分钟'],
      ['推迟', current.postponed - baseline.postponed, '次'],
    ];
    return `<div class="compare-title">${title}</div><div class="compare-list">${rows.map(([label, n, unit]) => {
      const d = deltaPhrase(n, unit);
      return `<div class="compare-row"><div class="compare-k">${label}</div><div class="${d.cls}">${d.text}</div></div>`;
    }).join('')}</div>`;
  }

  async function loadStats() {
    renderMilestone();
    await maybeSyncDaily();
    renderMilestone();
  }

  function renderMilestone() {
    const box = $('#stat-totals');
    if (!box) return;
    const s = localSummary();
    const card = (value, unit, label) =>
      `<div class="stat-card"><div class="sc-val">${value}<span class="sc-unit"> ${unit}</span></div><div class="sc-label">${label}</div></div>`;
    box.innerHTML = [
      card(s.today.focus, '分', '今日专注'),
      card(s.today.completed, '件', '今日完成'),
      card(s.today.rest, '分', '今日休息'),
      card(s.today.postponed, '次', '今日推迟'),
      card(s.week.focus, '分', '本周专注'),
      card(s.week.completed, '件', '本周完成'),
      card(s.week.rest, '分', '本周休息'),
      card(s.week.postponed, '次', '本周推迟'),
    ].join('');
    const compare = $('#stat-compare');
    if (compare) {
      compare.innerHTML = compareBlock('相比昨天', s.today, s.yesterday)
        + compareBlock('相比上周', s.week, s.prevWeek);
    }
    const praise = $('#praise-banner');
    const improved = s.week.completed > s.prevWeek.completed || s.week.focus > s.prevWeek.focus;
    if (praise) {
      if (improved && (s.week.completed > 0 || s.week.focus > 0)) {
        $('#praise-text').textContent = '比上周的自己又进了一步，很棒。';
        praise.classList.remove('hidden');
      } else {
        praise.classList.add('hidden');
      }
    }
  }

  function bucketTime(iso, field, minutes, into) {
    if (!iso || minutes <= 0) return;
    const when = new Date(iso);
    if (isNaN(when)) return;
    const key = dayKey(when, dayStartSetting());
    const row = into[key] || emptyDay();
    row[field] += minutes;
    row.updatedAt = Date.now();
    into[key] = row;
  }

  async function seedLedger(ledger) {
    if (ledger.backfilled) return ledger;
    try {
      const [hist, logs] = await Promise.all([
        API.history(21),
        API.operationLogs(500),
      ]);
      const seeded = {};
      (hist.focus_sessions || []).forEach((x) => {
        const minutes = Math.round((x.duration_s || 0) / 60);
        if (x.kind === 'rest') bucketTime(x.ended_at, 'rest', minutes, seeded);
        else bucketTime(x.ended_at, 'focus', minutes, seeded);
      });
      (hist.completed || []).forEach((t) => bucketTime(t.completed_at, 'completed', 1, seeded));
      (logs || []).forEach((log) => {
        if (log.action === 'postpone') bucketTime(log.created_at, 'postponed', 1, seeded);
      });
      Object.keys(seeded).forEach((key) => {
        if (!ledger.days[key]) ledger.days[key] = seeded[key];
      });
      ledger.backfilled = true;
      Store.saveDailyStats(ledger);
    } catch {}
    return loadLedger();
  }

  function dirtyPayload(ledger) {
    return Object.keys(ledger.days).sort().slice(-21).map((day) => {
      const row = ledger.days[day];
      const active = (row.focus || 0) + (row.rest || 0) + (row.completed || 0) + (row.postponed || 0) > 0;
      const dirty = !row.syncedAt || row.updatedAt > row.syncedAt;
      if (!active || !dirty) return null;
      return {
        day,
        focus_minutes: row.focus || 0,
        rest_minutes: row.rest || 0,
        completed: row.completed || 0,
        postponed: row.postponed || 0,
      };
    }).filter(Boolean);
  }

  async function maybeSyncDaily() {
    if (dailySyncing) return dailySyncing;
    dailySyncing = (async () => {
      let ledger = await seedLedger(loadLedger());
      const today = dayKey(new Date(), dayStartSetting());
      const sync = ledger.sync.day === today ? ledger.sync : { day: today, count: 0, lastAt: 0 };
      const due = sync.count === 0 || (sync.count < 2 && Date.now() - sync.lastAt >= SYNC_GAP_MS);
      if (!due) {
        ledger.sync = sync;
        Store.saveDailyStats(ledger);
        return;
      }
      const days = dirtyPayload(ledger);
      if (!days.length) {
        ledger.sync = sync;
        Store.saveDailyStats(ledger);
        return;
      }
      await API.putDailyStats(days);
      const savedAt = Date.now();
      ledger = loadLedger();
      days.forEach((d) => {
        if (ledger.days[d.day]) ledger.days[d.day].syncedAt = savedAt;
      });
      ledger.sync = { day: today, count: sync.count + 1, lastAt: savedAt };
      Store.saveDailyStats(ledger);
    })().catch(() => {}).finally(() => { dailySyncing = null; });
    return dailySyncing;
  }

  // ---------- 历史 ----------
  async function renderHistory() {
    try {
      const data = await API.history(state.historyDays);
      const completed = $('#history-completed');
      completed.innerHTML = data.completed.length
        ? data.completed.map((t) => `<div class="history-item">
            <div><div class="hi-title">${esc(t.title)}</div><div class="hi-time">${fmtDate(t.completed_at)}</div></div>
            <div class="hi-val">✓ 完成</div></div>`).join('')
        : '<div class="history-empty">这段时间还没有完成的任务，慢慢来</div>';
      const todayKey = dayKey(new Date(), dayStartSetting());
      const keys = new Set();
      for (let i = 0; i < state.historyDays; i++) keys.add(shiftDayKey(todayKey, -i));
      const local = (loadLedger().sessions || []).filter((s) => keys.has(dayKey(new Date(s.at), dayStartSetting())));
      const focusRows = local.filter((s) => s.kind === 'focus');
      const restRows = local.filter((s) => s.kind === 'rest');
      const row = (title, at, val) => `<div class="history-item">
        <div><div class="hi-title">${title}</div><div class="hi-time">${fmtDate(new Date(at).toISOString())}</div></div>
        <div class="hi-val">${val}</div></div>`;
      $('#history-focus').innerHTML = focusRows.length
        ? focusRows.slice().reverse().map((s) => row(`专注 ${s.minutes} 分钟`, s.at, `+${s.minutes}`)).join('')
        : '<div class="history-empty">还没有专注记录</div>';
      const restBox = $('#history-rest');
      if (restBox) {
        restBox.innerHTML = restRows.length
          ? restRows.slice().reverse().map((s) => row(`休息 ${s.minutes} 分钟`, s.at, `+${s.minutes}`)).join('')
          : '<div class="history-empty">还没有休息记录</div>';
      }
    } catch {}
  }

  // ---------- 休息区可用性（夜间灰掉）----------
  async function checkRestAvailability() {
    try {
      const s = state.settings || await API.getSettings();
      const blackout = s.rest_blackout || { start: '23:00', end: '06:00' };
      const blocked = inRange(new Date(), blackout.start, blackout.end);
      $('#rest-blocked').classList.toggle('hidden', !blocked);
      $('#rest-wrap').classList.toggle('hidden', blocked);
    } catch {
      // 失败时按默认 23:00-06:00 判断
      const blocked = inRange(new Date(), '23:00', '06:00');
      $('#rest-blocked').classList.toggle('hidden', !blocked);
      $('#rest-wrap').classList.toggle('hidden', blocked);
    }
  }

  function inRange(date, start, end) {
    const mins = date.getHours() * 60 + date.getMinutes();
    const toM = (s) => { const [h, m] = s.split(':').map(Number); return h * 60 + m; };
    const a = toM(start), b = toM(end);
    if (a <= b) return mins >= a && mins < b;
    return mins >= a || mins < b; // 跨午夜
  }

  // ---------- 计时：点按时长即开始，后台闹钟到点再记账 ----------
  const ACTIVE_KEY = 'adhd_active_session';
  let sessionTick = null;
  let sessionFinishing = false;

  function readActive() {
    try { return JSON.parse(localStorage.getItem(ACTIVE_KEY)) || null; }
    catch { return null; }
  }
  function writeActive(session) {
    try {
      if (!session) localStorage.removeItem(ACTIVE_KEY);
      else localStorage.setItem(ACTIVE_KEY, JSON.stringify(session));
    } catch {}
  }

  function paintRestDefault() {
    const mins = Number(state.restMin) || 5;
    $$('#rest-durs .dur-chip').forEach((b) => {
      b.classList.toggle('on', Number(b.dataset.min) === mins);
    });
    if ($('#rest-timer')) $('#rest-timer').textContent = `默认 ${mins} 分钟`;
    if ($('#rest-status')) {
      $('#rest-status').textContent = '累了就歇一会；点开始休息，或点开链接都会按默认时长计时';
    }
    if ($('#rest-default-hint')) {
      $('#rest-default-hint').textContent = `先选默认时长，再点开始休息；点开下面链接也会自动计时（当前 ${mins} 分钟）`;
    }
    $('#rest-start') && $('#rest-start').classList.remove('hidden');
  }

  function setRestDefault(minutes, { persist = true, quiet = false } = {}) {
    const n = Math.round(Number(minutes));
    if (!(n >= 1 && n <= 180)) {
      toast('请输入 1 到 180 的分钟数');
      return false;
    }
    state.restMin = n;
    paintRestDefault();
    if (persist) {
      try { API.patchSettings({ rest_minutes: Math.min(n, 120) }); } catch {}
    }
    if (!quiet) toast(`默认休息 ${n} 分钟`);
    return true;
  }

  /** 点开休息区外链时：若还没在休息计时，按默认时长自动开始。 */
  function ensureRestTimerOnBrowse() {
    const cur = state.activeSession || readActive();
    if (cur && cur.kind === 'rest' && cur.endsAt > Date.now()) return;
    beginSession('rest', state.restMin || 5);
  }

  function paintSession() {
    const s = state.activeSession;
    const running = !!(s && s.endsAt > Date.now());
    $('#focus-stop') && $('#focus-stop').classList.toggle('hidden', !(running && s.kind === 'focus'));
    $('#rest-stop') && $('#rest-stop').classList.toggle('hidden', !(running && s.kind === 'rest'));
    $('#rest-start') && $('#rest-start').classList.toggle('hidden', !!(running && s.kind === 'rest'));
    $$('#focus-durs .dur-chip').forEach((b) => b.classList.toggle('on', running && s.kind === 'focus' && Number(b.dataset.min) === s.minutes));
    if (!running) {
      if ($('#timer-sub')) $('#timer-sub').textContent = '选择时长';
      paintRestDefault();
      return;
    }
    const left = Math.max(0, (s.endsAt - Date.now()) / 1000);
    const total = Math.max(1, s.minutes * 60);
    $$('#rest-durs .dur-chip').forEach((b) => b.classList.toggle('on', s.kind === 'rest' && Number(b.dataset.min) === s.minutes));
    if (s.kind === 'focus') {
      $('#timer-time').textContent = fmtTime(left);
      $('#timer-sub').textContent = '专注中';
      const ring = $('#ring-fg');
      if (ring) ring.style.strokeDashoffset = String(628.3 * (1 - left / total));
    } else {
      $('#rest-timer').textContent = fmtTime(left);
      $('#rest-status').textContent = '休息中，到点会提醒你';
      if ($('#rest-default-hint')) {
        $('#rest-default-hint').textContent = '计时进行中；点开链接继续逛也没关系，到点会提醒';
      }
    }
  }

  function beginSession(kind, minutes, opts) {
    const n = Math.round(Number(minutes));
    if (!(n >= 1 && n <= 180)) { toast('请输入 1 到 180 的分钟数'); return; }
    NativeBridge.cancelSession('focus');
    NativeBridge.cancelSession('rest');
    // 新开一段计时就忘掉上一次的网页。延迟休息要回到刚才那一页，所以保留。
    if (!(opts && opts.keepReturnPage)) NativeBridge.clearRestReturnUrl();
    if (sessionTick) clearInterval(sessionTick);
    const now = Date.now();
    const session = { kind, minutes: n, startedAt: now, endsAt: now + n * 60000 };
    state.activeSession = session;
    if (kind === 'focus') state.focusMin = n;
    else state.restMin = n;
    writeActive(session);
    NativeBridge.scheduleSession(kind, n);
    paintSession();
    sessionTick = setInterval(() => {
      const cur = state.activeSession;
      if (!cur) return;
      if (Date.now() >= cur.endsAt) finishSession(cur.kind);
      else paintSession();
    }, 250);
  }

  function stopSession() {
    const s = state.activeSession;
    if (sessionTick) clearInterval(sessionTick);
    sessionTick = null;
    state.activeSession = null;
    writeActive(null);
    if (s) NativeBridge.cancelSession(s.kind);
    if (s && s.kind === 'focus') NativeBridge.endFocus();
    if (s && s.kind === 'rest') NativeBridge.clearRestReturnUrl();
    paintSession();
    paintRestDefault();
    if ($('#timer-time')) $('#timer-time').textContent = '--:--';
  }

  function finishSession(kind, opts) {
    if (sessionFinishing) return;
    const silent = !!(opts && opts.silent);
    const skipLocal = !!(opts && opts.skipLocal);
    // 外链结账由壳 POST；或壳队列里还有待刷的，H5 不再二次上报。
    const skipRemote = !!(opts && opts.skipRemote)
      || NativeBridge.consumeRestRemoteLogged()
      || NativeBridge.hasPendingFocusSessions();
    let s = state.activeSession || readActive();
    // 外链上壳内已弹过「返回工作」：本地会话可能已被清，仍按壳带回的分钟数记账。
    if ((!s || s.kind !== kind) && silent && opts && opts.minutes) {
      const mins = Math.round(Number(opts.minutes)) || 5;
      const now = Date.now();
      s = { kind, minutes: mins, startedAt: now - mins * 60000, endsAt: now };
    }
    if (!s || s.kind !== kind) return;
    sessionFinishing = true;
    state.activeSession = null;
    writeActive(null);
    if (sessionTick) clearInterval(sessionTick);
    sessionTick = null;
    NativeBridge.cancelSession(kind);
    if (!skipLocal) {
      recordDaily(kind === 'focus' ? 'focus' : 'rest', s.minutes);
      const ledger = loadLedger();
      ledger.sessions.push({ kind, minutes: s.minutes, at: s.endsAt });
      Store.saveDailyStats(ledger);
    }
    if (!skipRemote) {
      const payload = {
        kind,
        duration_s: s.minutes * 60,
        started_at: new Date(s.startedAt).toISOString(),
        ended_at: new Date(s.endsAt).toISOString(),
      };
      Promise.resolve(API.logSession(payload)).catch(() => {
        Store.enqueue({ action: 'logSession', payload });
      });
    }
    paintSession();
    if ($('#timer-time')) $('#timer-time').textContent = '00:00';
    if (!silent) showSessionDone(kind, s.minutes);
    if (state.page === 'history') renderHistory();
    sessionFinishing = false;
  }

  /** 壳在外链上报过的休息段，回到站内时写入本地历史。 */
  function recordRestSessionsFromNative(rows) {
    if (!Array.isArray(rows) || !rows.length) return;
    rows.forEach((row) => {
      if (!row) return;
      const mins = Math.max(1, Math.round(Number(row.duration_s || 0) / 60) || 5);
      const ended = row.ended_at ? new Date(row.ended_at).getTime() : Date.now();
      recordDaily('rest', mins);
      const ledger = loadLedger();
      ledger.sessions.push({ kind: 'rest', minutes: mins, at: ended });
      Store.saveDailyStats(ledger);
    });
    if (state.page === 'history') renderHistory();
    if (state.page === 'milestone') renderMilestone();
  }

  /** 壳在外链上延迟休息后回到 /app：接上计时，不再重新 schedule 原生闹钟。 */
  function adoptNativeSession(session) {
    if (!session || !session.kind || !session.endsAt) return;
    if (session.endsAt <= Date.now()) return;
    if (sessionTick) clearInterval(sessionTick);
    state.activeSession = session;
    writeActive(session);
    if (session.kind === 'focus') state.focusMin = session.minutes;
    else state.restMin = session.minutes;
    paintSession();
    sessionTick = setInterval(() => {
      const cur = state.activeSession;
      if (!cur) return;
      if (Date.now() >= cur.endsAt) finishSession(cur.kind);
      else paintSession();
    }, 250);
  }

  function showSessionDone(kind, minutes) {
    state.pendingMinutes = minutes;
    const ico = document.querySelector('.reminder-ico');
    if (kind === 'rest') {
      if (ico) ico.textContent = '☕';
      $('#reminder-dismiss').textContent = '延迟休息';
      $('#reminder-goto').textContent = '返回工作';
      $('#reminder-content').textContent = '休息时间到了';
      $('#reminder-popup').dataset.mode = 'session-rest';
    } else {
      if (ico) ico.textContent = '🍅';
      $('#reminder-dismiss').textContent = '延迟专注';
      $('#reminder-goto').textContent = '去休息';
      $('#reminder-content').textContent = '专注时间到了';
      $('#reminder-popup').dataset.mode = 'session-focus';
    }
    $('#reminder-popup').classList.remove('hidden');
  }

  function resumeActiveSession() {
    const s = readActive();
    if (!s || !s.endsAt || !s.kind) return;
    state.activeSession = s;
    if (Date.now() >= s.endsAt) {
      // 外链壳内可能马上注入 resume/finish_silent；稍等避免抢先弹出「休息时间到了」。
      setTimeout(() => {
        const cur = state.activeSession || readActive();
        if (!cur || !cur.endsAt || cur.kind !== s.kind) return;
        if (Date.now() >= cur.endsAt) finishSession(cur.kind);
      }, 500);
      return;
    }
    paintSession();
    if (sessionTick) clearInterval(sessionTick);
    sessionTick = setInterval(() => {
      const cur = state.activeSession;
      if (!cur) return;
      if (Date.now() >= cur.endsAt) finishSession(cur.kind);
      else paintSession();
    }, 250);
  }

  global.__adhdSessionDone = function (kind) {
    if (kind === 'focus' || kind === 'rest') finishSession(kind);
  };

  /** 原生壳在外链处理完休息到点后，回到站内时同步计时状态。 */
  global.__adhdApplyNativeSession = function (payload) {
    let p = payload;
    if (typeof p === 'string') {
      try { p = JSON.parse(p); } catch { return; }
    }
    if (!p || !p.action) return;
    if (p.action === 'resume') {
      adoptNativeSession({
        kind: p.kind || 'rest',
        minutes: Math.round(Number(p.minutes)) || 5,
        startedAt: Number(p.startedAt) || Date.now(),
        endsAt: Number(p.endsAt) || 0,
      });
      return;
    }
    if (p.action === 'finish_silent') {
      finishSession(p.kind || 'rest', {
        silent: true,
        minutes: p.minutes,
        skipRemote: !!p.skipRemote,
        skipLocal: !!p.skipLocal,
      });
    }
  };

  global.__adhdRecordRestSessions = function (rows) {
    let list = rows;
    if (typeof list === 'string') {
      try { list = JSON.parse(list); } catch { return; }
    }
    recordRestSessionsFromNative(list);
  };

  // ---------- 提醒弹窗 ----------
  const DISMISSED_REMINDER_KEY = 'adhd_dismissed_reminder_ids';

  function loadDismissedReminders() {
    state.dismissedReminderIds = {};
    state.handledReminderIds = {};
    try {
      const raw = JSON.parse(localStorage.getItem(DISMISSED_REMINDER_KEY) || '[]');
      (Array.isArray(raw) ? raw : []).forEach((id) => {
        const n = Number(id);
        if (n > 0) state.dismissedReminderIds[n] = true;
      });
    } catch {
      state.dismissedReminderIds = {};
    }
    String(NativeBridge.dismissedReminderIds() || '').split(',').forEach((id) => {
      const n = Number(id);
      if (n > 0) {
        state.dismissedReminderIds[n] = true;
        state.handledReminderIds[n] = true;
      }
    });
  }

  function rememberReminderId(mapName, id) {
    const n = Number(id);
    if (!(n > 0)) return;
    state[mapName][n] = true;
    if (mapName !== 'dismissedReminderIds') return;
    const ids = Object.keys(state.dismissedReminderIds).map(Number).filter((x) => x > 0).slice(-40);
    try { localStorage.setItem(DISMISSED_REMINDER_KEY, JSON.stringify(ids)); } catch {}
  }

  function reminderAlreadySettled(id) {
    const n = Number(id);
    if (!(n > 0)) return false;
    return !!(state.dismissedReminderIds[n] || state.handledReminderIds[n]);
  }

  function hideReminderPopupIfMatch(id) {
    const popup = $('#reminder-popup');
    if (!popup || popup.dataset.mode !== 'reminder') return;
    if (id && state.shownReminderId && Number(id) !== Number(state.shownReminderId)) return;
    popup.classList.add('hidden');
  }

  function dismissCurrentReminder() {
    const popup = $('#reminder-popup');
    if (!popup || popup.dataset.mode !== 'reminder') return;
    const id = Number(state.shownReminderId) || 0;
    if (id > 0) {
      rememberReminderId('dismissedReminderIds', id);
      rememberReminderId('handledReminderIds', id);
      NativeBridge.dismissReminder(id);
      API.dismissReminder(id).catch(() => {});
    }
  }

  function showReminder(payload) {
    const data = payload && typeof payload === 'object' ? payload : { content: payload };
    const text = data && data.content ? data.content : '该看看待办啦';
    const id = Number(data && data.id) || 0;
    if (reminderAlreadySettled(id)) return;
    state.shownReminderId = id;
    const ico = document.querySelector('.reminder-ico');
    if (ico) ico.textContent = '⏰';
    $('#reminder-dismiss').textContent = '忽略';
    $('#reminder-goto').textContent = '查看待办';
    $('#reminder-popup').dataset.mode = 'reminder';
    $('#reminder-content').textContent = text;
    $('#reminder-popup').classList.remove('hidden');
  }

  /** 原生壳在站内页前台时把本地闹钟提醒交给页面内弹窗（与 WS 提醒同一张卡）。 */
  global.__adhdShowReminder = function (text, id) {
    showReminder({ content: text || '该看看待办啦', id: id || 0 });
  };

  /** 原生已用闹钟/壳内卡接手这条提醒：收起 H5 卡，避免关掉闹钟后又看到同一条。 */
  global.__adhdNativeReminderHandled = function (id) {
    rememberReminderId('handledReminderIds', id);
    hideReminderPopupIfMatch(id);
  };

  const ACKED_NUDGE_KEY = 'adhd_acked_nudge_ids';

  function loadAckedNudges() {
    try {
      const raw = JSON.parse(localStorage.getItem(ACKED_NUDGE_KEY) || '[]');
      state.ackedNudgeIds = {};
      (Array.isArray(raw) ? raw : []).forEach((id) => {
        const n = Number(id);
        if (n > 0) state.ackedNudgeIds[n] = true;
      });
    } catch {
      state.ackedNudgeIds = {};
    }
    String(NativeBridge.dismissedNudgeIds() || '').split(',').forEach((id) => {
      const n = Number(id);
      if (n > 0) state.ackedNudgeIds[n] = true;
    });
  }

  function rememberAckedNudge(id) {
    const n = Number(id);
    if (!(n > 0)) return;
    state.ackedNudgeIds[n] = true;
    const ids = Object.keys(state.ackedNudgeIds).map(Number).filter((x) => x > 0).slice(-20);
    try { localStorage.setItem(ACKED_NUDGE_KEY, JSON.stringify(ids)); } catch {}
  }

  function ackNudgeNow(id) {
    const n = Number(id);
    if (!(n > 0)) return;
    rememberAckedNudge(n);
    API.ackNudge(n).catch(() => {});
  }

  function dismissCurrentNudge() {
    const popup = $('#reminder-popup');
    if (popup && popup.dataset.mode === 'nudge' && state.shownNudgeId) {
      ackNudgeNow(state.shownNudgeId);
    }
  }

  global.__adhdAckNudge = function (id) {
    ackNudgeNow(id);
    const popup = $('#reminder-popup');
    if (popup && popup.dataset.mode === 'nudge') popup.classList.add('hidden');
  };

  function showRestNudge(payload) {
    // 站内任意页都弹；外链由原生壳弹。番茄专注计时中不弹（原生 Prefs 会顺延）。
    const text = payload && payload.content ? payload.content : '';
    if (!text) return;
    const nid = Number(payload.id) || 0;
    if (nid && state.ackedNudgeIds[nid]) {
      API.ackNudge(nid).catch(() => {});
      return;
    }
    const focusOn = state.activeSession
      && state.activeSession.kind === 'focus'
      && Number(state.activeSession.endsAt) > Date.now();
    if (focusOn) return;
    if (nid && nid === Number(state.shownNudgeId)) return;
    state.shownNudgeId = nid || 0;
    const ico = document.querySelector('.reminder-ico');
    if (ico) ico.textContent = '💻';
    $('#reminder-dismiss').textContent = '再歇一会';
    $('#reminder-goto').textContent = '去电脑上继续';
    $('#reminder-popup').dataset.mode = 'nudge';
    $('#reminder-content').textContent = text;
    $('#reminder-popup').classList.remove('hidden');
    if (nid) API.ackNudge(nid).catch(() => {});
  }

  async function reportZone(zone) {
    try {
      const data = await API.reportZone(zone);
      if (data && data.nudge) showRestNudge(data.nudge);
    } catch {}
  }

  async function pullPendingNudge() {
    try {
      const data = await API.pendingNudge();
      if (data && data.nudge) showRestNudge(data.nudge);
    } catch {}
  }

  // ---------- WebSocket ----------
  async function connectWS() {
    let token = '';
    try { token = (await API.wsToken()).token; } catch { token = ''; }
    if (!token) return;
    state.ws = new WSClient(token);
    state.ws.on('status', (s) => setSyncStatus(s === 'online' ? '实时' : '离线'));
    state.ws.on('connected', () => {
      syncTasks();
      pullPendingNudge(); // WS 重连后补拉未确认的强制通知
    });
    state.ws.on('refresh_needed', () => syncTasks());
    state.ws.on('task_updated', (payload) => {
      // 用服务端下发的版本判断缓存是否过期
      if (payload && payload.version !== undefined && payload.version !== state.version) {
        syncTasks();
      } else {
        syncTasks();
      }
    });
    state.ws.on('task_deleted', () => syncTasks());
    state.ws.on('reminder', (payload) => {
      showReminder(payload || {});
    });
    state.ws.on('rest_nudge', (payload) => {
      // 原生也会弹；H5 再兜一层。shownNudgeId 去重，避免叠两次。
      showRestNudge(payload);
    });
    state.ws.on('rest_link', (payload) => {
      if (!payload || !payload.url) return;
      const rest = (state.restLinks || []).filter((item) => item.id !== payload.id);
      state.restLinks = [payload].concat(rest).slice(0, 30);
      renderRestLinks();
      if (state.page === 'rest') toast('收到一个链接');
    });
    state.ws.connect();
  }

  // ---------- 路由 ----------
  const TITLES = { todo: '待办', pomodoro: '番茄', rest: '休息', history: '历史', milestone: '里程碑', cheers: '鼓励的话' };
  const ZONES = new Set(['todo', 'pomodoro', 'rest', 'history', 'milestone']);
  function switchPage(page) {
    state.page = page;
    $$('.page').forEach((p) => p.classList.remove('active'));
    $(`#page-${page}`).classList.add('active');
    $$('.nav-item').forEach((n) => n.classList.toggle('active', n.dataset.page === page));
    $('#topbar-title').textContent = TITLES[page] || '';
    if (page === 'history') renderHistory();
    if (page === 'milestone') loadStats();
    if (page === 'rest') {
      checkRestAvailability();
      renderRestSites();
      loadRestLinks();
    }
    if (ZONES.has(page)) reportZone(page);
  }

  global.__adhdGoto = function (page) {
    if (!TITLES[page]) return;
    switchPage(page);
  };

  const DEFAULT_CHEERS = [
    '坚持就是胜利',
    '坐下来，就已经在赢',
    '这一小段，只做眼前这一件',
    '中断了没关系，回来就好',
    '做完比做多更重要',
    '你已经在坚持了',
    '慢一点，也算前进',
    '先开始，胜利会跟着来',
    '撑过这一小段，就很棒',
    '结束时，记得夸自己一句',
  ];

  function currentCheers() {
    const saved = Store.getCheers();
    return saved == null ? DEFAULT_CHEERS.slice() : saved.slice();
  }

  function renderCheerMarquee() {
    const track = $('#cheer-track');
    if (!track) return;
    const lines = currentCheers().filter((s) => String(s || '').trim());
    if (!lines.length) {
      track.innerHTML = '<p>点这里写一句鼓励的话</p>';
      track.style.animation = 'none';
      return;
    }
    const shown = lines.length === 1 ? lines : lines.concat(lines);
    track.innerHTML = shown.map((s) => `<p>${esc(s)}</p>`).join('');
    track.style.animation = lines.length < 2 ? 'none' : `cheer-roll ${Math.max(lines.length * 2.4, 8)}s linear infinite`;
  }

  function renderCheerEditor() {
    const list = $('#cheer-list');
    if (!list) return;
    const items = state.cheerDraft || [];
    if (!items.length) {
      list.innerHTML = '<div class="history-empty">还没有句子，在下面加一句</div>';
      return;
    }
    list.innerHTML = items.map((text, i) => `<div class="cheer-item">
      <div class="cheer-item-text">${esc(text)}</div>
      <button type="button" class="cheer-del" data-i="${i}">删除</button>
    </div>`).join('');
  }

  function openCheerEditor() {
    state.cheerDraft = currentCheers();
    renderCheerEditor();
    const input = $('#cheer-input');
    if (input) input.value = '';
    switchPage('cheers');
  }

  const DEFAULT_REST_SITES = [
    { url: 'https://www.bilibili.com', name: 'B站' },
    { url: 'https://www.xiaohongshu.com', name: '小红书' },
    { url: 'https://www.douyin.com', name: '抖音' },
  ];

  function clipChars(text, max) {
    return Array.from(String(text || '')).slice(0, max).join('');
  }

  function utf8Bytes(text) {
    return new TextEncoder().encode(String(text || '')).length;
  }

  function siteLabel(site) {
    let text = site && site.name ? String(site.name).trim() : '';
    if (!text) {
      try { text = new URL(site.url).hostname.replace(/^www\./, ''); }
      catch { text = site && site.url ? site.url : '链接'; }
    }
    return clipChars(text, 10);
  }

  function siteMark(site) {
    const host = (() => { try { return new URL(site.url).hostname; } catch { return ''; } })();
    if (host.includes('bilibili')) return { ch: 'b', cls: 'bili' };
    if (host.includes('xiaohongshu')) return { ch: '红', cls: 'xhs' };
    if (host.includes('douyin')) return { ch: '抖', cls: 'dy' };
    const name = siteLabel(site);
    return { ch: name.slice(0, 1), cls: '' };
  }

  function linkHost(url) {
    try { return new URL(url).hostname.replace(/^www\./, ''); }
    catch { return url; }
  }

  function renderRestLinks() {
    const box = $('#rest-inbox');
    const list = $('#rest-link-list');
    if (!box || !list) return;
    const items = state.restLinks || [];
    if (!items.length) {
      box.classList.add('hidden');
      list.innerHTML = '';
      return;
    }
    box.classList.remove('hidden');
    list.innerHTML = items.map((item) => `<div class="rest-link-row">
      <a class="rest-link" href="${esc(item.url)}" target="_blank" rel="noopener">
        <span class="rest-link-text">${esc(item.content || '打开这个网页')}</span>
        <span class="rest-link-host">${esc(linkHost(item.url))}</span>
      </a>
      <button type="button" class="rest-link-del" data-id="${item.id}" aria-label="删除">×</button>
    </div>`).join('');
  }

  async function loadRestLinks() {
    try {
      const data = await API.restLinks();
      state.restLinks = Array.isArray(data) ? data : [];
      renderRestLinks();
    } catch {}
  }

  function renderRestSites() {
    const grid = $('#rest-site-grid');
    if (!grid) return;
    const sites = state.restSites == null ? DEFAULT_REST_SITES : state.restSites;
    if (!sites.length) {
      grid.innerHTML = '<div class="rest-site-empty">还没有链接，在下面输入一个网址</div>';
      return;
    }
    grid.innerHTML = sites.map((site, i) => {
      const mark = siteMark(site);
      const color = mark.cls ? '' : ` style="background:${siteColor(site.url)}"`;
      return `<div class="rest-site-card">
        <button type="button" class="rest-site-del" data-i="${i}" aria-label="删除">×</button>
        <a class="rest-site" href="${esc(site.url)}" target="_blank" rel="noopener">
          <span class="site-ico ${mark.cls}"${color}>${esc(mark.ch)}</span>
          <span class="site-name">${esc(siteLabel(site))}</span>
        </a>
      </div>`;
    }).join('');
  }

  function siteColor(url) {
    let n = 0;
    for (const c of url) n = (n * 33 + c.charCodeAt(0)) >>> 0;
    const palette = ['#6d5efc', '#1aa37a', '#ff8a3d', '#3d7eff', '#e2564a'];
    return palette[n % palette.length];
  }

  function normalizeSiteUrl(raw) {
    let text = String(raw || '').trim();
    if (!text) return '';
    if (!/^https?:\/\//i.test(text)) text = 'https://' + text;
    try {
      const u = new URL(text);
      if (u.protocol !== 'http:' && u.protocol !== 'https:') return '';
      if (!u.hostname || u.hostname.indexOf(' ') >= 0 || !u.hostname.includes('.')) return '';
      if ((u.pathname === '/' || u.pathname === '') && !u.search && !u.hash) return u.origin;
      return u.href;
    } catch { return ''; }
  }

  function storedRestSites() {
    const android = global.Android;
    if (NativeBridge.isNative() && android && typeof android.restSitesReady === 'function') {
      try {
        if (!android.restSitesReady()) return null;
        const list = JSON.parse(android.getRestSites() || '[]');
        return Array.isArray(list) ? list : [];
      } catch { return null; }
    }
    return Store.getRestSites();
  }

  function presentSite(site) {
    const url = normalizeSiteUrl(site && site.url);
    if (!url || utf8Bytes(url) > 2048) return null;
    let name = site && site.name ? String(site.name).trim() : '';
    if (!name || name.startsWith('http://') || name.startsWith('https://')) {
      try { name = new URL(url).hostname.replace(/^www\./, ''); }
      catch { name = '链接'; }
    }
    return { url, name: clipChars(name, 10) };
  }

  /** 收藏只留在这台手机上。第一次打开时，把服务器上已有的链接拷过来，之后不再回写。 */
  function adoptRestSites() {
    const local = storedRestSites();
    if (local) {
      state.restSites = local.map(presentSite).filter(Boolean);
      renderRestSites();
      return;
    }
    if (state.settings && Array.isArray(state.settings.rest_sites)) {
      persistRestSites(state.settings.rest_sites);
      return;
    }
    state.restSites = null;
    renderRestSites();
  }

  function persistRestSites(list) {
    const next = (list || []).map(presentSite).filter(Boolean).slice(0, 20);
    const json = JSON.stringify(next);
    if (NativeBridge.isNative() && global.Android && typeof global.Android.saveRestSites === 'function') {
      try { global.Android.saveRestSites(json); } catch {}
    }
    Store.saveRestSites(next);
    state.restSites = next;
    renderRestSites();
  }

  // ---------- 事件绑定 ----------
  function bindEvents() {
    $('#login-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const u = $('#login-user').value.trim();
      const p = $('#login-pass').value;
      const err = $('#login-error');
      err.textContent = '';
      const btn = $('#login-submit');
      btn.disabled = true;
      try {
        const auth = await API.login(u, p);
        // 把访问令牌交给原生壳，用于 WS 长连接鉴权（浏览器里自动 no-op）
        if (auth && auth.access_token) NativeBridge.setToken(auth.access_token);
        enterApp();
      } catch (ex) {
        err.textContent = ex.message || '登录失败';
      } finally {
        btn.disabled = false;
      }
    });

    // 认证过期（仅在已进入 APP 后的请求失败时提示；登录页上的 401 不弹）
    global.addEventListener('auth:expired', () => {
      const onLogin = $('#app-view').classList.contains('hidden');
      if (state.ws) state.ws.close();
      $('#app-view').classList.add('hidden');
      $('#login-view').classList.remove('hidden');
      if (!onLogin) toast('登录已过期，请重新登录');
    });

    // 导航
    $$('.nav-item').forEach((n) => n.addEventListener('click', () => switchPage(n.dataset.page)));
    $('#logout-link').addEventListener('click', logout);
    $('#sync-btn').addEventListener('click', () => syncTasks(true));

    // 任务卡片点击 → 详情
    $('#todo-list').addEventListener('click', (e) => {
      const card = e.target.closest('.task-card');
      if (card) openTaskSheet(Number(card.dataset.id));
    });
    $$('[data-close-sheet]').forEach((el) => el.addEventListener('click', closeSheet));

    // 专注：点时长即开始。休息：点时长只设默认，点「开始休息」或点开链接才开始计时。
    $('#focus-durs').addEventListener('click', (e) => {
      const btn = e.target.closest('.dur-chip');
      if (btn) beginSession('focus', btn.dataset.min);
    });
    $('#focus-custom-go').addEventListener('click', () => beginSession('focus', $('#focus-custom').value));
    $('#focus-stop').addEventListener('click', stopSession);
    $('#rest-durs').addEventListener('click', (e) => {
      const btn = e.target.closest('.dur-chip');
      if (!btn) return;
      // 计时中不允许误触改默认；要改先停止
      const cur = state.activeSession;
      if (cur && cur.kind === 'rest' && cur.endsAt > Date.now()) {
        toast('先停止当前休息，再改默认时长');
        return;
      }
      setRestDefault(btn.dataset.min);
    });
    $('#rest-custom-go').addEventListener('click', () => {
      const cur = state.activeSession;
      if (cur && cur.kind === 'rest' && cur.endsAt > Date.now()) {
        toast('先停止当前休息，再改默认时长');
        return;
      }
      setRestDefault($('#rest-custom').value);
    });
    $('#rest-start').addEventListener('click', () => {
      const cur = state.activeSession;
      if (cur && cur.kind === 'rest' && cur.endsAt > Date.now()) return;
      const custom = ($('#rest-custom') && $('#rest-custom').value || '').trim();
      if (custom) {
        if (!setRestDefault(custom, { quiet: true })) return;
      }
      beginSession('rest', state.restMin || 5);
    });
    $('#rest-stop').addEventListener('click', stopSession);
    // 点开收到的链接 / 逛一逛：自动开休息计时
    const restBrowse = (e) => {
      const a = e.target.closest('a.rest-site, a.rest-link');
      if (!a) return;
      ensureRestTimerOnBrowse();
    };
    $('#rest-site-grid').addEventListener('click', restBrowse);
    $('#rest-link-list').addEventListener('click', restBrowse);
    $('#back-to-focus').addEventListener('click', () => switchPage('pomodoro'));
    $('#cheer-marquee').addEventListener('click', openCheerEditor);
    $('#cheer-list').addEventListener('click', (e) => {
      const btn = e.target.closest('.cheer-del');
      if (!btn) return;
      state.cheerDraft.splice(Number(btn.dataset.i), 1);
      renderCheerEditor();
    });
    $('#cheer-form').addEventListener('submit', (e) => {
      e.preventDefault();
      const input = $('#cheer-input');
      const text = input.value.trim();
      if (!text) { toast('写一句再添加'); return; }
      if (text.length > 40) { toast('一句最多 40 个字'); return; }
      if ((state.cheerDraft || []).includes(text)) { toast('这句话已经有了'); return; }
      if ((state.cheerDraft || []).length >= 30) { toast('最多 30 句'); return; }
      state.cheerDraft.push(text);
      input.value = '';
      renderCheerEditor();
    });
    $('#cheer-save').addEventListener('click', () => {
      Store.saveCheers((state.cheerDraft || []).slice());
      renderCheerMarquee();
      switchPage('pomodoro');
      toast('已保存');
    });
    $('#rest-site-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const input = $('#rest-site-url');
      const url = normalizeSiteUrl(input.value);
      if (!url) { toast('请输入有效网址'); return; }
      if (utf8Bytes(url) > 2048) { toast('这个网址超过 2048 字节，没法收藏'); return; }
      if (state.restSites == null) { toast('稍等一下，正在读取已有链接'); return; }
      const current = state.restSites.slice();
      if (current.some((s) => s.url === url)) { toast('这个网址已经在了'); return; }
      if (current.length >= 20) { toast('最多 20 个链接'); return; }
      let host = url;
      try { host = new URL(url).hostname.replace(/^www\./, ''); } catch {}
      persistRestSites(current.concat([{ url, name: clipChars(host, 10) }]));
      input.value = '';
      toast('已添加');
    });
    $('#rest-link-list').addEventListener('click', async (e) => {
      const btn = e.target.closest('.rest-link-del');
      if (!btn) return;
      e.preventDefault();
      e.stopPropagation();
      const id = Number(btn.dataset.id);
      try {
        await API.deleteRestLink(id);
        state.restLinks = (state.restLinks || []).filter((item) => item.id !== id);
        renderRestLinks();
      } catch (ex) {
        toast(ex.message || '删除失败');
      }
    });
    $('#rest-site-grid').addEventListener('click', async (e) => {
      const btn = e.target.closest('.rest-site-del');
      if (!btn) return;
      e.preventDefault();
      e.stopPropagation();
      const i = Number(btn.dataset.i);
      if (state.restSites == null) return;
      const current = state.restSites.slice();
      current.splice(i, 1);
      persistRestSites(current);
      toast('已删除');
    });

    // 历史分段
    $$('#history-seg .seg').forEach((b) => b.addEventListener('click', () => {
      $$('#history-seg .seg').forEach((x) => x.classList.remove('active'));
      b.classList.add('active');
      state.historyDays = Number(b.dataset.days);
      renderHistory();
    }));

    $('#clear-local-history').addEventListener('click', () => {
      const ledger = loadLedger();
      ledger.days = {};
      ledger.sessions = [];
      ledger.backfilled = true;
      Store.saveDailyStats(ledger);
      renderHistory();
      if (state.page === 'milestone') renderMilestone();
      toast('已清除本地计时记录');
    });

    // 提醒弹窗
    $('#reminder-dismiss').addEventListener('click', () => {
      const mode = $('#reminder-popup').dataset.mode;
      dismissCurrentNudge();
      dismissCurrentReminder();
      $('#reminder-popup').classList.add('hidden');
      // 延迟休息/专注：只重开计时，不切页面（外链上由壳内弹窗处理）。
      if (mode === 'session-rest') {
        beginSession('rest', state.pendingMinutes || state.restMin || 5, { keepReturnPage: true });
      }
      if (mode === 'session-focus') beginSession('focus', state.pendingMinutes || state.focusMin || 25);
    });
    $('#reminder-goto').addEventListener('click', () => {
      const mode = $('#reminder-popup').dataset.mode;
      dismissCurrentNudge();
      dismissCurrentReminder();
      $('#reminder-popup').classList.add('hidden');
      if (mode === 'nudge') return;
      if (mode === 'session-rest') {
        NativeBridge.clearRestReturnUrl();
        NativeBridge.endFocus();
        switchPage('pomodoro');
        return;
      }
      if (mode === 'session-focus') {
        switchPage('rest');
        return;
      }
      switchPage('todo');
      syncTasks();
    });
  }

  // ---------- 工具函数 ----------
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => (
      { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
    ));
  }
  /** 有截止时间才显示。逾期褐色，一天内橙黄，更远的用灰色。 */
  function dueLine(iso) {
    if (!iso) return '';
    const at = new Date(iso);
    if (isNaN(at)) return '';
    const left = at.getTime() - Date.now();
    const day = 24 * 60 * 60 * 1000;
    const tone = left < 0 ? 'due-over' : left <= day ? 'due-soon' : 'due-normal';
    return `<div class="task-due ${tone}">截止 ${fmtDate(iso)}</div>`;
  }

  function fmtDate(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    if (isNaN(d)) return iso;
    return `${d.getMonth() + 1}月${d.getDate()}日 ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  }

  // ---------- 启动 ----------
  document.addEventListener('DOMContentLoaded', () => {
    bindEvents();
    // 原生壳里显示「设置强提醒权限」入口
    if (NativeBridge.isNative()) {
      var permBtn = document.getElementById('native-permissions');
      if (permBtn) {
        permBtn.classList.remove('hidden');
        permBtn.addEventListener('click', () => NativeBridge.openPermissionGuide());
      }
    }
    // 先渲染缓存，避免白屏
    state.tasks = Store.getTasks();
    state.version = Store.getVersion();
    renderTodo();
    renderCheerMarquee();
    checkAuth();
  });

  // 供冒烟测试读取内部状态
  global.__ADHD_APP__ = state;
})(window);
