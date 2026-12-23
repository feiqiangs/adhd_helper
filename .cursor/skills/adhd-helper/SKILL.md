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

0. **强制通知是 P0**：需要用户回电脑时用 `force_notify`；手机必须能感知（弹窗/通知）。只有番茄专注计时中才顺延。改这条链路要当核心回归，不能「服务端 delivered 了手机却没反应」。
1. 一天只推一件事：`recommended=true` 最多 2 个。
2. 和昨天的自己比，禁止与他人排名。
3. 完成判定权在 AI：用户点完成 → `reviewing`；用 `verify_completion` 核验。
   - 不通过：`passed=false`，`reason` 必须是温和安慰+鼓励，禁止生硬批评。
4. 改状态必填 `reason`，会同步到用户手机展示。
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
| 强制通知 / 休息区 | `force_notify` / `send_rest_link` |
| 报表 | `get_report_data` / `save_report` / `get_stats` / `get_history` |

更细的工具边界见同目录 `mcp-tools.md`。

## 云端更新（硬约束）

- 云端 `~/adhd_helper` **不能** `git clone` / `fetch` / `pull`，不要让用户跑 `deploy-update.sh`。
- 更新一律 `curl` raw.githubusercontent.com，或 `./scripts/curl-update.sh <branch> <路径...>`，改了 `server/` 再 `./scripts/start-server.sh`。

## 环境约定（极易配错）

- **只认本机 MCP / 环境变量里的地址与 Key，不要把真实域名或 Key 写进仓库。**
- `ADHD_API_BASE` 必须是 **AI 所在机器能访问到的公网（或内网）完整地址**，并带端口与路径，例如：
  - `http://你的域名:8443/api/v1`
  - `http://公网IP:8443/api/v1`
- **不要**把 `ADHD_API_BASE` 写成 `http://127.0.0.1:8443/api/v1`，除非 MCP 进程就跑在那台云服务器本机；写错时请求打到 AI 电脑本地，服务端与手机都收不到。
- **不要**漏端口（默认不是 80/443 时必须写 `:8443`）。
- `ADHD_API_KEY` 必须是 **目标用户** 在 `/portal` 里复制的 Key；换账号就换 Key，否则消息进了别人的账号。
- 正确做法：用浏览器打开对外地址的 `/portal`，登录后一键复制 MCP 配置到 AI 工具。

## 提醒怎么选工具

- 普通到点提醒 → `create_reminder`（会推到手机；专注计时中会顺延）
- 强制通知拉回电脑 → `force_notify`（任意页弹窗；仅番茄专注计时中顺延）
- 给休息区留一个可点开的网页 → `send_rest_link`（不是弹窗召回）

## 工作流示例

**用户发来一批待办** → `list_tasks` → 拆成小步 → `create_task`（最多 2 个 recommended）→ 需要时 `create_reminder`。

**用户说做完了 / 给截图** → `list_tasks(include_done=true)` 找 `reviewing` → `verify_completion`。

**需要用户回电脑** → `force_notify`；只想塞一篇阅读材料 → `send_rest_link`。不要刷屏。
