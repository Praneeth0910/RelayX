"""Pure application composition for one customer conversation turn.

This processor is deliberately side-effect free apart from an explicitly
injected structured-completion provider. It never persists messages, sends
outbound communication, accesses the TMS, or dispatches an Action.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime

from app.domain.conversation import (
    ConversationExtraction,
    NdrReasonCode,
    SupportedLanguage,
)
from app.domain.enums import ConversationStatus
from app.integrations.llm.client import (
    ConversationInterpreter,
    InvalidLLMOutput,
    LLMNotConfigured,
)
from app.integrations.llm.prompt_assets import PROMPT_VERSION
from app.integrations.llm.redaction import redact_customer_text
from app.services.conversations.deterministic import extract_deterministic_reattempt
from app.services.conversations.engine import (
    ConversationContext,
    ConversationDecision,
    evaluate_conversation,
)
from app.services.conversations.policy import (
    detect_opt_out,
    detect_script,
    normalize_language,
)
from app.services.conversations.state_machine import (
    InvalidConversationTransition,
    transition_conversation,
)
from app.services.conversations.templates import render_reply


@dataclass(frozen=True, slots=True)
class ConversationTurnResult:
    """Safe result for the caller to persist/translate into a response."""

    extraction: ConversationExtraction | None
    decision: ConversationDecision
    reply_text: str
    redaction_replacements: int
    interpreter_used: bool
    prompt_version: str | None = None
    state_transition_from: ConversationStatus | None = None
    state_transition_to: ConversationStatus | None = None


def _reply_language(
    customer_text: str,
    language_hint: str | None,
    extraction: ConversationExtraction | None,
) -> SupportedLanguage:
    if extraction is not None:
        return extraction.language
    normalized = normalize_language(language_hint)
    if normalized is not None:
        return SupportedLanguage(normalized)
    script = detect_script(customer_text)
    if script == "TAMIL":
        return SupportedLanguage.TAMIL
    if script == "DEVANAGARI":
        return SupportedLanguage.HINDI
    # Latin script alone cannot distinguish English from Hinglish. Recognize
    # only narrow, explicit Roman-Hindi opt-out phrases as Hinglish.
    normalized_text = customer_text.casefold()
    if any(phrase in normalized_text for phrase in ("mat karo", "mat bhejo", "band karo")):
        return SupportedLanguage.HINGLISH
    return SupportedLanguage.ENGLISH


def process_customer_turn(
    context: ConversationContext,
    customer_text: str,
    *,
    interpreter: ConversationInterpreter,
    language_hint: str | None,
    sensitive_values: Iterable[str] = (),
    now: datetime,
    deterministic_first: bool = False,
) -> ConversationTurnResult:
    """Redact, interpret, evaluate and render one turn without external side effects.

    Exact sensitive values must come from trusted server-side records. A
    production external LLM provider must not be enabled until the deployed
    redaction/DLP layer has been independently accepted.
    """

    if not isinstance(customer_text, str):
        raise TypeError("customer_text must be a string")
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")

    turn_context = replace(context, customer_message=customer_text)
    transition_from: ConversationStatus | None = None
    transition_to: ConversationStatus | None = None
    if (
        context.customer_has_replied
        and not context.explicit_confirmation_recorded
        and not context.customer_opted_out
        and not context.shipment_opted_out
        and not detect_opt_out(customer_text)
        and context.status
        in {
            ConversationStatus.CONTACT_PENDING,
            ConversationStatus.REMINDER_SENT,
            ConversationStatus.NEEDS_CLARIFICATION,
            ConversationStatus.AWAITING_CONFIRMATION,
        }
    ):
        try:
            transition_to = transition_conversation(
                context.status,
                ConversationStatus.ACTIVE,
                reminder_count=context.reminder_count,
            )
            transition_from = context.status
            turn_context = replace(turn_context, status=transition_to)
        except InvalidConversationTransition:
            # Do not invent a recovery path. The engine will fail closed using
            # the original persisted status; the caller must resolve the state.
            transition_from = None
            transition_to = None

    skip_interpreter = (
        context.customer_opted_out
        or context.shipment_opted_out
        or context.human_owner_active
        or detect_opt_out(customer_text)
        or not context.customer_has_replied
        or context.status
        in {
            ConversationStatus.HUMAN_QUEUE,
            ConversationStatus.HUMAN_ACTIVE,
            ConversationStatus.ACTION_PENDING,
            ConversationStatus.RESOLVED,
            ConversationStatus.CLOSED_REFUSED,
            ConversationStatus.OPTED_OUT,
        }
    )

    extraction: ConversationExtraction | None = None
    replacements = 0
    interpreter_used = False

    if not skip_interpreter:
        try:
            safe_text = redact_customer_text(
                customer_text,
                sensitive_values=sensitive_values,
            )
            replacements = safe_text.replacements
            normalized_hint = normalize_language(language_hint)
            if deterministic_first and replacements == 0:
                extraction = extract_deterministic_reattempt(
                    safe_text.value,
                    language=(
                        SupportedLanguage(normalized_hint)
                        if normalized_hint is not None
                        else SupportedLanguage.ENGLISH
                    ),
                    now=now,
                )
            if extraction is None:
                extraction = interpreter.interpret(
                    customer_text=safe_text,
                    reason_code=NdrReasonCode(context.reason_code),
                    language_hint=(
                        SupportedLanguage(normalized_hint) if normalized_hint is not None else None
                    ),
                )
                # This records a completed structured interpretation, not merely
                # an attempted provider invocation. Exceptions remain false.
                interpreter_used = True
        except (LLMNotConfigured, InvalidLLMOutput, ValueError, TypeError):
            # Missing/unavailable model output is not a reason to guess. The
            # deterministic engine converts the absent extraction to escalation.
            extraction = None
        except Exception:
            # Provider failures are deliberately sanitized and fail closed.
            extraction = None

    decision = evaluate_conversation(turn_context, extraction, now=now)
    language = _reply_language(customer_text, language_hint, extraction)
    reply = render_reply(decision.reply_template, language)

    return ConversationTurnResult(
        extraction=extraction,
        decision=decision,
        reply_text=reply,
        redaction_replacements=replacements,
        interpreter_used=interpreter_used,
        prompt_version=PROMPT_VERSION if interpreter_used else None,
        state_transition_from=transition_from,
        state_transition_to=transition_to,
    )
