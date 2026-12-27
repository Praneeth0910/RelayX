import pytest
from app.core.config import Settings
from pydantic import SecretStr, ValidationError


def test_settings_validate_and_normalize_log_level() -> None:
    settings = Settings(
        _env_file=None,
        auth_jwt_secret=SecretStr("a-test-secret-that-is-longer-than-32-characters"),
        log_level="debug",
        timezone="Asia/Kolkata",
    )

    assert settings.log_level == "DEBUG"
    assert settings.tms_rpm_limit == 24
    assert settings.tms_writes_enabled is False
    assert settings.tms_dry_run is True
    assert settings.enable_eval_endpoints is False


def test_settings_reject_short_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="at least 32 characters"):
        Settings(_env_file=None, auth_jwt_secret=SecretStr("short"))


def test_settings_reject_unknown_timezone() -> None:
    with pytest.raises(ValidationError, match="Unknown timezone"):
        Settings(
            _env_file=None,
            auth_jwt_secret=SecretStr("a-test-secret-that-is-longer-than-32-characters"),
            timezone="Mars/Olympus",
        )


def test_settings_enforce_tms_rate_limit_ceiling() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            auth_jwt_secret=SecretStr("a-test-secret-that-is-longer-than-32-characters"),
            tms_rpm_limit=31,
        )


def test_customer_chat_acceptance_is_disabled_by_default() -> None:
    settings = Settings(
        _env_file=None,
        app_env="local",
        auth_jwt_secret=SecretStr("a-test-secret-that-is-longer-than-32-characters"),
    )

    assert settings.customer_chat_acceptance_enabled is False


def test_customer_chat_acceptance_rejects_production_like_environment() -> None:
    with pytest.raises(ValidationError, match="only in non-production"):
        Settings(
            _env_file=None,
            app_env="production-like",
            customer_chat_acceptance_enabled=True,
            auth_jwt_secret=SecretStr("a-test-secret-that-is-longer-than-32-characters"),
            database_url="postgresql+psycopg://relayx:relayx@db/relayx",
        )


@pytest.mark.parametrize(
    ("tms_writes_enabled", "tms_dry_run"),
    [(True, True), (False, False)],
)
def test_customer_chat_acceptance_requires_tms_writes_disabled_and_dry_run(
    tms_writes_enabled: bool,
    tms_dry_run: bool,
) -> None:
    with pytest.raises(ValidationError, match="TMS_WRITES_ENABLED=false"):
        Settings(
            _env_file=None,
            app_env="local",
            customer_chat_acceptance_enabled=True,
            tms_writes_enabled=tms_writes_enabled,
            tms_dry_run=tms_dry_run,
            auth_jwt_secret=SecretStr("a-test-secret-that-is-longer-than-32-characters"),
            database_url="postgresql+psycopg://relayx:relayx@db/relayx",
        )


def test_customer_chat_acceptance_rejects_placeholder_database_credentials() -> None:
    with pytest.raises(ValidationError, match="explicitly configured"):
        Settings(
            _env_file=None,
            app_env="local",
            customer_chat_acceptance_enabled=True,
            auth_jwt_secret=SecretStr("a-test-secret-that-is-longer-than-32-characters"),
            database_url="postgresql+psycopg://relayx_app:relayx_app@localhost/relayx",
        )


def test_customer_chat_acceptance_requires_nonempty_exact_origin_allowlist() -> None:
    with pytest.raises(ValidationError, match="CUSTOMER_CHAT_ALLOWED_ORIGINS"):
        Settings(
            _env_file=None,
            app_env="local",
            customer_chat_acceptance_enabled=True,
            auth_jwt_secret=SecretStr("a-test-secret-that-is-longer-than-32-characters"),
            database_url="postgresql+psycopg://relayx:relayx@db/relayx",
        )


def test_customer_chat_acceptance_accepts_valid_https_origin_allowlist() -> None:
    settings = Settings(
        _env_file=None,
        app_env="staging",
        customer_chat_acceptance_enabled=True,
        customer_chat_allowed_origins=["https://chat.example.test"],
        auth_jwt_secret=SecretStr("a-test-secret-that-is-longer-than-32-characters"),
        database_url="postgresql+psycopg://relayx:relayx@db/relayx",
    )

    assert settings.customer_chat_allowed_origins == ["https://chat.example.test"]


def test_customer_chat_acceptance_rejects_duplicate_normalized_origins() -> None:
    with pytest.raises(ValidationError, match="CUSTOMER_CHAT_ALLOWED_ORIGINS"):
        Settings(
            _env_file=None,
            app_env="staging",
            customer_chat_acceptance_enabled=True,
            customer_chat_allowed_origins=[
                "https://chat.example.test",
                "HTTPS://CHAT.EXAMPLE.TEST:443",
            ],
            auth_jwt_secret=SecretStr("a-test-secret-that-is-longer-than-32-characters"),
            database_url="postgresql+psycopg://relayx:relayx@db/relayx",
        )


def test_customer_chat_acceptance_rejects_http_origin_in_staging() -> None:
    with pytest.raises(ValidationError, match="CUSTOMER_CHAT_ALLOWED_ORIGINS"):
        Settings(
            _env_file=None,
            app_env="staging",
            customer_chat_acceptance_enabled=True,
            customer_chat_allowed_origins=["http://localhost:8000"],
            auth_jwt_secret=SecretStr("a-test-secret-that-is-longer-than-32-characters"),
            database_url="postgresql+psycopg://relayx:relayx@db/relayx",
        )


@pytest.mark.parametrize("app_env", ["local", "test", "staging"])
def test_eval_endpoints_are_allowed_only_in_nonproduction_environments(
    app_env: str,
) -> None:
    settings = Settings(
        _env_file=None,
        app_env=app_env,
        enable_eval_endpoints=True,
        auth_jwt_secret=SecretStr("a-test-secret-that-is-longer-than-32-characters"),
    )

    assert settings.enable_eval_endpoints is True


def test_eval_endpoints_reject_production_like_environment() -> None:
    with pytest.raises(
        ValidationError,
        match="ENABLE_EVAL_ENDPOINTS is allowed only in local, test, or staging environments",
    ):
        Settings(
            _env_file=None,
            app_env="production-like",
            enable_eval_endpoints=True,
            auth_jwt_secret=SecretStr("a-test-secret-that-is-longer-than-32-characters"),
        )


def test_eval_endpoints_remain_disabled_in_production_like_environment() -> None:
    settings = Settings(
        _env_file=None,
        app_env="production-like",
        enable_eval_endpoints=False,
        auth_jwt_secret=SecretStr("a-test-secret-that-is-longer-than-32-characters"),
    )

    assert settings.enable_eval_endpoints is False


def test_external_llm_is_disabled_by_default() -> None:
    settings = Settings(
        _env_file=None,
        auth_jwt_secret=SecretStr("a-test-secret-that-is-longer-than-32-characters"),
    )

    assert settings.llm_enabled is False
    assert settings.llm_addr01_accepted is False
    assert settings.llm_provider_privacy_approved is False


@pytest.mark.parametrize(
    ("llm_addr01_accepted", "llm_provider_privacy_approved", "message"),
    [
        (False, True, "LLM_ADDR01_ACCEPTED"),
        (True, False, "LLM_PROVIDER_PRIVACY_APPROVED"),
    ],
)
def test_external_llm_requires_both_privacy_acceptance_gates(
    llm_addr01_accepted: bool,
    llm_provider_privacy_approved: bool,
    message: str,
) -> None:
    with pytest.raises(ValidationError, match=message):
        Settings(
            _env_file=None,
            app_env="staging",
            llm_enabled=True,
            llm_addr01_accepted=llm_addr01_accepted,
            llm_provider_privacy_approved=llm_provider_privacy_approved,
            llm_provider="groq",
            groq_api_key=SecretStr("synthetic-test-provider-key"),
            auth_jwt_secret=SecretStr("a-test-secret-that-is-longer-than-32-characters"),
        )


def test_external_llm_accepts_explicit_staging_gates_and_provider() -> None:
    settings = Settings(
        _env_file=None,
        app_env="staging",
        llm_enabled=True,
        llm_addr01_accepted=True,
        llm_provider_privacy_approved=True,
        llm_provider="groq",
        groq_api_key=SecretStr("synthetic-test-provider-key"),
        auth_jwt_secret=SecretStr("a-test-secret-that-is-longer-than-32-characters"),
    )

    assert settings.llm_enabled is True
    assert settings.llm_provider == "groq"


def test_external_llm_is_rejected_outside_staging() -> None:
    with pytest.raises(ValidationError, match="only in an explicitly approved staging"):
        Settings(
            _env_file=None,
            app_env="local",
            llm_enabled=True,
            llm_addr01_accepted=True,
            llm_provider_privacy_approved=True,
            llm_provider="gemini",
            gemini_api_key=SecretStr("synthetic-test-provider-key"),
            auth_jwt_secret=SecretStr("a-test-secret-that-is-longer-than-32-characters"),
        )
