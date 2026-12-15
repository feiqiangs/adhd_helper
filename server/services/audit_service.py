"""审计页取数：累计曲线和各状态待办。只给已登录的管理员看。"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone

from ..db import Database

TZ = timezone(timedelta(hours=8))
CHART_DAYS = 90


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    text = ts.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(TZ)


def _day_of(ts: str | None) -> str | None:
    dt = _parse(ts)
    return dt.date().isoformat() if dt else None


class AuditService:
    def __init__(self, db: Database):
        self.db = db

    def users(self) -> list[dict]:
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT id, username, display_name FROM users ORDER BY id"
            ).fetchall()
        return [dict(r) for r in rows]

    def snapshot(self, uid: int) -> dict:
        user = self._user(uid)
        tasks = self._tasks(uid)
        series = self._series(uid)
        groups = {
            "pending": [t for t in tasks if t["status"] == "pending"],
            "reviewing": [t for t in tasks if t["status"] == "reviewing"],
            "rejected": [t for t in tasks if t["status"] == "rejected"],
            "done": [t for t in tasks if t["status"] == "done"],
            "invalid": [t for t in tasks if t["status"] == "invalid"],
        }
        totals = series["totals"]
        return {
            "user": user,
            "counts": {key: len(items) for key, items in groups.items()},
            "totals": totals,
            "chart": series["chart"],
            "groups": groups,
            "history": tasks,
        }

    def _user(self, uid: int) -> dict | None:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT id, username, display_name FROM users WHERE id = ?",
                (uid,),
            ).fetchone()
        return dict(row) if row else None

    def _tasks(self, uid: int) -> list[dict]:
        with self.db.connection() as conn:
            rows = conn.execute(
                """SELECT id, title, description, status, created_at, completed_at,
                          completion_feedback, reject_reason, status_reason
                   FROM tasks WHERE user_id = ? AND deleted = 0
                   ORDER BY id DESC""",
                (uid,),
            ).fetchall()
        return [dict(r) for r in rows]

    def _series(self, uid: int) -> dict:
        inc: dict[str, dict[str, int]] = defaultdict(
            lambda: {"focus": 0, "rest": 0, "completed": 0, "postponed": 0}
        )
        with self.db.connection() as conn:
            sessions = conn.execute(
                """SELECT kind, duration_s, ended_at FROM focus_sessions
                   WHERE user_id = ?""",
                (uid,),
            ).fetchall()
            dones = conn.execute(
                """SELECT completed_at FROM tasks
                   WHERE user_id = ? AND deleted = 0 AND status = 'done' AND completed_at IS NOT NULL""",
                (uid,),
            ).fetchall()
            postpones = conn.execute(
                """SELECT created_at FROM operation_logs
                   WHERE user_id = ? AND action = 'postpone'""",
                (uid,),
            ).fetchall()
            daily = conn.execute(
                """SELECT day, focus_minutes, rest_minutes, completed, postponed
                   FROM daily_stats WHERE user_id = ?""",
                (uid,),
            ).fetchall()

        for row in sessions:
            day = _day_of(row["ended_at"])
            if not day:
                continue
            minutes = int(row["duration_s"] or 0) // 60
            key = "rest" if row["kind"] == "rest" else "focus"
            inc[day][key] += minutes
        for row in dones:
            day = _day_of(row["completed_at"])
            if day:
                inc[day]["completed"] += 1
        for row in postpones:
            day = _day_of(row["created_at"])
            if day:
                inc[day]["postponed"] += 1
        for row in daily:
            day = (row["day"] or "")[:10]
            if len(day) != 10:
                continue
            bucket = inc[day]
            bucket["focus"] = max(bucket["focus"], int(row["focus_minutes"] or 0))
            bucket["rest"] = max(bucket["rest"], int(row["rest_minutes"] or 0))
            bucket["completed"] = max(bucket["completed"], int(row["completed"] or 0))
            bucket["postponed"] = max(bucket["postponed"], int(row["postponed"] or 0))

        if not inc:
            return {
                "chart": [],
                "totals": {"focus": 0, "rest": 0, "completed": 0, "postponed": 0},
            }
        today = datetime.now(TZ).date()
        start = datetime.fromisoformat(min(inc)).date()
        days = []
        cursor = start
        while cursor <= today:
            days.append(cursor.isoformat())
            cursor += timedelta(days=1)

        running = {"focus": 0, "rest": 0, "completed": 0, "postponed": 0}
        points = []
        for day in days:
            bucket = inc.get(day) or {}
            for key in running:
                running[key] += int(bucket.get(key, 0))
            points.append({"day": day, **running})

        chart = points[-CHART_DAYS:]
        totals = dict(running) if points else {key: 0 for key in running}
        return {"chart": chart, "totals": totals}
