"""PostgreSQL operator-request idempotency store.

Provides caller-transaction-scoped reservation, canonical request hashing,
versioned HMAC key digestion, safe replay, payload-mismatch conflict detection,
and bounded expiry/cleanup without storing raw idempotency keys or bodies.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import SecretStr
from sqlalchemy import func, null, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.operator_auth import OperatorPermission, OperatorPrincipal
from app.db.models import OperatorRequestIdempotency

DEFAULT_IDEMPOTENCY_TTL = timedelta(hours=24)
MAX_IDEMPOTENCY_TTL = timedelta(hours=24)
MAX_REPLAY_PROJECTION_BYTES = 4096
IDEMPOTENCY_KEY_BYTES = 32
IDEMPOTENCY_KEY_LENGTH = 43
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
        "outcome",
    }
)


class OperatorIdempotencyOperation(StrEnum):
    """Closed vocabulary of operator write operations using idempotency."""

    CONVERSATION_TAKEOVER = "conversation:takeover"
    CONVERSATION_RELEASE = "conversation:release"


class OperatorIdempotencyOutcome(StrEnum):
    """Typed idempotency decision returned to the caller."""

    NEW = "NEW"
    REPLAY = "REPLAY"
    PAYLOAD_CONFLICT = "PAYLOAD_CONFLICT"


class OperatorIdempotencyError(ValueError):
    """Base error for invalid operator idempotency inputs or state."""


class InvalidIdempotencyKeyError(OperatorIdempotencyError):
    """Raised when the caller supplies a missing, short, or malformed key."""


class OperatorIdempotencyStateError(OperatorIdempotencyError):
    """Raised when completing/cleaning up an invalid or missing reservation."""


@dataclass(frozen=True, slots=True)
class OperatorIdempotencyReservation:
    """Handle to an in-progress idempotency reservation inside the caller tx."""

    record_id: UUID
    tenant_id: UUID
    conversation_id: UUID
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
    """Require a canonical unpadded base64url token containing 256 random bits."""

    if not isinstance(raw_key, str):
        raise InvalidIdempotencyKeyError("Idempotency key must be a string")
    if (
        len(raw_key) != IDEMPOTENCY_KEY_LENGTH
        or re.fullmatch(r"[A-Za-z0-9_-]{43}", raw_key) is None
    ):
        raise InvalidIdempotencyKeyError(
            "Idempotency key must be a 43-character base64url token from 32 CSPRNG bytes"
        )
    try:
        decoded = base64.urlsafe_b64decode(raw_key + "=")
    except (ValueError, base64.binascii.Error) as exc:
        raise InvalidIdempotencyKeyError("Idempotency key is not canonical base64url") from exc
    canonical = base64.urlsafe_b64encode(decoded).decode("ascii").rstrip("=")
    if len(decoded) != IDEMPOTENCY_KEY_BYTES or canonical != raw_key:
        raise InvalidIdempotencyKeyError(
            "Idempotency key must encode exactly 32 CSPRNG bytes"
        )
    return raw_key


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
    encoded = canonical.encode("utf-8")
    if len(encoded) > 65_536:
        raise OperatorIdempotencyError("Canonical request payload exceeds 64 KiB")
    return hashlib.sha256(encoded).digest()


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
    if "operation" in clean and clean["operation"] not in {
        item.value for item in OperatorIdempotencyOperation
    }:
        raise OperatorIdempotencyError("Replay projection contains an unknown operation")
    for key in ("conversation_id", "resource_id"):
        if key in clean:
            if not isinstance(clean[key], str):
                raise OperatorIdempotencyError(f"Replay projection {key} must be a UUID string")
            try:
                UUID(clean[key])
            except ValueError as exc:
                raise OperatorIdempotencyError(
                    f"Replay projection {key} must be a UUID string"
                ) from exc
    if "human_owned" in clean and not isinstance(clean["human_owned"], bool):
        raise OperatorIdempotencyError("Replay projection human_owned must be boolean")
    for key in ("status", "outcome"):
        if key in clean and (not isinstance(clean[key], str) or len(clean[key]) > 80):
            raise OperatorIdempotencyError(f"Replay projection {key} must be a bounded string")
    clean["schema_version"] = response_version
    try:
        encoded = json.dumps(
            clean,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise OperatorIdempotencyError("Replay projection must be JSON-safe") from exc
    if len(encoded) > MAX_REPLAY_PROJECTION_BYTES:
        raise OperatorIdempotencyError("Replay projection exceeds 4 KiB")
    return clean


def _require_tenant_rls_context(session: Session, expected_tenant_id: UUID) -> None:
    """Require the caller-owned active transaction and its matching tenant RLS context."""

    if not session.in_transaction():
        raise OperatorIdempotencyStateError("An active caller-owned transaction is required")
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
) -> OperatorIdempotencyDecision:
    """Reserve an idempotency key or return a safe replay inside the caller transaction.

    This function uses the caller's active SQLAlchemy Session and never opens,
    commits, or rolls back a transaction.
    """

    if ttl <= timedelta(0):
        raise OperatorIdempotencyError("ttl must be positive")
    if ttl > MAX_IDEMPOTENCY_TTL:
        raise OperatorIdempotencyError("ttl must not exceed 24 hours")
    if not isinstance(operation, OperatorIdempotencyOperation):
        raise OperatorIdempotencyError("Unsupported idempotency operation")
    subject = principal.subject.strip()
    if not subject:
        raise OperatorIdempotencyStateError("Verified principal subject cannot be empty")

    _require_tenant_rls_context(session, principal.tenant_id)

    if len(subject) > 160:
        raise OperatorIdempotencyStateError("Verified principal subject exceeds 160 characters")
    required_permission = (
        OperatorPermission.CONVERSATION_TAKEOVER
        if operation == OperatorIdempotencyOperation.CONVERSATION_TAKEOVER
        else OperatorPermission.CONVERSATION_RELEASE
    )
    if required_permission not in principal.permissions:
        raise OperatorIdempotencyStateError(
            "Operator principal lacks permission for this operation"
        )
    raw_conversation_id = request_payload.get("conversation_id")
    if not isinstance(raw_conversation_id, str):
        raise OperatorIdempotencyError("request_payload must include conversation_id")
    try:
        conversation_id = UUID(raw_conversation_id)
    except ValueError as exc:
        raise OperatorIdempotencyError("request_payload conversation_id must be a UUID") from exc
    current_time = session.scalar(select(func.clock_timestamp()))
    if current_time is None:
        raise OperatorIdempotencyStateError("Database clock is unavailable")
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
            conversation_id=conversation_id,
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
            outcome=OperatorIdempotencyOutcome.NEW,
            reservation=OperatorIdempotencyReservation(
                record_id=inserted_id,
                tenant_id=principal.tenant_id,
                conversation_id=conversation_id,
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
            outcome=OperatorIdempotencyOutcome.NEW,
            reservation=OperatorIdempotencyReservation(
                record_id=retried_id,
                tenant_id=principal.tenant_id,
                conversation_id=conversation_id,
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
                conversation_id=conversation_id,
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
            outcome=OperatorIdempotencyOutcome.NEW,
            reservation=OperatorIdempotencyReservation(
                record_id=existing.id,
                tenant_id=principal.tenant_id,
                conversation_id=conversation_id,
                operator_subject=subject,
                operation=operation,
                key_version=key_version,
            ),
        )

    if existing.request_hash != request_hash:
        return OperatorIdempotencyDecision(
            outcome=OperatorIdempotencyOutcome.PAYLOAD_CONFLICT,
            response_status_code=409,
            response_projection={
                "schema_version": DEFAULT_RESPONSE_VERSION,
                "outcome": "PAYLOAD_CONFLICT",
            },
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
) -> None:
    """Persist the allowlisted replay projection for an active reservation."""

    if status_code not in {200, 409}:
        raise OperatorIdempotencyError("Only deterministic 200 or 409 outcomes may be replayed")

    _require_tenant_rls_context(session, reservation.tenant_id)
    clean_projection = sanitize_replay_projection(projection, response_version=response_version)

    updated = session.execute(
        update(OperatorRequestIdempotency)
        .where(
            OperatorRequestIdempotency.id == reservation.record_id,
            OperatorRequestIdempotency.tenant_id == reservation.tenant_id,
            OperatorRequestIdempotency.conversation_id == reservation.conversation_id,
            OperatorRequestIdempotency.operator_subject == reservation.operator_subject,
            OperatorRequestIdempotency.operation == reservation.operation.value,
            OperatorRequestIdempotency.key_version == reservation.key_version,
            OperatorRequestIdempotency.status == "IN_PROGRESS",
        )
        .values(
            status="COMPLETED",
            response_version=response_version,
            response_status_code=status_code,
            response_projection=clean_projection,
            completed_at=func.clock_timestamp(),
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
    limit: int = 500,
) -> int:
    """Purge expired rows through the bounded tenant-scoped maintenance function."""

    if limit < 1 or limit > 5000:
        raise OperatorIdempotencyError("limit must be between 1 and 5000")
    if not session.in_transaction():
        raise OperatorIdempotencyStateError("An active caller-owned transaction is required")
    raw_setting = session.execute(
        text("SELECT NULLIF(current_setting('relayx.tenant_id', true), '')")
    ).scalar_one()
    if raw_setting is None:
        raise OperatorIdempotencyStateError(
            "Tenant RLS context is required for idempotency cleanup"
        )
    result = session.execute(
        text("SELECT public.relayx_purge_operator_request_idempotency(:limit)"),
        {"limit": limit},
    )
    return int(result.scalar_one())
