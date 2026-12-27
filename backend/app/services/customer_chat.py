"""Application boundary for durable customer web-chat commands.

STOP and ordinary inbound messages share the same customer-message idempotency
namespace. This layer derives a request hash and asks an injected HMAC key
resolver to digest the raw header for the verified customer scope. It never
persists or logs the raw Idempotency-Key and never invokes an LLM/interpreter.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from app.domain.conversation import SupportedLanguage
from app.domain.customer_chat_contracts import (
    CUSTOMER_PROPOSAL_CONFIRMATION_NAMESPACE,
    CustomerProposalConfirmation,
)
from app.schemas.customer_chat import (
    CustomerConversationResponse,
    CustomerMessageQueuedResponse,
    CustomerRenderAckResponse,
)
from app.services.conversations.policy import detect_opt_out


@dataclass(frozen=True, slots=True)
class CustomerSessionContext:
    """Server-derived identity and immutable session deadline metadata."""

    tenant_id: UUID
    customer_reference_id: UUID
    conversation_id: UUID
    session_id: UUID
    session_token_digest: bytes = field(repr=False)
    idle_expires_at: datetime
    absolute_expires_at: datetime
    csrf_version: int
    csrf_key_version: int

    def __post_init__(self) -> None:
        for name in ("idle_expires_at", "absolute_expires_at"):
            value = getattr(self, name)
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError(f"{name} must be timezone-aware")
        if self.absolute_expires_at <= self.idle_expires_at:
            # Idle may be capped at absolute expiry, in which case equality is valid.
            if self.absolute_expires_at != self.idle_expires_at:
                raise ValueError("idle expiry cannot exceed absolute expiry")
        if len(self.session_token_digest) != 32:
            raise ValueError("session token digest must be 32 bytes")
        if self.csrf_version < 1 or self.csrf_key_version < 1:
            raise ValueError("CSRF versions must be positive")

    @property
    def expires_at(self) -> datetime:
        return min(self.idle_expires_at, self.absolute_expires_at)

    @property
    def csrf_expires_at(self) -> datetime:
        return self.absolute_expires_at


@dataclass(frozen=True, slots=True)
class CustomerIdempotencyKey:
    key_version: int
    key_digest: bytes
    candidate_digests: tuple[tuple[int, bytes], ...] = ()


@dataclass(frozen=True, slots=True)
class CustomerHmacKeyMaterial:
    """Dedicated idempotency HMAC secret and positive key version.

    The secret is never rendered in repr/logs. It must come from a dedicated
    secret-manager/configuration adapter, not the JWT or TMS credential.
    """

    key_version: int
    secret: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if isinstance(self.key_version, bool) or self.key_version < 1:
            raise ValueError("customer idempotency key version must be positive")
        if not isinstance(self.secret, bytes) or len(self.secret) < 32:
            raise ValueError("customer idempotency HMAC secret must contain at least 32 bytes")


class CustomerMessageHmacKeyResolver(Protocol):
    """Resolve active and retained dedicated keys; never return browser credentials."""

    def current_key(self) -> CustomerHmacKeyMaterial: ...

    def key_for(self, key_version: int) -> CustomerHmacKeyMaterial: ...

    def key_versions(self) -> tuple[int, ...]: ...


class VersionedCustomerMessageKeyDigester:
    """Domain-separated HMAC-SHA256 digester for customer-message request keys.

    Scope intentionally excludes session_id so a retry after session refresh or
    re-exchange keeps the same digest. New records use the current key version;
    historical candidates let persistence replay records written under retained
    versions. Keep old HMAC versions available until every idempotency record
    written with them has expired (24 hours for message/render/confirmation keys).
    """

    _DOMAIN = "relayx.customer-message-idempotency.v1"

    def __init__(self, resolver: CustomerMessageHmacKeyResolver) -> None:
        self._resolver = resolver

    def digest(
        self,
        *,
        tenant_id: UUID,
        customer_reference_id: UUID,
        operation_namespace: str,
        raw_key: str,
    ) -> CustomerIdempotencyKey:
        if not operation_namespace or len(operation_namespace) > 80:
            raise ValueError("customer idempotency namespace is invalid")
        if not isinstance(raw_key, str) or not raw_key:
            raise ValueError("customer idempotency key is required")
        current = self._resolver.current_key()
        versions = self._resolver.key_versions()
        if (
            not isinstance(current, CustomerHmacKeyMaterial)
            or not isinstance(versions, tuple)
            or not versions
            or len(versions) != len(set(versions))
            or any(
                isinstance(version, bool) or not isinstance(version, int) or version < 1
                for version in versions
            )
            or current.key_version != max(versions)
            or current.key_version not in versions
        ):
            raise ValueError("customer idempotency key material is invalid")

        candidates: list[tuple[int, bytes]] = []
        for version in sorted(versions, reverse=True):
            material = self._resolver.key_for(version)
            if (
                not isinstance(material, CustomerHmacKeyMaterial)
                or material.key_version != version
                or not isinstance(material.secret, bytes)
                or len(material.secret) < 32
            ):
                raise ValueError("customer idempotency key material is invalid")
            canonical_scope = json.dumps(
                {
                    "domain": self._DOMAIN,
                    "tenant_id": str(tenant_id),
                    "customer_reference_id": str(customer_reference_id),
                    "operation_namespace": operation_namespace,
                    "raw_key": raw_key,
                    "key_version": version,
                },
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            digest = hmac.new(material.secret, canonical_scope, hashlib.sha256).digest()
            candidates.append((version, digest))

        current_digest = next(
            digest for version, digest in candidates if version == current.key_version
        )
        return CustomerIdempotencyKey(
            key_version=current.key_version,
            key_digest=current_digest,
            candidate_digests=tuple(candidates),
        )


class CustomerMessageKeyDigester(Protocol):
    """SENTINEL-backed, versioned HMAC key resolver; raw keys never cross storage."""

    def digest(
        self,
        *,
        tenant_id: UUID,
        customer_reference_id: UUID,
        operation_namespace: str,
        raw_key: str,
    ) -> CustomerIdempotencyKey: ...


@dataclass(frozen=True, slots=True)
class CustomerMessageCommand:
    text: str = field(repr=False)
    language_hint: SupportedLanguage | None
    operation_namespace: str
    key_version: int
    key_digest: bytes
    request_hash: bytes
    request_id: str
    now: datetime
    key_candidates: tuple[tuple[int, bytes], ...] = ()
    request_hash_candidates: tuple[tuple[int, bytes], ...] = ()


class CustomerChatPersistence(Protocol):
    """SENTINEL adapter contract; each mutation is one caller-owned DB transaction.

    Customer-message idempotency is shared by ordinary messages and STOP and is
    scoped by tenant + verified CustomerReference + operation namespace + HMAC
    key digest, never by session ID. The adapter follows the lock order
    CustomerReference -> Conversation (when needed) -> OutboxEvent -> Message.
    """

    def accept_customer_message(
        self,
        *,
        context: CustomerSessionContext,
        command: CustomerMessageCommand,
    ) -> CustomerMessageQueuedResponse:
        """Persist/replay inbound Message + 24h idempotency + OutboxEvent(message_id)."""

    def record_customer_stop(
        self,
        *,
        context: CustomerSessionContext,
        command: CustomerMessageCommand,
    ) -> CustomerMessageQueuedResponse:
        """Use the same message idempotency store; atomically suppress and enqueue OPT_OUT."""

    def record_render_ack(
        self,
        *,
        context: CustomerSessionContext,
        message_id: UUID,
        operation_namespace: str,
        key_version: int,
        key_digest: bytes,
        key_candidates: tuple[tuple[int, bytes], ...],
        request_id: str,
        now: datetime,
    ) -> CustomerRenderAckResponse:
        """Idempotently append DISPLAYED evidence for a bound OUTBOUND message."""

    def get_customer_conversation(
        self,
        *,
        context: CustomerSessionContext,
        request_id: str,
    ) -> CustomerConversationResponse:
        """Read only the conversation and its allowlisted renderable messages."""

    def confirm_customer_proposal(
        self,
        *,
        context: CustomerSessionContext,
        proposal_id: UUID,
        operation_namespace: str,
        key_version: int,
        key_digest: bytes,
        key_candidates: tuple[tuple[int, bytes], ...],
        request_hash: bytes,
        request_id: str,
        now: datetime,
    ) -> CustomerProposalConfirmation:
        """Persist one explicit proposal confirmation in a single tenant transaction."""


class CustomerChatRequestError(ValueError):
    """Safe request error; callers translate this to the public API envelope."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class CustomerChatPersistenceError(RuntimeError):
    """Sanitized adapter failure; callers must not surface DB/driver details."""

    def __init__(self, code: str = "PERSISTENCE_UNAVAILABLE") -> None:
        super().__init__(code)
        self.code = code


class CustomerChatService:
    """Deterministic customer-chat application service over SENTINEL persistence."""

    CUSTOMER_MESSAGE_NAMESPACE = "customer-message"
    CUSTOMER_MESSAGE_REQUEST_HASH_NAMESPACE = "customer-message-request-hash"
    RENDER_ACK_NAMESPACE = "customer-render-ack"

    def __init__(
        self,
        persistence: CustomerChatPersistence,
        key_digester: CustomerMessageKeyDigester,
    ) -> None:
        self._persistence = persistence
        self._key_digester = key_digester

    @staticmethod
    def _validate_idempotency_key(value: str | None) -> str:
        if not isinstance(value, str) or not value.strip():
            raise CustomerChatRequestError(
                "IDEMPOTENCY_KEY_REQUIRED",
                "Idempotency-Key header is required.",
                400,
            )
        normalized = value.strip()
        if len(normalized.encode("utf-8")) < 32 or len(normalized) > 256:
            raise CustomerChatRequestError(
                "IDEMPOTENCY_KEY_INVALID",
                "Idempotency-Key must contain at least 32 bytes.",
                400,
            )
        return normalized

    def _digest_key(
        self,
        *,
        context: CustomerSessionContext,
        operation_namespace: str,
        raw_key: str,
    ) -> CustomerIdempotencyKey:
        try:
            result = self._key_digester.digest(
                tenant_id=context.tenant_id,
                customer_reference_id=context.customer_reference_id,
                operation_namespace=operation_namespace,
                raw_key=raw_key,
            )
        except Exception:
            raise CustomerChatPersistenceError() from None
        if (
            not isinstance(result, CustomerIdempotencyKey)
            or result.key_version < 1
            or not isinstance(result.key_digest, bytes)
            or len(result.key_digest) != 32
        ):
            raise CustomerChatPersistenceError()
        return result

    def _request_hash(
        self,
        *,
        context: CustomerSessionContext,
        text: str,
        language_hint: SupportedLanguage | None,
    ) -> CustomerIdempotencyKey:
        """Return a purpose-separated keyed fingerprint, never a raw-text SHA."""
        canonical = json.dumps(
            {
                "conversation_id": str(context.conversation_id),
                "language_hint": language_hint.value if language_hint is not None else None,
                "text": text,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return self._digest_key(
            context=context,
            operation_namespace=self.CUSTOMER_MESSAGE_REQUEST_HASH_NAMESPACE,
            raw_key=canonical.hex(),
        )

    def get_conversation(
        self,
        *,
        context: CustomerSessionContext,
        request_id: str,
    ) -> CustomerConversationResponse:
        try:
            return self._persistence.get_customer_conversation(
                context=context,
                request_id=request_id,
            )
        except CustomerChatRequestError:
            raise
        except Exception:
            raise CustomerChatPersistenceError() from None

    def submit_message(
        self,
        *,
        context: CustomerSessionContext,
        text: str,
        language_hint: SupportedLanguage | None,
        idempotency_key: str | None,
        request_id: str,
        now: datetime | None = None,
    ) -> CustomerMessageQueuedResponse:
        """Accept inbound text; deterministic STOP bypasses all interpretation."""

        if not isinstance(text, str) or not text.strip():
            raise CustomerChatRequestError(
                "VALIDATION_ERROR",
                "Message text must not be blank.",
                422,
            )
        if len(text) > 2000:
            raise CustomerChatRequestError(
                "VALIDATION_ERROR",
                "Message text exceeds the 2000 character limit.",
                422,
            )
        if now is not None and (now.tzinfo is None or now.utcoffset() is None):
            raise ValueError("now must be timezone-aware")

        raw_key = self._validate_idempotency_key(idempotency_key)
        operation_namespace = self.CUSTOMER_MESSAGE_NAMESPACE
        key = self._digest_key(
            context=context,
            operation_namespace=operation_namespace,
            raw_key=raw_key,
        )
        request_fingerprint = self._request_hash(
            context=context,
            text=text,
            language_hint=language_hint,
        )
        if request_fingerprint.key_version != key.key_version:
            # A key rotation between the two digests must not bind a request
            # fingerprint to a different version than the idempotency record.
            raise CustomerChatPersistenceError()
        command = CustomerMessageCommand(
            text=text,
            language_hint=language_hint,
            operation_namespace=operation_namespace,
            key_version=key.key_version,
            key_digest=key.key_digest,
            request_hash=request_fingerprint.key_digest,
            request_hash_candidates=request_fingerprint.candidate_digests,
            request_id=request_id,
            now=(now or datetime.now(UTC)).astimezone(UTC),
            key_candidates=key.candidate_digests,
        )
        try:
            if detect_opt_out(text):
                return self._persistence.record_customer_stop(
                    context=context,
                    command=command,
                )
            return self._persistence.accept_customer_message(
                context=context,
                command=command,
            )
        except CustomerChatRequestError as exc:
            if exc.code == "IDEMPOTENCY_KEY_CONFLICT":
                raise CustomerChatRequestError(
                    "IDEMPOTENCY_CONFLICT",
                    str(exc),
                    exc.status_code,
                ) from None
            raise
        except Exception:
            raise CustomerChatPersistenceError() from None

    def acknowledge_rendered_message(
        self,
        *,
        context: CustomerSessionContext,
        message_id: UUID,
        idempotency_key: str | None,
        request_id: str,
        now: datetime | None = None,
    ) -> CustomerRenderAckResponse:
        """Record DISPLAYED only after the frontend confirms actual DOM render."""

        if message_id.int == 0:
            raise CustomerChatRequestError("MESSAGE_NOT_FOUND", "Message was not found.", 404)
        if now is not None and (now.tzinfo is None or now.utcoffset() is None):
            raise ValueError("now must be timezone-aware")

        raw_key = self._validate_idempotency_key(idempotency_key)
        # Render-ACK idempotency is operation-scoped, not message-scoped.
        # Reusing a key for a different message must find the original receipt;
        # persistence then detects the changed message_id/request_hash and
        # returns IDEMPOTENCY_KEY_CONFLICT rather than MESSAGE_NOT_FOUND.
        operation_namespace = self.RENDER_ACK_NAMESPACE
        key = self._digest_key(
            context=context,
            operation_namespace=operation_namespace,
            raw_key=raw_key,
        )
        try:
            return self._persistence.record_render_ack(
                context=context,
                message_id=message_id,
                operation_namespace=operation_namespace,
                key_version=key.key_version,
                key_digest=key.key_digest,
                key_candidates=key.candidate_digests,
                request_id=request_id,
                now=(now or datetime.now(UTC)).astimezone(UTC),
            )
        except CustomerChatRequestError:
            raise
        except Exception:
            raise CustomerChatPersistenceError() from None

    def confirm_proposal(
        self,
        *,
        context: CustomerSessionContext,
        proposal_id: UUID,
        idempotency_key: str | None,
        request_id: str,
        now: datetime | None = None,
    ) -> CustomerProposalConfirmation:
        """Confirm one pending proposal using an opaque proposal-scoped key digest.

        Calling this method represents an explicit confirmation action from the
        authenticated customer UI. It does not dispatch TMS work or imply that a
        carrier-side reattempt has completed.
        """
        if not isinstance(proposal_id, UUID) or proposal_id.int == 0:
            raise CustomerChatRequestError(
                "CUSTOMER_PROPOSAL_NOT_FOUND",
                "The customer confirmation is no longer available.",
                404,
            )
        if now is not None and (now.tzinfo is None or now.utcoffset() is None):
            raise ValueError("now must be timezone-aware")
        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 160:
            raise CustomerChatRequestError(
                "INVALID_REQUEST",
                "The customer confirmation request is invalid.",
                400,
            )

        raw_key = self._validate_idempotency_key(idempotency_key)
        key = self._digest_key(
            context=context,
            operation_namespace=CUSTOMER_PROPOSAL_CONFIRMATION_NAMESPACE,
            # A key reused for a different proposal is a distinct idempotency scope.
            raw_key=f"{proposal_id.hex}:{raw_key}",
        )
        canonical = json.dumps(
            {
                "conversation_id": str(context.conversation_id),
                "operation": "CONFIRM_REATTEMPT_PROPOSAL",
                "proposal_id": str(proposal_id),
                "schema_version": 1,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        request_hash = hashlib.sha256(canonical).digest()
        try:
            result = self._persistence.confirm_customer_proposal(
                context=context,
                proposal_id=proposal_id,
                operation_namespace=CUSTOMER_PROPOSAL_CONFIRMATION_NAMESPACE,
                key_version=key.key_version,
                key_digest=key.key_digest,
                key_candidates=key.candidate_digests,
                request_hash=request_hash,
                request_id=request_id,
                now=(now or datetime.now(UTC)).astimezone(UTC),
            )
        except CustomerChatRequestError:
            raise
        except Exception:
            raise CustomerChatPersistenceError() from None

        if (
            not isinstance(result, CustomerProposalConfirmation)
            or result.proposal_id != proposal_id
            or result.status != "CONFIRMED"
            or result.action_id.int == 0
        ):
            raise CustomerChatPersistenceError()

        # Persistence must return the original correlation ID for both the
        # initial confirmation and every idempotent replay. Never substitute
        # the retry's request ID when the stored value is missing.
        if (
            not isinstance(result.request_id, str)
            or not result.request_id.strip()
            or len(result.request_id) > 160
        ):
            raise CustomerChatPersistenceError()
        return result
