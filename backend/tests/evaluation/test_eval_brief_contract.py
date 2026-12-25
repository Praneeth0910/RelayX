"""P1 acceptance contract for synthetic, side-effect-free evaluation hooks."""

import logging
from datetime import date, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from app.api.routes.evaluation import EvaluationTrustedContext
from app.core.config import Settings
from app.domain.conversation import (
    ConversationExtraction,
    ExtractedFields,
    NdrReasonCode,
    SupportedLanguage,
    TextScript,
)
from app.domain.enums import ActionType
from app.integrations.llm.redaction import is_redacted_text
from app.integrations.tms.schemas import TmsNdrPage, TmsNdrRecord
from app.main import create_app
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

_TEST_API_KEY = "synthetic-evaluation-key-never-retained"
_TEST_AWB = "AWB-EVAL-001"
_TEST_PHONE = "+91 9876543210"
_TEST_EMAIL = "customer@example.test"
_TEST_ADDRESS = "12 Green Street, Vijayawada"
_EXPECTED_REASON_CODES = {
    "CUSTOMER_NOT_REACHABLE",
    "FUTURE_DELIVERY_REQUESTED",
    "ADDRESS_ISSUE",
    "CUSTOMER_REFUSED",
    "COD_NOT_READY",
}


class _DummyEngine:
    def dispose(self) -> None:
        return None


class _ReadOnlyTmsReader:
    """A narrow GET-only test double that never retains the supplied credential."""

    def __init__(self, *, api_key: SecretStr, reason_code: str | None) -> None:
        self.received_expected_key = api_key.get_secret_value() == _TEST_API_KEY
        self.reason_code = reason_code
        self.closed = False
        self.read_count = 0

    def get_ndr_page(self, *, status: str, page: int, per_page: int) -> TmsNdrPage:
        assert status == "open"
        assert page == 1
        assert per_page == 500
        self.read_count += 1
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


class _RecordingInterpreter:
    def __init__(self, observed_inputs: list[object]) -> None:
        self.observed_inputs = observed_inputs
        tomorrow = date.today() + timedelta(days=1)
        if tomorrow.weekday() == 6:
            tomorrow += timedelta(days=1)
        self.extraction = ConversationExtraction(
            language=SupportedLanguage.ENGLISH,
            script=TextScript.LATIN,
            intent="REATTEMPT_REQUEST",
            confidence=0.95,
            fields=ExtractedFields(
                reattempt_date=tomorrow,
                reattempt_slot="afternoon",
            ),
        )

    def interpret(
        self,
        *,
        customer_text: object,
        reason_code: NdrReasonCode,
        language_hint: SupportedLanguage | None,
    ) -> ConversationExtraction:
        del reason_code, language_hint
        self.observed_inputs.append(customer_text)
        return self.extraction


class _ForbiddenSideEffectAdapter:
    """Records and fails any attempted proposal, Action, Outbox, writer or send call."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)

        def forbidden(*args, **kwargs):
            del args, kwargs
            self.calls.append(name)
            raise AssertionError(f"evaluation invoked forbidden adapter method: {name}")

        return forbidden


def _settings(*, app_env: str = "test", enabled: bool = True) -> Settings:
    return Settings(
        _env_file=None,
        app_env=app_env,
        auth_jwt_secret=SecretStr(
            "test-only-signing-secret-longer-than-32-characters"
        ),
        enable_eval_endpoints=enabled,
    )


def _build_client(
    monkeypatch,
    *,
    app_env: str = "test",
    reason_code: str | None = "FUTURE_DELIVERY_REQUESTED",
):
    monkeypatch.setattr("app.main.build_engine", lambda _: _DummyEngine())
    application = create_app(_settings(app_env=app_env))
    readers: list[_ReadOnlyTmsReader] = []
    lifecycle: list[str] = []
    observed_inputs: list[object] = []

    def tms_reader_factory(*, base_url: str, api_key: SecretStr) -> _ReadOnlyTmsReader:
        del base_url
        assert api_key.get_secret_value() == _TEST_API_KEY
        reader = _ReadOnlyTmsReader(api_key=api_key, reason_code=reason_code)
        readers.append(reader)
        return reader

    identifiers = {
        "tenant_id": uuid4(),
        "shipment_id": uuid4(),
    }

    def context_resolver(*, awb: str, ndr_record: TmsNdrRecord, conversation_id):
        assert awb == _TEST_AWB
        assert ndr_record.awb == _TEST_AWB
        assert readers and readers[-1].closed
        lifecycle.append("trusted-context")
        return EvaluationTrustedContext(
            tenant_id=identifiers["tenant_id"],
            shipment_id=identifiers["shipment_id"],
            conversation_id=conversation_id,
            allowed_action_types=frozenset(
                {ActionType.REATTEMPT, ActionType.OPT_OUT}
            ),
            tenant_writes_enabled=True,
        )

    application.state.evaluation_tms_client_factory = tms_reader_factory
    application.state.evaluation_context_resolver = context_resolver
    application.state.evaluation_interpreted_texts = observed_inputs
    application.state.evaluation_interpreter_factory = lambda: _RecordingInterpreter(
        observed_inputs
    )

    forbidden = _ForbiddenSideEffectAdapter()
    for adapter_name in (
        "evaluation_action_dispatcher",
        "action_dispatcher",
        "outbox_dispatcher",
        "tms_write_client",
        "tms_writer",
        "customer_message_sender",
        "customer_message_publisher",
        "proposal_persistence",
    ):
        setattr(application.state, adapter_name, forbidden)

    store = application.state.evaluation_sessions
    original_create = store.create

    def checked_create(session) -> None:
        assert readers and readers[-1].closed
        lifecycle.append("session-store")
        original_create(session)

    store.create = checked_create
    return TestClient(application), application, readers, lifecycle, observed_inputs, forbidden


def test_eval_routes_are_off_by_default_even_in_production_like() -> None:
    settings = Settings(
        _env_file=None,
        app_env="production-like",
        auth_jwt_secret=SecretStr(
            "test-only-signing-secret-longer-than-32-characters"
        ),
    )
    assert settings.enable_eval_endpoints is False
    application = create_app(settings)
    assert not any(
        getattr(route, "path", None) == "/api/eval/conversations"
        for route in application.routes
    )


@pytest.mark.parametrize("app_env", ["local", "test", "staging"])
def test_eval_routes_can_be_explicitly_enabled_only_in_approved_environments(
    app_env: str,
) -> None:
    settings = _settings(app_env=app_env, enabled=True)
    application = create_app(settings)
    assert settings.enable_eval_endpoints is True
    assert any(
        getattr(route, "path", None) == "/api/eval/conversations"
        for route in application.routes
    )


def test_eval_enabled_is_rejected_in_production_like() -> None:
    with pytest.raises(ValidationError, match="ENABLE_EVAL_ENDPOINTS"):
        _settings(app_env="production-like", enabled=True)


def test_exact_five_canonical_ndr_reason_codes_have_no_aliases() -> None:
    assert {item.value for item in NdrReasonCode} == _EXPECTED_REASON_CODES
    with pytest.raises(ValueError):
        NdrReasonCode("CUSTOMER_UNREACHABLE")


@pytest.mark.parametrize(
    ("reason_code", "expected_status"),
    [("UNKNOWN_PROVIDER_REASON", 422), (None, 502)],
)
def test_unknown_or_missing_reason_code_fails_closed_before_session_creation(
    monkeypatch,
    reason_code: str | None,
    expected_status: int,
) -> None:
    client, application, readers, _lifecycle, _inputs, _forbidden = _build_client(
        monkeypatch,
        reason_code=reason_code,
    )
    with client:
        response = client.post(
            "/api/eval/conversations",
            json={"awb": _TEST_AWB, "tms_api_key": _TEST_API_KEY},
        )

    assert response.status_code == expected_status
    assert readers and readers[0].closed
    assert application.state.evaluation_sessions._sessions == {}


def test_request_key_is_ephemeral_redaction_precedes_interpreter_and_proposals_never_dispatch(
    monkeypatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    client, application, readers, lifecycle, observed_inputs, forbidden = _build_client(
        monkeypatch
    )
    message_text = (
        f"AWB: {_TEST_AWB}. My phone is {_TEST_PHONE}; "
        f"my email is {_TEST_EMAIL}; my address is {_TEST_ADDRESS}. "
        "Please reattempt delivery tomorrow afternoon."
    )

    with client:
        created = client.post(
            "/api/eval/conversations",
            json={"awb": _TEST_AWB, "tms_api_key": _TEST_API_KEY},
        )
        assert created.status_code == 200, created.text
        assert _TEST_API_KEY not in created.text
        conversation_id = UUID(created.json()["conversation_id"])
        assert readers and readers[0].received_expected_key
        assert readers[0].read_count == 1
        assert readers[0].closed
        assert lifecycle == ["trusted-context", "session-store"]

        proposed = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": message_text},
        )
        assert proposed.status_code == 200, proposed.text
        assert proposed.json()["messages"]

        assert len(observed_inputs) == 1
        redacted = observed_inputs[0]
        assert is_redacted_text(redacted)
        assert redacted.replacements >= 4
        for sensitive_value in (
            _TEST_AWB,
            _TEST_PHONE,
            _TEST_EMAIL,
            _TEST_ADDRESS,
        ):
            assert sensitive_value not in redacted.value

        session = application.state.evaluation_sessions.get(conversation_id)
        assert session is not None
        assert session.pending_extraction is not None
        assert session.pending_reattempt is not None
        assert session.action_completed is False

        confirmation = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": "Yes, please."},
        )
        assert confirmation.status_code == 200, confirmation.text
        confirmation_text = " ".join(
            message["text"] for message in confirmation.json()["messages"]
        ).lower()
        assert "support team" in confirmation_text
        assert "successfully scheduled" not in confirmation_text
        assert session.action_completed is False

    assert forbidden.calls == []
    assert _TEST_API_KEY not in repr(readers[0])
    assert _TEST_API_KEY not in repr(vars(application.state))
    assert _TEST_API_KEY not in repr(application.state.evaluation_sessions._sessions)
    assert _TEST_API_KEY not in repr(application.state.evaluation_interpreted_texts)
    assert _TEST_API_KEY not in repr(observed_inputs)
    assert _TEST_API_KEY not in caplog.text
    for sensitive_value in (_TEST_PHONE, _TEST_EMAIL, _TEST_ADDRESS):
        assert sensitive_value not in caplog.text
        assert sensitive_value not in repr(application.state.evaluation_interpreted_texts)
