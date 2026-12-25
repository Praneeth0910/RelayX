"""Application boundary for durable customer web-chat commands.

The service performs deterministic policy routing only. Database transactions,
idempotency reservation, customer locking, durable suppression, Message +
Outbox writes, session/CSRF validation and timeline append operations are
provided by SENTINEL's persistence adapter. This module never stores a raw
Idempotency-Key and never invokes an LLM/interpreter.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol
from uuid import UUID

from app.domain.conversation import SupportedLanguage
from app.schemas.customer_chat import (
    CustomerMessageQueuedResponse,
    CustomerRenderAckResponse,
)
from app.services.conversations.policy import detect_opt_out


@dataclass(frozen=True, slots=True)
class CustomerSessionContext:
    """Server-derived identity only; no field is accepted from the browser."""

    tenant_id: UUID
    customer_reference_id: UUID
    conversation_id: UUID
    session_id: UUID
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class CustomerMessageCommand:
    text: str
    language_hint: SupportedLanguage | None
    idempotency_key: str
    request_id: str
    now: datetime


class CustomerChatPersistence(Protocol):
    """SENTINEL adapter contract; every mutating method owns one DB transaction.

    Implementations must derive a versioned HMAC digest from the raw key and
    never persist/log it. Message acceptance is atomic across inbound Message,
    24-hour idempotency projection and OutboxEvent(message_id). STOP persistence
    is atomic across inbound Message, idempotency, irreversible suppression,
    queued-message cancellation and one logical OPT_OUT Action + Action Outbox.
    """

    def accept_customer_message(
        self,
        *,
        context: CustomerSessionContext,
        command: CustomerMessageCommand,
    ) -> CustomerMessageQueuedResponse:
        """Persist/replay a non-STOP inbound message and its processing outbox."""

    def record_customer_stop(
        self,
        *,
        context: CustomerSessionContext,
        command: CustomerMessageCommand,
    ) -> CustomerMessageQueuedResponse:
        """Persist STOP and suppression; emit no customer-facing outbound message."""

    def record_render_ack(
        self,
        *,
        context: CustomerSessionContext,
        message_id: UUID,
        idempotency_key: str,
        request_id: str,
        now: datetime,
    ) -> CustomerRenderAckResponse:
        """Idempotently append DISPLAYED evidence for a bound OUTBOUND message."""


class CustomerChatRequestError(ValueError):
    """Safe request error; callers translate this to the public API envelope."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class CustomerChatService:
    """Deterministic customer-chat application service over SENTINEL persistence."""

    def __init__(self, persistence: CustomerChatPersistence) -> None:
        self._persistence = persistence

    @staticmethod
    def _validate_idempotency_key(value: str | None) -> str:
        if not isinstance(value, str) or not value.strip():
            raise CustomerChatRequestError(
                "IDEMPOTENCY_KEY_REQUIRED",
                "Idempotency-Key header is required.",
                400,
            )
        # Retain the opaque key only for the duration of this call. The
        # persistence layer digests it before any storage/logging boundary.
        return value.strip()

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
        """Accept an inbound turn; deterministic STOP bypasses all LLM processing."""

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

        command = CustomerMessageCommand(
            text=text,
            language_hint=language_hint,
            idempotency_key=self._validate_idempotency_key(idempotency_key),
            request_id=request_id,
            now=(now or datetime.now(UTC)).astimezone(UTC),
        )
        if detect_opt_out(text):
            return self._persistence.record_customer_stop(
                context=context,
                command=command,
            )
        return self._persistence.accept_customer_message(
            context=context,
            command=command,
        )

    def acknowledge_rendered_message(
        self,
        *,
        context: CustomerSessionContext,
        message_id: UUID,
        idempotency_key: str | None,
        request_id: str,
        now: datetime | None = None,
    ) -> CustomerRenderAckResponse:
        """Record an acknowledgement only after the frontend confirms actual render.

        The persistence adapter must prove that message_id is an OUTBOUND
        message in this session-bound conversation and append DISPLAYED
        evidence idempotently. A queue acceptance is not a render acknowledgement.
        """

        if message_id.int == 0:
            raise CustomerChatRequestError("MESSAGE_NOT_FOUND", "Message was not found.", 404)
        if now is not None and (now.tzinfo is None or now.utcoffset() is None):
            raise ValueError("now must be timezone-aware")
        return self._persistence.record_render_ack(
            context=context,
            message_id=message_id,
            idempotency_key=self._validate_idempotency_key(idempotency_key),
            request_id=request_id,
            now=(now or datetime.now(UTC)).astimezone(UTC),
        )
