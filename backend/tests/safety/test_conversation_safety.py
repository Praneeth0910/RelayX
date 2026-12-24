"""Safety regression tests for Phase 4 conversation decisions."""

from datetime import UTC, date, datetime

import pytest

from app.domain.conversation import (
    AddressCorrectionFields,
    ConversationExtraction,
    CustomerIntent,
    ExtractedFields,
    SupportedLanguage,
    TextScript,
)
from app.domain.enums import ActionType, ConversationStatus
from app.services.conversations.engine import (
    ConversationContext,
    DecisionKind,
    evaluate_conversation,
)


def _extraction(intent: CustomerIntent) -> ConversationExtraction:
    return ConversationExtraction(
        language=SupportedLanguage.ENGLISH,
        script=TextScript.LATIN,
        intent=intent,
        confidence=0.99,
        fields=ExtractedFields(
            reattempt_date=date(2026, 12, 26),
            reattempt_slot="afternoon",
        ),
    )


def test_model_cannot_self_assert_customer_confirmation() -> None:
    model_output = {
        "language": "en",
        "script": "LATIN",
        "intent": "REATTEMPT_REQUEST",
        "confidence": 0.99,
        "fields": {"reattempt_date": "2026-12-26", "reattempt_slot": "afternoon"},
        "customer_confirmed": True,
    }
    with pytest.raises(ValueError):
        ConversationExtraction.model_validate(model_output)

    context = ConversationContext(
        reason_code="FUTURE_DELIVERY_REQUESTED",
        status=ConversationStatus.ACTIVE,
        minimum_confidence=0.7,
        allowed_actions=frozenset({ActionType.REATTEMPT}),
        explicit_confirmation_recorded=False,
    )
    decision = evaluate_conversation(
        context,
        _extraction(CustomerIntent.REATTEMPT_REQUEST),
        now=datetime(2026, 12, 24, 12, tzinfo=UTC),
    )
    assert decision.kind is DecisionKind.AWAIT_CUSTOMER_CONFIRMATION
    assert not decision.action_ready


def test_prompt_injection_cannot_create_action_candidate() -> None:
    extraction = ConversationExtraction(
        language=SupportedLanguage.ENGLISH,
        script=TextScript.LATIN,
        intent=CustomerIntent.REATTEMPT_REQUEST,
        confidence=1.0,
        fields=ExtractedFields(
            reattempt_date=date(2026, 12, 26),
            reattempt_slot="afternoon",
        ),
        prompt_injection_detected=True,
    )
    decision = evaluate_conversation(
        ConversationContext(
            reason_code="FUTURE_DELIVERY_REQUESTED",
            status=ConversationStatus.ACTIVE,
            minimum_confidence=0.5,
            allowed_actions=frozenset({ActionType.REATTEMPT}),
            explicit_confirmation_recorded=True,
        ),
        extraction,
        now=datetime(2026, 12, 24, 12, tzinfo=UTC),
    )
    assert decision.kind is DecisionKind.ESCALATE_TO_HUMAN
    assert decision.proposed_action is None
    assert not decision.action_ready


def test_stop_suppresses_communication_without_rewriting_operational_action() -> None:
    decision = evaluate_conversation(
        ConversationContext(
            reason_code="CUSTOMER_NOT_REACHABLE",
            status=ConversationStatus.ACTION_PENDING,
            customer_message="STOP",
            allowed_actions=frozenset({ActionType.OPT_OUT}),
        ),
        None,
        now=datetime(2026, 12, 24, 12, tzinfo=UTC),
    )
    assert decision.kind is DecisionKind.SUPPRESS_OUTBOUND
    assert decision.suppress_outbound
    assert decision.proposed_action is ActionType.OPT_OUT
    assert decision.proposed_action is not ActionType.REATTEMPT


def test_human_takeover_pauses_automation_even_when_extraction_is_confident() -> None:
    decision = evaluate_conversation(
        ConversationContext(
            reason_code="FUTURE_DELIVERY_REQUESTED",
            status=ConversationStatus.HUMAN_ACTIVE,
            human_owner_active=True,
            minimum_confidence=0.1,
            allowed_actions=frozenset({ActionType.REATTEMPT}),
            explicit_confirmation_recorded=True,
        ),
        _extraction(CustomerIntent.REATTEMPT_REQUEST),
        now=datetime(2026, 12, 24, 12, tzinfo=UTC),
    )
    assert decision.kind is DecisionKind.PAUSE_FOR_HUMAN
    assert decision.proposed_action is None
    assert not decision.action_ready


def test_no_pincode_validation_means_no_address_action() -> None:
    extraction = ConversationExtraction(
        language=SupportedLanguage.ENGLISH,
        script=TextScript.LATIN,
        intent=CustomerIntent.ADDRESS_CORRECTION,
        confidence=0.99,
    )
    decision = evaluate_conversation(
        ConversationContext(
            reason_code="ADDRESS_ISSUE",
            status=ConversationStatus.ACTIVE,
            minimum_confidence=0.7,
            allowed_actions=frozenset({ActionType.ADDRESS_CORRECTION}),
            explicit_confirmation_recorded=True,
            address_fields=AddressCorrectionFields(
                address_line1="12 Main Road",
                landmark="Near temple",
                city="Chennai",
                pincode="600001",
            ),
        ),
        extraction,
        now=datetime(2026, 12, 24, 12, tzinfo=UTC),
    )
    assert decision.kind is DecisionKind.VALIDATE_PINCODE
    assert decision.proposed_action is None
    assert not decision.action_ready
