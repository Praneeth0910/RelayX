"""Tests for conservative TMS recovery classification."""

import pytest

from app.domain.enums import ActionStatus
from app.services.actions.recovery import (
    RECOVERY_HANDLERS,
    RecoveryContext,
    RecoveryEvent,
    classify_http_response,
    classify_transport_failure,
    decide_recovery,
)
from app.services.actions.state_machine import (
    ActionTransitionEvidence,
    InvalidActionTransition,
)


def test_recovery_registry_covers_every_event() -> None:
    assert set(RECOVERY_HANDLERS) == set(RecoveryEvent)


@pytest.mark.parametrize(
    ("status_code", "response_valid", "definitive_rejection", "expected"),
    [
        (200, True, False, RecoveryEvent.RESPONSE_ACCEPTED),
        (201, True, False, RecoveryEvent.RESPONSE_ACCEPTED),
        (200, False, False, RecoveryEvent.AMBIGUOUS_PROVIDER_RESULT),
        (400, True, True, RecoveryEvent.RESPONSE_REJECTED),
        (422, True, True, RecoveryEvent.RESPONSE_REJECTED),
        (400, True, False, RecoveryEvent.AMBIGUOUS_PROVIDER_RESULT),
        (408, True, True, RecoveryEvent.AMBIGUOUS_PROVIDER_RESULT),
        (429, True, False, RecoveryEvent.AMBIGUOUS_PROVIDER_RESULT),
        (500, True, False, RecoveryEvent.AMBIGUOUS_PROVIDER_RESULT),
        (503, True, False, RecoveryEvent.AMBIGUOUS_PROVIDER_RESULT),
        (302, True, False, RecoveryEvent.AMBIGUOUS_PROVIDER_RESULT),
    ],
)
def test_http_response_classification_is_conservative(
    status_code: int,
    response_valid: bool,
    definitive_rejection: bool,
    expected: RecoveryEvent,
) -> None:
    assert (
        classify_http_response(
            status_code,
            response_valid=response_valid,
            definitive_rejection=definitive_rejection,
        )
        is expected
    )


def test_429_requires_explicit_no_effect_and_retry_safety() -> None:
    assert (
        classify_http_response(
            429,
            endpoint_proves_no_effect=True,
            endpoint_retry_safe=True,
        )
        is RecoveryEvent.PROVEN_NOT_APPLIED
    )
    assert (
        classify_http_response(
            429,
            endpoint_proves_no_effect=True,
            endpoint_retry_safe=False,
        )
        is RecoveryEvent.AMBIGUOUS_PROVIDER_RESULT
    )


def test_transport_failure_is_always_ambiguous() -> None:
    assert classify_transport_failure() is RecoveryEvent.AMBIGUOUS_PROVIDER_RESULT


def test_ambiguous_result_moves_to_unknown_outcome() -> None:
    decision = decide_recovery(ActionStatus.DISPATCHING, RecoveryEvent.AMBIGUOUS_PROVIDER_RESULT)
    assert decision.status is ActionStatus.UNKNOWN_OUTCOME
    assert not decision.requires_human_review


def test_unknown_outcome_must_enter_reconciliation() -> None:
    decision = decide_recovery(ActionStatus.UNKNOWN_OUTCOME, RecoveryEvent.RECONCILIATION_STARTED)
    assert decision.status is ActionStatus.RECONCILING


def test_positive_reconciliation_accepts_action() -> None:
    decision = decide_recovery(ActionStatus.RECONCILING, RecoveryEvent.RECONCILIATION_CONFIRMED)
    assert decision.status is ActionStatus.ACCEPTED


def test_inconclusive_reconciliation_requires_human_review() -> None:
    decision = decide_recovery(ActionStatus.RECONCILING, RecoveryEvent.RECONCILIATION_INCONCLUSIVE)
    assert decision.status is ActionStatus.HUMAN_REVIEW
    assert decision.requires_human_review


def test_proven_no_effect_without_safe_retry_goes_to_human_review() -> None:
    decision = decide_recovery(
        ActionStatus.DISPATCHING,
        RecoveryEvent.PROVEN_NOT_APPLIED,
        context=RecoveryContext(evidence=ActionTransitionEvidence(no_effect_proven=True)),
    )
    assert decision.status is ActionStatus.HUMAN_REVIEW
    assert decision.requires_human_review


def test_proven_no_effect_with_safe_same_request_schedules_retry() -> None:
    decision = decide_recovery(
        ActionStatus.DISPATCHING,
        RecoveryEvent.PROVEN_NOT_APPLIED,
        context=RecoveryContext(
            evidence=ActionTransitionEvidence(
                no_effect_proven=True,
                endpoint_retry_safe=True,
                same_idempotency_key=True,
                same_payload=True,
            )
        ),
    )
    assert decision.status is ActionStatus.RETRY_SCHEDULED


def test_human_retry_needs_approval_even_if_endpoint_is_safe() -> None:
    with pytest.raises(InvalidActionTransition):
        decide_recovery(
            ActionStatus.HUMAN_REVIEW,
            RecoveryEvent.HUMAN_APPROVED_RETRY,
            context=RecoveryContext(
                evidence=ActionTransitionEvidence(
                    no_effect_proven=True,
                    endpoint_retry_safe=True,
                    same_idempotency_key=True,
                    same_payload=True,
                )
            ),
        )
