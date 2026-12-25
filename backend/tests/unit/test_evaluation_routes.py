"""Exact competition contract tests for the isolated evaluation hooks."""

from datetime import date, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from pydantic import SecretStr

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


class _DummyEngine:
    def dispose(self) -> None:
        return None


class _FakeTmsReader:
    def __init__(self, *, api_key: SecretStr, awb: str) -> None:
        self.key_was_supplied = bool(api_key.get_secret_value())
        self._awb = awb
        self.closed = False

    def get_ndr_page(self, *, status: str, page: int, per_page: int) -> TmsNdrPage:
        assert status == "open"
        assert page == 1
        assert per_page == 500
        return TmsNdrPage(
            data=[
                TmsNdrRecord(
                    ndr_id="SYNTHETIC-NDR-1",
                    awb=self._awb,
                    brand="Synthetic Brand",
                    reason_code="FUTURE_DELIVERY_REQUESTED",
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


class _FakeInterpreter:
    def __init__(
        self,
        extraction: ConversationExtraction,
        observed_texts: list[str],
    ) -> None:
        self._extraction = extraction
        self._observed_texts = observed_texts

    def interpret(
        self,
        *,
        customer_text: str,
        reason_code: NdrReasonCode,
        language_hint: SupportedLanguage | None,
    ) -> ConversationExtraction | None:
        self._observed_texts.append(customer_text)
        del reason_code, language_hint
        return self._extraction


class _FakeEvaluationActionDispatcher:
    """Test-only proposal boundary; evaluation chat cannot dispatch Actions."""

    def __init__(self) -> None:
        self.proposal_persisted = 0
        self.dispatch_attempts = 0

    def record_reattempt_proposal(
        self,
        *,
        trusted_context: EvaluationTrustedContext,
    ) -> None:
        assert ActionType.REATTEMPT in trusted_context.allowed_action_types
        self.proposal_persisted += 1

    def dispatch_reattempt(self, **kwargs):
        del kwargs
        self.dispatch_attempts += 1
        raise AssertionError("evaluation routes must never dispatch TMS writes")


def _settings(*, enabled: bool) -> Settings:
    return Settings(
        _env_file=None,
        auth_jwt_secret=SecretStr("test-only-signing-secret-longer-than-32-characters"),
        enable_eval_endpoints=enabled,
    )


def _client(monkeypatch, *, enabled: bool = True):
    monkeypatch.setattr("app.main.build_engine", lambda _: _DummyEngine())
    application = create_app(_settings(enabled=enabled))
    reader_clients: list[_FakeTmsReader] = []

    def tms_reader_factory(*, base_url: str, api_key: SecretStr):
        del base_url
        reader = _FakeTmsReader(api_key=api_key, awb="AWB-EVAL-001")
        reader_clients.append(reader)
        return reader

    app_ids = {
        "tenant_id": uuid4(),
        "shipment_id": uuid4(),
        "conversation_id": uuid4(),
    }

    def context_resolver(*, awb: str, ndr_record: TmsNdrRecord, conversation_id):
        assert awb == "AWB-EVAL-001"
        assert ndr_record.awb == awb
        return EvaluationTrustedContext(
            tenant_id=app_ids["tenant_id"],
            shipment_id=app_ids["shipment_id"],
            conversation_id=conversation_id,
            allowed_action_types=frozenset({ActionType.REATTEMPT, ActionType.OPT_OUT}),
            tenant_writes_enabled=True,
        )

    next_day = date.today() + timedelta(days=1)
    if next_day.weekday() == 6:
        next_day += timedelta(days=1)
    extraction = ConversationExtraction(
        language=SupportedLanguage.ENGLISH,
        script=TextScript.LATIN,
        intent="REATTEMPT_REQUEST",
        confidence=0.95,
        fields=ExtractedFields(reattempt_date=next_day, reattempt_slot="afternoon"),
    )
    dispatcher = _FakeEvaluationActionDispatcher()
    application.state.evaluation_interpreted_texts = []
    application.state.evaluation_tms_client_factory = tms_reader_factory
    application.state.evaluation_context_resolver = context_resolver
    application.state.evaluation_interpreter_factory = lambda: _FakeInterpreter(
        extraction,
        application.state.evaluation_interpreted_texts,
    )
    application.state.evaluation_action_dispatcher = dispatcher
    return TestClient(application), application, dispatcher, reader_clients


def test_evaluation_routes_are_not_mounted_by_default(monkeypatch) -> None:
    with _client(monkeypatch, enabled=False)[0] as client:
        response = client.post(
            "/api/eval/conversations",
            json={"awb": "AWB-EVAL-001", "tms_api_key": "test-secret"},
        )
    assert response.status_code == 404


def test_exact_start_and_message_contract_never_dispatches_after_chat_confirmation(
    monkeypatch,
) -> None:
    api_key = "synthetic-tms-key-never-echo"
    client, application, dispatcher, readers = _client(monkeypatch)
    with client:
        created = client.post(
            "/api/eval/conversations",
            json={"awb": "AWB-EVAL-001", "tms_api_key": api_key},
        )
        assert created.status_code == 200, created.text
        start_payload = created.json()
        assert set(start_payload) == {"conversation_id", "messages"}
        assert isinstance(start_payload["conversation_id"], str)
        assert start_payload["messages"] and isinstance(start_payload["messages"][0]["text"], str)
        assert api_key not in created.text
        assert readers[0].closed is True
        assert readers[0].key_was_supplied is True
        assert api_key not in repr(readers[0])

        conversation_id = start_payload["conversation_id"]
        proposal = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": "AWB-EVAL-001: Please reattempt delivery tomorrow afternoon."},
        )
        assert proposal.status_code == 200, proposal.text
        assert set(proposal.json()) == {"messages"}
        assert proposal.json()["messages"]
        assert dispatcher.proposal_persisted == 0
        assert len(application.state.evaluation_interpreted_texts) == 1
        redacted_input = application.state.evaluation_interpreted_texts[0]
        assert is_redacted_text(redacted_input)
        assert "AWB-EVAL-001" not in redacted_input.value
        assert redacted_input.replacements >= 1

        confirmation = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": "Yes, please."},
        )
        assert confirmation.status_code == 200, confirmation.text
        assert set(confirmation.json()) == {"messages"}
        assert confirmation.json()["messages"]
        assert dispatcher.dispatch_attempts == 0
        assert "support team" in confirmation.json()["messages"][0]["text"].lower()

        replay = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": "Yes, please."},
        )
        assert replay.status_code == 200, replay.text
        assert replay.json() == confirmation.json()
        assert dispatcher.dispatch_attempts == 0

        saved = application.state.evaluation_sessions.get(uuid4())
        assert saved is None
        session = application.state.evaluation_sessions.get(UUID(conversation_id))
        assert session is not None
        assert api_key not in repr(session)
        assert not hasattr(session, "tms_api_key")
        assert api_key not in repr(application.state.evaluation_sessions._sessions)


def test_evaluation_proposal_is_ephemeral_even_if_durable_adapter_would_fail(
    monkeypatch,
) -> None:
    client, application, dispatcher, _readers = _client(monkeypatch)
    with client:

        def fail_proposal_persistence(*, trusted_context) -> None:
            raise AssertionError("evaluation must not invoke durable proposal persistence")

        dispatcher.record_reattempt_proposal = fail_proposal_persistence
        created = client.post(
            "/api/eval/conversations",
            json={"awb": "AWB-EVAL-001", "tms_api_key": "synthetic-key"},
        )
        assert created.status_code == 200, created.text
        conversation_id = created.json()["conversation_id"]
        response = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": "Please reattempt delivery tomorrow afternoon."},
        )
        assert response.status_code == 200, response.text
        assert response.json()["messages"]
        session = application.state.evaluation_sessions.get(UUID(conversation_id))
        assert session is not None
        assert session.pending_extraction is not None
        assert session.pending_reattempt is not None
        assert dispatcher.proposal_persisted == 0
        assert dispatcher.dispatch_attempts == 0

        confirmation = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": "Yes, please."},
        )
        assert confirmation.status_code == 200, confirmation.text
        assert "support team" in confirmation.json()["messages"][0]["text"].lower()
        assert dispatcher.proposal_persisted == 0
        assert dispatcher.dispatch_attempts == 0


def test_stop_is_silent_and_suppresses_every_following_turn(monkeypatch) -> None:
    client, _application, dispatcher, _readers = _client(monkeypatch)
    with client:
        created = client.post(
            "/api/eval/conversations",
            json={"awb": "AWB-EVAL-001", "tms_api_key": "synthetic-tms-key"},
        )
        conversation_id = created.json()["conversation_id"]

        stopped = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": "STOP"},
        )
        after_stop = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": "Yes, please."},
        )

    assert stopped.status_code == 200, stopped.text
    assert stopped.json() == {"messages": []}
    assert after_stop.status_code == 200, after_stop.text
    assert after_stop.json() == {"messages": []}
    assert dispatcher.dispatch_attempts == 0


def test_start_rejects_missing_open_ndr_without_echoing_credentials(monkeypatch) -> None:
    class MissingNdrReader(_FakeTmsReader):
        def get_ndr_page(self, *, status: str, page: int, per_page: int) -> TmsNdrPage:
            return TmsNdrPage(
                data=[],
                next_page=None,
                page=1,
                per_page=500,
                total=0,
            )

    client, application, _dispatcher, _readers = _client(monkeypatch)
    with client:
        application.state.evaluation_tms_client_factory = lambda *, base_url, api_key: (
            MissingNdrReader(api_key=api_key, awb="AWB-EVAL-001")
        )
        api_key = "never-echo-this-test-key"
        response = client.post(
            "/api/eval/conversations",
            json={"awb": "AWB-EVAL-001", "tms_api_key": api_key},
        )

    assert response.status_code == 404
    assert api_key not in response.text
