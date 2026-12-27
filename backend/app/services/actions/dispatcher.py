"""Durable, tenant-scoped action dispatch primitives (ADR-002).

All database state is committed before the executor is called. A committed
permit is never recreated merely because its lease expires. Ambiguous outcomes
remain UNKNOWN_OUTCOME until a correlated reconciliation or human disposition
provides endpoint-specific evidence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.db.models import (
    Action,
    ActionAttempt,
    ActionAttemptEvent,
    ActionDispatchPermit,
    AuditEvent,
    Brand,
    Conversation,
    CustomerCommunicationSuppression,
    OutboxEvent,
    Shipment,
    ShipmentTimelineEvent,
    Tenant,
)
from app.domain.enums import ActionStatus, ActionType
from app.services.actions.conflicts import actions_conflict, is_action_effect_active
from app.services.actions.state_machine import (
    ActionTransitionEvidence,
    transition_action,
)
from app.services.actions.write_controls import (
    WriteControlSnapshot,
    WriteMode,
    evaluate_write_controls,
)

ACTION_DISPATCH_EVENT = "TMS_ACTION_DISPATCH"
DISPATCH_LEASE_TTL = timedelta(seconds=30)
CONFLICT_RECHECK_DELAY = timedelta(seconds=15)
ACTIVE_UNKNOWN_STATUSES = frozenset(
    {
        ActionStatus.DISPATCHING.value,
        ActionStatus.UNKNOWN_OUTCOME.value,
        ActionStatus.RECONCILING.value,
        ActionStatus.HUMAN_REVIEW.value,
    }
)
FINAL_RESULT_STATUSES = frozenset(
    {
        ActionStatus.ACCEPTED.value,
        ActionStatus.REJECTED.value,
        ActionStatus.UNKNOWN_OUTCOME.value,
        ActionStatus.HUMAN_REVIEW.value,
    }
)
HUMAN_CONTROLLED_CONVERSATION_STATUSES = frozenset({"HUMAN_QUEUE", "HUMAN_ACTIVE"})
SAFE_EVIDENCE_KEYS = frozenset(
    {
        "provider_acknowledged",
        "provider_status",
        "next_attempt_date",
        "next_attempt_slot",
        "payment_mode",
        "payment_link_ref",
        "opted_out",
        "address_update_acknowledged",
        "response_sha256",
        "correlation_ref",
        "event_type",
        "event_fresh",
        "exact_match",
        "provider_no_effect",
        "endpoint_retry_safe",
        "same_idempotency_key",
        "same_payload",
        "human_approved",
        "evidence_source",
        "result_status",
        "reason_code",
    }
)


class DispatchClaimStatus(StrEnum):
    CLAIMED = "CLAIMED"
    EMPTY = "EMPTY"
    WRITES_DISABLED = "WRITES_DISABLED"
    BLOCKED_BY_CONFLICT = "BLOCKED_BY_CONFLICT"
    NEEDS_RECONCILIATION = "NEEDS_RECONCILIATION"
    ACTION_NOT_READY = "ACTION_NOT_READY"


class DispatchRecordStatus(StrEnum):
    RECORDED = "RECORDED"
    STALE_RESULT = "STALE_RESULT"


class ActionDispatchError(RuntimeError):
    """Base class for durable dispatch errors."""


class ActionIntentError(ActionDispatchError):
    """A logical action cannot be durably enqueued."""


class ActionLeaseError(ActionDispatchError):
    """A dispatch lease or one-shot permit is invalid."""


class ActionPreparationError(ActionDispatchError):
    """The action could not be prepared before any provider request was sent."""


@dataclass(frozen=True, slots=True)
class ActionDispatchLease:
    """Immutable handoff from the claim transaction to the external executor."""

    tenant_id: UUID
    outbox_id: UUID
    action_id: UUID
    shipment_id: UUID
    action_type: ActionType
    idempotency_key: str
    idempotency_key_version: int | None
    payload_hash: bytes
    payload_ciphertext: bytes
    payload_key_ref: str
    payload_key_version: int | None
    awb_ciphertext: bytes
    awb_lookup_hmac: bytes
    authorization_evidence_redacted: dict[str, Any]
    attempt_id: UUID
    permit_id: UUID
    attempt_no: int
    worker_id: str
    fencing_token: int
    action_version: int
    action_updated_at: datetime
    lease_expires_at: datetime


@dataclass(frozen=True, slots=True)
class ActionDispatchClaim:
    status: DispatchClaimStatus
    lease: ActionDispatchLease | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class ActionExecutionResult:
    """Sanitized result returned by the executor; never include raw provider JSON."""

    status: ActionStatus
    provider_acknowledged: bool = False
    definitive_rejection: bool = False
    http_status: int | None = None
    error_class: str | None = None
    response_hash: bytes | None = None
    evidence_redacted: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class ActionDispatchRun:
    status: str
    action_id: UUID | None = None
    action_status: ActionStatus | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class ReconciliationProof:
    """Evidence required before a human-authorized same-key retry."""

    provider_no_effect: bool
    endpoint_retry_safe: bool
    same_idempotency_key: bool
    same_payload: bool
    event_fresh: bool
    exact_match: bool
    evidence_source: str
    human_approved: bool


@dataclass(frozen=True, slots=True)
class ActionIntentResult:
    action_id: UUID
    outbox_id: UUID | None
    deduplicated: bool


def _require_transaction_tenant(session: Session, tenant_id: UUID) -> None:
    if not session.in_transaction():
        raise RuntimeError("action dispatch operation requires an active transaction")
    bound = session.execute(
        text("SELECT NULLIF(current_setting('relayx.tenant_id', true), '')")
    ).scalar_one_or_none()
    if bound != str(tenant_id):
        raise PermissionError("action dispatch tenant differs from transaction RLS context")


def _brand_allowed_actions(
    session: Session,
    tenant_id: UUID,
    brand_id: UUID,
) -> frozenset[ActionType]:
    """Read the current tenant-scoped brand allowlist; malformed values fail closed."""
    brand = session.scalar(
        select(Brand).where(
            Brand.tenant_id == tenant_id,
            Brand.id == brand_id,
        )
    )
    if brand is None or not isinstance(brand.allowed_actions, list):
        return frozenset()
    allowed: set[ActionType] = set()
    for value in brand.allowed_actions:
        try:
            allowed.add(ActionType(value))
        except (TypeError, ValueError):
            continue
    return frozenset(allowed)


def _tenant_write_enabled(session: Session, tenant_id: UUID) -> bool:
    """Tenant write toggle defaults to false and accepts only a literal boolean."""
    tenant = session.scalar(select(Tenant).where(Tenant.id == tenant_id))
    return (
        tenant is not None
        and isinstance(tenant.config, dict)
        and tenant.config.get("tms_writes_enabled") is True
    )


def _resolve_now(session: Session, supplied: datetime | None) -> datetime:
    value = supplied if supplied is not None else session.scalar(select(func.clock_timestamp()))
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("now must be a timezone-aware datetime")
    return value.astimezone(UTC)


def _validate_worker_id(worker_id: str) -> str:
    if not isinstance(worker_id, str):
        raise TypeError("worker_id must be a string")
    value = worker_id.strip()
    if not value or len(value) > 160:
        raise ValueError("worker_id must contain 1 to 160 non-whitespace characters")
    return value


def _sanitize_evidence(value: dict[str, Any] | None) -> dict[str, Any]:
    """Keep only a tiny allowlist of non-PII evidence fields."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise TypeError("evidence_redacted must be a dictionary")
    safe: dict[str, Any] = {}
    for key, item in value.items():
        if key not in SAFE_EVIDENCE_KEYS:
            continue
        if isinstance(item, str):
            if len(item) > 240:
                continue
            safe[key] = item
        elif isinstance(item, (bool, int)) or item is None:
            safe[key] = item
    return safe


def _bypasses_human_ownership_and_brand_enqueue_gates(action_type: ActionType) -> bool:
    """Allow durable customer STOP intents despite ordinary interaction gates.

    The dispatcher worker's global, tenant, dry-run and live brand controls
    still govern any external TMS write; this exception only permits recording
    the irreversible opt-out intent and claiming it past human ownership.
    """
    return action_type is ActionType.OPT_OUT


def enqueue_action_intent(
    session: Session,
    action: Action,
    *,
    now: datetime | None = None,
) -> ActionIntentResult:
    """Persist a validated Action and its dispatch outbox row in one transaction.

    The caller must construct the Action only after explicit operational
    authorization and deterministic policy validation. This function verifies
    required immutable identity fields and enforces opt-out deduplication.
    """
    if not isinstance(action, Action):
        raise TypeError("action must be an Action ORM instance")
    if not session.in_transaction():
        raise RuntimeError("action and outbox must be created in one transaction")
    _require_transaction_tenant(session, action.tenant_id)
    if action.status != ActionStatus.PENDING.value:
        raise ActionIntentError("new actions must begin in PENDING")
    if (
        not isinstance(action.idempotency_key, str)
        or not action.idempotency_key
        or action.idempotency_key != action.idempotency_key.strip()
        or len(action.idempotency_key) > 200
        or "\r" in action.idempotency_key
        or "\n" in action.idempotency_key
    ):
        raise ActionIntentError("idempotency_key must be a non-empty, single-line value")
    if (
        not isinstance(action.payload_hash, bytes)
        or re.fullmatch(rb"[0-9a-f]{64}", action.payload_hash) is None
    ):
        raise ActionIntentError("payload_hash must be a lowercase 64-character SHA-256 hex digest")
    if not action.payload_ciphertext or not action.payload_key_ref:
        raise ActionIntentError("encrypted canonical payload and key reference are required")
    if not action.authorized_by or not action.policy_version:
        raise ActionIntentError("authorization actor and policy version are required")
    if not action.authorization_evidence_redacted:
        raise ActionIntentError("redacted operational authorization evidence is required")

    action_type = ActionType(action.action_type)
    current_time = _resolve_now(session, now)

    # Serialize concurrent creation for the same tenant-scoped idempotency key,
    # including the case where no Action row exists yet. Hash collisions only
    # cause extra serialization; the database unique constraint remains the
    # authoritative integrity backstop.
    idempotency_lock_key = f"{action.tenant_id}:{action.idempotency_key}"
    session.execute(
        select(func.pg_advisory_xact_lock(func.hashtextextended(idempotency_lock_key, 0)))
    )

    existing_by_key = session.scalar(
        select(Action)
        .where(
            Action.tenant_id == action.tenant_id,
            Action.idempotency_key == action.idempotency_key,
        )
        .with_for_update()
    )
    if existing_by_key is not None:
        if (
            existing_by_key.shipment_id != action.shipment_id
            or existing_by_key.conversation_id != action.conversation_id
            or existing_by_key.action_type != action.action_type
            or existing_by_key.payload_hash != action.payload_hash
        ):
            raise ActionIntentError(
                "idempotency key is already bound to a different logical action"
            )
        existing_outbox = session.scalar(
            select(OutboxEvent)
            .where(
                OutboxEvent.tenant_id == action.tenant_id,
                OutboxEvent.action_id == existing_by_key.id,
                OutboxEvent.event_type == ACTION_DISPATCH_EVENT,
            )
            .order_by(OutboxEvent.created_at.desc(), OutboxEvent.id.desc())
            .limit(1)
        )
        return ActionIntentResult(
            action_id=existing_by_key.id,
            outbox_id=existing_outbox.id if existing_outbox else None,
            deduplicated=True,
        )

    shipment = session.scalar(
        select(Shipment)
        .where(
            Shipment.tenant_id == action.tenant_id,
            Shipment.id == action.shipment_id,
        )
        .with_for_update()
    )
    if shipment is None:
        raise ActionIntentError("shipment does not exist for this tenant")

    conversation = session.scalar(
        select(Conversation)
        .where(
            Conversation.tenant_id == action.tenant_id,
            Conversation.id == action.conversation_id,
            Conversation.shipment_id == action.shipment_id,
        )
        .with_for_update()
    )
    if conversation is None:
        raise ActionIntentError("conversation does not exist for this tenant")
    if not _bypasses_human_ownership_and_brand_enqueue_gates(action_type):
        if (
            conversation.status in HUMAN_CONTROLLED_CONVERSATION_STATUSES
            or conversation.human_owner_id is not None
        ):
            raise ActionIntentError("conversation is queued for or owned by a human")

        if action_type not in _brand_allowed_actions(session, action.tenant_id, shipment.brand_id):
            raise ActionIntentError("action type is not allowlisted for this shipment brand")

    if action_type is ActionType.OPT_OUT:
        existing = session.scalar(
            select(Action)
            .where(
                Action.tenant_id == action.tenant_id,
                Action.shipment_id == action.shipment_id,
                Action.action_type == ActionType.OPT_OUT.value,
                Action.status != ActionStatus.CANCELLED.value,
            )
            .order_by(Action.created_at, Action.id)
            .with_for_update()
            .limit(1)
        )
        if existing is not None:
            existing_outbox = session.scalar(
                select(OutboxEvent)
                .where(
                    OutboxEvent.tenant_id == action.tenant_id,
                    OutboxEvent.action_id == existing.id,
                    OutboxEvent.event_type == ACTION_DISPATCH_EVENT,
                    OutboxEvent.status.in_(("PENDING", "LEASED")),
                )
                .order_by(OutboxEvent.created_at)
                .limit(1)
            )
            return ActionIntentResult(
                action_id=existing.id,
                outbox_id=existing_outbox.id if existing_outbox else None,
                deduplicated=True,
            )

    session.add(action)
    session.flush()
    outbox = OutboxEvent(
        id=uuid4(),
        tenant_id=action.tenant_id,
        action_id=action.id,
        message_id=None,
        event_type=ACTION_DISPATCH_EVENT,
        dedupe_key=f"action:{action.id}:dispatch:0",
        payload_reference={"aggregate": "ACTION", "action_id": str(action.id)},
        status="PENDING",
        attempts=0,
        available_at=current_time,
        fencing_token=0,
    )
    session.add(outbox)
    session.flush()
    session.add(
        ShipmentTimelineEvent(
            tenant_id=action.tenant_id,
            shipment_id=action.shipment_id,
            ndr_event_id=conversation.ndr_event_id,
            conversation_id=action.conversation_id,
            action_id=action.id,
            source="RELAYX",
            event_type="ACTION_ENQUEUED",
            detail_redacted={
                "action_type": action_type.value,
                "action_status": ActionStatus.PENDING.value,
            },
            occurred_at=current_time,
        )
    )
    session.flush()
    return ActionIntentResult(
        action_id=action.id,
        outbox_id=outbox.id,
        deduplicated=False,
    )


def _retry_authorized(
    session: Session,
    tenant_id: UUID,
    action_id: UUID,
    payload_hash: bytes,
) -> bool:
    latest_attempt = session.scalar(
        select(ActionAttempt)
        .where(
            ActionAttempt.tenant_id == tenant_id,
            ActionAttempt.action_id == action_id,
        )
        .order_by(ActionAttempt.attempt_no.desc())
        .limit(1)
    )
    if latest_attempt is None or latest_attempt.payload_hash != payload_hash:
        return False

    latest_disposition = session.scalar(
        select(ActionAttemptEvent)
        .where(
            ActionAttemptEvent.tenant_id == tenant_id,
            ActionAttemptEvent.attempt_id == latest_attempt.id,
            ActionAttemptEvent.event_type.in_(("RECONCILIATION_RESULT", "HUMAN_DISPOSITION")),
        )
        .order_by(
            ActionAttemptEvent.created_at.desc(),
            ActionAttemptEvent.id.desc(),
        )
        .limit(1)
    )
    if latest_disposition is None:
        return False
    evidence = latest_disposition.evidence_redacted or {}
    return (
        evidence.get("provider_no_effect") is True
        and evidence.get("endpoint_retry_safe") is True
        and evidence.get("same_idempotency_key") is True
        and evidence.get("same_payload") is True
        and evidence.get("event_fresh") is True
        and evidence.get("exact_match") is True
        and evidence.get("human_approved") is True
    )


def claim_next_action(
    session: Session,
    tenant_id: UUID,
    *,
    worker_id: str,
    controls: WriteControlSnapshot,
    global_writes_enabled: bool,
    dry_run: bool,
    lease_ttl: timedelta = DISPATCH_LEASE_TTL,
    outbox_id: UUID | None = None,
    now: datetime | None = None,
) -> ActionDispatchClaim:
    """Atomically claim one action, STARTED attempt, and one-shot permit.

    The caller owns and commits this short transaction before performing any
    network I/O. Expiry never authorizes redispatch of an existing permit.
    """
    worker = _validate_worker_id(worker_id)
    if not isinstance(lease_ttl, timedelta) or not timedelta(seconds=1) <= lease_ttl <= timedelta(
        minutes=5
    ):
        raise ValueError("lease_ttl must be between one second and five minutes")
    _require_transaction_tenant(session, tenant_id)
    current_time = _resolve_now(session, now)

    outbox_statement = select(OutboxEvent).where(
        OutboxEvent.tenant_id == tenant_id,
        OutboxEvent.action_id.is_not(None),
        OutboxEvent.message_id.is_(None),
        OutboxEvent.event_type == ACTION_DISPATCH_EVENT,
        OutboxEvent.status == "PENDING",
        OutboxEvent.available_at <= current_time,
    )
    if outbox_id is not None:
        outbox_statement = outbox_statement.where(OutboxEvent.id == outbox_id)
    outbox = session.scalar(
        outbox_statement.order_by(OutboxEvent.available_at, OutboxEvent.created_at, OutboxEvent.id)
        .limit(1)
        .with_for_update(skip_locked=True, of=OutboxEvent)
    )
    if outbox is None:
        return ActionDispatchClaim(DispatchClaimStatus.EMPTY)

    action_ref = session.execute(
        select(Action.id, Action.shipment_id, Action.conversation_id, Action.action_type).where(
            Action.tenant_id == tenant_id,
            Action.id == outbox.action_id,
        )
    ).one_or_none()
    if action_ref is None:
        outbox.status = "DEAD_LETTER"
        return ActionDispatchClaim(
            DispatchClaimStatus.ACTION_NOT_READY,
            reason="action row is missing",
        )

    shipment = session.scalar(
        select(Shipment)
        .where(
            Shipment.tenant_id == tenant_id,
            Shipment.id == action_ref.shipment_id,
        )
        .with_for_update()
    )
    if shipment is None:
        outbox.status = "DEAD_LETTER"
        return ActionDispatchClaim(
            DispatchClaimStatus.ACTION_NOT_READY,
            reason="shipment row is missing",
        )

    # Lock Conversation before Action rows. The human-ownership service uses
    # this same order so a takeover either wins before a new permit or observes
    # an already-DISPATCHING Action and rejects the claim.
    conversation = session.scalar(
        select(Conversation)
        .where(
            Conversation.tenant_id == tenant_id,
            Conversation.id == action_ref.conversation_id,
            Conversation.shipment_id == shipment.id,
        )
        .with_for_update()
    )
    if conversation is None:
        outbox.status = "DEAD_LETTER"
        return ActionDispatchClaim(
            DispatchClaimStatus.ACTION_NOT_READY,
            reason="conversation row is missing",
        )
    if not _bypasses_human_ownership_and_brand_enqueue_gates(
        ActionType(action_ref.action_type)
    ) and (
        conversation.status in HUMAN_CONTROLLED_CONVERSATION_STATUSES
        or conversation.human_owner_id is not None
    ):
        outbox.available_at = current_time + CONFLICT_RECHECK_DELAY
        return ActionDispatchClaim(
            DispatchClaimStatus.BLOCKED_BY_CONFLICT,
            reason="conversation is queued for or owned by a human",
        )

    # Lock all actions for the shipment in a stable order. The Shipment row lock
    # serializes competing workers before they can lock different Action rows.
    shipment_actions = list(
        session.scalars(
            select(Action)
            .where(
                Action.tenant_id == tenant_id,
                Action.shipment_id == shipment.id,
            )
            .order_by(Action.created_at, Action.id)
            .with_for_update()
        ).all()
    )
    action = next((item for item in shipment_actions if item.id == outbox.action_id), None)
    if action is None:
        outbox.status = "DEAD_LETTER"
        return ActionDispatchClaim(
            DispatchClaimStatus.ACTION_NOT_READY,
            reason="action row is missing",
        )

    if action.status not in {
        ActionStatus.PENDING.value,
        ActionStatus.RETRY_SCHEDULED.value,
    }:
        if action.status == ActionStatus.CANCELLED.value:
            outbox.status = "CANCELLED"
            outbox.lease_owner = None
            outbox.lease_expires_at = None
        elif action.status in FINAL_RESULT_STATUSES or action.status in ACTIVE_UNKNOWN_STATUSES:
            outbox.status = "PUBLISHED"
            outbox.published_at = current_time
            outbox.lease_owner = None
            outbox.lease_expires_at = None
        return ActionDispatchClaim(
            DispatchClaimStatus.ACTION_NOT_READY,
            reason=f"action status is {action.status}",
        )

    # Customer STOP is a permanent customer-wide suppression boundary.
    # Enforce it independently at claim time so legacy/partial states cannot
    # obtain a fresh Attempt or Permit even when STOP-time cancellation was missed.
    # Do not lock the append-only suppression row; the worker already owns the
    # Outbox -> Shipment -> Conversation -> Action lock chain.
    if (
        action.action_type in {ActionType.REATTEMPT.value, ActionType.ADDRESS_CORRECTION.value}
        and shipment.customer_reference_id is not None
    ):
        suppression_id = session.scalar(
            select(CustomerCommunicationSuppression.id).where(
                CustomerCommunicationSuppression.tenant_id == tenant_id,
                CustomerCommunicationSuppression.customer_reference_id
                == shipment.customer_reference_id,
            )
        )
        if suppression_id is not None:
            previous_status = action.status
            action.status = ActionStatus.CANCELLED.value
            action.last_error_class = "CUSTOMER_STOP_SUPPRESSION"
            outbox.status = "CANCELLED"
            outbox.lease_owner = None
            outbox.lease_expires_at = None
            session.add(
                AuditEvent(
                    tenant_id=tenant_id,
                    actor_type="SYSTEM",
                    actor_id=worker,
                    entity_type="ACTION",
                    entity_id=action.id,
                    event_type="ACTION_CANCELLED_BY_CUSTOMER_STOP",
                    before_redacted={"status": previous_status},
                    after_redacted={
                        "status": ActionStatus.CANCELLED.value,
                        "reason_code": "CUSTOMER_STOP_SUPPRESSION",
                    },
                )
            )
            session.flush()
            return ActionDispatchClaim(
                DispatchClaimStatus.ACTION_NOT_READY,
                reason="customer communication is permanently suppressed",
            )

    action_type = ActionType(action.action_type)
    effective_controls = WriteControlSnapshot(
        global_enabled=global_writes_enabled and controls.global_enabled,
        dry_run=dry_run or controls.dry_run,
        tenant_enabled=(controls.tenant_enabled and _tenant_write_enabled(session, tenant_id)),
        allowed_action_types=(
            controls.allowed_action_types
            & _brand_allowed_actions(session, tenant_id, shipment.brand_id)
        ),
    )
    decision = evaluate_write_controls(action_type, effective_controls)
    if decision.mode is not WriteMode.LIVE:
        return ActionDispatchClaim(
            DispatchClaimStatus.WRITES_DISABLED,
            reason="write safety controls do not permit live dispatch",
        )

    for other in shipment_actions:
        if other.id == action.id:
            continue
        # One provider write may be in flight per shipment, regardless of
        # whether the business intents otherwise conflict.
        if other.status == ActionStatus.DISPATCHING.value:
            outbox.available_at = current_time + CONFLICT_RECHECK_DELAY
            return ActionDispatchClaim(
                DispatchClaimStatus.BLOCKED_BY_CONFLICT,
                reason="another action is currently in flight for this shipment",
            )
        if not is_action_effect_active(other.action_type, other.status):
            continue
        # Unknown effects block only actions in the ADR-002 conflict matrix.
        # Opt-out remains independent; it must not wait for an RTO outcome.
        if not actions_conflict(other.action_type, action_type):
            continue
        if other.status in ACTIVE_UNKNOWN_STATUSES:
            outbox.available_at = current_time + CONFLICT_RECHECK_DELAY
            return ActionDispatchClaim(
                DispatchClaimStatus.BLOCKED_BY_CONFLICT,
                reason="a conflicting shipment action is unresolved",
            )
        is_older_pending = other.status in {
            ActionStatus.PENDING.value,
            ActionStatus.RETRY_SCHEDULED.value,
        } and (other.created_at, str(other.id)) < (action.created_at, str(action.id))
        if (
            other.status
            in {
                ActionStatus.PENDING.value,
                ActionStatus.RETRY_SCHEDULED.value,
            }
            and not is_older_pending
        ):
            continue
        outbox.available_at = current_time + CONFLICT_RECHECK_DELAY
        return ActionDispatchClaim(
            DispatchClaimStatus.BLOCKED_BY_CONFLICT,
            reason="an earlier or still-active conflicting shipment action exists",
        )

    previous_attempts = list(
        session.scalars(
            select(ActionAttempt)
            .where(
                ActionAttempt.tenant_id == tenant_id,
                ActionAttempt.action_id == action.id,
            )
            .order_by(ActionAttempt.attempt_no)
        ).all()
    )
    if action.status == ActionStatus.PENDING.value and previous_attempts:
        transition_action(
            action.status,
            ActionStatus.UNKNOWN_OUTCOME,
        )
        action.status = ActionStatus.UNKNOWN_OUTCOME.value
        latest = previous_attempts[-1]
        session.add(
            ActionAttemptEvent(
                tenant_id=tenant_id,
                attempt_id=latest.id,
                event_type="RECONCILIATION_STARTED",
                evidence_redacted={"reason_code": "PENDING_ACTION_HAS_PRIOR_ATTEMPT"},
            )
        )
        outbox.status = "PUBLISHED"
        outbox.published_at = current_time
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor_type="SYSTEM",
                actor_id=worker,
                entity_type="ACTION",
                entity_id=action.id,
                event_type="ACTION_ROUTED_TO_RECONCILIATION",
                before_redacted={"status": ActionStatus.PENDING.value},
                after_redacted={
                    "status": ActionStatus.UNKNOWN_OUTCOME.value,
                    "reason_code": "PENDING_ACTION_HAS_PRIOR_ATTEMPT",
                },
            )
        )
        return ActionDispatchClaim(
            DispatchClaimStatus.NEEDS_RECONCILIATION,
            reason="a prior STARTED attempt exists without an authorized retry state",
        )

    if action.status == ActionStatus.RETRY_SCHEDULED.value:
        if not previous_attempts or not _retry_authorized(
            session, tenant_id, action.id, action.payload_hash
        ):
            transition_action(action.status, ActionStatus.HUMAN_REVIEW)
            action.status = ActionStatus.HUMAN_REVIEW.value
            outbox.status = "PUBLISHED"
            outbox.published_at = current_time
            session.add(
                AuditEvent(
                    tenant_id=tenant_id,
                    actor_type="SYSTEM",
                    actor_id=worker,
                    entity_type="ACTION",
                    entity_id=action.id,
                    event_type="ACTION_RETRY_BLOCKED",
                    before_redacted={"status": ActionStatus.RETRY_SCHEDULED.value},
                    after_redacted={
                        "status": ActionStatus.HUMAN_REVIEW.value,
                        "reason_code": "RETRY_PROOF_MISSING",
                    },
                )
            )
            return ActionDispatchClaim(
                DispatchClaimStatus.NEEDS_RECONCILIATION,
                reason="retry lacks persisted endpoint-specific and human authorization evidence",
            )

    previous_fence = (
        session.scalar(
            select(func.max(ActionDispatchPermit.fencing_token)).where(
                ActionDispatchPermit.tenant_id == tenant_id,
                ActionDispatchPermit.action_id == action.id,
            )
        )
        or 0
    )
    next_fence = max(previous_fence, outbox.fencing_token) + 1
    next_attempt_no = (previous_attempts[-1].attempt_no + 1) if previous_attempts else 1
    lease_expiry = current_time + lease_ttl

    prior_status = ActionStatus(action.status)
    transition_proof = (
        ActionTransitionEvidence(same_idempotency_key=True, same_payload=True)
        if prior_status is ActionStatus.RETRY_SCHEDULED
        else None
    )
    next_status = transition_action(
        prior_status,
        ActionStatus.DISPATCHING,
        evidence=transition_proof,
    )
    action.status = next_status.value
    outbox.status = "LEASED"
    outbox.attempts += 1
    outbox.fencing_token = next_fence
    outbox.lease_owner = worker
    outbox.lease_expires_at = lease_expiry

    attempt = ActionAttempt(
        tenant_id=tenant_id,
        action_id=action.id,
        attempt_no=next_attempt_no,
        worker_id=worker,
        fencing_token=next_fence,
        payload_hash=action.payload_hash,
    )
    session.add(attempt)
    session.flush()
    session.refresh(action, attribute_names=["version", "updated_at"])

    permit = ActionDispatchPermit(
        tenant_id=tenant_id,
        action_id=action.id,
        attempt_id=attempt.id,
        outbox_id=outbox.id,
        action_version=action.version,
        fencing_token=next_fence,
    )
    session.add(permit)
    session.flush()

    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor_type="SYSTEM",
            actor_id=worker,
            entity_type="ACTION",
            entity_id=action.id,
            event_type="ACTION_DISPATCH_AUTHORIZED",
            before_redacted={"status": prior_status.value},
            after_redacted={
                "status": ActionStatus.DISPATCHING.value,
                "attempt_no": next_attempt_no,
                "fencing_token": next_fence,
                "action_version": action.version,
            },
        )
    )

    return ActionDispatchClaim(
        DispatchClaimStatus.CLAIMED,
        lease=ActionDispatchLease(
            tenant_id=tenant_id,
            outbox_id=outbox.id,
            action_id=action.id,
            shipment_id=shipment.id,
            action_type=action_type,
            idempotency_key=action.idempotency_key,
            idempotency_key_version=action.idempotency_key_version,
            payload_hash=action.payload_hash,
            payload_ciphertext=action.payload_ciphertext,
            payload_key_ref=action.payload_key_ref,
            payload_key_version=action.payload_key_version,
            awb_ciphertext=shipment.awb_ciphertext,
            awb_lookup_hmac=shipment.awb_lookup_hmac,
            authorization_evidence_redacted=action.authorization_evidence_redacted,
            attempt_id=attempt.id,
            permit_id=permit.id,
            attempt_no=next_attempt_no,
            worker_id=worker,
            fencing_token=next_fence,
            action_version=action.version,
            action_updated_at=action.updated_at,
            lease_expires_at=lease_expiry,
        ),
    )


def validate_action_dispatch_lease(
    session: Session,
    tenant_id: UUID,
    lease: ActionDispatchLease,
    *,
    controls: WriteControlSnapshot,
    global_writes_enabled: bool,
    dry_run: bool,
    now: datetime | None = None,
) -> bool:
    """Revalidate the one-shot permit and live controls immediately before I/O.

    This narrows but cannot eliminate a process pause after the final check:
    the external TMS does not accept RelayX fencing tokens.
    """
    _require_transaction_tenant(session, tenant_id)
    current_time = _resolve_now(session, now)
    if lease.tenant_id != tenant_id:
        raise PermissionError("dispatch lease tenant mismatch")

    # Lock order matches result recording and lease recovery.
    outbox = session.scalar(
        select(OutboxEvent)
        .where(
            OutboxEvent.tenant_id == tenant_id,
            OutboxEvent.id == lease.outbox_id,
            OutboxEvent.action_id == lease.action_id,
        )
        .with_for_update()
    )
    action = session.scalar(
        select(Action)
        .where(
            Action.tenant_id == tenant_id,
            Action.id == lease.action_id,
            Action.shipment_id == lease.shipment_id,
        )
        .with_for_update()
    )
    attempt = session.scalar(
        select(ActionAttempt)
        .where(
            ActionAttempt.tenant_id == tenant_id,
            ActionAttempt.id == lease.attempt_id,
            ActionAttempt.action_id == lease.action_id,
            ActionAttempt.worker_id == lease.worker_id,
            ActionAttempt.fencing_token == lease.fencing_token,
            ActionAttempt.payload_hash == lease.payload_hash,
        )
        .with_for_update()
    )
    permit = session.scalar(
        select(ActionDispatchPermit).where(
            ActionDispatchPermit.tenant_id == tenant_id,
            ActionDispatchPermit.id == lease.permit_id,
            ActionDispatchPermit.action_id == lease.action_id,
            ActionDispatchPermit.attempt_id == lease.attempt_id,
            ActionDispatchPermit.outbox_id == lease.outbox_id,
            ActionDispatchPermit.action_version == lease.action_version,
            ActionDispatchPermit.fencing_token == lease.fencing_token,
        )
    )
    if outbox is None or action is None or attempt is None or permit is None:
        return False

    shipment = session.scalar(
        select(Shipment).where(
            Shipment.tenant_id == tenant_id,
            Shipment.id == lease.shipment_id,
        )
    )
    effective_controls = WriteControlSnapshot(
        global_enabled=global_writes_enabled and controls.global_enabled,
        dry_run=dry_run or controls.dry_run,
        tenant_enabled=(controls.tenant_enabled and _tenant_write_enabled(session, tenant_id)),
        allowed_action_types=(
            controls.allowed_action_types
            & (
                _brand_allowed_actions(session, tenant_id, shipment.brand_id)
                if shipment is not None
                else frozenset()
            )
        ),
    )
    controls_allow_dispatch = (
        evaluate_write_controls(lease.action_type, effective_controls).mode is WriteMode.LIVE
    )
    permit_is_current = (
        controls_allow_dispatch
        and outbox.status == "LEASED"
        and outbox.lease_owner == lease.worker_id
        and outbox.fencing_token == lease.fencing_token
        and outbox.lease_expires_at == lease.lease_expires_at
        and outbox.lease_expires_at is not None
        and outbox.lease_expires_at > current_time
        and action.status == ActionStatus.DISPATCHING.value
        and action.version == lease.action_version
        and action.updated_at == lease.action_updated_at
        and action.idempotency_key == lease.idempotency_key
        and action.idempotency_key_version == lease.idempotency_key_version
        and action.payload_key_ref == lease.payload_key_ref
        and action.payload_key_version == lease.payload_key_version
        and action.payload_ciphertext == lease.payload_ciphertext
    )
    if not permit_is_current:
        session.add(
            ActionAttemptEvent(
                tenant_id=tenant_id,
                attempt_id=lease.attempt_id,
                event_type="RECONCILIATION_STARTED",
                evidence_redacted={
                    "reason_code": (
                        "WRITE_CONTROLS_REVOKED_BEFORE_EXECUTOR"
                        if not controls_allow_dispatch
                        else "STALE_PERMIT_BLOCKED_BEFORE_EXECUTOR"
                    )
                },
            )
        )
        session.flush()
    return permit_is_current


def _is_trusted_tms_adapter_execution(
    executor: object | None,
    lease: ActionDispatchLease,
    result: ActionExecutionResult,
) -> bool:
    """Consume provenance for this exact result from the concrete TMS adapter."""
    from app.services.actions.executor import TmsActionExecutor

    return type(executor) is TmsActionExecutor and executor.consume_trusted_tms_result(
        lease,
        result,
    )


def record_action_outcome(
    session: Session,
    tenant_id: UUID,
    lease: ActionDispatchLease,
    result: ActionExecutionResult,
    *,
    trusted_executor: object | None = None,
    now: datetime | None = None,
) -> DispatchRecordStatus:
    """Append an executor result; only the concrete trusted adapter is authoritative."""
    _require_transaction_tenant(session, tenant_id)
    current_time = _resolve_now(session, now)
    if lease.tenant_id != tenant_id:
        raise PermissionError("dispatch lease tenant mismatch")
    trusted_tms_adapter_result = _is_trusted_tms_adapter_execution(
        trusted_executor,
        lease,
        result,
    )
    if result.status.value not in FINAL_RESULT_STATUSES:
        raise ValueError("executor result must be a terminal or review action status")
    if result.http_status is not None and not 100 <= result.http_status <= 599:
        raise ValueError("http_status must be between 100 and 599")
    if result.response_hash is not None and len(result.response_hash) != 64:
        raise ValueError("response_hash must be a 64-byte SHA-256 hex digest")

    if trusted_tms_adapter_result:
        if result.status is ActionStatus.ACCEPTED and result.response_hash is None:
            raise ValueError("accepted action requires a provider response hash")
        if result.status is ActionStatus.ACCEPTED and not result.provider_acknowledged:
            raise ValueError("accepted action requires positive provider acknowledgement")
        if result.status is ActionStatus.REJECTED and not result.definitive_rejection:
            raise ValueError("rejected action requires definitive provider rejection")
        effective_status = result.status
        effective_provider_acknowledged = result.provider_acknowledged
        effective_definitive_rejection = result.definitive_rejection
        effective_http_status = result.http_status
        effective_error_class = result.error_class
        effective_response_hash = result.response_hash
        evidence = _sanitize_evidence(result.evidence_redacted)
        evidence["evidence_source"] = "TMS_WRITE_ADAPTER"
        evidence["result_status"] = effective_status.value
        evidence["provider_acknowledged"] = effective_provider_acknowledged
        evidence["definitive_rejection"] = effective_definitive_rejection
        event_type = (
            "RESPONSE_RECEIVED"
            if effective_status in {ActionStatus.ACCEPTED, ActionStatus.REJECTED}
            else "TRANSPORT_ERROR"
            if effective_status is ActionStatus.UNKNOWN_OUTCOME
            else "RECONCILIATION_RESULT"
        )
    else:
        # An injected fake/simulation executor is not a provider receipt. Positive
        # or negative terminal claims are routed to a human and cannot produce
        # TMS-labelled timeline events, recovery metrics or response evidence.
        effective_status = (
            ActionStatus.HUMAN_REVIEW
            if result.status in {ActionStatus.ACCEPTED, ActionStatus.REJECTED}
            else result.status
        )
        effective_provider_acknowledged = False
        effective_definitive_rejection = False
        effective_http_status = None
        effective_error_class = "UnverifiedExecutorResult"
        effective_response_hash = None
        evidence = {
            "evidence_source": "UNVERIFIED_EXECUTOR",
            "reason_code": "EXECUTOR_RESULT_NOT_PROVIDER_VERIFIED",
            "result_status": effective_status.value,
            "provider_acknowledged": False,
            "definitive_rejection": False,
        }
        event_type = "EXECUTOR_RESULT_UNVERIFIED"

    # Keep lock order identical to the lease reaper: outbox -> action -> attempt.
    # This prevents a reaper/result-recorder deadlock at lease expiry.
    outbox = session.scalar(
        select(OutboxEvent)
        .where(
            OutboxEvent.tenant_id == tenant_id,
            OutboxEvent.id == lease.outbox_id,
            OutboxEvent.action_id == lease.action_id,
        )
        .with_for_update()
    )
    action = session.scalar(
        select(Action)
        .where(
            Action.tenant_id == tenant_id,
            Action.id == lease.action_id,
            Action.shipment_id == lease.shipment_id,
        )
        .with_for_update()
    )
    attempt = session.scalar(
        select(ActionAttempt)
        .where(
            ActionAttempt.tenant_id == tenant_id,
            ActionAttempt.id == lease.attempt_id,
            ActionAttempt.action_id == lease.action_id,
            ActionAttempt.fencing_token == lease.fencing_token,
            ActionAttempt.payload_hash == lease.payload_hash,
        )
        .with_for_update()
    )
    permit = session.scalar(
        select(ActionDispatchPermit).where(
            ActionDispatchPermit.tenant_id == tenant_id,
            ActionDispatchPermit.id == lease.permit_id,
            ActionDispatchPermit.action_id == lease.action_id,
            ActionDispatchPermit.attempt_id == lease.attempt_id,
            ActionDispatchPermit.outbox_id == lease.outbox_id,
            ActionDispatchPermit.action_version == lease.action_version,
            ActionDispatchPermit.fencing_token == lease.fencing_token,
        )
    )

    if attempt is None or permit is None or outbox is None or action is None:
        raise ActionLeaseError("dispatch attempt, permit, outbox or action identity mismatch")

    session.add(
        ActionAttemptEvent(
            tenant_id=tenant_id,
            attempt_id=lease.attempt_id,
            event_type=event_type,
            http_status=effective_http_status,
            error_class=(effective_error_class or "")[:80] or None,
            response_hash=effective_response_hash,
            evidence_redacted=evidence,
        )
    )
    session.flush()

    is_current = (
        outbox.status == "LEASED"
        and outbox.lease_owner == lease.worker_id
        and outbox.fencing_token == lease.fencing_token
        and outbox.lease_expires_at is not None
        and outbox.lease_expires_at > current_time
        and action.status == ActionStatus.DISPATCHING.value
        and action.version == lease.action_version
        and action.updated_at == lease.action_updated_at
    )
    if not is_current:
        session.add(
            ActionAttemptEvent(
                tenant_id=tenant_id,
                attempt_id=lease.attempt_id,
                event_type="RECONCILIATION_STARTED",
                evidence_redacted={"reason_code": "STALE_DISPATCH_RESULT"},
            )
        )
        return DispatchRecordStatus.STALE_RESULT

    proof = ActionTransitionEvidence(
        positive_provider_evidence=effective_provider_acknowledged,
        definitive_rejection=effective_definitive_rejection,
    )
    next_status = transition_action(action.status, effective_status, evidence=proof)
    action.status = next_status.value
    action.last_error_class = (effective_error_class or "")[:80] or None
    action.tms_response_redacted = evidence if trusted_tms_adapter_result else None
    if next_status is ActionStatus.ACCEPTED:
        action.confirmed_at = current_time

    outbox.status = "PUBLISHED"
    outbox.published_at = current_time
    outbox.lease_owner = None
    outbox.lease_expires_at = None
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor_type="SYSTEM",
            actor_id=lease.worker_id,
            entity_type="ACTION",
            entity_id=action.id,
            event_type=f"ACTION_{next_status.value}",
            before_redacted={"status": ActionStatus.DISPATCHING.value},
            after_redacted={
                "status": next_status.value,
                "attempt_no": lease.attempt_no,
                "fencing_token": lease.fencing_token,
                "error_class": action.last_error_class,
            },
        )
    )
    conversation_ndr_event_id = session.scalar(
        select(Conversation.ndr_event_id).where(
            Conversation.tenant_id == tenant_id,
            Conversation.id == action.conversation_id,
            Conversation.shipment_id == lease.shipment_id,
        )
    )
    is_reattempt = action.action_type == ActionType.REATTEMPT.value
    if is_reattempt and next_status is ActionStatus.ACCEPTED:
        timeline_event_type = "REATTEMPT_ACCEPTED"
        timeline_source = "TMS"
    elif is_reattempt and next_status is ActionStatus.REJECTED:
        timeline_event_type = "REATTEMPT_REJECTED"
        timeline_source = "TMS"
    elif is_reattempt and next_status is ActionStatus.UNKNOWN_OUTCOME:
        timeline_event_type = "REATTEMPT_OUTCOME_UNKNOWN"
        timeline_source = "RELAYX"
    elif is_reattempt and next_status is ActionStatus.HUMAN_REVIEW:
        timeline_event_type = "REATTEMPT_HUMAN_REVIEW"
        timeline_source = "RELAYX"
    else:
        timeline_event_type = f"ACTION_{next_status.value}"
        timeline_source = "TMS" if effective_provider_acknowledged else "RELAYX"

    timeline_detail: dict[str, str | int] = {
        "action_type": action.action_type,
        "action_status": next_status.value,
        "attempt_no": lease.attempt_no,
    }
    provider_status = evidence.get("provider_status")
    if (
        isinstance(provider_status, str)
        and re.fullmatch(r"[A-Z0-9_]{1,80}", provider_status) is not None
    ):
        timeline_detail["provider_status"] = provider_status
    next_attempt_date = evidence.get("next_attempt_date")
    if (
        isinstance(next_attempt_date, str)
        and re.fullmatch(r"^\d{4}-\d{2}-\d{2}$", next_attempt_date) is not None
    ):
        timeline_detail["next_attempt_date"] = next_attempt_date
    next_attempt_slot = evidence.get("next_attempt_slot")
    if isinstance(next_attempt_slot, str) and next_attempt_slot in {
        "morning",
        "afternoon",
        "evening",
    }:
        timeline_detail["next_attempt_slot"] = next_attempt_slot
    session.add(
        ShipmentTimelineEvent(
            tenant_id=tenant_id,
            shipment_id=lease.shipment_id,
            ndr_event_id=conversation_ndr_event_id,
            conversation_id=action.conversation_id,
            action_id=action.id,
            source=timeline_source,
            event_type=timeline_event_type,
            detail_redacted=timeline_detail,
            occurred_at=current_time,
        )
    )
    session.flush()
    return DispatchRecordStatus.RECORDED


def recover_expired_action_leases(
    session: Session,
    tenant_id: UUID,
    *,
    batch_size: int = 50,
    now: datetime | None = None,
) -> int:
    """Convert expired permitted attempts to evidence-backed result or UNKNOWN.

    An expired permit is never redispatched. If an old worker appended a result
    but could not update projections, the current reconciler may consume that
    attempt-correlated evidence. Otherwise the action remains UNKNOWN_OUTCOME.
    """
    if (
        isinstance(batch_size, bool)
        or not isinstance(batch_size, int)
        or not 1 <= batch_size <= 100
    ):
        raise ValueError("batch_size must be an integer between 1 and 100")
    _require_transaction_tenant(session, tenant_id)
    current_time = _resolve_now(session, now)
    rows = list(
        session.scalars(
            select(OutboxEvent)
            .where(
                OutboxEvent.tenant_id == tenant_id,
                OutboxEvent.action_id.is_not(None),
                OutboxEvent.event_type == ACTION_DISPATCH_EVENT,
                OutboxEvent.status == "LEASED",
                OutboxEvent.lease_expires_at <= current_time,
            )
            .order_by(OutboxEvent.lease_expires_at, OutboxEvent.created_at)
            .limit(batch_size)
            .with_for_update(skip_locked=True, of=OutboxEvent)
        ).all()
    )

    recovered = 0
    for outbox in rows:
        action = session.scalar(
            select(Action)
            .where(
                Action.tenant_id == tenant_id,
                Action.id == outbox.action_id,
            )
            .with_for_update()
        )
        if action is None:
            outbox.status = "DEAD_LETTER"
            outbox.lease_owner = None
            outbox.lease_expires_at = None
            recovered += 1
            continue

        attempt = session.scalar(
            select(ActionAttempt)
            .where(
                ActionAttempt.tenant_id == tenant_id,
                ActionAttempt.action_id == action.id,
                ActionAttempt.fencing_token == outbox.fencing_token,
            )
            .with_for_update()
        )
        permit = (
            session.scalar(
                select(ActionDispatchPermit).where(
                    ActionDispatchPermit.tenant_id == tenant_id,
                    ActionDispatchPermit.action_id == action.id,
                    ActionDispatchPermit.outbox_id == outbox.id,
                    ActionDispatchPermit.fencing_token == outbox.fencing_token,
                )
            )
            if attempt is not None
            else None
        )

        if attempt is None or permit is None:
            prior_status = ActionStatus(action.status)
            if action.status == ActionStatus.DISPATCHING.value:
                transition_action(action.status, ActionStatus.HUMAN_REVIEW)
                action.status = ActionStatus.HUMAN_REVIEW.value
                action.last_error_class = "MISSING_DISPATCH_EVIDENCE"
            elif action.status == ActionStatus.PENDING.value:
                transition_action(action.status, ActionStatus.HUMAN_REVIEW)
                action.status = ActionStatus.HUMAN_REVIEW.value
                action.last_error_class = "MISSING_DISPATCH_EVIDENCE"
            outbox.status = "PUBLISHED"
            outbox.published_at = current_time
            outbox.lease_owner = None
            outbox.lease_expires_at = None
            session.add(
                AuditEvent(
                    tenant_id=tenant_id,
                    actor_type="SYSTEM",
                    actor_id="action-lease-recovery",
                    entity_type="ACTION",
                    entity_id=action.id,
                    event_type="ACTION_DISPATCH_EVIDENCE_MISSING",
                    before_redacted={"status": prior_status.value},
                    after_redacted={
                        "status": action.status,
                        "outbox_status": "PUBLISHED",
                        "reason_code": "MISSING_ATTEMPT_OR_PERMIT",
                    },
                )
            )
            recovered += 1
            continue

        events = list(
            session.scalars(
                select(ActionAttemptEvent)
                .where(
                    ActionAttemptEvent.tenant_id == tenant_id,
                    ActionAttemptEvent.attempt_id == attempt.id,
                )
                .order_by(ActionAttemptEvent.created_at, ActionAttemptEvent.id)
            ).all()
        )
        result_event = next(
            (
                event
                for event in reversed(events)
                if event.event_type
                in {
                    "RESPONSE_RECEIVED",
                    "TRANSPORT_ERROR",
                    "RECONCILIATION_RESULT",
                    "EXECUTOR_RESULT_UNVERIFIED",
                }
            ),
            None,
        )

        if (
            action.status == ActionStatus.DISPATCHING.value
            and action.version == permit.action_version
        ):
            if result_event is not None:
                ev = result_event.evidence_redacted or {}
                result_status = ev.get("result_status")
                if (
                    result_status == ActionStatus.ACCEPTED.value
                    and ev.get("provider_acknowledged") is True
                    and ev.get("evidence_source") == "TMS_WRITE_ADAPTER"
                ):
                    transition_action(
                        action.status,
                        ActionStatus.ACCEPTED,
                        evidence=ActionTransitionEvidence(positive_provider_evidence=True),
                    )
                    action.status = ActionStatus.ACCEPTED.value
                    action.tms_response_redacted = _sanitize_evidence(ev)
                    action.confirmed_at = current_time
                elif (
                    result_status == ActionStatus.REJECTED.value
                    and ev.get("definitive_rejection") is True
                    and ev.get("evidence_source") == "TMS_WRITE_ADAPTER"
                ):
                    transition_action(
                        action.status,
                        ActionStatus.REJECTED,
                        evidence=ActionTransitionEvidence(definitive_rejection=True),
                    )
                    action.status = ActionStatus.REJECTED.value
                    action.tms_response_redacted = _sanitize_evidence(ev)
                elif result_status == ActionStatus.HUMAN_REVIEW.value:
                    transition_action(action.status, ActionStatus.HUMAN_REVIEW)
                    action.status = ActionStatus.HUMAN_REVIEW.value
                    action.last_error_class = "DISPATCH_BLOCKED_OR_PREPARATION_FAILED"
                else:
                    transition_action(action.status, ActionStatus.UNKNOWN_OUTCOME)
                    action.status = ActionStatus.UNKNOWN_OUTCOME.value
                    action.last_error_class = "EXPIRED_LEASE_RESULT_UNRESOLVED"
            else:
                transition_action(action.status, ActionStatus.UNKNOWN_OUTCOME)
                action.status = ActionStatus.UNKNOWN_OUTCOME.value
                action.last_error_class = "EXPIRED_LEASE_WITHOUT_RESULT"

        elif (
            action.status
            in {
                ActionStatus.DISPATCHING.value,
                ActionStatus.PENDING.value,
                ActionStatus.RETRY_SCHEDULED.value,
            }
            and action.version != permit.action_version
        ):
            transition_action(action.status, ActionStatus.HUMAN_REVIEW)
            action.status = ActionStatus.HUMAN_REVIEW.value
            action.last_error_class = "ACTION_VERSION_CHANGED_DURING_DISPATCH"

        if action.status == ActionStatus.UNKNOWN_OUTCOME.value and not any(
            event.event_type == "RECONCILIATION_STARTED" for event in events
        ):
            session.add(
                ActionAttemptEvent(
                    tenant_id=tenant_id,
                    attempt_id=attempt.id,
                    event_type="RECONCILIATION_STARTED",
                    evidence_redacted={"reason_code": "EXPIRED_PERMIT_REQUIRES_RECONCILIATION"},
                )
            )

        outbox.status = "PUBLISHED"
        outbox.published_at = current_time
        outbox.lease_owner = None
        outbox.lease_expires_at = None
        session.add(
            AuditEvent(
                tenant_id=tenant_id,
                actor_type="SYSTEM",
                actor_id="action-lease-recovery",
                entity_type="ACTION",
                entity_id=action.id,
                event_type="ACTION_EXPIRED_LEASE_RECOVERED",
                before_redacted={"outbox_status": "LEASED"},
                after_redacted={
                    "outbox_status": "PUBLISHED",
                    "action_status": action.status,
                    "fencing_token": outbox.fencing_token,
                },
            )
        )
        recovered += 1

    session.flush()
    return recovered


def authorize_same_key_retry(
    session: Session,
    tenant_id: UUID,
    action_id: UUID,
    *,
    operator_id: str,
    proof: ReconciliationProof,
    now: datetime | None = None,
) -> UUID:
    """Create a new outbox item only after a human-approved, proven-safe retry.

    The Action idempotency key, canonical payload hash, and encrypted payload
    are not changed. A new permit will receive a strictly larger action fence.
    """
    _require_transaction_tenant(session, tenant_id)
    current_time = _resolve_now(session, now)
    if not isinstance(operator_id, str):
        raise TypeError("operator_id must be a string")
    operator = operator_id.strip()
    if not operator or len(operator) > 160:
        raise ValueError("operator_id must contain 1 to 160 characters")
    if not isinstance(proof, ReconciliationProof):
        raise TypeError("proof must be a ReconciliationProof")
    if not (
        proof.provider_no_effect is True
        and proof.endpoint_retry_safe is True
        and proof.same_idempotency_key is True
        and proof.same_payload is True
        and proof.event_fresh is True
        and proof.exact_match is True
        and proof.human_approved is True
        and isinstance(proof.evidence_source, str)
        and proof.evidence_source.strip()
    ):
        raise ActionIntentError("retry proof is incomplete or not human-approved")

    action_ref = session.execute(
        select(Action.shipment_id).where(Action.tenant_id == tenant_id, Action.id == action_id)
    ).scalar_one_or_none()
    if action_ref is None:
        raise ActionIntentError("action does not exist for this tenant")

    session.scalar(
        select(Shipment)
        .where(Shipment.tenant_id == tenant_id, Shipment.id == action_ref)
        .with_for_update()
    )
    action = session.scalar(
        select(Action)
        .where(Action.tenant_id == tenant_id, Action.id == action_id)
        .with_for_update()
    )
    if action is None or action.status != ActionStatus.HUMAN_REVIEW.value:
        raise ActionIntentError("only HUMAN_REVIEW actions can receive a manual retry")

    previous_attempt = session.scalar(
        select(ActionAttempt)
        .where(
            ActionAttempt.tenant_id == tenant_id,
            ActionAttempt.action_id == action_id,
            ActionAttempt.payload_hash == action.payload_hash,
        )
        .order_by(ActionAttempt.attempt_no.desc())
        .limit(1)
    )
    if previous_attempt is None:
        raise ActionIntentError("retry requires a prior durable attempt")

    proof_evidence = {
        "provider_no_effect": True,
        "endpoint_retry_safe": True,
        "same_idempotency_key": True,
        "same_payload": True,
        "event_fresh": True,
        "exact_match": True,
        "human_approved": True,
        "evidence_source": proof.evidence_source[:120],
        "operator_id": operator,
    }
    session.add(
        ActionAttemptEvent(
            tenant_id=tenant_id,
            attempt_id=previous_attempt.id,
            event_type="HUMAN_DISPOSITION",
            evidence_redacted=proof_evidence,
        )
    )
    transition_action(
        action.status,
        ActionStatus.RETRY_SCHEDULED,
        evidence=ActionTransitionEvidence(
            no_effect_proven=True,
            endpoint_retry_safe=True,
            same_idempotency_key=True,
            same_payload=True,
            human_approved=True,
        ),
    )
    action.status = ActionStatus.RETRY_SCHEDULED.value
    action.last_error_class = None

    outbox = OutboxEvent(
        tenant_id=tenant_id,
        action_id=action.id,
        message_id=None,
        event_type=ACTION_DISPATCH_EVENT,
        dedupe_key=f"action:{action.id}:retry:{previous_attempt.attempt_no}",
        payload_reference={"aggregate": "ACTION", "action_id": str(action.id)},
        status="PENDING",
        attempts=0,
        available_at=current_time,
        fencing_token=0,
    )
    session.add(outbox)
    session.add(
        AuditEvent(
            tenant_id=tenant_id,
            actor_type="HUMAN",
            actor_id=operator,
            entity_type="ACTION",
            entity_id=action.id,
            event_type="ACTION_RETRY_AUTHORIZED",
            before_redacted={"status": ActionStatus.HUMAN_REVIEW.value},
            after_redacted={
                "status": ActionStatus.RETRY_SCHEDULED.value,
                "same_idempotency_key": True,
                "same_payload": True,
                "evidence_source": proof.evidence_source[:120],
            },
        )
    )
    session.flush()
    return outbox.id
