"""任务控制器：解析请求、调用服务、格式化响应，不写业务逻辑。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..deps import current_user_id
from ..schemas import (
    CompleteIn, FeedbackOut, OperationLogOut, PostponeIn, TaskIn, TaskListOut,
    TaskOut, TaskStatusIn, TaskUpdateIn,
)
from ..services.providers import get_task_service

router = APIRouter(prefix="/api/v1/tasks", tags=["tasks"])


@router.get("", response_model=TaskListOut)
async def list_tasks(
    uid: int = Depends(current_user_id),
    service=Depends(get_task_service),
):
    return await service.list_tasks(uid)


@router.post("", response_model=TaskOut, status_code=201)
async def create_task(
    payload: TaskIn,
    uid: int = Depends(current_user_id),
    service=Depends(get_task_service),
):
    return await service.create(uid, payload.model_dump())


@router.get("/all", response_model=TaskListOut)
async def list_all_tasks(
    uid: int = Depends(current_user_id),
    service=Depends(get_task_service),
):
    return await service.list_all(uid)


@router.get("/{task_id}", response_model=TaskOut)
def get_task(
    task_id: int,
    uid: int = Depends(current_user_id),
    service=Depends(get_task_service),
):
    return service.tasks.get_task(uid, task_id)


@router.patch("/{task_id}", response_model=TaskOut)
async def update_task(
    task_id: int,
    payload: TaskUpdateIn,
    uid: int = Depends(current_user_id),
    service=Depends(get_task_service),
):
    return await service.update(uid, task_id, payload.model_dump(exclude_unset=True))


@router.post("/{task_id}/complete", response_model=TaskOut)
async def complete_task(
    task_id: int,
    payload: CompleteIn,
    uid: int = Depends(current_user_id),
    service=Depends(get_task_service),
):
    return await service.complete(uid, task_id, payload.feedback, payload.tag)


@router.post("/{task_id}/postpone", response_model=TaskOut)
async def postpone_task(
    task_id: int,
    payload: PostponeIn,
    uid: int = Depends(current_user_id),
    service=Depends(get_task_service),
):
    return await service.postpone(uid, task_id, payload.reason)


@router.post("/{task_id}/not-done", response_model=TaskOut)
async def mark_not_done(
    task_id: int,
    uid: int = Depends(current_user_id),
    service=Depends(get_task_service),
):
    return await service.mark_not_done(uid, task_id)


@router.patch("/{task_id}/status", response_model=TaskOut)
async def set_status(
    task_id: int,
    payload: TaskStatusIn,
    uid: int = Depends(current_user_id),
    service=Depends(get_task_service),
):
    return await service.ai_set_status(uid, task_id, payload.status, payload.reason)


@router.post("/{task_id}/verify", response_model=TaskOut)
async def verify_task(
    task_id: int,
    passed: bool = Query(..., description="核验是否通过"),
    reason: str = Query(default="", description="核验说明；打回时附安慰鼓励的话"),
    uid: int = Depends(current_user_id),
    service=Depends(get_task_service),
):
    return await service.verify(uid, task_id, passed, reason)


@router.delete("/{task_id}", status_code=204)
async def delete_task(
    task_id: int,
    uid: int = Depends(current_user_id),
    service=Depends(get_task_service),
):
    await service.delete(uid, task_id)
    return None


@router.get("/{task_id}/logs", response_model=list[OperationLogOut])
def task_logs(
    task_id: int,
    uid: int = Depends(current_user_id),
    service=Depends(get_task_service),
):
    # 复用操作流水查询，按任务过滤在轻量场景下于控制器做（后续可下沉仓储）
    logs = service.get_operation_logs(uid, 500)
    return [x for x in logs if x.get("task_id") == task_id]


@router.get("/meta/operation-logs", response_model=list[OperationLogOut])
def operation_logs(
    uid: int = Depends(current_user_id),
    limit: int = Query(default=100, ge=1, le=500),
    service=Depends(get_task_service),
):
    return service.get_operation_logs(uid, limit)


@router.get("/meta/feedbacks", response_model=list[FeedbackOut])
def feedbacks(
    uid: int = Depends(current_user_id),
    limit: int = Query(default=100, ge=1, le=500),
    service=Depends(get_task_service),
):
    return service.get_feedbacks(uid, limit)
