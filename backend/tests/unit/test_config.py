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
