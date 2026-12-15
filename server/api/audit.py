"""审计页：管理员登录后查看累计曲线和各类待办。"""
from __future__ import annotations

import html
import json

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ..db import Database, get_db
from ..security import AUDIT_COOKIE, audit_token_ok, create_audit_token
from ..services.account_service import AccountService
from ..services.audit_service import AuditService

router = APIRouter(tags=["audit"])

STATUS_LABEL = {
    "pending": "未完成",
    "reviewing": "待审核",
    "rejected": "已驳回",
    "done": "已完成",
    "invalid": "已失效",
}


def _service(db: Database = Depends(get_db)) -> AuditService:
    return AuditService(db)


def _logged_in(request: Request) -> bool:
    return audit_token_ok(request.cookies.get(AUDIT_COOKIE))


def _cookie_secure(request: Request) -> bool:
    return request.url.scheme == "https"


@router.get("/audit", response_class=HTMLResponse)
def audit_page(
    request: Request,
    user: int | None = Query(default=None),
    error: str = "",
    service: AuditService = Depends(_service),
):
    if not _logged_in(request):
        ready = AccountService(service.db).has_admin()
        return HTMLResponse(_login_page(error == "1", ready))
    users = service.users()
    if not users:
        return HTMLResponse(_shell("还没有账号", "<p class='empty'>库里还没有 APP 账号。</p>", ""))
    uid = user if any(u["id"] == user for u in users) else users[0]["id"]
    snap = service.snapshot(uid)
    if not snap["user"]:
        return HTMLResponse(_shell("找不到这个账号", "<p class='empty'>这个账号不存在。</p>", ""))
    return HTMLResponse(_dashboard(users, snap))


@router.post("/audit/login")
def audit_login(
    request: Request,
    username: str = Form(default=""),
    password: str = Form(default=""),
    db: Database = Depends(get_db),
):
    ok = AccountService(db).admin_password_ok(username, password)
    if not ok:
        return RedirectResponse("/audit?error=1", status_code=303)
    response = RedirectResponse("/audit", status_code=303)
    response.set_cookie(
        AUDIT_COOKIE,
        create_audit_token(),
        httponly=True,
        samesite="lax",
        max_age=12 * 3600,
        path="/audit",
        secure=_cookie_secure(request),
    )
    return response


@router.post("/audit/logout")
def audit_logout(request: Request):
    response = RedirectResponse("/audit", status_code=303)
    response.delete_cookie(AUDIT_COOKIE, path="/audit", samesite="lax", secure=_cookie_secure(request))
    return response


def _login_page(failed: bool, ready: bool) -> str:
    notice = ""
    if not ready:
        notice = "<p class='warn'>还没有管理员。请在服务器上运行 ./scripts/account add-admin。</p>"
    elif failed:
        notice = "<p class='warn'>账号或密码不对。</p>"
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>审计登录</title>
{_css()}
</head><body>
<main class="login">
  <h1>审计</h1>
  <p class="sub">查看累计统计和待办记录。先登录管理员账号。</p>
  {notice}
  <form method="post" action="/audit/login">
    <label>账号<input name="username" autocomplete="username" required></label>
    <label>密码<input name="password" type="password" autocomplete="current-password" required></label>
    <button type="submit">进入</button>
  </form>
</main>
</body></html>"""


def _dashboard(users: list[dict], snap: dict) -> str:
    user = snap["user"]
    counts = snap["counts"]
    totals = snap["totals"]
    options = "".join(
        f"<option value='{u['id']}'{' selected' if u['id']==user['id'] else ''}>{html.escape(u['username'])}</option>"
        for u in users
    )
    chart = json.dumps(snap["chart"], ensure_ascii=False)
    name = html.escape(user["display_name"] or user["username"])
    body = f"""
<header class="top">
  <div>
    <h1>审计</h1>
    <p class="sub">账号 {name}（{html.escape(user['username'])}）</p>
  </div>
  <div class="top-actions">
    <form method="get" action="/audit">
      <select name="user" onchange="this.form.submit()">{options}</select>
    </form>
    <form method="post" action="/audit/logout"><button type="submit" class="ghost">退出</button></form>
  </div>
</header>
<section class="nums">
  {_num(totals['focus'], '累计专注', '分钟')}
  {_num(totals['rest'], '累计休息', '分钟')}
  {_num(totals['completed'], '累计完成', '件')}
  {_num(totals['postponed'], '累计推迟', '次')}
  {_num(counts['pending'], '未完成', '件')}
  {_num(counts['reviewing'], '待审核', '件')}
  {_num(counts['rejected'], '已驳回', '件')}
  {_num(counts['done'], '已完成', '件')}
</section>
<section class="panel">
  <h2>累计曲线</h2>
  <p class="sub">线是从第一天加到当天的总数。最近一段画在图里，上面的数字是全部累计。</p>
  <div class="chart-block">
    <h3>专注和休息（分钟）</h3>
    <canvas id="chart-time" height="280"></canvas>
  </div>
  <div class="chart-block">
    <h3>完成和推迟（件 / 次）</h3>
    <canvas id="chart-count" height="280"></canvas>
  </div>
</section>
{_task_section('完成情况', snap['groups']['done'], '还没有完成的待办')}
{_task_section('待审核', snap['groups']['reviewing'], '没有等审核的待办')}
{_task_section('驳回的待办', snap['groups']['rejected'], '没有被驳回的待办')}
{_task_section('未完成待办', snap['groups']['pending'], '没有未完成的待办')}
{_task_section('历史待办', snap['history'], '还没有待办记录')}
<script id="chart-data" type="application/json">{chart}</script>
<script>{_chart_script()}</script>
"""
    return _shell("审计", body, "")


def _num(value: int, label: str, unit: str) -> str:
    return f"<div class='num'><b>{int(value)}</b><span>{html.escape(label)}</span><small>{html.escape(unit)}</small></div>"


def _task_section(title: str, tasks: list[dict], empty: str) -> str:
    if not tasks:
        rows = f"<p class='empty'>{html.escape(empty)}</p>"
    else:
        body = "".join(_task_row(t) for t in tasks)
        rows = f"<table><thead><tr><th>待办</th><th>状态</th><th>时间</th><th>说明</th></tr></thead><tbody>{body}</tbody></table>"
    return f"<section class='panel'><h2>{html.escape(title)} <small>{len(tasks)}</small></h2>{rows}</section>"


def _task_row(task: dict) -> str:
    status = STATUS_LABEL.get(task["status"], task["status"])
    when = task.get("completed_at") or task.get("created_at") or ""
    note = task.get("reject_reason") or task.get("completion_feedback") or task.get("status_reason") or task.get("description") or ""
    return (
        "<tr>"
        f"<td><strong>{html.escape(task['title'])}</strong></td>"
        f"<td>{html.escape(status)}</td>"
        f"<td class='when'>{html.escape(_short_time(when))}</td>"
        f"<td>{html.escape(note)}</td>"
        "</tr>"
    )


def _short_time(value: str) -> str:
    text = (value or "").replace("T", " ")
    return text[:16]


def _shell(title: str, body: str, extra: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title>
{_css()}
</head><body>
<main class="page">{body}</main>
{extra}
</body></html>"""


def _css() -> str:
    return """<style>
:root{--ink:#1f2333;--soft:#6b7080;--line:#e6e8f0;--brand:#6d5efc;--bg:#f6f7fb}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
.page{max-width:1080px;margin:0 auto;padding:28px 20px 64px}
.login{max-width:420px;margin:10vh auto;background:#fff;border-radius:16px;padding:28px;box-shadow:0 8px 30px rgba(31,35,51,.06)}
h1{font-size:28px;margin:0}
h2{font-size:18px;margin:0 0 12px}
h2 small{color:var(--soft);font-weight:500}
h3{font-size:14px;margin:0 0 8px;color:var(--soft);font-weight:600}
.sub{color:var(--soft);margin:6px 0 0}
.top{display:flex;justify-content:space-between;gap:16px;align-items:flex-end;margin-bottom:20px}
.top-actions{display:flex;gap:8px;align-items:center}
select,input{font:inherit;border:1px solid var(--line);border-radius:10px;padding:10px 12px;background:#fff;color:var(--ink)}
label{display:block;margin-top:14px;color:var(--soft);font-size:13px}
label input{display:block;width:100%;margin-top:6px}
button{margin-top:16px;background:var(--brand);color:#fff;border:0;border-radius:10px;padding:10px 16px;font:inherit;cursor:pointer}
button.ghost{background:#fff;color:var(--ink);border:1px solid var(--line);margin-top:0}
.warn{background:#fff4ee;color:#9a3412;border-radius:10px;padding:10px 12px}
.nums{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:16px}
.num{background:#fff;border-radius:14px;padding:14px 16px}
.num b{display:block;font-size:26px}
.num span{color:var(--soft);font-size:13px}
.num small{color:#9aa0b4}
.panel{background:#fff;border-radius:16px;padding:18px;margin-top:12px}
.chart-block{margin-top:16px}
canvas{width:100%;height:280px;display:block}
table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:10px 8px;border-top:1px solid var(--line);vertical-align:top}
th{color:var(--soft);font-size:12px;font-weight:600}
.when{white-space:nowrap;color:var(--soft);font-size:13px}
.empty{color:var(--soft)}
@media(max-width:800px){.nums{grid-template-columns:repeat(2,1fr)}.top{flex-direction:column;align-items:stretch}}
</style>"""


def _chart_script() -> str:
    return r"""
const raw = JSON.parse(document.getElementById('chart-data').textContent || '[]');
draw('chart-time', [
  {key:'focus', name:'累计专注', color:'#6d5efc'},
  {key:'rest', name:'累计休息', color:'#1aa37a'}
]);
draw('chart-count', [
  {key:'completed', name:'累计完成', color:'#ff8a3d'},
  {key:'postponed', name:'累计推迟', color:'#c2410c'}
]);
function draw(id, series){
  const canvas = document.getElementById(id);
  const dpr = window.devicePixelRatio || 1;
  const width = canvas.clientWidth || 640;
  const height = 280;
  canvas.width = width * dpr;
  canvas.height = height * dpr;
  const ctx = canvas.getContext('2d');
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, width, height);
  if (!raw.length){
    ctx.fillStyle = '#6b7080';
    ctx.font = '14px sans-serif';
    ctx.fillText('还没有可画的累计数据', 16, 40);
    return;
  }
  const pad = {l:48, r:16, t:16, b:36};
  const plotW = width - pad.l - pad.r;
  const plotH = height - pad.t - pad.b;
  const maxV = Math.max(1, ...series.flatMap(s => raw.map(p => p[s.key] || 0)));
  ctx.strokeStyle = '#e6e8f0';
  ctx.lineWidth = 1;
  for (let i = 0; i < 4; i++){
    const y = pad.t + plotH * i / 3;
    ctx.beginPath();
    ctx.moveTo(pad.l, y);
    ctx.lineTo(width - pad.r, y);
    ctx.stroke();
    ctx.fillStyle = '#9aa0b4';
    ctx.font = '12px sans-serif';
    ctx.fillText(String(Math.round(maxV * (3 - i) / 3)), 4, y + 4);
  }
  const step = raw.length === 1 ? 0 : plotW / (raw.length - 1);
  series.forEach(s => {
    ctx.beginPath();
    ctx.strokeStyle = s.color;
    ctx.lineWidth = 2;
    raw.forEach((p, i) => {
      const x = pad.l + step * i;
      const y = pad.t + plotH * (1 - (p[s.key] || 0) / maxV);
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.stroke();
  });
  ctx.fillStyle = '#6b7080';
  ctx.font = '12px sans-serif';
  const first = raw[0].day.slice(5);
  const last = raw[raw.length - 1].day.slice(5);
  ctx.fillText(first, pad.l, height - 12);
  ctx.fillText(last, width - pad.r - 36, height - 12);
  series.forEach((s, i) => {
    const x = pad.l + i * 120;
    ctx.fillStyle = s.color;
    ctx.fillRect(x, height - 14, 10, 10);
    ctx.fillStyle = '#1f2333';
    ctx.fillText(s.name, x + 14, height - 5);
  });
}
window.addEventListener('resize', () => {
  draw('chart-time', [
    {key:'focus', name:'累计专注', color:'#6d5efc'},
    {key:'rest', name:'累计休息', color:'#1aa37a'}
  ]);
  draw('chart-count', [
    {key:'completed', name:'累计完成', color:'#ff8a3d'},
    {key:'postponed', name:'累计推迟', color:'#c2410c'}
  ]);
});
"""
