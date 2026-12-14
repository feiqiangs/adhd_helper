"""报表服务：AI 写入分析结论/月报，APP 取数只做可视化。"""
from __future__ import annotations

from ..db import utcnow


class ReportService:
    def __init__(self, db):
        self.db = db

    def upsert(self, uid: int, period: str, kind: str, content: str, data: dict) -> dict:
        import json

        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT id FROM reports WHERE user_id = ? AND period = ? AND kind = ?",
                (uid, period, kind),
            ).fetchone()
            if row:
                conn.execute(
                    """UPDATE reports SET content = ?, data = ?, created_at = ? WHERE id = ?""",
                    (content, json.dumps(data, ensure_ascii=False), utcnow(), row["id"]),
                )
                rid = row["id"]
            else:
                cur = conn.execute(
                    """INSERT INTO reports(user_id, period, kind, content, data, created_at)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (uid, period, kind, content, json.dumps(data, ensure_ascii=False), utcnow()),
                )
                rid = cur.lastrowid
        return self.get(uid, rid)

    def get(self, uid: int, rid: int) -> dict:
        import json

        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT id, period, kind, content, data, created_at FROM reports WHERE id = ? AND user_id = ?",
                (rid, uid),
            ).fetchone()
        if not row:
            return {}
        data = dict(row)
        data["data"] = json.loads(data.get("data") or "{}")
        return data

    def get_by_period(self, uid: int, period: str, kind: str = "monthly") -> dict:
        import json

        with self.db.connection() as conn:
            row = conn.execute(
                """SELECT id, period, kind, content, data, created_at FROM reports
                   WHERE user_id = ? AND period = ? AND kind = ? ORDER BY id DESC LIMIT 1""",
                (uid, period, kind),
            ).fetchone()
        if not row:
            return {}
        data = dict(row)
        data["data"] = json.loads(data.get("data") or "{}")
        return data

    def list_reports(self, uid: int, limit: int = 20) -> list[dict]:
        import json

        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT id, period, kind, content, data, created_at FROM reports "
                "WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (uid, limit),
            ).fetchall()
        out = []
        for row in rows:
            d = dict(row)
            d["data"] = json.loads(d.get("data") or "{}")
            out.append(d)
        return out
