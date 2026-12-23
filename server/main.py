"""FastAPI 应用入口：集中装配中间件、错误处理、路由与静态资源。"""
from __future__ import annotations

import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .admin_api import ADMIN_HOST, ADMIN_PORT, app as admin_app
from .api import audit, auth, focus, health, nudges, portal, reminders, rest_links, stats, sync, tasks, ws
from .api import settings as settings_api
from .config import get_settings
from .db import get_db, init_db
from .services.account_service import AccountService
from .errors import register_error_handlers
from .logging_conf import get_logger, new_request_id, request_id_var, setup_logging

log = get_logger(__name__)
_admin_server: uvicorn.Server | None = None

SERVER_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SERVER_DIR.parent
APP_DIR = PROJECT_ROOT / "app"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    setup_logging(settings.log_level)
    db = init_db()
    AccountService(db).seed_admin_from_env(settings.audit_username, settings.audit_password)
    _start_local_admin()
    log.info("server started", extra={"env": settings.app_env})
    yield
    if _admin_server is not None:
        _admin_server.should_exit = True
    log.info("server stopped")


def _start_local_admin() -> None:
    """账号管理只绑本机 8444，不随公网端口暴露。"""
    global _admin_server
    config = uvicorn.Config(
        admin_app,
        host=ADMIN_HOST,
        port=ADMIN_PORT,
        log_level="info",
        access_log=False,
    )
    server = uvicorn.Server(config)
    server.install_signal_handlers = False
    _admin_server = server
    threading.Thread(target=server.run, name="localhost-admin", daemon=True).start()
    log.info("local account admin listening on %s:%s", ADMIN_HOST, ADMIN_PORT)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="ADHD 任务分解与注意力管理系统 · 服务端",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = new_request_id()
        token = request_id_var.set(rid)
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["X-Request-ID"] = rid
            return response
        finally:
            duration = (time.perf_counter() - start) * 1000
            log.info(
                "request",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": status,
                    "duration_ms": round(duration, 1),
                },
            )
            request_id_var.reset(token)

    register_error_handlers(app)

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(tasks.router)
    app.include_router(focus.router)
    app.include_router(stats.router)
    app.include_router(reminders.router)
    app.include_router(nudges.router)
    app.include_router(rest_links.router)
    app.include_router(settings_api.router)
    app.include_router(sync.router)
    app.include_router(portal.router)
    app.include_router(audit.router)
    app.include_router(ws.router)

    # H5 客户端：界面文件随服务端更新
    app.mount("/static", StaticFiles(directory=str(APP_DIR)), name="static")

    @app.get("/app", include_in_schema=False)
    @app.get("/app/", include_in_schema=False)
    def app_index():
        return FileResponse(str(APP_DIR / "index.html"), headers={"Cache-Control": "no-cache"})

    @app.get("/", include_in_schema=False)
    def root():
        return FileResponse(str(APP_DIR / "landing.html"), headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
