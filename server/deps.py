"""依赖注入：把数据库连接与仓储/服务注入到控制器，控制器不直接碰 SQL。"""
from __future__ import annotations

from fastapi import Depends, Request

from .config import Settings, get_settings
from .db import Database, get_db
from .errors import UnauthorizedError
from .repositories.task_repo import TaskRepository
from .repositories.user_repo import UserRepository
from .security import COOKIE_NAME, decode_access_token


def current_user_id(
    request: Request,
    settings: Settings = Depends(get_settings),
    db: Database = Depends(get_db),
) -> int:
    """统一认证：
    1) API Key（Bearer adhf_...）——供 MCP agent / 脚本，天然隔离账号；
    2) httpOnly Cookie（APP 签名令牌）；
    3) Bearer <jwt>——便于调试。
    """
    auth = request.headers.get("authorization", "")
    bearer = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    if bearer.startswith("adhf_"):
        user = UserRepository(db).get_by_api_key(bearer)
        if not user:
            raise UnauthorizedError("API Key 无效")
        return int(user["id"])
    # 显式提供的 Bearer 优先且不回退到 Cookie：无效则直接拒绝，避免认证混淆
    if bearer:
        return decode_access_token(bearer)
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise UnauthorizedError("请先登录")
    return decode_access_token(token)


def get_user_repo(db: Database = Depends(get_db)) -> UserRepository:
    return UserRepository(db)


def get_task_repo(db: Database = Depends(get_db)) -> TaskRepository:
    return TaskRepository(db)


# 服务依赖在 services 模块定义后于此导出，避免循环引用
def _noop() -> None:
    pass
