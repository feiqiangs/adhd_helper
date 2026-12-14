"""健康检查：/health 存活，/ready 就绪（含数据库连通性）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from ..db import Database, get_db

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/ready")
def ready(db: Database = Depends(get_db)):
    try:
        with db.connection() as conn:
            conn.execute("SELECT 1").fetchone()
        return {"status": "ready", "db": "ok"}
    except Exception as exc:
        return {"status": "not_ready", "db": "error"}
