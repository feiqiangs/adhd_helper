"""Pydantic 请求/响应模型：所有输入在边界处校验，绝不信任客户端数据。"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

# ---------- 认证 ----------
class RegisterIn(BaseModel):
    username: str = Field(min_length=2, max_length=32)
    password: str = Field(min_length=6, max_length=64)
    display_name: str = Field(default="", max_length=64)


class LoginIn(BaseModel):
    username: str = Field(min_length=2, max_length=32)
    password: str = Field(min_length=6, max_length=64)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserOut"


class UserOut(BaseModel):
    id: int
    username: str
    display_name: str
    api_key: str
    created_at: str

    model_config = {"from_attributes": True}


# ---------- 任务 ----------
class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    priority: int = Field(default=0, ge=0, le=100)
    recommended: bool = False
    due_at: datetime | None = None


class TaskUpdateIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    priority: int | None = Field(default=None, ge=0, le=100)
    recommended: bool | None = None
    due_at: datetime | None = None


class TaskStatusIn(BaseModel):
    # Explicit literals for Python 3.10 (Literal[*tuple] needs 3.11+)
    status: Literal["pending", "reviewing", "done", "rejected", "invalid"]
    reason: str = Field(default="", max_length=500)


class CompleteIn(BaseModel):
    feedback: str = Field(default="", max_length=500)
    tag: str = Field(default="", max_length=32)


class PostponeIn(BaseModel):
    reason: str = Field(default="", max_length=500)


class TaskOut(BaseModel):
    id: int
    user_id: int
    title: str
    description: str
    status: str
    priority: int
    recommended: bool
    due_at: str | None
    completed_at: str | None
    completion_feedback: str
    reject_reason: str
    status_reason: str
    deleted: bool
    created_at: str
    updated_at: str

    model_config = {"from_attributes": True}


class TaskListOut(BaseModel):
    version: int
    tasks: list[TaskOut]


# ---------- 操作记录 / 反馈 ----------
class OperationLogOut(BaseModel):
    id: int
    task_id: int | None
    action: str
    source: str
    detail: str
    created_at: str

    model_config = {"from_attributes": True}


class FeedbackOut(BaseModel):
    id: int
    task_id: int
    kind: str
    content: str
    created_at: str

    model_config = {"from_attributes": True}


# ---------- 专注 / 休息计时 ----------
class FocusSessionIn(BaseModel):
    kind: Literal["focus", "rest"] = "focus"
    task_id: int | None = None
    duration_s: int = Field(gt=0, le=24 * 3600)
    started_at: datetime
    ended_at: datetime

    @field_validator("ended_at")
    @classmethod
    def _end_after_start(cls, v: datetime, info) -> datetime:
        start = info.data.get("started_at")
        if start and v < start:
            raise ValueError("ended_at 不能早于 started_at")
        return v


class FocusSessionOut(BaseModel):
    id: int
    kind: str
    task_id: int | None
    duration_s: int
    started_at: str
    ended_at: str
    created_at: str

    model_config = {"from_attributes": True}


# ---------- 提醒 ----------
class ReminderIn(BaseModel):
    task_id: int | None = None
    content: str = Field(default="", max_length=500)
    trigger_at: datetime


class ReminderOut(BaseModel):
    id: int
    task_id: int | None
    content: str
    trigger_at: str
    status: str
    source: str
    snooze_count: int
    created_at: str

    model_config = {"from_attributes": True}


# ---------- 休息区召回 ----------
class ZoneIn(BaseModel):
    zone: Literal["todo", "pomodoro", "rest", "history", "milestone"]


class NudgeIn(BaseModel):
    content: str = Field(min_length=1, max_length=300)


class NudgeOut(BaseModel):
    id: int
    content: str


class RestLinkIn(BaseModel):
    content: str = Field(min_length=1, max_length=200)
    url: str = Field(min_length=4, max_length=500)

    @field_validator("content")
    @classmethod
    def _content(cls, v: str) -> str:
        text = " ".join(v.split())
        if not text:
            raise ValueError("写一句说明")
        return text[:200]

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        return RestSite(url=v, name="链接").url


class RestLinkOut(BaseModel):
    id: int
    content: str
    url: str
    created_at: str


# ---------- 设置 ----------
class RestSite(BaseModel):
    url: str = Field(min_length=4, max_length=500)
    name: str = Field(default="", max_length=32)

    @field_validator("url")
    @classmethod
    def _http_url(cls, v: str) -> str:
        from urllib.parse import urlparse
        text = v.strip()
        if not text.startswith(("http://", "https://")):
            text = "https://" + text
        parsed = urlparse(text)
        try:
            host = parsed.hostname or ""
        except ValueError:
            host = ""
        host = host.removeprefix("www.").lower()
        if parsed.scheme not in ("http", "https") or not host or "." not in host or " " in host:
            raise ValueError("请输入有效网址")
        if (parsed.path in ("", "/")) and not parsed.query and not parsed.fragment:
            text = f"{parsed.scheme}://{parsed.netloc}"
        return text

    @field_validator("name")
    @classmethod
    def _name(cls, v: str, info) -> str:
        name = (v or "").strip()
        if name:
            return name[:32]
        from urllib.parse import urlparse
        host = urlparse(info.data.get("url", "")).hostname or ""
        host = host.removeprefix("www.")
        return (host or "链接")[:32]


class SettingsOut(BaseModel):
    focus_minutes: int
    rest_minutes: int
    quiet_hours: Any
    work_windows: Any
    rest_blackout: Any
    reminder_max_per_day: int
    day_start: str
    rest_sites: list[RestSite] = Field(default_factory=list)


class SettingsUpdateIn(BaseModel):
    focus_minutes: int | None = Field(default=None, ge=1, le=180)
    rest_minutes: int | None = Field(default=None, ge=1, le=120)
    quiet_hours: Any = None
    work_windows: Any = None
    rest_blackout: Any = None
    reminder_max_per_day: int | None = Field(default=None, ge=0, le=50)
    day_start: str | None = None
    rest_sites: list[RestSite] | None = Field(default=None, max_length=20)


# ---------- 统计 ----------
class StatChange(BaseModel):
    completed: int = 0
    focus_minutes: int = 0
    rest_minutes: int = 0
    postponed: int = 0


class StatsOut(BaseModel):
    today_focus_minutes: int
    week_focus_minutes: int
    today_completed: int
    week_completed: int
    week_postponed: int
    today_rest_minutes: int = 0
    today_postponed: int = 0
    week_rest_minutes: int = 0
    focus_delta_pct: float
    completed_delta_pct: float
    praise: str
    mention_reward: bool
    vs_yesterday: StatChange = Field(default_factory=StatChange)
    vs_last_week: StatChange = Field(default_factory=StatChange)


class DailyStatIn(BaseModel):
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    focus_minutes: int = Field(ge=0, le=24 * 60)
    rest_minutes: int = Field(ge=0, le=24 * 60)
    completed: int = Field(ge=0, le=500)
    postponed: int = Field(ge=0, le=500)


class DailyStatsIn(BaseModel):
    days: list[DailyStatIn] = Field(min_length=1, max_length=21)


class DailyStatOut(DailyStatIn):
    pass


class HistoryOut(BaseModel):
    range: str
    completed: list[TaskOut]
    focus_sessions: list[FocusSessionOut]


# ---------- 报表 ----------
class ReportIn(BaseModel):
    period: str = Field(min_length=4, max_length=16)
    kind: str = Field(default="monthly", max_length=32)
    content: str = Field(default="", max_length=10000)
    data: dict[str, Any] = Field(default_factory=dict)


class ReportOut(BaseModel):
    id: int
    period: str
    kind: str
    content: str
    data: Any
    created_at: str

    model_config = {"from_attributes": True}


TokenOut.model_rebuild()
