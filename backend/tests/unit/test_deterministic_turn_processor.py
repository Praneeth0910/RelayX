"""Tests for the deterministic no-LLM M3 turn control path."""

import json
from datetime import UTC, datetime

from app.domain.conversation import CustomerIntent, ReattemptSlot
from app.domain.enums import ActionType, ConversationStatus
from app.integrations.llm.client import ConversationInterpreter
from app.services.conversations.engine import ConversationContext, DecisionKind
from app.services.conversations.turn_processor import process_customer_turn

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)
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


class FakeProvider:
    def __init__(self, response: str) -> None:
        self.response = response
        self.calls: list[str] = []

    def complete_json(self, *, system_prompt: str, user_prompt: str, prompt_version: str) -> str:
        self.calls.append(user_prompt)
        return self.response


def _context(**kwargs) -> ConversationContext:
    values = {
        "status": ConversationStatus.ACTIVE,
        "minimum_confidence": 0.7,
        "allowed_actions": frozenset({ActionType.REATTEMPT}),
    }
    values.update(kwargs)
    return ConversationContext(reason_code="FUTURE_DELIVERY_REQUESTED", **values)


def test_deterministic_reattempt_command_never_calls_interpreter() -> None:
    provider = FakeProvider(VALID_TAMIL_REATTEMPT)
    result = process_customer_turn(
        _context(),
        "REATTEMPT 2026-12-26 afternoon",
        interpreter=ConversationInterpreter(provider),
        language_hint="ta",
        now=NOW,
        deterministic_first=True,
    )

    assert provider.calls == []
    assert result.interpreter_used is False
    assert result.prompt_version is None
    assert result.redaction_replacements == 0
    assert result.extraction is not None
    assert result.extraction.intent is CustomerIntent.REATTEMPT_REQUEST
    assert result.extraction.fields.reattempt_date.isoformat() == "2026-12-26"
    assert result.extraction.fields.reattempt_slot is ReattemptSlot.AFTERNOON
    assert result.decision.kind is DecisionKind.AWAIT_CUSTOMER_CONFIRMATION
    assert result.decision.action_ready is False
    assert "உறுதிப்படுத்தவும்" in result.reply_text


def test_deterministic_first_defaults_off_and_preserves_interpreter_path() -> None:
    provider = FakeProvider(VALID_TAMIL_REATTEMPT)
    result = process_customer_turn(
        _context(),
        "REATTEMPT 2026-12-26 afternoon",
        interpreter=ConversationInterpreter(provider),
        language_hint="ta",
        now=NOW,
    )

    assert len(provider.calls) == 1
    assert result.interpreter_used is True
    assert result.prompt_version is not None


def test_deterministic_path_fails_closed_for_policy_invalid_dates_and_slots() -> None:
    provider = FakeProvider(VALID_TAMIL_REATTEMPT)
    for text in (
        "REATTEMPT 2026-12-20 afternoon",
        "REATTEMPT 2026-12-27 afternoon",
        "REATTEMPT 2027-01-30 afternoon",
        "REATTEMPT 2026-12-26 night",
        "REATTEMPT 2026-12-26 afternoon please",
        "Please reattempt 2026-12-26 afternoon",
    ):
        result = process_customer_turn(
            _context(),
            text,
            interpreter=ConversationInterpreter(provider),
            language_hint="en",
            now=NOW,
            deterministic_first=True,
        )
        assert result.interpreter_used is True, text
    assert len(provider.calls) == 6


def test_deterministic_path_fails_closed_when_redaction_replaces_sensitive_values() -> None:
    provider = FakeProvider(VALID_TAMIL_REATTEMPT)
    result = process_customer_turn(
        _context(),
        "REATTEMPT 2026-12-26 afternoon Ravi",
        interpreter=ConversationInterpreter(provider),
        language_hint="en",
        sensitive_values=("Ravi",),
        now=NOW,
        deterministic_first=True,
    )

    assert result.redaction_replacements >= 1
    assert result.interpreter_used is True
    assert len(provider.calls) == 1
    assert "Ravi" not in provider.calls[0]


def test_deterministic_first_still_short_circuits_stop_before_any_provider_call() -> None:
    provider = FakeProvider(VALID_TAMIL_REATTEMPT)
    result = process_customer_turn(
        _context(),
        "STOP",
        interpreter=ConversationInterpreter(provider),
        language_hint="en",
        now=NOW,
        deterministic_first=True,
    )

    assert provider.calls == []
    assert result.interpreter_used is False
    assert result.decision.kind is DecisionKind.SUPPRESS_OUTBOUND
    assert result.decision.suppress_outbound is True


def test_deterministic_extraction_does_not_authorize_disallowed_action() -> None:
    provider = FakeProvider(VALID_TAMIL_REATTEMPT)
    result = process_customer_turn(
        _context(allowed_actions=frozenset()),
        "REATTEMPT 2026-12-26 afternoon",
        interpreter=ConversationInterpreter(provider),
        language_hint="en",
        now=NOW,
        deterministic_first=True,
    )

    assert provider.calls == []
    assert result.interpreter_used is False
    assert result.decision.action_ready is False
    assert result.decision.proposed_action is None


def test_deterministic_first_supports_strict_multilingual_reattempt_commands() -> None:
    cases = (
        ("REATTEMPT 2026-12-26 morning", "en", "LATIN", "en", ReattemptSlot.MORNING),
        ("REATTEMPT 2026-12-26 dopahar", "en", "LATIN", "hinglish", ReattemptSlot.AFTERNOON),
        (
            "REATTEMPT 2026-12-26 दोपहर",
            "en",
            "DEVANAGARI",
            "hi",
            ReattemptSlot.AFTERNOON,
        ),
        (
            "REATTEMPT 2026-12-26 மதியம்",
            "en",
            "TAMIL",
            "ta",
            ReattemptSlot.AFTERNOON,
        ),
    )
    provider = FakeProvider(VALID_TAMIL_REATTEMPT)

    for command, language_hint, expected_script, expected_language, expected_slot in cases:
        result = process_customer_turn(
            _context(),
            command,
            interpreter=ConversationInterpreter(provider),
            language_hint=language_hint,
            now=NOW,
            deterministic_first=True,
        )
        assert provider.calls == []
        assert result.interpreter_used is False
        assert result.extraction is not None
        assert result.extraction.language.value == expected_language
        assert result.extraction.script.value == expected_script
        assert result.extraction.fields.reattempt_slot is expected_slot
        assert result.decision.kind is DecisionKind.AWAIT_CUSTOMER_CONFIRMATION
        assert result.decision.action_ready is False

