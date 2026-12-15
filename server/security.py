"""认证工具：签名访问令牌（不存 localStorage，走 httpOnly Cookie）+ 密码哈希 + API Key 解析。"""
from __future__ import annotations

import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone

from .config import get_settings
from .errors import UnauthorizedError

COOKIE_NAME = "adhd_token"
AUDIT_COOKIE = "adhd_audit"


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 120_000)
    return f"pbkdf2_sha256$120000${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, rounds, salt_hex, digest_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), int(rounds)
        )
        return hmac.compare_digest(dk.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def _b64url_encode(raw: bytes) -> str:
    import base64
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _b64url_decode(text: str) -> bytes:
    import base64
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def create_access_token(user_id: int) -> str:
    """自包含签名令牌：payload = uid.exp，HMAC-SHA256 签名。"""
    settings = get_settings()
    exp = datetime.now(timezone.utc) + timedelta(days=settings.token_ttl_days)
    payload = f"{user_id}.{int(exp.timestamp())}".encode()
    sig = hmac.new(settings.secret_key.encode(), payload, hashlib.sha256).digest()
    return f"{_b64url_encode(payload)}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> int:
    settings = get_settings()
    try:
        payload_b64, sig_b64 = token.split(".")
        payload = _b64url_decode(payload_b64)
        sig = _b64url_decode(sig_b64)
    except (ValueError, TypeError):
        raise UnauthorizedError("无效的访问令牌")
    expected = hmac.new(settings.secret_key.encode(), payload, hashlib.sha256).digest()
    if not hmac.compare_digest(sig, expected):
        raise UnauthorizedError("访问令牌签名无效")
    try:
        uid_str, exp_str = payload.decode().split(".")
        uid, exp = int(uid_str), int(exp_str)
    except (ValueError, TypeError):
        raise UnauthorizedError("无效的访问令牌")
    if datetime.now(timezone.utc).timestamp() > exp:
        raise UnauthorizedError("访问令牌已过期，请重新登录")
    return uid


def create_audit_token() -> str:
    """审计页会话。只证明管理员登录过，不代表某个 APP 账号。"""
    settings = get_settings()
    exp = int((datetime.now(timezone.utc) + timedelta(hours=12)).timestamp())
    payload = f"audit.{exp}".encode()
    sig = hmac.new(settings.secret_key.encode(), payload, hashlib.sha256).digest()
    return f"{_b64url_encode(payload)}.{_b64url_encode(sig)}"


def audit_token_ok(token: str | None) -> bool:
    if not token or "." not in token:
        return False
    settings = get_settings()
    try:
        payload_b64, sig_b64 = token.split(".", 1)
        payload = _b64url_decode(payload_b64)
        sig = _b64url_decode(sig_b64)
    except (ValueError, TypeError):
        return False
    expected = hmac.new(settings.secret_key.encode(), payload, hashlib.sha256).digest()
    if not hmac.compare_digest(sig, expected):
        return False
    try:
        kind, exp_str = payload.decode().split(".", 1)
        exp = int(exp_str)
    except (ValueError, TypeError):
        return False
    if kind != "audit":
        return False
    return datetime.now(timezone.utc).timestamp() <= exp


def secrets_equal(left: str, right: str) -> bool:
    """比较两段文本，避免用长度不同的 compare_digest 直接抛错。"""
    return hmac.compare_digest(
        hashlib.sha256(left.encode()).digest(),
        hashlib.sha256(right.encode()).digest(),
    )
