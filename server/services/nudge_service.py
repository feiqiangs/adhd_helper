"""休息区召回：AI 发一条消息，只在用户正打开休息区时弹给手机。

其它页面不弹。若发送时人不在休息区，消息先挂起，进入休息区时再弹一次，过期作废。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from ..db import utcnow
from ..realtime import publish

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
        if zone == "rest":
            pending = self._latest_pending(uid)
            if pending:
                nudge = await self._deliver(uid, pending)
        return {"zone": zone, "nudge": nudge}

    async def send(self, uid: int, content: str) -> dict:
        """AI 召回。人在休息区就立刻推；否则挂起，等进入休息区再弹。"""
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
        if zone == "rest":
            await self._deliver(uid, nudge)
            delivered = True
        return {"ok": True, "id": nudge["id"], "delivered": delivered, "zone": zone or "unknown"}
