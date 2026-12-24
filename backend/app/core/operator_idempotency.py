"""PostgreSQL operator-request idempotency store.

Provides caller-transaction-scoped reservation, canonical request hashing,
versioned HMAC key digestion, safe replay, payload-mismatch conflict detection,
and bounded expiry/cleanup without storing raw idempotency keys or bodies.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import SecretStr
from sqlalchemy import delete, null, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.operator_auth import OperatorPrincipal
from app.db.models import OperatorRequestIdempotency

DEFAULT_IDEMPOTENCY_TTL = timedelta(hours=24)
MIN_IDEMPOTENCY_KEY_LENGTH = 16
MAX_IDEMPOTENCY_KEY_LENGTH = 256
MIN_HMAC_SECRET_LENGTH = 32
DEFAULT_KEY_VERSION = 1
DEFAULT_RESPONSE_VERSION = 1

_ALLOWED_PROJECTION_KEYS = frozenset(
    {
        "schema_version",
        "operation",
        "resource_id",
        "conversation_id",
        "status",
        "human_owned",
        "human_owner_id",
        "outcome",
    }
)


class OperatorIdempotencyOperation(StrEnum):
    """Closed vocabulary of operator write operations using idempotency."""

    CONVERSATION_TAKEOVER = "conversation:takeover"
    CONVERSATION_RELEASE = "conversation:release"
    MESSAGE_SEND = "message:send"
    BRAND_WRITE = "brand:write"


class OperatorIdempotencyOutcome(StrEnum):
    """Result of reserving an operator idempotency key."""

    ACQUIRED = "ACQUIRED"
    REPLAY = "REPLAY"


class OperatorIdempotencyError(ValueError):
    """Base error for invalid operator idempotency inputs or state."""


class InvalidIdempotencyKeyError(OperatorIdempotencyError):
    """Raised when the caller supplies a missing, short, or malformed key."""


class OperatorIdempotencyConflictError(OperatorIdempotencyError):
    """Raised when an active idempotency key is reused with a different payload."""


class OperatorIdempotencyStateError(OperatorIdempotencyError):
    """Raised when completing/cleaning up an invalid or missing reservation."""


@dataclass(frozen=True, slots=True)
class OperatorIdempotencyReservation:
    """Handle to an in-progress idempotency reservation inside the caller tx."""

    record_id: UUID
    tenant_id: UUID
    operator_subject: str
    operation: OperatorIdempotencyOperation
    key_version: int


@dataclass(frozen=True, slots=True)
class OperatorIdempotencyDecision:
    """Decision returned when beginning an idempotent operator request."""

    outcome: OperatorIdempotencyOutcome
    reservation: OperatorIdempotencyReservation | None = None
    response_version: int | None = None
    response_status_code: int | None = None
    response_projection: dict[str, Any] | None = None


def _secret_bytes(secret: SecretStr | str) -> bytes:
    raw = secret.get_secret_value() if isinstance(secret, SecretStr) else secret
    encoded = raw.encode("utf-8")
    if len(encoded) < MIN_HMAC_SECRET_LENGTH:
        raise OperatorIdempotencyError(
            f"HMAC secret must be at least {MIN_HMAC_SECRET_LENGTH} bytes"
        )
    return encoded


def normalize_idempotency_key(raw_key: str) -> str:
    """Validate and normalize an operator-supplied idempotency key."""

    if not isinstance(raw_key, str):
        raise InvalidIdempotencyKeyError("Idempotency key must be a string")
    normalized = raw_key.strip()
    if len(normalized) < MIN_IDEMPOTENCY_KEY_LENGTH:
        raise InvalidIdempotencyKeyError(
            f"Idempotency key must be at least {MIN_IDEMPOTENCY_KEY_LENGTH} characters"
        )
    if len(normalized) > MAX_IDEMPOTENCY_KEY_LENGTH:
        raise InvalidIdempotencyKeyError(
            f"Idempotency key must not exceed {MAX_IDEMPOTENCY_KEY_LENGTH} characters"
        )
    return normalized


def compute_idempotency_key_digest(
    raw_key: str,
    *,
    hmac_secret: SecretStr | str,
    key_version: int = DEFAULT_KEY_VERSION,
) -> bytes:
    """Compute a domain-separated, versioned HMAC-SHA256 digest of the key."""

    if key_version < 1:
        raise OperatorIdempotencyError("key_version must be positive")
    normalized = normalize_idempotency_key(raw_key)
    secret_bytes = _secret_bytes(hmac_secret)
    domain_prefix = f"relayx:op-idempotency:v{key_version}:".encode("ascii")
    return hmac.new(
        secret_bytes, domain_prefix + normalized.encode("utf-8"), hashlib.sha256
    ).digest()


def compute_canonical_request_hash(
    *,
    operation: OperatorIdempotencyOperation,
    request_payload: Mapping[str, Any],
) -> bytes:
    """Compute a deterministic SHA-256 hash over operation and canonical JSON payload."""

    canonical = json.dumps(
        {
            "operation": operation.value,
            "payload": request_payload,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).digest()


def sanitize_replay_projection(
    projection: Mapping[str, Any],
    *,
    response_version: int = DEFAULT_RESPONSE_VERSION,
) -> dict[str, Any]:
    """Allowlist and validate the stored replay-result projection."""

    if response_version < 1:
        raise OperatorIdempotencyError("response_version must be positive")
    unexpected = set(projection.keys()) - _ALLOWED_PROJECTION_KEYS
    if unexpected:
        raise OperatorIdempotencyError(
            f"Replay projection contains non-allowlisted keys: {sorted(unexpected)}"
        )
    clean = dict(projection)
    clean["schema_version"] = response_version
    return clean


def _require_tenant_rls_context(session: Session, expected_tenant_id: UUID) -> None:
    """Fail closed if transaction-local relayx.tenant_id is missing or mismatched."""

    raw_setting = session.execute(
        text("SELECT NULLIF(current_setting('relayx.tenant_id', true), '')")
    ).scalar_one()
    if raw_setting is None:
        raise OperatorIdempotencyStateError("Missing transaction-local relayx.tenant_id context")
    try:
        active_tenant = UUID(str(raw_setting))
    except ValueError as exc:
        raise OperatorIdempotencyStateError("Invalid transaction-local relayx.tenant_id") from exc
    if active_tenant != expected_tenant_id:
        raise OperatorIdempotencyStateError("Transaction-local tenant_id does not match principal")


def begin_operator_idempotency(
    session: Session,
    principal: OperatorPrincipal,
    *,
    operation: OperatorIdempotencyOperation,
    idempotency_key: str,
    request_payload: Mapping[str, Any],
    hmac_secret: SecretStr | str,
    ttl: timedelta = DEFAULT_IDEMPOTENCY_TTL,
    key_version: int = DEFAULT_KEY_VERSION,
    now: datetime | None = None,
) -> OperatorIdempotencyDecision:
    """Reserve an idempotency key or return a safe replay inside the caller transaction.

    This function uses the caller's active SQLAlchemy Session and never opens,
    commits, or rolls back a transaction.
    """

    if ttl <= timedelta(0):
        raise OperatorIdempotencyError("ttl must be positive")
    subject = principal.subject.strip()
    if not subject:
        raise OperatorIdempotencyStateError("Verified principal subject cannot be empty")

    _require_tenant_rls_context(session, principal.tenant_id)

    current_time = now or datetime.now(UTC)
    expires_at = current_time + ttl
    key_digest = compute_idempotency_key_digest(
        idempotency_key, hmac_secret=hmac_secret, key_version=key_version
    )
    request_hash = compute_canonical_request_hash(
        operation=operation, request_payload=request_payload
    )

    candidate_id = uuid4()
    stmt = (
        pg_insert(OperatorRequestIdempotency)
        .values(
            id=candidate_id,
            tenant_id=principal.tenant_id,
            operator_subject=subject,
            operation=operation.value,
            idempotency_key_digest=key_digest,
            key_version=key_version,
            request_hash=request_hash,
            status="IN_PROGRESS",
            response_version=None,
            response_status_code=None,
            response_projection=null(),
            expires_at=expires_at,
            created_at=current_time,
            completed_at=None,
        )
        .on_conflict_do_nothing(constraint="uq_op_idempotency_scope_key")
        .returning(OperatorRequestIdempotency.id)
    )
    inserted_id = session.execute(stmt).scalar_one_or_none()
    if inserted_id is not None:
        return OperatorIdempotencyDecision(
            outcome=OperatorIdempotencyOutcome.ACQUIRED,
            reservation=OperatorIdempotencyReservation(
                record_id=inserted_id,
                tenant_id=principal.tenant_id,
                operator_subject=subject,
                operation=operation,
                key_version=key_version,
            ),
        )

    # Row exists: lock it FOR UPDATE so concurrent same-key transactions
    # serialize until the owner commits or rolls back.
    existing = session.execute(
        select(OperatorRequestIdempotency)
        .where(
            OperatorRequestIdempotency.tenant_id == principal.tenant_id,
            OperatorRequestIdempotency.operator_subject == subject,
            OperatorRequestIdempotency.operation == operation.value,
            OperatorRequestIdempotency.idempotency_key_digest == key_digest,
        )
        .with_for_update()
    ).scalar_one_or_none()

    if existing is None:
        # Rare race: row was deleted by cleanup right after conflict; insert once more.
        retried_id = session.execute(stmt).scalar_one_or_none()
        if retried_id is None:
            raise OperatorIdempotencyStateError("Failed to acquire idempotency reservation")
        return OperatorIdempotencyDecision(
            outcome=OperatorIdempotencyOutcome.ACQUIRED,
            reservation=OperatorIdempotencyReservation(
                record_id=retried_id,
                tenant_id=principal.tenant_id,
                operator_subject=subject,
                operation=operation,
                key_version=key_version,
            ),
        )

    if existing.expires_at <= current_time:
        # Reuse expired slot in-place via UPDATE so relayx_app needs no DELETE grant.
        session.execute(
            update(OperatorRequestIdempotency)
            .where(OperatorRequestIdempotency.id == existing.id)
            .values(
                key_version=key_version,
                request_hash=request_hash,
                status="IN_PROGRESS",
                response_version=None,
                response_status_code=None,
                response_projection=null(),
                expires_at=expires_at,
                created_at=current_time,
                completed_at=None,
            )
        )
        return OperatorIdempotencyDecision(
            outcome=OperatorIdempotencyOutcome.ACQUIRED,
            reservation=OperatorIdempotencyReservation(
                record_id=existing.id,
                tenant_id=principal.tenant_id,
                operator_subject=subject,
                operation=operation,
                key_version=key_version,
            ),
        )

    if existing.request_hash != request_hash:
        raise OperatorIdempotencyConflictError(
            "Idempotency key was already used with a different request payload"
        )

    if existing.status != "COMPLETED":
        raise OperatorIdempotencyStateError(
            "Idempotency reservation is unexpectedly IN_PROGRESS within the same lock"
        )

    return OperatorIdempotencyDecision(
        outcome=OperatorIdempotencyOutcome.REPLAY,
        response_version=existing.response_version,
        response_status_code=existing.response_status_code,
        response_projection=dict(existing.response_projection or {}),
    )


def complete_operator_idempotency(
    session: Session,
    reservation: OperatorIdempotencyReservation,
    *,
    status_code: int,
    projection: Mapping[str, Any],
    response_version: int = DEFAULT_RESPONSE_VERSION,
    now: datetime | None = None,
) -> None:
    """Persist the allowlisted replay projection for an active reservation."""

    if status_code < 100 or status_code > 599:
        raise OperatorIdempotencyError("status_code must be a valid HTTP status code")

    _require_tenant_rls_context(session, reservation.tenant_id)
    clean_projection = sanitize_replay_projection(projection, response_version=response_version)
    completed_at = now or datetime.now(UTC)

    updated = session.execute(
        update(OperatorRequestIdempotency)
        .where(
            OperatorRequestIdempotency.id == reservation.record_id,
            OperatorRequestIdempotency.tenant_id == reservation.tenant_id,
            OperatorRequestIdempotency.status == "IN_PROGRESS",
        )
        .values(
            status="COMPLETED",
            response_version=response_version,
            response_status_code=status_code,
            response_projection=clean_projection,
            completed_at=completed_at,
        )
        .returning(OperatorRequestIdempotency.id)
    ).scalar_one_or_none()

    if updated is None:
        raise OperatorIdempotencyStateError(
            "Operator idempotency reservation could not be completed"
        )


def cleanup_expired_operator_idempotency(
    session: Session,
    *,
    now: datetime | None = None,
    limit: int = 500,
) -> int:
    """Delete expired idempotency rows (intended for privileged maintenance role)."""

    if limit < 1:
        raise OperatorIdempotencyError("limit must be positive")
    cutoff = now or datetime.now(UTC)
    target_ids = (
        select(OperatorRequestIdempotency.id)
        .where(OperatorRequestIdempotency.expires_at <= cutoff)
        .order_by(OperatorRequestIdempotency.expires_at.asc())
        .limit(limit)
        .scalar_subquery()
    )
    result = session.execute(
        delete(OperatorRequestIdempotency).where(OperatorRequestIdempotency.id.in_(target_ids))
    )
    return int(result.rowcount or 0)
