"""同步控制器：版本号比对 + 低频兜底同步 + 通知拉取。

APP 逻辑：拿本地 version 比对；不一致以服务端为准整体替换缓存。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..db import get_db
from ..deps import current_user_id, get_user_repo
from ..services.providers import get_task_service

router = APIRouter(prefix="/api/v1/sync", tags=["sync"])


@router.get("/version")
def version(uid: int = Depends(current_user_id), users=Depends(get_user_repo)):
    return {"version": users.get_version(uid)}


@router.get("/tasks")
async def sync_tasks(
    version: int = Query(default=-1, ge=-1, description="APP 本地待办版本号"),
    uid: int = Depends(current_user_id),
    service=Depends(get_task_service),
):
    payload = await service.list_tasks(uid)
    changed = version != payload["version"]
    return {
        "version": payload["version"],
        "changed": changed,
        "tasks": payload["tasks"] if changed else [],
    }


@router.get("/notifications")
def notifications(
    after_id: int = Query(default=0, ge=0),
    uid: int = Depends(current_user_id),
    db=Depends(get_db),
):
    """兜底通道：APP 离线重连后按 id 拉未读消息。"""
    with db.connection() as conn:
        rows = conn.execute(
            """SELECT id, kind, payload, read, created_at FROM notifications
               WHERE user_id = ? AND id > ? ORDER BY id ASC LIMIT 100""",
            (uid, after_id),
        ).fetchall()
    return [dict(r) for r in rows]
