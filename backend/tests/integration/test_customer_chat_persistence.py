"""PostgreSQL race and idempotency tests for durable customer chat."""

from __future__ import annotations

import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event
from uuid import UUID, uuid4

import app.workers.publish_customer_chat as customer_chat_publisher
import pytest
from app.core.config import get_settings
from app.core.operator_auth import OperatorPermission, OperatorPrincipal
from app.db.customer_runtime import CustomerChatRuntime, build_customer_chat_runtime
from app.db.models import (
    Action,
    ActionAttempt,
    ActionAttemptEvent,
    ActionDispatchPermit,
    AuditEvent,
    Brand,
    Conversation,
    CustomerAccessGrant,
    CustomerCommunicationSuppression,
    CustomerMessageIdempotency,
    CustomerProposal,
    CustomerReference,
    CustomerRenderAckIdempotency,
    CustomerSession,
    Message,
    NdrEvent,
    OutboxEvent,
    Shipment,
    ShipmentTimelineEvent,
    Tenant,
)
from app.db.session import build_engine, set_tenant_context
from app.domain.customer_chat_contracts import CustomerTurnWorkClaim
from app.domain.enums import ActionStatus, ActionType, ConversationStatus
from app.services.actions.dispatcher import DispatchClaimStatus, claim_next_action
from app.services.actions.write_controls import WriteControlSnapshot
from app.services.conversations.human_ownership import (
    HumanClaimConflict,
    HumanTakeoverReason,
    takeover_conversation,
)
from app.services.conversations.turn_processor import process_customer_turn
from app.services.customer_chat import CustomerChatRequestError, CustomerSessionContext
from app.workers.process_customer_turns import CustomerTurnWorker
from app.workers.process_outbox import dispatch_next_action
from sqlalchemy import event, func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session
from tests.support.customer_chat_keys import deterministic_customer_chat_key_providers


@dataclass(frozen=True, slots=True)
class CustomerScenario:
    tenant_id: UUID
    customer_reference_id: UUID
    shipment_id: UUID
    conversation_id: UUID
    context: CustomerSessionContext
    runtime: CustomerChatRuntime
    now: datetime


@pytest.fixture(scope="module")
def postgres_engine() -> Engine:
    engine = build_engine(get_settings().database_url)
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:
        engine.dispose()
        if (
            get_settings().app_env == "test"
            and os.environ.get("RELAYX_REQUIRE_POSTGRES_TESTS") == "1"
        ):
            pytest.fail(f"PostgreSQL customer-chat tests are required but DB is unavailable: {exc}")
        pytest.skip(f"PostgreSQL customer-chat test database unavailable: {exc}")
    yield engine
    engine.dispose()


def _seed_customer_scenario(
    engine: Engine,
    *,
    conversation_status: str = "ACTIVE",
    identity_hmac: bytes | None = None,
) -> CustomerScenario:
    now = datetime.now(UTC).replace(microsecond=0)
    tenant_id, brand_id, customer_reference_id = uuid4(), uuid4(), uuid4()
    shipment_id, ndr_event_id, conversation_id = uuid4(), uuid4(), uuid4()
    grant_id, session_id = uuid4(), uuid4()
    session_digest = hashlib.sha256(uuid4().bytes).digest()
    idle_expires_at = now + timedelta(minutes=30)
    absolute_expires_at = now + timedelta(hours=8)

    with Session(engine) as db, db.begin():
        set_tenant_context(db, tenant_id)
        db.add(
            Tenant(
                id=tenant_id,
                name=f"customer-chat-test-{tenant_id}",
                tms_secret_ref="secret://test-only-placeholder",
                config={"tms_writes_enabled": True},
            )
        )
        db.flush()
        db.add(
            Brand(
                id=brand_id,
                tenant_id=tenant_id,
                name=f"customer-chat-brand-{brand_id}",
                allowed_actions=["REATTEMPT", "OPT_OUT"],
                supported_languages=["en", "hi", "hinglish", "ta"],
                config={},
            )
        )
        db.add(
            CustomerReference(
                id=customer_reference_id,
                tenant_id=tenant_id,
                identity_hmac=identity_hmac or uuid4().bytes * 4,
                encrypted_contact_ref="synthetic://customer-chat-test",
            )
        )
        db.flush()
        db.add(
            Shipment(
                id=shipment_id,
                tenant_id=tenant_id,
                brand_id=brand_id,
                customer_reference_id=customer_reference_id,
                awb_ciphertext=b"synthetic-awb-ciphertext",
                awb_lookup_hmac=uuid4().bytes * 4,
                tms_status="NDR",
            )
        )
        db.flush()
        db.add(
            NdrEvent(
                id=ndr_event_id,
                tenant_id=tenant_id,
                shipment_id=shipment_id,
                dedupe_fingerprint=uuid4().bytes * 4,
                reason_code="CUSTOMER_UNAVAILABLE",
                attempt_no=1,
                attempted_at=now,
                occurred_at=now,
                source="POLL",
                payload_hash=uuid4().bytes * 4,
            )
        )
        db.flush()
        db.add(
            Conversation(
                id=conversation_id,
                tenant_id=tenant_id,
                shipment_id=shipment_id,
                ndr_event_id=ndr_event_id,
                status=conversation_status,
                language="en",
                script="LATIN",
                reminder_count=0,
                started_at=now,
            )
        )
        db.flush()
        db.add(
            CustomerAccessGrant(
                id=grant_id,
                tenant_id=tenant_id,
                conversation_id=conversation_id,
                token_digest=uuid4().bytes + uuid4().bytes,
                status="EXCHANGED",
                ttl_seconds=86400,
                expires_at=now + timedelta(hours=24),
                exchanged_at=now,
                created_at=now,
            )
        )
        db.flush()
        db.add(
            CustomerSession(
                id=session_id,
                tenant_id=tenant_id,
                conversation_id=conversation_id,
                grant_id=grant_id,
                session_digest=session_digest,
                status="ACTIVE",
                expires_at=idle_expires_at,
                idle_expires_at=idle_expires_at,
                absolute_expires_at=absolute_expires_at,
                csrf_version=1,
                csrf_key_version=1,
                created_at=now,
            )
        )

    context = CustomerSessionContext(
        tenant_id=tenant_id,
        customer_reference_id=customer_reference_id,
        conversation_id=conversation_id,
        session_id=session_id,
        session_token_digest=session_digest,
        idle_expires_at=idle_expires_at,
        absolute_expires_at=absolute_expires_at,
        csrf_version=1,
        csrf_key_version=1,
    )
    runtime = build_customer_chat_runtime(
        engine,
        keys=deterministic_customer_chat_key_providers(),
    )
    return CustomerScenario(
        tenant_id=tenant_id,
        customer_reference_id=customer_reference_id,
        shipment_id=shipment_id,
        conversation_id=conversation_id,
        context=context,
        runtime=runtime,
        now=now,
    )


def _submit_message(scenario: CustomerScenario, text_value: str, *, now: datetime):
    return scenario.runtime.chat_service.submit_message(
        context=scenario.context,
        text=text_value,
        language_hint=None,
        idempotency_key=f"customer-chat-test-key-{uuid4()}",
        request_id=f"customer-chat-test-{uuid4()}",
        now=now,
    )


def _insert_pending_proposal(
    engine: Engine,
    scenario: CustomerScenario,
    *,
    now: datetime,
) -> UUID:
    accepted = _submit_message(scenario, "I can accept a new delivery attempt.", now=now)
    proposal_id = uuid4()
    target_date = now.date() + timedelta(days=1)
    if target_date.weekday() == 6:
        target_date += timedelta(days=1)
    with Session(engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        db.add(
            CustomerProposal(
                id=proposal_id,
                tenant_id=scenario.tenant_id,
                customer_reference_id=scenario.customer_reference_id,
                conversation_id=scenario.conversation_id,
                shipment_id=scenario.shipment_id,
                source_message_id=accepted.message_id,
                action_type="REATTEMPT",
                payload_redacted={"date": target_date.isoformat(), "slot": "afternoon"},
                status="PENDING",
                expires_at=now + timedelta(minutes=15),
                created_at=now,
            )
        )
    return proposal_id


def _count_for_tenant(engine: Engine, tenant_id: UUID, statement) -> int:
    with Session(engine) as db, db.begin():
        set_tenant_context(db, tenant_id)
        return int(db.scalar(statement) or 0)


def test_stop_and_send_race_is_customer_reference_serialized(postgres_engine: Engine) -> None:
    scenario = _seed_customer_scenario(postgres_engine)
    barrier = Barrier(2)

    def submit(text_value: str):
        barrier.wait(timeout=10)
        try:
            response = _submit_message(scenario, text_value, now=scenario.now)
            return ("ok", response.status)
        except CustomerChatRequestError as exc:
            return ("error", exc.code)

    with ThreadPoolExecutor(max_workers=2) as pool:
        stop_future = pool.submit(submit, "STOP")
        send_future = pool.submit(submit, "Please help me reschedule this delivery.")
        stop_result = stop_future.result(timeout=30)
        send_result = send_future.result(timeout=30)

    assert stop_result == ("ok", "QUEUED")
    assert send_result in {
        ("ok", "QUEUED"),
        ("error", "CUSTOMER_OPTED_OUT"),
    }

    persistence = scenario.runtime.chat_service._persistence
    claim = persistence.claim_next_customer_turn(
        tenant_id=scenario.tenant_id,
        worker_id="stop-race-check",
        now=scenario.now + timedelta(seconds=1),
        lease_seconds=5,
    )
    assert claim is None

    suppression_count = _count_for_tenant(
        postgres_engine,
        scenario.tenant_id,
        select(func.count())
        .select_from(CustomerCommunicationSuppression)
        .where(
            CustomerCommunicationSuppression.customer_reference_id == scenario.customer_reference_id
        ),
    )
    assert suppression_count == 1

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        opt_out_action = db.scalar(
            select(Action).where(
                Action.conversation_id == scenario.conversation_id,
                Action.action_type == "OPT_OUT",
            )
        )
        assert opt_out_action is not None
        assert opt_out_action.idempotency_key_version == 1
        assert opt_out_action.payload_key_version == 1

    accepted_outbox_rows = _count_for_tenant(
        postgres_engine,
        scenario.tenant_id,
        select(func.count())
        .select_from(OutboxEvent)
        .where(
            OutboxEvent.event_type == "CUSTOMER_CHAT_MESSAGE_ACCEPTED",
            OutboxEvent.status == "CANCELLED",
        ),
    )
    assert accepted_outbox_rows in {0, 1}

    with pytest.raises(CustomerChatRequestError) as blocked:
        _submit_message(
            scenario,
            "A later message must remain suppressed.",
            now=scenario.now + timedelta(seconds=2),
        )
    assert blocked.value.code == "CUSTOMER_OPTED_OUT"



def test_published_customer_message_is_not_recalled_by_later_stop(
    postgres_engine: Engine,
) -> None:
    """Publisher-first ordering preserves the committed QUEUED->AVAILABLE publication."""
    scenario = _seed_customer_scenario(postgres_engine)
    message_id = uuid4()
    outbox_id = uuid4()

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        db.add(
            Message(
                id=message_id,
                tenant_id=scenario.tenant_id,
                conversation_id=scenario.conversation_id,
                direction="OUTBOUND",
                channel="RELAYX_WEB_CHAT",
                body_redacted="A synthetic delivery update.",
                body_ciphertext=None,
                language="en",
                intent="CUSTOMER_CHAT_REPLY",
                pii_scrubbed=True,
                display_state="QUEUED",
                created_at=scenario.now,
            )
        )
        db.flush()
        db.add(
            OutboxEvent(
                id=outbox_id,
                tenant_id=scenario.tenant_id,
                action_id=None,
                message_id=message_id,
                event_type="CUSTOMER_CHAT_OUTBOUND_READY",
                dedupe_key=f"sentinel-publisher-first:{message_id}",
                payload_reference={"message_id": str(message_id)},
                status="PENDING",
                attempts=0,
                available_at=scenario.now,
                fencing_token=0,
            )
        )

    publication_time = scenario.now + timedelta(seconds=1)
    published = customer_chat_publisher.publish_customer_outbound_messages(
        lambda: Session(postgres_engine, expire_on_commit=False),
        scenario.tenant_id,
        worker_id="sentinel-publisher-first",
        now=publication_time,
        batch_size=10,
    )
    assert published == 1

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        message = db.get(Message, message_id)
        outbox = db.get(OutboxEvent, outbox_id)
        assert message is not None and message.display_state == "AVAILABLE"
        assert outbox is not None and outbox.status == "PUBLISHED"
        assert outbox.published_at == publication_time

    # The publisher's transaction committed first. A later STOP cannot claim
    # this AVAILABLE message was never published or convert PUBLISHED back to
    # CANCELLED. This is the inverse ordering of the STOP-wins test below.
    stop = _submit_message(
        scenario,
        "STOP",
        now=scenario.now + timedelta(seconds=2),
    )
    assert stop.status == "QUEUED"

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        message = db.get(Message, message_id)
        outbox = db.get(OutboxEvent, outbox_id)
        suppression = db.scalar(
            select(CustomerCommunicationSuppression.id).where(
                CustomerCommunicationSuppression.tenant_id == scenario.tenant_id,
                CustomerCommunicationSuppression.customer_reference_id
                == scenario.customer_reference_id,
            )
        )
        assert suppression is not None
        assert message is not None and message.display_state == "AVAILABLE"
        assert outbox is not None and outbox.status == "PUBLISHED"
        assert outbox.published_at == publication_time


def test_stop_first_serializes_against_customer_web_chat_publisher_claim(
    postgres_engine: Engine,
    monkeypatch,
) -> None:
    """A candidate discovered before STOP must be revalidated after the customer lock."""
    scenario = _seed_customer_scenario(postgres_engine)
    message_id = uuid4()
    outbox_id = uuid4()
    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        db.add(
            Message(
                id=message_id,
                tenant_id=scenario.tenant_id,
                conversation_id=scenario.conversation_id,
                direction="OUTBOUND",
                channel="RELAYX_WEB_CHAT",
                body_redacted="A synthetic delivery update.",
                body_ciphertext=None,
                language="en",
                intent="CUSTOMER_CHAT_REPLY",
                pii_scrubbed=True,
                display_state="QUEUED",
                available_at=scenario.now,
            )
        )
        db.flush()
        db.add(
            OutboxEvent(
                id=outbox_id,
                tenant_id=scenario.tenant_id,
                action_id=None,
                message_id=message_id,
                event_type="CUSTOMER_CHAT_OUTBOUND_READY",
                dedupe_key=f"sentinel-stop-publisher:{message_id}",
                payload_reference={"message_id": str(message_id)},
                status="PENDING",
                attempts=0,
                available_at=scenario.now,
                fencing_token=0,
            )
        )

    candidate_discovered = Event()
    continue_to_claim = Event()
    real_claim = customer_chat_publisher.claim_customer_outbound_message

    def pause_before_customer_reference_claim(session, **kwargs):
        candidate_discovered.set()
        assert continue_to_claim.wait(timeout=10), "test did not release publisher claim"
        return real_claim(session, **kwargs)

    monkeypatch.setattr(
        customer_chat_publisher,
        "claim_customer_outbound_message",
        pause_before_customer_reference_claim,
    )

    with ThreadPoolExecutor(max_workers=1) as pool:
        publish_future = pool.submit(
            customer_chat_publisher.publish_customer_outbound_messages,
            lambda: Session(postgres_engine, expire_on_commit=False),
            scenario.tenant_id,
            worker_id="sentinel-stop-race-publisher",
            now=scenario.now + timedelta(seconds=2),
            batch_size=10,
        )
        assert candidate_discovered.wait(timeout=10), "publisher did not discover queued candidate"

        # The publisher has discovered the candidate but has not acquired the
        # CustomerReference lock. STOP wins this ordering and commits suppression.
        stop = _submit_message(
            scenario,
            "STOP",
            now=scenario.now + timedelta(seconds=1),
        )
        assert stop.status == "QUEUED"
        continue_to_claim.set()
        published = publish_future.result(timeout=20)

    assert published == 0
    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        message = db.get(Message, message_id)
        outbox = db.get(OutboxEvent, outbox_id)
        suppression = db.scalar(
            select(CustomerCommunicationSuppression).where(
                CustomerCommunicationSuppression.tenant_id == scenario.tenant_id,
                CustomerCommunicationSuppression.customer_reference_id
                == scenario.customer_reference_id,
            )
        )
        assert suppression is not None
        assert message is not None and message.display_state == "SUPPRESSED"
        assert outbox is not None and outbox.status == "CANCELLED"
        assert outbox.published_at is None



def test_publish_revalidates_human_ownership_after_candidate_discovery(
    postgres_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A takeover committed after candidate discovery blocks the locked publish claim."""
    scenario = _seed_customer_scenario(postgres_engine)
    message_id = uuid4()
    outbox_id = uuid4()
    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        db.add(
            Message(
                id=message_id,
                tenant_id=scenario.tenant_id,
                conversation_id=scenario.conversation_id,
                direction="OUTBOUND",
                channel="RELAYX_WEB_CHAT",
                body_redacted="A synthetic delivery update.",
                body_ciphertext=None,
                language="en",
                intent="CUSTOMER_CHAT_REPLY",
                pii_scrubbed=True,
                display_state="QUEUED",
                available_at=scenario.now,
            )
        )
        db.flush()
        db.add(
            OutboxEvent(
                id=outbox_id,
                tenant_id=scenario.tenant_id,
                action_id=None,
                message_id=message_id,
                event_type="CUSTOMER_CHAT_OUTBOUND_READY",
                dedupe_key=f"sentinel-human-takeover-race:{message_id}",
                payload_reference={"message_id": str(message_id)},
                status="PENDING",
                attempts=0,
                available_at=scenario.now,
                fencing_token=0,
            )
        )

    candidate_discovered = Event()
    continue_to_claim = Event()
    real_claim = customer_chat_publisher.claim_customer_outbound_message

    def pause_before_locked_claim(session, **kwargs):
        candidate_discovered.set()
        assert continue_to_claim.wait(timeout=10), "test did not release publisher claim"
        return real_claim(session, **kwargs)

    monkeypatch.setattr(
        customer_chat_publisher,
        "claim_customer_outbound_message",
        pause_before_locked_claim,
    )

    with ThreadPoolExecutor(max_workers=1) as pool:
        publish_future = pool.submit(
            customer_chat_publisher.publish_customer_outbound_messages,
            lambda: Session(postgres_engine, expire_on_commit=False),
            scenario.tenant_id,
            worker_id="sentinel-human-takeover-publisher",
            now=scenario.now + timedelta(seconds=2),
            batch_size=10,
        )
        assert candidate_discovered.wait(timeout=10), "publisher did not discover queued candidate"

        # Model the operator queue transition and authenticated takeover after
        # non-locking candidate discovery but before the final locked claim.
        principal = OperatorPrincipal(
            tenant_id=scenario.tenant_id,
            subject="sentinel-human-takeover-operator",
            permissions=frozenset({OperatorPermission.CONVERSATION_TAKEOVER}),
            expires_at=scenario.now + timedelta(hours=1),
            issuer="https://identity.example.test",
        )
        with Session(postgres_engine) as db, db.begin():
            set_tenant_context(db, scenario.tenant_id)
            conversation = db.get(Conversation, scenario.conversation_id)
            assert conversation is not None
            assert conversation.status == ConversationStatus.ACTIVE.value
            conversation.status = ConversationStatus.HUMAN_QUEUE.value
            db.flush()
            takeover_conversation(
                db,
                principal,
                scenario.conversation_id,
                HumanTakeoverReason.CUSTOMER_REQUEST,
            )

        continue_to_claim.set()
        published = publish_future.result(timeout=20)

    assert published == 0
    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        conversation = db.get(Conversation, scenario.conversation_id)
        message = db.get(Message, message_id)
        outbox = db.get(OutboxEvent, outbox_id)
        assert conversation is not None
        assert conversation.status == ConversationStatus.HUMAN_ACTIVE.value
        assert conversation.human_owner_id == "sentinel-human-takeover-operator"
        assert message is not None and message.display_state == "QUEUED"
        assert outbox is not None and outbox.status == "PENDING"
        assert outbox.lease_owner is None
        assert outbox.lease_expires_at is None
        assert outbox.published_at is None


def test_same_customer_identity_hmac_is_tenant_scoped_for_stop_suppression(
    postgres_engine: Engine,
) -> None:
    """A colliding identity digest in another tenant must not inherit STOP suppression."""
    shared_identity_hmac = hashlib.sha512(b"synthetic-cross-tenant-customer-collision").digest()
    stopped = _seed_customer_scenario(
        postgres_engine,
        identity_hmac=shared_identity_hmac,
    )
    independent = _seed_customer_scenario(
        postgres_engine,
        identity_hmac=shared_identity_hmac,
    )

    _submit_message(stopped, "STOP", now=stopped.now)
    response = _submit_message(
        independent,
        "Please help me with my delivery.",
        now=independent.now,
    )
    assert response.status == "QUEUED"

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, stopped.tenant_id)
        stopped_suppression = db.scalar(
            select(CustomerCommunicationSuppression).where(
                CustomerCommunicationSuppression.tenant_id == stopped.tenant_id,
                CustomerCommunicationSuppression.customer_reference_id
                == stopped.customer_reference_id,
            )
        )
        assert stopped_suppression is not None
        assert db.get(Message, response.message_id) is None

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, independent.tenant_id)
        independent_suppression = db.scalar(
            select(CustomerCommunicationSuppression).where(
                CustomerCommunicationSuppression.tenant_id == independent.tenant_id,
                CustomerCommunicationSuppression.customer_reference_id
                == independent.customer_reference_id,
            )
        )
        accepted_message = db.get(Message, response.message_id)
        conversation = db.get(Conversation, independent.conversation_id)
        assert independent_suppression is None
        assert accepted_message is not None
        assert accepted_message.body_redacted == "Please help me with my delivery."
        assert conversation is not None
        assert conversation.status == ConversationStatus.ACTIVE.value


def test_postgres_rejects_timeline_and_action_attempt_event_mutations(
    postgres_engine: Engine,
) -> None:
    """Both append-only evidence tables reject UPDATE and DELETE on PostgreSQL."""
    scenario = _seed_customer_scenario(postgres_engine)
    action_id, attempt_id, attempt_event_id, timeline_event_id = (
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
    )
    payload_hash = hashlib.sha512(b"sentinel-append-only-synthetic-action").digest()

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        db.add(
            Action(
                id=action_id,
                tenant_id=scenario.tenant_id,
                shipment_id=scenario.shipment_id,
                conversation_id=scenario.conversation_id,
                action_type=ActionType.REATTEMPT.value,
                idempotency_key=f"sentinel-append-only:{action_id}",
                idempotency_key_version=1,
                payload_hash=payload_hash,
                payload_ciphertext=b"synthetic-ciphertext-only",
                payload_key_ref="test-only:append-only-key",
                payload_key_version=1,
                authorization_evidence_redacted={"source": "SYNTHETIC_TEST"},
                authorized_by="CUSTOMER_EXPLICIT_CONFIRMATION",
                authorized_at=scenario.now,
                policy_version="sentinel-append-only-test-v1",
                status=ActionStatus.PENDING.value,
            )
        )
        db.flush()
        db.add(
            ActionAttempt(
                id=attempt_id,
                tenant_id=scenario.tenant_id,
                action_id=action_id,
                attempt_no=1,
                worker_id="sentinel-append-only-test",
                fencing_token=1,
                payload_hash=payload_hash,
                started_at=scenario.now,
                created_at=scenario.now,
            )
        )
        db.flush()
        db.add(
            ActionAttemptEvent(
                id=attempt_event_id,
                tenant_id=scenario.tenant_id,
                attempt_id=attempt_id,
                event_type="TRANSPORT_ERROR",
                error_class="SYNTHETIC_TEST",
                evidence_redacted={"reason_code": "SYNTHETIC_TEST"},
                created_at=scenario.now,
            )
        )
        db.add(
            ShipmentTimelineEvent(
                id=timeline_event_id,
                tenant_id=scenario.tenant_id,
                shipment_id=scenario.shipment_id,
                conversation_id=scenario.conversation_id,
                source="RELAYX",
                event_type="SYNTHETIC_APPEND_ONLY_TEST",
                detail_redacted={"reason_code": "SYNTHETIC_TEST"},
                occurred_at=scenario.now,
                created_at=scenario.now,
            )
        )

    with pytest.raises(DBAPIError):
        with Session(postgres_engine) as db, db.begin():
            set_tenant_context(db, scenario.tenant_id)
            event_row = db.get(ShipmentTimelineEvent, timeline_event_id)
            assert event_row is not None
            event_row.event_type = "TAMPERED"

    with pytest.raises(DBAPIError):
        with Session(postgres_engine) as db, db.begin():
            set_tenant_context(db, scenario.tenant_id)
            event_row = db.get(ShipmentTimelineEvent, timeline_event_id)
            assert event_row is not None
            db.delete(event_row)

    with pytest.raises(DBAPIError):
        with Session(postgres_engine) as db, db.begin():
            set_tenant_context(db, scenario.tenant_id)
            event_row = db.get(ActionAttemptEvent, attempt_event_id)
            assert event_row is not None
            event_row.error_class = "TAMPERED"

    with pytest.raises(DBAPIError):
        with Session(postgres_engine) as db, db.begin():
            set_tenant_context(db, scenario.tenant_id)
            event_row = db.get(ActionAttemptEvent, attempt_event_id)
            assert event_row is not None
            db.delete(event_row)

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        timeline = db.get(ShipmentTimelineEvent, timeline_event_id)
        attempt_event = db.get(ActionAttemptEvent, attempt_event_id)
        assert timeline is not None
        assert timeline.event_type == "SYNTHETIC_APPEND_ONLY_TEST"
        assert attempt_event is not None
        assert attempt_event.error_class == "SYNTHETIC_TEST"


def test_customer_turn_claim_reclaim_and_stale_fence_rejection(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_customer_scenario(postgres_engine)
    _submit_message(scenario, "Please help me reschedule this delivery.", now=scenario.now)
    persistence = scenario.runtime.chat_service._persistence
    barrier = Barrier(2)

    def claim(worker_id: str):
        barrier.wait(timeout=10)
        return persistence.claim_next_customer_turn(
            tenant_id=scenario.tenant_id,
            worker_id=worker_id,
            now=scenario.now,
            lease_seconds=5,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(claim, "turn-worker-a"), pool.submit(claim, "turn-worker-b")]
        claims = [future.result(timeout=30) for future in futures]

    winners = [item for item in claims if item is not None]
    assert len(winners) == 1
    original: CustomerTurnWorkClaim = winners[0]
    reclaim_time = scenario.now + timedelta(seconds=6)
    reclaimed = persistence.claim_next_customer_turn(
        tenant_id=scenario.tenant_id,
        worker_id="turn-worker-reclaimed",
        now=reclaim_time,
        lease_seconds=5,
    )
    assert reclaimed is not None
    assert reclaimed.fencing_token == original.fencing_token + 1
    assert reclaimed.worker_id == "turn-worker-reclaimed"

    class OfflineInterpreter:
        def interpret(self, **kwargs):
            raise RuntimeError("deterministic test interpreter is offline")

    def result_for(claimed: CustomerTurnWorkClaim):
        return process_customer_turn(
            CustomerTurnWorker._conversation_context(claimed),
            claimed.customer_text_redacted,
            interpreter=OfflineInterpreter(),
            language_hint=claimed.language_hint,
            sensitive_values=(),
            now=reclaim_time,
        )

    stale_result = result_for(original)
    result = result_for(reclaimed)
    with pytest.raises(CustomerChatRequestError) as stale:
        persistence.complete_customer_turn(
            claim=original,
            result=stale_result,
            now=reclaim_time,
        )
    assert stale.value.code == "CUSTOMER_TURN_CLAIM_STALE"

    completed = persistence.complete_customer_turn(
        claim=reclaimed,
        result=result,
        now=reclaim_time,
    )
    replay = persistence.complete_customer_turn(
        claim=reclaimed,
        result=result,
        now=reclaim_time + timedelta(seconds=1),
    )
    assert completed.replayed is False
    assert replay.replayed is True
    assert replay.source_message_id == completed.source_message_id


def test_proposal_confirmation_is_idempotent_and_rejects_changed_key(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_customer_scenario(
        postgres_engine,
        conversation_status="AWAITING_CONFIRMATION",
    )
    proposal_id = _insert_pending_proposal(
        postgres_engine,
        scenario,
        now=scenario.now,
    )
    idempotency_key = f"customer-confirmation-key-{uuid4()}"

    confirmation_request_id = f"confirm-{uuid4()}"
    confirmed = scenario.runtime.chat_service.confirm_proposal(
        context=scenario.context,
        proposal_id=proposal_id,
        idempotency_key=idempotency_key,
        request_id=confirmation_request_id,
        now=scenario.now,
    )
    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        proposal = db.get(CustomerProposal, proposal_id)
        assert proposal is not None
        assert proposal.confirmation_key_version == 1
        assert proposal.confirmation_request_id == confirmation_request_id
        original_action = db.get(Action, proposal.action_id)
        assert original_action is not None
        assert original_action.idempotency_key_version == 1
        assert original_action.payload_key_version == 1
        original_action_key = original_action.idempotency_key
        assert original_action_key.startswith("customer-proposal:v1:")

    rotated_runtime = build_customer_chat_runtime(
        postgres_engine,
        keys=deterministic_customer_chat_key_providers(
            message_keys={
                1: b"test-message-hmac-key-000000000000",
                2: b"test-message-hmac-key-v2-000000000000",
            },
            message_current_version=2,
        ),
    )
    replay_request_id = f"confirm-replay-{uuid4()}"
    replay = rotated_runtime.chat_service.confirm_proposal(
        context=scenario.context,
        proposal_id=proposal_id,
        idempotency_key=idempotency_key,
        request_id=replay_request_id,
        now=scenario.now + timedelta(seconds=1),
    )
    assert confirmed.status == "CONFIRMED"
    assert confirmed.replayed is False
    assert confirmed.request_id == confirmation_request_id
    assert replay.replayed is True
    assert replay.status == "CONFIRMED"
    assert replay.action_id == confirmed.action_id
    assert replay.request_id == confirmation_request_id
    assert replay.request_id != replay_request_id

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        proposal = db.get(CustomerProposal, proposal_id)
        assert proposal is not None
        replayed_action = db.get(Action, proposal.action_id)
        assert replayed_action is not None
        assert replayed_action.idempotency_key == original_action_key
        assert replayed_action.idempotency_key_version == 1
        assert replayed_action.payload_key_version == 1

    with Session(postgres_engine) as db:
        db.begin()
        set_tenant_context(db, scenario.tenant_id)
        proposal = db.get(CustomerProposal, proposal_id)
        assert proposal is not None
        action = db.get(Action, proposal.action_id)
        assert action is not None
        with pytest.raises(DBAPIError):
            with db.begin_nested():
                action.idempotency_key_version = 2
                action.payload_key_version = 2
                db.flush()
        db.rollback()

    with pytest.raises(CustomerChatRequestError) as conflict:
        scenario.runtime.chat_service.confirm_proposal(
            context=scenario.context,
            proposal_id=proposal_id,
            idempotency_key=f"changed-confirmation-key-{uuid4()}",
            request_id=f"confirm-conflict-{uuid4()}",
            now=scenario.now + timedelta(seconds=2),
        )
    assert conflict.value.code == "IDEMPOTENCY_CONFLICT"

    action_count = _count_for_tenant(
        postgres_engine,
        scenario.tenant_id,
        select(func.count())
        .select_from(Action)
        .where(
            Action.action_type == "REATTEMPT",
            Action.conversation_id == scenario.conversation_id,
        ),
    )
    assert action_count == 1


def test_new_customer_actions_persist_active_hmac_and_payload_versions(
    postgres_engine: Engine,
) -> None:
    proposal_scenario = _seed_customer_scenario(
        postgres_engine,
        conversation_status="AWAITING_CONFIRMATION",
    )
    proposal_id = _insert_pending_proposal(
        postgres_engine,
        proposal_scenario,
        now=proposal_scenario.now,
    )
    rotated_keys = deterministic_customer_chat_key_providers(
        opt_out_keys={
            1: b"test-optout-hmac-key-material-00000000",
            2: b"test-optout-hmac-key-material-v2-00000000",
        },
        opt_out_current_version=2,
        proposal_keys={
            1: b"test-proposal-hmac-key-material-000000",
            2: b"test-proposal-hmac-key-material-v2-000000",
        },
        proposal_current_version=2,
        payload_key_version=2,
    )
    rotated_runtime = build_customer_chat_runtime(postgres_engine, keys=rotated_keys)

    confirmation = rotated_runtime.chat_service.confirm_proposal(
        context=proposal_scenario.context,
        proposal_id=proposal_id,
        idempotency_key=f"proposal-key-v2-{uuid4()}",
        request_id=f"proposal-v2-{uuid4()}",
        now=proposal_scenario.now,
    )
    assert confirmation.status == "CONFIRMED"

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, proposal_scenario.tenant_id)
        proposal = db.get(CustomerProposal, proposal_id)
        assert proposal is not None
        action = db.get(Action, proposal.action_id)
        assert action is not None
        assert action.idempotency_key.startswith("customer-proposal:v2:")
        assert action.idempotency_key_version == 2
        assert action.payload_key_version == 2
        assert action.payload_key_ref == "test-only:key-reference:v2"
        assert action.payload_ciphertext == b"test-only-ciphertext-v2"

    stop_scenario = _seed_customer_scenario(postgres_engine)
    stop_runtime = build_customer_chat_runtime(postgres_engine, keys=rotated_keys)
    stop_runtime.chat_service.submit_message(
        context=stop_scenario.context,
        text="STOP",
        language_hint=None,
        idempotency_key=f"stop-key-v2-{uuid4()}",
        request_id=f"stop-v2-{uuid4()}",
        now=stop_scenario.now,
    )
    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, stop_scenario.tenant_id)
        stop_action = db.scalar(
            select(Action).where(
                Action.tenant_id == stop_scenario.tenant_id,
                Action.conversation_id == stop_scenario.conversation_id,
                Action.action_type == "OPT_OUT",
            )
        )
        assert stop_action is not None
        assert stop_action.idempotency_key.startswith("customer-opt-out:v2:")
        assert stop_action.idempotency_key_version == 2
        assert stop_action.payload_key_version == 2
        assert stop_action.payload_key_ref == "test-only:key-reference:v2"
        assert stop_action.payload_ciphertext == b"test-only-ciphertext-v2"


@pytest.mark.parametrize(
    "pre_stop_status",
    [ActionStatus.PENDING.value, ActionStatus.RETRY_SCHEDULED.value],
)
@pytest.mark.parametrize("suppression_already_present", [False, True])
def test_customer_stop_cancels_unclaimed_reattempt_before_dispatch(
    postgres_engine: Engine,
    pre_stop_status: str,
    suppression_already_present: bool,
) -> None:
    scenario = _seed_customer_scenario(
        postgres_engine,
        conversation_status="AWAITING_CONFIRMATION",
    )
    proposal_id = _insert_pending_proposal(
        postgres_engine,
        scenario,
        now=scenario.now,
    )
    confirmed = scenario.runtime.chat_service.confirm_proposal(
        context=scenario.context,
        proposal_id=proposal_id,
        idempotency_key=f"customer-stop-confirm-{uuid4()}",
        request_id=f"customer-stop-confirm-request-{uuid4()}",
        now=scenario.now,
    )
    assert confirmed.status == "CONFIRMED"

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        action = db.get(Action, confirmed.action_id)
        proposal = db.get(CustomerProposal, proposal_id)
        assert action is not None and action.status == ActionStatus.PENDING.value
        assert proposal is not None
        action.status = pre_stop_status
        if suppression_already_present:
            # Simulate an older STOP transaction that persisted suppression
            # but failed to cancel a previously confirmed Action.
            db.add(
                CustomerCommunicationSuppression(
                    id=uuid4(),
                    tenant_id=scenario.tenant_id,
                    customer_reference_id=scenario.customer_reference_id,
                    source_message_id=proposal.source_message_id,
                    reason_code="CUSTOMER_STOP",
                    channel="RELAYX_WEB_CHAT",
                    created_at=scenario.now,
                )
            )

    _submit_message(
        scenario,
        "STOP",
        now=scenario.now + timedelta(seconds=1),
    )

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        action = db.get(Action, confirmed.action_id)
        outbox = db.get(OutboxEvent, confirmed.outbox_id)
        assert action is not None
        assert action.status == ActionStatus.CANCELLED.value
        assert action.last_error_class == "CUSTOMER_STOP_SUPPRESSION"
        assert outbox is not None and outbox.status == "PENDING"
        audit_rows = list(
            db.scalars(
                select(AuditEvent).where(
                    AuditEvent.tenant_id == scenario.tenant_id,
                    AuditEvent.entity_type == "ACTION",
                    AuditEvent.entity_id == confirmed.action_id,
                    AuditEvent.event_type == "ACTION_CANCELLED_BY_CUSTOMER_STOP",
                )
            ).all()
        )
        assert len(audit_rows) == 1
        assert audit_rows[0].before_redacted == {"status": pre_stop_status}
        assert audit_rows[0].after_redacted == {"status": ActionStatus.CANCELLED.value}

    executor_calls: list[UUID] = []

    def unexpected_executor(lease):
        executor_calls.append(lease.action_id)
        raise AssertionError("customer STOP must prevent executor entry")

    controls = WriteControlSnapshot(
        global_enabled=True,
        dry_run=False,
        tenant_enabled=True,
        allowed_action_types=frozenset({ActionType.REATTEMPT}),
    )
    dispatched = dispatch_next_action(
        lambda: Session(postgres_engine, expire_on_commit=False),
        scenario.tenant_id,
        worker_id="customer-stop-cancelled-action-test",
        controls=controls,
        executor=unexpected_executor,
        global_writes_enabled=True,
        dry_run=False,
        outbox_id=confirmed.outbox_id,
        now=scenario.now + timedelta(seconds=2),
    )
    assert dispatched.status == DispatchClaimStatus.ACTION_NOT_READY.value
    assert executor_calls == []

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        action = db.get(Action, confirmed.action_id)
        outbox = db.get(OutboxEvent, confirmed.outbox_id)
        assert action is not None and action.status == ActionStatus.CANCELLED.value
        assert outbox is not None and outbox.status == "CANCELLED"
        assert (
            db.scalar(
                select(func.count())
                .select_from(ActionAttempt)
                .where(
                    ActionAttempt.tenant_id == scenario.tenant_id,
                    ActionAttempt.action_id == confirmed.action_id,
                )
            )
            == 0
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(ActionDispatchPermit)
                .where(
                    ActionDispatchPermit.tenant_id == scenario.tenant_id,
                    ActionDispatchPermit.action_id == confirmed.action_id,
                )
            )
            == 0
        )


def test_customer_stop_does_not_recall_previously_permitted_reattempt(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_customer_scenario(
        postgres_engine,
        conversation_status="AWAITING_CONFIRMATION",
    )
    proposal_id = _insert_pending_proposal(
        postgres_engine,
        scenario,
        now=scenario.now,
    )
    confirmed = scenario.runtime.chat_service.confirm_proposal(
        context=scenario.context,
        proposal_id=proposal_id,
        idempotency_key=f"customer-stop-inflight-confirm-{uuid4()}",
        request_id=f"customer-stop-inflight-request-{uuid4()}",
        now=scenario.now,
    )
    controls = WriteControlSnapshot(
        global_enabled=True,
        dry_run=False,
        tenant_enabled=True,
        allowed_action_types=frozenset({ActionType.REATTEMPT}),
    )
    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        claim = claim_next_action(
            db,
            scenario.tenant_id,
            worker_id="customer-stop-already-permitted-test",
            controls=controls,
            global_writes_enabled=True,
            dry_run=False,
            outbox_id=confirmed.outbox_id,
            now=scenario.now + timedelta(seconds=1),
        )
        assert claim.lease is not None
        action_id = claim.lease.action_id

    _submit_message(
        scenario,
        "STOP",
        now=scenario.now + timedelta(seconds=2),
    )

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        action = db.get(Action, action_id)
        outbox = db.get(OutboxEvent, confirmed.outbox_id)
        assert action is not None and action.status == ActionStatus.DISPATCHING.value
        assert outbox is not None and outbox.status == "LEASED"
        assert (
            db.scalar(
                select(func.count())
                .select_from(ActionAttempt)
                .where(
                    ActionAttempt.tenant_id == scenario.tenant_id,
                    ActionAttempt.action_id == action_id,
                )
            )
            == 1
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(ActionDispatchPermit)
                .where(
                    ActionDispatchPermit.tenant_id == scenario.tenant_id,
                    ActionDispatchPermit.action_id == action_id,
                )
            )
            == 1
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(
                    AuditEvent.tenant_id == scenario.tenant_id,
                    AuditEvent.entity_id == action_id,
                    AuditEvent.event_type == "ACTION_CANCELLED_BY_CUSTOMER_STOP",
                )
            )
            == 0
        )


@pytest.mark.parametrize(
    "pre_claim_status",
    [ActionStatus.PENDING.value, ActionStatus.RETRY_SCHEDULED.value],
)
def test_claim_next_action_cancels_reattempt_with_preexisting_customer_suppression(
    postgres_engine: Engine,
    pre_claim_status: str,
) -> None:
    scenario = _seed_customer_scenario(
        postgres_engine,
        conversation_status="AWAITING_CONFIRMATION",
    )
    proposal_id = _insert_pending_proposal(
        postgres_engine,
        scenario,
        now=scenario.now,
    )
    confirmed = scenario.runtime.chat_service.confirm_proposal(
        context=scenario.context,
        proposal_id=proposal_id,
        idempotency_key=f"claim-suppression-confirm-{uuid4()}",
        request_id=f"claim-suppression-request-{uuid4()}",
        now=scenario.now,
    )
    assert confirmed.status == "CONFIRMED"

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        proposal = db.get(CustomerProposal, proposal_id)
        action = db.get(Action, confirmed.action_id)
        assert proposal is not None and action is not None
        action.status = pre_claim_status
        # Legacy/partial state: permanent suppression exists but the Action
        # was not cancelled. Do not call STOP here; the dispatcher must fail closed.
        db.add(
            CustomerCommunicationSuppression(
                id=uuid4(),
                tenant_id=scenario.tenant_id,
                customer_reference_id=scenario.customer_reference_id,
                source_message_id=proposal.source_message_id,
                reason_code="CUSTOMER_STOP",
                channel="RELAYX_WEB_CHAT",
                created_at=scenario.now + timedelta(seconds=1),
            )
        )

    controls = WriteControlSnapshot(
        global_enabled=True,
        dry_run=False,
        tenant_enabled=True,
        allowed_action_types=frozenset({ActionType.REATTEMPT}),
    )
    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        claim = claim_next_action(
            db,
            scenario.tenant_id,
            worker_id="customer-stop-claim-guard-test",
            controls=controls,
            global_writes_enabled=True,
            dry_run=False,
            outbox_id=confirmed.outbox_id,
            now=scenario.now + timedelta(seconds=2),
        )
        assert claim.status is DispatchClaimStatus.ACTION_NOT_READY
        assert claim.lease is None
        action = db.get(Action, confirmed.action_id)
        outbox = db.get(OutboxEvent, confirmed.outbox_id)
        assert action is not None and action.status == ActionStatus.CANCELLED.value
        assert action.last_error_class == "CUSTOMER_STOP_SUPPRESSION"
        assert outbox is not None and outbox.status == "CANCELLED"
        audit = db.scalar(
            select(AuditEvent).where(
                AuditEvent.tenant_id == scenario.tenant_id,
                AuditEvent.entity_type == "ACTION",
                AuditEvent.entity_id == confirmed.action_id,
                AuditEvent.event_type == "ACTION_CANCELLED_BY_CUSTOMER_STOP",
            )
        )
        assert audit is not None
        assert audit.before_redacted == {"status": pre_claim_status}
        assert audit.after_redacted == {
            "status": ActionStatus.CANCELLED.value,
            "reason_code": "CUSTOMER_STOP_SUPPRESSION",
        }
        assert (
            db.scalar(
                select(func.count())
                .select_from(ActionAttempt)
                .where(
                    ActionAttempt.tenant_id == scenario.tenant_id,
                    ActionAttempt.action_id == confirmed.action_id,
                )
            )
            == 0
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(ActionDispatchPermit)
                .where(
                    ActionDispatchPermit.tenant_id == scenario.tenant_id,
                    ActionDispatchPermit.action_id == confirmed.action_id,
                )
            )
            == 0
        )

    executor_calls: list[UUID] = []

    def unexpected_executor(lease):
        executor_calls.append(lease.action_id)
        raise AssertionError("pre-existing customer suppression must block executor entry")

    dispatch_result = dispatch_next_action(
        lambda: Session(postgres_engine, expire_on_commit=False),
        scenario.tenant_id,
        worker_id="customer-stop-claim-worker-test",
        controls=controls,
        executor=unexpected_executor,
        global_writes_enabled=True,
        dry_run=False,
        outbox_id=confirmed.outbox_id,
        now=scenario.now + timedelta(seconds=3),
    )
    assert dispatch_result.status == DispatchClaimStatus.EMPTY.value
    assert executor_calls == []


def test_concurrent_duplicate_proposal_confirmation_replays_one_durable_action(
    postgres_engine: Engine,
) -> None:
    """Concurrent same-key/same-request confirmation commits one logical Action."""
    scenario = _seed_customer_scenario(
        postgres_engine,
        conversation_status="AWAITING_CONFIRMATION",
    )
    proposal_id = _insert_pending_proposal(
        postgres_engine,
        scenario,
        now=scenario.now,
    )
    idempotency_key = f"customer-confirm-duplicate-key-{uuid4()}"
    request_id = f"customer-confirm-duplicate-request-{uuid4()}"
    barrier = Barrier(2)

    def confirm():
        barrier.wait(timeout=10)
        return scenario.runtime.chat_service.confirm_proposal(
            context=scenario.context,
            proposal_id=proposal_id,
            idempotency_key=idempotency_key,
            request_id=request_id,
            now=scenario.now,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(confirm)
        second = pool.submit(confirm)
        responses = [first.result(timeout=30), second.result(timeout=30)]

    assert all(response.status == "CONFIRMED" for response in responses)
    assert {response.replayed for response in responses} == {False, True}
    assert len({response.proposal_id for response in responses}) == 1
    assert len({response.action_id for response in responses}) == 1
    assert len({response.outbox_id for response in responses}) == 1
    assert {response.request_id for response in responses} == {request_id}

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        proposal = db.get(CustomerProposal, proposal_id)
        actions = list(
            db.scalars(
                select(Action).where(
                    Action.tenant_id == scenario.tenant_id,
                    Action.conversation_id == scenario.conversation_id,
                    Action.action_type == ActionType.REATTEMPT.value,
                )
            ).all()
        )
        outboxes = list(
            db.scalars(
                select(OutboxEvent).where(
                    OutboxEvent.tenant_id == scenario.tenant_id,
                    OutboxEvent.action_id == responses[0].action_id,
                    OutboxEvent.event_type == "TMS_ACTION_DISPATCH",
                )
            ).all()
        )
        timeline_events = list(
            db.scalars(
                select(ShipmentTimelineEvent).where(
                    ShipmentTimelineEvent.tenant_id == scenario.tenant_id,
                    ShipmentTimelineEvent.conversation_id == scenario.conversation_id,
                    ShipmentTimelineEvent.event_type == "CUSTOMER_PROPOSAL_CONFIRMED",
                )
            ).all()
        )
        assert proposal is not None and proposal.status == "CONFIRMED"
        assert proposal.confirmation_request_id == request_id
        assert len(actions) == 1 and actions[0].id == responses[0].action_id
        assert len(outboxes) == 1 and outboxes[0].id == responses[0].outbox_id
        assert len(timeline_events) == 1



def test_stop_and_proposal_confirmation_race_is_customer_reference_serialized(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_customer_scenario(
        postgres_engine,
        conversation_status="AWAITING_CONFIRMATION",
    )
    proposal_id = _insert_pending_proposal(
        postgres_engine,
        scenario,
        now=scenario.now,
    )
    barrier = Barrier(2)
    confirmation_key = f"customer-confirm-race-key-{uuid4()}"

    def confirm():
        barrier.wait(timeout=10)
        try:
            response = scenario.runtime.chat_service.confirm_proposal(
                context=scenario.context,
                proposal_id=proposal_id,
                idempotency_key=confirmation_key,
                request_id=f"confirm-race-{uuid4()}",
                now=scenario.now,
            )
            return ("ok", response.status)
        except CustomerChatRequestError as exc:
            return ("error", exc.code)

    def stop():
        barrier.wait(timeout=10)
        response = _submit_message(scenario, "STOP", now=scenario.now)
        return ("ok", response.status)

    with ThreadPoolExecutor(max_workers=2) as pool:
        confirm_future = pool.submit(confirm)
        stop_future = pool.submit(stop)
        confirm_result = confirm_future.result(timeout=30)
        stop_result = stop_future.result(timeout=30)

    assert stop_result == ("ok", "QUEUED")
    assert confirm_result in {
        ("ok", "CONFIRMED"),
        ("error", "CUSTOMER_COMMUNICATION_SUPPRESSED"),
    }
    suppression_count = _count_for_tenant(
        postgres_engine,
        scenario.tenant_id,
        select(func.count())
        .select_from(CustomerCommunicationSuppression)
        .where(
            CustomerCommunicationSuppression.customer_reference_id == scenario.customer_reference_id
        ),
    )
    assert suppression_count == 1

    reattempt_count = _count_for_tenant(
        postgres_engine,
        scenario.tenant_id,
        select(func.count())
        .select_from(Action)
        .where(
            Action.action_type == ActionType.REATTEMPT.value,
            Action.conversation_id == scenario.conversation_id,
        ),
    )
    action_outbox_count = _count_for_tenant(
        postgres_engine,
        scenario.tenant_id,
        select(func.count())
        .select_from(OutboxEvent)
        .join(
            Action,
            (Action.tenant_id == OutboxEvent.tenant_id) & (Action.id == OutboxEvent.action_id),
        )
        .where(
            Action.tenant_id == scenario.tenant_id,
            Action.action_type == ActionType.REATTEMPT.value,
            Action.conversation_id == scenario.conversation_id,
            OutboxEvent.event_type == "TMS_ACTION_DISPATCH",
        ),
    )

    if confirm_result == ("error", "CUSTOMER_COMMUNICATION_SUPPRESSED"):
        # STOP acquired the CustomerReference lock first; confirmation cannot
        # create any durable Action, Outbox, Attempt or Permit.
        assert reattempt_count == 0
        assert action_outbox_count == 0
        assert (
            _count_for_tenant(
                postgres_engine,
                scenario.tenant_id,
                select(func.count())
                .select_from(ActionAttempt)
                .join(
                    Action,
                    (Action.tenant_id == ActionAttempt.tenant_id)
                    & (Action.id == ActionAttempt.action_id),
                )
                .where(
                    Action.tenant_id == scenario.tenant_id,
                    Action.action_type == ActionType.REATTEMPT.value,
                    Action.conversation_id == scenario.conversation_id,
                ),
            )
            == 0
        )
        assert (
            _count_for_tenant(
                postgres_engine,
                scenario.tenant_id,
                select(func.count())
                .select_from(ActionDispatchPermit)
                .join(
                    Action,
                    (Action.tenant_id == ActionDispatchPermit.tenant_id)
                    & (Action.id == ActionDispatchPermit.action_id),
                )
                .where(
                    Action.tenant_id == scenario.tenant_id,
                    Action.action_type == ActionType.REATTEMPT.value,
                    Action.conversation_id == scenario.conversation_id,
                ),
            )
            == 0
        )
        return

    # Confirmation committed first; STOP must have cancelled the one Action.
    assert confirm_result == ("ok", "CONFIRMED")
    assert reattempt_count == 1
    assert action_outbox_count == 1
    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        action = db.scalar(
            select(Action).where(
                Action.tenant_id == scenario.tenant_id,
                Action.action_type == ActionType.REATTEMPT.value,
                Action.conversation_id == scenario.conversation_id,
            )
        )
        assert action is not None and action.status == ActionStatus.CANCELLED.value
        outbox = db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.tenant_id == scenario.tenant_id,
                OutboxEvent.action_id == action.id,
                OutboxEvent.event_type == "TMS_ACTION_DISPATCH",
            )
        )
        assert outbox is not None and outbox.status == "PENDING"
        action_id, outbox_id = action.id, outbox.id

    executor_calls: list[UUID] = []

    def unexpected_executor(lease):
        executor_calls.append(lease.action_id)
        raise AssertionError("STOP-cancelled Action must not enter the executor")

    controls = WriteControlSnapshot(
        global_enabled=True,
        dry_run=False,
        tenant_enabled=True,
        allowed_action_types=frozenset({ActionType.REATTEMPT}),
    )
    dispatch_result = dispatch_next_action(
        lambda: Session(postgres_engine, expire_on_commit=False),
        scenario.tenant_id,
        worker_id="customer-stop-confirm-race-test",
        controls=controls,
        executor=unexpected_executor,
        global_writes_enabled=True,
        dry_run=False,
        outbox_id=outbox_id,
        now=scenario.now + timedelta(seconds=2),
    )
    assert dispatch_result.status == DispatchClaimStatus.ACTION_NOT_READY.value
    assert executor_calls == []

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        action = db.get(Action, action_id)
        outbox = db.get(OutboxEvent, outbox_id)
        assert action is not None and action.status == ActionStatus.CANCELLED.value
        assert outbox is not None and outbox.status == "CANCELLED"
        assert (
            db.scalar(
                select(func.count())
                .select_from(ActionAttempt)
                .where(
                    ActionAttempt.tenant_id == scenario.tenant_id,
                    ActionAttempt.action_id == action_id,
                )
            )
            == 0
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(ActionDispatchPermit)
                .where(
                    ActionDispatchPermit.tenant_id == scenario.tenant_id,
                    ActionDispatchPermit.action_id == action_id,
                )
            )
            == 0
        )


def test_customer_chat_tables_fail_closed_without_tenant_context(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_customer_scenario(postgres_engine)
    _submit_message(
        scenario,
        "A synthetic customer message for the RLS check.",
        now=scenario.now,
    )

    with Session(postgres_engine) as db, db.begin():
        assert db.scalar(select(func.count()).select_from(CustomerReference)) == 0
        assert db.scalar(select(func.count()).select_from(CustomerAccessGrant)) == 0
        assert db.scalar(select(func.count()).select_from(CustomerSession)) == 0
        assert db.scalar(select(func.count()).select_from(CustomerMessageIdempotency)) == 0


def test_customer_chat_sessions_grants_and_suppression_are_cross_tenant_isolated(
    postgres_engine: Engine,
) -> None:
    tenant_a = _seed_customer_scenario(postgres_engine)
    tenant_b = _seed_customer_scenario(postgres_engine)
    _submit_message(tenant_b, "STOP", now=tenant_b.now)

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, tenant_a.tenant_id)
        assert (
            db.scalar(
                select(CustomerReference.id).where(
                    CustomerReference.id == tenant_b.customer_reference_id
                )
            )
            is None
        )
        assert (
            db.scalar(
                select(CustomerSession.id).where(CustomerSession.id == tenant_b.context.session_id)
            )
            is None
        )
        assert (
            db.scalar(
                select(CustomerAccessGrant.id).where(
                    CustomerAccessGrant.conversation_id == tenant_b.conversation_id
                )
            )
            is None
        )
        assert (
            db.scalar(
                select(CustomerCommunicationSuppression.id).where(
                    CustomerCommunicationSuppression.customer_reference_id
                    == tenant_b.customer_reference_id
                )
            )
            is None
        )


def test_customer_message_idempotency_replays_acceptance_and_rejects_changed_payload(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_customer_scenario(postgres_engine)
    idempotency_key = f"customer-message-idempotency-{uuid4()}"

    def send(text_value: str, request_id: str):
        return scenario.runtime.chat_service.submit_message(
            context=scenario.context,
            text=text_value,
            language_hint=None,
            idempotency_key=idempotency_key,
            request_id=request_id,
            now=scenario.now,
        )

    first_request_id = f"first-{uuid4()}"
    first = send("Please help me reschedule this delivery.", first_request_id)
    replay = send("Please help me reschedule this delivery.", f"replay-{uuid4()}")
    assert replay.message_id == first.message_id
    assert replay.request_id == first_request_id

    with pytest.raises(CustomerChatRequestError) as conflict:
        send("Change the original message payload.", f"conflict-{uuid4()}")
    assert conflict.value.code == "IDEMPOTENCY_CONFLICT"

    inbound_count = _count_for_tenant(
        postgres_engine,
        scenario.tenant_id,
        select(func.count())
        .select_from(Message)
        .where(
            Message.conversation_id == scenario.conversation_id,
            Message.direction == "INBOUND",
        ),
    )
    accepted_outbox_count = _count_for_tenant(
        postgres_engine,
        scenario.tenant_id,
        select(func.count())
        .select_from(OutboxEvent)
        .where(
            OutboxEvent.event_type == "CUSTOMER_CHAT_MESSAGE_ACCEPTED",
            OutboxEvent.message_id == first.message_id,
        ),
    )
    idempotency_count = _count_for_tenant(
        postgres_engine,
        scenario.tenant_id,
        select(func.count())
        .select_from(CustomerMessageIdempotency)
        .where(CustomerMessageIdempotency.customer_reference_id == scenario.customer_reference_id),
    )
    assert inbound_count == 1
    assert accepted_outbox_count == 1
    assert idempotency_count == 1


def test_customer_message_idempotency_replays_after_hmac_key_rotation(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_customer_scenario(postgres_engine)
    idempotency_key = f"customer-message-rotation-{uuid4()}"
    original_request_id = f"before-rotation-{uuid4()}"
    first = scenario.runtime.chat_service.submit_message(
        context=scenario.context,
        text="Please help me reschedule this delivery.",
        language_hint=None,
        idempotency_key=idempotency_key,
        request_id=original_request_id,
        now=scenario.now,
    )

    rotated_runtime = build_customer_chat_runtime(
        postgres_engine,
        keys=deterministic_customer_chat_key_providers(
            message_keys={
                1: b"test-message-hmac-key-000000000000",
                2: b"test-message-hmac-key-v2-000000000000",
            },
            message_current_version=2,
        ),
    )
    replay = rotated_runtime.chat_service.submit_message(
        context=scenario.context,
        text="Please help me reschedule this delivery.",
        language_hint=None,
        idempotency_key=idempotency_key,
        request_id=f"after-rotation-{uuid4()}",
        now=scenario.now + timedelta(seconds=1),
    )

    assert replay.message_id == first.message_id
    assert replay.request_id == original_request_id
    stored_version = _count_for_tenant(
        postgres_engine,
        scenario.tenant_id,
        select(func.count())
        .select_from(CustomerMessageIdempotency)
        .where(
            CustomerMessageIdempotency.customer_reference_id == scenario.customer_reference_id,
            CustomerMessageIdempotency.key_version == 1,
        ),
    )
    assert stored_version == 1


def test_customer_action_insert_requires_matching_hmac_and_payload_key_versions(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_customer_scenario(postgres_engine)
    invalid_action = Action(
        id=uuid4(),
        tenant_id=scenario.tenant_id,
        shipment_id=scenario.shipment_id,
        conversation_id=scenario.conversation_id,
        action_type="REATTEMPT",
        idempotency_key=f"customer-proposal:v1:{uuid4().hex}",
        idempotency_key_version=2,
        payload_hash=b"h" * 64,
        payload_ciphertext=b"test-only-ciphertext",
        payload_key_ref="test-only:key-reference:v1",
        payload_key_version=1,
        authorization_evidence_redacted={"explicit_confirmation": True},
        authorized_by="CUSTOMER_EXPLICIT_CONFIRMATION",
        authorized_at=scenario.now,
        policy_version="customer-chat-reattempt-v1",
        status="PENDING",
        confirmed_at=scenario.now,
    )

    with Session(postgres_engine) as db:
        db.begin()
        set_tenant_context(db, scenario.tenant_id)
        db.add(invalid_action)
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()

    valid_action_id = uuid4()
    valid_action = Action(
        id=valid_action_id,
        tenant_id=scenario.tenant_id,
        shipment_id=scenario.shipment_id,
        conversation_id=scenario.conversation_id,
        action_type="REATTEMPT",
        idempotency_key=f"customer-proposal:v1:{uuid4().hex}",
        idempotency_key_version=1,
        payload_hash=b"v" * 64,
        payload_ciphertext=b"test-only-ciphertext",
        payload_key_ref="test-only:key-reference:v1",
        payload_key_version=1,
        authorization_evidence_redacted={"explicit_confirmation": True},
        authorized_by="CUSTOMER_EXPLICIT_CONFIRMATION",
        authorized_at=scenario.now,
        policy_version="customer-chat-reattempt-v1",
        status="PENDING",
        confirmed_at=scenario.now,
    )
    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        db.add(valid_action)

    with Session(postgres_engine) as db:
        db.begin()
        set_tenant_context(db, scenario.tenant_id)
        stored_action = db.get(Action, valid_action_id)
        assert stored_action is not None
        stored_action.payload_key_version = 2
        with pytest.raises(DBAPIError):
            db.flush()
        db.rollback()


def test_render_ack_is_linked_to_message_and_replays_across_hmac_rotation(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_customer_scenario(postgres_engine)
    message_id = uuid4()
    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        message = Message(
            id=message_id,
            tenant_id=scenario.tenant_id,
            conversation_id=scenario.conversation_id,
            direction="OUTBOUND",
            channel="RELAYX_WEB_CHAT",
            body_redacted="Your delivery update is ready.",
            pii_scrubbed=True,
            display_state="QUEUED",
            created_at=scenario.now,
        )
        db.add(message)
        db.flush()
        db.add(
            OutboxEvent(
                id=uuid4(),
                tenant_id=scenario.tenant_id,
                message_id=message_id,
                event_type="CUSTOMER_CHAT_OUTBOUND_READY",
                dedupe_key=f"customer-chat-outbound:{message_id}",
                payload_reference={},
                status="PUBLISHED",
                available_at=scenario.now,
                published_at=scenario.now,
            )
        )
        db.flush()
        message.display_state = "AVAILABLE"
        message.available_at = scenario.now

    idempotency_key = f"render-ack-rotation-{uuid4()}"
    original_request_id = f"render-ack-before-rotation-{uuid4()}"
    first = scenario.runtime.chat_service.acknowledge_rendered_message(
        context=scenario.context,
        message_id=message_id,
        idempotency_key=idempotency_key,
        request_id=original_request_id,
        now=scenario.now + timedelta(seconds=1),
    )
    rotated_runtime = build_customer_chat_runtime(
        postgres_engine,
        keys=deterministic_customer_chat_key_providers(
            message_keys={
                1: b"test-message-hmac-key-000000000000",
                2: b"test-message-hmac-key-v2-000000000000",
            },
            message_current_version=2,
        ),
    )
    replay = rotated_runtime.chat_service.acknowledge_rendered_message(
        context=scenario.context,
        message_id=message_id,
        idempotency_key=idempotency_key,
        request_id=f"render-ack-after-rotation-{uuid4()}",
        now=scenario.now + timedelta(seconds=2),
    )

    assert first.status == "DISPLAYED"
    assert replay.status == "DISPLAYED"
    assert replay.request_id == original_request_id
    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        ack = db.scalar(
            select(CustomerRenderAckIdempotency).where(
                CustomerRenderAckIdempotency.message_id == message_id
            )
        )
        stored_message = db.get(Message, message_id)
        timeline_event = db.scalar(
            select(ShipmentTimelineEvent).where(
                ShipmentTimelineEvent.tenant_id == scenario.tenant_id,
                ShipmentTimelineEvent.conversation_id == scenario.conversation_id,
                ShipmentTimelineEvent.event_type == "CUSTOMER_MESSAGE_DISPLAYED",
            )
        )
        assert ack is not None
        assert ack.key_version == 1
        assert ack.message_id == message_id
        assert stored_message is not None
        assert stored_message.display_state == "DISPLAYED"
        assert timeline_event is not None
        assert timeline_event.detail_redacted["message_id"] == str(message_id)

    with pytest.raises(CustomerChatRequestError) as conflict:
        rotated_runtime.chat_service.acknowledge_rendered_message(
            context=scenario.context,
            message_id=uuid4(),
            idempotency_key=idempotency_key,
            request_id=f"render-ack-wrong-message-{uuid4()}",
            now=scenario.now + timedelta(seconds=3),
        )
    assert conflict.value.code == "IDEMPOTENCY_KEY_CONFLICT"


def test_stop_cancels_pending_proposal_and_queued_message_and_rejects_post_stop_takeover(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_customer_scenario(postgres_engine)
    source_message_id = uuid4()
    proposal_id = uuid4()
    outbound_message_id = uuid4()
    outbound_outbox_id = uuid4()
    expires_at = scenario.now + timedelta(minutes=30)

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        conversation = db.get(Conversation, scenario.conversation_id)
        assert conversation is not None
        conversation.status = ConversationStatus.HUMAN_ACTIVE.value
        conversation.human_owner_id = "op-takeover-1"
        db.add(
            Message(
                id=source_message_id,
                tenant_id=scenario.tenant_id,
                conversation_id=scenario.conversation_id,
                direction="INBOUND",
                channel="RELAYX_WEB_CHAT",
                body_redacted="Please deliver tomorrow morning.",
                pii_scrubbed=True,
                display_state="NOT_APPLICABLE",
                created_at=scenario.now,
            )
        )
        db.flush()
        db.add(
            Message(
                id=outbound_message_id,
                tenant_id=scenario.tenant_id,
                conversation_id=scenario.conversation_id,
                direction="OUTBOUND",
                channel="RELAYX_WEB_CHAT",
                body_redacted="Your delivery update is ready.",
                pii_scrubbed=True,
                display_state="QUEUED",
                created_at=scenario.now,
            )
        )
        db.flush()
        db.add(
            OutboxEvent(
                id=outbound_outbox_id,
                tenant_id=scenario.tenant_id,
                action_id=None,
                message_id=outbound_message_id,
                event_type="CUSTOMER_CHAT_OUTBOUND_READY",
                dedupe_key=f"customer-chat-outbound:{outbound_message_id}",
                payload_reference={"message_id": str(outbound_message_id)},
                status="PENDING",
                attempts=0,
                available_at=scenario.now,
                fencing_token=0,
            )
        )
        db.flush()
        db.add(
            CustomerProposal(
                id=proposal_id,
                tenant_id=scenario.tenant_id,
                customer_reference_id=scenario.customer_reference_id,
                conversation_id=scenario.conversation_id,
                shipment_id=scenario.shipment_id,
                source_message_id=source_message_id,
                action_type="REATTEMPT",
                status="PENDING",
                payload_redacted={"date": "2026-12-26", "slot": "morning"},
                expires_at=expires_at,
                created_at=scenario.now,
            )
        )

    before = scenario.runtime.persistence.get_customer_conversation(
        context=scenario.context,
        request_id=f"req-before-stop-{uuid4()}",
    )
    assert before.conversation.pending_proposal is not None
    assert before.conversation.pending_proposal.proposal_id == proposal_id
    assert before.conversation.pending_proposal.status == "PENDING"

    _submit_message(
        scenario,
        "STOP",
        now=scenario.now + timedelta(seconds=1),
    )

    after = scenario.runtime.persistence.get_customer_conversation(
        context=scenario.context,
        request_id=f"req-after-stop-{uuid4()}",
    )
    assert after.conversation.opted_out is True
    assert after.conversation.pending_proposal is None

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        stored_proposal = db.get(CustomerProposal, proposal_id)
        suppression = db.scalar(
            select(CustomerCommunicationSuppression).where(
                CustomerCommunicationSuppression.tenant_id == scenario.tenant_id,
                CustomerCommunicationSuppression.customer_reference_id
                == scenario.customer_reference_id,
            )
        )
        assert stored_proposal is not None
        outbound_message = db.get(Message, outbound_message_id)
        outbound_outbox = db.get(OutboxEvent, outbound_outbox_id)
        assert stored_proposal.status == "CANCELLED"
        assert suppression is not None
        assert suppression.source_message_id is not None
        assert outbound_message is not None
        assert outbound_message.display_state == "SUPPRESSED"
        assert outbound_outbox is not None
        assert outbound_outbox.status == "CANCELLED"

    principal = OperatorPrincipal(
        tenant_id=scenario.tenant_id,
        subject="operator-after-stop",
        permissions=frozenset({OperatorPermission.CONVERSATION_TAKEOVER}),
        expires_at=scenario.now + timedelta(hours=1),
        issuer="https://identity.example.test",
    )
    with pytest.raises(HumanClaimConflict):
        with Session(postgres_engine) as db, db.begin():
            set_tenant_context(db, scenario.tenant_id)
            takeover_conversation(
                db,
                principal,
                scenario.conversation_id,
                HumanTakeoverReason.CUSTOMER_REQUEST,
            )

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        suppression = db.scalar(
            select(CustomerCommunicationSuppression).where(
                CustomerCommunicationSuppression.tenant_id == scenario.tenant_id,
                CustomerCommunicationSuppression.customer_reference_id
                == scenario.customer_reference_id,
            )
        )
        conversation = db.get(Conversation, scenario.conversation_id)
        assert suppression is not None
        assert conversation is not None
        assert conversation.status == ConversationStatus.OPTED_OUT.value


def test_get_conversation_does_not_lazily_expire_pending_proposal(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_customer_scenario(postgres_engine)
    source_message_id = uuid4()
    proposal_id = uuid4()
    expired_at = scenario.now - timedelta(minutes=5)

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        db.add(
            Message(
                id=source_message_id,
                tenant_id=scenario.tenant_id,
                conversation_id=scenario.conversation_id,
                direction="INBOUND",
                channel="RELAYX_WEB_CHAT",
                body_redacted="Please deliver tomorrow afternoon.",
                pii_scrubbed=True,
                display_state="NOT_APPLICABLE",
                created_at=scenario.now - timedelta(minutes=20),
            )
        )
        db.flush()
        db.add(
            CustomerProposal(
                id=proposal_id,
                tenant_id=scenario.tenant_id,
                customer_reference_id=scenario.customer_reference_id,
                conversation_id=scenario.conversation_id,
                shipment_id=scenario.shipment_id,
                source_message_id=source_message_id,
                action_type="REATTEMPT",
                status="PENDING",
                payload_redacted={"date": "2026-12-26", "slot": "afternoon"},
                expires_at=expired_at,
                created_at=scenario.now - timedelta(minutes=19),
            )
        )

    view = scenario.runtime.persistence.get_customer_conversation(
        context=scenario.context,
        request_id=f"req-expired-proposal-{uuid4()}",
    )
    assert view.conversation.pending_proposal is None

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        stored_proposal = db.get(CustomerProposal, proposal_id)
        assert stored_proposal is not None
        assert stored_proposal.status == "PENDING"


def test_pending_proposal_projection_is_scope_bound_and_read_only(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_customer_scenario(postgres_engine)
    foreign_tenant = _seed_customer_scenario(postgres_engine)
    matching_message_id = uuid4()
    matching_proposal_id = uuid4()
    foreign_conversation_id = uuid4()
    foreign_ndr_id = uuid4()
    foreign_conversation_message_id = uuid4()
    foreign_conversation_proposal_id = uuid4()
    foreign_tenant_message_id = uuid4()
    foreign_tenant_proposal_id = uuid4()
    expires_at = scenario.now + timedelta(minutes=30)

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        db.add(
            Message(
                id=matching_message_id,
                tenant_id=scenario.tenant_id,
                conversation_id=scenario.conversation_id,
                direction="INBOUND",
                channel="RELAYX_WEB_CHAT",
                body_redacted="Please deliver tomorrow morning.",
                pii_scrubbed=True,
                display_state="NOT_APPLICABLE",
                created_at=scenario.now,
            )
        )
        db.flush()
        db.add(
            NdrEvent(
                id=foreign_ndr_id,
                tenant_id=scenario.tenant_id,
                shipment_id=scenario.shipment_id,
                dedupe_fingerprint=uuid4().bytes * 4,
                reason_code="CUSTOMER_UNAVAILABLE",
                attempt_no=2,
                attempted_at=scenario.now,
                occurred_at=scenario.now,
                source="POLL",
                payload_hash=uuid4().bytes * 4,
            )
        )
        db.flush()
        db.add(
            Conversation(
                id=foreign_conversation_id,
                tenant_id=scenario.tenant_id,
                shipment_id=scenario.shipment_id,
                ndr_event_id=foreign_ndr_id,
                status=ConversationStatus.ACTIVE.value,
                language="en",
                script="LATIN",
                reminder_count=0,
                started_at=scenario.now,
            )
        )
        db.flush()
        db.add(
            Message(
                id=foreign_conversation_message_id,
                tenant_id=scenario.tenant_id,
                conversation_id=foreign_conversation_id,
                direction="INBOUND",
                channel="RELAYX_WEB_CHAT",
                body_redacted="Please deliver tomorrow afternoon.",
                pii_scrubbed=True,
                display_state="NOT_APPLICABLE",
                created_at=scenario.now,
            )
        )
        db.flush()
        db.add(
            CustomerProposal(
                id=matching_proposal_id,
                tenant_id=scenario.tenant_id,
                customer_reference_id=scenario.customer_reference_id,
                conversation_id=scenario.conversation_id,
                shipment_id=scenario.shipment_id,
                source_message_id=matching_message_id,
                action_type="REATTEMPT",
                status="PENDING",
                payload_redacted={"date": "2026-12-26", "slot": "morning"},
                expires_at=expires_at,
                created_at=scenario.now,
            )
        )
        db.add(
            CustomerProposal(
                id=foreign_conversation_proposal_id,
                tenant_id=scenario.tenant_id,
                customer_reference_id=scenario.customer_reference_id,
                conversation_id=foreign_conversation_id,
                shipment_id=scenario.shipment_id,
                source_message_id=foreign_conversation_message_id,
                action_type="REATTEMPT",
                status="PENDING",
                payload_redacted={"date": "2026-12-26", "slot": "afternoon"},
                expires_at=expires_at,
                created_at=scenario.now,
            )
        )

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, foreign_tenant.tenant_id)
        foreign_message = Message(
            id=foreign_tenant_message_id,
            tenant_id=foreign_tenant.tenant_id,
            conversation_id=foreign_tenant.conversation_id,
            direction="INBOUND",
            channel="RELAYX_WEB_CHAT",
            body_redacted="Please deliver tomorrow evening.",
            pii_scrubbed=True,
            display_state="NOT_APPLICABLE",
            created_at=foreign_tenant.now,
        )
        db.add(foreign_message)
        db.flush()
        db.add(
            CustomerProposal(
                id=foreign_tenant_proposal_id,
                tenant_id=foreign_tenant.tenant_id,
                customer_reference_id=foreign_tenant.customer_reference_id,
                conversation_id=foreign_tenant.conversation_id,
                shipment_id=foreign_tenant.shipment_id,
                source_message_id=foreign_tenant_message_id,
                action_type="REATTEMPT",
                status="PENDING",
                payload_redacted={"date": "2026-12-26", "slot": "evening"},
                expires_at=foreign_tenant.now + timedelta(minutes=30),
                created_at=foreign_tenant.now,
            )
        )

    dml_statements: list[str] = []

    def capture_dml(_connection, _cursor, statement, _parameters, _context, _executemany):
        operation = statement.lstrip().split(None, 1)[0].upper()
        if operation in {"INSERT", "UPDATE", "DELETE", "MERGE"}:
            dml_statements.append(operation)

    event.listen(postgres_engine, "before_cursor_execute", capture_dml)
    try:
        view = scenario.runtime.persistence.get_customer_conversation(
            context=scenario.context,
            request_id=f"req-proposal-scope-{uuid4()}",
        )
    finally:
        event.remove(postgres_engine, "before_cursor_execute", capture_dml)

    assert view.conversation.pending_proposal is not None
    assert view.conversation.pending_proposal.proposal_id == matching_proposal_id
    assert view.conversation.pending_proposal.status == "PENDING"
    assert dml_statements == []

    forged_customer_context = replace(
        scenario.context,
        customer_reference_id=uuid4(),
    )
    with pytest.raises(CustomerChatRequestError, match="no longer valid"):
        scenario.runtime.persistence.get_customer_conversation(
            context=forged_customer_context,
            request_id=f"req-proposal-foreign-customer-{uuid4()}",
        )

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        matching_proposal = db.get(CustomerProposal, matching_proposal_id)
        foreign_proposal = db.get(CustomerProposal, foreign_conversation_proposal_id)
        assert matching_proposal is not None
        assert foreign_proposal is not None
        matching_proposal.status = "CANCELLED"

    terminal_view = scenario.runtime.persistence.get_customer_conversation(
        context=scenario.context,
        request_id=f"req-terminal-proposal-{uuid4()}",
    )
    assert terminal_view.conversation.pending_proposal is None

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        foreign_proposal = db.get(CustomerProposal, foreign_conversation_proposal_id)
        assert foreign_proposal is not None
        assert foreign_proposal.status == "PENDING"

    # A proposal in another tenant must not enter this tenant's projection.
    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, foreign_tenant.tenant_id)
        foreign_proposal = db.get(CustomerProposal, foreign_tenant_proposal_id)
        assert foreign_proposal is not None
        assert foreign_proposal.status == "PENDING"


@pytest.mark.parametrize(
    "message_text",
    [
        "unsubscribe",
        "बंद करो",
        "mujhe message mat bhejo",
        "நிறுத்து",
        "செய்தி அனுப்பாதீர்கள்",
    ],
)
def test_multilingual_stop_persists_suppression_and_v2_action_key_versions(
    postgres_engine: Engine,
    message_text: str,
) -> None:
    scenario = _seed_customer_scenario(postgres_engine)
    runtime = build_customer_chat_runtime(
        postgres_engine,
        keys=deterministic_customer_chat_key_providers(
            opt_out_keys={
                1: b"test-optout-hmac-key-v1-material-00000",
                2: b"test-optout-hmac-key-v2-material-00000",
            },
            opt_out_current_version=2,
            payload_key_version=2,
        ),
    )
    response = runtime.chat_service.submit_message(
        context=scenario.context,
        text=message_text,
        language_hint=None,
        idempotency_key=f"multilingual-stop-{uuid4()}",
        request_id=f"req-multilingual-stop-{uuid4()}",
        now=scenario.now,
    )

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        suppression = db.scalar(
            select(CustomerCommunicationSuppression).where(
                CustomerCommunicationSuppression.tenant_id == scenario.tenant_id,
                CustomerCommunicationSuppression.customer_reference_id
                == scenario.customer_reference_id,
            )
        )
        stop_message = db.get(Message, response.message_id)
        action = db.scalar(
            select(Action).where(
                Action.tenant_id == scenario.tenant_id,
                Action.shipment_id == scenario.shipment_id,
                Action.action_type == "OPT_OUT",
            )
        )
        assert suppression is not None
        assert suppression.source_message_id == response.message_id
        assert stop_message is not None
        assert stop_message.body_redacted == "STOP"
        assert action is not None
        assert action.idempotency_key.startswith("customer-opt-out:v2:")
        assert action.idempotency_key_version == 2
        assert action.payload_key_version == 2
        assert action.payload_key_ref == "test-only:key-reference:v2"
