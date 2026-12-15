"""SQLite 连接管理 + 可回滚迁移 + 连接池配置。

原则：从轻。单文件 SQLite、WAL 模式、外键约束打开、连接池用 queue 简单实现。
所有 schema 变更走 migrations，不散落在代码里。
"""
from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .config import get_settings
from .logging_conf import get_logger

log = get_logger(__name__)


# migrations: 每条语句按顺序执行，记录在 schema_migrations 表中，保证幂等
MIGRATIONS: list[tuple[str, str]] = [
    (
        "001_init",
        """
        CREATE TABLE IF NOT EXISTS users (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            username      TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            api_key       TEXT NOT NULL UNIQUE,
            display_name  TEXT NOT NULL DEFAULT '',
            created_at    TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS tasks (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id       INTEGER NOT NULL,
            title         TEXT NOT NULL,
            description   TEXT NOT NULL DEFAULT '',
            status        TEXT NOT NULL DEFAULT 'pending',
            priority      INTEGER NOT NULL DEFAULT 0,
            recommended   INTEGER NOT NULL DEFAULT 0,
            due_at        TEXT,
            completed_at  TEXT,
            completion_feedback TEXT NOT NULL DEFAULT '',
            reject_reason TEXT NOT NULL DEFAULT '',
            status_reason TEXT NOT NULL DEFAULT '',
            deleted       INTEGER NOT NULL DEFAULT 0,
            created_at    TEXT NOT NULL,
            updated_at    TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        CREATE INDEX IF NOT EXISTS idx_tasks_user_status ON tasks(user_id, status, deleted);

        CREATE TABLE IF NOT EXISTS operation_logs (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    INTEGER NOT NULL,
            task_id    INTEGER,
            action     TEXT NOT NULL,
            source     TEXT NOT NULL DEFAULT 'user',
            detail     TEXT NOT NULL DEFAULT '',
            payload    TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        CREATE INDEX IF NOT EXISTS idx_oplogs_user_time ON operation_logs(user_id, created_at);

        CREATE TABLE IF NOT EXISTS focus_sessions (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            kind        TEXT NOT NULL,
            task_id     INTEGER,
            duration_s  INTEGER NOT NULL,
            started_at  TEXT NOT NULL,
            ended_at    TEXT NOT NULL,
            created_at  TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        CREATE INDEX IF NOT EXISTS idx_focus_user_time ON focus_sessions(user_id, ended_at);

        CREATE TABLE IF NOT EXISTS reminders (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            task_id     INTEGER,
            content     TEXT NOT NULL DEFAULT '',
            trigger_at  TEXT NOT NULL,
            status      TEXT NOT NULL DEFAULT 'pending',
            source      TEXT NOT NULL DEFAULT 'ai',
            snooze_count INTEGER NOT NULL DEFAULT 0,
            created_at  TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        CREATE INDEX IF NOT EXISTS idx_reminders_user_status ON reminders(user_id, status, trigger_at);

        CREATE TABLE IF NOT EXISTS settings (
            user_id            INTEGER PRIMARY KEY,
            focus_minutes      INTEGER NOT NULL DEFAULT 25,
            rest_minutes       INTEGER NOT NULL DEFAULT 10,
            quiet_hours        TEXT NOT NULL DEFAULT '[]',
            work_windows       TEXT NOT NULL DEFAULT '[]',
            rest_blackout      TEXT NOT NULL DEFAULT '{"start":"23:00","end":"06:00"}',
            reminder_max_per_day INTEGER NOT NULL DEFAULT 8,
            day_start          TEXT NOT NULL DEFAULT '04:00',
            created_at         TEXT NOT NULL,
            updated_at         TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS todo_versions (
            user_id    INTEGER PRIMARY KEY,
            version    INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS reports (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    INTEGER NOT NULL,
            period     TEXT NOT NULL,
            kind       TEXT NOT NULL DEFAULT 'monthly',
            content    TEXT NOT NULL DEFAULT '',
            data       TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        CREATE INDEX IF NOT EXISTS idx_reports_user_period ON reports(user_id, period, kind);

        CREATE TABLE IF NOT EXISTS notifications (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    INTEGER NOT NULL,
            kind       TEXT NOT NULL DEFAULT 'task_updated',
            payload    TEXT NOT NULL DEFAULT '{}',
            read       INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        """,
    ),
    (
        "002_feedbacks",
        """
        CREATE TABLE IF NOT EXISTS feedbacks (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    INTEGER NOT NULL,
            task_id    INTEGER NOT NULL,
            kind       TEXT NOT NULL,
            content    TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        CREATE INDEX IF NOT EXISTS idx_feedbacks_user ON feedbacks(user_id, created_at);
        """,
    ),
    (
        "003_rest_nudges",
        """
        CREATE TABLE IF NOT EXISTS presence (
            user_id    INTEGER PRIMARY KEY,
            zone       TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS rest_nudges (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id      INTEGER NOT NULL,
            content      TEXT NOT NULL,
            status       TEXT NOT NULL DEFAULT 'pending',
            created_at   TEXT NOT NULL,
            delivered_at TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        CREATE INDEX IF NOT EXISTS idx_rest_nudges_user ON rest_nudges(user_id, status, created_at);
        """,
    ),
    (
        "004_rest_sites",
        """
        ALTER TABLE settings ADD COLUMN rest_sites TEXT NOT NULL DEFAULT '[{"url":"https://www.bilibili.com","name":"B站"},{"url":"https://www.xiaohongshu.com","name":"小红书"},{"url":"https://www.douyin.com","name":"抖音"}]';
        """,
    ),
    (
        "005_daily_stats",
        """
        CREATE TABLE IF NOT EXISTS daily_stats (
            user_id        INTEGER NOT NULL,
            day            TEXT NOT NULL,
            focus_minutes  INTEGER NOT NULL DEFAULT 0,
            rest_minutes   INTEGER NOT NULL DEFAULT 0,
            completed      INTEGER NOT NULL DEFAULT 0,
            postponed      INTEGER NOT NULL DEFAULT 0,
            updated_at     TEXT NOT NULL,
            PRIMARY KEY (user_id, day),
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        """,
    ),
    (
        "006_rest_links",
        """
        CREATE TABLE IF NOT EXISTS rest_links (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id    INTEGER NOT NULL,
            content    TEXT NOT NULL,
            url        TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        CREATE INDEX IF NOT EXISTS idx_rest_links_user ON rest_links(user_id, id);
        """,
    ),
    (
        "007_accounts",
        """
        ALTER TABLE users ADD COLUMN disabled INTEGER NOT NULL DEFAULT 0;

        CREATE TABLE IF NOT EXISTS admins (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            username      TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at    TEXT NOT NULL
        );
        """,
    ),
]


class Database:
    def __init__(self, path: str):
        self.path = path
        self._local = threading.local()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        return conn

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """每个事务独占一个连接；WAL 模式允许并发读。"""
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS schema_migrations (
                       name TEXT PRIMARY KEY, applied_at TEXT NOT NULL
                   )"""
            )
            applied = {r[0] for r in conn.execute("SELECT name FROM schema_migrations")}
            for name, sql in MIGRATIONS:
                if name in applied:
                    continue
                conn.executescript(sql)
                conn.execute(
                    "INSERT INTO schema_migrations(name, applied_at) VALUES (?, datetime('now'))",
                    (name,),
                )
                log.info("migration applied", extra={"migration": name})


_db: Database | None = None


def init_db() -> Database:
    global _db
    settings = get_settings()
    _db = Database(settings.database_path)
    _db.initialize()
    return _db


def get_db() -> Database:
    if _db is None:
        raise RuntimeError("数据库未初始化，请先调用 init_db()")
    return _db


def utcnow() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="seconds")
