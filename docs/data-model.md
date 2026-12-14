# 数据模型与任务状态机

> 这份文档是写给 AI 的：让 agent 理解数据怎么存、状态怎么流转，才不会把数据写乱。

## 一、表结构概览

| 表 | 用途 | 关键字段 |
| --- | --- | --- |
| `users` | 账号与密钥 | `id`, `username`, `api_key`(Bearer), `password_hash` |
| `tasks` | 任务/子任务 | `id`, `user_id`, `title`, `status`, `priority`, `recommended`, `due_at`, `reject_reason`, `status_reason`, `deleted` |
| `operation_logs` | 分条操作流水 | `action`, `source`(user/ai), `task_id`, `created_at` |
| `feedbacks` | 完成反馈/延迟理由原文 | `kind`(complete/postpone), `content`, `task_id` |
| `focus_sessions` | 专注/休息计时会话 | `kind`(focus/rest), `duration_s`, `started_at`, `ended_at` |
| `reminders` | 提醒 | `trigger_at`, `status`, `source`, `snooze_count` |
| `settings` | 用户设置 | `focus_minutes`, `rest_minutes`, `quiet_hours`, `work_windows`, `rest_blackout`, `day_start` |
| `todo_versions` | 待办列表版本号 | `user_id`, `version` |
| `reports` | AI 写入的分析结论/月报 | `period`, `kind`, `content`, `data`(JSON) |
| `notifications` | 兜底通知 | `kind`, `payload`, `read` |

所有写操作都带 `user_id` 隔离；DB 变更走 `db.py` 的可回滚迁移。

## 二、任务状态机（唯一权威：`server/state_machine.py`）

```
             用户点完成                 AI 核验通过
  pending ──────────────► reviewing ──────────────────► done
     ▲                        │                          │
     │                        │ AI 核验不通过             │ 误操作回退
     │                        ▼ (附安慰话)               ▼
     └──────────────────── rejected                    pending
                              │
                              │ 用户再次点完成 → reviewing
                              ▼
                           reviewing

  任意状态 ── AI 判定无意义 ──► invalid   (不可再改回)
  任意状态 ── 删除 ──► deleted=1 (软删除，回收站)
```

- `pending` 待办：默认，出现在待办列表
- `reviewing` 审核中：出现在待办列表，等待 AI 核验
- `rejected` 被打回：出现在待办列表，显示安慰话，可再次完成
- `done` 已完成：不出现在待办列表，进「历史」
- `invalid` 已失效：AI 判定无意义，终态
- 活跃状态 = `{pending, reviewing, rejected}` = 待办列表可见的状态

### 允许的转移（`ensure_transition` 会校验，非法转移返回 409）

| from → to | 是否允许 |
| --- | --- |
| pending → reviewing / done / invalid | ✅ |
| reviewing → done / rejected / invalid / pending | ✅ |
| rejected → reviewing / done / invalid | ✅ |
| done → pending / invalid | ✅ |
| invalid → 任意（除自身） | ❌ |

**给 AI 的提醒**：
- 想标记「用户已完成但没在 APP 点」→ 用 `set_task_status(status=done)`，不要用 verify。
- 想「打回」敷衍完成 → 用 `verify_completion(passed=false, reason=一句安慰鼓励)`，别用生硬的批评。
- 想「删掉」重复任务 → 用 `delete_task`（软删除）；核验不通过不要用删除。
- 改状态时**一定要写 reason**，会同步到用户手机展示。

## 三、待办版本号与同步

- 每次任务写操作（增/改/状态/删）都在**同一事务**内把 `todo_versions.version` +1。
- APP 拿本地 `version` 调 `/api/v1/sync/tasks?version=N`：
  - 与服务端一致 → `changed=false`，不传任务，保留本地缓存；
  - 不一致 → `changed=true`，返回全量任务，**以服务端为准**覆盖缓存。
- 长连接推送 `task_updated` 事件也带 `version`，APP 据此判断缓存是否过期。

## 四、统计口径

- 「天」按用户 `settings.day_start`（默认 04:00）为起点，跨午夜归属到「昨天」（符合熬夜作息）。
- 专注分钟数来自 `focus_sessions`（原生计时器上报），统计/奖励/月报**都基于此**。
- 进步对比：本周 vs 上周同期；任一项 > 5% 才触发点赞奖励（保持稀罕感）。
- 「未完成」呈现温度：给用户看的文案温和（如「这周有 3 个没完成，要不要拆细一点？」），不用红色大字。
