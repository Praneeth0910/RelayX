"""Lifespan and route-composition tests for explicit customer-chat acceptance."""

import base64
from unittest.mock import Mock

import app.main as main_module
import pytest
from app.core.config import Settings
from app.db.customer_runtime import CustomerChatKeyProviders
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import create_engine
from tests.support.customer_chat_keys import deterministic_customer_chat_key_providers

_TEST_SECRET = "test-only-signing-secret-not-for-production-0001"
_TEST_DATABASE_URL = "postgresql+psycopg://relayx_acceptance:non-placeholder@localhost:5432/relayx"


def _settings(*, app_env: str = "local", acceptance_enabled: bool = False) -> Settings:
    return Settings(
        _env_file=None,
        app_env=app_env,
        customer_chat_acceptance_enabled=acceptance_enabled,
        customer_chat_allowed_origins=["https://chat.example.test"] if acceptance_enabled else [],
        database_url=_TEST_DATABASE_URL,
        auth_jwt_secret=SecretStr(_TEST_SECRET),
        tms_writes_enabled=False,
        tms_dry_run=True,
    )


def _postgres_engine(monkeypatch):
    engine = create_engine(_TEST_DATABASE_URL)
    dispose = Mock(wraps=engine.dispose)
    monkeypatch.setattr(engine, "dispose", dispose)
    monkeypatch.setattr(main_module, "build_engine", lambda _url: engine)
    return engine, dispose


def _route_paths(application) -> list[str]:
    # FastAPI may retain included routers as lazy route containers. OpenAPI
    # materializes the effective route table consistently for composition tests.
    return list(application.openapi()["paths"])


def test_persistent_customer_router_is_not_mounted_by_default(monkeypatch) -> None:
    _postgres_engine(monkeypatch)
    application = main_module.create_app(_settings())
    assert not hasattr(application.state, "engine")

    with TestClient(application):
        paths = _route_paths(application)
        assert "/api/v1/customer/session/csrf/rotate" not in paths
        assert "/api/v1/customer/conversation/messages" not in paths


def test_test_fixture_router_is_present_only_in_test_mode_without_acceptance(monkeypatch) -> None:
    _postgres_engine(monkeypatch)
    application = main_module.create_app(_settings(app_env="test"))

    with TestClient(application):
        paths = _route_paths(application)
        assert paths.count("/api/v1/customer/session/exchange") == 1
        assert "/api/v1/customer/session/csrf/rotate" not in paths


def test_persistent_router_is_mounted_with_explicit_acceptance_dependencies(monkeypatch) -> None:
    _engine, dispose = _postgres_engine(monkeypatch)
    application = main_module.create_app(
        _settings(app_env="staging", acceptance_enabled=True),
        customer_chat_keys=deterministic_customer_chat_key_providers(),
    )

    with TestClient(application):
        paths = _route_paths(application)
        assert paths.count("/api/v1/customer/session/exchange") == 1
        assert "/api/v1/customer/session/csrf/rotate" in paths
        assert "/api/v1/customer/conversation/messages" in paths
        assert application.state.customer_session_provider is not None
        assert (
            application.state.customer_chat_persistence
            is application.state.customer_chat_runtime.persistence
        )
        assert (
            application.state.customer_chat_service
            is application.state.customer_chat_runtime.chat_service
        )
        assert application.state.customer_origin_policy is not None
        assert application.state.customer_chat_worker_session_factory is not None
        assert not hasattr(application.state, "customer_chat_store")

    assert dispose.call_count == 1


def test_persistent_router_replaces_not_duplicates_test_fixture_router(monkeypatch) -> None:
    _postgres_engine(monkeypatch)
    application = main_module.create_app(
        _settings(app_env="test", acceptance_enabled=True),
        customer_chat_keys=deterministic_customer_chat_key_providers(),
    )

    with TestClient(application):
        paths = _route_paths(application)
        assert paths.count("/api/v1/customer/session/exchange") == 1
        assert "/api/v1/customer/session/csrf/rotate" in paths
        assert not hasattr(application.state, "customer_chat_store")


def test_missing_acceptance_keys_fail_startup_and_dispose_engine_once(monkeypatch) -> None:
    _engine, dispose = _postgres_engine(monkeypatch)
    application = main_module.create_app(_settings(acceptance_enabled=True))

    with pytest.raises(RuntimeError, match="could not be initialized safely"):
        with TestClient(application):
            pytest.fail("acceptance startup unexpectedly succeeded")

    assert dispose.call_count == 1
    assert not hasattr(application.state, "engine")
    assert not hasattr(application.state, "customer_session_provider")
    assert not hasattr(application.state, "customer_chat_persistence")
    assert not hasattr(application.state, "customer_chat_service")
    assert not hasattr(application.state, "customer_origin_policy")


def test_invalid_acceptance_keys_fail_startup_and_dispose_engine_once(monkeypatch) -> None:
    _engine, dispose = _postgres_engine(monkeypatch)
    keys = deterministic_customer_chat_key_providers()
    invalid_keys = CustomerChatKeyProviders(
        csrf_key_resolver=keys.csrf_key_resolver,
        message_hmac_key_resolver=keys.message_hmac_key_resolver,
        opt_out_hmac_key_resolver=keys.opt_out_hmac_key_resolver,
        opt_out_payload_encryptor=None,  # type: ignore[arg-type]
        proposal_hmac_key_resolver=keys.proposal_hmac_key_resolver,
        proposal_payload_encryptor=keys.proposal_payload_encryptor,
    )
    application = main_module.create_app(
        _settings(acceptance_enabled=True),
        customer_chat_keys=invalid_keys,
    )

    with pytest.raises(RuntimeError, match="could not be initialized safely"):
        with TestClient(application):
            pytest.fail("acceptance startup unexpectedly succeeded")

    assert dispose.call_count == 1
    assert not hasattr(application.state, "engine")
    assert not hasattr(application.state, "customer_chat_runtime")
    assert not hasattr(application.state, "customer_chat_persistence")
    assert not hasattr(application.state, "customer_origin_policy")


@pytest.mark.parametrize(
    "overrides",
    [
        {"app_env": "production-like"},
        {"tms_writes_enabled": True},
        {"tms_dry_run": False},
    ],
)
def test_acceptance_settings_reject_unsafe_environment_and_tms_controls(overrides) -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env=overrides.get("app_env", "staging"),
            customer_chat_acceptance_enabled=True,
            database_url=_TEST_DATABASE_URL,
            auth_jwt_secret=SecretStr(_TEST_SECRET),
            tms_writes_enabled=overrides.get("tms_writes_enabled", False),
            tms_dry_run=overrides.get("tms_dry_run", True),
        )


def test_persistent_router_loads_all_six_purpose_keys_from_environment(monkeypatch) -> None:
    """The live composition path is opt-in and fails closed without explicit key material."""
    _engine, dispose = _postgres_engine(monkeypatch)
    environment = {
        "RELAYX_CUSTOMER_CSRF_KEY": "csrf-purpose-" + "1" * 32,
        "RELAYX_CUSTOMER_MESSAGE_HMAC_KEY": "message-purpose-" + "2" * 32,
        "RELAYX_CUSTOMER_OPT_OUT_HMAC_KEY": "optout-purpose-" + "3" * 32,
        "RELAYX_CUSTOMER_PROPOSAL_HMAC_KEY": "proposal-purpose-" + "4" * 32,
        "RELAYX_CUSTOMER_OPT_OUT_ENCRYPTION_KEY": base64.urlsafe_b64encode(
            b"A" * 32
        ).decode("ascii").rstrip("="),
        "RELAYX_CUSTOMER_PROPOSAL_ENCRYPTION_KEY": base64.urlsafe_b64encode(
            b"B" * 32
        ).decode("ascii").rstrip("="),
    }
    for name, value in environment.items():
        monkeypatch.setenv(name, value)

    application = main_module.create_app(_settings(app_env="staging", acceptance_enabled=True))
    with TestClient(application):
        assert "/api/v1/customer/session/csrf/rotate" in _route_paths(application)
        assert application.state.customer_chat_runtime is not None
        assert application.state.customer_session_provider is not None
        assert application.state.customer_chat_worker_session_factory is not None

    assert dispose.call_count == 1


def test_invalid_environment_key_material_fails_startup_without_secret_disclosure(
    monkeypatch,
) -> None:
    _engine, dispose = _postgres_engine(monkeypatch)
    secret_canary = "secret-canary-value-that-must-not-appear"
    monkeypatch.setenv("RELAYX_CUSTOMER_CSRF_KEY", secret_canary)
    application = main_module.create_app(_settings(acceptance_enabled=True))

    with pytest.raises(RuntimeError, match="could not be initialized safely") as error:
        with TestClient(application):
            pytest.fail("acceptance startup unexpectedly succeeded")

    assert secret_canary not in str(error.value)
    assert dispose.call_count == 1
    assert not hasattr(application.state, "customer_chat_runtime")
