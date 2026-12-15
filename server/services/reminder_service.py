"""提醒服务：创建/调整提醒、查询状态、静默期与退避上限校验。

静默期是硬约束（写进给 AI 的文档）：21:00 后、10:00 前、12:00-14:00 不提醒。
退避：同一任务提醒两次没回应先静默（提醒疲劳防护）。
"""
from __future__ import annotations

from datetime import datetime, time
from typing import Any

from ..db import utcnow
from ..errors import ValidationError
from ..logging_conf import get_logger
from ..realtime import manager, publish
from ..repositories.user_repo import UserRepository

log = get_logger(__name__)

SILENT_WINDOWS = [(time(21, 0), time(23, 59, 59)), (time(0, 0), time(10, 0)), (time(12, 0), time(14, 0))]


def _in_silent_window(moment: datetime) -> bool:
    t = moment.time()
    for start, end in SILENT_WINDOWS:
        if start <= t <= end:
            return True
    return False


class ReminderService:
    def __init__(self, db, user_repo: UserRepository):
        self.db = db
        self.users = user_repo

    def create(self, uid: int, task_id: int | None, content: str, trigger_at: str, source: str = "ai") -> dict:
        settings = self.users.get_settings(uid)
        moment = datetime.fromisoformat(trigger_at)
        if _in_silent_window(moment):
            raise ValidationError("提醒时间落在静默期（21:00 后 / 10:00 前 / 12:00-14:00）")

        # 退避：同一任务已提醒 >= 2 次则拒绝
        if task_id is not None:
            with self.db.connection() as conn:
                row = conn.execute(
                    """SELECT COALESCE(SUM(snooze_count), 0) + COUNT(*) AS n FROM reminders
                       WHERE user_id = ? AND task_id = ? AND status != 'canceled'""",
                    (uid, task_id),
                ).fetchone()
            if int(row["n"]) >= 2:
                raise ValidationError("该任务已提醒两次未回应，已按退避规则静默")

        with self.db.connection() as conn:
            conn.execute(
                """INSERT INTO reminders(user_id, task_id, content, trigger_at, status, source, created_at)
                   VALUES (?, ?, ?, ?, 'pending', ?, ?)""",
                (uid, task_id, content, trigger_at, source, utcnow()),
            )
            rid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        return self._get(uid, rid)

    async def create_and_push(
        self, uid: int, task_id: int | None, content: str, trigger_at: str, source: str = "ai"
    ) -> dict:
        """落库后可靠推送：由 async 路由 await，避免 create_task 被 GC 丢掉。"""
        reminder = self.create(uid, task_id, content, trigger_at, source)
        await publish(uid, "reminder", reminder)
        log.info(
            "reminder pushed",
            extra={"user_id": uid, "reminder_id": reminder.get("id"), "online": manager.online_count(uid)},
        )
        return reminder

    def _get(self, uid: int, rid: int) -> dict:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT id, task_id, content, trigger_at, status, source, snooze_count, created_at "
                "FROM reminders WHERE id = ? AND user_id = ?",
                (rid, uid),
            ).fetchone()
        if not row:
            raise ValidationError("提醒不存在")
        return dict(row)

    def list_reminders(self, uid: int, status: str | None = None) -> list[dict]:
        with self.db.connection() as conn:
            if status:
                rows = conn.execute(
                    "SELECT id, task_id, content, trigger_at, status, source, snooze_count, created_at "
                    "FROM reminders WHERE user_id = ? AND status = ? ORDER BY trigger_at DESC",
                    (uid, status),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, task_id, content, trigger_at, status, source, snooze_count, created_at "
                    "FROM reminders WHERE user_id = ? ORDER BY trigger_at DESC",
                    (uid,),
                ).fetchall()
        return [dict(r) for r in rows]

    async def update_status(self, uid: int, rid: int, status: str) -> dict:
        allowed = {"sent", "dismissed", "snoozed", "canceled"}
        if status not in allowed:
            raise ValidationError(f"非法提醒状态：{status}")
        with self.db.connection() as conn:
            conn.execute("UPDATE reminders SET status = ? WHERE id = ? AND user_id = ?", (status, rid, uid))
            if status == "snoozed":
                conn.execute(
                    "UPDATE reminders SET snooze_count = snooze_count + 1 WHERE id = ? AND user_id = ?",
                    (rid, uid),
                )
        reminder = self._get(uid, rid)
        await publish(uid, "reminder_updated", reminder)
        return reminder
