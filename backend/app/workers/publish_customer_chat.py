"""Publish queued customer-web-chat messages into the authenticated read model.

The browser polls the conversation endpoint; no external delivery provider is
invoked here. Claim and PUBLISHED transition are committed together so STOP
and render-ACK observe one durable lifecycle.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from app.db.customer_chat_persistence import claim_customer_outbound_message
from app.db.models import (
    Conversation,
    CustomerCommunicationSuppression,
    Message,
    OutboxEvent,
    Shipment,
)
from app.db.session import set_tenant_context
from app.services.conversations.address_safety import (
    ADDRESS_BLOCKED_HANDOFF_REPLIES,
    ADDRESS_HANDOFF_MESSAGE_INTENT,
)
from sqlalchemy import and_, exists, or_, select
from sqlalchemy.orm import Session

SessionFactory = Callable[[], Session]
_OUTBOUND_READY = "CUSTOMER_CHAT_OUTBOUND_READY"
_OPTED_OUT = "OPTED_OUT"
_HUMAN_CONTROLLED = ("HUMAN_QUEUE", "HUMAN_ACTIVE")


def publish_customer_outbound_messages(
    session_factory: SessionFactory,
    tenant_id: UUID,
    *,
    worker_id: str,
    now: datetime | None = None,
    batch_size: int = 50,
) -> int:
    """Make pending OUTBOUND_READY messages available to the customer GET API.

    Candidate discovery is a non-locking, tenant-scoped read. Each candidate is
    revalidated and claimed by SENTINEL's CustomerReference-first helper inside
    a fresh transaction. The row transitions LEASED -> PUBLISHED in that same
    transaction because web-chat delivery is the durable read-model publication
    itself; there is no network call between claim and publication.
    """
    current_time = now or datetime.now(UTC)
    if current_time.tzinfo is None or current_time.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    current_time = current_time.astimezone(UTC)

    owner = worker_id.strip() if isinstance(worker_id, str) else ""
    if not owner or len(owner) > 160:
        raise ValueError("worker_id must contain 1 to 160 characters")
    if (
        isinstance(batch_size, bool)
        or not isinstance(batch_size, int)
        or not 1 <= batch_size <= 100
    ):
        raise ValueError("batch_size must be an integer between 1 and 100")

    suppressed_customer = exists(
        select(CustomerCommunicationSuppression.id).where(
            CustomerCommunicationSuppression.tenant_id == tenant_id,
            CustomerCommunicationSuppression.customer_reference_id
            == Shipment.customer_reference_id,
        )
    )
    safe_address_handoff = and_(
        Message.intent == ADDRESS_HANDOFF_MESSAGE_INTENT,
        Message.body_redacted.in_(ADDRESS_BLOCKED_HANDOFF_REPLIES),
        Message.body_ciphertext.is_(None),
        Message.pii_scrubbed.is_(True),
        Message.body_redacted.is_not(None),
    )
    candidate_statement = (
        select(OutboxEvent.message_id, Shipment.customer_reference_id)
        .select_from(OutboxEvent)
        .join(
            Message,
            (Message.tenant_id == OutboxEvent.tenant_id) & (Message.id == OutboxEvent.message_id),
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
            OutboxEvent.event_type == _OUTBOUND_READY,
            OutboxEvent.status == "PENDING",
            OutboxEvent.available_at <= current_time,
            OutboxEvent.message_id.is_not(None),
            Message.direction == "OUTBOUND",
            Message.display_state == "QUEUED",
            Conversation.status != _OPTED_OUT,
            or_(Conversation.status.notin_(_HUMAN_CONTROLLED), safe_address_handoff),
            or_(Conversation.human_owner_id.is_(None), safe_address_handoff),
            Shipment.customer_reference_id.is_not(None),
            ~suppressed_customer,
        )
        .order_by(Shipment.customer_reference_id, OutboxEvent.id)
        .limit(batch_size)
    )

    with session_factory() as session, session.begin():
        set_tenant_context(session, tenant_id)
        candidates = session.execute(candidate_statement).all()

    published = 0
    for message_id, customer_reference_id in candidates:
        with session_factory() as session, session.begin():
            set_tenant_context(session, tenant_id)
            claim = claim_customer_outbound_message(
                session,
                tenant_id=tenant_id,
                customer_reference_id=customer_reference_id,
                message_id=message_id,
                worker_id=owner,
                now=current_time,
            )
            if claim is None:
                continue

            outbox = session.scalar(
                select(OutboxEvent)
                .where(
                    OutboxEvent.tenant_id == tenant_id,
                    OutboxEvent.id == claim.outbox_id,
                )
                .with_for_update()
            )
            if (
                outbox is None
                or outbox.status != "LEASED"
                or outbox.lease_owner != claim.lease_owner
                or outbox.fencing_token != claim.fencing_token
                or outbox.lease_expires_at is None
                or outbox.lease_expires_at <= current_time
            ):
                raise RuntimeError("customer outbound claim is no longer current")

            outbox.status = "PUBLISHED"
            outbox.published_at = current_time
            outbox.lease_owner = None
            outbox.lease_expires_at = None
            session.flush()
            published += 1

    return published
