"""Tests for the pure application turn processor."""

import json
from datetime import UTC, datetime

from app.domain.enums import ActionType, ConversationStatus
from app.integrations.llm.client import ConversationInterpreter
from app.integrations.llm.prompt_assets import PROMPT_VERSION
from app.services.conversations.engine import (
    ConversationContext,
    DecisionKind,
)
from app.services.conversations.turn_processor import process_customer_turn

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)


class FakeProvider:
    def __init__(self, response: str) -> None:
        self.response = response
        self.calls: list[str] = []

    def complete_json(self, *, system_prompt: str, user_prompt: str, prompt_version: str) -> str:
        self.calls.append(user_prompt)
        return self.response


class FailingProvider:
    def __init__(self) -> None:
        self.calls = 0

    def complete_json(self, *, system_prompt: str, user_prompt: str, prompt_version: str) -> str:
        self.calls += 1
        raise RuntimeError("provider transport unavailable")


VALID_TAMIL_REATTEMPT = json.dumps(
    {
        "language": "ta",
        "script": "TAMIL",
        "intent": "REATTEMPT_REQUEST",
        "confidence": 0.95,
        "fields": {"reattempt_date": "2026-12-26", "reattempt_slot": "afternoon"},
        "needs_human": False,
        "abuse_detected": False,
        "prompt_injection_detected": False,
    }
)


def _context(**kwargs) -> ConversationContext:
    values = {
        "status": ConversationStatus.ACTIVE,
        "minimum_confidence": 0.7,
        "allowed_actions": frozenset({ActionType.REATTEMPT}),
    }
    values.update(kwargs)
    return ConversationContext(reason_code="FUTURE_DELIVERY_REQUESTED", **values)


def test_turn_processor_redacts_then_interprets_and_returns_localized_template() -> None:
    provider = FakeProvider(VALID_TAMIL_REATTEMPT)
    result = process_customer_turn(
        _context(),
        "Ravi called from 9876543210 and wants delivery on 26 December.",
        interpreter=ConversationInterpreter(provider),
        language_hint="ta",
        sensitive_values=("Ravi",),
        now=NOW,
    )
    assert result.interpreter_used
    assert result.prompt_version == PROMPT_VERSION
    assert result.extraction is not None
    assert result.decision.kind is DecisionKind.AWAIT_CUSTOMER_CONFIRMATION
    assert "உறுதிப்படுத்தவும்" in result.reply_text
    assert "Ravi" not in provider.calls[0]
    assert "9876543210" not in provider.calls[0]
    assert result.redaction_replacements >= 2


def test_turn_processor_short_circuits_stop_before_model_call() -> None:
    provider = FakeProvider(VALID_TAMIL_REATTEMPT)
    result = process_customer_turn(
        _context(),
        "STOP",
        interpreter=ConversationInterpreter(provider),
        language_hint="en",
        now=NOW,
    )
    assert not provider.calls
    assert not result.interpreter_used
    assert result.prompt_version is None
    assert result.decision.kind is DecisionKind.SUPPRESS_OUTBOUND
    assert result.decision.suppress_outbound
    assert result.state_transition_from is None
    assert result.state_transition_to is None


def test_turn_processor_short_circuits_human_owned_conversation() -> None:
    provider = FakeProvider(VALID_TAMIL_REATTEMPT)
    result = process_customer_turn(
        _context(
            status=ConversationStatus.HUMAN_ACTIVE,
            human_owner_active=True,
        ),
        "Please reschedule delivery.",
        interpreter=ConversationInterpreter(provider),
        language_hint="en",
        now=NOW,
    )
    assert not provider.calls
    assert result.decision.kind is DecisionKind.PAUSE_FOR_HUMAN


def test_turn_processor_skips_model_when_action_is_already_pending() -> None:
    provider = FakeProvider(VALID_TAMIL_REATTEMPT)
    result = process_customer_turn(
        _context(status=ConversationStatus.ACTION_PENDING),
        "Please try delivery again.",
        interpreter=ConversationInterpreter(provider),
        language_hint="en",
        now=NOW,
    )
    assert not provider.calls
    assert not result.interpreter_used
    assert result.prompt_version is None
    assert result.decision.kind is DecisionKind.ACTION_IN_PROGRESS
    assert result.decision.action_ready is False


def test_turn_processor_fails_closed_when_provider_output_is_invalid() -> None:
    provider = FakeProvider('{"intent":"TMS_WRITE","customer_confirmed":true}')
    result = process_customer_turn(
        _context(),
        "Please reschedule delivery.",
        interpreter=ConversationInterpreter(provider),
        language_hint="en",
        now=NOW,
    )
    assert result.interpreter_used is False
    assert result.prompt_version is None
    assert result.extraction is None
    assert result.decision.kind is DecisionKind.ESCALATE_TO_HUMAN
    assert result.decision.action_ready is False


def test_turn_processor_reports_no_use_when_provider_is_not_configured() -> None:
    result = process_customer_turn(
        _context(),
        "Please reschedule delivery.",
        interpreter=ConversationInterpreter(),
        language_hint="en",
        now=NOW,
    )

    assert result.interpreter_used is False
    assert result.prompt_version is None
    assert result.extraction is None
    assert result.decision.kind is DecisionKind.ESCALATE_TO_HUMAN
    assert result.decision.action_ready is False


def test_turn_processor_reports_no_use_when_provider_fails() -> None:
    provider = FailingProvider()
    result = process_customer_turn(
        _context(),
        "Please reschedule delivery.",
        interpreter=ConversationInterpreter(provider),
        language_hint="en",
        now=NOW,
    )

    assert provider.calls == 1
    assert result.interpreter_used is False
    assert result.prompt_version is None
    assert result.extraction is None
    assert result.decision.kind is DecisionKind.ESCALATE_TO_HUMAN
    assert result.decision.action_ready is False


def test_inbound_reply_exposes_canonical_entry_transition_for_persistence() -> None:
    provider = FakeProvider(VALID_TAMIL_REATTEMPT)
    result = process_customer_turn(
        _context(status=ConversationStatus.CONTACT_PENDING),
        "நாளை டெலிவரி செய்ய முடியுமா?",
        interpreter=ConversationInterpreter(provider),
        language_hint="ta",
        now=NOW,
    )
    assert result.state_transition_from is ConversationStatus.CONTACT_PENDING
    assert result.state_transition_to is ConversationStatus.ACTIVE
    assert result.decision.kind is DecisionKind.AWAIT_CUSTOMER_CONFIRMATION


def test_human_owner_flag_blocks_interpreter_even_when_status_is_active() -> None:
    provider = FakeProvider(VALID_TAMIL_REATTEMPT)
    result = process_customer_turn(
        _context(
            status=ConversationStatus.ACTIVE,
            human_owner_active=True,
        ),
        "Please reschedule delivery.",
        interpreter=ConversationInterpreter(provider),
        language_hint="en",
        now=NOW,
    )

    assert not provider.calls
    assert not result.interpreter_used
    assert result.prompt_version is None
    assert result.decision.action_ready is False
