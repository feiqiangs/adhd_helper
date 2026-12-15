"""只监听 127.0.0.1:8444 的账号管理接口。不挂到公网服务上。"""
from __future__ import annotations

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .config import get_settings
from .db import Database, get_db
from .errors import register_error_handlers
from .security import secrets_equal
from .services.account_service import AccountService

ADMIN_HOST = "127.0.0.1"
ADMIN_PORT = 8444

app = FastAPI(title="本机账号管理", docs_url=None, redoc_url=None, openapi_url=None)
register_error_handlers(app)


class UserIn(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)
    display_name: str = ""


class AdminIn(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


def _accounts(db: Database = Depends(get_db)) -> AccountService:
    return AccountService(db)


@app.middleware("http")
async def local_only(request: Request, call_next):
    host = request.client.host if request.client else ""
    if host not in {"127.0.0.1", "::1"}:
        return JSONResponse(
            status_code=403,
            content={"error": {"code": "FORBIDDEN", "message": "只能在本机访问"}},
        )
    token = _bearer(request)
    expected = get_settings().local_admin_token.strip()
    if not expected or not token or not secrets_equal(token, expected):
        return JSONResponse(
            status_code=401,
            content={"error": {"code": "UNAUTHORIZED", "message": "本机管理口令不对"}},
        )
    return await call_next(request)


@app.get("/health")
def health():
    return {"status": "ok", "bind": f"{ADMIN_HOST}:{ADMIN_PORT}"}


@app.get("/accounts")
def list_accounts(accounts: AccountService = Depends(_accounts)):
    return accounts.list_accounts()


@app.post("/users", status_code=201)
def add_user(payload: UserIn, accounts: AccountService = Depends(_accounts)):
    return accounts.add_user(payload.username, payload.password, payload.display_name)


@app.delete("/users/{username}")
def delete_user(username: str, accounts: AccountService = Depends(_accounts)):
    return accounts.delete_user(username)


@app.post("/admins", status_code=201)
def add_admin(payload: AdminIn, accounts: AccountService = Depends(_accounts)):
    return accounts.add_admin(payload.username, payload.password)


@app.delete("/admins/{username}")
def delete_admin(username: str, accounts: AccountService = Depends(_accounts)):
    return accounts.delete_admin(username)


def _bearer(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""
