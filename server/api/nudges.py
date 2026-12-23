"""强制通知：上报当前页面、发送、确认已展示。"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from ..deps import current_user_id
from ..schemas import NudgeIn, ZoneIn
from ..services.providers import get_nudge_service

router = APIRouter(prefix="/api/v1", tags=["nudges"])


@router.post("/presence")
async def set_presence(
    payload: ZoneIn,
    uid: int = Depends(current_user_id),
    service=Depends(get_nudge_service),
):
    return await service.set_zone(uid, payload.zone)


@router.get("/nudges/pending")
async def get_pending_nudge(
    uid: int = Depends(current_user_id),
    service=Depends(get_nudge_service),
):
    return await service.pending(uid)


@router.post("/nudges", status_code=201)
async def send_nudge(
    payload: NudgeIn,
    uid: int = Depends(current_user_id),
    service=Depends(get_nudge_service),
):
    return await service.send(uid, payload.content)


@router.post("/nudges/{nudge_id}/ack")
async def ack_nudge(
    nudge_id: int,
    uid: int = Depends(current_user_id),
    service=Depends(get_nudge_service),
):
    return await service.ack(uid, nudge_id)
