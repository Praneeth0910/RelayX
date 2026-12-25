"""Lifespan tests for explicit, fail-closed evaluation provider composition."""
from __future__ import annotations

from unittest.mock import Mock

import app.main as main_module
import pytest
from app.core.config import Settings
from app.db.customer_runtime import CustomerChatKeyProviders
from app.domain.enums import ActionType
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import create_engine
from tests.support.customer_chat_keys import deterministic_customer_chat_key_providers

_TEST_SECRET = "test-only-signing-secret-not-for-production-0001"
_TEST_DATABASE_URL = "postgresql+psycopg://relayx_acceptance:non-placeholder@localhost:5432/relayx"


class _FakeControls:
    pass


def _settings(*, app_env: str = "local", eval_enabled: bool = False) -> Settings:
    return Settings(
        _env_file=None,
        app_env=app_env,
        database_url=_TEST_DATABASE_URL,
        auth_jwt_secret=SecretStr(_TEST_SECRET),
        enable_eval_endpoints=eval_enabled,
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
    return list(application.openapi()["paths"])


def _evaluation_adapters():
    def identity_resolver(*, awb, ndr_record, conversation_id):
        del awb, ndr_record
        raise AssertionError("resolver should not run during lifespan")

    def decryptor(*args):
        raise AssertionError("decryptor must not run during lifespan")

    def awb_resolver(*args):
        raise AssertionError("AWB resolver must not run during lifespan")

    def writer_factory(*args):
        raise AssertionError("writer factory must not run during lifespan")

    def controls_resolver(*args):
        raise AssertionError("controls resolver must not run during lifespan")

    return {
        "evaluation_context_resolver": identity_resolver,
        "evaluation_payload_decryptor": decryptor,
        "evaluation_awb_resolver": awb_resolver,
        "evaluation_writer_factory": writer_factory,
        "evaluation_controls_resolver": controls_resolver,
    }


def test_persistent_customer_router_is_not_mounted_by_default(monkeypatch) -> None:
    _postgres_engine(monkeypatch)
    application = main_module.create_app(_settings())
    assert not hasattr(application.state, "engine")

    with TestClient(application):
        paths = _route_paths(application)
        assert "/api/v1/customer/session/csrf/rotate" not in paths
        assert "/api/v1/customer/conversation/messages" not in paths
        assert "/api/eval/conversations" not in paths


def test_test_fixture_router_is_present_only_in_test_mode_without_acceptance(monkeypatch) -> None:
    _postgres_engine(monkeypatch)
    application = main_module.create_app(_settings(app_env="test"))

    with TestClient(application):
        paths = _route_paths(application)
        assert paths.count("/api/v1/customer/session/exchange") == 1
        assert "/api/v1/customer/session/csrf/rotate" not in paths


def test_eval_routes_are_mounted_only_after_explicit_provider_composition(monkeypatch) -> None:
    _engine, dispose = _postgres_engine(monkeypatch)
    application = main_module.create_app(
        _settings(app_env="test", eval_enabled=True),
        customer_chat_keys=deterministic_customer_chat_key_providers(),
        **_evaluation_adapters(),
        evaluation_executor_factory=lambda: (lambda _lease: None),
    )

    with TestClient(application):
        paths = _route_paths(application)
        assert "/api/eval/conversations" in paths
        assert application.state.evaluation_context_resolver is not None
        assert application.state.evaluation_action_dispatcher is not None
        assert application.state.evaluation_persistence is not None
        assert isinstance(application.state.evaluation_sessions, object)
        assert not hasattr(application.state, "evaluation_tms_writer_factory")

    assert dispose.call_count == 1


def test_eval_startup_fails_closed_without_customer_key_providers(monkeypatch) -> None:
    _engine, dispose = _postgres_engine(monkeypatch)
    application = main_module.create_app(
        _settings(app_env="test", eval_enabled=True),
        **_evaluation_adapters(),
        evaluation_executor_factory=lambda: (lambda _lease: None),
    )

    with pytest.raises(RuntimeError, match="persistence runtime could not be initialized safely"):
        with TestClient(application):
            pytest.fail("evaluation runtime unexpectedly started without purpose keys")

    assert dispose.call_count == 1
    assert not hasattr(application.state, "evaluation_action_dispatcher")


def test_eval_startup_fails_closed_without_trusted_adapters(monkeypatch) -> None:
    _engine, dispose = _postgres_engine(monkeypatch)
    application = main_module.create_app(
        _settings(app_env="test", eval_enabled=True),
        customer_chat_keys=deterministic_customer_chat_key_providers(),
    )

    with pytest.raises(RuntimeError, match="Trusted evaluation provider adapters are incomplete"):
        with TestClient(application):
            pytest.fail("evaluation runtime unexpectedly started without trusted adapters")

    assert dispose.call_count == 1
    assert not hasattr(application.state, "evaluation_action_dispatcher")


def test_fake_executor_is_rejected_outside_test_mode(monkeypatch) -> None:
    _postgres_engine(monkeypatch)
    application = main_module.create_app(
        _settings(app_env="staging", eval_enabled=True),
        customer_chat_keys=deterministic_customer_chat_key_providers(),
        **_evaluation_adapters(),
        evaluation_executor_factory=lambda: (lambda _lease: None),
    )
    with pytest.raises(RuntimeError, match="fake executor is allowed only in test mode"):
        with TestClient(application):
            pytest.fail("fake executor unexpectedly started outside test mode")


@pytest.mark.parametrize(
    "overrides",
    [
        {"app_env": "production-like"},
        {"tms_writes_enabled": True},
        {"tms_dry_run": False},
        {"evaluation_global_writes_enabled": True},
    ],
)
def test_eval_setting_rejects_production_or_live_write_configuration(overrides) -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env=overrides.get("app_env", "staging"),
            auth_jwt_secret=SecretStr(_TEST_SECRET),
            enable_eval_endpoints=True,
            tms_writes_enabled=overrides.get("tms_writes_enabled", False),
            tms_dry_run=overrides.get("tms_dry_run", True),
            evaluation_global_writes_enabled=overrides.get("evaluation_global_writes_enabled", False),
        )
