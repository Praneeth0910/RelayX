"""PostgreSQL end-to-end acceptance for the persistent customer-chat path.

This test uses real FastAPI routes and PostgreSQL persistence with synthetic
records only. The conversation interpreter is a fail-fast spy, and the action
executor is an in-process fake. No TMS client, provider credential or network
write is constructed.

The post-ACK shipment readback persistence seam is intentionally not exercised
here: SENTINEL owns that implementation and its separate acceptance contract.
A successful reattempt acknowledgement means RECOVERY_SECURED, not delivery,
RESOLVED or RESCUED.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from app.core.config import Settings, get_settings
from app.db.customer_chat_persistence import claim_customer_outbound_message
from app.db.models import (
    Action,
    ActionAttempt,
    ActionAttemptEvent,
    ActionDispatchPermit,
    AuditEvent,
    Brand,
    ConsentRecord,
    Conversation,
    ConversationOutcome,
    CustomerAccessGrant,
    CustomerCommunicationSuppression,
    CustomerMessageIdempotency,
    CustomerProposal,
    CustomerReference,
    HumanIntervention,
    Message,
    NdrEvent,
    OutboxEvent,
    Shipment,
    ShipmentTimelineEvent,
    Tenant,
)
from app.db.models import CustomerTurnCompletion as CustomerTurnCompletionRecord
from app.db.session import build_engine, set_tenant_context
from app.domain.enums import ActionStatus, ActionType
from app.integrations.llm.client import ConversationInterpreter
from app.main import create_app
from app.services.actions.dispatcher import (
    ActionExecutionResult,
    DispatchRecordStatus,
)
from app.services.actions.write_controls import WriteControlSnapshot
from app.services.conversations.address_safety import (
    ADDRESS_BLOCKED_HANDOFF_MESSAGES,
    ADDRESS_BLOCKED_HANDOFF_REPLIES,
    ADDRESS_CONTENT_CLASSIFICATION,
    ADDRESS_CONTENT_PLACEHOLDER,
    ADDRESS_HANDOFF_MESSAGE_INTENT,
)
from app.services.customer_chat import VersionedCustomerMessageKeyDigester
from app.workers import process_customer_turns as customer_turn_worker_module
from app.workers.entrypoints import publish_customer_messages_once
from app.workers.process_customer_turns import CustomerTurnWorker
from app.workers.process_outbox import dispatch_next_action
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from tests.support.customer_chat_keys import (
    DeterministicMessageHmacKeys,
    deterministic_customer_chat_key_providers,
)

CUSTOMER_ORIGIN = "https://testserver"
ACTIONABLE_DELIVERY_EVENTS = {
    "SHIPMENT_DELIVERED",
    "DELIVERY_CONFIRMED",
    "FINAL_OUTCOME_CONFIRMED",
}


@dataclass(frozen=True, slots=True)
class CustomerScenario:
    tenant_id: UUID
    customer_reference_id: UUID
    shipment_id: UUID
    conversation_id: UUID
    grant_token: str


class OfflineInterpreterSpy:
    """The deterministic test turn must never cross the interpreter boundary."""

    def __init__(self) -> None:
        self.calls = 0

    def interpret(self, **_kwargs):
        self.calls += 1
        raise AssertionError("external/customer interpreter must not be invoked")


@pytest.fixture
def postgres_engine() -> Engine:
    engine = build_engine(get_settings().database_url)
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            server_version_num = int(
                connection.execute(text("SHOW server_version_num")).scalar_one()
            )
    except Exception as exc:
        engine.dispose()
        if (
            get_settings().app_env == "test"
            and os.environ.get("RELAYX_REQUIRE_POSTGRES_TESTS") == "1"
        ):
            pytest.fail(f"PostgreSQL customer-chat E2E database is required but unavailable: {exc}")
        pytest.skip(f"PostgreSQL customer-chat E2E database unavailable: {exc}")
    if server_version_num < 160000:
        engine.dispose()
        pytest.fail(f"Customer-chat E2E requires PostgreSQL 16+, found {server_version_num}")
    yield engine
    engine.dispose()


def _seed_active_customer_grant(
    engine: Engine,
    *,
    identity_hmac: bytes | None = None,
) -> CustomerScenario:
    now = datetime.now(UTC).replace(microsecond=0)
    tenant_id = uuid4()
    brand_id = uuid4()
    customer_reference_id = uuid4()
    shipment_id = uuid4()
    ndr_event_id = uuid4()
    conversation_id = uuid4()
    grant_token = f"relayx-m3-synthetic-grant-{uuid4().hex}"
    grant_id = uuid4()

    with Session(engine) as session, session.begin():
        set_tenant_context(session, tenant_id)
        session.add(
            Tenant(
                id=tenant_id,
                name=f"m3-customer-chat-e2e-{tenant_id}",
                tms_secret_ref="secret://synthetic-m3-test-only",
                config={"tms_writes_enabled": True},
            )
        )
        session.flush()
        session.add(
            Brand(
                id=brand_id,
                tenant_id=tenant_id,
                name=f"m3-customer-chat-brand-{brand_id}",
                allowed_actions=[
                    ActionType.REATTEMPT.value,
                    ActionType.OPT_OUT.value,
                ],
                supported_languages=["en", "hi", "hinglish", "ta"],
                config={"minimum_confidence": 0.8},
            )
        )
        session.flush()
        session.add(
            CustomerReference(
                id=customer_reference_id,
                tenant_id=tenant_id,
                identity_hmac=identity_hmac
                or hashlib.sha512(f"synthetic-customer-{customer_reference_id}".encode()).digest(),
                encrypted_contact_ref="synthetic://m3-customer-chat-e2e",
            )
        )
        session.flush()
        session.add(
            Shipment(
                id=shipment_id,
                tenant_id=tenant_id,
                brand_id=brand_id,
                customer_reference_id=customer_reference_id,
                awb_ciphertext=b"synthetic-awb-ciphertext-only",
                awb_lookup_hmac=hashlib.sha512(f"synthetic-awb-{shipment_id}".encode()).digest(),
                tms_status="NDR",
                currency="INR",
            )
        )
        session.flush()
        session.add(
            NdrEvent(
                id=ndr_event_id,
                tenant_id=tenant_id,
                shipment_id=shipment_id,
                external_ndr_id=None,
                dedupe_fingerprint=hashlib.sha512(
                    f"synthetic-ndr-{ndr_event_id}".encode()
                ).digest(),
                fingerprint_key_version=1,
                reason_code="CUSTOMER_NOT_REACHABLE",
                courier_remark_redacted=None,
                attempt_no=1,
                attempted_at=now,
                occurred_at=now,
                source="POLL",
                payload_hash=hashlib.sha512(
                    f"synthetic-ndr-payload-{ndr_event_id}".encode()
                ).digest(),
            )
        )
        session.flush()
        session.add(
            Conversation(
                id=conversation_id,
                tenant_id=tenant_id,
                shipment_id=shipment_id,
                ndr_event_id=ndr_event_id,
                status="ACTIVE",
                language="en",
                script="LATIN",
                reminder_count=0,
                started_at=now,
            )
        )
        session.flush()
        session.add(
            CustomerAccessGrant(
                id=grant_id,
                tenant_id=tenant_id,
                conversation_id=conversation_id,
                token_digest=hashlib.sha256(grant_token.encode("utf-8")).digest(),
                status="ACTIVE",
                ttl_seconds=86400,
                expires_at=now + timedelta(hours=24),
                created_at=now,
            )
        )

    return CustomerScenario(
        tenant_id=tenant_id,
        customer_reference_id=customer_reference_id,
        shipment_id=shipment_id,
        conversation_id=conversation_id,
        grant_token=grant_token,
    )


def _next_allowed_reattempt_date(now: datetime) -> date:
    local_today = now.astimezone(ZoneInfo("Asia/Kolkata")).date()
    for offset in range(2, 4):
        candidate = local_today + timedelta(days=offset)
        if candidate.weekday() != 6:
            return candidate
    raise AssertionError("the next two days must contain a non-Sunday reattempt date")


def _tenant_count(session: Session, model, tenant_id: UUID) -> int:
    return int(
        session.scalar(select(func.count()).select_from(model).where(model.tenant_id == tenant_id))
        or 0
    )


def test_real_customer_chat_to_fake_dispatcher_vertical_slice(
    postgres_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise API -> turn worker -> render ACK -> confirmation -> fake dispatch."""

    scenario = _seed_active_customer_grant(postgres_engine)
    offline_interpreter = OfflineInterpreterSpy()
    base_settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=get_settings().database_url,
        auth_jwt_secret=SecretStr("synthetic-m3-e2e-auth-secret-material-0000001"),
        customer_chat_acceptance_enabled=True,
        customer_chat_allowed_origins=[CUSTOMER_ORIGIN],
        enable_eval_endpoints=False,
        tms_writes_enabled=False,
        tms_dry_run=True,
    )
    # create_app owns and disposes the engine through its lifespan.
    monkeypatch.setattr(
        "app.main.build_engine",
        lambda _database_url: postgres_engine,
    )
    application = create_app(
        base_settings,
        customer_chat_keys=deterministic_customer_chat_key_providers(),
    )

    with TestClient(application, base_url=CUSTOMER_ORIGIN) as client:
        origin_headers = {"Origin": CUSTOMER_ORIGIN}
        exchange = client.post(
            "/api/v1/customer/session/exchange",
            headers=origin_headers,
            json={"token": scenario.grant_token},
        )
        assert exchange.status_code == 200, exchange.text
        assert exchange.json()["conversation_id"] == str(scenario.conversation_id)

        session_response = client.get("/api/v1/customer/session")
        assert session_response.status_code == 200, session_response.text
        csrf_token = session_response.json()["csrf_token"]
        assert len(csrf_token) >= 32

        request_now = datetime.now(UTC)
        # Pick day +2 or +3: this leaves room for IST midnight rollover while
        # staying inside the provider's today-through-+3-day date window.
        reattempt_date = _next_allowed_reattempt_date(request_now)
        inbound_text = f"REATTEMPT {reattempt_date.isoformat()} afternoon"
        message_idempotency_key = f"m3-inbound-{uuid4().hex}-{uuid4().hex}"
        submit = client.post(
            "/api/v1/customer/conversation/messages",
            headers={
                **origin_headers,
                "X-CSRF-Token": csrf_token,
                "Idempotency-Key": message_idempotency_key,
            },
            json={"text": inbound_text, "language_hint": "en"},
        )
        assert submit.status_code == 202, submit.text
        queued_message_id = UUID(submit.json()["message_id"])
        assert submit.json()["status"] == "QUEUED"

        # The accepted outbox row is timestamped by the API; claim using a time
        # after acceptance so available_at is eligible for this one-shot worker.
        worker_now = datetime.now(UTC)

        # Assert the exact durable claim preconditions before invoking the worker.
        # These checks make a missing/blocked candidate diagnosable from CI rather
        # than collapsing every ineligibility reason into a None completion.
        with Session(postgres_engine) as diagnostic, diagnostic.begin():
            set_tenant_context(diagnostic, scenario.tenant_id)
            message = diagnostic.get(Message, queued_message_id)
            assert message is not None
            assert message.direction == "INBOUND"
            assert message.channel == "RELAYX_WEB_CHAT"
            assert message.pii_scrubbed is True
            assert message.body_redacted and message.body_redacted.strip()
            outbox = diagnostic.scalar(
                select(OutboxEvent).where(
                    OutboxEvent.tenant_id == scenario.tenant_id,
                    OutboxEvent.message_id == queued_message_id,
                    OutboxEvent.event_type == "CUSTOMER_CHAT_MESSAGE_ACCEPTED",
                )
            )
            assert outbox is not None
            assert outbox.status == "PENDING"
            assert outbox.available_at <= worker_now
            conversation = diagnostic.get(Conversation, scenario.conversation_id)
            shipment = diagnostic.get(Shipment, scenario.shipment_id)
            assert conversation is not None and conversation.status == "ACTIVE"
            assert conversation.human_owner_id is None
            assert shipment is not None
            assert shipment.customer_reference_id == scenario.customer_reference_id
            assert (
                diagnostic.scalar(
                    select(CustomerCommunicationSuppression.id).where(
                        CustomerCommunicationSuppression.tenant_id == scenario.tenant_id,
                        CustomerCommunicationSuppression.customer_reference_id
                        == scenario.customer_reference_id,
                    )
                )
                is None
            )
            assert (
                diagnostic.scalar(
                    select(ConsentRecord.id).where(
                        ConsentRecord.tenant_id == scenario.tenant_id,
                        ConsentRecord.customer_reference_id == scenario.customer_reference_id,
                        ConsentRecord.scope == "CUSTOMER",
                        ConsentRecord.shipment_id.is_(None),
                        ConsentRecord.channel == "RELAYX_WEB_CHAT",
                        ConsentRecord.state == "OPTED_OUT",
                        ConsentRecord.effective_at <= worker_now,
                    )
                )
                is None
            )
            assert (
                diagnostic.scalar(
                    select(ConsentRecord.id).where(
                        ConsentRecord.tenant_id == scenario.tenant_id,
                        ConsentRecord.customer_reference_id == scenario.customer_reference_id,
                        ConsentRecord.scope == "SHIPMENT",
                        ConsentRecord.shipment_id == scenario.shipment_id,
                        ConsentRecord.channel == "RELAYX_WEB_CHAT",
                        ConsentRecord.state == "OPTED_OUT",
                        ConsentRecord.effective_at <= worker_now,
                    )
                )
                is None
            )
            assert (
                diagnostic.scalar(
                    select(HumanIntervention.id).where(
                        HumanIntervention.tenant_id == scenario.tenant_id,
                        HumanIntervention.conversation_id == scenario.conversation_id,
                        HumanIntervention.status == "ACTIVE",
                    )
                )
                is None
            )
            assert (
                diagnostic.scalar(
                    select(NdrEvent.id).where(
                        NdrEvent.tenant_id == scenario.tenant_id,
                        NdrEvent.id == conversation.ndr_event_id,
                        NdrEvent.shipment_id == scenario.shipment_id,
                    )
                )
                is not None
            )
            assert (
                diagnostic.scalar(
                    select(Brand.id).where(
                        Brand.tenant_id == scenario.tenant_id,
                        Brand.id == shipment.brand_id,
                    )
                )
                is not None
            )

        worker = CustomerTurnWorker(
            persistence=application.state.customer_chat_persistence,
            interpreter=offline_interpreter,
            deterministic_first=True,
        )
        completion = worker.run_once(
            tenant_id=scenario.tenant_id,
            worker_id="m3-e2e-offline-turn-worker",
            now=worker_now,
        )
        assert completion is not None
        assert completion.source_message_id == queued_message_id
        assert completion.proposal_id is not None
        assert completion.decision_kind == "AWAIT_CUSTOMER_CONFIRMATION"
        assert completion.conversation_status == "AWAITING_CONFIRMATION"
        assert offline_interpreter.calls == 0

        published = publish_customer_messages_once(
            application.state.customer_chat_worker_session_factory,
            scenario.tenant_id,
            worker_id="m3-e2e-outbound-publisher",
            now=datetime.now(UTC),
        )
        assert published == 1

        conversation_response = client.get("/api/v1/customer/conversation")
        assert conversation_response.status_code == 200, conversation_response.text
        customer_projection = conversation_response.json()
        pending_proposal = customer_projection["conversation"]["pending_proposal"]
        assert pending_proposal is not None
        assert pending_proposal["proposal_id"] == str(completion.proposal_id)
        assert customer_projection["conversation"]["status"] == "AWAITING_CONFIRMATION"

        outbound_messages = [
            item for item in customer_projection["messages"] if item["direction"] == "OUTBOUND"
        ]
        assert len(outbound_messages) == 1
        outbound_message = outbound_messages[0]
        assert outbound_message["display_state"] == "AVAILABLE"
        outbound_message_id = UUID(outbound_message["id"])

        render_ack = client.post(
            f"/api/v1/customer/conversation/messages/{outbound_message_id}/render-ack",
            headers={
                **origin_headers,
                "X-CSRF-Token": csrf_token,
                "Idempotency-Key": f"m3-render-ack-{uuid4().hex}-{uuid4().hex}",
            },
        )
        assert render_ack.status_code == 200, render_ack.text
        assert render_ack.json()["message_id"] == str(outbound_message_id)
        assert render_ack.json()["status"] == "DISPLAYED"

        displayed_projection = client.get("/api/v1/customer/conversation")
        assert displayed_projection.status_code == 200, displayed_projection.text
        displayed_message = next(
            item
            for item in displayed_projection.json()["messages"]
            if item["id"] == str(outbound_message_id)
        )
        assert displayed_message["display_state"] == "DISPLAYED"
        assert displayed_message["displayed_at"] is not None

        proposal_id = UUID(pending_proposal["proposal_id"])
        # A proposal is only a pending suggestion. It must not create an Action
        # or dispatch Outbox until the customer explicitly confirms it.
        with Session(postgres_engine) as session, session.begin():
            set_tenant_context(session, scenario.tenant_id)
            pending = session.get(CustomerProposal, proposal_id)
            assert pending is not None and pending.status == "PENDING"
            assert _tenant_count(session, Action, scenario.tenant_id) == 0
            assert _tenant_count(session, ActionAttempt, scenario.tenant_id) == 0
            assert _tenant_count(session, ActionDispatchPermit, scenario.tenant_id) == 0

        confirmation_key = f"m3-proposal-confirm-{uuid4().hex}-{uuid4().hex}"
        confirm_path = f"/api/v1/customer/conversation/proposals/{proposal_id}/confirm"
        confirmation = client.post(
            confirm_path,
            headers={
                **origin_headers,
                "X-CSRF-Token": csrf_token,
                "Idempotency-Key": confirmation_key,
            },
        )
        assert confirmation.status_code == 200, confirmation.text
        assert confirmation.json()["status"] == "CONFIRMED"
        assert confirmation.json()["replayed"] is False

        # A lost-response retry must return the original confirmation, not create
        # a second logical Action or dispatch Outbox.
        replay = client.post(
            confirm_path,
            headers={
                **origin_headers,
                "X-CSRF-Token": csrf_token,
                "Idempotency-Key": confirmation_key,
            },
        )
        assert replay.status_code == 200, replay.text
        assert replay.json()["status"] == "CONFIRMED"
        assert replay.json()["replayed"] is True
        assert replay.json()["request_id"] == confirmation.json()["request_id"]

        engine = application.state.engine
        with Session(engine) as session, session.begin():
            set_tenant_context(session, scenario.tenant_id)
            proposal = session.get(CustomerProposal, proposal_id)
            assert proposal is not None
            assert proposal.status == "CONFIRMED"
            assert proposal.action_id is not None
            action_id = proposal.action_id
            action = session.get(Action, action_id)
            assert action is not None
            assert action.action_type == ActionType.REATTEMPT.value
            assert action.status == ActionStatus.PENDING.value
            customer_authorized_at = action.authorized_at
            assert customer_authorized_at is not None
            # Customer consent authorizes the Action; it is not provider proof.
            assert action.confirmed_at is None
            outbox = session.scalar(
                select(OutboxEvent).where(
                    OutboxEvent.tenant_id == scenario.tenant_id,
                    OutboxEvent.action_id == action_id,
                    OutboxEvent.event_type == "TMS_ACTION_DISPATCH",
                )
            )
            assert outbox is not None
            outbox_id = outbox.id
            assert outbox.status == "PENDING"
            assert (
                session.scalar(
                    select(Conversation.status).where(
                        Conversation.tenant_id == scenario.tenant_id,
                        Conversation.id == scenario.conversation_id,
                    )
                )
                == "ACTION_PENDING"
            )
            assert _tenant_count(session, Action, scenario.tenant_id) == 1
            assert _tenant_count(session, OutboxEvent, scenario.tenant_id) == 3
            assert _tenant_count(session, ActionAttempt, scenario.tenant_id) == 0
            assert _tenant_count(session, ActionDispatchPermit, scenario.tenant_id) == 0

        executor_calls: list[UUID] = []

        def fake_executor(lease) -> ActionExecutionResult:
            executor_calls.append(lease.action_id)
            assert lease.action_id == action_id
            assert lease.outbox_id == outbox_id
            # This independent transaction proves Attempt and Permit committed
            # before the dispatcher entered the external-executor boundary.
            with Session(engine) as observer, observer.begin():
                set_tenant_context(observer, scenario.tenant_id)
                dispatching_action = observer.get(Action, action_id)
                leased_outbox = observer.get(OutboxEvent, outbox_id)
                attempts = list(
                    observer.scalars(
                        select(ActionAttempt).where(
                            ActionAttempt.tenant_id == scenario.tenant_id,
                            ActionAttempt.action_id == action_id,
                        )
                    ).all()
                )
                permits = list(
                    observer.scalars(
                        select(ActionDispatchPermit).where(
                            ActionDispatchPermit.tenant_id == scenario.tenant_id,
                            ActionDispatchPermit.action_id == action_id,
                        )
                    ).all()
                )
                assert dispatching_action is not None
                assert dispatching_action.status == ActionStatus.DISPATCHING.value
                assert leased_outbox is not None and leased_outbox.status == "LEASED"
                assert len(attempts) == 1
                assert attempts[0].id == lease.attempt_id
                assert attempts[0].fencing_token == lease.fencing_token
                assert len(permits) == 1
                assert permits[0].attempt_id == lease.attempt_id
                assert permits[0].outbox_id == outbox_id
                assert permits[0].fencing_token == lease.fencing_token

            return ActionExecutionResult(
                status=ActionStatus.ACCEPTED,
                provider_acknowledged=True,
                response_hash=hashlib.sha256(b"synthetic-positive-ack").hexdigest().encode("ascii"),
                evidence_redacted={
                    "provider_status": "REATTEMPT_SCHEDULED",
                    "next_attempt_date": reattempt_date.isoformat(),
                    "next_attempt_slot": "afternoon",
                },
            )

        dispatch_now = datetime.now(UTC)
        dispatch = dispatch_next_action(
            lambda: Session(engine, expire_on_commit=False),
            scenario.tenant_id,
            worker_id="m3-e2e-fake-action-executor",
            controls=WriteControlSnapshot(
                global_enabled=True,
                dry_run=False,
                tenant_enabled=True,
                allowed_action_types=frozenset({ActionType.REATTEMPT}),
            ),
            executor=fake_executor,
            global_writes_enabled=True,
            dry_run=False,
            outbox_id=outbox_id,
            now=dispatch_now,
        )
        assert dispatch.status == DispatchRecordStatus.RECORDED.value
        assert dispatch.action_id == action_id
        assert dispatch.action_status is ActionStatus.HUMAN_REVIEW
        assert executor_calls == [action_id]

        with Session(engine) as session, session.begin():
            set_tenant_context(session, scenario.tenant_id)
            action = session.get(Action, action_id)
            outbox = session.get(OutboxEvent, outbox_id)
            conversation = session.get(Conversation, scenario.conversation_id)
            shipment = session.get(Shipment, scenario.shipment_id)
            assert action is not None and action.status == ActionStatus.HUMAN_REVIEW.value
            # Preserve customer authorization; the fake executor cannot set
            # provider confirmation or manufacture a trusted TMS result.
            assert action.authorized_at == customer_authorized_at
            assert action.confirmed_at is None
            assert action.tms_response_redacted is None
            assert outbox is not None and outbox.status == "PUBLISHED"
            assert conversation is not None
            # Reattempt acceptance is RECOVERY_SECURED, not delivery completion.
            assert conversation.status == "ACTION_PENDING"
            assert conversation.closed_at is None
            assert shipment is not None and shipment.tms_status == "NDR"
            attempts = list(
                session.scalars(
                    select(ActionAttempt).where(
                        ActionAttempt.tenant_id == scenario.tenant_id,
                        ActionAttempt.action_id == action_id,
                    )
                ).all()
            )
            assert len(attempts) == 1
            attempt_events = list(
                session.scalars(
                    select(ActionAttemptEvent).where(
                        ActionAttemptEvent.tenant_id == scenario.tenant_id,
                        ActionAttemptEvent.attempt_id == attempts[0].id,
                    )
                ).all()
            )
            assert len(attempt_events) == 1
            assert attempt_events[0].event_type == "EXECUTOR_RESULT_UNVERIFIED"
            assert attempt_events[0].response_hash is None
            assert attempt_events[0].evidence_redacted["evidence_source"] == "UNVERIFIED_EXECUTOR"
            assert attempt_events[0].evidence_redacted["provider_acknowledged"] is False
            assert (
                attempt_events[0].evidence_redacted["result_status"]
                == ActionStatus.HUMAN_REVIEW.value
            )
            timeline = list(
                session.scalars(
                    select(ShipmentTimelineEvent).where(
                        ShipmentTimelineEvent.tenant_id == scenario.tenant_id,
                        ShipmentTimelineEvent.conversation_id == scenario.conversation_id,
                        ShipmentTimelineEvent.action_id == action_id,
                    )
                ).all()
            )
            assert {event.event_type for event in timeline} == {
                "ACTION_ENQUEUED",
                "CUSTOMER_PROPOSAL_CONFIRMED",
                "REATTEMPT_HUMAN_REVIEW",
            }
            confirmation_events = [
                event for event in timeline if event.event_type == "CUSTOMER_PROPOSAL_CONFIRMED"
            ]
            assert len(confirmation_events) == 1
            assert confirmation_events[0].source == "RELAYX"
            assert confirmation_events[0].detail_redacted == {
                "proposal_id": str(proposal_id),
                "action_id": str(action_id),
                "confirmation_source": "CUSTOMER_WEB_CHAT_CONFIRM_BUTTON",
            }
            assert all(event.source == "RELAYX" for event in timeline)
            assert not any(event.source == "TMS" for event in timeline)
            assert not any(event.event_type in ACTIONABLE_DELIVERY_EVENTS for event in timeline)
            assert _tenant_count(session, ActionDispatchPermit, scenario.tenant_id) == 1
            assert _tenant_count(session, ActionAttempt, scenario.tenant_id) == 1
            assert offline_interpreter.calls == 0


class CompleteJsonCallSpy:
    """Fail-fast provider spy used to prove a blocked turn never calls complete_json."""

    def __init__(self) -> None:
        self.calls = 0

    def complete_json(self, **_kwargs) -> str:
        self.calls += 1
        raise AssertionError("address-bearing customer text reached complete_json")


ADDR01_ADDRESS_CANARIES = [
    (
        "en",
        "en",
        "My delivery address is 12, Lake View Road, Arakkonam",
    ),
    (
        "hinglish",
        "hinglish",
        "Mera ghar no 12, Krishna Gali, Arakkonam",
    ),
    (
        "hi",
        "hi",
        "डिलीवरी का पता: मकान 12, कृष्ण गली, अरक्कोनम",
    ),
    (
        "ta",
        "ta",
        "டெலிவரி முகவரி: வீடு 12, கிருஷ்ணா தெரு, அரக்கோணம்",
    ),
    (
        "en",
        "te",
        "డెలివరీ చిరునామా: ఇల్లు 12, కృష్ణ వీధి, అరక్కోణం",
    ),
    (
        "en",
        "te",
        "Mera ghar no 12, Krishna Veedhi, Arakkonam",
    ),
    (
        "en",
        "te",
        "12 Krishna Veedhi, Arakkonam",
    ),
    ("en", "en", "12 Krishna, Arakkonam"),
    # Address-shaped clauses must still be blocked when wrapped in natural language.
    ("en", "en", "You can come to 12 Krishna, Arakkonam."),
    ("en", "en", "I'll be at 12 Krishna, Arakkonam after 6."),
    ("en", "en", "The drop-off is tomorrow. You can come to 12 Krishna, Arakkonam."),
    # Authenticated API→PostgreSQL claim-time positives for natural-language self-location.
    ("en", "en", "I'm at 12 Krishna, Arakkonam."),
    ("en", "en", "We are located at 12 Krishna, Arakkonam."),
    ("en", "en", "You can visit 12 Krishna, Arakkonam."),
    ("en", "en", "You can come to 12 Krishna Arakkonam."),
    ("en", "en", "I'll be there at 12 Krishna, Arakkonam."),
    ("en", "en", "Near temple, Arakkonam"),
    ("en", "en", "Opposite the government school, Arakkonam"),
    ("en", "en", "Block B, Green Heights, Chennai"),
    ("en", "en", "2nd floor, Green Enclave, Arakkonam"),
    ("en", "en", "Flat 12, Krishna Enclave, Arakkonam"),
    ("en", "en", "12, Lake View, Arakkonam"),
    ("en", "en", "Near temple in Arakkonam"),
    ("en", "en", "Behind the government school in Chennai"),
    ("en", "en", "Beside Green Heights apartment"),
    ("en", "en", "I live in Green Heights, Chennai"),
    ("en", "en", "My building is Green Heights in Chennai"),
    ("en", "en", "Opposite Government School Chennai"),
    ("en", "en", "At Krishna Enclave, Arakkonam"),
    ("en", "en", "Block B Green Heights Chennai"),
    ("en", "en", "Lake View apartment, Arakkonam"),
    ("en", "en", "Second floor in Green Enclave"),
]


def _tenant_model_rows(session: Session, model, tenant_id: UUID):
    return list(session.scalars(select(model).where(model.tenant_id == tenant_id)).all())


@pytest.mark.parametrize(
    ("language_hint", "expected_reply_language", "canary"),
    ADDR01_ADDRESS_CANARIES,
    ids=[
        "english",
        "hinglish",
        "hindi-script",
        "tamil-script",
        "telugu-script",
        "romanized-telugu-code-switch",
        "romanized-telugu-locality",
        "latin-house-number",
        "wrapped-prefix-address",
        "wrapped-suffix-address",
        "wrapped-multisentence-address",
        "wrapped-i-am-at-address",
        "wrapped-we-are-located-address",
        "wrapped-direct-visit-address",
        "wrapped-no-comma-locality-address",
        "wrapped-i-will-be-there-address",
        "latin-landmark-near",
        "latin-landmark-opposite",
        "latin-block-complex",
        "latin-floor-complex",
        "latin-flat-complex",
        "latin-comma-address",
        "qa-addr04-near-temple",
        "qa-addr04-behind-school",
        "qa-addr04-beside-complex",
        "qa-addr04-live-in-complex",
        "qa-addr04-my-building",
        "qa-addr04-opposite-school",
        "qa-addr04-at-enclave",
        "qa-addr04-block-building",
        "qa-addr04-apartment-locality",
        "qa-addr04-second-floor",
    ],
)
def test_addr01_api_postgres_worker_blocks_canaries_before_interpreter(
    postgres_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    language_hint: str,
    expected_reply_language: str,
    canary: str,
) -> None:
    """Keep every real API→PG16 worker canary upstream of the interpreter/provider boundary."""
    caplog.set_level("DEBUG")
    scenario = _seed_active_customer_grant(postgres_engine)
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=get_settings().database_url,
        auth_jwt_secret=SecretStr("synthetic-m5-addr01-e2e-auth-secret-000001"),
        customer_chat_acceptance_enabled=True,
        customer_chat_allowed_origins=[CUSTOMER_ORIGIN],
        enable_eval_endpoints=False,
        tms_writes_enabled=False,
        tms_dry_run=True,
    )
    monkeypatch.setattr(
        "app.main.build_engine",
        lambda _database_url: postgres_engine,
    )
    application = create_app(
        settings,
        customer_chat_keys=deterministic_customer_chat_key_providers(),
    )

    provider_spy = CompleteJsonCallSpy()
    interpreter = ConversationInterpreter(provider=provider_spy)
    interpreter_calls = 0
    original_interpret = interpreter.interpret

    def counted_interpret(*args, **kwargs):
        nonlocal interpreter_calls
        interpreter_calls += 1
        return original_interpret(*args, **kwargs)

    monkeypatch.setattr(interpreter, "interpret", counted_interpret)
    processor_calls = 0
    original_processor = customer_turn_worker_module.process_customer_turn

    def counted_processor(*args, **kwargs):
        nonlocal processor_calls
        processor_calls += 1
        return original_processor(*args, **kwargs)

    monkeypatch.setattr(
        customer_turn_worker_module,
        "process_customer_turn",
        counted_processor,
    )

    with TestClient(application, base_url=CUSTOMER_ORIGIN) as client:
        origin_headers = {"Origin": CUSTOMER_ORIGIN}
        exchange = client.post(
            "/api/v1/customer/session/exchange",
            headers=origin_headers,
            json={"token": scenario.grant_token},
        )
        assert exchange.status_code == 200, exchange.text
        session_response = client.get("/api/v1/customer/session")
        assert session_response.status_code == 200, session_response.text
        csrf_token = session_response.json()["csrf_token"]
        idempotency_key = f"addr01-canary-{uuid4().hex}-{uuid4().hex}"
        submit_headers = {
            **origin_headers,
            "X-CSRF-Token": csrf_token,
            "Idempotency-Key": idempotency_key,
        }
        submit_body = {"text": canary, "language_hint": language_hint}
        submitted = client.post(
            "/api/v1/customer/conversation/messages",
            headers=submit_headers,
            json=submit_body,
        )
        assert submitted.status_code == 202, submitted.text
        message_id = UUID(submitted.json()["message_id"])
        assert submitted.json()["status"] == "QUEUED"

        # A same-key/same-payload retry returns the existing durable acceptance.
        replay = client.post(
            "/api/v1/customer/conversation/messages",
            headers=submit_headers,
            json=submit_body,
        )
        assert replay.status_code == 202, replay.text
        assert UUID(replay.json()["message_id"]) == message_id

        # Same idempotency key with a different body is a hard conflict; it
        # must not create a second inbound Message or acceptance Outbox row.
        conflict = client.post(
            "/api/v1/customer/conversation/messages",
            headers=submit_headers,
            json={
                "text": f"{canary} changed",
                "language_hint": language_hint,
            },
        )
        assert conflict.status_code == 409, conflict.text
        with Session(postgres_engine) as conflict_session, conflict_session.begin():
            set_tenant_context(conflict_session, scenario.tenant_id)
            assert (
                conflict_session.scalar(
                    select(func.count())
                    .select_from(Message)
                    .where(
                        Message.tenant_id == scenario.tenant_id,
                        Message.conversation_id == scenario.conversation_id,
                        Message.direction == "INBOUND",
                    )
                )
                == 1
            )
            assert (
                conflict_session.scalar(
                    select(func.count())
                    .select_from(OutboxEvent)
                    .where(
                        OutboxEvent.tenant_id == scenario.tenant_id,
                        OutboxEvent.message_id == message_id,
                    )
                )
                == 1
            )

        with Session(postgres_engine) as session, session.begin():
            set_tenant_context(session, scenario.tenant_id)
            inbound = session.get(Message, message_id)
            assert inbound is not None
            assert inbound.body_redacted == ADDRESS_CONTENT_PLACEHOLDER
            assert inbound.body_ciphertext is None
            assert inbound.intent == ADDRESS_CONTENT_CLASSIFICATION
            assert inbound.pii_scrubbed is True
            assert inbound.language == expected_reply_language

            idempotency_rows = list(
                session.scalars(
                    select(CustomerMessageIdempotency).where(
                        CustomerMessageIdempotency.tenant_id == scenario.tenant_id,
                        CustomerMessageIdempotency.operation_namespace == "customer-message",
                    )
                ).all()
            )
            assert len(idempotency_rows) == 1
            receipt = idempotency_rows[0]
            assert receipt.status == "COMPLETED"
            assert receipt.response_status_code == 202
            assert receipt.completed_at is not None
            assert receipt.expires_at <= receipt.created_at + timedelta(hours=24)

            # Recompute both independently namespaced HMACs with the injected
            # deterministic test key. The stored request fingerprint must use
            # customer-message-request-hash, never raw text or the idempotency
            # key's customer-message namespace.
            legacy_canonical = json.dumps(
                {
                    "conversation_id": str(scenario.conversation_id),
                    "language_hint": language_hint,
                    "text": canary,
                },
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            digester = VersionedCustomerMessageKeyDigester(DeterministicMessageHmacKeys())
            expected_idempotency_key = digester.digest(
                tenant_id=scenario.tenant_id,
                customer_reference_id=scenario.customer_reference_id,
                operation_namespace="customer-message",
                raw_key=idempotency_key,
            )
            expected_request_fingerprint = digester.digest(
                tenant_id=scenario.tenant_id,
                customer_reference_id=scenario.customer_reference_id,
                operation_namespace="customer-message-request-hash",
                raw_key=legacy_canonical.hex(),
            )
            assert receipt.key_version == expected_idempotency_key.key_version
            assert receipt.key_version == expected_request_fingerprint.key_version
            assert receipt.key_digest == expected_idempotency_key.key_digest
            assert receipt.request_hash == expected_request_fingerprint.key_digest
            assert len(receipt.key_digest) == 32
            assert len(receipt.request_hash) == 32
            assert receipt.request_hash != hashlib.sha256(legacy_canonical).digest()

        worker = CustomerTurnWorker(
            persistence=application.state.customer_chat_persistence,
            interpreter=interpreter,
        )
        worker_now = datetime.now(UTC)
        completion = worker.run_once(
            tenant_id=scenario.tenant_id,
            worker_id="m5-addr01-pg16-canary-worker",
            now=worker_now,
        )
        assert completion is not None
        assert completion.source_message_id == message_id
        assert completion.proposal_id is None
        assert completion.reply_message_id is not None
        assert completion.conversation_status == "HUMAN_QUEUE"
        assert processor_calls == 0
        assert interpreter_calls == 0
        assert provider_spy.calls == 0

        # The allowlisted static privacy response may be published in HUMAN_QUEUE.
        # An arbitrary outbound message in that same state must remain queued.
        generic_message_id = uuid4()
        generic_outbox_id = uuid4()
        with Session(postgres_engine) as session, session.begin():
            set_tenant_context(session, scenario.tenant_id)
            session.add(
                Message(
                    id=generic_message_id,
                    tenant_id=scenario.tenant_id,
                    conversation_id=scenario.conversation_id,
                    direction="OUTBOUND",
                    channel="RELAYX_WEB_CHAT",
                    body_redacted="A generic outbound must not bypass human control.",
                    body_ciphertext=None,
                    language="en",
                    intent="CUSTOMER_CHAT_REPLY",
                    pii_scrubbed=True,
                    display_state="QUEUED",
                )
            )
            session.add(
                OutboxEvent(
                    id=generic_outbox_id,
                    tenant_id=scenario.tenant_id,
                    action_id=None,
                    message_id=generic_message_id,
                    event_type="CUSTOMER_CHAT_OUTBOUND_READY",
                    dedupe_key=f"addr01-generic-outbound:{uuid4().hex}",
                    payload_reference={"message_id": str(generic_message_id)},
                    status="PENDING",
                    attempts=0,
                    available_at=datetime.now(UTC),
                    fencing_token=0,
                )
            )

        # Assert the final transactional claim boundary directly, bypassing
        # publisher candidate discovery. Generic outbound must remain unclaimable
        # while the conversation is in an unassigned HUMAN_QUEUE.
        with Session(postgres_engine) as claim_session, claim_session.begin():
            set_tenant_context(claim_session, scenario.tenant_id)
            direct_claim = claim_customer_outbound_message(
                claim_session,
                tenant_id=scenario.tenant_id,
                customer_reference_id=scenario.customer_reference_id,
                message_id=generic_message_id,
                worker_id="m5-addr01-direct-generic-claim",
                now=datetime.now(UTC),
            )
            assert direct_claim is None

        published = publish_customer_messages_once(
            application.state.customer_chat_worker_session_factory,
            scenario.tenant_id,
            worker_id="m5-addr01-handoff-publisher",
            now=datetime.now(UTC),
        )
        assert published == 1

        with Session(postgres_engine) as session, session.begin():
            set_tenant_context(session, scenario.tenant_id)
            messages = _tenant_model_rows(session, Message, scenario.tenant_id)
            inbound = session.get(Message, message_id)
            reply = session.get(Message, completion.reply_message_id)
            generic = session.get(Message, generic_message_id)
            assert inbound is not None
            assert inbound.body_redacted == ADDRESS_CONTENT_PLACEHOLDER
            assert inbound.body_ciphertext is None
            assert inbound.intent == ADDRESS_CONTENT_CLASSIFICATION
            assert reply is not None
            assert reply.body_redacted in ADDRESS_BLOCKED_HANDOFF_REPLIES
            assert reply.body_redacted == ADDRESS_BLOCKED_HANDOFF_MESSAGES[expected_reply_language]
            assert reply.intent == ADDRESS_HANDOFF_MESSAGE_INTENT
            assert reply.body_ciphertext is None
            assert reply.pii_scrubbed is True
            assert reply.display_state == "AVAILABLE"
            assert generic is not None and generic.display_state == "QUEUED"

            outcomes = _tenant_model_rows(session, ConversationOutcome, scenario.tenant_id)
            assert len(outcomes) == 1
            assert outcomes[0].interpreter_used is False
            assert outcomes[0].prompt_version is None
            assert outcomes[0].structured_payload_redacted["fields"] == {}
            assert _tenant_model_rows(session, CustomerProposal, scenario.tenant_id) == []
            assert _tenant_model_rows(session, Action, scenario.tenant_id) == []
            assert _tenant_model_rows(session, ActionAttempt, scenario.tenant_id) == []
            assert _tenant_model_rows(session, ActionDispatchPermit, scenario.tenant_id) == []
            completions = _tenant_model_rows(
                session, CustomerTurnCompletionRecord, scenario.tenant_id
            )
            assert len(completions) == 1
            assert completions[0].proposal_id is None
            assert completions[0].reply_message_id == completion.reply_message_id

            outbox_rows = _tenant_model_rows(session, OutboxEvent, scenario.tenant_id)
            assert not any(row.event_type == "TMS_ACTION_DISPATCH" for row in outbox_rows)
            assert (
                next(row for row in outbox_rows if row.message_id == generic_message_id).status
                == "PENDING"
            )
            reply_outbox = next(
                row for row in outbox_rows if row.message_id == completion.reply_message_id
            )
            assert reply_outbox.status == "PUBLISHED"

            timeline = _tenant_model_rows(session, ShipmentTimelineEvent, scenario.tenant_id)
            assert {event.event_type for event in timeline} == {
                "CUSTOMER_MESSAGE_QUEUED",
                "CUSTOMER_TURN_COMPLETED",
            }
            assert all(event.source == "RELAYX" for event in timeline)
            assert all(event.action_id is None for event in timeline)
            assert next(
                event for event in timeline if event.event_type == "CUSTOMER_TURN_COMPLETED"
            ).detail_redacted["source_message_id"] == str(message_id)
            assert _tenant_model_rows(session, AuditEvent, scenario.tenant_id) == []

            # Check every persisted artifact class that can be written by this
            # path, including idempotency, outcomes, proposals, audit and timeline.
            for model in (
                Message,
                CustomerMessageIdempotency,
                ConversationOutcome,
                CustomerProposal,
                OutboxEvent,
                Action,
                ActionAttempt,
                ActionDispatchPermit,
                ShipmentTimelineEvent,
                AuditEvent,
                CustomerTurnCompletionRecord,
            ):
                rows = _tenant_model_rows(session, model, scenario.tenant_id)
                serialized = json.dumps(
                    [
                        {column.key: getattr(row, column.key) for column in model.__table__.columns}
                        for row in rows
                    ],
                    ensure_ascii=False,
                    sort_keys=True,
                    default=str,
                )
                assert canary not in serialized, model.__tablename__
            assert len(messages) == 3

        assert canary not in caplog.text


def test_identical_customer_identity_hmac_isolated_across_authenticated_tenants(
    postgres_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A shared identity digest cannot bridge independent tenant chat sessions."""
    shared_identity_hmac = hashlib.sha512(
        b"relayx-identical-customer-identity-across-tenants"
    ).digest()
    tenant_a = _seed_active_customer_grant(
        postgres_engine,
        identity_hmac=shared_identity_hmac,
    )
    tenant_b = _seed_active_customer_grant(
        postgres_engine,
        identity_hmac=shared_identity_hmac,
    )
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=get_settings().database_url,
        auth_jwt_secret=SecretStr("synthetic-m3-cross-tenant-auth-secret-00001"),
        customer_chat_acceptance_enabled=True,
        customer_chat_allowed_origins=[CUSTOMER_ORIGIN],
        enable_eval_endpoints=False,
        tms_writes_enabled=False,
        tms_dry_run=True,
    )
    monkeypatch.setattr(
        "app.main.build_engine",
        lambda _database_url: postgres_engine,
    )
    application_a = create_app(
        settings,
        customer_chat_keys=deterministic_customer_chat_key_providers(),
    )
    application_b = create_app(
        settings,
        customer_chat_keys=deterministic_customer_chat_key_providers(),
    )

    with TestClient(application_a, base_url=CUSTOMER_ORIGIN) as client_a:
        headers = {"Origin": CUSTOMER_ORIGIN}
        exchange = client_a.post(
            "/api/v1/customer/session/exchange",
            headers=headers,
            json={"token": tenant_a.grant_token},
        )
        assert exchange.status_code == 200, exchange.text
        csrf = client_a.get("/api/v1/customer/session").json()["csrf_token"]
        submitted = client_a.post(
            "/api/v1/customer/conversation/messages",
            headers={
                **headers,
                "X-CSRF-Token": csrf,
                "Idempotency-Key": f"tenant-a-{uuid4().hex}-{uuid4().hex}",
            },
            json={
                "text": "I can receive the delivery tomorrow afternoon.",
                "language_hint": "en",
            },
        )
        assert submitted.status_code == 202, submitted.text
        tenant_a_message_id = UUID(submitted.json()["message_id"])

    with TestClient(application_b, base_url=CUSTOMER_ORIGIN) as client_b:
        headers = {"Origin": CUSTOMER_ORIGIN}
        exchange = client_b.post(
            "/api/v1/customer/session/exchange",
            headers=headers,
            json={"token": tenant_b.grant_token},
        )
        assert exchange.status_code == 200, exchange.text
        csrf = client_b.get("/api/v1/customer/session").json()["csrf_token"]
        stop = client_b.post(
            "/api/v1/customer/conversation/messages",
            headers={
                **headers,
                "X-CSRF-Token": csrf,
                "Idempotency-Key": f"tenant-b-stop-{uuid4().hex}-{uuid4().hex}",
            },
            json={"text": "STOP", "language_hint": "en"},
        )
        assert stop.status_code == 202, stop.text
        tenant_b_stop_message_id = UUID(stop.json()["message_id"])

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, tenant_a.tenant_id)
        own_reference = session.get(CustomerReference, tenant_a.customer_reference_id)
        assert own_reference is not None
        assert own_reference.identity_hmac == shared_identity_hmac
        own_message = session.get(Message, tenant_a_message_id)
        assert own_message is not None
        assert session.get(Message, tenant_b_stop_message_id) is None
        assert (
            session.scalar(
                select(CustomerCommunicationSuppression.id).where(
                    CustomerCommunicationSuppression.customer_reference_id
                    == tenant_a.customer_reference_id
                )
            )
            is None
        )

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, tenant_b.tenant_id)
        own_reference = session.get(CustomerReference, tenant_b.customer_reference_id)
        assert own_reference is not None
        assert own_reference.identity_hmac == shared_identity_hmac
        stop_message = session.get(Message, tenant_b_stop_message_id)
        assert stop_message is not None
        assert stop_message.intent == "CUSTOMER_STOP"
        assert session.get(Message, tenant_a_message_id) is None
        suppression = session.scalar(
            select(CustomerCommunicationSuppression).where(
                CustomerCommunicationSuppression.customer_reference_id
                == tenant_b.customer_reference_id
            )
        )
        assert suppression is not None
        assert suppression.source_message_id == tenant_b_stop_message_id


def test_addr01_canary_rows_are_not_visible_under_another_tenant_rls(
    postgres_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An authenticated address-canary record remains invisible across tenant RLS."""
    owner = _seed_active_customer_grant(postgres_engine)
    other = _seed_active_customer_grant(postgres_engine)
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=get_settings().database_url,
        auth_jwt_secret=SecretStr("synthetic-m5-addr01-rls-auth-secret-00001"),
        customer_chat_acceptance_enabled=True,
        customer_chat_allowed_origins=[CUSTOMER_ORIGIN],
        enable_eval_endpoints=False,
        tms_writes_enabled=False,
        tms_dry_run=True,
    )
    monkeypatch.setattr(
        "app.main.build_engine",
        lambda _database_url: postgres_engine,
    )
    application = create_app(
        settings,
        customer_chat_keys=deterministic_customer_chat_key_providers(),
    )
    canary = "డెలివరీ చిరునామా: ఇల్లు 12, కృష్ణ వీధి, అరక్కోణం"
    with TestClient(application, base_url=CUSTOMER_ORIGIN) as client:
        headers = {"Origin": CUSTOMER_ORIGIN}
        exchange = client.post(
            "/api/v1/customer/session/exchange",
            headers=headers,
            json={"token": owner.grant_token},
        )
        assert exchange.status_code == 200, exchange.text
        csrf = client.get("/api/v1/customer/session").json()["csrf_token"]
        submit = client.post(
            "/api/v1/customer/conversation/messages",
            headers={
                **headers,
                "X-CSRF-Token": csrf,
                "Idempotency-Key": f"addr01-rls-{uuid4().hex}-{uuid4().hex}",
            },
            json={"text": canary, "language_hint": "en"},
        )
        assert submit.status_code == 202, submit.text
        message_id = UUID(submit.json()["message_id"])

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, owner.tenant_id)
        visible_message = session.get(Message, message_id)
        assert visible_message is not None
        idempotency = session.scalar(
            select(CustomerMessageIdempotency).where(
                CustomerMessageIdempotency.tenant_id == owner.tenant_id,
                CustomerMessageIdempotency.operation_namespace == "customer-message",
            )
        )
        assert idempotency is not None
        idempotency_id = idempotency.id

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, other.tenant_id)
        assert session.get(Message, message_id) is None
        assert (
            session.scalar(
                select(CustomerMessageIdempotency).where(
                    CustomerMessageIdempotency.id == idempotency_id
                )
            )
            is None
        )


@pytest.mark.parametrize(
    ("conversation_status", "human_owner_id", "is_safe_handoff", "expected_claimed"),
    [
        pytest.param("HUMAN_QUEUE", None, True, True, id="queue-unassigned-static-handoff-allowed"),
        pytest.param(
            "HUMAN_QUEUE", None, False, False, id="queue-unassigned-generic-outbound-blocked"
        ),
        pytest.param("HUMAN_ACTIVE", None, True, False, id="active-static-handoff-blocked"),
        pytest.param("HUMAN_ACTIVE", None, False, False, id="active-generic-outbound-blocked"),
        pytest.param(
            "HUMAN_QUEUE",
            "synthetic-human-owner",
            True,
            False,
            id="queue-assigned-owner-static-handoff-blocked",
        ),
        pytest.param(
            "HUMAN_QUEUE",
            "synthetic-human-owner",
            False,
            False,
            id="queue-assigned-owner-generic-outbound-blocked",
        ),
    ],
)
def test_addr01_outbound_claim_rechecks_human_ownership_under_transaction(
    postgres_engine: Engine,
    conversation_status: str,
    human_owner_id: str | None,
    is_safe_handoff: bool,
    expected_claimed: bool,
) -> None:
    """The final PG claim permits only the exact unowned HUMAN_QUEUE handoff."""
    scenario = _seed_active_customer_grant(postgres_engine)
    now = datetime.now(UTC)
    message_id = uuid4()
    outbox_id = uuid4()
    body = (
        ADDRESS_BLOCKED_HANDOFF_MESSAGES["en"]
        if is_safe_handoff
        else "A generic outbound must never bypass active human ownership."
    )
    intent = ADDRESS_HANDOFF_MESSAGE_INTENT if is_safe_handoff else "CUSTOMER_CHAT_REPLY"

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        conversation = session.get(Conversation, scenario.conversation_id)
        assert conversation is not None
        conversation.status = conversation_status
        conversation.human_owner_id = human_owner_id
        session.add(
            Message(
                id=message_id,
                tenant_id=scenario.tenant_id,
                conversation_id=scenario.conversation_id,
                direction="OUTBOUND",
                channel="RELAYX_WEB_CHAT",
                body_redacted=body,
                body_ciphertext=None,
                language="en",
                intent=intent,
                pii_scrubbed=True,
                display_state="QUEUED",
            )
        )
        session.add(
            OutboxEvent(
                id=outbox_id,
                tenant_id=scenario.tenant_id,
                action_id=None,
                message_id=message_id,
                event_type="CUSTOMER_CHAT_OUTBOUND_READY",
                dedupe_key=f"addr01-human-claim:{uuid4().hex}",
                payload_reference={"message_id": str(message_id)},
                status="PENDING",
                attempts=0,
                available_at=now,
                fencing_token=0,
            )
        )

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        claim = claim_customer_outbound_message(
            session,
            tenant_id=scenario.tenant_id,
            customer_reference_id=scenario.customer_reference_id,
            message_id=message_id,
            worker_id="m5-addr01-human-claim-regression",
            now=now,
        )
        assert (claim is not None) is expected_claimed

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        outbox = session.get(OutboxEvent, outbox_id)
        message = session.get(Message, message_id)
        assert outbox is not None
        assert message is not None
        if expected_claimed:
            assert outbox.status == "LEASED"
            assert message.display_state == "AVAILABLE"
        else:
            assert outbox.status == "PENDING"
            assert message.display_state == "QUEUED"


def test_addr01_permanent_stop_suppression_precedes_safe_handoff_claim(
    postgres_engine: Engine,
) -> None:
    """Even the exact static handoff is unclaimable after permanent customer STOP."""
    scenario = _seed_active_customer_grant(postgres_engine)
    now = datetime.now(UTC)
    stop_message_id = uuid4()
    handoff_message_id = uuid4()
    handoff_outbox_id = uuid4()
    handoff_text = ADDRESS_BLOCKED_HANDOFF_MESSAGES["en"]

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        conversation = session.get(Conversation, scenario.conversation_id)
        assert conversation is not None
        conversation.status = "HUMAN_QUEUE"
        session.add(
            Message(
                id=stop_message_id,
                tenant_id=scenario.tenant_id,
                conversation_id=scenario.conversation_id,
                direction="INBOUND",
                channel="RELAYX_WEB_CHAT",
                body_redacted="STOP",
                body_ciphertext=None,
                language="en",
                intent="CUSTOMER_STOP",
                pii_scrubbed=True,
                display_state="NOT_APPLICABLE",
            )
        )
        session.flush()
        session.add(
            CustomerCommunicationSuppression(
                id=uuid4(),
                tenant_id=scenario.tenant_id,
                customer_reference_id=scenario.customer_reference_id,
                source_message_id=stop_message_id,
                reason_code="CUSTOMER_STOP",
                channel="RELAYX_WEB_CHAT",
                created_at=now,
            )
        )
        session.add(
            Message(
                id=handoff_message_id,
                tenant_id=scenario.tenant_id,
                conversation_id=scenario.conversation_id,
                direction="OUTBOUND",
                channel="RELAYX_WEB_CHAT",
                body_redacted=handoff_text,
                body_ciphertext=None,
                language="en",
                intent=ADDRESS_HANDOFF_MESSAGE_INTENT,
                pii_scrubbed=True,
                display_state="QUEUED",
            )
        )
        session.add(
            OutboxEvent(
                id=handoff_outbox_id,
                tenant_id=scenario.tenant_id,
                action_id=None,
                message_id=handoff_message_id,
                event_type="CUSTOMER_CHAT_OUTBOUND_READY",
                dedupe_key=f"addr01-suppressed-handoff:{uuid4().hex}",
                payload_reference={"message_id": str(handoff_message_id)},
                status="PENDING",
                attempts=0,
                available_at=now,
                fencing_token=0,
            )
        )

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        claim = claim_customer_outbound_message(
            session,
            tenant_id=scenario.tenant_id,
            customer_reference_id=scenario.customer_reference_id,
            message_id=handoff_message_id,
            worker_id="m5-addr01-stop-suppression-test",
            now=now,
        )
        assert claim is None

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        outbox = session.get(OutboxEvent, handoff_outbox_id)
        handoff = session.get(Message, handoff_message_id)
        assert outbox is not None and outbox.status == "PENDING"
        assert handoff is not None and handoff.display_state == "QUEUED"


def test_addr01_authenticated_literal_stop_creates_durable_opt_out_and_uses_fake_executor(
    postgres_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise literal STOP over the authenticated API and a test-only executor."""
    scenario = _seed_active_customer_grant(postgres_engine)
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=get_settings().database_url,
        auth_jwt_secret=SecretStr("synthetic-m5-stop-api-auth-secret-00000000001"),
        customer_chat_acceptance_enabled=True,
        customer_chat_allowed_origins=[CUSTOMER_ORIGIN],
        enable_eval_endpoints=False,
        tms_writes_enabled=False,
        tms_dry_run=True,
    )
    monkeypatch.setattr(
        "app.main.build_engine",
        lambda _database_url: postgres_engine,
    )
    application = create_app(
        settings,
        customer_chat_keys=deterministic_customer_chat_key_providers(),
    )
    idempotency_key = f"addr01-stop-{uuid4().hex}-{uuid4().hex}"
    handoff_message_id = uuid4()
    handoff_outbox_id = uuid4()

    with TestClient(application, base_url=CUSTOMER_ORIGIN) as client:
        origin_headers = {"Origin": CUSTOMER_ORIGIN}
        exchange = client.post(
            "/api/v1/customer/session/exchange",
            headers=origin_headers,
            json={"token": scenario.grant_token},
        )
        assert exchange.status_code == 200, exchange.text
        session_response = client.get("/api/v1/customer/session")
        assert session_response.status_code == 200, session_response.text
        csrf_token = session_response.json()["csrf_token"]
        stop_headers = {
            **origin_headers,
            "X-CSRF-Token": csrf_token,
            "Idempotency-Key": idempotency_key,
        }
        submitted = client.post(
            "/api/v1/customer/conversation/messages",
            headers=stop_headers,
            json={"text": "STOP", "language_hint": "en"},
        )
        assert submitted.status_code == 202, submitted.text
        stop_message_id = UUID(submitted.json()["message_id"])
        assert submitted.json()["status"] == "QUEUED"

        replay = client.post(
            "/api/v1/customer/conversation/messages",
            headers=stop_headers,
            json={"text": "STOP", "language_hint": "en"},
        )
        assert replay.status_code == 202, replay.text
        assert UUID(replay.json()["message_id"]) == stop_message_id

        # A different logical inbound message after STOP must not be persisted
        # or accepted for processing. The customer session remains valid for
        # read-only access, but customer-wide suppression is permanent.
        post_stop = client.post(
            "/api/v1/customer/conversation/messages",
            headers={
                **origin_headers,
                "X-CSRF-Token": csrf_token,
                "Idempotency-Key": f"after-stop-{uuid4().hex}-{uuid4().hex}",
            },
            json={
                "text": "Please reschedule my delivery for tomorrow.",
                "language_hint": "en",
            },
        )
        assert post_stop.status_code == 409, post_stop.text
        assert post_stop.json()["error"]["code"] == "CUSTOMER_OPTED_OUT"

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        stop_message = session.get(Message, stop_message_id)
        assert stop_message is not None
        assert stop_message.direction == "INBOUND"
        assert stop_message.body_redacted == "STOP"
        assert stop_message.body_ciphertext is None
        assert stop_message.intent == "CUSTOMER_STOP"
        assert stop_message.pii_scrubbed is True
        assert (
            session.scalar(
                select(func.count())
                .select_from(Message)
                .where(
                    Message.tenant_id == scenario.tenant_id,
                    Message.conversation_id == scenario.conversation_id,
                    Message.direction == "INBOUND",
                )
            )
            == 1
        )

        receipt = session.scalar(
            select(CustomerMessageIdempotency).where(
                CustomerMessageIdempotency.tenant_id == scenario.tenant_id,
                CustomerMessageIdempotency.operation_namespace == "customer-message",
            )
        )
        assert receipt is not None
        assert receipt.status == "COMPLETED"
        assert receipt.response_status_code == 202

        suppression = session.scalar(
            select(CustomerCommunicationSuppression).where(
                CustomerCommunicationSuppression.tenant_id == scenario.tenant_id,
                CustomerCommunicationSuppression.customer_reference_id
                == scenario.customer_reference_id,
            )
        )
        assert suppression is not None
        assert suppression.source_message_id == stop_message_id
        assert suppression.reason_code == "CUSTOMER_STOP"

        conversation = session.get(Conversation, scenario.conversation_id)
        assert conversation is not None
        assert conversation.status == "OPTED_OUT"
        assert conversation.closed_at is not None

        stop_outbox = session.scalar(
            select(OutboxEvent).where(
                OutboxEvent.tenant_id == scenario.tenant_id,
                OutboxEvent.message_id == stop_message_id,
                OutboxEvent.event_type == "CUSTOMER_CHAT_STOP_RECEIVED",
            )
        )
        assert stop_outbox is not None
        assert stop_outbox.status == "PENDING"

        action = session.scalar(
            select(Action).where(
                Action.tenant_id == scenario.tenant_id,
                Action.conversation_id == scenario.conversation_id,
                Action.action_type == ActionType.OPT_OUT.value,
            )
        )
        assert action is not None
        assert action.status == ActionStatus.PENDING.value
        assert action.authorized_by == "CUSTOMER_EXPLICIT_STOP"
        # Explicit STOP is customer authorization, not provider confirmation.
        customer_stop_authorized_at = action.authorized_at
        assert customer_stop_authorized_at is not None
        assert action.confirmed_at is None
        assert action.authorization_evidence_redacted["explicit_stop"] is True
        assert action.authorization_evidence_redacted["confirmation_source"] == (
            "CUSTOMER_WEB_CHAT_STOP"
        )
        assert action.payload_key_version == 1
        assert action.payload_key_ref == "test-only:key-reference:v1"

        dispatch_outbox = session.scalar(
            select(OutboxEvent).where(
                OutboxEvent.tenant_id == scenario.tenant_id,
                OutboxEvent.action_id == action.id,
                OutboxEvent.event_type == "TMS_ACTION_DISPATCH",
            )
        )
        assert dispatch_outbox is not None
        assert dispatch_outbox.status == "PENDING"
        dispatch_outbox_id = dispatch_outbox.id
        action_id = action.id

        timeline = list(
            session.scalars(
                select(ShipmentTimelineEvent).where(
                    ShipmentTimelineEvent.tenant_id == scenario.tenant_id,
                    ShipmentTimelineEvent.conversation_id == scenario.conversation_id,
                )
            ).all()
        )
        suppression_events = [
            event for event in timeline if event.event_type == "CUSTOMER_COMMUNICATION_SUPPRESSED"
        ]
        assert len(suppression_events) == 1
        assert suppression_events[0].source == "RELAYX"
        assert suppression_events[0].detail_redacted["reason_code"] == "CUSTOMER_STOP"
        assert _tenant_model_rows(session, ActionAttempt, scenario.tenant_id) == []
        assert _tenant_model_rows(session, ActionDispatchPermit, scenario.tenant_id) == []

        # Recreate the fixed privacy handoff after the API-created STOP
        # suppression is durable. The final claim must reject even this exact
        # allowlisted body, not merely generic outbound.
        session.add(
            Message(
                id=handoff_message_id,
                tenant_id=scenario.tenant_id,
                conversation_id=scenario.conversation_id,
                direction="OUTBOUND",
                channel="RELAYX_WEB_CHAT",
                body_redacted=ADDRESS_BLOCKED_HANDOFF_MESSAGES["en"],
                body_ciphertext=None,
                language="en",
                intent=ADDRESS_HANDOFF_MESSAGE_INTENT,
                pii_scrubbed=True,
                display_state="QUEUED",
            )
        )
        session.add(
            OutboxEvent(
                id=handoff_outbox_id,
                tenant_id=scenario.tenant_id,
                action_id=None,
                message_id=handoff_message_id,
                event_type="CUSTOMER_CHAT_OUTBOUND_READY",
                dedupe_key=f"addr01-stop-handoff:{handoff_message_id}",
                payload_reference={"message_id": str(handoff_message_id)},
                status="PENDING",
                attempts=0,
                available_at=datetime.now(UTC),
                fencing_token=0,
            )
        )

    with Session(postgres_engine) as claim_session, claim_session.begin():
        set_tenant_context(claim_session, scenario.tenant_id)
        suppressed_claim = claim_customer_outbound_message(
            claim_session,
            tenant_id=scenario.tenant_id,
            customer_reference_id=scenario.customer_reference_id,
            message_id=handoff_message_id,
            worker_id="m5-addr01-api-stop-handoff-claim",
            now=datetime.now(UTC),
        )
        assert suppressed_claim is None

    with Session(postgres_engine) as verify_session, verify_session.begin():
        set_tenant_context(verify_session, scenario.tenant_id)
        handoff = verify_session.get(Message, handoff_message_id)
        handoff_outbox = verify_session.get(OutboxEvent, handoff_outbox_id)
        assert handoff is not None and handoff.display_state == "QUEUED"
        assert handoff_outbox is not None and handoff_outbox.status == "PENDING"

    # Only this explicit test double is passed to the dispatcher. No TMS client,
    # credential, provider adapter, or network call is constructed.
    executor_calls: list[UUID] = []

    def fake_opt_out_executor(lease):
        executor_calls.append(lease.action_id)
        assert lease.action_id == action_id
        return ActionExecutionResult(
            status=ActionStatus.HUMAN_REVIEW,
            provider_acknowledged=False,
            evidence_redacted={
                "evidence_source": "SENTINEL_FAKE_EXECUTOR",
                "reason_code": "SIMULATED_ONLY",
            },
        )

    dispatch = dispatch_next_action(
        lambda: Session(postgres_engine, expire_on_commit=False),
        scenario.tenant_id,
        worker_id="m5-addr01-fake-opt-out-dispatcher",
        controls=WriteControlSnapshot(
            global_enabled=True,
            dry_run=False,
            tenant_enabled=True,
            allowed_action_types=frozenset({ActionType.OPT_OUT}),
        ),
        executor=fake_opt_out_executor,
        global_writes_enabled=True,
        dry_run=False,
        outbox_id=dispatch_outbox_id,
        now=datetime.now(UTC),
    )
    assert dispatch.status == DispatchRecordStatus.RECORDED.value
    assert dispatch.action_id == action_id
    assert dispatch.action_status is ActionStatus.HUMAN_REVIEW
    assert executor_calls == [action_id]

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        action = session.get(Action, action_id)
        dispatch_outbox = session.get(OutboxEvent, dispatch_outbox_id)
        conversation = session.get(Conversation, scenario.conversation_id)
        assert action is not None and action.status == ActionStatus.HUMAN_REVIEW.value
        # Preserve customer STOP authorization; the fake executor must not
        # manufacture or overwrite provider confirmation.
        assert action.authorized_at == customer_stop_authorized_at
        assert action.confirmed_at is None
        # Before the trusted-adapter patch, the legacy recorder may retain
        # sanitized non-provider metadata; after it, unverified response evidence
        # is discarded entirely. Neither form may contain a positive ACK,
        # provider status, or response hash.
        action_evidence = action.tms_response_redacted or {}
        assert action_evidence.get("provider_acknowledged", False) is False
        assert "provider_status" not in action_evidence
        assert "response_sha256" not in action_evidence
        assert dispatch_outbox is not None and dispatch_outbox.status == "PUBLISHED"
        assert conversation is not None and conversation.status == "OPTED_OUT"
        action_events = list(
            session.scalars(
                select(ShipmentTimelineEvent)
                .where(
                    ShipmentTimelineEvent.tenant_id == scenario.tenant_id,
                    ShipmentTimelineEvent.action_id == action_id,
                )
                .order_by(ShipmentTimelineEvent.occurred_at, ShipmentTimelineEvent.id)
            ).all()
        )
        assert [event.event_type for event in action_events] == [
            "ACTION_ENQUEUED",
            "ACTION_HUMAN_REVIEW",
        ]
        assert all(event.source == "RELAYX" for event in action_events)
        assert all(event.source != "TMS" for event in action_events)
        attempt_ids = list(
            session.scalars(
                select(ActionAttempt.id).where(
                    ActionAttempt.tenant_id == scenario.tenant_id,
                    ActionAttempt.action_id == action_id,
                )
            ).all()
        )
        attempt_events = list(
            session.scalars(
                select(ActionAttemptEvent).where(
                    ActionAttemptEvent.tenant_id == scenario.tenant_id,
                    ActionAttemptEvent.attempt_id.in_(attempt_ids),
                )
            ).all()
        )
        assert attempt_events
        assert all(event.response_hash is None for event in attempt_events)
        assert all(
            (event.evidence_redacted or {}).get("provider_acknowledged") is not True
            for event in attempt_events
        )
        assert (
            session.scalar(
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
            session.scalar(
                select(func.count())
                .select_from(ActionDispatchPermit)
                .where(
                    ActionDispatchPermit.tenant_id == scenario.tenant_id,
                    ActionDispatchPermit.action_id == action_id,
                )
            )
            == 1
        )
        assert executor_calls == [action_id]
