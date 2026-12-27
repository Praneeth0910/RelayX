"""Transaction-backed PostgreSQL persistence for customer web chat.

All customer mutations serialize first on the verified CustomerReference row.
The adapter owns a fresh SQLAlchemy Session and exactly one transaction per
operation. It never performs network, LLM or TMS work inside a transaction.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.db.models import (
    Action,
    AuditEvent,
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
    HumanIntervention,
    Message,
    NdrEvent,
    OutboxEvent,
    Shipment,
    ShipmentTimelineEvent,
)
from app.db.models import CustomerTurnCompletion as CustomerTurnCompletionRecord
from app.db.session import set_tenant_context
from app.domain.conversation import CustomerIntent, ReattemptSlot, SupportedLanguage
from app.domain.customer_chat_contracts import (
    CUSTOMER_PROPOSAL_CONFIRMATION_NAMESPACE,
    CustomerMessageSafetyClassification,
    CustomerProposalConfirmation,
    CustomerTurnCompletion,
    CustomerTurnWorkClaim,
)
from app.domain.enums import ActionType, ConversationStatus
from app.integrations.llm.redaction import redact_customer_text
from app.schemas.customer_chat import (
    CustomerConversationResponse,
    CustomerConversationView,
    CustomerMessageQueuedResponse,
    CustomerMessageView,
    CustomerPendingProposal,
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
from app.services.conversations.address_safety import (
    ADDRESS_BLOCKED_HANDOFF_REPLIES,
    ADDRESS_CONTENT_CLASSIFICATION,
    ADDRESS_CONTENT_PLACEHOLDER,
    ADDRESS_HANDOFF_MESSAGE_INTENT,
    address_blocked_handoff_message,
    contains_address_content,
    detect_address_handoff_language,
)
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


CUSTOMER_PROPOSAL_TTL = timedelta(minutes=15)


def _validated_idempotency_key_candidates(
    *,
    key_version: int,
    key_digest: bytes,
    key_candidates: tuple[tuple[int, bytes], ...],
) -> tuple[tuple[int, bytes], ...]:
    candidates = key_candidates or ((key_version, key_digest),)
    if (
        (key_version, key_digest) not in candidates
        or not 1 <= len(candidates) <= 8
        or len(candidates) != len(set(version for version, _ in candidates))
        or any(
            isinstance(version, bool)
            or not isinstance(version, int)
            or version < 1
            or not isinstance(digest, bytes)
            or len(digest) != 32
            for version, digest in candidates
        )
    ):
        raise ValueError("customer idempotency key candidates are invalid")
    return candidates


def _idempotency_key_candidate_predicate(
    version_column,
    digest_column,
    *,
    key_version: int,
    key_digest: bytes,
    key_candidates: tuple[tuple[int, bytes], ...],
):
    """Match an existing idempotency record under any retained HMAC key version."""
    candidates = _validated_idempotency_key_candidates(
        key_version=key_version,
        key_digest=key_digest,
        key_candidates=key_candidates,
    )
    return or_(
        *(
            and_(version_column == version, digest_column == digest)
            for version, digest in candidates
        )
    )


def _turn_completion_from_record(
    record: CustomerTurnCompletionRecord,
    *,
    replayed: bool,
) -> CustomerTurnCompletion:
    return CustomerTurnCompletion(
        source_message_id=record.source_message_id,
        outcome_id=record.outcome_id,
        proposal_id=record.proposal_id,
        reply_message_id=record.reply_message_id,
        decision_kind=record.decision_kind,
        conversation_status=record.conversation_status,
        completed_at=record.completed_at,
        replayed=replayed,
    )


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
    request_hash_candidates = command.request_hash_candidates
    if request_hash_candidates and (
        len(request_hash_candidates) > 8
        or len({version for version, _digest in request_hash_candidates})
        != len(request_hash_candidates)
        or (command.key_version, command.request_hash) not in request_hash_candidates
        or any(
            isinstance(version, bool)
            or not isinstance(version, int)
            or version < 1
            or not isinstance(digest, bytes)
            or len(digest) != 32
            for version, digest in request_hash_candidates
        )
    ):
        raise ValueError("customer message request fingerprint candidates are invalid")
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
    # Screen before redaction or persistence. The classifier emits no source
    # spans or matched content; address-bearing input is replaced wholesale.
    try:
        address_blocked = contains_address_content(body)
    except Exception:
        # A detector failure is uncertainty, not permission to store/send text.
        address_blocked = True
    if address_blocked:
        safe_body = ADDRESS_CONTENT_PLACEHOLDER
        intent = ADDRESS_CONTENT_CLASSIFICATION
        message_language = detect_address_handoff_language(
            body,
            command.language_hint.value if command.language_hint is not None else None,
        )
    else:
        redacted = redact_customer_text(body)
        safe_body = redacted.value
        intent = "CUSTOMER_STOP" if body.strip().upper() == "STOP" else None
        message_language = (
            command.language_hint.value if command.language_hint is not None else None
        )
    return Message(
        id=uuid4(),
        tenant_id=tenant_id,
        conversation_id=conversation_id,
        direction="INBOUND",
        channel="RELAYX_WEB_CHAT",
        body_redacted=safe_body,
        body_ciphertext=None,
        language=message_language,
        intent=intent,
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
            _idempotency_key_candidate_predicate(
                CustomerMessageIdempotency.key_version,
                CustomerMessageIdempotency.key_digest,
                key_version=command.key_version,
                key_digest=command.key_digest,
                key_candidates=command.key_candidates,
            ),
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
    request_hash_candidates = command.request_hash_candidates or (
        (command.key_version, command.request_hash),
    )
    matching_request_hash = next(
        (
            candidate_digest
            for version, candidate_digest in request_hash_candidates
            if version == existing.key_version
        ),
        None,
    )
    if (
        not isinstance(matching_request_hash, bytes)
        or len(matching_request_hash) != 32
        or not hmac.compare_digest(bytes(existing.request_hash), matching_request_hash)
    ):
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
        if not detect_opt_out(command.text):
            raise ValueError("record_customer_stop accepts only deterministic opt-out messages")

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
                # Customer STOP is a customer-wide Action cancellation boundary.
                # _scope(lock=True) already holds CustomerReference -> Shipments ->
                # Conversations; acquire only Action rows next, in stable order.
                # Never lock Action Outbox rows here: the dispatcher locks Outbox first.
                pending_reattempt_actions = db.scalars(
                    select(Action)
                    .where(
                        Action.tenant_id == context.tenant_id,
                        Action.shipment_id.in_(
                            select(Shipment.id).where(
                                Shipment.tenant_id == context.tenant_id,
                                Shipment.customer_reference_id == context.customer_reference_id,
                            )
                        ),
                        Action.action_type == ActionType.REATTEMPT.value,
                        Action.status.in_(("PENDING", "RETRY_SCHEDULED")),
                    )
                    .order_by(Action.shipment_id, Action.id)
                    .with_for_update()
                ).all()
                for action in pending_reattempt_actions:
                    previous_status = action.status
                    action.status = "CANCELLED"
                    action.last_error_class = "CUSTOMER_STOP_SUPPRESSION"
                    db.add(
                        AuditEvent(
                            tenant_id=context.tenant_id,
                            actor_type="SYSTEM",
                            actor_id="CUSTOMER_CHAT_STOP",
                            entity_type="ACTION",
                            entity_id=action.id,
                            event_type="ACTION_CANCELLED_BY_CUSTOMER_STOP",
                            before_redacted={"status": previous_status},
                            after_redacted={"status": "CANCELLED"},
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

                    pending_proposals = db.scalars(
                        select(CustomerProposal)
                        .where(
                            CustomerProposal.tenant_id == context.tenant_id,
                            CustomerProposal.customer_reference_id == context.customer_reference_id,
                            CustomerProposal.status == "PENDING",
                        )
                        .order_by(CustomerProposal.id)
                        .with_for_update()
                    ).all()
                    for pending_proposal in pending_proposals:
                        pending_proposal.status = "CANCELLED"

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
        key_candidates: tuple[tuple[int, bytes], ...] = (),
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
                        _idempotency_key_candidate_predicate(
                            CustomerRenderAckIdempotency.key_version,
                            CustomerRenderAckIdempotency.key_digest,
                            key_version=key_version,
                            key_digest=key_digest,
                            key_candidates=key_candidates,
                        ),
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
                                "message_id": str(message.id),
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
                pending_proposal: CustomerPendingProposal | None = None
                if not opted_out:
                    proposal_row = db.execute(
                        select(CustomerProposal.id, CustomerProposal.expires_at)
                        .where(
                            CustomerProposal.tenant_id == context.tenant_id,
                            CustomerProposal.customer_reference_id == context.customer_reference_id,
                            CustomerProposal.conversation_id == context.conversation_id,
                            CustomerProposal.status == "PENDING",
                            CustomerProposal.expires_at > current_time,
                        )
                        .order_by(CustomerProposal.created_at.desc(), CustomerProposal.id.desc())
                        .limit(1)
                    ).first()
                    if proposal_row is not None:
                        pending_proposal = CustomerPendingProposal(
                            proposal_id=proposal_row.id,
                            status="PENDING",
                            expires_at=proposal_row.expires_at,
                        )
                conversation = CustomerConversationView(
                    id=scope.conversation.id,
                    status=scope.conversation.status,
                    language=scope.conversation.language,
                    script=scope.conversation.script,
                    started_at=scope.conversation.started_at,
                    last_message_at=scope.conversation.last_message_at,
                    opted_out=opted_out,
                    pending_prompt=None,
                    pending_proposal=pending_proposal,
                )
                return CustomerConversationResponse(
                    conversation=conversation,
                    messages=messages,
                    request_id=request_id,
                )

    def _lock_turn_customer_scope(
        self,
        db: Session,
        *,
        tenant_id: UUID,
        customer_reference_id: UUID,
        conversation_id: UUID,
    ) -> tuple[CustomerReference, list[Shipment], list[Conversation], Shipment, Conversation]:
        customer = db.scalar(
            select(CustomerReference)
            .where(
                CustomerReference.tenant_id == tenant_id,
                CustomerReference.id == customer_reference_id,
            )
            .with_for_update()
        )
        if customer is None:
            raise CustomerChatRequestError(
                "CUSTOMER_TURN_SCOPE_INVALID",
                "The customer turn is no longer available.",
                404,
            )
        shipments = list(
            db.scalars(
                select(Shipment)
                .where(
                    Shipment.tenant_id == tenant_id,
                    Shipment.customer_reference_id == customer_reference_id,
                )
                .order_by(Shipment.id)
                .with_for_update()
            ).all()
        )
        shipment_ids = [shipment.id for shipment in shipments]
        conversations = (
            list(
                db.scalars(
                    select(Conversation)
                    .where(
                        Conversation.tenant_id == tenant_id,
                        Conversation.shipment_id.in_(shipment_ids),
                    )
                    .order_by(Conversation.id)
                    .with_for_update()
                ).all()
            )
            if shipment_ids
            else []
        )
        target = next(
            (row for row in conversations if row.id == conversation_id),
            None,
        )
        if target is None:
            raise CustomerChatRequestError(
                "CUSTOMER_TURN_SCOPE_INVALID",
                "The customer turn is no longer available.",
                404,
            )
        shipment = next(row for row in shipments if row.id == target.shipment_id)
        return customer, shipments, conversations, shipment, target

    @staticmethod
    def _turn_policy_blocked(
        db: Session,
        *,
        tenant_id: UUID,
        customer_reference_id: UUID,
        shipment_id: UUID,
        conversation: Conversation,
        now: datetime,
    ) -> tuple[bool, bool, bool]:
        customer_suppressed = (
            db.scalar(
                select(CustomerCommunicationSuppression.id).where(
                    CustomerCommunicationSuppression.tenant_id == tenant_id,
                    CustomerCommunicationSuppression.customer_reference_id == customer_reference_id,
                )
            )
            is not None
        )
        latest_customer_consent = db.scalar(
            select(ConsentRecord)
            .where(
                ConsentRecord.tenant_id == tenant_id,
                ConsentRecord.customer_reference_id == customer_reference_id,
                ConsentRecord.scope == "CUSTOMER",
                ConsentRecord.shipment_id.is_(None),
                ConsentRecord.channel == "RELAYX_WEB_CHAT",
                ConsentRecord.effective_at <= now,
            )
            .order_by(ConsentRecord.effective_at.desc(), ConsentRecord.created_at.desc())
            .limit(1)
        )
        customer_suppressed = customer_suppressed or (
            latest_customer_consent is not None and latest_customer_consent.state == "OPTED_OUT"
        )
        latest_shipment_consent = db.scalar(
            select(ConsentRecord)
            .where(
                ConsentRecord.tenant_id == tenant_id,
                ConsentRecord.customer_reference_id == customer_reference_id,
                ConsentRecord.scope == "SHIPMENT",
                ConsentRecord.shipment_id == shipment_id,
                ConsentRecord.channel == "RELAYX_WEB_CHAT",
                ConsentRecord.effective_at <= now,
            )
            .order_by(ConsentRecord.effective_at.desc(), ConsentRecord.created_at.desc())
            .limit(1)
        )
        shipment_opted_out = (
            latest_shipment_consent is not None and latest_shipment_consent.state == "OPTED_OUT"
        )
        active_intervention = (
            db.scalar(
                select(HumanIntervention.id).where(
                    HumanIntervention.tenant_id == tenant_id,
                    HumanIntervention.conversation_id == conversation.id,
                    HumanIntervention.status == "ACTIVE",
                )
            )
            is not None
        )
        human_owned = conversation.human_owner_id is not None or active_intervention
        return customer_suppressed, shipment_opted_out, human_owned

    def claim_next_customer_turn(
        self,
        *,
        tenant_id: UUID,
        worker_id: str,
        now: datetime,
        lease_seconds: int = 60,
    ) -> CustomerTurnWorkClaim | None:
        """Claim one accepted inbound event; the interpreter must run after this commit."""
        if not isinstance(worker_id, str) or not worker_id.strip() or len(worker_id) > 160:
            raise ValueError("customer turn worker id is invalid")
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("customer turn claim timestamp must be timezone-aware")
        if isinstance(lease_seconds, bool) or not 1 <= lease_seconds <= 300:
            raise ValueError("customer turn lease must be between 1 and 300 seconds")

        # Candidate selection is deliberately read-only and does not lock an
        # OutboxEvent before the shared CustomerReference lock is acquired.
        with Session(self._engine) as scan:
            with scan.begin():
                set_tenant_context(scan, tenant_id)
                candidate = scan.execute(
                    select(
                        OutboxEvent.id,
                        OutboxEvent.message_id,
                        Conversation.id,
                        Shipment.id,
                        Shipment.customer_reference_id,
                    )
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
                        OutboxEvent.tenant_id == tenant_id,
                        OutboxEvent.event_type == "CUSTOMER_CHAT_MESSAGE_ACCEPTED",
                        OutboxEvent.message_id.is_not(None),
                        OutboxEvent.available_at <= now,
                        or_(
                            OutboxEvent.status == "PENDING",
                            (
                                (OutboxEvent.status == "LEASED")
                                & (OutboxEvent.lease_expires_at <= now)
                            ),
                        ),
                        Message.direction == "INBOUND",
                        Message.channel == "RELAYX_WEB_CHAT",
                    )
                    .order_by(OutboxEvent.available_at, OutboxEvent.created_at, OutboxEvent.id)
                    .limit(1)
                ).first()
        if candidate is None:
            return None

        outbox_id, message_id, conversation_id, shipment_id, customer_reference_id = candidate
        with Session(self._engine, expire_on_commit=False) as db:
            with db.begin():
                set_tenant_context(db, tenant_id)
                _customer, _shipments, _conversations, shipment, conversation = (
                    self._lock_turn_customer_scope(
                        db,
                        tenant_id=tenant_id,
                        customer_reference_id=customer_reference_id,
                        conversation_id=conversation_id,
                    )
                )
                # The lock order is identical to STOP and send-claim: CustomerReference
                # -> Shipments (UUID order) -> Conversations (UUID order) -> OutboxEvent
                # -> Message. A stale candidate is harmless and simply yields no claim.
                outbox = db.scalar(
                    select(OutboxEvent)
                    .where(
                        OutboxEvent.tenant_id == tenant_id,
                        OutboxEvent.id == outbox_id,
                        OutboxEvent.message_id == message_id,
                    )
                    .with_for_update()
                )
                if outbox is None:
                    return None
                message = db.scalar(
                    select(Message)
                    .where(
                        Message.tenant_id == tenant_id,
                        Message.id == message_id,
                        Message.conversation_id == conversation.id,
                    )
                    .with_for_update()
                )
                if message is None:
                    outbox.status = "CANCELLED"
                    outbox.lease_owner = None
                    outbox.lease_expires_at = None
                    return None
                eligible_event = outbox.status == "PENDING" or (
                    outbox.status == "LEASED"
                    and outbox.lease_expires_at is not None
                    and outbox.lease_expires_at <= now
                )
                if (
                    not eligible_event
                    or outbox.event_type != "CUSTOMER_CHAT_MESSAGE_ACCEPTED"
                    or message.direction != "INBOUND"
                    or message.channel != "RELAYX_WEB_CHAT"
                ):
                    return None

                customer_suppressed, shipment_opted_out, human_owned = self._turn_policy_blocked(
                    db,
                    tenant_id=tenant_id,
                    customer_reference_id=customer_reference_id,
                    shipment_id=shipment.id,
                    conversation=conversation,
                    now=now,
                )
                terminal = conversation.status in {
                    ConversationStatus.RESOLVED.value,
                    ConversationStatus.CLOSED_REFUSED.value,
                    ConversationStatus.OPTED_OUT.value,
                }
                # Classification is server-derived when the message is first
                # persisted. Unknown non-null intent metadata fails closed.
                if message.intent not in (None, ADDRESS_CONTENT_CLASSIFICATION):
                    outbox.status = "CANCELLED"
                    outbox.lease_owner = None
                    outbox.lease_expires_at = None
                    return None
                address_blocked = (
                    message.intent == ADDRESS_CONTENT_CLASSIFICATION
                    or message.body_redacted == ADDRESS_CONTENT_PLACEHOLDER
                )
                if not address_blocked:
                    try:
                        address_blocked = contains_address_content(message.body_redacted)
                    except Exception:
                        # A second detector failure is still uncertainty; never pass
                        # the persisted text to the worker/provider.
                        address_blocked = True
                if address_blocked:
                    message.body_redacted = ADDRESS_CONTENT_PLACEHOLDER
                    message.body_ciphertext = None
                    message.intent = ADDRESS_CONTENT_CLASSIFICATION
                    db.flush()
                # Literal opt-out is handled synchronously by record_customer_stop.
                # An unsanitized row must never cross the worker boundary.
                literal_stop = detect_opt_out(message.body_redacted)
                if (
                    customer_suppressed
                    or shipment_opted_out
                    or human_owned
                    or terminal
                    or literal_stop
                    or not message.pii_scrubbed
                    or not message.body_redacted.strip()
                ):
                    outbox.status = "CANCELLED"
                    outbox.lease_owner = None
                    outbox.lease_expires_at = None
                    return None

                ndr_event = db.scalar(
                    select(NdrEvent).where(
                        NdrEvent.tenant_id == tenant_id,
                        NdrEvent.id == conversation.ndr_event_id,
                        NdrEvent.shipment_id == shipment.id,
                    )
                )
                brand = db.scalar(
                    select(Brand).where(
                        Brand.tenant_id == tenant_id,
                        Brand.id == shipment.brand_id,
                    )
                )
                if ndr_event is None or brand is None:
                    outbox.status = "CANCELLED"
                    outbox.lease_owner = None
                    outbox.lease_expires_at = None
                    return None

                outbox.status = "LEASED"
                outbox.lease_owner = worker_id
                outbox.lease_expires_at = now + timedelta(seconds=lease_seconds)
                outbox.fencing_token += 1
                outbox.attempts += 1
                config = brand.config if isinstance(brand.config, dict) else {}
                threshold_value = config.get("minimum_confidence")
                minimum_confidence = None
                if isinstance(threshold_value, (int, float)) and not isinstance(
                    threshold_value, bool
                ):
                    if 0 <= float(threshold_value) <= 1:
                        minimum_confidence = float(threshold_value)
                allowed_actions = tuple(
                    sorted(
                        {
                            str(value)
                            for value in (brand.allowed_actions or [])
                            if value in {item.value for item in ActionType}
                        }
                    )
                )
                db.flush()
                return CustomerTurnWorkClaim(
                    tenant_id=tenant_id,
                    customer_reference_id=customer_reference_id,
                    conversation_id=conversation.id,
                    shipment_id=shipment.id,
                    ndr_event_id=conversation.ndr_event_id,
                    message_id=message.id,
                    outbox_id=outbox.id,
                    worker_id=worker_id,
                    fencing_token=outbox.fencing_token,
                    lease_expires_at=outbox.lease_expires_at,
                    customer_text_redacted=message.body_redacted,
                    safety_classification=(
                        CustomerMessageSafetyClassification.ADDRESS_BLOCKED
                        if address_blocked
                        else CustomerMessageSafetyClassification.CLEAR
                    ),
                    language_hint=message.language,
                    reason_code=ndr_event.reason_code,
                    conversation_status=conversation.status,
                    reminder_count=conversation.reminder_count,
                    human_owned=False,
                    customer_suppressed=False,
                    shipment_opted_out=False,
                    brand_allowed_actions=allowed_actions,
                    minimum_confidence=minimum_confidence,
                    address_fields_ready=False,
                    pincode_valid=None,
                    pincode_serviceable=None,
                )

    def complete_customer_turn(
        self,
        *,
        claim: CustomerTurnWorkClaim,
        result: ConversationTurnResult,
        now: datetime,
    ) -> CustomerTurnCompletion:
        """Persist safe outcome, optional proposal and reply as one fenced transaction."""
        if not isinstance(claim, CustomerTurnWorkClaim):
            raise ValueError("customer turn claim is invalid")
        if not isinstance(result, ConversationTurnResult):
            raise ValueError("customer turn result is invalid")
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("customer turn completion timestamp must be timezone-aware")
        if not isinstance(claim.safety_classification, CustomerMessageSafetyClassification):
            raise ValueError("customer turn safety classification is invalid")
        if not isinstance(result.redaction_replacements, int) or result.redaction_replacements < 0:
            raise ValueError("customer turn redaction count is invalid")

        with Session(self._engine, expire_on_commit=False) as db:
            with db.begin():
                set_tenant_context(db, claim.tenant_id)
                _customer, _shipments, _conversations, shipment, conversation = (
                    self._lock_turn_customer_scope(
                        db,
                        tenant_id=claim.tenant_id,
                        customer_reference_id=claim.customer_reference_id,
                        conversation_id=claim.conversation_id,
                    )
                )
                existing = db.scalar(
                    select(CustomerTurnCompletionRecord).where(
                        CustomerTurnCompletionRecord.tenant_id == claim.tenant_id,
                        CustomerTurnCompletionRecord.source_message_id == claim.message_id,
                    )
                )
                if existing is not None:
                    return _turn_completion_from_record(existing, replayed=True)

                outbox = db.scalar(
                    select(OutboxEvent)
                    .where(
                        OutboxEvent.tenant_id == claim.tenant_id,
                        OutboxEvent.id == claim.outbox_id,
                        OutboxEvent.message_id == claim.message_id,
                    )
                    .with_for_update()
                )
                if outbox is None:
                    raise CustomerChatRequestError(
                        "CUSTOMER_TURN_CLAIM_STALE",
                        "The customer turn claim is no longer valid.",
                        409,
                    )
                message = db.scalar(
                    select(Message)
                    .where(
                        Message.tenant_id == claim.tenant_id,
                        Message.id == claim.message_id,
                        Message.conversation_id == claim.conversation_id,
                    )
                    .with_for_update()
                )
                if (
                    message is None
                    or outbox.event_type != "CUSTOMER_CHAT_MESSAGE_ACCEPTED"
                    or outbox.status != "LEASED"
                    or outbox.lease_owner != claim.worker_id
                    or outbox.fencing_token != claim.fencing_token
                    or outbox.lease_expires_at is None
                    or outbox.lease_expires_at <= now
                    or message.direction != "INBOUND"
                    or not message.pii_scrubbed
                    or message.body_redacted != claim.customer_text_redacted
                    or (
                        claim.safety_classification
                        is CustomerMessageSafetyClassification.ADDRESS_BLOCKED
                        and (
                            message.intent != ADDRESS_CONTENT_CLASSIFICATION
                            or message.body_redacted != ADDRESS_CONTENT_PLACEHOLDER
                            or message.body_ciphertext is not None
                        )
                    )
                    or (
                        claim.safety_classification is CustomerMessageSafetyClassification.CLEAR
                        and message.intent is not None
                    )
                ):
                    raise CustomerChatRequestError(
                        "CUSTOMER_TURN_CLAIM_STALE",
                        "The customer turn claim is no longer valid.",
                        409,
                    )

                customer_suppressed, shipment_opted_out, human_owned = self._turn_policy_blocked(
                    db,
                    tenant_id=claim.tenant_id,
                    customer_reference_id=claim.customer_reference_id,
                    shipment_id=shipment.id,
                    conversation=conversation,
                    now=now,
                )
                terminal = conversation.status in {
                    ConversationStatus.RESOLVED.value,
                    ConversationStatus.CLOSED_REFUSED.value,
                    ConversationStatus.OPTED_OUT.value,
                }
                extraction = result.extraction
                model_opt_out = (
                    extraction is not None and extraction.intent is CustomerIntent.OPT_OUT
                )
                literal_stop = detect_opt_out(claim.customer_text_redacted)
                policy_suppressed = (
                    customer_suppressed
                    or shipment_opted_out
                    or human_owned
                    or terminal
                    or model_opt_out
                    or literal_stop
                )

                decision = result.decision
                decision_kind = (
                    DecisionKind.SUPPRESS_OUTBOUND.value
                    if policy_suppressed
                    else str(decision.kind.value)
                )
                if (
                    result.state_transition_from is not None
                    and result.state_transition_to is not None
                ):
                    if conversation.status == result.state_transition_from.value:
                        try:
                            conversation.status = transition_conversation(
                                conversation.status,
                                result.state_transition_to,
                                reminder_count=conversation.reminder_count,
                            ).value
                        except InvalidConversationTransition:
                            policy_suppressed = True
                            decision_kind = DecisionKind.PAUSE_FOR_HUMAN.value
                if decision.next_status is not None and not policy_suppressed:
                    try:
                        conversation.status = transition_conversation(
                            conversation.status,
                            decision.next_status,
                            reminder_count=conversation.reminder_count,
                        ).value
                    except InvalidConversationTransition:
                        policy_suppressed = True
                        decision_kind = DecisionKind.PAUSE_FOR_HUMAN.value

                address_blocked = (
                    claim.safety_classification
                    is CustomerMessageSafetyClassification.ADDRESS_BLOCKED
                )
                language_value = conversation.language or SupportedLanguage.ENGLISH.value
                if address_blocked and not policy_suppressed:
                    conversation.current_intent = "ADDRESS_BLOCKED"
                    if claim.language_hint in {"en", "hi", "hinglish", "ta", "te"}:
                        language_value = claim.language_hint
                    conversation.language = language_value
                safe_fields: dict[str, str] = {}
                confidence: Decimal | None = None
                if extraction is not None:
                    language_value = extraction.language.value
                    confidence = Decimal(str(extraction.confidence))
                    if extraction.fields.reattempt_date is not None:
                        safe_fields["reattempt_date"] = extraction.fields.reattempt_date.isoformat()
                    if extraction.fields.reattempt_slot is not None:
                        safe_fields["reattempt_slot"] = extraction.fields.reattempt_slot.value
                    if extraction.fields.preferred_language is not None:
                        safe_fields["preferred_language"] = (
                            extraction.fields.preferred_language.value
                        )
                    conversation.language = extraction.language.value
                    conversation.script = extraction.script.value
                    conversation.current_intent = extraction.intent.value
                    conversation.confidence = confidence

                outcome_payload = {
                    "intent": extraction.intent.value if extraction is not None else "UNAVAILABLE",
                    "language": language_value,
                    "fields": safe_fields,
                    "needs_human": bool(extraction.needs_human) if extraction is not None else True,
                    "abuse_detected": bool(extraction.abuse_detected)
                    if extraction is not None
                    else False,
                    "prompt_injection_detected": (
                        bool(extraction.prompt_injection_detected)
                        if extraction is not None
                        else False
                    ),
                }
                validation_status = (
                    decision.validation_code.value
                    if decision.validation_code is not None
                    else "NOT_REQUIRED"
                )
                outcome = ConversationOutcome(
                    id=uuid4(),
                    tenant_id=claim.tenant_id,
                    conversation_id=conversation.id,
                    source_message_id=message.id,
                    action_type=(
                        decision.proposed_action.value
                        if decision.proposed_action is not None
                        else "NONE"
                    ),
                    structured_payload_redacted=outcome_payload,
                    confidence=confidence,
                    validation_status=validation_status,
                    redaction_replacements=result.redaction_replacements,
                    interpreter_used=result.interpreter_used,
                    prompt_version=result.prompt_version,
                    created_at=now,
                )
                db.add(outcome)
                db.flush()

                proposal: CustomerProposal | None = None
                if (
                    not policy_suppressed
                    and decision.kind is DecisionKind.AWAIT_CUSTOMER_CONFIRMATION
                    and decision.proposed_action is ActionType.REATTEMPT
                    and extraction is not None
                    and ActionType.REATTEMPT.value in claim.brand_allowed_actions
                    and (
                        claim.minimum_confidence is None
                        or extraction.confidence >= claim.minimum_confidence
                    )
                    and extraction.fields.reattempt_date is not None
                    and extraction.fields.reattempt_slot is not None
                ):
                    policy = validate_reattempt(
                        extraction.fields.reattempt_date,
                        extraction.fields.reattempt_slot,
                        now=now,
                    )
                    if policy.valid:
                        pending = db.scalar(
                            select(CustomerProposal)
                            .where(
                                CustomerProposal.tenant_id == claim.tenant_id,
                                CustomerProposal.conversation_id == conversation.id,
                                CustomerProposal.status == "PENDING",
                            )
                            .order_by(CustomerProposal.created_at.desc())
                            .with_for_update()
                        )
                        if pending is not None and pending.expires_at <= now:
                            pending.status = "EXPIRED"
                            db.flush()
                            pending = None
                        if pending is None:
                            proposal = CustomerProposal(
                                id=uuid4(),
                                tenant_id=claim.tenant_id,
                                customer_reference_id=claim.customer_reference_id,
                                conversation_id=conversation.id,
                                shipment_id=shipment.id,
                                source_message_id=message.id,
                                action_type=ActionType.REATTEMPT.value,
                                payload_redacted={
                                    "date": extraction.fields.reattempt_date.isoformat(),
                                    "slot": extraction.fields.reattempt_slot.value,
                                },
                                status="PENDING",
                                expires_at=now + CUSTOMER_PROPOSAL_TTL,
                                created_at=now,
                            )
                            db.add(proposal)
                            db.flush()

                suppress_reply = policy_suppressed or (
                    not address_blocked
                    and (
                        decision.suppress_outbound
                        or decision.kind
                        in {
                            DecisionKind.SUPPRESS_OUTBOUND,
                            DecisionKind.PAUSE_FOR_HUMAN,
                            DecisionKind.ESCALATE_TO_HUMAN,
                            DecisionKind.NO_OP_TERMINAL,
                        }
                    )
                )
                reply_message: Message | None = None
                if not suppress_reply and decision.reply_template is not ReplyTemplate.NONE:
                    if address_blocked:
                        reply_body = address_blocked_handoff_message(language_value)
                    else:
                        try:
                            language = SupportedLanguage(language_value)
                            reply_body = render_reply(decision.reply_template, language)
                        except (TypeError, ValueError, KeyError):
                            reply_body = ""
                    if reply_body:
                        reply_message = Message(
                            id=uuid4(),
                            tenant_id=claim.tenant_id,
                            conversation_id=conversation.id,
                            direction="OUTBOUND",
                            channel="RELAYX_WEB_CHAT",
                            body_redacted=reply_body,
                            body_ciphertext=None,
                            language=language_value,
                            intent=(
                                ADDRESS_HANDOFF_MESSAGE_INTENT
                                if address_blocked
                                else "CUSTOMER_CHAT_REPLY"
                            ),
                            pii_scrubbed=True,
                            display_state="QUEUED",
                        )
                        db.add(reply_message)
                        db.flush()
                        db.add(
                            OutboxEvent(
                                id=uuid4(),
                                tenant_id=claim.tenant_id,
                                action_id=None,
                                message_id=reply_message.id,
                                event_type="CUSTOMER_CHAT_OUTBOUND_READY",
                                dedupe_key=f"customer-turn-reply:{message.id}",
                                payload_reference={
                                    "message_id": str(reply_message.id),
                                    "kind": "CUSTOMER_CHAT",
                                },
                                status="PENDING",
                                attempts=0,
                                available_at=now,
                                fencing_token=0,
                            )
                        )

                conversation.last_message_at = now
                outbox.status = "PUBLISHED"
                outbox.published_at = now
                outbox.lease_owner = None
                outbox.lease_expires_at = None
                db.add(
                    ShipmentTimelineEvent(
                        tenant_id=claim.tenant_id,
                        shipment_id=shipment.id,
                        ndr_event_id=conversation.ndr_event_id,
                        conversation_id=conversation.id,
                        source="RELAYX",
                        event_type="CUSTOMER_TURN_COMPLETED",
                        detail_redacted={
                            "source_message_id": str(message.id),
                            "outcome_id": str(outcome.id),
                            "proposal_id": str(proposal.id) if proposal is not None else None,
                            "reply_message_id": (
                                str(reply_message.id) if reply_message is not None else None
                            ),
                            "decision_kind": decision_kind,
                        },
                        occurred_at=now,
                    )
                )
                projection = {
                    "source_message_id": str(message.id),
                    "outcome_id": str(outcome.id),
                    "proposal_id": str(proposal.id) if proposal is not None else None,
                    "reply_message_id": str(reply_message.id)
                    if reply_message is not None
                    else None,
                    "decision_kind": decision_kind,
                    "conversation_status": conversation.status,
                    "completed_at": now.astimezone(UTC).isoformat(),
                }
                result_hash = hashlib.sha256(
                    json.dumps(projection, sort_keys=True, separators=(",", ":")).encode("utf-8")
                ).digest()
                record = CustomerTurnCompletionRecord(
                    id=uuid4(),
                    tenant_id=claim.tenant_id,
                    source_message_id=message.id,
                    conversation_id=conversation.id,
                    outbox_id=outbox.id,
                    outcome_id=outcome.id,
                    proposal_id=proposal.id if proposal is not None else None,
                    reply_message_id=reply_message.id if reply_message is not None else None,
                    decision_kind=decision_kind,
                    conversation_status=conversation.status,
                    completed_at=now,
                    result_hash=result_hash,
                    completion_projection=projection,
                    created_at=now,
                )
                db.add(record)
                db.flush()
                return CustomerTurnCompletion(
                    source_message_id=message.id,
                    outcome_id=outcome.id,
                    proposal_id=proposal.id if proposal is not None else None,
                    reply_message_id=reply_message.id if reply_message is not None else None,
                    decision_kind=decision_kind,
                    conversation_status=conversation.status,
                    completed_at=now,
                    replayed=False,
                )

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
        key_candidates: tuple[tuple[int, bytes], ...] = (),
    ) -> CustomerProposalConfirmation:
        """Convert one explicit, idempotent button confirmation into Action + Outbox."""
        if operation_namespace != CUSTOMER_PROPOSAL_CONFIRMATION_NAMESPACE:
            raise ValueError("customer proposal confirmation namespace is invalid")
        if (
            isinstance(key_version, bool)
            or key_version < 1
            or not isinstance(key_digest, bytes)
            or len(key_digest) != 32
            or not isinstance(request_hash, bytes)
            or len(request_hash) != 32
        ):
            raise ValueError("customer proposal confirmation idempotency data is invalid")
        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 160:
            raise ValueError("customer proposal confirmation request id is invalid")
        candidates = _validated_idempotency_key_candidates(
            key_version=key_version,
            key_digest=key_digest,
            key_candidates=key_candidates,
        )
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("customer proposal confirmation timestamp must be timezone-aware")
        if self._proposal_action_factory is None:
            raise CustomerChatPersistenceError()

        # Read the immutable proposal payload, close the read transaction, then
        # resolve HMAC/KMS material before creating the transaction that locks
        # CustomerReference, Shipment, Conversation and Proposal.
        with Session(self._engine) as read_db:
            with read_db.begin():
                set_tenant_context(read_db, context.tenant_id)
                preflight = read_db.scalar(
                    select(CustomerProposal).where(
                        CustomerProposal.tenant_id == context.tenant_id,
                        CustomerProposal.id == proposal_id,
                        CustomerProposal.customer_reference_id == context.customer_reference_id,
                        CustomerProposal.conversation_id == context.conversation_id,
                    )
                )
                if preflight is None:
                    raise CustomerChatRequestError(
                        "CUSTOMER_PROPOSAL_NOT_FOUND",
                        "The customer confirmation is no longer available.",
                        404,
                    )
                payload = dict(preflight.payload_redacted)
                preflight_status = preflight.status
        prepared: PreparedCustomerAction | None = None
        if preflight_status == "PENDING":
            try:
                prepared = self._proposal_action_factory.prepare_confirmed_proposal(
                    tenant_id=context.tenant_id,
                    customer_reference_id=context.customer_reference_id,
                    proposal_id=proposal_id,
                    action_type=ActionType.REATTEMPT,
                    proposal_payload=payload,
                )
            except CustomerProposalActionError:
                raise CustomerChatPersistenceError() from None
            except Exception:
                raise CustomerChatPersistenceError() from None
            if (
                not isinstance(prepared, PreparedCustomerAction)
                or prepared.tenant_id != context.tenant_id
                or prepared.customer_reference_id != context.customer_reference_id
                or prepared.proposal_id != proposal_id
            ):
                raise CustomerChatPersistenceError()

        replay_response: CustomerProposalConfirmation | None = None
        error_after_commit: CustomerChatRequestError | None = None
        with Session(self._engine, expire_on_commit=False) as db:
            with db.begin():
                set_tenant_context(db, context.tenant_id)
                _scope(db, context, now=now, lock=True)
                customer = db.scalar(
                    select(CustomerReference)
                    .where(
                        CustomerReference.tenant_id == context.tenant_id,
                        CustomerReference.id == context.customer_reference_id,
                    )
                    .with_for_update()
                )
                if customer is None:
                    raise CustomerChatRequestError(
                        "CUSTOMER_SESSION_EXPIRED",
                        "The customer session is no longer valid.",
                        401,
                    )
                shipments = list(
                    db.scalars(
                        select(Shipment)
                        .where(
                            Shipment.tenant_id == context.tenant_id,
                            Shipment.customer_reference_id == context.customer_reference_id,
                        )
                        .order_by(Shipment.id)
                        .with_for_update()
                    ).all()
                )
                conversations = (
                    list(
                        db.scalars(
                            select(Conversation)
                            .where(
                                Conversation.tenant_id == context.tenant_id,
                                Conversation.shipment_id.in_([row.id for row in shipments]),
                            )
                            .order_by(Conversation.id)
                            .with_for_update()
                        ).all()
                    )
                    if shipments
                    else []
                )
                conversation = next(
                    (row for row in conversations if row.id == context.conversation_id),
                    None,
                )
                if conversation is None:
                    raise CustomerChatRequestError(
                        "CUSTOMER_PROPOSAL_NOT_FOUND",
                        "The customer confirmation is no longer available.",
                        404,
                    )
                shipment = next(row for row in shipments if row.id == conversation.shipment_id)
                proposal = db.scalar(
                    select(CustomerProposal)
                    .where(
                        CustomerProposal.tenant_id == context.tenant_id,
                        CustomerProposal.id == proposal_id,
                        CustomerProposal.customer_reference_id == context.customer_reference_id,
                        CustomerProposal.conversation_id == context.conversation_id,
                    )
                    .with_for_update()
                )
                if proposal is None:
                    raise CustomerChatRequestError(
                        "CUSTOMER_PROPOSAL_NOT_FOUND",
                        "The customer confirmation is no longer available.",
                        404,
                    )

                if proposal.status == "CONFIRMED":
                    same_key = (
                        proposal.confirmation_key_version,
                        proposal.confirmation_key_digest,
                    ) in candidates
                    same_request = (
                        proposal.confirmation_request_hash == request_hash
                        and proposal.confirmation_key_expires_at is not None
                        and proposal.confirmation_key_expires_at > now
                    )
                    if same_key and same_request:
                        action = db.scalar(
                            select(Action).where(
                                Action.tenant_id == context.tenant_id,
                                Action.id == proposal.action_id,
                            )
                        )
                        outbox_id = None
                        if action is not None:
                            outbox_id = db.scalar(
                                select(OutboxEvent.id)
                                .where(
                                    OutboxEvent.tenant_id == context.tenant_id,
                                    OutboxEvent.action_id == action.id,
                                    OutboxEvent.event_type == "TMS_ACTION_DISPATCH",
                                )
                                .order_by(OutboxEvent.created_at.desc())
                                .limit(1)
                            )
                        if action is None or not proposal.confirmation_request_id:
                            raise CustomerChatPersistenceError()
                        replay_response = CustomerProposalConfirmation(
                            proposal_id=proposal.id,
                            action_id=action.id,
                            outbox_id=outbox_id,
                            status="CONFIRMED",
                            confirmed_at=proposal.confirmed_at,
                            request_id=proposal.confirmation_request_id,
                            replayed=True,
                        )
                    else:
                        raise CustomerChatRequestError(
                            "IDEMPOTENCY_CONFLICT",
                            "This proposal was already confirmed with a different request.",
                            409,
                        )
                elif (
                    db.scalar(
                        select(CustomerCommunicationSuppression.id).where(
                            CustomerCommunicationSuppression.tenant_id == context.tenant_id,
                            CustomerCommunicationSuppression.customer_reference_id
                            == context.customer_reference_id,
                        )
                    )
                    is not None
                ):
                    # Permanent customer-wide STOP takes precedence over a
                    # cancelled pending proposal's terminal status. Preserve
                    # idempotent replay of proposals confirmed before STOP.
                    raise CustomerChatRequestError(
                        "CUSTOMER_COMMUNICATION_SUPPRESSED",
                        "This customer confirmation can no longer be used.",
                        409,
                    )
                elif proposal.status != "PENDING":
                    raise CustomerChatRequestError(
                        "CUSTOMER_PROPOSAL_NOT_PENDING",
                        "The customer confirmation is no longer pending.",
                        409,
                    )
                elif proposal.expires_at <= now:
                    proposal.status = "EXPIRED"
                    error_after_commit = CustomerChatRequestError(
                        "CUSTOMER_PROPOSAL_EXPIRED",
                        "This confirmation has expired. Request an updated proposal.",
                        409,
                    )
                else:
                    customer_suppressed, shipment_opted_out, human_owned = (
                        self._turn_policy_blocked(
                            db,
                            tenant_id=context.tenant_id,
                            customer_reference_id=context.customer_reference_id,
                            shipment_id=shipment.id,
                            conversation=conversation,
                            now=now,
                        )
                    )
                    brand = db.scalar(
                        select(Brand).where(
                            Brand.tenant_id == context.tenant_id,
                            Brand.id == shipment.brand_id,
                        )
                    )
                    allowed_actions = (
                        set(brand.allowed_actions or []) if brand is not None else set()
                    )
                    try:
                        target_date = date.fromisoformat(str(proposal.payload_redacted["date"]))
                        target_slot = ReattemptSlot(str(proposal.payload_redacted["slot"]))
                    except (KeyError, TypeError, ValueError):
                        target_date = None
                        target_slot = None
                    policy = validate_reattempt(target_date, target_slot, now=now)
                    if customer_suppressed or shipment_opted_out or human_owned:
                        proposal.status = "CANCELLED"
                        error_after_commit = CustomerChatRequestError(
                            "CUSTOMER_COMMUNICATION_SUPPRESSED",
                            "This customer confirmation can no longer be used.",
                            409,
                        )
                    elif (
                        brand is None
                        or ActionType.REATTEMPT.value not in allowed_actions
                        or conversation.status != ConversationStatus.AWAITING_CONFIRMATION.value
                        or conversation.human_owner_id is not None
                        or not policy.valid
                    ):
                        proposal.status = "CANCELLED"
                        error_after_commit = CustomerChatRequestError(
                            "CUSTOMER_PROPOSAL_POLICY_CHANGED",
                            "The proposed action is no longer valid.",
                            409,
                        )
                    elif prepared is None:
                        raise CustomerChatPersistenceError()
                    else:
                        action_view = SimpleNamespace(
                            id=proposal.id,
                            tenant_id=proposal.tenant_id,
                            customer_reference_id=proposal.customer_reference_id,
                            conversation_id=proposal.conversation_id,
                            shipment_id=proposal.shipment_id,
                            action_type=proposal.action_type,
                            status="CONFIRMED",
                            confirmed_by="CUSTOMER_EXPLICIT_CONFIRMATION",
                            confirmation_source="CUSTOMER_WEB_CHAT_CONFIRM_BUTTON",
                            confirmed_at=now,
                            payload_redacted=proposal.payload_redacted,
                        )
                        try:
                            action = self._proposal_action_factory.build_confirmed_proposal_action(
                                session=db,
                                context=context,
                                proposal=action_view,
                                now=now,
                                prepared_action=prepared,
                            )
                            intent = enqueue_action_intent(db, action, now=now)
                        except CustomerProposalActionError:
                            raise CustomerChatPersistenceError() from None
                        except Exception:
                            raise CustomerChatPersistenceError() from None
                        proposal.status = "CONFIRMED"
                        proposal.confirmed_by = "CUSTOMER_EXPLICIT_CONFIRMATION"
                        proposal.confirmation_source = "CUSTOMER_WEB_CHAT_CONFIRM_BUTTON"
                        proposal.confirmed_at = now
                        proposal.confirmation_key_version = key_version
                        proposal.confirmation_key_digest = key_digest
                        proposal.confirmation_request_hash = request_hash
                        proposal.confirmation_key_expires_at = now + timedelta(hours=24)
                        proposal.confirmation_request_id = request_id
                        if not proposal.confirmation_request_id:
                            raise CustomerChatPersistenceError()
                        proposal.action_id = intent.action_id
                        try:
                            conversation.status = transition_conversation(
                                conversation.status,
                                ConversationStatus.ACTION_PENDING,
                                reminder_count=conversation.reminder_count,
                            ).value
                        except InvalidConversationTransition:
                            raise CustomerChatRequestError(
                                "CUSTOMER_PROPOSAL_POLICY_CHANGED",
                                "The conversation is no longer eligible for confirmation.",
                                409,
                            ) from None
                        db.add(
                            ShipmentTimelineEvent(
                                tenant_id=context.tenant_id,
                                shipment_id=shipment.id,
                                ndr_event_id=conversation.ndr_event_id,
                                conversation_id=conversation.id,
                                action_id=intent.action_id,
                                source="RELAYX",
                                event_type="CUSTOMER_PROPOSAL_CONFIRMED",
                                detail_redacted={
                                    "proposal_id": str(proposal.id),
                                    "action_id": str(intent.action_id),
                                    "confirmation_source": "CUSTOMER_WEB_CHAT_CONFIRM_BUTTON",
                                },
                                occurred_at=now,
                            )
                        )
                        replay_response = CustomerProposalConfirmation(
                            proposal_id=proposal.id,
                            action_id=intent.action_id,
                            outbox_id=intent.outbox_id,
                            status="CONFIRMED",
                            confirmed_at=now,
                            request_id=proposal.confirmation_request_id,
                            replayed=False,
                        )
                        db.flush()
        if error_after_commit is not None:
            raise error_after_commit
        if replay_response is None:
            raise CustomerChatPersistenceError()
        return replay_response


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

    safe_address_handoff = (
        message.intent == ADDRESS_HANDOFF_MESSAGE_INTENT
        and message.body_redacted in ADDRESS_BLOCKED_HANDOFF_REPLIES
        and message.body_ciphertext is None
        and message.pii_scrubbed is True
    )
    # Reauthorize at the final locked Conversation + Outbox + Message boundary.
    # Candidate discovery alone is never permission to deliver in human control.
    # A static privacy handoff is the sole exception in an unassigned HUMAN_QUEUE.
    if conversation.human_owner_id is not None:
        return None
    if conversation.status == ConversationStatus.HUMAN_ACTIVE.value:
        return None
    if conversation.status == ConversationStatus.HUMAN_QUEUE.value:
        if not safe_address_handoff:
            return None
    elif message.intent == ADDRESS_HANDOFF_MESSAGE_INTENT:
        # A privacy handoff is valid only while the conversation is queued for
        # human review; never replay it after release or in another state.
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
