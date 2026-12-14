"""统计服务：完成度、专注时间、延迟次数与理由；进步对比（和昨天的自己比）。

奖励口径（方案确认）：比最近七天平均，而非历史最高——让正反馈常态化。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from ..db import Database, utcnow
from ..repositories.task_repo import TaskRepository
from ..repositories.user_repo import UserRepository

# 温和呈现：避免红色大字式挫败感
PRAISE_WIN = ["比上周的自己又进了一步，很棒。", "这次的专注很扎实，继续保持。", "进步看得见，给自己一个赞。"]
PRAISE_STEADY = "节奏很稳，按自己的步子来就好。"
PRAISE_LOW = "这周有几次没完成，要不要试试把任务拆细一点？"


def _parse_day_start(day_start: str) -> tuple[int, int]:
    try:
        h, m = day_start.split(":")
        return int(h), int(m)
    except (ValueError, AttributeError):
        return 4, 0


def _window_bounds(day_start: str, days: int = 0):
    """按用户作息的「天」口径计算 [start, end)。days=0 表示今天。"""
    now = datetime.now(timezone.utc)
    h, m = _parse_day_start(day_start)
    start = now.replace(hour=h, minute=m, second=0, microsecond=0) - timedelta(days=days)
    return start, start + timedelta(days=1)


class StatsService:
    def __init__(self, db: Database, task_repo: TaskRepository, user_repo: UserRepository):
        self.db = db
        self.tasks = task_repo
        self.users = user_repo

    def _focus_minutes(self, uid: int, start, end, kind: str = "focus") -> int:
        with self.db.connection() as conn:
            row = conn.execute(
                """SELECT COALESCE(SUM(duration_s), 0) AS s FROM focus_sessions
                   WHERE user_id = ? AND kind = ? AND ended_at >= ? AND ended_at < ?""",
                (uid, kind, start.isoformat(), end.isoformat()),
            ).fetchone()
        return int(row["s"]) // 60

    def _completed_count(self, uid: int, start, end) -> int:
        with self.db.connection() as conn:
            row = conn.execute(
                """SELECT COUNT(*) AS c FROM tasks
                   WHERE user_id = ? AND status = 'done' AND completed_at >= ? AND completed_at < ?""",
                (uid, start.isoformat(), end.isoformat()),
            ).fetchone()
        return int(row["c"])

    def _postponed_count(self, uid: int, start, end) -> int:
        with self.db.connection() as conn:
            row = conn.execute(
                """SELECT COUNT(*) AS c FROM operation_logs
                   WHERE user_id = ? AND action = 'postpone' AND created_at >= ? AND created_at < ?""",
                (uid, start.isoformat(), end.isoformat()),
            ).fetchone()
        return int(row["c"])

    def _delta_pct(self, current: float, baseline: float) -> float:
        if baseline <= 0:
            return 0.0
        return round((current - baseline) / baseline * 100, 1)

    def get_stats(self, uid: int) -> dict[str, Any]:
        settings = self.users.get_settings(uid)
        day_start = settings.get("day_start", "04:00")

        today_s, today_e = _window_bounds(day_start, 0)
        week_s, _ = _window_bounds(day_start, 0)
        week_start = week_s - timedelta(days=6)

        today_focus = self._focus_minutes(uid, today_s, today_e)
        today_rest = self._focus_minutes(uid, today_s, today_e, "rest")
        week_focus = self._focus_minutes(uid, week_start, today_e)
        week_rest = self._focus_minutes(uid, week_start, today_e, "rest")
        today_completed = self._completed_count(uid, today_s, today_e)
        week_completed = self._completed_count(uid, week_start, today_e)
        today_postponed = self._postponed_count(uid, today_s, today_e)
        week_postponed = self._postponed_count(uid, week_start, today_e)

        yesterday_s, yesterday_e = _window_bounds(day_start, 1)
        y_focus = self._focus_minutes(uid, yesterday_s, yesterday_e)
        y_rest = self._focus_minutes(uid, yesterday_s, yesterday_e, "rest")
        y_completed = self._completed_count(uid, yesterday_s, yesterday_e)
        y_postponed = self._postponed_count(uid, yesterday_s, yesterday_e)

        # 上周同期作为基线（和自己的历史比）：再往前同样 7 天
        prev_start = week_start - timedelta(days=7)
        prev_focus = self._focus_minutes(uid, prev_start, week_start)
        prev_rest = self._focus_minutes(uid, prev_start, week_start, "rest")
        prev_completed = self._completed_count(uid, prev_start, week_start)
        prev_postponed = self._postponed_count(uid, prev_start, week_start)

        focus_delta = self._delta_pct(week_focus, prev_focus)
        completed_delta = self._delta_pct(week_completed, prev_completed)

        # 奖励：任一项进步超过 5% 才触发，保持稀罕感
        improved = focus_delta > 5 or completed_delta > 5
        if improved:
            praise = PRAISE_WIN[week_completed % len(PRAISE_WIN)]
        elif week_completed == 0 and week_focus == 0:
            praise = PRAISE_LOW
        else:
            praise = PRAISE_STEADY

        return {
            "today_focus_minutes": today_focus,
            "week_focus_minutes": week_focus,
            "today_completed": today_completed,
            "week_completed": week_completed,
            "week_postponed": week_postponed,
            "today_rest_minutes": today_rest,
            "today_postponed": today_postponed,
            "week_rest_minutes": week_rest,
            "focus_delta_pct": focus_delta,
            "completed_delta_pct": completed_delta,
            "praise": praise,
            "mention_reward": improved,
            "vs_yesterday": {
                "completed": today_completed - y_completed,
                "focus_minutes": today_focus - y_focus,
                "rest_minutes": today_rest - y_rest,
                "postponed": today_postponed - y_postponed,
            },
            "vs_last_week": {
                "completed": week_completed - prev_completed,
                "focus_minutes": week_focus - prev_focus,
                "rest_minutes": week_rest - prev_rest,
                "postponed": week_postponed - prev_postponed,
            },
        }

    def upsert_daily(self, uid: int, days: list[dict]) -> int:
        now = utcnow()
        with self.db.connection() as conn:
            for day in days:
                conn.execute(
                    """INSERT INTO daily_stats(
                           user_id, day, focus_minutes, rest_minutes, completed, postponed, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(user_id, day) DO UPDATE SET
                           focus_minutes = excluded.focus_minutes,
                           rest_minutes = excluded.rest_minutes,
                           completed = excluded.completed,
                           postponed = excluded.postponed,
                           updated_at = excluded.updated_at""",
                    (
                        uid, day["day"], day["focus_minutes"], day["rest_minutes"],
                        day["completed"], day["postponed"], now,
                    ),
                )
        return len(days)

    def list_daily(self, uid: int, limit: int = 21) -> list[dict]:
        with self.db.connection() as conn:
            rows = conn.execute(
                """SELECT day, focus_minutes, rest_minutes, completed, postponed
                   FROM daily_stats WHERE user_id = ? ORDER BY day DESC LIMIT ?""",
                (uid, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_history(self, uid: int, days: int = 7) -> dict[str, Any]:
        settings = self.users.get_settings(uid)
        day_start = settings.get("day_start", "04:00")
        _, end = _window_bounds(day_start, 0)
        start = end - timedelta(days=days)

        completed = []
        for task in self.tasks.list_tasks(uid, include_done=True):
            if task.get("status") == "done" and task.get("completed_at"):
                ca = task["completed_at"].replace("Z", "+00:00")
                if start.isoformat() <= ca < end.isoformat():
                    completed.append(task)

        with self.db.connection() as conn:
            rows = conn.execute(
                """SELECT id, kind, task_id, duration_s, started_at, ended_at, created_at
                   FROM focus_sessions WHERE user_id = ? AND ended_at >= ? AND ended_at < ?
                   ORDER BY ended_at DESC""",
                (uid, start.isoformat(), end.isoformat()),
            ).fetchall()
        return {"range": f"最近{days}天", "completed": completed, "focus_sessions": [dict(r) for r in rows]}

    def get_report_data(self, uid: int) -> dict[str, Any]:
        """供 AI 生成月报的取数。"""
        return {
            "stats": self.get_stats(uid),
            "history": self.get_history(uid, 30),
            "feedbacks": self.tasks.list_feedbacks(uid, 500),
        }
