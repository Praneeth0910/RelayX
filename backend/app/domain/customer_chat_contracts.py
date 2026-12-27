"""Neutral contracts shared by customer-chat API and PostgreSQL adapters.

This module deliberately depends on the service context only for static typing.
It must never import an API route or a database implementation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Protocol
from uuid import UUID

if TYPE_CHECKING:
    from app.services.conversations.turn_processor import ConversationTurnResult
    from app.services.customer_chat import CustomerSessionContext


CUSTOMER_PROPOSAL_CONFIRMATION_NAMESPACE = "customer-proposal-confirm"


class CustomerMessageSafetyClassification(StrEnum):
    """Server-derived inbound classification persisted before worker execution."""

    CLEAR = "CLEAR"
    ADDRESS_BLOCKED = "ADDRESS_BLOCKED"


@dataclass(frozen=True, slots=True)
class CustomerGrantExchangeResult:
    """Transient grant-exchange result; the cookie bearer is never repr'd."""

    context: CustomerSessionContext
    cookie_value: str = field(repr=False)


class CustomerSessionProvider(Protocol):
    """Shared grant/session/CSRF provider contract for the customer API.

    CSRF canonical serialization is owned by the provider. Callers must use
    current_csrf_token/validate_csrf_token/rotate_csrf_token and must not
    construct or concatenate token bytes themselves.
    """

    def exchange_grant(
        self,
        raw_token: str,
        *,
        now: datetime,
    ) -> CustomerGrantExchangeResult | None: ...

    def resolve_session(
        self,
        cookie_value: str | None,
        *,
        now: datetime,
        touch_idle: bool,
    ) -> CustomerSessionContext | None: ...

    def current_csrf_token(self, context: CustomerSessionContext) -> str: ...

    def validate_csrf_token(
        self,
        context: CustomerSessionContext,
        supplied_token: str,
    ) -> bool: ...

    def rotate_csrf_token(
        self,
        context: CustomerSessionContext,
        *,
        supplied_token: str,
        now: datetime,
    ) -> CustomerSessionContext | None: ...


@dataclass(frozen=True, slots=True)
class CustomerTurnWorkClaim:
    """Committed, redacted claim passed to the pure interpreter after DB commit."""

    tenant_id: UUID
    customer_reference_id: UUID
    conversation_id: UUID
    shipment_id: UUID
    ndr_event_id: UUID
    message_id: UUID
    outbox_id: UUID
    worker_id: str
    fencing_token: int
    lease_expires_at: datetime
    customer_text_redacted: str = field(repr=False)
    safety_classification: CustomerMessageSafetyClassification = (
        CustomerMessageSafetyClassification.CLEAR
    )
    language_hint: str | None = None
    reason_code: str = "CUSTOMER_UNAVAILABLE"
    conversation_status: str = "ACTIVE"
    reminder_count: int = 0
    human_owned: bool = False
    customer_suppressed: bool = False
    shipment_opted_out: bool = False
    brand_allowed_actions: tuple[str, ...] = ()
    minimum_confidence: float | None = None
    address_fields_ready: bool = False
    pincode_valid: bool | None = None
    pincode_serviceable: bool | None = None


@dataclass(frozen=True, slots=True)
class CustomerTurnCompletion:
    """Immutable exactly-once projection for a processed inbound customer turn."""

    source_message_id: UUID
    outcome_id: UUID
    proposal_id: UUID | None
    reply_message_id: UUID | None
    decision_kind: str
    conversation_status: str
    completed_at: datetime
    replayed: bool = False


@dataclass(frozen=True, slots=True)
class CustomerProposalConfirmation:
    """Committed explicit confirmation with its original idempotent request ID.

    Persistence must retain request_id on the proposal and return that original
    value on replay; callers must never substitute a retry's correlation ID.
    """

    proposal_id: UUID
    action_id: UUID
    outbox_id: UUID | None
    status: str
    confirmed_at: datetime
    request_id: str
    replayed: bool = False


class CustomerTurnPersistence(Protocol):
    """Neutral claim/complete/confirm seam implemented by PostgreSQL persistence."""

    def claim_next_customer_turn(
        self,
        *,
        tenant_id: UUID,
        worker_id: str,
        now: datetime,
        lease_seconds: int = 60,
    ) -> CustomerTurnWorkClaim | None: ...

    def complete_customer_turn(
        self,
        *,
        claim: CustomerTurnWorkClaim,
        result: ConversationTurnResult,
        now: datetime,
    ) -> CustomerTurnCompletion: ...

    def confirm_customer_proposal(
        self,
        *,
        context: CustomerSessionContext,
        proposal_id: UUID,
        operation_namespace: str,
        key_version: int,
        key_digest: bytes,
        request_hash: bytes,
        request_id: str,
        now: datetime,
    ) -> CustomerProposalConfirmation: ...
