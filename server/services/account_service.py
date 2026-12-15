"""本机邀请制：添加和删除 APP 账号、管理员账号。"""
from __future__ import annotations

from ..db import Database, utcnow
from ..errors import ConflictError, NotFoundError, ValidationError
from ..repositories.user_repo import UserRepository
from ..security import hash_password, verify_password


class AccountService:
    def __init__(self, db: Database):
        self.db = db
        self.users = UserRepository(db)

    def seed_admin_from_env(self, username: str, password: str) -> None:
        """表是空的时候，用 .env 里的第一位管理员落库。之后只认数据库。"""
        if self.has_admin():
            return
        username = (username or "").strip()
        if not username or not password:
            return
        self.add_admin(username, password)

    def has_admin(self) -> bool:
        with self.db.connection() as conn:
            row = conn.execute("SELECT COUNT(*) AS c FROM admins").fetchone()
        return int(row["c"]) > 0

    def admin_password_ok(self, username: str, password: str) -> bool:
        admin = self._admin(username.strip())
        if not admin:
            return False
        return verify_password(password, admin["password_hash"])

    def add_user(self, username: str, password: str, display_name: str = "") -> dict:
        username, password = _check_name_password(username, password)
        display_name = (display_name or "").strip()
        existing = self.users.get_by_username(username)
        if existing and not existing.get("disabled"):
            raise ConflictError("这个用户账号已经有了")
        if existing and existing.get("disabled"):
            self.users.set_password(existing["id"], hash_password(password))
            self.users.set_disabled(existing["id"], False)
            return {"username": username, "message": "已重新启用，该账号可以登录"}
        self.users.create(username, hash_password(password), display_name or username)
        return {"username": username, "message": "已添加，该账号可以登录"}

    def delete_user(self, username: str) -> dict:
        username = username.strip()
        user = self.users.get_by_username(username)
        if not user:
            raise NotFoundError("没有这个用户账号")
        if user.get("disabled"):
            return {"username": username, "message": "这个账号已经删除，不能登录"}
        self.users.set_disabled(user["id"], True)
        return {"username": username, "message": "已删除，该账号不能再登录。审计页里的历史记录还留着。"}

    def add_admin(self, username: str, password: str) -> dict:
        username, password = _check_name_password(username, password)
        if self._admin(username):
            raise ConflictError("这个管理员账号已经有了")
        now = utcnow()
        with self.db.connection() as conn:
            conn.execute(
                "INSERT INTO admins(username, password_hash, created_at) VALUES (?, ?, ?)",
                (username, hash_password(password), now),
            )
        return {"username": username, "message": "已添加管理员，可以登录审计页"}

    def delete_admin(self, username: str) -> dict:
        username = username.strip()
        if not self._admin(username):
            raise NotFoundError("没有这个管理员账号")
        with self.db.connection() as conn:
            count = int(conn.execute("SELECT COUNT(*) AS c FROM admins").fetchone()["c"])
            if count <= 1:
                raise ConflictError("至少留一个管理员账号")
            conn.execute("DELETE FROM admins WHERE username = ?", (username,))
        return {"username": username, "message": "已删除管理员，不能再登录审计页"}

    def list_accounts(self) -> dict:
        with self.db.connection() as conn:
            admins = conn.execute(
                "SELECT username, created_at FROM admins ORDER BY id"
            ).fetchall()
        users = []
        for row in self.users.list_accounts():
            users.append({
                "username": row["username"],
                "display_name": row["display_name"],
                "disabled": bool(row.get("disabled")),
                "created_at": row["created_at"],
            })
        return {
            "admins": [dict(r) for r in admins],
            "users": users,
        }

    def _admin(self, username: str) -> dict | None:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT id, username, password_hash, created_at FROM admins WHERE username = ?",
                (username,),
            ).fetchone()
        return dict(row) if row else None


def _check_name_password(username: str, password: str) -> tuple[str, str]:
    username = (username or "").strip()
    if len(username) < 2 or len(username) > 32:
        raise ValidationError("账号名需要 2 到 32 个字符")
    if any(ch.isspace() for ch in username):
        raise ValidationError("账号名不能有空格")
    if len(password or "") < 6 or len(password) > 64:
        raise ValidationError("密码需要 6 到 64 个字符")
    return username, password
