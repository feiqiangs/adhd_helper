"""休息区链接消息：AI 发来，手机休息区展示，点开网页。"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from ..deps import current_user_id
from ..schemas import RestLinkIn, RestLinkOut
from ..services.providers import get_rest_link_service

router = APIRouter(prefix="/api/v1/rest-links", tags=["rest-links"])


@router.get("", response_model=list[RestLinkOut])
def list_links(uid: int = Depends(current_user_id), service=Depends(get_rest_link_service)):
    return service.list_for(uid)


@router.post("", response_model=RestLinkOut, status_code=201)
async def create_link(
    payload: RestLinkIn,
    uid: int = Depends(current_user_id),
    service=Depends(get_rest_link_service),
):
    return await service.send(uid, payload.content, payload.url)


@router.delete("/{link_id}", status_code=204)
def delete_link(
    link_id: int,
    uid: int = Depends(current_user_id),
    service=Depends(get_rest_link_service),
):
    service.delete(uid, link_id)
