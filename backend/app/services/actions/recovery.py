"""Deterministic recovery classification for TMS action outcomes.

Ambiguous outcomes are never automatically retried. Provider-specific no-effect,
rejection, and idempotency guarantees must be supplied as explicit evidence.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from app.domain.enums import ActionStatus
from app.services.actions.state_machine import (
    ActionTransitionEvidence,
    transition_action,
)


class RecoveryEvent(StrEnum):
    RESPONSE_ACCEPTED = "RESPONSE_ACCEPTED"
    RESPONSE_REJECTED = "RESPONSE_REJECTED"
    AMBIGUOUS_PROVIDER_RESULT = "AMBIGUOUS_PROVIDER_RESULT"
    PROVEN_NOT_APPLIED = "PROVEN_NOT_APPLIED"
    RECONCILIATION_STARTED = "RECONCILIATION_STARTED"
    RECONCILIATION_CONFIRMED = "RECONCILIATION_CONFIRMED"
    RECONCILIATION_INCONCLUSIVE = "RECONCILIATION_INCONCLUSIVE"
    RETRY_BUDGET_EXHAUSTED = "RETRY_BUDGET_EXHAUSTED"
    HUMAN_APPROVED_RETRY = "HUMAN_APPROVED_RETRY"


@dataclass(frozen=True, slots=True)
class RecoveryDecision:
    status: ActionStatus
    reason: str
    requires_human_review: bool = False


@dataclass(frozen=True, slots=True)
class RecoveryContext:
    evidence: ActionTransitionEvidence = ActionTransitionEvidence()


RecoveryHandler = Callable[[ActionStatus, RecoveryContext], RecoveryDecision]


def _move(
    target: ActionStatus,
    reason: str,
    *,
    requires_human_review: bool = False,
    evidence: ActionTransitionEvidence | None = None,
) -> RecoveryHandler:
    def handler(current: ActionStatus, context: RecoveryContext) -> RecoveryDecision:
        next_status = transition_action(
            current,
            target,
            evidence=evidence if evidence is not None else context.evidence,
        )
        return RecoveryDecision(
            status=next_status,
            reason=reason,
            requires_human_review=requires_human_review,
        )

    return handler


def _retry_or_review(current: ActionStatus, context: RecoveryContext) -> RecoveryDecision:
    if not context.evidence.safe_to_retry:
        next_status = transition_action(current, ActionStatus.HUMAN_REVIEW)
        return RecoveryDecision(
            status=next_status,
            reason="no-effect evidence or endpoint-specific retry safety is insufficient",
            requires_human_review=True,
        )

    next_status = transition_action(
        current,
        ActionStatus.RETRY_SCHEDULED,
        evidence=context.evidence,
    )
    return RecoveryDecision(
        status=next_status,
        reason="retry is safe with the same immutable action identity",
    )


def _human_retry(current: ActionStatus, context: RecoveryContext) -> RecoveryDecision:
    proof = context.evidence
    if not proof.safe_to_retry:
        next_status = transition_action(current, ActionStatus.HUMAN_REVIEW)
        return RecoveryDecision(
            status=next_status,
            reason="manual retry lacks endpoint-specific safety evidence",
            requires_human_review=True,
        )

    # HUMAN_APPROVED_RETRY is an explicit event. A missing approval must be
    # rejected by the canonical transition guard, not treated as a no-op.
    next_status = transition_action(current, ActionStatus.RETRY_SCHEDULED, evidence=proof)
    return RecoveryDecision(
        status=next_status,
        reason="authorized operator approved a proven-safe same-key retry",
    )


RECOVERY_HANDLERS: Mapping[RecoveryEvent, RecoveryHandler] = MappingProxyType(
    {
        RecoveryEvent.RESPONSE_ACCEPTED: _move(
            ActionStatus.ACCEPTED,
            "validated provider acknowledgement",
            evidence=ActionTransitionEvidence(positive_provider_evidence=True),
        ),
        RecoveryEvent.RESPONSE_REJECTED: _move(
            ActionStatus.REJECTED,
            "definitive provider business or validation rejection",
            evidence=ActionTransitionEvidence(definitive_rejection=True),
        ),
        RecoveryEvent.AMBIGUOUS_PROVIDER_RESULT: _move(
            ActionStatus.UNKNOWN_OUTCOME,
            "provider may have applied the write; reconcile before any retry",
        ),
        RecoveryEvent.PROVEN_NOT_APPLIED: _retry_or_review,
        RecoveryEvent.RECONCILIATION_STARTED: _move(
            ActionStatus.RECONCILING,
            "authoritative provider reconciliation started",
        ),
        RecoveryEvent.RECONCILIATION_CONFIRMED: _move(
            ActionStatus.ACCEPTED,
            "endpoint-specific positive reconciliation evidence recorded",
            evidence=ActionTransitionEvidence(positive_provider_evidence=True),
        ),
        RecoveryEvent.RECONCILIATION_INCONCLUSIVE: _move(
            ActionStatus.HUMAN_REVIEW,
            "provider evidence is incomplete, stale, or uncorrelated",
            requires_human_review=True,
        ),
        RecoveryEvent.RETRY_BUDGET_EXHAUSTED: _move(
            ActionStatus.HUMAN_REVIEW,
            "bounded retry budget exhausted",
            requires_human_review=True,
        ),
        RecoveryEvent.HUMAN_APPROVED_RETRY: _human_retry,
    }
)


def decide_recovery(
    current: ActionStatus | str,
    event: RecoveryEvent | str,
    *,
    context: RecoveryContext | None = None,
) -> RecoveryDecision:
    """Apply the recovery registry and validate the resulting transition."""
    current_status = ActionStatus(current)
    recovery_event = RecoveryEvent(event)
    return RECOVERY_HANDLERS[recovery_event](current_status, context or RecoveryContext())


def classify_http_response(
    status_code: int,
    *,
    response_valid: bool = True,
    definitive_rejection: bool = False,
    endpoint_proves_no_effect: bool = False,
    endpoint_retry_safe: bool = False,
) -> RecoveryEvent:
    """Classify without inferring semantics from HTTP status alone.

    A 2xx must pass endpoint response-schema validation. A 4xx is only
    definitive when the endpoint contract establishes that it rejected the
    business operation without applying it. 408/425/429 remain ambiguous
    unless the 429-specific no-effect and retry proof is supplied.
    """
    if 200 <= status_code < 300:
        return (
            RecoveryEvent.RESPONSE_ACCEPTED
            if response_valid
            else RecoveryEvent.AMBIGUOUS_PROVIDER_RESULT
        )
    if status_code == 429:
        if endpoint_proves_no_effect and endpoint_retry_safe:
            return RecoveryEvent.PROVEN_NOT_APPLIED
        return RecoveryEvent.AMBIGUOUS_PROVIDER_RESULT
    if 400 <= status_code < 500 and status_code not in {408, 425} and definitive_rejection:
        return RecoveryEvent.RESPONSE_REJECTED
    return RecoveryEvent.AMBIGUOUS_PROVIDER_RESULT


def classify_transport_failure() -> RecoveryEvent:
    """A timeout/reset is ambiguous because the provider may have committed."""
    return RecoveryEvent.AMBIGUOUS_PROVIDER_RESULT
