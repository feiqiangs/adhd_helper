"""召回消息：AI 发一条，立刻推到手机当前页。

规则：用户在待办 / 番茄 / 休息 / 历史 / 里程碑（含休息区外链）都应弹窗；
只有客户端「番茄专注计时中」会顺延。人离线时先挂起，下次任意页上报 presence 再补弹，30 分钟过期。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from ..db import utcnow
from ..realtime import manager, publish

NUDGE_TTL = timedelta(minutes=30)
ZONES = {"todo", "pomodoro", "rest", "history", "milestone"}


def _parse(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


class NudgeService:
    def __init__(self, db):
        self.db = db

    def _zone(self, uid: int) -> str:
        with self.db.connection() as conn:
            row = conn.execute("SELECT zone FROM presence WHERE user_id = ?", (uid,)).fetchone()
        return row["zone"] if row else ""

    def _latest_pending(self, uid: int) -> dict | None:
        with self.db.connection() as conn:
            row = conn.execute(
                """SELECT id, content, created_at FROM rest_nudges
                   WHERE user_id = ? AND status = 'pending'
                   ORDER BY id DESC LIMIT 1""",
                (uid,),
            ).fetchone()
        if not row:
            return None
        if datetime.now(timezone.utc) - _parse(row["created_at"]) > NUDGE_TTL:
            with self.db.connection() as conn:
                conn.execute(
                    "UPDATE rest_nudges SET status = 'expired' WHERE id = ? AND user_id = ?",
                    (row["id"], uid),
                )
            return None
        return {"id": row["id"], "content": row["content"]}

    async def _deliver(self, uid: int, nudge: dict) -> dict:
        now = utcnow()
        with self.db.connection() as conn:
            conn.execute(
                """UPDATE rest_nudges SET status = 'delivered', delivered_at = ?
                   WHERE id = ? AND user_id = ?""",
                (now, nudge["id"], uid),
            )
        await publish(uid, "rest_nudge", nudge)
        return nudge

    async def set_zone(self, uid: int, zone: str) -> dict:
        if zone not in ZONES:
            zone = "todo"
        with self.db.connection() as conn:
            conn.execute(
                """INSERT INTO presence(user_id, zone, updated_at) VALUES (?, ?, ?)
                   ON CONFLICT(user_id) DO UPDATE SET zone = excluded.zone, updated_at = excluded.updated_at""",
                (uid, zone, utcnow()),
            )
        nudge = None
        # 离线期间挂起的召回：回到任意站内页都补弹（专注顺延由客户端处理）
        pending = self._latest_pending(uid)
        if pending:
            nudge = await self._deliver(uid, pending)
        return {"zone": zone, "nudge": nudge}

    async def send(self, uid: int, content: str) -> dict:
        """立刻推送。在线则马上 delivered；离线则 pending，等任意页 presence 再补。"""
        now = utcnow()
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE rest_nudges SET status = 'canceled' WHERE user_id = ? AND status = 'pending'",
                (uid,),
            )
            conn.execute(
                """INSERT INTO rest_nudges(user_id, content, status, created_at)
                   VALUES (?, ?, 'pending', ?)""",
                (uid, content.strip(), now),
            )
            nid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        nudge = {"id": int(nid), "content": content.strip()}
        zone = self._zone(uid)
        delivered = False
        if manager.online_count(uid) > 0:
            await self._deliver(uid, nudge)
            delivered = True
        return {"ok": True, "id": nudge["id"], "delivered": delivered, "zone": zone or "unknown"}
