"""用户仓储：账号、API Key、设置、待办版本号。"""
from __future__ import annotations

import secrets
from typing import Any

from ..db import utcnow
from ..errors import ConflictError, NotFoundError
from ..logging_conf import get_logger
from .base import BaseRepository, loads

log = get_logger(__name__)


class UserRepository(BaseRepository):
    def create(self, username: str, password_hash: str, display_name: str) -> dict:
        api_key = "adhf_" + secrets.token_urlsafe(24)
        now = utcnow()
        with self.db.connection() as conn:
            try:
                cur = conn.execute(
                    """INSERT INTO users(username, password_hash, api_key, display_name, created_at)
                       VALUES (?, ?, ?, ?, ?)""",
                    (username, password_hash, api_key, display_name, now),
                )
                uid = cur.lastrowid
                conn.execute(
                    """INSERT INTO settings(user_id, quiet_hours, work_windows, rest_blackout, created_at, updated_at)
                       VALUES (?, '[]', '[]', ?, ?, ?)""",
                    (uid, '{"start":"23:00","end":"06:00"}', now, now),
                )
                conn.execute(
                    "INSERT INTO todo_versions(user_id, version, updated_at) VALUES (?, 0, ?)",
                    (uid, now),
                )
            except Exception as exc:
                if "UNIQUE" in str(exc):
                    raise ConflictError("用户名已存在")
                raise
        return self.get_by_id(uid)

    def get_by_id(self, uid: int) -> dict:
        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        if not row:
            raise NotFoundError("用户不存在")
        return dict(row)

    def get_by_username(self, username: str) -> dict | None:
        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        return dict(row) if row else None

    def set_password(self, uid: int, password_hash: str) -> None:
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (password_hash, uid),
            )

    def set_disabled(self, uid: int, disabled: bool) -> None:
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE users SET disabled = ? WHERE id = ?",
                (1 if disabled else 0, uid),
            )

    def list_accounts(self) -> list[dict]:
        with self.db.connection() as conn:
            rows = conn.execute(
                """SELECT id, username, display_name, disabled, created_at
                   FROM users ORDER BY id"""
            ).fetchall()
        return [dict(r) for r in rows]

    def get_by_api_key(self, api_key: str) -> dict | None:
        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM users WHERE api_key = ?", (api_key,)).fetchone()
        return dict(row) if row else None

    # ---- settings ----
    def get_settings(self, uid: int) -> dict:
        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM settings WHERE user_id = ?", (uid,)).fetchone()
        if not row:
            raise NotFoundError("用户设置不存在")
        data = dict(row)
        for key in ("quiet_hours", "work_windows", "rest_blackout", "rest_sites"):
            fallback = [] if key != "rest_blackout" else {}
            data[key] = loads(data.get(key), fallback)
        return data

    def update_settings(self, uid: int, fields: dict[str, Any]) -> dict:
        allowed = {
            "focus_minutes", "rest_minutes", "quiet_hours", "work_windows",
            "rest_blackout", "reminder_max_per_day", "day_start", "rest_sites",
        }
        json_fields = {"quiet_hours", "work_windows", "rest_blackout", "rest_sites"}
        sets, vals = [], []
        for key, value in fields.items():
            if key not in allowed or value is None:
                continue
            if key in json_fields:
                import json
                value = json.dumps(value, ensure_ascii=False)
            sets.append(f"{key} = ?")
            vals.append(value)
        if not sets:
            return self.get_settings(uid)
        sets.append("updated_at = ?")
        vals.append(utcnow())
        vals.append(uid)
        with self.db.connection() as conn:
            conn.execute(f"UPDATE settings SET {', '.join(sets)} WHERE user_id = ?", vals)
        return self.get_settings(uid)

    # ---- todo version ----
    def get_version(self, uid: int) -> int:
        with self.db.connection() as conn:
            row = conn.execute("SELECT version FROM todo_versions WHERE user_id = ?", (uid,)).fetchone()
        return int(row["version"]) if row else 0

    def bump_version(self, conn, uid: int) -> int:
        """必须在调用方的事务连接内使用，保证版本号与任务变更原子一致。"""
        conn.execute(
            "UPDATE todo_versions SET version = version + 1, updated_at = ? WHERE user_id = ?",
            (utcnow(), uid),
        )
        row = conn.execute("SELECT version FROM todo_versions WHERE user_id = ?", (uid,)).fetchone()
        return int(row["version"])
