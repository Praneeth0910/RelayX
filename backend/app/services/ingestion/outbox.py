"""Tenant-scoped NDR ingestion outbox lease and recovery primitives.

These functions manage internal queue state only. A downstream consumer must
commit a lease before doing work and must pass its fencing token to any
idempotent downstream operation. No provider or customer side effect occurs here.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.orm import Session

from app.db.models import NdrIngestionOutbox


class NdrOutboxLeaseError(RuntimeError):
    """The lease is missing, expired, superseded, or owned by another worker."""


@dataclass(frozen=True, slots=True)
class NdrOutboxLease:
    item_id: UUID
    tenant_id: UUID
    ndr_event_id: UUID
    worker_id: str
    fencing_token: int
    expires_at: datetime
    attempt: int


@dataclass(frozen=True, slots=True)
class NdrOutboxRetryResult:
    status: Literal["PENDING", "DEAD_LETTER"]
    available_at: datetime | None
    attempts: int


def _require_transaction_tenant(session: Session, tenant_id: UUID) -> None:
    if not session.in_transaction():
        raise RuntimeError("outbox operation requires an active caller transaction")
    bound_tenant = session.execute(
        text("SELECT NULLIF(current_setting('relayx.tenant_id', true), '')")
    ).scalar_one_or_none()
    if bound_tenant != str(tenant_id):
        raise PermissionError("outbox tenant differs from transaction-scoped RLS context")


def _resolve_now(session: Session, supplied: datetime | None) -> datetime:
    """Use the database clock by default so worker clock skew cannot change lease validity."""

    if supplied is None:
        value = session.scalar(select(func.clock_timestamp()))
    else:
        value = supplied
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("now must be a timezone-aware datetime")
    return value.astimezone(UTC)


def _validate_worker(worker_id: str) -> str:
    if not isinstance(worker_id, str):
        raise TypeError("worker_id must be a string")
    normalized = worker_id.strip()
    if not normalized or len(normalized) > 160:
        raise ValueError("worker_id must contain 1 to 160 non-whitespace characters")
    return normalized


def claim_ndr_outbox_items(
    session: Session,
    tenant_id: UUID,
    *,
    worker_id: str,
    batch_size: int = 10,
    lease_ttl: timedelta = timedelta(seconds=60),
    now: datetime | None = None,
) -> tuple[NdrOutboxLease, ...]:
    """Claim pending or expired items using row locks and monotonically increasing fences.

    The caller owns the transaction and must commit the lease before dispatching
    work. SKIP LOCKED allows independent workers for the same tenant to claim
    disjoint rows without waiting on one another.
    """

    worker = _validate_worker(worker_id)
    if (
        isinstance(batch_size, bool)
        or not isinstance(batch_size, int)
        or not 1 <= batch_size <= 100
    ):
        raise ValueError("batch_size must be an integer between 1 and 100")
    if not isinstance(lease_ttl, timedelta) or not timedelta(seconds=1) <= lease_ttl <= timedelta(
        hours=1
    ):
        raise ValueError("lease_ttl must be between one second and one hour")

    _require_transaction_tenant(session, tenant_id)
    current_time = _resolve_now(session, now)
    lease_expiry = current_time + lease_ttl
    eligible = or_(
        and_(
            NdrIngestionOutbox.status == "PENDING",
            NdrIngestionOutbox.available_at <= current_time,
        ),
        and_(
            NdrIngestionOutbox.status == "LEASED",
            NdrIngestionOutbox.lease_expires_at <= current_time,
        ),
    )
    rows = list(
        session.scalars(
            select(NdrIngestionOutbox)
            .where(
                NdrIngestionOutbox.tenant_id == tenant_id,
                eligible,
            )
            .order_by(
                NdrIngestionOutbox.available_at,
                NdrIngestionOutbox.created_at,
                NdrIngestionOutbox.id,
            )
            .limit(batch_size)
            .with_for_update(skip_locked=True, of=NdrIngestionOutbox)
        ).all()
    )

    leases: list[NdrOutboxLease] = []
    for row in rows:
        row.status = "LEASED"
        row.lease_owner = worker
        row.lease_expires_at = lease_expiry
        row.attempts += 1
        row.fencing_token += 1
        leases.append(
            NdrOutboxLease(
                item_id=row.id,
                tenant_id=row.tenant_id,
                ndr_event_id=row.ndr_event_id,
                worker_id=worker,
                fencing_token=row.fencing_token,
                expires_at=lease_expiry,
                attempt=row.attempts,
            )
        )
    session.flush()
    return tuple(leases)


def _lock_valid_lease(
    session: Session,
    lease: NdrOutboxLease,
    current_time: datetime,
) -> NdrIngestionOutbox:
    if not isinstance(lease, NdrOutboxLease):
        raise TypeError("lease must be an NdrOutboxLease")
    _require_transaction_tenant(session, lease.tenant_id)
    row = session.scalar(
        select(NdrIngestionOutbox)
        .where(
            NdrIngestionOutbox.id == lease.item_id,
            NdrIngestionOutbox.tenant_id == lease.tenant_id,
        )
        .with_for_update()
    )
    if (
        row is None
        or row.status != "LEASED"
        or row.lease_owner != lease.worker_id
        or row.fencing_token != lease.fencing_token
        or row.lease_expires_at is None
        or row.lease_expires_at <= current_time
    ):
        raise NdrOutboxLeaseError("outbox lease is stale or no longer owned by this worker")
    return row


def complete_ndr_outbox_item(
    session: Session,
    lease: NdrOutboxLease,
    *,
    now: datetime | None = None,
) -> None:
    """Complete an item only while its worker ID and fencing token are current."""

    _require_transaction_tenant(session, lease.tenant_id)
    current_time = _resolve_now(session, now)
    row = _lock_valid_lease(session, lease, current_time)
    row.status = "COMPLETED"
    row.completed_at = current_time
    row.lease_owner = None
    row.lease_expires_at = None
    session.flush()


def retry_ndr_outbox_item(
    session: Session,
    lease: NdrOutboxLease,
    *,
    retryable: bool,
    max_attempts: int = 8,
    base_delay_seconds: int = 5,
    max_delay_seconds: int = 3600,
    now: datetime | None = None,
) -> NdrOutboxRetryResult:
    """Reschedule with capped exponential backoff or dead-letter without storing errors.

    Backoff is deterministic (no random jitter) to keep the scheduling contract
    observable and testable. Failure strings and provider payloads are never persisted.
    """

    if not isinstance(retryable, bool):
        raise TypeError("retryable must be a boolean")
    if (
        isinstance(max_attempts, bool)
        or not isinstance(max_attempts, int)
        or not 1 <= max_attempts <= 32
    ):
        raise ValueError("max_attempts must be an integer between 1 and 32")
    if (
        isinstance(base_delay_seconds, bool)
        or not isinstance(base_delay_seconds, int)
        or not 1 <= base_delay_seconds <= 3600
    ):
        raise ValueError("base_delay_seconds must be an integer between 1 and 3600")
    if (
        isinstance(max_delay_seconds, bool)
        or not isinstance(max_delay_seconds, int)
        or not base_delay_seconds <= max_delay_seconds <= 86400
    ):
        raise ValueError("max_delay_seconds must be between base_delay_seconds and 86400")

    _require_transaction_tenant(session, lease.tenant_id)
    current_time = _resolve_now(session, now)
    row = _lock_valid_lease(session, lease, current_time)
    if retryable and row.attempts < max_attempts:
        exponent = min(row.attempts - 1, 31)
        delay = min(base_delay_seconds * (2**exponent), max_delay_seconds)
        available_at = current_time + timedelta(seconds=delay)
        row.status = "PENDING"
        row.available_at = available_at
        next_status: Literal["PENDING", "DEAD_LETTER"] = "PENDING"
    else:
        available_at = None
        row.status = "DEAD_LETTER"
        next_status = "DEAD_LETTER"

    row.lease_owner = None
    row.lease_expires_at = None
    session.flush()
    return NdrOutboxRetryResult(
        status=next_status,
        available_at=available_at,
        attempts=row.attempts,
    )
