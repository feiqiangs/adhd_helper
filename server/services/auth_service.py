"""认证服务：注册、登录。"""
from __future__ import annotations

from ..errors import UnauthorizedError
from ..logging_conf import get_logger
from ..repositories.user_repo import UserRepository
from ..security import hash_password, verify_password

log = get_logger(__name__)


class AuthService:
    def __init__(self, user_repo: UserRepository):
        self.users = user_repo

    def register(self, username: str, password: str, display_name: str = "") -> dict:
        user = self.users.create(username, hash_password(password), display_name)
        log.info("user registered", extra={"user_id": user["id"]})
        return user

    def login(self, username: str, password: str) -> dict:
        user = self.users.get_by_username(username)
        if not user or not verify_password(password, user["password_hash"]):
            raise UnauthorizedError("用户名或密码错误")
        if user.get("disabled"):
            raise UnauthorizedError("这个账号已停用")
        return user
