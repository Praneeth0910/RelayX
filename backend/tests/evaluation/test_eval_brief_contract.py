"""Evaluation API contract and security tests for the M3 non-production path."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import pytest
from app.api.routes.evaluation import (
    EvaluationSessionStore,
    EvaluationTrustedContext,
)
from app.core.config import Settings
from app.domain.conversation import NdrReasonCode
from app.domain.enums import ActionType
from app.integrations.tms.schemas import TmsNdrPage, TmsNdrRecord
from app.main import create_app
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

_TEST_API_KEY = "synthetic-evaluation-key-never-retained"
_TEST_AWB = "AWB-EVAL-001"
EXPECTED_REASON_CODES = {
    "CUSTOMER_NOT_REACHABLE",
    "FUTURE_DELIVERY_REQUESTED",
    "ADDRESS_ISSUE",
    "CUSTOMER_REFUSED",
    "COD_NOT_READY",
}


@asynccontextmanager
async def _isolated_test_lifespan(_application):
    """Run evaluation route contracts without DB-backed application composition."""
    yield


class _DummyEngine:
    def dispose(self) -> None:
        return None


class _ReadOnlyTmsReader:
    def __init__(self, *, api_key: SecretStr, reason_code: str) -> None:
        self.received_key = bool(api_key.get_secret_value())
        self.reason_code = reason_code
        self.closed = False

    def get_ndr_page(self, *, status: str, page: int, per_page: int) -> TmsNdrPage:
        assert (status, page, per_page) == ("open", 1, 500)
        return TmsNdrPage(
            data=[
                TmsNdrRecord(
                    ndr_id="SYNTHETIC-NDR-1",
                    awb=_TEST_AWB,
                    brand="Synthetic Brand",
                    reason_code=self.reason_code,
                    attempt_no=1,
                )
            ],
            next_page=None,
            page=1,
            per_page=500,
            total=1,
        )

    def close(self) -> None:
        self.closed = True

    def __repr__(self) -> str:
        return f"_ReadOnlyTmsReader(closed={self.closed!r})"


class _NoSideEffectDispatcher:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def record_reattempt_proposal(self, **kwargs):
        self.calls.append("proposal")
        raise AssertionError("contract test must not create a durable proposal")

    def confirm_reattempt_proposal(self, **kwargs):
        self.calls.append("confirm")
        raise AssertionError("contract test must not confirm an Action")

    def record_stop(self, **kwargs):
        self.calls.append("stop")
        raise AssertionError("contract test has no STOP input")


def _settings(*, app_env: str = "test", enabled: bool = True, **overrides) -> Settings:
    return Settings(
        _env_file=None,
        app_env=app_env,
        auth_jwt_secret=SecretStr("test-only-signing-secret-longer-than-32-characters"),
        enable_eval_endpoints=enabled,
        tms_writes_enabled=overrides.get("tms_writes_enabled", False),
        tms_dry_run=overrides.get("tms_dry_run", True),
        evaluation_global_writes_enabled=overrides.get("evaluation_global_writes_enabled", False),
    )


def _client(monkeypatch, *, reason_code: str = "FUTURE_DELIVERY_REQUESTED"):
    application = create_app(_settings())
    application.router.lifespan_context = _isolated_test_lifespan
    application.state.evaluation_sessions = EvaluationSessionStore()
    readers: list[_ReadOnlyTmsReader] = []
    tenant_id, customer_id, brand_id, shipment_id = (uuid4() for _ in range(4))

    def reader_factory(*, base_url: str, api_key: SecretStr):
        del base_url
        reader = _ReadOnlyTmsReader(api_key=api_key, reason_code=reason_code)
        readers.append(reader)
        return reader

    def context_resolver(*, awb: str, ndr_record: TmsNdrRecord, conversation_id):
        assert awb == _TEST_AWB == ndr_record.awb
        assert readers[-1].closed
        return EvaluationTrustedContext(
            tenant_id=tenant_id,
            customer_reference_id=customer_id,
            brand_id=brand_id,
            shipment_id=shipment_id,
            conversation_id=conversation_id,
            allowed_action_types=frozenset({ActionType.REATTEMPT}),
            tenant_writes_enabled=False,
        )

    dispatcher = _NoSideEffectDispatcher()
    application.state.evaluation_tms_client_factory = reader_factory
    application.state.evaluation_context_resolver = context_resolver
    application.state.evaluation_action_dispatcher = dispatcher
    return TestClient(application), application, readers, dispatcher


def test_eval_routes_are_off_by_default_even_in_production_like() -> None:
    settings = _settings(app_env="production-like", enabled=False)
    application = create_app(settings)
    assert settings.enable_eval_endpoints is False
    assert "/api/eval/conversations" not in application.openapi()["paths"]


@pytest.mark.parametrize("app_env", ["local", "test", "staging"])
def test_eval_settings_allow_only_non_production_with_writes_disabled(app_env: str) -> None:
    settings = _settings(app_env=app_env, enabled=True)
    assert settings.enable_eval_endpoints is True
    assert settings.tms_writes_enabled is False
    assert settings.tms_dry_run is True


@pytest.mark.parametrize(
    "overrides",
    [
        {"app_env": "production-like"},
        {"tms_writes_enabled": True},
        {"tms_dry_run": False},
        {"evaluation_global_writes_enabled": True},
    ],
)
def test_eval_settings_reject_production_or_live_write_configuration(overrides) -> None:
    with pytest.raises(ValidationError):
        settings_overrides = dict(overrides)
        app_env = settings_overrides.pop("app_env", "staging")
        _settings(app_env=app_env, enabled=True, **settings_overrides)


def test_exact_five_canonical_ndr_reason_codes_have_no_aliases() -> None:
    assert {item.value for item in NdrReasonCode} == EXPECTED_REASON_CODES
    with pytest.raises(ValueError):
        NdrReasonCode("CUSTOMER_UNREACHABLE")


@pytest.mark.parametrize("reason_code", sorted(EXPECTED_REASON_CODES))
def test_start_accepts_each_canonical_ndr_reason_code(monkeypatch, reason_code: str) -> None:
    client, _application, readers, dispatcher = _client(monkeypatch, reason_code=reason_code)
    with client:
        response = client.post(
            "/api/eval/conversations",
            json={"awb": _TEST_AWB, "tms_api_key": _TEST_API_KEY},
        )
    assert response.status_code == 200, response.text
    assert UUID(response.json()["conversation_id"]).int != 0
    assert readers and readers[0].closed and readers[0].received_key
    assert dispatcher.calls == []


@pytest.mark.parametrize(
    ("reason_code", "expected_status"),
    [("UNKNOWN_PROVIDER_REASON", 422), (None, 422)],
)
def test_unknown_or_missing_reason_code_fails_closed_without_session(
    monkeypatch,
    reason_code: str | None,
    expected_status: int,
) -> None:
    client, application, readers, _dispatcher = _client(
        monkeypatch,
        reason_code=reason_code,  # type: ignore[arg-type]
    )
    with client:
        response = client.post(
            "/api/eval/conversations",
            json={"awb": _TEST_AWB, "tms_api_key": _TEST_API_KEY},
        )
    assert response.status_code == expected_status
    assert readers and readers[0].closed
    assert application.state.evaluation_sessions._sessions == {}


def test_request_key_is_transient_and_never_passes_to_interpreter_or_dispatcher(
    monkeypatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    client, application, readers, dispatcher = _client(monkeypatch)
    canary = "unique-eval-request-api-key-canary"
    with client:
        created = client.post(
            "/api/eval/conversations",
            json={"awb": _TEST_AWB, "tms_api_key": canary},
        )
        assert created.status_code == 200, created.text
        conversation_id = UUID(created.json()["conversation_id"])
        session = application.state.evaluation_sessions.get(conversation_id)
        assert session is not None
        assert canary not in repr(session)
        assert canary not in repr(application.state.evaluation_sessions._sessions)
        assert canary not in repr(vars(application.state))
        assert readers[0].closed
        assert canary not in repr(readers[0])
    assert dispatcher.calls == []
    assert canary not in caplog.text
