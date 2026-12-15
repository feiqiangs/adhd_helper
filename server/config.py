"""集中配置：全部来自环境变量，启动时校验、快速失败。"""
from __future__ import annotations

import json
from functools import lru_cache
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# 开发环境兜底密钥：仅当 APP_ENV=dev 时允许使用，生产环境必须显式配置 SECRET_KEY。
_DEV_SECRET = "adhd-dev-only-secret-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_env: str = Field(default="dev", description="dev | production")
    secret_key: str = Field(default=_DEV_SECRET, description="令牌签名密钥")
    database_path: str = Field(default="./data/adhd.db", description="SQLite 文件路径")
    api_host: str = Field(default="127.0.0.1")
    api_port: int = Field(default=8000)
    # 对外地址。域名解析变了也不用改 APP 和 MCP。IP 加同一端口仍然能访问。
    public_base_url: str = Field(default="http://phaedon.ltd:8443")
    audit_username: str = Field(default="")
    audit_password: str = Field(default="")
    # 只给本机脚本用，用来访问 127.0.0.1:8444。不要配成公网可访问。
    local_admin_token: str = Field(default="")
    token_ttl_days: int = Field(default=7, ge=1)
    log_level: str = Field(default="INFO")
    # JSON 数组字符串，例如 '["http://localhost:8000"]'
    cors_origins: str = Field(default='["http://localhost:8000","http://127.0.0.1:8000"]')

    @field_validator("cors_origins")
    @classmethod
    def _check_cors(cls, v: str) -> str:
        parsed = json.loads(v)
        if not isinstance(parsed, list):
            raise ValueError("CORS_ORIGINS 必须是 JSON 数组字符串")
        if v != '["*"]' and "*" in parsed:
            raise ValueError("生产环境禁止 CORS 通配符 *")
        return v

    @property
    def cors_origin_list(self) -> List[str]:
        return json.loads(self.cors_origins)

    @property
    def public_base(self) -> str:
        return self.public_base_url.strip().rstrip("/")

    def validate_runtime(self) -> None:
        """启动时的额外校验：生产环境禁止使用兜底密钥与通配符 CORS。"""
        if self.app_env == "production" and self.secret_key == _DEV_SECRET:
            raise RuntimeError("生产环境必须通过 SECRET_KEY 配置签名密钥")
        if self.app_env == "production" and "*" in self.cors_origin_list:
            raise RuntimeError("生产环境禁止 CORS 通配符")


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.validate_runtime()
    return s
