"""Route-level contract for the trusted, non-production evaluation workflow."""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from app.api.routes.evaluation import (
    EvaluationSessionStore,
    EvaluationTrustedContext,
    _extract_reattempt_slot,
)
from app.core.config import Settings
from app.db.evaluation_persistence import TrustedEvaluationIdentity
from app.domain.enums import ActionType, ConversationStatus
from app.integrations.tms.schemas import TmsNdrPage, TmsNdrRecord
from app.main import create_app
from app.services.actions.evaluation_dispatcher import EvaluationSimulationReceipt
from fastapi.testclient import TestClient
from pydantic import SecretStr


@asynccontextmanager
async def _isolated_test_lifespan(_application):
    """Keep route unit tests isolated from PostgreSQL startup composition."""
    yield


class _DummyEngine:
    def dispose(self) -> None:
        return None


class _FakeTmsReader:
    """Read-only start lookup. It never retains or reprs the supplied key."""

    def __init__(self, *, api_key: SecretStr, awb: str, reason_code: str) -> None:
        self.received_key = bool(api_key.get_secret_value())
        self.awb = awb
        self.reason_code = reason_code
        self.closed = False

    def get_ndr_page(self, *, status: str, page: int, per_page: int) -> TmsNdrPage:
        assert status == "open"
        assert page == 1
        assert per_page == 500
        return TmsNdrPage(
            data=[
                TmsNdrRecord(
                    ndr_id="SYNTHETIC-NDR-1",
                    awb=self.awb,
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
        return f"_FakeTmsReader(awb={self.awb!r}, closed={self.closed!r})"


class _DurableFakeDispatcher:
    """Route adapter test double for read-only simulation, never provider acceptance."""

    def __init__(self) -> None:
        self.proposals: list[dict[str, object]] = []
        self.simulations: list[dict[str, object]] = []
        self.stops: list[dict[str, object]] = []
        self.calls: list[str] = []
        self.proposal_id: UUID | None = None

    def record_reattempt_proposal(self, **kwargs):
        return self.record_proposal(action_type=ActionType.REATTEMPT, **kwargs)

    def record_proposal(self, *, action_type: ActionType, **kwargs):
        self.calls.append("proposal")
        assert isinstance(kwargs["trusted_context"], TrustedEvaluationIdentity)
        assert kwargs["trusted_context"].conversation_id.int != 0
        saved = {"action_type": action_type, **kwargs}
        self.proposals.append(saved)
        self.proposal_id = kwargs["proposal_id"]
        return SimpleNamespace(
            proposal_id=kwargs["proposal_id"],
            status="PENDING",
            replayed=False,
        )

    def simulate_pending_confirmation(self, **kwargs):
        self.calls.append("simulate")
        assert isinstance(kwargs["trusted_context"], TrustedEvaluationIdentity)
        self.simulations.append(kwargs)
        return EvaluationSimulationReceipt(
            proposal_id=kwargs["proposal_id"],
            action_type=kwargs["action_type"],
        )

    def record_stop(self, **kwargs):
        self.calls.append("stop")
        assert isinstance(kwargs["trusted_context"], TrustedEvaluationIdentity)
        self.stops.append(kwargs)
        return SimpleNamespace(suppressed=True, replayed=False)


def _settings(*, enabled: bool = True) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        auth_jwt_secret=SecretStr("test-only-signing-secret-longer-than-32-characters"),
        enable_eval_endpoints=enabled,
        tms_writes_enabled=False,
        tms_dry_run=True,
    )


def _build_client(
    monkeypatch,
    *,
    reason_code: str = "FUTURE_DELIVERY_REQUESTED",
    allowed_action_types: frozenset[ActionType] = frozenset(
        {ActionType.REATTEMPT, ActionType.ADDRESS_CORRECTION}
    ),
):
    monkeypatch.setattr("app.main.build_engine", lambda _url: _DummyEngine())
    app = create_app(_settings())
    app.router.lifespan_context = _isolated_test_lifespan
    app.state.evaluation_sessions = EvaluationSessionStore()
    readers: list[_FakeTmsReader] = []
    interpreter_calls: list[str] = []
    identity_ids = {
        "tenant_id": uuid4(),
        "customer_reference_id": uuid4(),
        "brand_id": uuid4(),
        "shipment_id": uuid4(),
    }

    def reader_factory(*, base_url: str, api_key: SecretStr):
        del base_url
        reader = _FakeTmsReader(api_key=api_key, awb="AWB-EVAL-001", reason_code=reason_code)
        readers.append(reader)
        return reader

    def context_resolver(*, awb: str, ndr_record: TmsNdrRecord, conversation_id):
        assert awb == ndr_record.awb == "AWB-EVAL-001"
        assert readers and readers[-1].closed
        return EvaluationTrustedContext(
            tenant_id=identity_ids["tenant_id"],
            customer_reference_id=identity_ids["customer_reference_id"],
            brand_id=identity_ids["brand_id"],
            shipment_id=identity_ids["shipment_id"],
            conversation_id=conversation_id,
            allowed_action_types=allowed_action_types,
            tenant_writes_enabled=True,
        )

    dispatcher = _DurableFakeDispatcher()
    app.state.evaluation_tms_client_factory = reader_factory
    app.state.evaluation_context_resolver = context_resolver
    app.state.evaluation_interpreter_factory = lambda: interpreter_calls.append("called")
    app.state.evaluation_action_dispatcher = dispatcher
    return TestClient(app), app, dispatcher, readers, interpreter_calls


def _start(client: TestClient, api_key: str = "request-key-never-retained") -> str:
    response = client.post(
        "/api/eval/conversations",
        json={"awb": "AWB-EVAL-001", "tms_api_key": api_key},
    )
    assert response.status_code == 200, response.text
    return response.json()["conversation_id"]


def test_evaluation_routes_are_off_by_default(monkeypatch) -> None:
    monkeypatch.setattr("app.main.build_engine", lambda _url: _DummyEngine())
    app = create_app(_settings(enabled=False))
    with TestClient(app) as client:
        response = client.post(
            "/api/eval/conversations",
            json={"awb": "AWB-EVAL-001", "tms_api_key": "secret"},
        )
    assert response.status_code == 404


def test_start_reader_is_closed_before_trusted_session_creation_and_key_is_not_retained(
    monkeypatch,
):
    client, app, _dispatcher, readers, _interpreter_calls = _build_client(monkeypatch)
    api_key = "unique-request-key-canary"
    with client:
        created = client.post(
            "/api/eval/conversations",
            json={"awb": "AWB-EVAL-001", "tms_api_key": api_key},
        )
        assert created.status_code == 200, created.text
        assert api_key not in created.text
        assert readers and readers[0].closed and readers[0].received_key
        conversation_id = UUID(created.json()["conversation_id"])
        saved = app.state.evaluation_sessions.get(conversation_id)
        assert saved is not None
        assert api_key not in repr(saved)
        assert api_key not in repr(app.state.evaluation_sessions._sessions)
        assert api_key not in repr(vars(app.state))


def test_proposal_is_persisted_before_confirmation_and_does_not_create_action(monkeypatch):
    client, app, dispatcher, readers, interpreter_calls = _build_client(monkeypatch)
    with client:
        conversation_id = _start(client)
        proposed = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": "AWB-EVAL-001 Please reattempt tomorrow afternoon."},
        )
        assert proposed.status_code == 200, proposed.text
        assert proposed.json()["messages"]
        assert dispatcher.calls == ["proposal"]
        assert len(dispatcher.proposals) == 1
        proposal = dispatcher.proposals[0]
        assert proposal["proposal_payload"]["slot"] == "afternoon"
        assert "AWB-EVAL-001" not in proposal["redacted_message"]
        assert interpreter_calls == []
        saved = app.state.evaluation_sessions.get(UUID(conversation_id))
        assert saved is not None and saved.pending_proposal_id == proposal["proposal_id"]
        assert saved.action_completed is False
        assert readers[0].closed


@pytest.mark.parametrize(
    ("confirmation", "expected_phrases"),
    [
        (
            "Yes correct",
            (
                "simulated only",
                "no carrier request was sent",
                "no shipment change was made",
            ),
        ),
        (
            "haan sahi hai",
            (
                "sirf simulate hui",
                "koi request nahi bheji gayi",
                "koi badlav nahi hua",
            ),
        ),
        (
            "हाँ सही है",
            (
                "केवल सिमुलेट की गई",
                "कोई अनुरोध नहीं भेजा गया",
                "कोई बदलाव नहीं हुआ",
            ),
        ),
        (
            "ஆம் சரி",
            (
                "ஒத்திகையாக மட்டுமே செய்யப்பட்டது",
                "எந்தக் கோரிக்கையும் அனுப்பப்படவில்லை",
                "மாற்றமும் செய்யப்படவில்லை",
            ),
        ),
    ],
)
def test_explicit_multilingual_confirmation_is_read_only_simulation(
    monkeypatch, confirmation, expected_phrases
):
    client, app, dispatcher, _readers, _interpreter_calls = _build_client(monkeypatch)
    with client:
        conversation_id = _start(client)
        proposal = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": "Please reattempt tomorrow afternoon."},
        )
        assert proposal.status_code == 200
        response = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": confirmation},
        )
        assert response.status_code == 200, response.text
        reply = response.json()["messages"][0]["text"].lower()
        for phrase in expected_phrases:
            assert phrase in reply
        assert dispatcher.calls == ["proposal", "simulate"]
        assert dispatcher.simulations[0]["proposal_id"] == dispatcher.proposals[0]["proposal_id"]
        saved = app.state.evaluation_sessions.get(UUID(conversation_id))
        assert saved is not None
        assert saved.simulation_completed is True
        assert saved.action_completed is False
        assert saved.context.status is ConversationStatus.AWAITING_CONFIRMATION
        assert saved.pending_action_type is ActionType.REATTEMPT
        assert saved.pending_proposal_id == dispatcher.proposals[0]["proposal_id"]


def test_simulation_is_not_repeated_for_later_messages(monkeypatch):
    client, app, dispatcher, _readers, _interpreter_calls = _build_client(monkeypatch)
    with client:
        conversation_id = _start(client)
        proposal = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": "Please reattempt tomorrow afternoon."},
        )
        assert proposal.status_code == 200
        first = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": "Yes correct"},
        )
        second = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": "Thanks"},
        )
        assert first.status_code == second.status_code == 200
        assert "simulated only" in first.json()["messages"][0]["text"].lower()
        assert "already simulated" in second.json()["messages"][0]["text"].lower()
        assert dispatcher.calls == ["proposal", "simulate"]
        saved = app.state.evaluation_sessions.get(UUID(conversation_id))
        assert saved is not None and saved.simulation_completed is True
        assert saved.action_completed is False


def test_stop_is_persisted_before_any_interpreter_or_confirmation_and_suppresses_followups(
    monkeypatch,
):
    client, app, dispatcher, _readers, interpreter_calls = _build_client(monkeypatch)
    with client:
        conversation_id = _start(client)
        stopped = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": "STOP"},
        )
        after = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": "Yes correct"},
        )
        assert stopped.status_code == 200 and stopped.json() == {"messages": []}
        assert after.status_code == 200 and after.json() == {"messages": []}
        assert dispatcher.calls == ["stop"]
        assert len(dispatcher.stops) == 1
        assert interpreter_calls == []


@pytest.mark.parametrize(
    "reason_code",
    [
        "CUSTOMER_NOT_REACHABLE",
        "FUTURE_DELIVERY_REQUESTED",
        "ADDRESS_ISSUE",
        "CUSTOMER_REFUSED",
        "COD_NOT_READY",
    ],
)
def test_five_canonical_ndr_reason_codes_start_without_aliases(monkeypatch, reason_code):
    client, _app, _dispatcher, _readers, _interpreter_calls = _build_client(
        monkeypatch,
        reason_code=reason_code,
    )
    with client:
        created = _start(client)
        assert UUID(created).int != 0
        assert _dispatcher.calls == []


@pytest.mark.parametrize(
    ("message", "expected_slot"),
    [
        ("I am not sure what happened.", None),
        ("Please try again tomorrow at 9 AM.", "morning"),
        ("Tomorrow at noon would work.", "afternoon"),
        ("Tomorrow after 8 PM would work.", "evening"),
    ],
)
def test_reattempt_slot_requires_a_real_time_expression(message, expected_slot):
    slot = _extract_reattempt_slot(message)
    assert (slot.value if slot is not None else None) == expected_slot


@pytest.mark.parametrize(
    "reason_code",
    [
        "CUSTOMER_NOT_REACHABLE",
        "FUTURE_DELIVERY_REQUESTED",
        "ADDRESS_ISSUE",
        "CUSTOMER_REFUSED",
        "COD_NOT_READY",
    ],
)
def test_five_reason_codes_take_their_deterministic_clarification_path(monkeypatch, reason_code):
    client, _app, dispatcher, _readers, interpreter_calls = _build_client(
        monkeypatch,
        reason_code=reason_code,
    )
    with client:
        created = client.post(
            "/api/eval/conversations",
            json={"awb": "AWB-EVAL-001", "tms_api_key": "reason-path-test-key"},
        )
        assert created.status_code == 200, created.text
        initial_prompt = created.json()["messages"][0]["text"]

        response = client.post(
            f"/api/eval/conversations/{created.json()['conversation_id']}/messages",
            json={"text": "I am not sure what happened."},
        )
        assert response.status_code == 200, response.text
        response_text = response.json()["messages"][0]["text"].lower()
        if reason_code == "ADDRESS_ISSUE":
            assert "support must verify" in response_text
            assert "no address change has been made" in response_text
        else:
            assert response.json()["messages"][0]["text"] == initial_prompt
        assert dispatcher.calls == []
        assert interpreter_calls == []


@pytest.mark.parametrize(
    ("message", "canary"),
    [
        ("Address changed: 29 Violet Crescent, Arakkonam", "Violet Crescent"),
        ("29 Violet Crescent, Arakkonam", "Violet Crescent"),
        ("29 Violet Crescent, Arakkonam 631001", "Violet Crescent"),
        ("पता बदल गया: 29 नीला आँगन, अरक्कोणम", "नीला आँगन"),
        ("29 नीला आँगन, अरक्कोणम", "नीला आँगन"),
        ("29 नीला आँगन, अरक्कोणम 631001", "नीला आँगन"),
        ("Mera address badal gaya: 29 Neela Aangan, Arakkonam", "Neela Aangan"),
        ("29 Neela Aangan, Arakkonam", "Neela Aangan"),
        ("29 Neela Aangan, Arakkonam 631001", "Neela Aangan"),
        ("முகவரி மாறிவிட்டது: 29 நீல முற்றம், அரக்கோணம்", "நீல முற்றம்"),
        ("29 நீல முற்றம், அரக்கோணம்", "நீல முற்றம்"),
        ("29 நீல முற்றம், அரக்கோணம் 631001", "நீல முற்றம்"),
    ],
)
def test_address_issue_canaries_never_reach_turn_processor_or_persisted_session(
    monkeypatch,
    caplog,
    message,
    canary,
):
    client, app, dispatcher, _readers, interpreter_calls = _build_client(
        monkeypatch,
        reason_code="ADDRESS_ISSUE",
    )
    processor_calls: list[str] = []

    def forbidden_turn_processor(*_args, **_kwargs):
        processor_calls.append("called")
        raise AssertionError("address-bearing evaluation input reached turn processor")

    monkeypatch.setattr(
        "app.api.routes.evaluation.process_customer_turn",
        forbidden_turn_processor,
    )

    with client:
        conversation_id = _start(client)
        response = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": message},
        )
        assert response.status_code == 200, response.text
        assert canary not in response.text
        assert canary not in caplog.text
        assert processor_calls == []
        assert interpreter_calls == []
        assert dispatcher.calls == []
        assert dispatcher.proposals == []
        saved = app.state.evaluation_sessions.get(UUID(conversation_id))
        assert saved is not None
        assert saved.context.customer_message == ""
        assert saved.pending_address_correction is None
        assert saved.pending_action_type is None
        assert saved.pending_proposal_id is None
        assert canary not in repr(saved)
        assert canary not in repr(app.state.evaluation_sessions._sessions)


@pytest.mark.parametrize(
    "message",
    [
        "Please switch this shipment to prepaid and send the payment link.",
        "I refuse this delivery. Return it to sender.",
    ],
)
def test_prepaid_and_rto_never_create_durable_actions(monkeypatch, message):
    client, _app, dispatcher, _readers, _interpreter_calls = _build_client(monkeypatch)
    with client:
        conversation_id = _start(client)
        response = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": message},
        )
        assert response.status_code == 200
        assert dispatcher.calls == []
        assert dispatcher.proposals == []


def test_address_correction_is_not_persisted_or_simulated_before_privacy_gate(monkeypatch):
    client, app, dispatcher, _readers, _interpreter_calls = _build_client(
        monkeypatch, reason_code="ADDRESS_ISSUE"
    )
    with client:
        conversation_id = _start(client)
        response = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": "Please update my address to 29 Green Road, in Chennai 600001."},
        )
        assert response.status_code == 200, response.text
        reply = response.json()["messages"][0]["text"].lower()
        assert "support must verify" in reply
        assert "no address change has been made" in reply
        assert dispatcher.calls == []
        assert dispatcher.proposals == []
        assert dispatcher.simulations == []
        saved = app.state.evaluation_sessions.get(UUID(conversation_id))
        assert saved is not None
        assert saved.pending_address_correction is None
        assert saved.pending_action_type is None
        assert saved.pending_proposal_id is None
        assert saved.action_completed is False


def test_address_confirmation_text_cannot_create_or_simulate_a_proposal(monkeypatch):
    client, app, dispatcher, _readers, _interpreter_calls = _build_client(
        monkeypatch, reason_code="ADDRESS_ISSUE"
    )
    with client:
        conversation_id = _start(client)
        first = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": "Please update my address to 29 Green Road, in Chennai 600001."},
        )
        second = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": "Yes correct"},
        )
        assert first.status_code == second.status_code == 200
        assert dispatcher.calls == []
        assert dispatcher.proposals == []
        assert dispatcher.simulations == []
        saved = app.state.evaluation_sessions.get(UUID(conversation_id))
        assert saved is not None
        assert saved.pending_action_type is None
        assert saved.pending_address_correction is None
        assert saved.simulation_completed is False
        assert saved.action_completed is False


def test_address_correction_requires_trusted_action_allowlist(monkeypatch):
    client, _app, dispatcher, _readers, _interpreter_calls = _build_client(
        monkeypatch,
        reason_code="ADDRESS_ISSUE",
        allowed_action_types=frozenset({ActionType.REATTEMPT}),
    )
    with client:
        conversation_id = _start(client)
        response = client.post(
            f"/api/eval/conversations/{conversation_id}/messages",
            json={"text": "Please update my address to 29 Green Road, in Chennai 600001."},
        )
        assert response.status_code == 200
        assert dispatcher.calls == []
        assert dispatcher.proposals == []
