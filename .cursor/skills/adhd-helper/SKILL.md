---
name: adhd-helper
description: >-
  Manage ADHD Helper tasks via the adhd MCP: create/split todos,
  verify completions, schedule reminders, rest links, and reports for the
  signed-in account. Use when the user mentions ADHD helper, 专注一下, todos,
  reminders, audit/portal, or asks to sync/manage tasks for the signed-in user.
---

# ADHD Helper

本 skill 配合 Cursor 里的 `adhd` MCP，服务「专注一下」任务与注意力系统。

## 何时使用

- 用户要新增、拆分、调整、完成核验待办
- 要发提醒、休息区链接、拉回工作电脑
- 要查统计/历史/写周报月报
- 提到 APP、审计页、MCP 接入

## 必做原则

1. 一天只推一件事：`recommended=true` 最多 2 个。
2. 和昨天的自己比，禁止与他人排名。
3. 完成判定权在 AI：用户点完成 → `reviewing`；用 `verify_completion` 核验。
   - 不通过：`passed=false`，`reason` 必须是温和安慰+鼓励，禁止生硬批评。
4. 改状态必填 `reason`，会同步到手机。
5. 静默期（21:00 后 / 10:00 前 / 12:00–14:00）不要 `create_reminder`。
6. 删除只用软删除工具；核验不通过不要删任务。
7. 数据不全时先给默认可改拆解，降低冷启动门槛。

## MCP 用法速查

优先调用 Cursor 已配置的 `adhd` MCP（stdio → `server.mcp_server`）。

| 场景 | 工具 |
|------|------|
| 看现状 | `list_tasks` / `get_task` / `list_operation_logs` / `list_feedbacks` |
| 拆任务写入 | `create_task` / `update_task` |
| 核验完成 | `verify_completion`；主动改状态 `set_task_status` |
| 提醒 | `create_reminder` / `list_reminders` |
| 休息区 | `send_rest_link` / `nudge_while_resting` |
| 报表 | `get_report_data` / `save_report` / `get_stats` / `get_history` |

更细的工具边界见同目录 `mcp-tools.md`。

## 环境约定

- 服务地址与 MCP Key 只放在本机 Cursor MCP / 环境变量里，不要写进仓库
- MCP env：`ADHD_API_BASE`（如 `http://127.0.0.1:8443/api/v1` 或你的公网 `/api/v1`），`ADHD_API_KEY` 对应用户账号
- 本地进程 cwd：仓库根目录，用项目 `.venv` 的 Python 跑 `-m server.mcp_server`
- APP 用户与 MCP Key 一一对应；不要串账号

## 工作流示例

**用户发来一批待办** → `list_tasks` → 拆成小步 → `create_task`（最多 2 个 recommended）→ 需要时 `create_reminder`。

**用户说做完了 / 给截图** → `list_tasks(include_done=true)` 找 `reviewing` → `verify_completion`。

**用户在休息** → `send_rest_link` 或 `nudge_while_resting`，不要刷屏。
