"""Transaction-backed PostgreSQL persistence for customer web chat.

All customer mutations serialize first on the verified CustomerReference row.
The adapter owns a fresh SQLAlchemy Session and exactly one transaction per
operation. It never performs network, LLM or TMS work inside a transaction.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass, field as dataclass_field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.db.models import (
    Action,
    Brand,
    ConsentRecord,
    Conversation,
    ConversationOutcome,
    CustomerCommunicationSuppression,
    CustomerMessageIdempotency,
    CustomerProposal,
    CustomerReference,
    CustomerRenderAckIdempotency,
    CustomerSession,
    CustomerTurnCompletion as CustomerTurnCompletionRecord,
    HumanIntervention,
    Message,
    NdrEvent,
    OutboxEvent,
    Shipment,
    ShipmentTimelineEvent,
)
from app.db.session import set_tenant_context
from app.domain.conversation import CustomerIntent, ReattemptSlot, SupportedLanguage
from app.domain.enums import ActionType, ConversationStatus
from app.integrations.llm.redaction import redact_customer_text
from app.schemas.customer_chat import (
    CustomerConversationResponse,
    CustomerConversationView,
    CustomerMessageQueuedResponse,
    CustomerMessageView,
    CustomerRenderAckResponse,
)
from app.services.actions.customer_opt_out import (
    CustomerOptOutActionError,
    CustomerOptOutActionFactory,
    PreparedCustomerOptOutAction,
)
from app.services.actions.customer_proposal import (
    CustomerProposalActionError,
    CustomerProposalActionFactory,
    PreparedCustomerAction,
)
from app.services.actions.dispatcher import enqueue_action_intent
from app.services.conversations.engine import DecisionKind, ReplyTemplate
from app.services.conversations.policy import detect_opt_out, validate_reattempt
from app.services.conversations.state_machine import (
    InvalidConversationTransition,
    transition_conversation,
)
from app.services.conversations.templates import render_reply
from app.services.conversations.turn_processor import ConversationTurnResult
from app.services.customer_chat import (
    CustomerChatPersistenceError,
    CustomerChatRequestError,
    CustomerMessageCommand,
    CustomerSessionContext,
)


@dataclass(frozen=True, slots=True)
class CustomerOutboundMessageClaim:
    """Committed database claim; delivery happens after the caller commits."""

    tenant_id: UUID
    customer_reference_id: UUID
    conversation_id: UUID
    message_id: UUID
    outbox_id: UUID
    lease_owner: str
    fencing_token: int
    lease_expires_at: datetime


@dataclass(frozen=True, slots=True)
class CustomerTurnWorkClaim:
    """Committed, redacted claim passed to the pure interpreter outside a DB tx."""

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
    customer_text_redacted: str = dataclass_field(repr=False)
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
    """Immutable exactly-once completion projection for a processed inbound turn."""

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
    """Committed explicit customer confirmation; dispatcher remains sole TMS writer."""

    proposal_id: UUID
    action_id: UUID
    outbox_id: UUID | None
    status: str
    confirmed_at: datetime
    replayed: bool = False


CUSTOMER_TURN_PROMPT_VERSION = "relayx-customer-turn-v1"
CUSTOMER_PROPOSAL_TTL = timedelta(minutes=15)
CUSTOMER_PROPOSAL_CONFIRMATION_NAMESPACE = "customer-proposal-confirm"


@dataclass(frozen=True, slots=True)
class _CustomerScope:
    customer_reference: CustomerReference
    conversations: tuple[tuple[Conversation, Shipment], ...]
    conversation: Conversation
    shipment: Shipment
    session: CustomerSession


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime values must be timezone-aware")
    return value.astimezone(UTC)


def _require_command(command: CustomerMessageCommand) -> None:
    if (
        not isinstance(command.operation_namespace, str)
        or not 1 <= len(command.operation_namespace) <= 80
        or not isinstance(command.key_version, int)
        or command.key_version < 1
        or not isinstance(command.key_digest, bytes)
        or len(command.key_digest) != 32
        or not isinstance(command.request_hash, bytes)
        or len(command.request_hash) != 32
    ):
        raise ValueError("customer message idempotency material is invalid")
    if not command.request_id or len(command.request_id) > 160:
        raise ValueError("request id is invalid")
    _utc(command.now)


def _scope(
    db: Session,
    context: CustomerSessionContext,
    *,
    now: datetime,
    lock: bool,
) -> _CustomerScope:
    """Verify the session/customer mapping after locking CustomerReference first."""

    statement = select(CustomerReference).where(
        CustomerReference.tenant_id == context.tenant_id,
        CustomerReference.id == context.customer_reference_id,
    )
    if lock:
        statement = statement.with_for_update()
    customer = db.scalar(statement)
    if customer is None:
        raise CustomerChatRequestError(
            "CUSTOMER_SESSION_EXPIRED",
            "The customer session is no longer valid.",
            401,
        )

    # Match the existing dispatcher lock order after the customer-wide
    # serialization lock. enqueue_action_intent locks Shipment before
    # Conversation; holding Conversations first here would permit a cycle.
    if lock:
        db.scalars(
            select(Shipment)
            .where(
                Shipment.tenant_id == context.tenant_id,
                Shipment.customer_reference_id == context.customer_reference_id,
            )
            .order_by(Shipment.id)
            .with_for_update()
        ).all()

    conversations_statement = (
        select(Conversation, Shipment)
        .join(
            Shipment,
            (Shipment.tenant_id == Conversation.tenant_id)
            & (Shipment.id == Conversation.shipment_id),
        )
        .where(
            Conversation.tenant_id == context.tenant_id,
            Shipment.customer_reference_id == context.customer_reference_id,
        )
        .order_by(Conversation.id)
    )
    if lock:
        conversations_statement = conversations_statement.with_for_update(of=Conversation)
    conversation_rows = tuple(db.execute(conversations_statement).all())
    target = next(
        (
            (conversation, shipment)
            for conversation, shipment in conversation_rows
            if conversation.id == context.conversation_id
        ),
        None,
    )
    if target is None:
        raise CustomerChatRequestError(
            "CUSTOMER_SESSION_EXPIRED",
            "The customer session is no longer valid.",
            401,
        )
    conversation, shipment = target

    session_statement = select(CustomerSession).where(
        CustomerSession.tenant_id == context.tenant_id,
        CustomerSession.id == context.session_id,
        CustomerSession.conversation_id == context.conversation_id,
        CustomerSession.session_digest == context.session_token_digest,
        CustomerSession.status == "ACTIVE",
        CustomerSession.expires_at > now,
        CustomerSession.idle_expires_at > now,
        CustomerSession.absolute_expires_at > now,
    )
    if lock:
        session_statement = session_statement.with_for_update()
    session_row = db.scalar(session_statement)
    if session_row is None:
        raise CustomerChatRequestError(
            "CUSTOMER_SESSION_EXPIRED",
            "The customer session is no longer valid.",
            401,
        )
    if (
        session_row.csrf_version != context.csrf_version
        or session_row.csrf_key_version != context.csrf_key_version
    ):
        # A CSRF rotation also refreshes the server-derived context. The bearer
        # remains valid, but mutation requests must resolve the current context.
        raise CustomerChatRequestError(
            "CUSTOMER_SESSION_REFRESH_REQUIRED",
            "Refresh the customer session and retry with the same Idempotency-Key.",
            401,
        )
    return _CustomerScope(customer, conversation_rows, conversation, shipment, session_row)


def _new_inbound_message(
    *,
    tenant_id: UUID,
    conversation_id: UUID,
    command: CustomerMessageCommand,
    body: str,
) -> Message:
    redacted = redact_customer_text(body)
    return Message(
        id=uuid4(),
        tenant_id=tenant_id,
        conversation_id=conversation_id,
        direction="INBOUND",
        channel="RELAYX_WEB_CHAT",
        body_redacted=redacted.value,
        body_ciphertext=None,
        language=command.language_hint.value if command.language_hint is not None else None,
        intent="CUSTOMER_STOP" if body.strip().upper() == "STOP" else None,
        pii_scrubbed=True,
        display_state="NOT_APPLICABLE",
    )


def _message_outbox(
    *,
    tenant_id: UUID,
    message_id: UUID,
    key_digest: bytes,
    now: datetime,
    stop: bool,
) -> OutboxEvent:
    return OutboxEvent(
        id=uuid4(),
        tenant_id=tenant_id,
        action_id=None,
        message_id=message_id,
        event_type=("CUSTOMER_CHAT_STOP_RECEIVED" if stop else "CUSTOMER_CHAT_MESSAGE_ACCEPTED"),
        dedupe_key=f"customer-chat-message:{key_digest.hex()}",
        payload_reference={"message_id": str(message_id), "kind": "CUSTOMER_CHAT"},
        status="PENDING",
        attempts=0,
        available_at=now,
        fencing_token=0,
    )


def _add_message_idempotency(
    db: Session,
    *,
    context: CustomerSessionContext,
    command: CustomerMessageCommand,
    response: CustomerMessageQueuedResponse,
) -> None:
    projection = response.model_dump(mode="json")
    db.add(
        CustomerMessageIdempotency(
            id=uuid4(),
            tenant_id=context.tenant_id,
            customer_reference_id=context.customer_reference_id,
            operation_namespace=command.operation_namespace,
            key_digest=command.key_digest,
            key_version=command.key_version,
            request_hash=command.request_hash,
            status="COMPLETED",
            response_status_code=202,
            response_projection=projection,
            expires_at=command.now + timedelta(hours=24),
            completed_at=command.now,
            created_at=command.now,
        )
    )


def _replay_message_idempotency(
    db: Session,
    *,
    context: CustomerSessionContext,
    command: CustomerMessageCommand,
) -> CustomerMessageQueuedResponse | None:
    existing = db.scalar(
        select(CustomerMessageIdempotency)
        .where(
            CustomerMessageIdempotency.tenant_id == context.tenant_id,
            CustomerMessageIdempotency.customer_reference_id == context.customer_reference_id,
            CustomerMessageIdempotency.operation_namespace == command.operation_namespace,
            CustomerMessageIdempotency.key_digest == command.key_digest,
        )
        .with_for_update()
    )
    if existing is None:
        return None
    if existing.expires_at <= command.now:
        raise CustomerChatRequestError(
            "IDEMPOTENCY_KEY_EXPIRED",
            "This Idempotency-Key has expired; submit a new key.",
            409,
        )
    if not hmac.compare_digest(bytes(existing.request_hash), command.request_hash):
        raise CustomerChatRequestError(
            "IDEMPOTENCY_KEY_CONFLICT",
            "This Idempotency-Key was already used with a different request.",
            409,
        )
    if existing.status != "COMPLETED" or not existing.response_projection:
        raise RuntimeError("incomplete customer message idempotency record")
    return CustomerMessageQueuedResponse.model_validate(existing.response_projection)


class PostgresCustomerChatPersistence:
    """Concrete forced-RLS implementation of the FORGE CustomerChatPersistence protocol."""

    def __init__(
        self,
        engine: Engine,
        *,
        opt_out_action_factory: CustomerOptOutActionFactory,
        proposal_action_factory: CustomerProposalActionFactory | None = None,
    ) -> None:
        prepare = getattr(opt_out_action_factory, "prepare_opt_out_action", None)
        build = getattr(opt_out_action_factory, "build_opt_out_action", None)
        if not callable(prepare) or not callable(build):
            raise ValueError("a prepared OPT_OUT Action factory is required")
        self._opt_out_action_factory = opt_out_action_factory
        self._proposal_action_factory = proposal_action_factory
        self._engine = engine

    def accept_customer_message(
        self,
        *,
        context: CustomerSessionContext,
        command: CustomerMessageCommand,
    ) -> CustomerMessageQueuedResponse:
        _require_command(command)
        if command.operation_namespace != "customer-message":
            raise ValueError("unexpected customer-message idempotency namespace")

        with Session(self._engine, expire_on_commit=False) as db:
            with db.begin():
                set_tenant_context(db, context.tenant_id)
                scope = _scope(db, context, now=command.now, lock=True)
                replay = _replay_message_idempotency(
                    db,
                    context=context,
                    command=command,
                )
                if replay is not None:
                    return replay
                suppressed = db.scalar(
                    select(CustomerCommunicationSuppression.id).where(
                        CustomerCommunicationSuppression.tenant_id == context.tenant_id,
                        CustomerCommunicationSuppression.customer_reference_id
                        == context.customer_reference_id,
                    )
                )
                if suppressed is not None:
                    raise CustomerChatRequestError(
                        "CUSTOMER_OPTED_OUT",
                        "This customer has permanently opted out of chat messages.",
                        409,
                    )

                message = _new_inbound_message(
                    tenant_id=context.tenant_id,
                    conversation_id=context.conversation_id,
                    command=command,
                    body=command.text,
                )
                db.add(message)
                db.flush()
                scope.conversation.last_message_at = command.now
                response = CustomerMessageQueuedResponse(
                    message_id=message.id,
                    status="QUEUED",
                    request_id=command.request_id,
                )
                _add_message_idempotency(
                    db,
                    context=context,
                    command=command,
                    response=response,
                )
                db.add(
                    _message_outbox(
                        tenant_id=context.tenant_id,
                        message_id=message.id,
                        key_digest=command.key_digest,
                        now=command.now,
                        stop=False,
                    )
                )
                db.add(
                    ShipmentTimelineEvent(
                        tenant_id=context.tenant_id,
                        shipment_id=scope.shipment.id,
                        ndr_event_id=scope.conversation.ndr_event_id,
                        conversation_id=scope.conversation.id,
                        source="RELAYX",
                        event_type="CUSTOMER_MESSAGE_QUEUED",
                        detail_redacted={
                            "direction": "INBOUND",
                            "channel": "RELAYX_WEB_CHAT",
                            "display_state": "NOT_APPLICABLE",
                        },
                        occurred_at=command.now,
                    )
                )
                db.flush()
                return response

    def record_customer_stop(
        self,
        *,
        context: CustomerSessionContext,
        command: CustomerMessageCommand,
    ) -> CustomerMessageQueuedResponse:
        _require_command(command)
        if command.operation_namespace != "customer-message":
            raise ValueError("STOP must share the customer-message idempotency namespace")
        if command.text.strip().upper() != "STOP":
            raise ValueError("record_customer_stop accepts only deterministic STOP messages")

        # HMAC key resolution and payload encryption may call external
        # secret-manager/KMS services. Prepare immutable material before
        # opening a SQLAlchemy Session or acquiring any customer/tenant lock.
        try:
            prepared = self._opt_out_action_factory.prepare_opt_out_action(
                tenant_id=context.tenant_id,
                customer_reference_id=context.customer_reference_id,
            )
        except CustomerOptOutActionError:
            raise CustomerChatPersistenceError() from None
        except Exception:
            raise CustomerChatPersistenceError() from None
        if (
            not isinstance(prepared, PreparedCustomerOptOutAction)
            or prepared.tenant_id != context.tenant_id
            or prepared.customer_reference_id != context.customer_reference_id
        ):
            raise CustomerChatPersistenceError()

        with Session(self._engine, expire_on_commit=False) as db:
            with db.begin():
                set_tenant_context(db, context.tenant_id)
                scope = _scope(db, context, now=command.now, lock=True)
                replay = _replay_message_idempotency(
                    db,
                    context=context,
                    command=command,
                )
                if replay is not None:
                    return replay

                stop_message = _new_inbound_message(
                    tenant_id=context.tenant_id,
                    conversation_id=context.conversation_id,
                    command=command,
                    body="STOP",
                )
                db.add(stop_message)
                db.flush()
                scope.conversation.last_message_at = command.now
                response = CustomerMessageQueuedResponse(
                    message_id=stop_message.id,
                    status="QUEUED",
                    request_id=command.request_id,
                )
                _add_message_idempotency(
                    db,
                    context=context,
                    command=command,
                    response=response,
                )
                db.add(
                    _message_outbox(
                        tenant_id=context.tenant_id,
                        message_id=stop_message.id,
                        key_digest=command.key_digest,
                        now=command.now,
                        stop=True,
                    )
                )

                # CustomerReference is already locked by _scope(). That row
                # serializes STOP against outbound claims; suppression itself is
                # append-only and relayx_app intentionally has no UPDATE privilege,
                # so SELECT FOR UPDATE here would incorrectly require UPDATE.
                suppression = db.scalar(
                    select(CustomerCommunicationSuppression).where(
                        CustomerCommunicationSuppression.tenant_id == context.tenant_id,
                        CustomerCommunicationSuppression.customer_reference_id
                        == context.customer_reference_id,
                    )
                )
                if suppression is None:
                    suppression = CustomerCommunicationSuppression(
                        id=uuid4(),
                        tenant_id=context.tenant_id,
                        customer_reference_id=context.customer_reference_id,
                        source_message_id=stop_message.id,
                        reason_code="CUSTOMER_STOP",
                        channel="RELAYX_WEB_CHAT",
                        created_at=command.now,
                    )
                    db.add(suppression)
                    db.flush()

                    customer_conversation_ids = [
                        conversation.id for conversation, _shipment in scope.conversations
                    ]
                    pending_rows = db.execute(
                        select(OutboxEvent, Message, Conversation, Shipment)
                        .join(
                            Message,
                            (Message.tenant_id == OutboxEvent.tenant_id)
                            & (Message.id == OutboxEvent.message_id),
                        )
                        .join(
                            Conversation,
                            (Conversation.tenant_id == Message.tenant_id)
                            & (Conversation.id == Message.conversation_id),
                        )
                        .join(
                            Shipment,
                            (Shipment.tenant_id == Conversation.tenant_id)
                            & (Shipment.id == Conversation.shipment_id),
                        )
                        .where(
                            OutboxEvent.tenant_id == context.tenant_id,
                            OutboxEvent.message_id.is_not(None),
                            OutboxEvent.status == "PENDING",
                            OutboxEvent.event_type == "CUSTOMER_CHAT_OUTBOUND_READY",
                            Message.direction == "OUTBOUND",
                            Message.display_state == "QUEUED",
                            Shipment.customer_reference_id == context.customer_reference_id,
                            Conversation.id.in_(customer_conversation_ids),
                        )
                        .order_by(OutboxEvent.id)
                        .with_for_update(of=OutboxEvent)
                    ).all()
                    pending_message_ids = [
                        message.id for _outbox, message, _conv, _ship in pending_rows
                    ]
                    locked_messages = (
                        {
                            message.id: message
                            for message in db.scalars(
                                select(Message)
                                .where(
                                    Message.tenant_id == context.tenant_id,
                                    Message.id.in_(pending_message_ids),
                                )
                                .order_by(Message.id)
                                .with_for_update()
                            ).all()
                        }
                        if pending_message_ids
                        else {}
                    )

                    for outbox, message_row, conversation_row, shipment_row in pending_rows:
                        outbox.status = "CANCELLED"
                        outbox.lease_owner = None
                        outbox.lease_expires_at = None
                        message = locked_messages[message_row.id]
                        message.display_state = "SUPPRESSED"
                        db.add(
                            ShipmentTimelineEvent(
                                tenant_id=context.tenant_id,
                                shipment_id=shipment_row.id,
                                ndr_event_id=conversation_row.ndr_event_id,
                                conversation_id=conversation_row.id,
                                source="RELAYX",
                                event_type="CUSTOMER_MESSAGE_SUPPRESSED",
                                detail_redacted={
                                    "reason_code": "CUSTOMER_STOP",
                                    "channel": "RELAYX_WEB_CHAT",
                                },
                                occurred_at=command.now,
                            )
                        )

                    for conversation_row, _shipment_row in scope.conversations:
                        if conversation_row.status not in {
                            ConversationStatus.RESOLVED.value,
                            ConversationStatus.CLOSED_REFUSED.value,
                            ConversationStatus.OPTED_OUT.value,
                        }:
                            conversation_row.status = ConversationStatus.OPTED_OUT.value
                            conversation_row.closed_at = command.now

                    try:
                        action = self._opt_out_action_factory.build_opt_out_action(
                            session=db,
                            context=context,
                            conversation=scope.conversation,
                            now=command.now,
                            prepared=prepared,
                        )
                    except CustomerOptOutActionError:
                        raise CustomerChatPersistenceError() from None
                    except Exception:
                        raise CustomerChatPersistenceError() from None
                    enqueue_action_intent(db, action, now=command.now)

                    db.add(
                        ShipmentTimelineEvent(
                            tenant_id=context.tenant_id,
                            shipment_id=scope.shipment.id,
                            ndr_event_id=scope.conversation.ndr_event_id,
                            conversation_id=scope.conversation.id,
                            source="RELAYX",
                            event_type="CUSTOMER_COMMUNICATION_SUPPRESSED",
                            detail_redacted={
                                "reason_code": "CUSTOMER_STOP",
                                "channel": "RELAYX_WEB_CHAT",
                                "scope": "CUSTOMER_REFERENCE",
                            },
                            occurred_at=command.now,
                        )
                    )
                db.flush()
                return response

    def record_render_ack(
        self,
        *,
        context: CustomerSessionContext,
        message_id: UUID,
        operation_namespace: str,
        key_version: int,
        key_digest: bytes,
        request_id: str,
        now: datetime,
    ) -> CustomerRenderAckResponse:
        current_time = _utc(now)
        if (
            not isinstance(operation_namespace, str)
            or not 1 <= len(operation_namespace) <= 120
            or key_version < 1
            or not isinstance(key_digest, bytes)
            or len(key_digest) != 32
            or not request_id
            or len(request_id) > 160
        ):
            raise ValueError("render acknowledgement idempotency material is invalid")
        request_hash = hashlib.sha256(message_id.bytes).digest()

        with Session(self._engine, expire_on_commit=False) as db:
            with db.begin():
                set_tenant_context(db, context.tenant_id)
                scope = _scope(db, context, now=current_time, lock=True)
                existing = db.scalar(
                    select(CustomerRenderAckIdempotency).where(
                        CustomerRenderAckIdempotency.tenant_id == context.tenant_id,
                        CustomerRenderAckIdempotency.customer_reference_id
                        == context.customer_reference_id,
                        CustomerRenderAckIdempotency.operation_namespace == operation_namespace,
                        CustomerRenderAckIdempotency.key_digest == key_digest,
                    )
                )
                if existing is not None:
                    if existing.expires_at <= current_time:
                        raise CustomerChatRequestError(
                            "IDEMPOTENCY_KEY_EXPIRED",
                            "This render acknowledgement key has expired; submit a new key.",
                            409,
                        )
                    if (
                        not hmac.compare_digest(bytes(existing.request_hash), request_hash)
                        or existing.message_id != message_id
                    ):
                        raise CustomerChatRequestError(
                            "IDEMPOTENCY_KEY_CONFLICT",
                            "This render acknowledgement key was used for a different message.",
                            409,
                        )
                    return CustomerRenderAckResponse.model_validate(existing.response_projection)

                # Lock the message's outbox row before its Message row. A claimed
                # send is in flight; STOP cannot recall it after this point.
                outbox = db.scalar(
                    select(OutboxEvent)
                    .where(
                        OutboxEvent.tenant_id == context.tenant_id,
                        OutboxEvent.message_id == message_id,
                        OutboxEvent.event_type == "CUSTOMER_CHAT_OUTBOUND_READY",
                    )
                    .order_by(OutboxEvent.id)
                    .with_for_update()
                )
                message = db.scalar(
                    select(Message)
                    .where(
                        Message.tenant_id == context.tenant_id,
                        Message.id == message_id,
                        Message.conversation_id == context.conversation_id,
                        Message.direction == "OUTBOUND",
                    )
                    .with_for_update()
                )
                if outbox is None or message is None:
                    raise CustomerChatRequestError(
                        "MESSAGE_NOT_FOUND",
                        "Message was not found.",
                        404,
                    )
                needs_display_transition = False
                if message.display_state == "DISPLAYED" and message.displayed_at is not None:
                    displayed_at = message.displayed_at
                elif message.display_state == "AVAILABLE" and outbox.status in {
                    "LEASED",
                    "PUBLISHED",
                }:
                    displayed_at = _utc(db.scalar(select(func.clock_timestamp())))
                    needs_display_transition = True
                else:
                    raise CustomerChatRequestError(
                        "MESSAGE_NOT_AVAILABLE",
                        "Message is not available for an authenticated render acknowledgement.",
                        409,
                    )

                response = CustomerRenderAckResponse(
                    message_id=message.id,
                    status="DISPLAYED",
                    displayed_at=displayed_at,
                    request_id=request_id,
                )
                db.add(
                    CustomerRenderAckIdempotency(
                        id=uuid4(),
                        tenant_id=context.tenant_id,
                        customer_reference_id=context.customer_reference_id,
                        message_id=message_id,
                        operation_namespace=operation_namespace,
                        key_digest=key_digest,
                        key_version=key_version,
                        request_hash=request_hash,
                        status="COMPLETED",
                        response_status_code=200,
                        response_projection=response.model_dump(mode="json"),
                        expires_at=current_time + timedelta(hours=24),
                        completed_at=current_time,
                        created_at=current_time,
                    )
                )
                # The database trigger requires the ACK receipt to exist before
                # DISPLAYED is assigned. Both writes commit atomically.
                db.flush()
                if needs_display_transition:
                    message.display_state = "DISPLAYED"
                    message.displayed_at = displayed_at
                    db.add(
                        ShipmentTimelineEvent(
                            tenant_id=context.tenant_id,
                            shipment_id=scope.shipment.id,
                            ndr_event_id=scope.conversation.ndr_event_id,
                            conversation_id=scope.conversation.id,
                            source="RELAYX",
                            event_type="CUSTOMER_MESSAGE_DISPLAYED",
                            detail_redacted={
                                "display_state": "DISPLAYED",
                                "evidence": "AUTHENTICATED_RENDER_ACK",
                            },
                            occurred_at=displayed_at,
                        )
                    )
                    db.flush()
                return response

    def get_customer_conversation(
        self,
        *,
        context: CustomerSessionContext,
        request_id: str,
    ) -> CustomerConversationResponse:
        if not request_id or len(request_id) > 160:
            raise ValueError("request id is invalid")
        current_time = datetime.now(UTC)
        with Session(self._engine, expire_on_commit=False) as db:
            with db.begin():
                set_tenant_context(db, context.tenant_id)
                scope = _scope(db, context, now=current_time, lock=False)
                opted_out = (
                    db.scalar(
                        select(CustomerCommunicationSuppression.id).where(
                            CustomerCommunicationSuppression.tenant_id == context.tenant_id,
                            CustomerCommunicationSuppression.customer_reference_id
                            == context.customer_reference_id,
                        )
                    )
                    is not None
                )
                message_rows = db.scalars(
                    select(Message)
                    .where(
                        Message.tenant_id == context.tenant_id,
                        Message.conversation_id == context.conversation_id,
                    )
                    .order_by(Message.created_at, Message.id)
                    .limit(200)
                ).all()
                messages = [
                    CustomerMessageView(
                        id=message.id,
                        direction=message.direction,
                        text=message.body_redacted,
                        language=message.language,
                        created_at=message.created_at,
                        display_state=message.display_state,
                        displayed_at=message.displayed_at,
                    )
                    for message in message_rows
                ]
                conversation = CustomerConversationView(
                    id=scope.conversation.id,
                    status=scope.conversation.status,
                    language=scope.conversation.language,
                    script=scope.conversation.script,
                    started_at=scope.conversation.started_at,
                    last_message_at=scope.conversation.last_message_at,
                    opted_out=opted_out,
                    pending_prompt=None,
                )
                return CustomerConversationResponse(
                    conversation=conversation,
                    messages=messages,
                    request_id=request_id,
                )


def claim_customer_outbound_message(
    session: Session,
    *,
    tenant_id: UUID,
    customer_reference_id: UUID,
    message_id: UUID,
    worker_id: str,
    now: datetime,
    lease_duration: timedelta = timedelta(seconds=45),
) -> CustomerOutboundMessageClaim | None:
    """Claim a queued customer outbound message under the STOP-shared lock order.

    The caller must hold an active transaction. This function does not commit
    and performs no delivery I/O. The worker must send only after committing.
    """

    if not session.in_transaction():
        raise RuntimeError("customer outbound claim requires an active transaction")
    current_time = _utc(now)
    owner = worker_id.strip() if isinstance(worker_id, str) else ""
    if not owner or len(owner) > 160:
        raise ValueError("worker_id must contain 1 to 160 characters")
    if lease_duration <= timedelta(0) or lease_duration > timedelta(minutes=5):
        raise ValueError("lease duration must be greater than zero and at most five minutes")
    bound_tenant = session.execute(
        select(func.current_setting("relayx.tenant_id", True))
    ).scalar_one_or_none()
    if bound_tenant != str(tenant_id):
        raise PermissionError("customer outbound claim tenant differs from RLS context")

    customer = session.scalar(
        select(CustomerReference)
        .where(
            CustomerReference.tenant_id == tenant_id,
            CustomerReference.id == customer_reference_id,
        )
        .with_for_update()
    )
    if customer is None:
        return None
    suppression_id = session.scalar(
        select(CustomerCommunicationSuppression.id).where(
            CustomerCommunicationSuppression.tenant_id == tenant_id,
            CustomerCommunicationSuppression.customer_reference_id == customer_reference_id,
        )
    )
    if suppression_id is not None:
        return None

    scope = session.execute(
        select(Conversation, Shipment)
        .join(
            Shipment,
            (Shipment.tenant_id == Conversation.tenant_id)
            & (Shipment.id == Conversation.shipment_id),
        )
        .where(
            Conversation.tenant_id == tenant_id,
            Conversation.status != ConversationStatus.OPTED_OUT.value,
            Conversation.id
            == select(Message.conversation_id)
            .where(
                Message.tenant_id == tenant_id,
                Message.id == message_id,
            )
            .scalar_subquery(),
            Shipment.customer_reference_id == customer_reference_id,
        )
        .with_for_update(of=Conversation)
    ).first()
    if scope is None:
        return None
    conversation, shipment = scope

    outbox = session.scalar(
        select(OutboxEvent)
        .where(
            OutboxEvent.tenant_id == tenant_id,
            OutboxEvent.message_id == message_id,
            OutboxEvent.event_type == "CUSTOMER_CHAT_OUTBOUND_READY",
            OutboxEvent.status == "PENDING",
            OutboxEvent.available_at <= current_time,
        )
        .order_by(OutboxEvent.id)
        .with_for_update()
    )
    message = session.scalar(
        select(Message)
        .where(
            Message.tenant_id == tenant_id,
            Message.id == message_id,
            Message.conversation_id == conversation.id,
            Message.direction == "OUTBOUND",
            Message.display_state == "QUEUED",
        )
        .with_for_update()
    )
    if outbox is None or message is None:
        return None

    outbox.status = "LEASED"
    outbox.lease_owner = owner
    outbox.lease_expires_at = current_time + lease_duration
    outbox.fencing_token += 1
    message.display_state = "AVAILABLE"
    message.available_at = current_time
    session.flush()
    return CustomerOutboundMessageClaim(
        tenant_id=tenant_id,
        customer_reference_id=customer_reference_id,
        conversation_id=conversation.id,
        message_id=message.id,
        outbox_id=outbox.id,
        lease_owner=owner,
        fencing_token=outbox.fencing_token,
        lease_expires_at=outbox.lease_expires_at,
    )
