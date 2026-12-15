"""休息区里的带链接消息：AI 发来，用户点开网页。留到用户自己删。"""
from __future__ import annotations

from ..db import utcnow
from ..errors import NotFoundError
from ..realtime import publish

KEEP = 30


class RestLinkService:
    def __init__(self, db):
        self.db = db

    def list_for(self, uid: int) -> list[dict]:
        with self.db.connection() as conn:
            rows = conn.execute(
                """SELECT id, content, url, created_at FROM rest_links
                   WHERE user_id = ? ORDER BY id DESC LIMIT ?""",
                (uid, KEEP),
            ).fetchall()
        return [dict(row) for row in rows]

    async def send(self, uid: int, content: str, url: str) -> dict:
        now = utcnow()
        with self.db.connection() as conn:
            conn.execute(
                """INSERT INTO rest_links(user_id, content, url, created_at)
                   VALUES (?, ?, ?, ?)""",
                (uid, content, url, now),
            )
            link_id = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
            conn.execute(
                """DELETE FROM rest_links WHERE user_id = ? AND id NOT IN (
                       SELECT id FROM rest_links WHERE user_id = ? ORDER BY id DESC LIMIT ?
                   )""",
                (uid, uid, KEEP),
            )
        item = {"id": link_id, "content": content, "url": url, "created_at": now}
        await publish(uid, "rest_link", item)
        return item

    def delete(self, uid: int, link_id: int) -> None:
        with self.db.connection() as conn:
            cur = conn.execute(
                "DELETE FROM rest_links WHERE id = ? AND user_id = ?",
                (link_id, uid),
            )
            if cur.rowcount == 0:
                raise NotFoundError("没有这条消息")
