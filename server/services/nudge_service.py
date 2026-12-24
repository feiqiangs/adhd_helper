"""强制通知：AI 发一条，立刻推到手机；客户端未展示前保持 pending 可补弹。

规则：待办 / 番茄 / 休息（含外链）/ 历史 / 里程碑都应弹；
只有客户端「番茄专注计时中」顺延。离线或弹窗失败时，pending 最多 30 分钟，
任意页 presence 或客户端主动拉取时可再补一次。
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

    def _mark_delivered(self, uid: int, nudge_id: int) -> None:
        with self.db.connection() as conn:
            conn.execute(
                """UPDATE rest_nudges SET status = 'delivered', delivered_at = ?
                   WHERE id = ? AND user_id = ? AND status = 'pending'""",
                (utcnow(), nudge_id, uid),
            )

    async def ack(self, uid: int, nudge_id: int) -> dict:
        """幂等确认：点过一次后 pending/presence 都不再返回这条。"""
        self._mark_delivered(uid, nudge_id)
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT status FROM rest_nudges WHERE id = ? AND user_id = ?",
                (nudge_id, uid),
            ).fetchone()
        status = row["status"] if row else "missing"
        return {"ok": True, "id": nudge_id, "status": status}

    async def set_zone(self, uid: int, zone: str) -> dict:
        if zone not in ZONES:
            zone = "todo"
        with self.db.connection() as conn:
            conn.execute(
                """INSERT INTO presence(user_id, zone, updated_at) VALUES (?, ?, ?)
                   ON CONFLICT(user_id) DO UPDATE SET zone = excluded.zone, updated_at = excluded.updated_at""",
                (uid, zone, utcnow()),
            )
        nudge = self._latest_pending(uid)
        # 不在这里标 delivered：交给客户端展示后再 ack，避免「WS 推了但没弹」丢消息。
        return {"zone": zone, "nudge": nudge}

    async def pending(self, uid: int) -> dict:
        nudge = self._latest_pending(uid)
        return {"nudge": nudge}

    async def send(self, uid: int, content: str) -> dict:
        """立刻 WS 推送，但保持 pending，直到客户端 ack 或过期。"""
        now = utcnow()
        text = content.strip()
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE rest_nudges SET status = 'canceled' WHERE user_id = ? AND status = 'pending'",
                (uid,),
            )
            conn.execute(
                """INSERT INTO rest_nudges(user_id, content, status, created_at)
                   VALUES (?, ?, 'pending', ?)""",
                (uid, text, now),
            )
            nid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        nudge = {"id": int(nid), "content": text}
        zone = self._zone(uid)
        online = manager.online_count(uid)
        if online > 0:
            await publish(uid, "rest_nudge", nudge)
        return {
            "ok": True,
            "id": nudge["id"],
            "delivered": online > 0,  # 已推到在线连接；真正展示看客户端 ack
            "zone": zone or "unknown",
            "online": online,
        }
