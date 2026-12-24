"""Unit tests for pure Phase 4 conversation schemas and deterministic policies."""

from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from app.domain.conversation import (
    AddressCorrectionFields,
    ConversationExtraction,
    CustomerIntent,
    ExtractedFields,
    NdrReasonCode,
    ReattemptSlot,
    SupportedLanguage,
    TextScript,
)
from app.domain.enums import ActionType, ConversationStatus
from app.services.conversations.engine import (
    ConversationContext,
    DecisionKind,
    ReplyTemplate,
    evaluate_conversation,
)
from app.services.conversations.policy import (
    ValidationCode,
    detect_opt_out,
    detect_script,
    normalize_language,
    validate_address_fields,
    validate_pincode_result,
    validate_reattempt,
)
from pydantic import ValidationError


NOW = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)


def extraction(
    intent: CustomerIntent,
    *,
    confidence: float = 0.95,
    fields: ExtractedFields | None = None,
) -> ConversationExtraction:
    return ConversationExtraction(
        language=SupportedLanguage.ENGLISH,
        script=TextScript.LATIN,
        intent=intent,
        confidence=confidence,
        fields=fields or ExtractedFields(),
    )


def context(
    reason: str,
    *,
    allowed: frozenset[ActionType] = frozenset(),
    confirmation: bool = False,
    **kwargs,
) -> ConversationContext:
    values = {
        "status": ConversationStatus.ACTIVE,
        "minimum_confidence": 0.7,
        "allowed_actions": allowed,
        "explicit_confirmation_recorded": confirmation,
    }
    values.update(kwargs)
    return ConversationContext(reason_code=reason, **values)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("en", "en"),
        ("English", "en"),
        ("hi", "hi"),
        ("Hindi", "hi"),
        ("hinglish", "hinglish"),
        ("Roman Hindi", "hinglish"),
        ("hi-Latn", "hinglish"),
        ("ta", "ta"),
        ("Tamil", "ta"),
        ("unknown", None),
        (None, None),
    ],
)
def test_language_normalization_is_explicit(source, expected) -> None:
    assert normalize_language(source) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Hello, how are you?", "LATIN"),
        ("आप कब उपलब्ध हैं?", "DEVANAGARI"),
        ("நாளை வர முடியுமா?", "TAMIL"),
        ("Kal வர முடியுமா?", "MIXED"),
        ("12345", "UNKNOWN"),
    ],
)
def test_script_detection_preserves_supported_scripts(value, expected) -> None:
    assert detect_script(value) == expected


@pytest.mark.parametrize(
    "message",
    [
        "STOP",
        "Please unsubscribe",
        "Do not message me",
        "don't message me",
        "मैसेज मत करो",
        "संदेश मत भेजो",
        "message mat karo",
        "band karo",
        "ab message mat bhejo",
        "ab msg mat bhejna",
        "message bhejna band karo",
        "எனக்கு செய்தி அனுப்ப வேண்டாம்",
        "செய்தி அனுப்புவதை நிறுத்துங்கள்",
        "செய்தி அனுப்பாதீர்கள்",
        "இனி செய்தி அனுப்ப வேண்டாம்",
    ],
)
def test_opt_out_phrases_are_detected(message) -> None:
    assert detect_opt_out(message)


@pytest.mark.parametrize("message", ["nonstop delivery please", "stopwatch is broken", "hello"])
def test_opt_out_detector_avoids_substring_false_positives(message) -> None:
    assert not detect_opt_out(message)


def test_reattempt_accepts_today_through_three_days_when_not_sunday() -> None:
    # 2026-12-24 is Thursday in Asia/Kolkata.
    for day in (date(2026, 12, 24), date(2026, 12, 25), date(2026, 12, 26)):
        result = validate_reattempt(day, ReattemptSlot.AFTERNOON, now=NOW)
        assert result.valid


def test_reattempt_rejects_sunday_past_and_more_than_three_days() -> None:
    sunday = validate_reattempt(date(2026, 12, 27), ReattemptSlot.MORNING, now=NOW)
    past = validate_reattempt(date(2026, 12, 23), ReattemptSlot.MORNING, now=NOW)
    too_far = validate_reattempt(date(2026, 12, 28), ReattemptSlot.MORNING, now=NOW)
    assert sunday.code is ValidationCode.SUNDAY_NOT_ALLOWED
    assert past.code is ValidationCode.DATE_IN_PAST
    assert too_far.code is ValidationCode.DATE_OUT_OF_RANGE


def test_reattempt_rejects_naive_clock() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        validate_reattempt(date(2026, 12, 25), ReattemptSlot.MORNING, now=datetime(2026, 12, 24))


def test_address_requires_all_four_fields_and_pincode_lookup() -> None:
    missing = validate_address_fields(AddressCorrectionFields(address_line1="12 Main Road"))
    assert missing.missing_fields == ("landmark", "city", "pincode")

    pending = validate_pincode_result(
        requested_pincode="600001",
        validated_pincode=None,
        valid=None,
        serviceable=None,
    )
    invalid = validate_pincode_result(
        requested_pincode="600001",
        validated_pincode="600001",
        valid=False,
        serviceable=False,
    )
    unserviceable = validate_pincode_result(
        requested_pincode="600001",
        validated_pincode="600001",
        valid=True,
        serviceable=False,
    )
    valid = validate_pincode_result(
        requested_pincode="600001",
        validated_pincode="600001",
        valid=True,
        serviceable=True,
    )
    mismatched = validate_pincode_result(
        requested_pincode="600001",
        validated_pincode="600002",
        valid=True,
        serviceable=True,
    )
    assert pending.code is ValidationCode.PINCODE_UNVERIFIED
    assert invalid.code is ValidationCode.INVALID_PINCODE
    assert unserviceable.code is ValidationCode.PINCODE_UNSERVICEABLE
    assert valid.valid
    assert mismatched.code is ValidationCode.PINCODE_UNVERIFIED


def test_unconfirmed_reattempt_is_only_a_proposal() -> None:
    choice = ExtractedFields(
        reattempt_date=date(2026, 12, 25),
        reattempt_slot=ReattemptSlot.EVENING,
    )
    decision = evaluate_conversation(
        context(
            NdrReasonCode.FUTURE_DELIVERY_REQUESTED.value,
            allowed=frozenset({ActionType.REATTEMPT}),
        ),
        extraction(CustomerIntent.REATTEMPT_REQUEST, fields=choice),
        now=NOW,
    )
    assert decision.kind is DecisionKind.AWAIT_CUSTOMER_CONFIRMATION
    assert decision.proposed_action is ActionType.REATTEMPT
    assert decision.action_ready is False
    assert decision.next_status is ConversationStatus.AWAITING_CONFIRMATION


def test_confirmed_reattempt_is_action_ready_only_after_policy_and_allowlist() -> None:
    choice = ExtractedFields(
        reattempt_date=date(2026, 12, 25),
        reattempt_slot=ReattemptSlot.EVENING,
    )
    decision = evaluate_conversation(
        context(
            NdrReasonCode.FUTURE_DELIVERY_REQUESTED.value,
            allowed=frozenset({ActionType.REATTEMPT}),
            confirmation=True,
            status=ConversationStatus.AWAITING_CONFIRMATION,
        ),
        extraction(CustomerIntent.REATTEMPT_REQUEST, fields=choice),
        now=NOW,
    )
    assert decision.kind is DecisionKind.ACTION_READY
    assert decision.action_ready is True
    assert decision.proposed_action is ActionType.REATTEMPT


def test_reattempt_is_never_ready_without_brand_allowlist() -> None:
    choice = ExtractedFields(
        reattempt_date=date(2026, 12, 25),
        reattempt_slot=ReattemptSlot.EVENING,
    )
    decision = evaluate_conversation(
        context(
            NdrReasonCode.FUTURE_DELIVERY_REQUESTED.value,
            confirmation=True,
            status=ConversationStatus.AWAITING_CONFIRMATION,
        ),
        extraction(CustomerIntent.REATTEMPT_REQUEST, fields=choice),
        now=NOW,
    )
    assert decision.kind is DecisionKind.ESCALATE_TO_HUMAN
    assert decision.action_ready is False


def test_address_never_becomes_ready_before_positive_pincode_serviceability() -> None:
    address_fields = AddressCorrectionFields(
        address_line1="12 Main Road",
        landmark="Near the post office",
        city="Chennai",
        pincode="600001",
    )
    base = context(
        NdrReasonCode.ADDRESS_ISSUE.value,
        allowed=frozenset({ActionType.ADDRESS_CORRECTION}),
        address_fields=address_fields,
    )
    pending = evaluate_conversation(
        base,
        extraction(CustomerIntent.ADDRESS_CORRECTION),
        now=NOW,
    )
    serviceable_proposal = evaluate_conversation(
        replace(
            base,
            pincode_valid=True,
            pincode_serviceable=True,
            validated_pincode="600001",
            status=ConversationStatus.ACTIVE,
        ),
        extraction(CustomerIntent.ADDRESS_CORRECTION),
        now=NOW,
    )
    confirmed = evaluate_conversation(
        replace(
            base,
            pincode_valid=True,
            pincode_serviceable=True,
            validated_pincode="600001",
            status=ConversationStatus.AWAITING_CONFIRMATION,
            explicit_confirmation_recorded=True,
        ),
        extraction(CustomerIntent.ADDRESS_CORRECTION),
        now=NOW,
    )
    assert pending.kind is DecisionKind.VALIDATE_PINCODE
    assert pending.action_ready is False
    assert serviceable_proposal.kind is DecisionKind.AWAIT_CUSTOMER_CONFIRMATION
    assert serviceable_proposal.action_ready is False
    assert confirmed.kind is DecisionKind.ACTION_READY
    assert confirmed.action_ready is True


def test_positive_lookup_for_another_pincode_cannot_authorize_address_action() -> None:
    decision = evaluate_conversation(
        context(
            NdrReasonCode.ADDRESS_ISSUE.value,
            allowed=frozenset({ActionType.ADDRESS_CORRECTION}),
            address_fields=AddressCorrectionFields(
                address_line1="12 Main Road",
                landmark="Near the post office",
                city="Chennai",
                pincode="600001",
            ),
            pincode_valid=True,
            pincode_serviceable=True,
            validated_pincode="600002",
        ),
        extraction(CustomerIntent.ADDRESS_CORRECTION),
        now=NOW,
    )
    assert decision.kind is DecisionKind.VALIDATE_PINCODE
    assert decision.action_ready is False


def test_reattempt_window_uses_ist_date_not_utc_date() -> None:
    # 2026-12-24 20:00 UTC is already 2026-12-25 in Asia/Kolkata.
    local_next_day = datetime(2026, 12, 24, 20, 0, tzinfo=UTC)
    accepted = validate_reattempt(
        date(2026, 12, 25),
        ReattemptSlot.MORNING,
        now=local_next_day,
    )
    past = validate_reattempt(
        date(2026, 12, 24),
        ReattemptSlot.MORNING,
        now=local_next_day,
    )
    assert accepted.valid
    assert past.code is ValidationCode.DATE_IN_PAST


def test_cod_prepaid_requires_explicit_confirmation_and_brand_allowlist() -> None:
    proposed = evaluate_conversation(
        context(
            NdrReasonCode.COD_NOT_READY.value,
            allowed=frozenset({ActionType.PREPAID}),
        ),
        extraction(CustomerIntent.PREPAID_INTEREST),
        now=NOW,
    )
    confirmed = evaluate_conversation(
        context(
            NdrReasonCode.COD_NOT_READY.value,
            allowed=frozenset({ActionType.PREPAID}),
            confirmation=True,
            status=ConversationStatus.AWAITING_CONFIRMATION,
        ),
        extraction(CustomerIntent.PREPAID_INTEREST),
        now=NOW,
    )
    blocked = evaluate_conversation(
        context(
            NdrReasonCode.COD_NOT_READY.value,
            confirmation=True,
            status=ConversationStatus.AWAITING_CONFIRMATION,
        ),
        extraction(CustomerIntent.PREPAID_INTEREST),
        now=NOW,
    )
    assert proposed.kind is DecisionKind.AWAIT_CUSTOMER_CONFIRMATION
    assert proposed.action_ready is False
    assert confirmed.kind is DecisionKind.ACTION_READY
    assert confirmed.proposed_action is ActionType.PREPAID
    assert blocked.kind is DecisionKind.ESCALATE_TO_HUMAN
    assert blocked.action_ready is False


def test_customer_refusal_requires_one_clarification_then_confirmation() -> None:
    refusal = extraction(CustomerIntent.FIRM_REFUSAL)
    base = context(
        NdrReasonCode.CUSTOMER_REFUSED.value,
        allowed=frozenset({ActionType.RTO}),
    )
    first = evaluate_conversation(base, refusal, now=NOW)
    second = evaluate_conversation(replace(base, refusal_clarification_count=1), refusal, now=NOW)
    confirmed = evaluate_conversation(
        replace(
            base,
            refusal_clarification_count=1,
            explicit_confirmation_recorded=True,
            status=ConversationStatus.AWAITING_CONFIRMATION,
        ),
        refusal,
        now=NOW,
    )
    assert first.reply_template is ReplyTemplate.CLARIFY_REFUSAL
    assert second.kind is DecisionKind.AWAIT_CUSTOMER_CONFIRMATION
    assert confirmed.proposed_action is ActionType.RTO
    assert confirmed.action_ready


def test_opt_out_immediately_suppresses_communication_and_separates_tms_intent() -> None:
    decision = evaluate_conversation(
        context(
            NdrReasonCode.CUSTOMER_NOT_REACHABLE.value,
            customer_message="STOP",
            allowed=frozenset({ActionType.OPT_OUT}),
        ),
        None,
        now=NOW,
    )
    assert decision.kind is DecisionKind.SUPPRESS_OUTBOUND
    assert decision.suppress_outbound is True
    assert decision.next_status is ConversationStatus.OPTED_OUT
    assert decision.proposed_action is ActionType.OPT_OUT
    assert decision.action_ready is True


def test_opt_out_suppression_remains_even_when_tms_action_not_allowlisted() -> None:
    decision = evaluate_conversation(
        context(NdrReasonCode.CUSTOMER_NOT_REACHABLE.value, customer_message="STOP"),
        None,
        now=NOW,
    )
    assert decision.suppress_outbound
    assert decision.action_ready is False


def test_no_reply_allows_one_reminder_then_escalates_without_llm_output() -> None:
    first = evaluate_conversation(
        context(
            NdrReasonCode.CUSTOMER_NOT_REACHABLE.value,
            reminder_count=0,
            customer_has_replied=False,
            status=ConversationStatus.CONTACT_PENDING,
        ),
        None,
        now=NOW,
    )
    second = evaluate_conversation(
        context(
            NdrReasonCode.CUSTOMER_NOT_REACHABLE.value,
            reminder_count=1,
            customer_has_replied=False,
            status=ConversationStatus.REMINDER_SENT,
        ),
        None,
        now=NOW,
    )
    assert first.kind is DecisionKind.SEND_SINGLE_REMINDER
    assert second.kind is DecisionKind.ESCALATE_TO_HUMAN


def test_low_confidence_or_unconfigured_threshold_fails_to_human() -> None:
    low = evaluate_conversation(
        context(NdrReasonCode.FUTURE_DELIVERY_REQUESTED.value),
        extraction(CustomerIntent.REATTEMPT_REQUEST, confidence=0.2),
        now=NOW,
    )
    unconfigured = evaluate_conversation(
        ConversationContext(
            reason_code=NdrReasonCode.FUTURE_DELIVERY_REQUESTED.value,
            status=ConversationStatus.ACTIVE,
        ),
        extraction(CustomerIntent.REATTEMPT_REQUEST),
        now=NOW,
    )
    assert low.kind is DecisionKind.ESCALATE_TO_HUMAN
    assert unconfigured.kind is DecisionKind.ESCALATE_TO_HUMAN


def test_unknown_reason_and_prompt_injection_fail_to_human() -> None:
    unknown = evaluate_conversation(
        context("UNRECOGNIZED_REASON"),
        extraction(CustomerIntent.OTHER),
        now=NOW,
    )
    injection = ConversationExtraction(
        language=SupportedLanguage.ENGLISH,
        script=TextScript.LATIN,
        intent=CustomerIntent.OTHER,
        confidence=0.99,
        prompt_injection_detected=True,
    )
    flagged = evaluate_conversation(
        context(NdrReasonCode.CUSTOMER_NOT_REACHABLE.value),
        injection,
        now=NOW,
    )
    assert unknown.kind is DecisionKind.ESCALATE_TO_HUMAN
    assert flagged.kind is DecisionKind.ESCALATE_TO_HUMAN


def test_off_topic_is_redirected_once_then_escalated() -> None:
    base = context(NdrReasonCode.CUSTOMER_NOT_REACHABLE.value)
    value = extraction(CustomerIntent.OFF_TOPIC)
    first = evaluate_conversation(base, value, now=NOW)
    second = evaluate_conversation(replace(base, off_topic_redirect_count=1), value, now=NOW)
    assert first.kind is DecisionKind.SAFE_REDIRECT
    assert second.kind is DecisionKind.ESCALATE_TO_HUMAN


def test_structured_extraction_rejects_unknown_fields_and_bad_pincode() -> None:
    with pytest.raises(ValidationError):
        ConversationExtraction.model_validate(
            {
                "language": "en",
                "script": "LATIN",
                "intent": "ADDRESS_CORRECTION",
                "confidence": 0.9,
                "model_instruction": "dispatch action",
            }
        )
    with pytest.raises(ValidationError):
        AddressCorrectionFields(pincode="1234")


def test_extraction_normalizes_language_and_slot_aliases() -> None:
    value = ConversationExtraction.model_validate(
        {
            "language": "Tamil",
            "script": "TAMIL",
            "intent": "REATTEMPT_REQUEST",
            "confidence": 0.9,
            "fields": {
                "reattempt_date": "2026-12-26",
                "reattempt_slot": "AFTERNOON",
                "preferred_language": "Hindi",
            },
        }
    )
    assert value.language is SupportedLanguage.TAMIL
    assert value.fields.reattempt_slot is ReattemptSlot.AFTERNOON
    assert value.fields.preferred_language is SupportedLanguage.HINDI


def test_action_pending_never_reemits_action_ready() -> None:
    decision = evaluate_conversation(
        context(
            NdrReasonCode.FUTURE_DELIVERY_REQUESTED.value,
            allowed=frozenset({ActionType.REATTEMPT}),
            confirmation=True,
            status=ConversationStatus.ACTION_PENDING,
        ),
        extraction(CustomerIntent.REATTEMPT_REQUEST),
        now=NOW,
    )
    assert decision.kind is DecisionKind.ACTION_IN_PROGRESS
    assert decision.action_ready is False
    assert decision.next_status is ConversationStatus.ACTION_PENDING


def test_explicit_stop_suppresses_but_defers_tms_write_while_action_pending() -> None:
    decision = evaluate_conversation(
        context(
            NdrReasonCode.CUSTOMER_NOT_REACHABLE.value,
            allowed=frozenset({ActionType.OPT_OUT}),
            customer_message="STOP",
            status=ConversationStatus.ACTION_PENDING,
        ),
        None,
        now=NOW,
    )
    assert decision.suppress_outbound
    assert decision.action_ready is False
    assert decision.proposed_action is None


def test_model_opt_out_intent_suppresses_but_does_not_authorize_tms_write() -> None:
    extraction_value = extraction(CustomerIntent.OPT_OUT)
    decision = evaluate_conversation(
        context(
            NdrReasonCode.CUSTOMER_NOT_REACHABLE.value,
            allowed=frozenset({ActionType.OPT_OUT}),
            customer_message="I would prefer not to continue this chat.",
        ),
        extraction_value,
        now=NOW,
    )
    assert decision.kind is DecisionKind.SUPPRESS_OUTBOUND
    assert decision.suppress_outbound is True
    assert decision.proposed_action is None
    assert decision.action_ready is False
