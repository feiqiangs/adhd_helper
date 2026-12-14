"""统计 / 历史 / 里程碑 / 报表控制器。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..deps import current_user_id
from ..schemas import DailyStatOut, DailyStatsIn, HistoryOut, ReportIn, ReportOut, StatsOut
from ..services.providers import get_report_service, get_stats_service

router = APIRouter(prefix="/api/v1", tags=["stats"])


@router.get("/stats", response_model=StatsOut)
def stats(uid: int = Depends(current_user_id), service=Depends(get_stats_service)):
    return service.get_stats(uid)


@router.get("/stats/daily", response_model=list[DailyStatOut])
def list_daily_stats(
    days: int = Query(default=21, ge=1, le=60),
    uid: int = Depends(current_user_id),
    service=Depends(get_stats_service),
):
    return service.list_daily(uid, days)


@router.put("/stats/daily")
def put_daily_stats(
    payload: DailyStatsIn,
    uid: int = Depends(current_user_id),
    service=Depends(get_stats_service),
):
    saved = service.upsert_daily(uid, [d.model_dump() for d in payload.days])
    return {"saved": saved}


@router.get("/history", response_model=HistoryOut)
def history(
    days: int = Query(default=7, ge=1, le=90),
    uid: int = Depends(current_user_id),
    service=Depends(get_stats_service),
):
    return service.get_history(uid, days)


@router.get("/reports/report-data")
def report_data(uid: int = Depends(current_user_id), service=Depends(get_stats_service)):
    """供 AI 定时分析取数（经 MCP 也可见）。"""
    return service.get_report_data(uid)


@router.put("/reports/{period}", response_model=ReportOut)
def put_report(
    period: str,
    payload: ReportIn,
    uid: int = Depends(current_user_id),
    service=Depends(get_report_service),
):
    return service.upsert(uid, period, payload.kind, payload.content, payload.data)


@router.get("/reports/{period}", response_model=ReportOut)
def get_report(
    period: str,
    kind: str = Query(default="monthly"),
    uid: int = Depends(current_user_id),
    service=Depends(get_report_service),
):
    return service.get_by_period(uid, period, kind)


@router.get("/reports", response_model=list[ReportOut])
def list_reports(uid: int = Depends(current_user_id), service=Depends(get_report_service)):
    return service.list_reports(uid)
