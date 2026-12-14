"""任务仓储：任务 CRUD、状态更新、操作流水、反馈、软删除。"""
from __future__ import annotations

import json
from typing import Any

from ..db import utcnow
from ..errors import NotFoundError
from ..state_machine import ACTIVE_STATUSES, ensure_transition, is_active
from .base import BaseRepository

_TASK_COLS = (
    "id", "user_id", "title", "description", "status", "priority", "recommended",
    "due_at", "completed_at", "completion_feedback", "reject_reason", "status_reason",
    "deleted", "created_at", "updated_at",
)


class TaskRepository(BaseRepository):
    # ---- 查询 ----
    def list_tasks(self, uid: int, *, include_done: bool = False) -> list[dict]:
        with self.db.connection() as conn:
            if include_done:
                rows = conn.execute(
                    "SELECT * FROM tasks WHERE user_id = ? AND deleted = 0 ORDER BY recommended DESC, priority DESC, id DESC",
                    (uid,),
                ).fetchall()
            else:
                placeholders = ",".join("?" for _ in ACTIVE_STATUSES)
                rows = conn.execute(
                    f"""SELECT * FROM tasks WHERE user_id = ? AND deleted = 0
                        AND status IN ({placeholders})
                        ORDER BY recommended DESC, priority DESC, id DESC""",
                    (uid, *ACTIVE_STATUSES),
                ).fetchall()
        return [dict(r) for r in rows]

    def get_task(self, uid: int, task_id: int) -> dict:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM tasks WHERE id = ? AND user_id = ? AND deleted = 0",
                (task_id, uid),
            ).fetchone()
        if not row:
            raise NotFoundError("任务不存在")
        return dict(row)

    # ---- 写入 ----
    def create_task(self, conn, uid: int, data: dict[str, Any]) -> dict:
        now = utcnow()
        due = data.get("due_at")
        due_str = due.isoformat() if hasattr(due, "isoformat") else (due or None)
        cur = conn.execute(
            """INSERT INTO tasks(user_id, title, description, status, priority, recommended,
                                  due_at, created_at, updated_at)
               VALUES (?, ?, ?, 'pending', ?, ?, ?, ?, ?)""",
            (
                uid, data["title"], data.get("description", ""),
                int(data.get("priority", 0)), int(bool(data.get("recommended", False))),
                due_str, now, now,
            ),
        )
        return self._fetch(conn, uid, cur.lastrowid)

    def update_task(self, conn, uid: int, task_id: int, fields: dict[str, Any]) -> dict:
        self._assert_exists(conn, uid, task_id)
        allowed = {"title", "description", "priority", "recommended", "due_at"}
        sets, vals = [], []
        for key, value in fields.items():
            if key not in allowed or value is None:
                continue
            if key == "due_at":
                value = value.isoformat() if hasattr(value, "isoformat") else value
            if key == "recommended":
                value = int(bool(value))
            sets.append(f"{key} = ?")
            vals.append(value)
        if sets:
            sets.append("updated_at = ?")
            vals.append(utcnow())
            vals.append(task_id)
            conn.execute(f"UPDATE tasks SET {', '.join(sets)} WHERE id = ?", vals)
        return self._fetch(conn, uid, task_id)

    def change_status(
        self,
        conn,
        uid: int,
        task_id: int,
        new_status: str,
        *,
        reason: str = "",
        completion_feedback: str = "",
        completed_at: str | None = None,
    ) -> dict:
        task = self._assert_exists(conn, uid, task_id)
        ensure_transition(task["status"], new_status)
        fields: dict[str, Any] = {"status": new_status, "updated_at": utcnow()}
        if new_status == "rejected":
            fields["reject_reason"] = reason
        if reason and new_status in ("done", "invalid"):
            fields["status_reason"] = reason
        if new_status == "reviewing" and completion_feedback:
            fields["completion_feedback"] = completion_feedback
        if completed_at:
            fields["completed_at"] = completed_at
        if new_status == "done" and not task.get("completed_at") and not completed_at:
            fields["completed_at"] = utcnow()
        sets = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(
            f"UPDATE tasks SET {sets} WHERE id = ?",
            (*fields.values(), task_id),
        )
        return self._fetch(conn, uid, task_id)

    def soft_delete(self, conn, uid: int, task_id: int) -> None:
        self._assert_exists(conn, uid, task_id)
        conn.execute(
            "UPDATE tasks SET deleted = 1, updated_at = ? WHERE id = ?",
            (utcnow(), task_id),
        )

    def _assert_exists(self, conn, uid: int, task_id: int) -> dict:
        row = conn.execute(
            "SELECT * FROM tasks WHERE id = ? AND user_id = ? AND deleted = 0",
            (task_id, uid),
        ).fetchone()
        if not row:
            raise NotFoundError("任务不存在")
        return dict(row)

    def _fetch(self, conn, uid: int, task_id: int) -> dict:
        row = conn.execute(
            "SELECT * FROM tasks WHERE id = ? AND user_id = ?", (task_id, uid)
        ).fetchone()
        if not row:
            raise NotFoundError("任务不存在")
        return dict(row)

    # ---- 操作流水 ----
    def add_log(
        self, conn, uid: int, task_id: int | None, action: str,
        source: str = "user", detail: str = "", payload: dict | None = None,
    ) -> None:
        conn.execute(
            """INSERT INTO operation_logs(user_id, task_id, action, source, detail, payload, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (uid, task_id, action, source, detail, json.dumps(payload or {}, ensure_ascii=False), utcnow()),
        )

    def list_logs(self, uid: int, limit: int = 100) -> list[dict]:
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT id, task_id, action, source, detail, created_at FROM operation_logs "
                "WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (uid, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    # ---- 反馈 ----
    def add_feedback(self, conn, uid: int, task_id: int, kind: str, content: str) -> None:
        conn.execute(
            """INSERT INTO feedbacks(user_id, task_id, kind, content, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (uid, task_id, kind, content, utcnow()),
        )

    def list_feedbacks(self, uid: int, limit: int = 100) -> list[dict]:
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT id, task_id, kind, content, created_at FROM feedbacks "
                "WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (uid, limit),
            ).fetchall()
        return [dict(r) for r in rows]
