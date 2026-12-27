"""Tests for the durable, fenced customer-turn worker orchestration."""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from app.domain.customer_chat_contracts import (
    CustomerMessageSafetyClassification,
    CustomerTurnCompletion,
    CustomerTurnWorkClaim,
)
from app.domain.enums import ActionType, ConversationStatus
from app.integrations.llm.client import ConversationInterpreter
from app.integrations.llm.prompt_assets import PROMPT_VERSION
from app.services.conversations.address_safety import ADDRESS_CONTENT_PLACEHOLDER
from app.services.conversations.turn_processor import ConversationTurnResult
from app.workers.process_customer_turns import CustomerTurnWorker, CustomerTurnWorkerError

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
VALID_REATTEMPT = json.dumps(
    {
        "language": "en",
        "script": "LATIN",
        "intent": "REATTEMPT_REQUEST",
        "confidence": 0.95,
        "fields": {"reattempt_date": "2026-12-26", "reattempt_slot": "afternoon"},
        "needs_human": False,
        "abuse_detected": False,
        "prompt_injection_detected": False,
    }
)


class _Provider:
    def __init__(self, payload: str = VALID_REATTEMPT, *, persistence=None) -> None:
        self.payload = payload
        self.calls = 0
        self.persistence = persistence

    def complete_json(self, *, system_prompt, user_prompt, prompt_version):
        self.calls += 1
        if self.persistence is not None:
            assert self.persistence.claim_committed
        return self.payload


class _Persistence:
    def __init__(self, claim: CustomerTurnWorkClaim | None = None) -> None:
        self.claim = claim
        self.claim_calls = []
        self.complete_calls = []
        self.claim_committed = False
        self.completion = CustomerTurnCompletion(
            source_message_id=claim.message_id if claim is not None else uuid4(),
            outcome_id=uuid4(),
            proposal_id=uuid4(),
            reply_message_id=uuid4(),
            decision_kind="AWAIT_CUSTOMER_CONFIRMATION",
            conversation_status=ConversationStatus.ACTIVE.value,
            completed_at=NOW,
        )

    def claim_next_customer_turn(self, **kwargs):
        self.claim_calls.append(kwargs)
        # The concrete DB method returns after its claim transaction commits.
        self.claim_committed = True
        return self.claim

    def complete_customer_turn(self, **kwargs):
        assert self.claim_committed
        self.complete_calls.append(kwargs)
        return self.completion


def _claim(**overrides) -> CustomerTurnWorkClaim:
    values = {
        "tenant_id": uuid4(),
        "customer_reference_id": uuid4(),
        "conversation_id": uuid4(),
        "shipment_id": uuid4(),
        "ndr_event_id": uuid4(),
        "message_id": uuid4(),
        "outbox_id": uuid4(),
        "worker_id": "turn-worker",
        "fencing_token": 4,
        "lease_expires_at": NOW + timedelta(seconds=60),
        "customer_text_redacted": "Please deliver tomorrow afternoon.",
        "language_hint": "en",
        "reason_code": "FUTURE_DELIVERY_REQUESTED",
        "conversation_status": ConversationStatus.ACTIVE.value,
        "reminder_count": 0,
        "human_owned": False,
        "customer_suppressed": False,
        "shipment_opted_out": False,
        "brand_allowed_actions": (ActionType.REATTEMPT.value,),
        "minimum_confidence": 0.7,
        "address_fields_ready": False,
        "pincode_valid": None,
        "pincode_serviceable": None,
    }
    values.update(overrides)
    return CustomerTurnWorkClaim(**values)


def test_worker_claims_committed_work_then_processes_and_completes() -> None:
    claim = _claim()
    persistence = _Persistence(claim)
    provider = _Provider(persistence=persistence)
    worker = CustomerTurnWorker(
        persistence=persistence,
        interpreter=ConversationInterpreter(provider),
    )

    completion = worker.run_once(
        tenant_id=claim.tenant_id,
        worker_id="turn-worker",
        now=NOW,
    )

    assert completion is persistence.completion
    assert persistence.claim_calls == [
        {
            "tenant_id": claim.tenant_id,
            "worker_id": "turn-worker",
            "now": NOW,
            "lease_seconds": 60,
        }
    ]
    assert len(persistence.complete_calls) == 1
    result = persistence.complete_calls[0]["result"]
    assert isinstance(result, ConversationTurnResult)
    assert result.decision.kind.value == "AWAIT_CUSTOMER_CONFIRMATION"
    assert result.decision.action_ready is False
    assert result.prompt_version == PROMPT_VERSION
    assert result.interpreter_used is True
    assert persistence.complete_calls[0]["claim"] is claim
    assert persistence.complete_calls[0]["now"] == NOW


def test_worker_deterministic_first_avoids_provider_for_canonical_command() -> None:
    claim = _claim(customer_text_redacted="REATTEMPT 2026-12-26 afternoon")
    persistence = _Persistence(claim)
    provider = _Provider(persistence=persistence)
    worker = CustomerTurnWorker(
        persistence=persistence,
        interpreter=ConversationInterpreter(provider),
        deterministic_first=True,
    )

    completion = worker.run_once(
        tenant_id=claim.tenant_id,
        worker_id="turn-worker",
        now=NOW,
    )

    assert completion is persistence.completion
    assert provider.calls == 0
    result = persistence.complete_calls[0]["result"]
    assert result.interpreter_used is False
    assert result.prompt_version is None
    assert result.decision.kind.value == "AWAIT_CUSTOMER_CONFIRMATION"
    assert result.decision.action_ready is False


def test_worker_does_nothing_when_no_durable_claim_exists() -> None:
    provider = _Provider()
    persistence = _Persistence(None)
    worker = CustomerTurnWorker(
        persistence=persistence,
        interpreter=ConversationInterpreter(provider),
    )
    assert worker.run_once(tenant_id=uuid4(), worker_id="turn-worker", now=NOW) is None
    assert provider.calls == 0
    assert persistence.complete_calls == []


def test_worker_skips_interpreter_for_human_owned_or_opted_out_claim() -> None:
    for claim in (
        _claim(human_owned=True),
        _claim(customer_suppressed=True),
        _claim(shipment_opted_out=True),
    ):
        provider = _Provider()
        persistence = _Persistence(claim)
        worker = CustomerTurnWorker(
            persistence=persistence,
            interpreter=ConversationInterpreter(provider),
        )
        worker.run_once(tenant_id=claim.tenant_id, worker_id="turn-worker", now=NOW)
        result = persistence.complete_calls[0]["result"]
        assert result.interpreter_used is False
        assert result.prompt_version is None
        assert provider.calls == 0


def test_worker_rejects_expired_cross_tenant_or_unfenced_claim() -> None:
    tenant_id = uuid4()
    for claim in (
        _claim(tenant_id=uuid4()),
        _claim(tenant_id=tenant_id, lease_expires_at=NOW - timedelta(seconds=1)),
        _claim(tenant_id=tenant_id, fencing_token=0),
    ):
        persistence = _Persistence(claim)
        worker = CustomerTurnWorker(
            persistence=persistence,
            interpreter=ConversationInterpreter(_Provider()),
        )
        with pytest.raises(CustomerTurnWorkerError):
            worker.run_once(tenant_id=tenant_id, worker_id="turn-worker", now=NOW)
        assert persistence.complete_calls == []


def test_worker_never_converts_model_extraction_into_confirmation() -> None:
    claim = _claim()
    provider = _Provider(
        json.dumps(
            {
                "language": "en",
                "script": "LATIN",
                "intent": "REATTEMPT_REQUEST",
                "confidence": 1.0,
                "fields": {"reattempt_date": "2026-12-26", "reattempt_slot": "afternoon"},
                "needs_human": False,
                "abuse_detected": False,
                "prompt_injection_detected": False,
                "explicit_confirmation_recorded": True,
            }
        )
    )
    persistence = _Persistence(claim)
    worker = CustomerTurnWorker(
        persistence=persistence,
        interpreter=ConversationInterpreter(provider),
    )
    worker.run_once(tenant_id=claim.tenant_id, worker_id="turn-worker", now=NOW)
    result = persistence.complete_calls[0]["result"]
    assert result.extraction is None
    assert result.decision.action_ready is False
    assert result.decision.kind.value == "ESCALATE_TO_HUMAN"


def test_worker_defensively_short_circuits_literal_stop() -> None:
    claim = _claim(customer_text_redacted="STOP")
    provider = _Provider()
    persistence = _Persistence(claim)
    worker = CustomerTurnWorker(
        persistence=persistence,
        interpreter=ConversationInterpreter(provider),
    )
    worker.run_once(tenant_id=claim.tenant_id, worker_id="turn-worker", now=NOW)
    result = persistence.complete_calls[0]["result"]
    assert result.decision.kind.value == "SUPPRESS_OUTBOUND"
    assert result.decision.action_ready is False
    assert provider.calls == 0


def test_worker_rejects_missing_interpreter_injection() -> None:
    with pytest.raises(ValueError, match="explicitly injected interpreter"):
        CustomerTurnWorker(
            persistence=_Persistence(None),
            interpreter=None,  # type: ignore[arg-type]
        )


def test_worker_bypasses_turn_processor_and_provider_for_address_blocked_claim() -> None:
    claim = _claim(
        customer_text_redacted=ADDRESS_CONTENT_PLACEHOLDER,
        safety_classification=CustomerMessageSafetyClassification.ADDRESS_BLOCKED,
        language_hint="ta",
    )
    provider = _Provider()
    persistence = _Persistence(claim)
    worker = CustomerTurnWorker(
        persistence=persistence,
        interpreter=ConversationInterpreter(provider),
    )

    completion = worker.run_once(
        tenant_id=claim.tenant_id,
        worker_id="turn-worker",
        now=NOW,
    )

    assert completion is persistence.completion
    assert provider.calls == 0
    assert len(persistence.complete_calls) == 1
    result = persistence.complete_calls[0]["result"]
    assert result.extraction is None
    assert result.interpreter_used is False
    assert result.prompt_version is None
    assert result.decision.kind.value == "ESCALATE_TO_HUMAN"
    assert result.decision.next_status is ConversationStatus.HUMAN_QUEUE
    assert result.decision.reply_template.value == "ADDRESS_BLOCKED_HANDOFF"
    assert "முகவரி" in result.reply_text
    assert ADDRESS_CONTENT_PLACEHOLDER not in result.reply_text


def test_worker_rejects_blocked_classification_without_fixed_placeholder() -> None:
    claim = _claim(
        customer_text_redacted="12 Krishna Veedhi, Arakkonam",
        safety_classification=CustomerMessageSafetyClassification.ADDRESS_BLOCKED,
    )
    provider = _Provider()
    persistence = _Persistence(claim)
    worker = CustomerTurnWorker(
        persistence=persistence,
        interpreter=ConversationInterpreter(provider),
    )

    with pytest.raises(CustomerTurnWorkerError, match="fixed safe placeholder"):
        worker.run_once(tenant_id=claim.tenant_id, worker_id="turn-worker", now=NOW)

    assert provider.calls == 0
    assert persistence.complete_calls == []


def test_worker_address_handoff_uses_telugu_static_copy_without_provider() -> None:
    claim = _claim(
        customer_text_redacted=ADDRESS_CONTENT_PLACEHOLDER,
        safety_classification=CustomerMessageSafetyClassification.ADDRESS_BLOCKED,
        language_hint="te",
    )
    provider = _Provider()
    persistence = _Persistence(claim)
    worker = CustomerTurnWorker(
        persistence=persistence,
        interpreter=ConversationInterpreter(provider),
    )

    worker.run_once(tenant_id=claim.tenant_id, worker_id="turn-worker", now=NOW)

    result = persistence.complete_calls[0]["result"]
    assert provider.calls == 0
    assert "మీ గోప్యత" in result.reply_text
    assert "ADDRESS" not in result.reply_text
