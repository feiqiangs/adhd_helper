"""任务服务：业务核心。承载任务增删改、完成打卡、状态核验，并保证事务与事件一致性。

所有写操作在单事务内完成：任务变更 + 操作流水 + 待办版本号自增，原子提交；
提交后经事件总线推送到 APP（推送失败不影响主流程）。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ..db import Database, utcnow
from ..errors import ValidationError
from ..logging_conf import get_logger
from ..realtime import publish
from ..repositories.task_repo import TaskRepository
from ..repositories.user_repo import UserRepository
from ..state_machine import DONE, PENDING, REJECTED, REVIEWING

log = get_logger(__name__)


class TaskService:
    def __init__(self, db: Database, task_repo: TaskRepository, user_repo: UserRepository):
        self.db = db
        self.tasks = task_repo
        self.users = user_repo

    def _version_after(self, conn, uid: int) -> int:
        return self.users.bump_version(conn, uid)

    async def list_tasks(self, uid: int) -> dict:
        tasks = self.tasks.list_tasks(uid)
        version = self.users.get_version(uid)
        return {"version": version, "tasks": tasks}

    async def list_all(self, uid: int) -> dict:
        """供 AI/历史查询：含已完成。"""
        return {"version": self.users.get_version(uid), "tasks": self.tasks.list_tasks(uid, include_done=True)}

    async def create(self, uid: int, data: dict[str, Any]) -> dict:
        with self.db.connection() as conn:
            task = self.tasks.create_task(conn, uid, data)
            self.tasks.add_log(conn, uid, task["id"], "create", "user", task["title"])
            version = self._version_after(conn, uid)
        await publish(uid, "task_updated", {"version": version, "task": task, "action": "create"})
        return task

    async def update(self, uid: int, task_id: int, fields: dict[str, Any]) -> dict:
        with self.db.connection() as conn:
            task = self.tasks.update_task(conn, uid, task_id, fields)
            self.tasks.add_log(conn, uid, task_id, "update", "user", "编辑任务", fields)
            version = self._version_after(conn, uid)
        await publish(uid, "task_updated", {"version": version, "task": task, "action": "update"})
        return task

    async def complete(self, uid: int, task_id: int, feedback: str, tag: str) -> dict:
        """用户点完成 → 进入审核阶段（reviewing），不直接完成。"""
        content = "；".join(x for x in (tag, feedback) if x)
        with self.db.connection() as conn:
            task = self.tasks.change_status(
                conn, uid, task_id, REVIEWING, completion_feedback=content
            )
            self.tasks.add_feedback(conn, uid, task_id, "complete", content)
            self.tasks.add_log(
                conn, uid, task_id, "complete_request", "user", content
            )
            version = self._version_after(conn, uid)
        await publish(uid, "task_updated", {"version": version, "task": task, "action": "complete"})
        return task

    async def postpone(self, uid: int, task_id: int, reason: str) -> dict:
        """推迟：记录理由，任务回到 pending，操作流水留痕（仅改状态，不改内容）。"""
        with self.db.connection() as conn:
            task = self.tasks.get_task(uid, task_id)
            self.tasks.add_feedback(conn, uid, task_id, "postpone", reason)
            self.tasks.add_log(conn, uid, task_id, "postpone", "user", reason)
            version = self._version_after(conn, uid)
        await publish(uid, "task_updated", {"version": version, "task": task, "action": "postpone"})
        return task

    async def mark_not_done(self, uid: int, task_id: int) -> dict:
        """诚实出口：记录一次未完成的动作，状态不变，流水供 AI 分析。"""
        with self.db.connection() as conn:
            task = self.tasks.get_task(uid, task_id)
            self.tasks.add_log(conn, uid, task_id, "not_done", "user", "用户标记未完成")
            version = self._version_after(conn, uid)
        await publish(uid, "task_updated", {"version": version, "task": task, "action": "not_done"})
        return task

    async def ai_set_status(self, uid: int, task_id: int, new_status: str, reason: str) -> dict:
        """AI 主动改状态（核验通过/打回/失效）。判定权在 AI。"""
        with self.db.connection() as conn:
            task = self.tasks.change_status(conn, uid, task_id, new_status, reason=reason)
            action = f"ai_status_{new_status}"
            self.tasks.add_log(conn, uid, task_id, action, "ai", reason)
            version = self._version_after(conn, uid)
        await publish(uid, "task_updated", {"version": version, "task": task, "action": action})
        return task

    async def verify(self, uid: int, task_id: int, passed: bool, reason: str) -> dict:
        """核验：通过 → done；不通过 → rejected（回落未完成，附安慰话）。"""
        target = DONE if passed else REJECTED
        return await self.ai_set_status(uid, task_id, target, reason)

    async def delete(self, uid: int, task_id: int) -> None:
        """软删除：只保留这一个删除口，兜住误删。"""
        with self.db.connection() as conn:
            self.tasks.soft_delete(conn, uid, task_id)
            self.tasks.add_log(conn, uid, task_id, "delete", "user", "软删除")
            version = self._version_after(conn, uid)
        await publish(uid, "task_deleted", {"version": version, "task_id": task_id})

    # ---- 专注计时上报 ----
    async def log_focus(
        self, uid: int, kind: str, task_id: int | None,
        duration_s: int, started_at: str, ended_at: str,
    ) -> dict:
        with self.db.connection() as conn:
            conn.execute(
                """INSERT INTO focus_sessions(user_id, kind, task_id, duration_s, started_at, ended_at, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (uid, kind, task_id, duration_s, started_at, ended_at, utcnow()),
            )
            self.tasks.add_log(
                conn, uid, task_id, f"focus_{kind}", "user", f"{duration_s}s"
            )
            version = self._version_after(conn, uid)
        await publish(uid, "focus_logged", {"version": version, "kind": kind})
        return {"ok": True, "version": version}

    def get_operation_logs(self, uid: int, limit: int = 100) -> list[dict]:
        return self.tasks.list_logs(uid, limit)

    def get_feedbacks(self, uid: int, limit: int = 100) -> list[dict]:
        return self.tasks.list_feedbacks(uid, limit)
