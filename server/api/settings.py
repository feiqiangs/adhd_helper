"""设置控制器：专注/休息时长、静默期、工作时段、休息区夜间灰掉、天口径。"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from ..deps import current_user_id, get_user_repo
from ..schemas import SettingsOut, SettingsUpdateIn
from ..services.providers import get_task_service

router = APIRouter(prefix="/api/v1/settings", tags=["settings"])


@router.get("", response_model=SettingsOut)
def get_settings_api(uid: int = Depends(current_user_id), users=Depends(get_user_repo)):
    data = users.get_settings(uid)
    return SettingsOut(**{k: data[k] for k in SettingsOut.model_fields if k in data})


@router.patch("", response_model=SettingsOut)
def patch_settings(
    payload: SettingsUpdateIn,
    uid: int = Depends(current_user_id),
    users=Depends(get_user_repo),
):
    data = users.update_settings(uid, payload.model_dump(exclude_unset=True))
    return SettingsOut(**{k: data[k] for k in SettingsOut.model_fields if k in data})
