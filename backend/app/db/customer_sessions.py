"""PostgreSQL-backed customer grant, session and CSRF provider.

The application role only receives the fixed-purpose digest bootstrap function.
Every authoritative row is re-read under transaction-local FORCE RLS before it
is used. Raw grant/session bearers exist only in the caller's process memory.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Protocol
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.db.models import (
    Conversation,
    CustomerAccessGrant,
    CustomerReference,
    CustomerSession,
    Shipment,
)
from app.db.session import set_tenant_context
from app.domain.customer_chat_contracts import CustomerGrantExchangeResult
from app.services.customer_chat import CustomerSessionContext


@dataclass(frozen=True, slots=True)
class CustomerCsrfKeyMaterial:
    """Versioned session-CSRF key; secret material is excluded from repr."""

    key_version: int
    secret: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if isinstance(self.key_version, bool) or self.key_version < 1:
            raise ValueError("CSRF key version must be positive")
        if not isinstance(self.secret, bytes) or len(self.secret) < 32:
            raise ValueError("CSRF key material must contain at least 32 bytes")


class CustomerCsrfKeyResolver(Protocol):
    """Resolve both active and retained CSRF keys for live session versions."""

    def current_key(self) -> CustomerCsrfKeyMaterial: ...

    def key_for(self, key_version: int) -> CustomerCsrfKeyMaterial: ...

    def key_versions(self) -> tuple[int, ...]: ...


class MappingCustomerCsrfKeyResolver:
    """Small immutable key ring suitable for injection from a secret manager."""

    def __init__(self, *, current_version: int, keys: Mapping[int, bytes]) -> None:
        copied = dict(keys)
        if (
            not copied
            or len(copied) > 8
            or isinstance(current_version, bool)
            or not isinstance(current_version, int)
            or current_version < 1
            or any(
                isinstance(version, bool)
                or not isinstance(version, int)
                or version < 1
                for version in copied
            )
            or current_version != max(copied)
        ):
            raise ValueError(
                "CSRF key ring must contain up to eight versions with the highest active"
            )
        self._keys = {
            version: CustomerCsrfKeyMaterial(version, secret) for version, secret in copied.items()
        }
        self._current_version = current_version

    def current_key(self) -> CustomerCsrfKeyMaterial:
        return self.key_for(self._current_version)

    def key_for(self, key_version: int) -> CustomerCsrfKeyMaterial:
        material = self._keys.get(key_version)
        if material is None:
            raise ValueError("CSRF key version is unavailable")
        return material

    def key_versions(self) -> tuple[int, ...]:
        return tuple(sorted(self._keys))


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime values must be timezone-aware")
    return value.astimezone(UTC)


def _digest_bearer(value: str | None) -> bytes | None:
    if not isinstance(value, str) or not 32 <= len(value) <= 256:
        return None
    return hashlib.sha256(value.encode("utf-8")).digest()


def _context(row: CustomerSession, customer_reference_id: UUID) -> CustomerSessionContext:
    return CustomerSessionContext(
        tenant_id=row.tenant_id,
        customer_reference_id=customer_reference_id,
        conversation_id=row.conversation_id,
        session_id=row.id,
        session_token_digest=bytes(row.session_digest),
        idle_expires_at=row.idle_expires_at,
        absolute_expires_at=row.absolute_expires_at,
        csrf_version=row.csrf_version,
        csrf_key_version=row.csrf_key_version,
    )


class PostgresCustomerSessionProvider:
    """Atomic one-time grant exchange and forced-RLS session/CSRF validation."""

    IDLE_TTL = timedelta(minutes=30)
    ABSOLUTE_TTL = timedelta(hours=8)
    _CSRF_DOMAIN = b"relayx.customer-session-csrf.v1\x00"

    def __init__(self, engine: Engine, csrf_key_resolver: CustomerCsrfKeyResolver) -> None:
        self._engine = engine
        self._csrf_keys = csrf_key_resolver

    @staticmethod
    def _lookup_bootstrap_id(
        session: Session, token_kind: str, token_digest: bytes
    ) -> tuple[UUID, UUID] | None:
        result = session.execute(
            text(
                "SELECT tenant_id, entity_id "
                "FROM public.relayx_customer_token_lookup(:kind, :digest)"
            ),
            {"kind": token_kind, "digest": token_digest},
        ).first()
        if result is None:
            return None
        return result[0], result[1]

    def exchange_grant(
        self,
        raw_token: str,
        *,
        now: datetime,
    ) -> CustomerGrantExchangeResult | None:
        """Consume one active grant and create one session in a single transaction."""

        grant_digest = _digest_bearer(raw_token)
        if grant_digest is None:
            return None
        current_time = _utc(now)
        cookie_value = secrets.token_urlsafe(32)
        session_digest = hashlib.sha256(cookie_value.encode("utf-8")).digest()
        csrf_key = self._csrf_keys.current_key()

        with Session(self._engine, expire_on_commit=False) as db:
            with db.begin():
                scope = self._lookup_bootstrap_id(db, "GRANT", grant_digest)
                if scope is None:
                    return None
                tenant_id, grant_id = scope
                set_tenant_context(db, tenant_id)
                grant = db.scalar(
                    select(CustomerAccessGrant)
                    .where(
                        CustomerAccessGrant.tenant_id == tenant_id,
                        CustomerAccessGrant.id == grant_id,
                    )
                    .with_for_update()
                )
                if (
                    grant is None
                    or grant.status != "ACTIVE"
                    or grant.expires_at <= current_time
                    or not hmac.compare_digest(bytes(grant.token_digest), grant_digest)
                ):
                    if (
                        grant is not None
                        and grant.status == "ACTIVE"
                        and grant.expires_at <= current_time
                    ):
                        grant.status = "EXPIRED"
                    return None

                scope_row = db.execute(
                    select(Conversation, Shipment.customer_reference_id)
                    .join(
                        Shipment,
                        (Shipment.tenant_id == Conversation.tenant_id)
                        & (Shipment.id == Conversation.shipment_id),
                    )
                    .where(
                        Conversation.tenant_id == tenant_id,
                        Conversation.id == grant.conversation_id,
                    )
                ).first()
                if scope_row is None or scope_row[1] is None:
                    # Do not consume a grant whose shipment has no canonical customer.
                    return None
                customer_reference_id = scope_row[1]
                customer_exists = db.scalar(
                    select(CustomerReference.id).where(
                        CustomerReference.tenant_id == tenant_id,
                        CustomerReference.id == customer_reference_id,
                    )
                )
                if customer_exists is None:
                    return None

                grant.status = "EXCHANGED"
                grant.exchanged_at = current_time
                absolute_expires_at = current_time + self.ABSOLUTE_TTL
                idle_expires_at = min(current_time + self.IDLE_TTL, absolute_expires_at)
                session_row = CustomerSession(
                    tenant_id=tenant_id,
                    conversation_id=grant.conversation_id,
                    grant_id=grant.id,
                    session_digest=session_digest,
                    status="ACTIVE",
                    expires_at=min(idle_expires_at, absolute_expires_at),
                    idle_expires_at=idle_expires_at,
                    absolute_expires_at=absolute_expires_at,
                    csrf_version=1,
                    csrf_key_version=csrf_key.key_version,
                    created_at=current_time,
                )
                db.add(session_row)
                db.flush()
                context = _context(session_row, customer_reference_id)

        return CustomerGrantExchangeResult(context=context, cookie_value=cookie_value)

    def _load_session_context(
        self,
        db: Session,
        *,
        context: CustomerSessionContext,
        now: datetime,
        lock: bool,
    ) -> tuple[CustomerSession, UUID] | None:
        statement = select(CustomerSession).where(
            CustomerSession.tenant_id == context.tenant_id,
            CustomerSession.id == context.session_id,
            CustomerSession.conversation_id == context.conversation_id,
            CustomerSession.session_digest == context.session_token_digest,
        )
        if lock:
            statement = statement.with_for_update()
        row = db.scalar(statement)
        if row is None or row.status != "ACTIVE":
            return None
        scope = db.execute(
            select(Conversation, Shipment.customer_reference_id)
            .join(
                Shipment,
                (Shipment.tenant_id == Conversation.tenant_id)
                & (Shipment.id == Conversation.shipment_id),
            )
            .where(
                Conversation.tenant_id == context.tenant_id,
                Conversation.id == row.conversation_id,
            )
        ).first()
        if scope is None or scope[1] is None or scope[1] != context.customer_reference_id:
            return None
        if row.idle_expires_at <= now or row.absolute_expires_at <= now or row.expires_at <= now:
            row.status = "EXPIRED"
            return None
        return row, scope[1]

    def resolve_session(
        self,
        cookie_value: str | None,
        *,
        now: datetime,
        touch_idle: bool,
    ) -> CustomerSessionContext | None:
        """Resolve a cookie by digest, then revalidate and touch it under tenant RLS."""

        session_digest = _digest_bearer(cookie_value)
        if session_digest is None:
            return None
        current_time = _utc(now)
        with Session(self._engine, expire_on_commit=False) as db:
            with db.begin():
                scope = self._lookup_bootstrap_id(db, "SESSION", session_digest)
                if scope is None:
                    return None
                tenant_id, session_id = scope
                set_tenant_context(db, tenant_id)
                row = db.scalar(
                    select(CustomerSession)
                    .where(
                        CustomerSession.tenant_id == tenant_id,
                        CustomerSession.id == session_id,
                        CustomerSession.session_digest == session_digest,
                    )
                    .with_for_update()
                )
                if row is None or row.status != "ACTIVE":
                    return None
                customer_scope = db.execute(
                    select(Conversation, Shipment.customer_reference_id)
                    .join(
                        Shipment,
                        (Shipment.tenant_id == Conversation.tenant_id)
                        & (Shipment.id == Conversation.shipment_id),
                    )
                    .where(
                        Conversation.tenant_id == tenant_id,
                        Conversation.id == row.conversation_id,
                    )
                ).first()
                if customer_scope is None or customer_scope[1] is None:
                    return None
                customer_reference_id = customer_scope[1]
                if row.idle_expires_at <= current_time or row.absolute_expires_at <= current_time:
                    row.status = "EXPIRED"
                    return None
                if row.expires_at <= current_time:
                    row.status = "EXPIRED"
                    return None
                if touch_idle:
                    next_idle = min(
                        max(row.idle_expires_at, current_time + self.IDLE_TTL),
                        row.absolute_expires_at,
                    )
                    if next_idle > row.idle_expires_at:
                        row.idle_expires_at = next_idle
                        row.expires_at = min(next_idle, row.absolute_expires_at)
                return _context(row, customer_reference_id)

    def _derive_csrf(self, context: CustomerSessionContext) -> str:
        key = self._csrf_keys.key_for(context.csrf_key_version)
        absolute = (
            _utc(context.absolute_expires_at).isoformat(timespec="microseconds").encode("ascii")
        )
        payload = (
            self._CSRF_DOMAIN
            + context.session_token_digest
            + b"\x00"
            + str(context.csrf_version).encode("ascii")
            + b"\x00"
            + absolute
        )
        signature = hmac.new(key.secret, payload, hashlib.sha256).digest()
        return base64.urlsafe_b64encode(signature).rstrip(b"=").decode("ascii")

    def current_csrf_token(self, context: CustomerSessionContext) -> str:
        """Derive a deterministic token; repeated GETs with an unchanged version are stable."""
        return self._derive_csrf(context)

    def validate_csrf_token(
        self,
        context: CustomerSessionContext,
        supplied_token: str,
    ) -> bool:
        """Validate against the *current database version*, not a stale context snapshot."""
        if not isinstance(supplied_token, str) or not supplied_token:
            return False
        with Session(self._engine, expire_on_commit=False) as db:
            with db.begin():
                set_tenant_context(db, context.tenant_id)
                now = db.scalar(select(func.clock_timestamp()))
                loaded = self._load_session_context(
                    db,
                    context=context,
                    now=_utc(now),
                    lock=True,
                )
                if loaded is None:
                    return False
                row, customer_reference_id = loaded
                current_context = _context(row, customer_reference_id)
                expected = self._derive_csrf(current_context)
                return hmac.compare_digest(expected, supplied_token)

    def rotate_csrf_token(
        self,
        context: CustomerSessionContext,
        *,
        supplied_token: str,
        now: datetime,
    ) -> CustomerSessionContext | None:
        """Compare-and-swap csrf_version; the previous derived token stops validating."""

        current_time = _utc(now)
        if not isinstance(supplied_token, str) or not hmac.compare_digest(
            self._derive_csrf(context), supplied_token
        ):
            return None
        with Session(self._engine, expire_on_commit=False) as db:
            with db.begin():
                set_tenant_context(db, context.tenant_id)
                loaded = self._load_session_context(
                    db,
                    context=context,
                    now=current_time,
                    lock=True,
                )
                if loaded is None:
                    return None
                row, customer_reference_id = loaded
                # Row lock + expected-version predicate is an explicit CAS.
                if (
                    row.csrf_version != context.csrf_version
                    or row.csrf_key_version != context.csrf_key_version
                ):
                    return None
                row.csrf_version = context.csrf_version + 1
                db.flush()
                return _context(row, customer_reference_id)
