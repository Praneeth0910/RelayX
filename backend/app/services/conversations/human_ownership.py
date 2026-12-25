"""Tenant-scoped human ownership transitions.

These are transaction-local application services, not HTTP endpoints. Callers
must use the accepted operator principal and an active get_operator_session
transaction. HTTP takeover/release remains unavailable until request
idempotency is backed by persisted key/hash replay semantics.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.operator_auth import OperatorPermission, OperatorPrincipal
from app.db.models import Action, AuditEvent, Conversation, HumanIntervention
from app.domain.enums import ActionStatus, ConversationStatus
from app.services.conversations.state_machine import (
    InvalidConversationTransition,
    transition_conversation,
)

ACTIVE_INTERVENTION_STATUS = "ACTIVE"
RELEASED_INTERVENTION_STATUS = "RELEASED"

DISPATCHING_ACTION_STATUSES = frozenset({ActionStatus.DISPATCHING.value})
RELEASE_BLOCKING_ACTION_STATUSES = frozenset(
    {
        ActionStatus.DISPATCHING.value,
        ActionStatus.UNKNOWN_OUTCOME.value,
        ActionStatus.RECONCILING.value,
        ActionStatus.HUMAN_REVIEW.value,
    }
)


class HumanTakeoverReason(StrEnum):
    CUSTOMER_REQUEST = "CUSTOMER_REQUEST"
    NO_REPLY = "NO_REPLY"
    LOW_CONFIDENCE = "LOW_CONFIDENCE"
    REPEATED_TMS_FAILURE = "REPEATED_TMS_FAILURE"
    COMPLAINT_OR_ABUSE = "COMPLAINT_OR_ABUSE"
    COMPLEX_CASE = "COMPLEX_CASE"
    OTHER = "OTHER"


class HumanReleaseReason(StrEnum):
    OPERATOR_RELEASED = "OPERATOR_RELEASED"


class HumanOwnershipError(RuntimeError):
    """Base class for safe human-ownership transition conflicts."""


class ConversationNotFound(HumanOwnershipError):
    """The conversation is absent from the verified operator tenant."""


class HumanClaimConflict(HumanOwnershipError):
    """The conversation cannot be claimed in its current authoritative state."""


class HumanReleaseConflict(HumanOwnershipError):
    """The conversation cannot be released by this operator in its current state."""


class ActionRequiresHumanReview(HumanReleaseConflict):
    """An ambiguous or active Action prevents a return to automation."""


@dataclass(frozen=True, slots=True)
class HumanOwnershipResult:
    conversation_id: UUID
    status: ConversationStatus
    human_owner_id: str | None
    intervention_id: UUID
    intervention_status: str
    reason_code: str
    released_at: datetime | None = None


def _require_transaction_tenant(session: Session, tenant_id: UUID) -> None:
    if not session.in_transaction():
        raise RuntimeError("human ownership operation requires an active transaction")
    bound_tenant = session.execute(
        text("SELECT NULLIF(current_setting('relayx.tenant_id', true), '')")
    ).scalar_one_or_none()
    if bound_tenant != str(tenant_id):
        raise PermissionError("operator tenant differs from transaction RLS context")


def _require_operator(
    principal: OperatorPrincipal,
    permission: OperatorPermission,
) -> str:
    if not isinstance(principal, OperatorPrincipal):
        raise TypeError("principal must be a verified OperatorPrincipal")
    if permission not in principal.permissions:
        raise PermissionError("operator permission denied")
    subject = principal.subject
    if (
        not isinstance(subject, str)
        or not subject
        or subject != subject.strip()
        or len(subject) > 160
    ):
        raise ValueError("operator subject must contain 1 to 160 non-whitespace characters")
    return subject


def _lock_conversation(
    session: Session,
    tenant_id: UUID,
    conversation_id: UUID,
) -> Conversation:
    conversation = session.scalar(
        select(Conversation)
        .where(
            Conversation.tenant_id == tenant_id,
            Conversation.id == conversation_id,
        )
        .with_for_update()
    )
    if conversation is None:
        raise ConversationNotFound("Conversation not found")
    return conversation


def _lock_active_interventions(
    session: Session,
    tenant_id: UUID,
    conversation_id: UUID,
) -> list[HumanIntervention]:
    return list(
        session.scalars(
            select(HumanIntervention)
            .where(
                HumanIntervention.tenant_id == tenant_id,
                HumanIntervention.conversation_id == conversation_id,
                HumanIntervention.status == ACTIVE_INTERVENTION_STATUS,
            )
            .order_by(HumanIntervention.created_at.asc(), HumanIntervention.id.asc())
            .with_for_update()
        ).all()
    )


def _lock_actions(
    session: Session,
    tenant_id: UUID,
    conversation_id: UUID,
    statuses: frozenset[str],
) -> list[Action]:
    return list(
        session.scalars(
            select(Action)
            .where(
                Action.tenant_id == tenant_id,
                Action.conversation_id == conversation_id,
                Action.status.in_(statuses),
            )
            .order_by(Action.created_at.asc(), Action.id.asc())
            .with_for_update()
        ).all()
    )


def _coerce_takeover_reason(reason: HumanTakeoverReason | str) -> HumanTakeoverReason:
    try:
        return HumanTakeoverReason(reason)
    except (TypeError, ValueError) as exc:
        raise ValueError("unsupported human takeover reason code") from exc


def takeover_conversation(
    session: Session,
    principal: OperatorPrincipal,
    conversation_id: UUID,
    reason: HumanTakeoverReason | str,
    *,
    correlation_id: UUID | None = None,
) -> HumanOwnershipResult:
    """Claim a HUMAN_QUEUE conversation and append intervention/audit atomically.

    The caller owns the outer transaction. Lock order is Conversation first,
    then active HumanIntervention rows, then Action rows. The action dispatcher
    uses the same Conversation-before-Action ordering before it can create a
    new permit, so either the operator claim wins or dispatch wins and the
    claim is rejected while a TMS request is already in flight.
    """

    subject = _require_operator(principal, OperatorPermission.CONVERSATION_TAKEOVER)
    _require_transaction_tenant(session, principal.tenant_id)
    reason_code = _coerce_takeover_reason(reason)

    conversation = _lock_conversation(session, principal.tenant_id, conversation_id)
    if (
        conversation.status != ConversationStatus.HUMAN_QUEUE.value
        or conversation.human_owner_id is not None
    ):
        raise HumanClaimConflict("conversation is not available for human takeover")

    active_interventions = _lock_active_interventions(
        session,
        principal.tenant_id,
        conversation_id,
    )
    if active_interventions:
        raise HumanClaimConflict("conversation already has an active human intervention")

    dispatching_actions = _lock_actions(
        session,
        principal.tenant_id,
        conversation_id,
        DISPATCHING_ACTION_STATUSES,
    )
    if dispatching_actions:
        raise HumanClaimConflict("an action is currently dispatching")

    try:
        next_status = transition_conversation(
            conversation.status,
            ConversationStatus.HUMAN_ACTIVE,
            reminder_count=conversation.reminder_count,
        )
    except InvalidConversationTransition as exc:
        raise HumanClaimConflict("conversation cannot enter human-active state") from exc

    intervention_id = uuid4()
    previous_status = conversation.status
    conversation.status = next_status.value
    conversation.human_owner_id = subject
    intervention = HumanIntervention(
        id=intervention_id,
        tenant_id=principal.tenant_id,
        conversation_id=conversation_id,
        owner_id=subject,
        reason=reason_code.value,
        status=ACTIVE_INTERVENTION_STATUS,
    )
    session.add(intervention)
    session.flush()
    # The persisted intervention creation time is the authoritative takeover
    # operation timestamp; mirror it on Conversation for the v1 response.
    conversation.updated_at = intervention.created_at

    session.add(
        AuditEvent(
            tenant_id=principal.tenant_id,
            actor_type="OPERATOR",
            actor_id=subject,
            entity_type="CONVERSATION",
            entity_id=conversation_id,
            event_type="CONVERSATION_TAKEOVER",
            before_redacted={
                "status": previous_status,
                "human_owner_present": False,
            },
            after_redacted={
                "status": ConversationStatus.HUMAN_ACTIVE.value,
                "human_owner_present": True,
                "intervention_id": str(intervention_id),
                "reason_code": reason_code.value,
            },
            correlation_id=correlation_id,
        )
    )
    session.flush()

    return HumanOwnershipResult(
        conversation_id=conversation_id,
        status=ConversationStatus.HUMAN_ACTIVE,
        human_owner_id=subject,
        intervention_id=intervention_id,
        intervention_status=ACTIVE_INTERVENTION_STATUS,
        reason_code=reason_code.value,
    )


def release_conversation(
    session: Session,
    principal: OperatorPrincipal,
    conversation_id: UUID,
    reason: HumanReleaseReason | str = HumanReleaseReason.OPERATOR_RELEASED,
    *,
    correlation_id: UUID | None = None,
) -> HumanOwnershipResult:
    """Release a human-owned conversation only after ambiguous Actions are clear.

    The caller owns the outer transaction. Conversation and intervention/audit
    changes are committed together by the request transaction; this service
    never commits or starts a nested transaction.
    """

    subject = _require_operator(principal, OperatorPermission.CONVERSATION_RELEASE)
    _require_transaction_tenant(session, principal.tenant_id)
    try:
        reason_code = HumanReleaseReason(reason)
    except (TypeError, ValueError) as exc:
        raise ValueError("unsupported human release reason code") from exc

    conversation = _lock_conversation(session, principal.tenant_id, conversation_id)
    if (
        conversation.status != ConversationStatus.HUMAN_ACTIVE.value
        or conversation.human_owner_id != subject
    ):
        raise HumanReleaseConflict("conversation is not actively owned by this operator")

    active_interventions = _lock_active_interventions(
        session,
        principal.tenant_id,
        conversation_id,
    )
    if len(active_interventions) != 1 or active_interventions[0].owner_id != subject:
        raise HumanReleaseConflict("active human intervention does not match conversation owner")

    blocking_actions = _lock_actions(
        session,
        principal.tenant_id,
        conversation_id,
        RELEASE_BLOCKING_ACTION_STATUSES,
    )
    if blocking_actions:
        raise ActionRequiresHumanReview("an unresolved action prevents return to automation")

    try:
        next_status = transition_conversation(
            conversation.status,
            ConversationStatus.ACTIVE,
            reminder_count=conversation.reminder_count,
            operator_release=True,
        )
    except InvalidConversationTransition as exc:
        raise HumanReleaseConflict("conversation cannot be released to automation") from exc

    intervention = active_interventions[0]
    previous_owner = conversation.human_owner_id
    previous_status = conversation.status
    conversation.status = next_status.value
    conversation.human_owner_id = None
    intervention.status = RELEASED_INTERVENTION_STATUS
    intervention.resolution_note_redacted = reason_code.value
    released_at = session.scalar(select(func.clock_timestamp()))
    if released_at is None:
        raise RuntimeError("database release timestamp is unavailable")
    intervention.resolved_at = released_at
    conversation.updated_at = released_at

    session.add(
        AuditEvent(
            tenant_id=principal.tenant_id,
            actor_type="OPERATOR",
            actor_id=subject,
            entity_type="CONVERSATION",
            entity_id=conversation_id,
            event_type="CONVERSATION_RELEASE",
            before_redacted={
                "status": previous_status,
                "human_owner_present": previous_owner is not None,
                "intervention_id": str(intervention.id),
            },
            after_redacted={
                "status": ConversationStatus.ACTIVE.value,
                "human_owner_present": False,
                "intervention_id": str(intervention.id),
                "reason_code": reason_code.value,
            },
            correlation_id=correlation_id,
        )
    )
    session.flush()

    return HumanOwnershipResult(
        conversation_id=conversation_id,
        status=ConversationStatus.ACTIVE,
        human_owner_id=None,
        intervention_id=intervention.id,
        intervention_status=RELEASED_INTERVENTION_STATUS,
        reason_code=reason_code.value,
        released_at=released_at,
    )
