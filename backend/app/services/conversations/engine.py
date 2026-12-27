"""Pure conversation decision engine.

The engine never sends a message, calls an LLM/TMS provider, writes to the DB,
or dispatches an action. It emits a typed decision for a caller to persist and
authorize through the established backend boundaries.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from app.domain.conversation import (
    AddressCorrectionFields,
    ConversationExtraction,
    CustomerIntent,
    NdrReasonCode,
)
from app.domain.enums import ActionType, ConversationStatus
from app.services.conversations.policy import (
    PolicyValidation,
    ValidationCode,
    detect_opt_out,
    validate_address_fields,
    validate_pincode_result,
    validate_reattempt,
)
from app.services.conversations.state_machine import (
    InvalidConversationTransition,
    transition_conversation,
)


class DecisionKind(StrEnum):
    SUPPRESS_OUTBOUND = "SUPPRESS_OUTBOUND"
    PAUSE_FOR_HUMAN = "PAUSE_FOR_HUMAN"
    ESCALATE_TO_HUMAN = "ESCALATE_TO_HUMAN"
    ASK_LANGUAGE = "ASK_LANGUAGE"
    ASK_CLARIFICATION = "ASK_CLARIFICATION"
    AWAIT_CUSTOMER_CONFIRMATION = "AWAIT_CUSTOMER_CONFIRMATION"
    VALIDATE_PINCODE = "VALIDATE_PINCODE"
    ACTION_READY = "ACTION_READY"
    ACTION_IN_PROGRESS = "ACTION_IN_PROGRESS"
    SEND_SINGLE_REMINDER = "SEND_SINGLE_REMINDER"
    CLOSE_POLITELY = "CLOSE_POLITELY"
    SAFE_REDIRECT = "SAFE_REDIRECT"
    NO_OP_TERMINAL = "NO_OP_TERMINAL"


class ReplyTemplate(StrEnum):
    NONE = "NONE"
    OPT_OUT_ACKNOWLEDGEMENT_PENDING = "OPT_OUT_ACKNOWLEDGEMENT_PENDING"
    HUMAN_HANDOFF = "HUMAN_HANDOFF"
    ADDRESS_BLOCKED_HANDOFF = "ADDRESS_BLOCKED_HANDOFF"
    ASK_LANGUAGE_PREFERENCE = "ASK_LANGUAGE_PREFERENCE"
    ASK_AVAILABILITY = "ASK_AVAILABILITY"
    ASK_REATTEMPT_DATE = "ASK_REATTEMPT_DATE"
    ASK_REATTEMPT_SLOT = "ASK_REATTEMPT_SLOT"
    CONFIRM_REATTEMPT = "CONFIRM_REATTEMPT"
    ASK_ADDRESS_LINE1 = "ASK_ADDRESS_LINE1"
    ASK_LANDMARK = "ASK_LANDMARK"
    ASK_CITY = "ASK_CITY"
    ASK_PINCODE = "ASK_PINCODE"
    CONFIRM_ADDRESS_CORRECTION = "CONFIRM_ADDRESS_CORRECTION"
    ASK_PREPAID_CHOICE = "ASK_PREPAID_CHOICE"
    CONFIRM_PREPAID = "CONFIRM_PREPAID"
    CLARIFY_REFUSAL = "CLARIFY_REFUSAL"
    CONFIRM_RTO = "CONFIRM_RTO"
    REMINDER = "REMINDER"
    POLITE_CLOSE = "POLITE_CLOSE"
    SAFE_REDIRECT = "SAFE_REDIRECT"


@dataclass(frozen=True, slots=True)
class ConversationContext:
    reason_code: str
    status: ConversationStatus
    reminder_count: int = 0
    customer_message: str = ""
    customer_opted_out: bool = False
    shipment_opted_out: bool = False
    human_owner_active: bool = False
    customer_has_replied: bool = True
    refusal_clarification_count: int = 0
    off_topic_redirect_count: int = 0
    explicit_confirmation_recorded: bool = False
    minimum_confidence: float | None = None
    allowed_actions: frozenset[ActionType] = field(default_factory=frozenset)
    pincode_valid: bool | None = None
    pincode_serviceable: bool | None = None
    validated_pincode: str | None = None
    address_fields: AddressCorrectionFields | None = None


@dataclass(frozen=True, slots=True)
class ConversationDecision:
    kind: DecisionKind
    reply_template: ReplyTemplate = ReplyTemplate.NONE
    next_status: ConversationStatus | None = None
    proposed_action: ActionType | None = None
    action_ready: bool = False
    suppress_outbound: bool = False
    missing_fields: tuple[str, ...] = ()
    validation_code: ValidationCode | None = None
    reason: str = ""


def _decision(
    kind: DecisionKind,
    *,
    reply: ReplyTemplate = ReplyTemplate.NONE,
    status: ConversationStatus | None = None,
    action: ActionType | None = None,
    action_ready: bool = False,
    suppress: bool = False,
    missing: tuple[str, ...] = (),
    validation: ValidationCode | None = None,
    reason: str,
) -> ConversationDecision:
    return ConversationDecision(
        kind=kind,
        reply_template=reply,
        next_status=status,
        proposed_action=action,
        action_ready=action_ready,
        suppress_outbound=suppress,
        missing_fields=missing,
        validation_code=validation,
        reason=reason,
    )


def _next_status(
    current: ConversationStatus,
    target: ConversationStatus,
    *,
    operator_release: bool = False,
    reminder_count: int = 0,
) -> ConversationStatus | None:
    """Return a canonical transition target, or None when the state graph rejects it."""

    try:
        return transition_conversation(
            current,
            target,
            operator_release=operator_release,
            reminder_count=reminder_count,
        )
    except (InvalidConversationTransition, ValueError):
        return None


def _human(
    reason: str,
    *,
    current_status: ConversationStatus,
) -> ConversationDecision:
    target = _next_status(current_status, ConversationStatus.HUMAN_QUEUE)
    return _decision(
        DecisionKind.ESCALATE_TO_HUMAN,
        reply=ReplyTemplate.HUMAN_HANDOFF,
        status=target,
        reason=reason
        if target is not None
        else f"{reason}; current state requires a separate valid transition",
    )


def _confirm_or_ready(
    context: ConversationContext,
    action: ActionType,
    reply: ReplyTemplate,
) -> ConversationDecision:
    if action not in context.allowed_actions:
        return _human(
            "action is not present in the trusted brand allowlist",
            current_status=context.status,
        )
    if not context.explicit_confirmation_recorded:
        target = _next_status(context.status, ConversationStatus.AWAITING_CONFIRMATION)
        if target is None:
            return _human(
                "current conversation state cannot enter customer confirmation",
                current_status=context.status,
            )
        return _decision(
            DecisionKind.AWAIT_CUSTOMER_CONFIRMATION,
            reply=reply,
            status=target,
            action=action,
            reason="validated proposal requires a separately recorded customer confirmation",
        )
    target = _next_status(context.status, ConversationStatus.ACTION_PENDING)
    if target is None:
        return _human(
            "customer confirmation is recorded but the canonical state transition is not valid",
            current_status=context.status,
        )
    return _decision(
        DecisionKind.ACTION_READY,
        status=target,
        action=action,
        action_ready=True,
        reason=(
            "policy checks and server-recorded confirmation passed; caller must persist "
            "the action through the accepted Phase 3B dispatcher"
        ),
    )


def _first_missing_address_reply(code: ValidationCode) -> ReplyTemplate:
    mapping = {
        ValidationCode.MISSING_ADDRESS_LINE1: ReplyTemplate.ASK_ADDRESS_LINE1,
        ValidationCode.MISSING_LANDMARK: ReplyTemplate.ASK_LANDMARK,
        ValidationCode.MISSING_CITY: ReplyTemplate.ASK_CITY,
        ValidationCode.MISSING_PINCODE: ReplyTemplate.ASK_PINCODE,
        ValidationCode.INVALID_PINCODE: ReplyTemplate.ASK_PINCODE,
    }
    return mapping.get(code, ReplyTemplate.ASK_PINCODE)


def evaluate_conversation(
    context: ConversationContext,
    extraction: ConversationExtraction | None,
    *,
    now: datetime,
) -> ConversationDecision:
    """Evaluate one turn using trusted context plus validated untrusted extraction.

    `explicit_confirmation_recorded`, consent, owner state, pincode result and
    brand allowlist must be loaded/verified by the server. They must never be
    copied from model output or request-body authorization claims.
    """

    if context.reminder_count not in (0, 1):
        raise ValueError("reminder_count must be zero or one")
    if context.refusal_clarification_count < 0:
        raise ValueError("refusal_clarification_count cannot be negative")
    if context.off_topic_redirect_count < 0:
        raise ValueError("off_topic_redirect_count cannot be negative")
    if context.minimum_confidence is not None and not 0.0 <= context.minimum_confidence <= 1.0:
        raise ValueError("minimum_confidence must be between zero and one")

    direct_stop = detect_opt_out(context.customer_message)
    model_stop = extraction is not None and extraction.intent is CustomerIntent.OPT_OUT
    consent_already_opted_out = context.customer_opted_out or context.shipment_opted_out
    if consent_already_opted_out or direct_stop or model_stop:
        # Only a literal customer STOP phrase can request the separate TMS
        # opt-out write. A model classification is sufficient to suppress
        # communication, but never sufficient to authorize an external write.
        request_tms_opt_out = (
            direct_stop
            and not consent_already_opted_out
            and context.status is not ConversationStatus.ACTION_PENDING
        )
        action_allowed = request_tms_opt_out and ActionType.OPT_OUT in context.allowed_actions
        opt_out_status = (
            context.status
            if context.status
            in {
                ConversationStatus.RESOLVED,
                ConversationStatus.CLOSED_REFUSED,
                ConversationStatus.OPTED_OUT,
            }
            else _next_status(context.status, ConversationStatus.OPTED_OUT)
        )
        return _decision(
            DecisionKind.SUPPRESS_OUTBOUND,
            reply=ReplyTemplate.OPT_OUT_ACKNOWLEDGEMENT_PENDING,
            status=opt_out_status,
            action=ActionType.OPT_OUT if request_tms_opt_out else None,
            action_ready=action_allowed,
            suppress=True,
            reason=(
                "communication suppression takes effect immediately; "
                "only an explicit customer phrase plus trusted allowlist can create "
                "a separate TMS opt-out intent; an existing pending action blocks a concurrent write"
            ),
        )

    if context.status in {
        ConversationStatus.RESOLVED,
        ConversationStatus.CLOSED_REFUSED,
        ConversationStatus.OPTED_OUT,
    }:
        return _decision(
            DecisionKind.NO_OP_TERMINAL,
            reason="terminal conversation cannot be reopened by another customer turn",
        )

    if context.human_owner_active or context.status in {
        ConversationStatus.HUMAN_QUEUE,
        ConversationStatus.HUMAN_ACTIVE,
    }:
        return _decision(
            DecisionKind.PAUSE_FOR_HUMAN,
            status=context.status,
            reason="human queue/ownership pauses automated replies, reminders and new bot actions",
        )

    if context.status is ConversationStatus.ACTION_PENDING:
        return _decision(
            DecisionKind.ACTION_IN_PROGRESS,
            status=ConversationStatus.ACTION_PENDING,
            reason="an operational action is already pending; do not create another intent",
        )

    try:
        reason = NdrReasonCode(context.reason_code)
    except ValueError:
        return _human("unsupported NDR reason code", current_status=context.status)

    # A no-reply event has no customer turn to interpret. Handle it before
    # requiring an LLM extraction so the one-reminder workflow remains usable.
    if not context.customer_has_replied:
        if context.reminder_count == 0:
            target = _next_status(
                context.status,
                ConversationStatus.REMINDER_SENT,
                reminder_count=context.reminder_count,
            )
            if target is not None:
                return _decision(
                    DecisionKind.SEND_SINGLE_REMINDER,
                    reply=ReplyTemplate.REMINDER,
                    status=target,
                    reason="one reminder is allowed before handing a no-reply case to a human",
                )
            return _human(
                "current conversation state cannot send a reminder",
                current_status=context.status,
            )
        return _human(
            "the single reminder has already been used without a customer reply",
            current_status=context.status,
        )

    if extraction is None:
        return _human(
            "no validated structured extraction is available", current_status=context.status
        )
    if extraction.prompt_injection_detected or extraction.abuse_detected or extraction.needs_human:
        return _human(
            "untrusted input was flagged for human handling", current_status=context.status
        )
    if context.minimum_confidence is None:
        return _human(
            "no accepted confidence threshold is configured", current_status=context.status
        )
    if extraction.confidence < context.minimum_confidence:
        return _human(
            "extraction confidence is below the trusted policy threshold",
            current_status=context.status,
        )

    if extraction.intent is CustomerIntent.OFF_TOPIC:
        if context.off_topic_redirect_count == 0:
            return _decision(
                DecisionKind.SAFE_REDIRECT,
                reply=ReplyTemplate.SAFE_REDIRECT,
                reason="off-topic content receives one safe redirect; it cannot create an action",
            )
        return _human(
            "off-topic content continued after the single redirect", current_status=context.status
        )
    if extraction.intent is CustomerIntent.NO_REPLY:
        if context.reminder_count == 0:
            target = _next_status(
                context.status,
                ConversationStatus.REMINDER_SENT,
                reminder_count=context.reminder_count,
            )
            if target is not None:
                return _decision(
                    DecisionKind.SEND_SINGLE_REMINDER,
                    reply=ReplyTemplate.REMINDER,
                    status=target,
                    reason="one reminder is allowed before handing a no-reply case to a human",
                )
            return _human(
                "current conversation state cannot send a reminder",
                current_status=context.status,
            )
        return _human(
            "the single reminder has already been used without a customer reply",
            current_status=context.status,
        )
    if extraction.intent is CustomerIntent.HUMAN_HELP:
        return _human(
            "customer explicitly requested human assistance", current_status=context.status
        )
    if extraction.intent is CustomerIntent.ABUSE:
        return _human(
            "abusive or unsafe interaction requires a human", current_status=context.status
        )

    if reason is NdrReasonCode.CUSTOMER_NOT_REACHABLE:
        if extraction.intent is not CustomerIntent.REATTEMPT_REQUEST:
            return _decision(
                DecisionKind.ASK_CLARIFICATION,
                reply=ReplyTemplate.ASK_AVAILABILITY,
                status=ConversationStatus.NEEDS_CLARIFICATION,
                reason="confirm customer availability before offering an operational change",
            )
        return _evaluate_reattempt(context, extraction, now=now)

    if reason is NdrReasonCode.FUTURE_DELIVERY_REQUESTED:
        if extraction.intent is not CustomerIntent.REATTEMPT_REQUEST:
            return _decision(
                DecisionKind.ASK_CLARIFICATION,
                reply=ReplyTemplate.ASK_REATTEMPT_DATE,
                status=ConversationStatus.NEEDS_CLARIFICATION,
                reason="collect a specific reattempt date and slot",
            )
        return _evaluate_reattempt(context, extraction, now=now)

    if reason is NdrReasonCode.ADDRESS_ISSUE:
        if extraction.intent is not CustomerIntent.ADDRESS_CORRECTION:
            return _decision(
                DecisionKind.ASK_CLARIFICATION,
                reply=ReplyTemplate.ASK_ADDRESS_LINE1,
                status=ConversationStatus.NEEDS_CLARIFICATION,
                missing=("address_line1", "landmark", "city", "pincode"),
                reason="collect the full required address tuple",
            )
        address = validate_address_fields(context.address_fields)
        if not address.valid:
            return _decision(
                DecisionKind.ASK_CLARIFICATION,
                reply=_first_missing_address_reply(address.code),
                status=ConversationStatus.NEEDS_CLARIFICATION,
                missing=address.missing_fields,
                validation=address.code,
                reason="address correction is missing one or more required fields",
            )
        pincode = validate_pincode_result(
            requested_pincode=context.address_fields.pincode,
            validated_pincode=context.validated_pincode,
            valid=context.pincode_valid,
            serviceable=context.pincode_serviceable,
        )
        if pincode.code is ValidationCode.PINCODE_UNVERIFIED:
            return _decision(
                DecisionKind.VALIDATE_PINCODE,
                status=ConversationStatus.NEEDS_CLARIFICATION,
                validation=pincode.code,
                reason="read-only TMS pincode validity and serviceability must be verified before proposal",
            )
        if not pincode.valid:
            return _decision(
                DecisionKind.ASK_CLARIFICATION,
                reply=ReplyTemplate.ASK_PINCODE,
                status=ConversationStatus.NEEDS_CLARIFICATION,
                missing=("pincode",),
                validation=pincode.code,
                reason="pincode is invalid or not serviceable; do not create an address action",
            )
        return _confirm_or_ready(
            context,
            ActionType.ADDRESS_CORRECTION,
            ReplyTemplate.CONFIRM_ADDRESS_CORRECTION,
        )

    if reason is NdrReasonCode.COD_NOT_READY:
        if extraction.intent is not CustomerIntent.PREPAID_INTEREST:
            return _decision(
                DecisionKind.ASK_CLARIFICATION,
                reply=ReplyTemplate.ASK_PREPAID_CHOICE,
                status=ConversationStatus.NEEDS_CLARIFICATION,
                reason="offer prepaid conversion neutrally; never pressure or promise a discount",
            )
        return _confirm_or_ready(
            context,
            ActionType.PREPAID,
            ReplyTemplate.CONFIRM_PREPAID,
        )

    if reason is NdrReasonCode.CUSTOMER_REFUSED:
        if extraction.intent not in {
            CustomerIntent.FIRM_REFUSAL,
            CustomerIntent.UNCLEAR_REFUSAL,
        }:
            return _decision(
                DecisionKind.ASK_CLARIFICATION,
                reply=ReplyTemplate.CLARIFY_REFUSAL,
                status=ConversationStatus.NEEDS_CLARIFICATION,
                reason="refusal must be distinguished from mistaken or ambiguous intent",
            )
        if context.refusal_clarification_count == 0:
            return _decision(
                DecisionKind.ASK_CLARIFICATION,
                reply=ReplyTemplate.CLARIFY_REFUSAL,
                status=ConversationStatus.NEEDS_CLARIFICATION,
                reason="clarify a refusal once before considering RTO",
            )
        if extraction.intent is CustomerIntent.UNCLEAR_REFUSAL:
            return _human(
                "refusal remains ambiguous after one clarification", current_status=context.status
            )
        return _confirm_or_ready(context, ActionType.RTO, ReplyTemplate.CONFIRM_RTO)

    return _human(
        "no deterministic policy is defined for this reason and intent",
        current_status=context.status,
    )


def _evaluate_reattempt(
    context: ConversationContext,
    extraction: ConversationExtraction,
    *,
    now: datetime,
) -> ConversationDecision:
    validation: PolicyValidation = validate_reattempt(
        extraction.fields.reattempt_date,
        extraction.fields.reattempt_slot,
        now=now,
    )
    if not validation.valid:
        reply = (
            ReplyTemplate.ASK_REATTEMPT_SLOT
            if validation.code is ValidationCode.MISSING_SLOT
            else ReplyTemplate.ASK_REATTEMPT_DATE
        )
        return _decision(
            DecisionKind.ASK_CLARIFICATION,
            reply=reply,
            status=ConversationStatus.NEEDS_CLARIFICATION,
            missing=validation.missing_fields,
            validation=validation.code,
            reason="reattempt date/slot does not satisfy the deterministic IST policy",
        )
    return _confirm_or_ready(
        context,
        ActionType.REATTEMPT,
        ReplyTemplate.CONFIRM_REATTEMPT,
    )
