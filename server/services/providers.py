"""服务层依赖提供者：控制器通过 Depends 注入，不自行 new 仓储。"""
from __future__ import annotations

from fastapi import Depends

from ..db import Database, get_db
from ..deps import get_task_repo, get_user_repo
from ..repositories.task_repo import TaskRepository
from ..repositories.user_repo import UserRepository
from .auth_service import AuthService
from .reminder_service import ReminderService
from .report_service import ReportService
from .stats_service import StatsService
from .nudge_service import NudgeService
from .rest_link_service import RestLinkService
from .task_service import TaskService


def get_auth_service(users: UserRepository = Depends(get_user_repo)) -> AuthService:
    return AuthService(users)


def get_task_service(
    db: Database = Depends(get_db),
    tasks: TaskRepository = Depends(get_task_repo),
    users: UserRepository = Depends(get_user_repo),
) -> TaskService:
    return TaskService(db, tasks, users)


def get_stats_service(
    db: Database = Depends(get_db),
    tasks: TaskRepository = Depends(get_task_repo),
    users: UserRepository = Depends(get_user_repo),
) -> StatsService:
    return StatsService(db, tasks, users)


def get_reminder_service(
    db: Database = Depends(get_db),
    users: UserRepository = Depends(get_user_repo),
) -> ReminderService:
    return ReminderService(db, users)


def get_report_service(db: Database = Depends(get_db)) -> ReportService:
    return ReportService(db)


def get_nudge_service(db: Database = Depends(get_db)) -> NudgeService:
    return NudgeService(db)


def get_rest_link_service(db: Database = Depends(get_db)) -> RestLinkService:
    return RestLinkService(db)
