"""Validated environment-backed application configuration."""

from functools import lru_cache
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.customer_origin import CustomerOriginError, CustomerOriginPolicy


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
    operator_jwks_url: AnyHttpUrl | None = None
    operator_jwt_issuer: str | None = None
    operator_jwt_audience: str | None = None
    operator_jwt_algorithms: str = "RS256"
    operator_idempotency_hmac_secret: SecretStr | None = None
    llm_enabled: bool = False
    llm_addr01_accepted: bool = False
    llm_provider_privacy_approved: bool = False
    llm_provider: Literal["gemini", "groq"] | None = None
    llm_model: str | None = None
    llm_timeout_seconds: int = Field(default=30, ge=5, le=120)
    gemini_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    demo_mode: bool = False
    demo_operator_token_secret: SecretStr | None = None
    demo_tenant_id: UUID | None = None
    enable_eval_endpoints: bool = False
    evaluation_global_writes_enabled: bool = False
    customer_chat_acceptance_enabled: bool = False
    customer_chat_allowed_origins: list[str] = Field(default_factory=list)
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

    @field_validator(
        "operator_jwks_url", "operator_jwt_issuer", "operator_jwt_audience", mode="before"
    )
    @classmethod
    def normalize_optional_operator_settings(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("operator_jwt_algorithms")
    @classmethod
    def validate_operator_jwt_algorithms(cls, value: str) -> str:
        algorithms = [item.strip() for item in value.split(",") if item.strip()]
        allowed = {"RS256", "ES256"}
        if (
            not algorithms
            or len(algorithms) != len(set(algorithms))
            or not set(algorithms).issubset(allowed)
        ):
            raise ValueError(
                "OPERATOR_JWT_ALGORITHMS must contain unique RS256 and/or ES256 values"
            )
        return ",".join(algorithms)

    @field_validator("demo_operator_token_secret", "demo_tenant_id", mode="before")
    @classmethod
    def normalize_optional_demo_settings(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("operator_idempotency_hmac_secret")
    @classmethod
    def validate_operator_idempotency_hmac_secret(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and len(value.get_secret_value()) < 32:
            raise ValueError("OPERATOR_IDEMPOTENCY_HMAC_SECRET must contain at least 32 characters")
        return value

    @field_validator("llm_provider", "llm_model", mode="before")
    @classmethod
    def normalize_optional_llm_settings(cls, value: object) -> object:
        if isinstance(value, str):
            normalized = value.strip()
            return normalized or None
        return value

    @field_validator("gemini_api_key", "groq_api_key", mode="before")
    @classmethod
    def normalize_optional_llm_secrets(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def validate_llm_configuration(self) -> "Settings":
        """Require an explicit provider and provider-specific secret before any LLM call."""
        if not self.llm_enabled:
            return self
        if self.app_env != "staging":
            raise ValueError(
                "LLM_ENABLED is allowed only in an explicitly approved staging environment"
            )
        if not self.llm_addr01_accepted:
            raise ValueError("LLM_ADDR01_ACCEPTED=true is required before external LLM inference")
        if not self.llm_provider_privacy_approved:
            raise ValueError(
                "LLM_PROVIDER_PRIVACY_APPROVED=true is required before external LLM inference"
            )
        if self.llm_provider is None:
            raise ValueError("LLM_PROVIDER must be gemini or groq when LLM_ENABLED=true")
        if self.llm_provider == "gemini" and self.gemini_api_key is None:
            raise ValueError("GEMINI_API_KEY is required when Gemini is enabled")
        if self.llm_provider == "groq" and self.groq_api_key is None:
            raise ValueError("GROQ_API_KEY is required when Groq is enabled")
        if self.llm_model is not None and len(self.llm_model) > 120:
            raise ValueError("LLM_MODEL must be at most 120 characters")
        return self

    @model_validator(mode="after")
    def validate_operator_auth_configuration(self) -> "Settings":
        if (
            self.operator_idempotency_hmac_secret is not None
            and self.operator_idempotency_hmac_secret.get_secret_value()
            == self.auth_jwt_secret.get_secret_value()
        ):
            raise ValueError("OPERATOR_IDEMPOTENCY_HMAC_SECRET must not reuse AUTH_JWT_SECRET")
        configured = (
            self.operator_jwks_url is not None,
            self.operator_jwt_issuer is not None,
            self.operator_jwt_audience is not None,
        )
        if any(configured) and not all(configured):
            raise ValueError(
                "OPERATOR_JWKS_URL, OPERATOR_JWT_ISSUER and OPERATOR_JWT_AUDIENCE "
                "must be configured together"
            )
        if self.operator_jwks_url is not None and self.operator_idempotency_hmac_secret is None:
            raise ValueError(
                "OPERATOR_IDEMPOTENCY_HMAC_SECRET is required when operator authentication is enabled"
            )
        if self.operator_jwks_url is not None:
            if self.operator_jwks_url.scheme != "https":
                raise ValueError("OPERATOR_JWKS_URL must use HTTPS")
            if (
                self.operator_jwks_url.username is not None
                or self.operator_jwks_url.password is not None
            ):
                raise ValueError("OPERATOR_JWKS_URL must not contain user credentials")
            if (
                self.operator_jwks_url.query is not None
                or self.operator_jwks_url.fragment is not None
            ):
                raise ValueError("OPERATOR_JWKS_URL must not contain a query or fragment")
        if self.operator_jwt_issuer is not None and not self.operator_jwt_issuer.strip():
            raise ValueError("OPERATOR_JWT_ISSUER cannot be empty")
        if self.operator_jwt_audience is not None and not self.operator_jwt_audience.strip():
            raise ValueError("OPERATOR_JWT_AUDIENCE cannot be empty")
        return self

    @model_validator(mode="after")
    def validate_local_demo_mode(self) -> "Settings":
        """Constrain the judge demo to a local, synthetic, no-provider profile."""
        if not self.demo_mode:
            if self.demo_operator_token_secret is not None or self.demo_tenant_id is not None:
                raise ValueError(
                    "DEMO_OPERATOR_TOKEN_SECRET and DEMO_TENANT_ID require DEMO_MODE=true"
                )
            return self

        if self.app_env != "local":
            raise ValueError("DEMO_MODE is allowed only with APP_ENV=local")
        if self.llm_enabled:
            raise ValueError("DEMO_MODE must never enable external LLM provider calls")
        if not self.customer_chat_acceptance_enabled:
            raise ValueError("DEMO_MODE requires CUSTOMER_CHAT_ACCEPTANCE_ENABLED=true")
        if self.tms_writes_enabled or not self.tms_dry_run:
            raise ValueError("DEMO_MODE requires TMS_WRITES_ENABLED=false and TMS_DRY_RUN=true")
        if self.enable_eval_endpoints or self.evaluation_global_writes_enabled:
            raise ValueError("DEMO_MODE does not enable evaluation endpoints or evaluation writes")
        if any(
            value is not None
            for value in (
                self.operator_jwks_url,
                self.operator_jwt_issuer,
                self.operator_jwt_audience,
            )
        ):
            raise ValueError("DEMO_MODE uses its isolated local operator issuer, not external OIDC")
        if self.demo_tenant_id is None:
            raise ValueError("DEMO_TENANT_ID is required when DEMO_MODE=true")
        secret = self.demo_operator_token_secret
        if secret is None or len(secret.get_secret_value()) < 32:
            raise ValueError("DEMO_OPERATOR_TOKEN_SECRET must contain at least 32 characters")
        raw_secret = secret.get_secret_value()
        if raw_secret == self.auth_jwt_secret.get_secret_value():
            raise ValueError("DEMO_OPERATOR_TOKEN_SECRET must not reuse AUTH_JWT_SECRET")
        if (
            self.operator_idempotency_hmac_secret is None
            or raw_secret == self.operator_idempotency_hmac_secret.get_secret_value()
        ):
            raise ValueError("DEMO_MODE requires a distinct OPERATOR_IDEMPOTENCY_HMAC_SECRET")
        return self

    @model_validator(mode="after")
    def validate_eval_endpoint_environment(self) -> "Settings":
        """Keep evaluation hooks non-production and fail closed by default."""
        if self.enable_eval_endpoints and self.app_env not in {"local", "test", "staging"}:
            raise ValueError(
                "ENABLE_EVAL_ENDPOINTS is allowed only in local, test, or staging environments"
            )
        if self.enable_eval_endpoints and (self.tms_writes_enabled or not self.tms_dry_run):
            raise ValueError(
                "ENABLE_EVAL_ENDPOINTS requires TMS_WRITES_ENABLED=false and TMS_DRY_RUN=true"
            )
        if self.evaluation_global_writes_enabled:
            raise ValueError(
                "EVALUATION_GLOBAL_WRITES_ENABLED is reserved; evaluation cannot enable live TMS writes"
            )
        return self

    @model_validator(mode="after")
    def validate_customer_chat_acceptance(self) -> "Settings":
        """Keep the persistent customer route explicitly opt-in and non-production."""
        if not self.customer_chat_acceptance_enabled:
            return self
        if self.app_env not in {"local", "test", "staging"}:
            raise ValueError(
                "CUSTOMER_CHAT_ACCEPTANCE_ENABLED is allowed only in non-production environments"
            )
        if self.tms_writes_enabled or not self.tms_dry_run:
            raise ValueError(
                "customer chat acceptance requires TMS_WRITES_ENABLED=false and TMS_DRY_RUN=true"
            )
        if "relayx_app:relayx_app@" in self.database_url:
            raise ValueError(
                "customer chat acceptance requires an explicitly configured application database URL"
            )
        try:
            CustomerOriginPolicy(
                self.customer_chat_allowed_origins,
                app_env=self.app_env,
            )
        except CustomerOriginError:
            raise ValueError(
                "CUSTOMER_CHAT_ALLOWED_ORIGINS must be a non-empty, unique exact-origin allowlist"
            ) from None
        return self

    @property
    def operator_auth_enabled(self) -> bool:
        """Enable only a complete external OIDC verifier or the isolated local demo verifier."""

        return self.demo_mode or all(
            (
                self.operator_jwks_url is not None,
                self.operator_jwt_issuer is not None,
                self.operator_jwt_audience is not None,
            )
        )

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
