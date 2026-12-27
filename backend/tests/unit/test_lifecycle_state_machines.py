"""Contract tests for canonical conversation and action lifecycle guards."""

import pytest
from app.db.models import ACTION_STATUSES, CONVERSATION_STATUSES
from app.domain.enums import ActionStatus, ConversationStatus
from app.services.actions.state_machine import (
    ActionTransitionEvidence,
    InvalidActionTransition,
    transition_action,
)
from app.services.conversations.state_machine import (
    InvalidConversationTransition,
    transition_conversation,
)


def test_domain_conversation_statuses_match_database_contract() -> None:
    assert {status.value for status in ConversationStatus} == set(CONVERSATION_STATUSES)


def test_domain_action_statuses_match_database_contract() -> None:
    assert {status.value for status in ActionStatus} == set(ACTION_STATUSES)


def test_address_safety_escalation_is_allowed_before_interpretation() -> None:
    for status in (
        ConversationStatus.NDR_RECEIVED,
        ConversationStatus.CONTACT_PENDING,
        ConversationStatus.ACTIVE,
        ConversationStatus.REMINDER_SENT,
        ConversationStatus.NEEDS_CLARIFICATION,
        ConversationStatus.AWAITING_CONFIRMATION,
        ConversationStatus.ACTION_PENDING,
    ):
        assert (
            transition_conversation(status, ConversationStatus.HUMAN_QUEUE)
            is ConversationStatus.HUMAN_QUEUE
        )


def test_customer_confirmation_path_reaches_action_pending() -> None:
    status = transition_conversation(
        ConversationStatus.NDR_RECEIVED, ConversationStatus.CONTACT_PENDING
    )
    status = transition_conversation(status, ConversationStatus.ACTIVE)
    status = transition_conversation(status, ConversationStatus.AWAITING_CONFIRMATION)
    status = transition_conversation(status, ConversationStatus.ACTION_PENDING)
    assert status is ConversationStatus.ACTION_PENDING


def test_only_one_reminder_is_allowed() -> None:
    with pytest.raises(InvalidConversationTransition, match="one reminder"):
        transition_conversation(
            ConversationStatus.CONTACT_PENDING,
            ConversationStatus.REMINDER_SENT,
            reminder_count=1,
        )


def test_reminder_count_cannot_be_negative() -> None:
    with pytest.raises(ValueError, match="cannot be negative"):
        transition_conversation(
            ConversationStatus.CONTACT_PENDING,
            ConversationStatus.REMINDER_SENT,
            reminder_count=-1,
        )


def test_human_takeover_requires_explicit_release() -> None:
    with pytest.raises(InvalidConversationTransition, match="explicit operator release"):
        transition_conversation(ConversationStatus.HUMAN_ACTIVE, ConversationStatus.ACTIVE)

    assert (
        transition_conversation(
            ConversationStatus.HUMAN_ACTIVE,
            ConversationStatus.ACTIVE,
            operator_release=True,
        )
        is ConversationStatus.ACTIVE
    )


def test_opt_out_is_safety_exit_from_every_non_terminal_state() -> None:
    for status in ConversationStatus:
        if status in {
            ConversationStatus.RESOLVED,
            ConversationStatus.CLOSED_REFUSED,
            ConversationStatus.OPTED_OUT,
        }:
            continue
        assert transition_conversation(status, ConversationStatus.OPTED_OUT) is (
            ConversationStatus.OPTED_OUT
        )


def test_terminal_conversation_cannot_be_reopened() -> None:
    with pytest.raises(InvalidConversationTransition, match="terminal"):
        transition_conversation(ConversationStatus.RESOLVED, ConversationStatus.ACTIVE)


def test_repeated_conversation_transition_is_idempotent_noop() -> None:
    assert (
        transition_conversation(ConversationStatus.OPTED_OUT, ConversationStatus.OPTED_OUT)
        is ConversationStatus.OPTED_OUT
    )


def test_unknown_outcome_requires_reconciliation_before_acceptance() -> None:
    with pytest.raises(InvalidActionTransition, match="not allowed"):
        transition_action(
            ActionStatus.UNKNOWN_OUTCOME,
            ActionStatus.ACCEPTED,
            evidence=ActionTransitionEvidence(positive_provider_evidence=True),
        )

    assert (
        transition_action(ActionStatus.UNKNOWN_OUTCOME, ActionStatus.RECONCILING)
        is ActionStatus.RECONCILING
    )


def test_action_acceptance_requires_positive_provider_evidence() -> None:
    with pytest.raises(InvalidActionTransition, match="positive provider evidence"):
        transition_action(ActionStatus.DISPATCHING, ActionStatus.ACCEPTED)

    assert (
        transition_action(
            ActionStatus.DISPATCHING,
            ActionStatus.ACCEPTED,
            evidence=ActionTransitionEvidence(positive_provider_evidence=True),
        )
        is ActionStatus.ACCEPTED
    )


def test_rejection_requires_definitive_provider_evidence() -> None:
    with pytest.raises(InvalidActionTransition, match="definitive"):
        transition_action(ActionStatus.DISPATCHING, ActionStatus.REJECTED)

    assert (
        transition_action(
            ActionStatus.DISPATCHING,
            ActionStatus.REJECTED,
            evidence=ActionTransitionEvidence(definitive_rejection=True),
        )
        is ActionStatus.REJECTED
    )


def test_retry_requires_proven_no_effect_and_same_immutable_request() -> None:
    unsafe = ActionTransitionEvidence(
        no_effect_proven=True,
        endpoint_retry_safe=True,
        same_idempotency_key=True,
        same_payload=False,
    )
    with pytest.raises(InvalidActionTransition, match="identical action data"):
        transition_action(
            ActionStatus.DISPATCHING,
            ActionStatus.RETRY_SCHEDULED,
            evidence=unsafe,
        )

    safe = ActionTransitionEvidence(
        no_effect_proven=True,
        endpoint_retry_safe=True,
        same_idempotency_key=True,
        same_payload=True,
    )
    assert (
        transition_action(
            ActionStatus.DISPATCHING,
            ActionStatus.RETRY_SCHEDULED,
            evidence=safe,
        )
        is ActionStatus.RETRY_SCHEDULED
    )


def test_scheduled_retry_must_reuse_same_action_identity() -> None:
    with pytest.raises(InvalidActionTransition, match="same idempotency key"):
        transition_action(ActionStatus.RETRY_SCHEDULED, ActionStatus.DISPATCHING)

    assert (
        transition_action(
            ActionStatus.RETRY_SCHEDULED,
            ActionStatus.DISPATCHING,
            evidence=ActionTransitionEvidence(
                same_idempotency_key=True,
                same_payload=True,
            ),
        )
        is ActionStatus.DISPATCHING
    )


def test_manual_retry_requires_human_approval_and_safe_evidence() -> None:
    evidence = ActionTransitionEvidence(
        no_effect_proven=True,
        endpoint_retry_safe=True,
        same_idempotency_key=True,
        same_payload=True,
    )
    with pytest.raises(InvalidActionTransition, match="human approval"):
        transition_action(
            ActionStatus.HUMAN_REVIEW,
            ActionStatus.RETRY_SCHEDULED,
            evidence=evidence,
        )

    assert (
        transition_action(
            ActionStatus.HUMAN_REVIEW,
            ActionStatus.RETRY_SCHEDULED,
            evidence=ActionTransitionEvidence(
                no_effect_proven=True,
                endpoint_retry_safe=True,
                same_idempotency_key=True,
                same_payload=True,
                human_approved=True,
            ),
        )
        is ActionStatus.RETRY_SCHEDULED
    )


def test_pending_action_can_be_marked_unknown_after_prior_permitted_attempt() -> None:
    assert (
        transition_action(ActionStatus.PENDING, ActionStatus.UNKNOWN_OUTCOME)
        is ActionStatus.UNKNOWN_OUTCOME
    )


def test_scheduled_retry_can_return_to_unknown_if_result_is_ambiguous() -> None:
    assert (
        transition_action(
            ActionStatus.RETRY_SCHEDULED,
            ActionStatus.UNKNOWN_OUTCOME,
        )
        is ActionStatus.UNKNOWN_OUTCOME
    )
