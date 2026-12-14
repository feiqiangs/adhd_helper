"""认证控制器：注册、登录、当前用户。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Response

from ..config import Settings, get_settings
from ..deps import current_user_id, get_user_repo
from ..schemas import LoginIn, RegisterIn, TokenOut, UserOut
from ..security import COOKIE_NAME, create_access_token
from ..services.auth_service import AuthService
from ..services.providers import get_auth_service

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _token_response(user: dict, settings: Settings, response: Response) -> dict:
    token = create_access_token(user["id"])
    # httpOnly：令牌不进 localStorage，前端 JS 读不到，防 XSS 窃取
    response.set_cookie(
        COOKIE_NAME, token, httponly=True, samesite="lax",
        max_age=settings.token_ttl_days * 86400,
        secure=settings.app_env == "production",
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": UserOut.model_validate(user),
    }


@router.post("/register", response_model=TokenOut)
def register(
    payload: RegisterIn, response: Response, service: AuthService = Depends(get_auth_service)
):
    user = service.register(payload.username, payload.password, payload.display_name)
    return _token_response(user, get_settings(), response)


@router.post("/login", response_model=TokenOut)
def login(
    payload: LoginIn, response: Response, service: AuthService = Depends(get_auth_service)
):
    user = service.login(payload.username, payload.password)
    return _token_response(user, get_settings(), response)


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME)
    return {"ok": True}


@router.get("/me", response_model=UserOut)
def me(uid: int = Depends(current_user_id), users=Depends(get_user_repo)):
    return UserOut.model_validate(users.get_by_id(uid))


@router.get("/ws-token")
def ws_token(uid: int = Depends(current_user_id)):
    """给页面建立 WebSocket 用。登录 Cookie 是 httpOnly，页面脚本读不到。"""
    return {"token": create_access_token(uid)}
