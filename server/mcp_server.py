"""ADHD 服务 MCP Server（stdio）。

运行形态：作为本地 MCP 进程由 AI agent 平台拉起；通过 ADHD_API_KEY 携带账号身份，
经 HTTP 调用云服务端点。每个接口天然隔离不同用户数据。

设计原则（读的口子开大，写的口子收窄）：
- 读：任务列表、操作记录、统计、历史反馈——尽量开放，让 AI 充分了解用户。
- 写：创建/更新/改状态/软删除任务、管提醒、写分析结论——充分但可控，判定权在 AI。
- 所有写操作在 reason/detail 里附理由，服务端会同步到 APP 展示。

工具描述本质写给 AI 的提示词，按核心代码标准撰写，故此处描述详尽。
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer

API_BASE = os.environ.get("ADHD_API_BASE", "http://127.0.0.1:8443/api/v1").rstrip("/")
API_KEY = os.environ.get("ADHD_API_KEY", "")

server = MCPServer(
    name="adhd",
    instructions=(
        "这是 ADHD 任务分解与注意力管理系统的服务端 MCP 接口。"
        "核心理念：顺应天性而非压抑——一天只推一件事、和昨天的自己比、防误删（软删除）。"
        "完成判定权在 AI：用户点完成只是进入审核，需由你核验；核验不通过时把任务打回为"
        " rejected 并附一句温和安慰鼓励的话。你改任务状态时务必在 reason 里附理由，"
        "服务端会同步到用户手机展示。静默期（21:00后/10:00前/12:00-14:00）不要创建提醒。"
        "要把一篇网页发给用户在手机休息区点开，用 send_rest_link；"
        "叫人回电脑前用 nudge_while_resting（待办/番茄/休息/历史/里程碑都会弹，"
        "只有番茄专注计时中才顺延）。"
    ),
    version="0.1.0",
)


def _client() -> httpx.Client:
    if not API_KEY:
        raise RuntimeError("缺少 ADHD_API_KEY 环境变量，请在 MCP 配置里设置")
    return httpx.Client(
        base_url=API_BASE,
        headers={"Authorization": f"Bearer {API_KEY}"},
        timeout=15.0,
    )


def _request(method: str, path: str, **kwargs) -> Any:
    with _client() as c:
        resp = c.request(method, path, **kwargs)
    if resp.status_code >= 400:
        try:
            err = resp.json().get("error", {})
            msg = err.get("message", resp.text)
        except Exception:
            msg = resp.text
        return {"ok": False, "error": f"HTTP {resp.status_code}: {msg}"}
    if resp.status_code == 204:
        return {"ok": True}
    return resp.json()


# ==================== 读数据 ====================
@server.tool(
    name="list_tasks",
    description=(
        "查询当前账号的待办任务列表（含状态、优先级、是否推荐、截止时间）。"
        "什么时候用：需要了解用户当前有哪些任务、拆解现状、哪些被 AI 标为今日推荐时。"
        "返回 version 字段是待办列表版本号，可用于判断数据是否变化。"
    ),
)
def list_tasks(include_done: bool = False) -> str:
    path = "/tasks/all" if include_done else "/tasks"
    return json.dumps(_request("GET", path), ensure_ascii=False)


@server.tool(
    name="get_task",
    description="按 ID 查询单个任务的完整信息（含完成反馈、打回原因、状态理由）。",
)
def get_task(task_id: int) -> str:
    return json.dumps(_request("GET", f"/tasks/{task_id}"), ensure_ascii=False)


@server.tool(
    name="list_operation_logs",
    description=(
        "查询分条的操作流水：每条含时间、动作类型、涉及任务、来源（user=用户 / ai=AI）。"
        "什么时候用：分析用户行为模式、区分用户行为与 AI 行为、统计延迟次数时。"
    ),
)
def list_operation_logs(limit: int = 100) -> str:
    return json.dumps(_request("GET", f"/tasks/meta/operation-logs?limit={limit}"), ensure_ascii=False)


@server.tool(
    name="list_feedbacks",
    description=(
        "查询完成反馈和延迟理由的原文记录（kind=complete / postpone）。"
        "什么时候用：了解用户完成任务时的状态、拖延的理由，用于个性化拆任务和提醒时机。"
    ),
)
def list_feedbacks(limit: int = 100) -> str:
    return json.dumps(_request("GET", f"/tasks/meta/feedbacks?limit={limit}"), ensure_ascii=False)


@server.tool(
    name="get_stats",
    description=(
        "查询统计数据：今日/本周专注分钟数、完成数、延迟次数、与上周同期的进步百分比、"
        "以及给用户的温和评价文案。什么时候用：生成日报周报、判断是否需要提醒拆细任务、"
        "决定是否触发点赞奖励时。"
    ),
)
def get_stats() -> str:
    return json.dumps(_request("GET", "/stats"), ensure_ascii=False)


@server.tool(
    name="get_history",
    description="查询最近 N 天已完成的任务与专注/休息会话明细，用于月度总结和行为改善分析。",
)
def get_history(days: int = 7) -> str:
    return json.dumps(_request("GET", f"/history?days={days}"), ensure_ascii=False)


@server.tool(
    name="get_report_data",
    description="获取用于生成月度报表/定时分析的全部取数（统计+历史+反馈），一次拿全。",
)
def get_report_data() -> str:
    return json.dumps(_request("GET", "/reports/report-data"), ensure_ascii=False)


# ==================== 写任务 ====================
@server.tool(
    name="create_task",
    description=(
        "创建任务或子任务，把任务拆分结果直接注入数据库。"
        "什么时候用：用户在 agent 平台发布任务后，由你拆解并逐条创建。"
        "参数：title 必填；description 描述；priority 优先级(0-100，越大越重要)；"
        "recommended 是否设为今日聚焦推荐（遵守「一天一两件事」，推荐任务不要超过 2 个）；"
        "due_at 截止时间 ISO8601。冷启动时信息少，先给默认拆解让用户改，比让用户从零填容易。"
    ),
)
def create_task(
    title: str,
    description: str = "",
    priority: int = 0,
    recommended: bool = False,
    due_at: str | None = None,
) -> str:
    payload: dict[str, Any] = {
        "title": title, "description": description,
        "priority": priority, "recommended": recommended,
    }
    if due_at:
        payload["due_at"] = due_at
    return json.dumps(_request("POST", "/tasks", json=payload), ensure_ascii=False)


@server.tool(
    name="update_task",
    description=(
        "更新任务：调整优先级、修改拆分、补充描述、改截止时间、改推荐状态。"
        "什么时候用：用户在执行中发现拆分太粗、请求更新待办列表时。"
        "只传需要改的字段，未传字段保持不变。"
    ),
)
def update_task(
    task_id: int,
    title: str | None = None,
    description: str | None = None,
    priority: int | None = None,
    recommended: bool | None = None,
    due_at: str | None = None,
) -> str:
    payload: dict[str, Any] = {}
    for key, val in (
        ("title", title), ("description", description), ("priority", priority),
        ("recommended", recommended), ("due_at", due_at),
    ):
        if val is not None:
            payload[key] = val
    return json.dumps(_request("PATCH", f"/tasks/{task_id}", json=payload), ensure_ascii=False)


@server.tool(
    name="set_task_status",
    description=(
        "主动更新任务状态——判定权在你。状态取值：pending 待办 / reviewing 审核中 / "
        "done 已完成 / rejected 被打回未完成 / invalid 已失效。"
        "什么时候用：核验时发现任务其实已完成（用户没在 APP 点完成）可置 done；"
        "判定任务已无意义可置 invalid。务必在 reason 附一句理由，会同步到用户手机展示，"
        "避免用户发现状态变化却一头雾水。注意状态不能从 invalid 再改回来。"
    ),
)
def set_task_status(task_id: int, status: str, reason: str = "") -> str:
    return json.dumps(
        _request("PATCH", f"/tasks/{task_id}/status", json={"status": status, "reason": reason}),
        ensure_ascii=False,
    )


@server.tool(
    name="verify_completion",
    description=(
        "核验用户标记完成的任务（用户点完成后任务进入 reviewing 审核阶段）。"
        "passed=True 核验通过→任务变 done；passed=False 核验不通过→任务打回 rejected 为未完成。"
        "【重要】核验不通过时，reason 必须是一句温和的安慰+鼓励的话（如「这次好像有点卡，"
        "没关系，我们把它拆细一点再来」），它会显示在用户手机任务下方，绝不能用生硬或批评的语气。"
        "核验模式（简单/中等/困难）是你在自己侧设置的君子协定，服务端不强制。"
    ),
)
def verify_completion(task_id: int, passed: bool, reason: str = "") -> str:
    return json.dumps(
        _request("POST", f"/tasks/{task_id}/verify", params={"passed": passed, "reason": reason}),
        ensure_ascii=False,
    )


@server.tool(
    name="delete_task",
    description=(
        "软删除任务（进回收站，可恢复，兜住误删）。这是唯一的删除口。"
        "什么时候用：确认任务重复、无意义时。不要用于核验不通过——那种情况用 verify_completion 打回。"
    ),
)
def delete_task(task_id: int) -> str:
    return json.dumps(_request("DELETE", f"/tasks/{task_id}"), ensure_ascii=False)


# ==================== 管提醒 ====================
@server.tool(
    name="create_reminder",
    description=(
        "创建提醒：时机和内容由你定，结合延迟理由数据越调越准。"
        "trigger_at 用 ISO8601（如 2026-12-15T09:30:00+08:00）。"
        "【硬约束】提醒时间不能落在静默期：21:00 后、10:00 前、12:00-14:00，服务端会拒绝。"
        "反提醒疲劳：同一任务提醒两次没回应会静默，请珍惜提醒次数。"
    ),
)
def create_reminder(trigger_at: str, content: str = "", task_id: int | None = None) -> str:
    payload: dict[str, Any] = {"trigger_at": trigger_at, "content": content}
    if task_id is not None:
        payload["task_id"] = task_id
    return json.dumps(_request("POST", "/reminders", json=payload), ensure_ascii=False)


@server.tool(
    name="list_reminders",
    description="查询提醒状态：哪些提醒发过、用户如何回应（status）、延迟了几次。",
)
def list_reminders(status: str | None = None) -> str:
    path = "/reminders" + (f"?status={status}" if status else "")
    return json.dumps(_request("GET", path), ensure_ascii=False)


@server.tool(
    name="nudge_while_resting",
    description=(
        "发一条消息把注意力拉回工作电脑。"
        "什么时候用：你在工作电脑上做完一件事（例如编码任务完成），需要用户回到电脑前继续。"
        "待办、番茄页、休息区（含外链网页）、历史、里程碑都会立刻弹窗；"
        "只有「番茄专注计时正在进行」时才会顺延，结束后再弹。"
        "若手机当时完全离线，消息会挂起最多 30 分钟，等 APP 任意页重新上线再补弹一次。"
        "content 写给人看的一句话，温和、具体，说明电脑上发生了什么、要他回去做什么。"
    ),
)
def nudge_while_resting(content: str) -> str:
    return json.dumps(_request("POST", "/nudges", json={"content": content}), ensure_ascii=False)


@server.tool(
    name="send_rest_link",
    description=(
        "给用户的休息区发一条带网页链接的消息。"
        "什么时候用：你找到一篇技术文档、说明页或文章，想让用户在手机休息区里点开看。"
        "用户打开休息区就能看到这句话，点一下就在手机里打开这个网页。"
        "消息会留在休息区，直到用户自己删掉。它不会打断待办或番茄。"
        "content 写一句简短说明（这个链接是什么），url 必须是 http 或 https 网页地址。"
        "不要用它把人从休息里叫回电脑；叫人回去用 nudge_while_resting。"
    ),
)
def send_rest_link(content: str, url: str) -> str:
    return json.dumps(
        _request("POST", "/rest-links", json={"content": content, "url": url}),
        ensure_ascii=False,
    )


# ==================== 交作业 ====================
@server.tool(
    name="save_report",
    description=(
        "把定时分析结论/推荐、月度报表数据写回服务端，APP 取数只做可视化。"
        "period 如 2026-12；kind 常用 monthly / analysis；content 是给人看的结论文字，"
        "data 是结构化数据（JSON 对象）供图表渲染。同一 period+kind 会覆盖更新。"
    ),
)
def save_report(period: str, content: str, data: dict | None = None, kind: str = "monthly") -> str:
    return json.dumps(
        _request("PUT", f"/reports/{period}", json={
            "period": period, "kind": kind, "content": content, "data": data or {},
        }),
        ensure_ascii=False,
    )


if __name__ == "__main__":
    server.run(transport="stdio")
