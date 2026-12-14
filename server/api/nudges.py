"""休息区召回：上报当前页面，以及 AI 发一条只在休息区弹出的消息。"""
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


@router.post("/nudges", status_code=201)
async def send_nudge(
    payload: NudgeIn,
    uid: int = Depends(current_user_id),
    service=Depends(get_nudge_service),
):
    return await service.send(uid, payload.content)
