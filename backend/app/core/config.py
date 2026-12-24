"""Validated environment-backed application configuration."""

from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings. Secret values are never rendered in logs or repr output."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_env: Literal["local", "test", "staging", "production-like"] = "local"
    app_name: str = "RelayX"
    app_version: str = "0.1.0"
    log_level: str = "INFO"
    database_url: str = "postgresql+psycopg://relayx_app:relayx_app@localhost:5432/relayx"
    migration_database_url: SecretStr | None = None
    auth_jwt_secret: SecretStr
    auth_jwt_issuer: str = "relayx"
    auth_jwt_audience: str = "relayx-api"
    auth_jwt_leeway_seconds: int = Field(default=5, ge=0, le=60)
    enable_eval_endpoints: bool = False
    tms_base_url: str = "https://d2fx6o52qv8n2b.cloudfront.net"
    tms_rpm_limit: int = Field(default=24, ge=1, le=30)
    tms_writes_enabled: bool = False
    tms_dry_run: bool = True
    timezone: str = "Asia/Kolkata"

    @field_validator("auth_jwt_secret")
    @classmethod
    def validate_jwt_secret(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("AUTH_JWT_SECRET must contain at least 32 characters")
        return value

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Unknown timezone: {value}") from exc
        return value

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        normalized = value.upper()
        if normalized not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR or CRITICAL")
        return normalized


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process settings, cached after the first validated read."""

    return Settings()
