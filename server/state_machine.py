"""任务状态机：避免 AI 把数据写乱的唯一权威定义。

状态：
  pending  待办（默认）
  reviewing 审核中（用户点完成，等待 AI verify）
  done     已完成（AI 核验通过 或 AI 主动标记完成）
  rejected 被打回（AI 核验不通过，附安慰话，回落到未完成）
  invalid  已失效（AI 判定不再有意义）

设计动机：完成判定权在 AI（见产品方案「完成核验机制」）。用户点完成只是进入
审核阶段，不直接完成；这防止「糊弄一下、草草了事」。被打回时用温和文案呈现。

转移表：仅列出允许的 (from, to)；任意状态可软删除、可被 AI 失效。
"""
from __future__ import annotations

from typing import Final

from .errors import ConflictError

PENDING: Final = "pending"
REVIEWING: Final = "reviewing"
DONE: Final = "done"
REJECTED: Final = "rejected"
INVALID: Final = "invalid"

ALL_STATUSES: Final = (PENDING, REVIEWING, DONE, REJECTED, INVALID)
ACTIVE_STATUSES: Final = (PENDING, REVIEWING, REJECTED)  # 出现在待办列表的状态

# key = from, value = 允许的 to 集合
_TRANSITIONS: dict[str, set[str]] = {
    PENDING: {REVIEWING, DONE, INVALID},
    REVIEWING: {DONE, REJECTED, INVALID, PENDING},
    REJECTED: {REVIEWING, DONE, INVALID},
    DONE: {PENDING, INVALID},       # 误操作回退
    INVALID: set(),
}


def can_transition(src: str, dst: str) -> bool:
    if src == dst:
        return True
    return dst in _TRANSITIONS.get(src, set())


def ensure_transition(src: str, dst: str) -> None:
    if not can_transition(src, dst):
        raise ConflictError(
            f"任务状态不允许从 {src!r} 变为 {dst!r}",
            details={"from": src, "to": dst},
        )


def is_active(status: str) -> bool:
    return status in ACTIVE_STATUSES
