"""专注/休息计时控制器（原生计时器上报的会话）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from ..db import get_db
from ..deps import current_user_id
from ..schemas import FocusSessionIn, FocusSessionOut
from ..services.providers import get_task_service

router = APIRouter(prefix="/api/v1/focus", tags=["focus"])


@router.post("/sessions", status_code=201)
async def log_session(
    payload: FocusSessionIn,
    uid: int = Depends(current_user_id),
    service=Depends(get_task_service),
):
    return await service.log_focus(
        uid, payload.kind, payload.task_id, payload.duration_s,
        payload.started_at.isoformat(), payload.ended_at.isoformat(),
    )


@router.get("/sessions", response_model=list[FocusSessionOut])
def list_sessions(
    uid: int = Depends(current_user_id),
    db=Depends(get_db),
):
    with db.connection() as conn:
        rows = conn.execute(
            """SELECT id, kind, task_id, duration_s, started_at, ended_at, created_at
               FROM focus_sessions WHERE user_id = ? ORDER BY ended_at DESC LIMIT 200""",
            (uid,),
        ).fetchall()
    return [dict(r) for r in rows]
