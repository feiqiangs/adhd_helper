"""提醒控制器。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..deps import current_user_id
from ..schemas import ReminderIn, ReminderOut
from ..services.providers import get_reminder_service

router = APIRouter(prefix="/api/v1/reminders", tags=["reminders"])


@router.post("", response_model=ReminderOut, status_code=201)
async def create_reminder(
    payload: ReminderIn,
    uid: int = Depends(current_user_id),
    service=Depends(get_reminder_service),
):
    return await service.create_and_push(
        uid, payload.task_id, payload.content, payload.trigger_at.isoformat(), "user"
    )


@router.get("", response_model=list[ReminderOut])
def list_reminders(
    status: str | None = Query(default=None),
    uid: int = Depends(current_user_id),
    service=Depends(get_reminder_service),
):
    return service.list_reminders(uid, status)


@router.patch("/{rid}", response_model=ReminderOut)
async def update_reminder(
    rid: int,
    status: str = Query(..., description="sent | dismissed | snoozed | canceled"),
    uid: int = Depends(current_user_id),
    service=Depends(get_reminder_service),
):
    return await service.update_status(uid, rid, status)
