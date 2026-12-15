"""认证控制器：注册、登录、当前用户。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from ..config import Settings, get_settings
from ..deps import current_user_id, get_user_repo
from ..schemas import LoginIn, RegisterIn, TokenOut, UserOut
from ..errors import ForbiddenError
from ..security import COOKIE_NAME, create_access_token
from ..services.auth_service import AuthService
from ..services.providers import get_auth_service

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _cookie_secure(request: Request) -> bool:
    # 按这次请求是不是 HTTPS 决定，不按 APP_ENV。
    # 云服务器先用 http://IP:8000 试时，生产环境也能把登录态留下来。
    return request.url.scheme == "https"


def _token_response(user: dict, settings: Settings, response: Response, request: Request) -> dict:
    token = create_access_token(user["id"])
    # httpOnly：令牌不进 localStorage，前端 JS 读不到，防 XSS 窃取
    response.set_cookie(
        COOKIE_NAME, token, httponly=True, samesite="lax",
        max_age=settings.token_ttl_days * 86400,
        secure=_cookie_secure(request),
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": UserOut.model_validate(user),
    }


@router.post("/register", response_model=TokenOut)
def register(
    payload: RegisterIn,
    request: Request,
    response: Response,
    service: AuthService = Depends(get_auth_service),
):
    raise ForbiddenError("不开放注册。账号由管理员在服务器上添加。")


@router.post("/login", response_model=TokenOut)
def login(
    payload: LoginIn,
    request: Request,
    response: Response,
    service: AuthService = Depends(get_auth_service),
):
    user = service.login(payload.username, payload.password)
    return _token_response(user, get_settings(), response, request)


@router.post("/logout")
def logout(request: Request, response: Response):
    response.delete_cookie(COOKIE_NAME, samesite="lax", secure=_cookie_secure(request))
    return {"ok": True}


@router.get("/me", response_model=UserOut)
def me(uid: int = Depends(current_user_id), users=Depends(get_user_repo)):
    return UserOut.model_validate(users.get_by_id(uid))


@router.get("/ws-token")
def ws_token(uid: int = Depends(current_user_id)):
    """给页面建立 WebSocket 用。登录 Cookie 是 httpOnly，页面脚本读不到。"""
    return {"token": create_access_token(uid)}
