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
import os
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from app.core.config import Settings, get_settings
from app.db.models import (
    Action,
    ActionAttempt,
    ActionAttemptEvent,
    ActionDispatchPermit,
    Brand,
    ConsentRecord,
    Conversation,
    CustomerAccessGrant,
    CustomerCommunicationSuppression,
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
from app.db.session import build_engine, set_tenant_context
from app.domain.enums import ActionStatus, ActionType
from app.main import create_app
from app.services.actions.dispatcher import (
    ActionExecutionResult,
    DispatchRecordStatus,
)
from app.services.actions.write_controls import WriteControlSnapshot
from app.workers.entrypoints import publish_customer_messages_once
from app.workers.process_customer_turns import CustomerTurnWorker
from app.workers.process_outbox import dispatch_next_action
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from tests.support.customer_chat_keys import deterministic_customer_chat_key_providers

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


def _seed_active_customer_grant(engine: Engine) -> CustomerScenario:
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
                identity_hmac=hashlib.sha512(
                    f"synthetic-customer-{customer_reference_id}".encode()
                ).digest(),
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
            assert proposal.confirmed_at is not None
            customer_confirmed_at = proposal.confirmed_at
            assert proposal.action_id is not None
            action_id = proposal.action_id
            action = session.get(Action, action_id)
            assert action is not None
            assert action.action_type == ActionType.REATTEMPT.value
            assert action.status == ActionStatus.PENDING.value
            assert action.authorized_at == customer_confirmed_at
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
            proposal = session.get(CustomerProposal, proposal_id)
            action = session.get(Action, action_id)
            outbox = session.get(OutboxEvent, outbox_id)
            conversation = session.get(Conversation, scenario.conversation_id)
            shipment = session.get(Shipment, scenario.shipment_id)
            assert proposal is not None
            assert proposal.confirmed_at == customer_confirmed_at
            assert action is not None
            assert action.status == ActionStatus.HUMAN_REVIEW.value
            assert action.authorized_at == proposal.confirmed_at
            assert action.confirmed_at is None
            assert action.tms_response_redacted is None
            assert outbox is not None and outbox.status == "PUBLISHED"
            assert conversation is not None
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
            unverified = attempt_events[0]
            assert unverified.event_type == "EXECUTOR_RESULT_UNVERIFIED"
            assert unverified.http_status is None
            assert unverified.response_hash is None
            assert unverified.evidence_redacted == {
                "evidence_source": "UNVERIFIED_EXECUTOR",
                "reason_code": "EXECUTOR_RESULT_NOT_PROVIDER_VERIFIED",
                "result_status": ActionStatus.HUMAN_REVIEW.value,
                "provider_acknowledged": False,
                "definitive_rejection": False,
            }
            timeline = list(
                session.scalars(
                    select(ShipmentTimelineEvent).where(
                        ShipmentTimelineEvent.tenant_id == scenario.tenant_id,
                        ShipmentTimelineEvent.conversation_id == scenario.conversation_id,
                        ShipmentTimelineEvent.action_id == action_id,
                    )
                ).all()
            )
            assert any(
                event.source == "RELAYX"
                and event.event_type == "REATTEMPT_HUMAN_REVIEW"
                for event in timeline
            )
            assert not any(event.source == "TMS" for event in timeline)
            assert not any(
                event.event_type == "REATTEMPT_ACCEPTED" for event in timeline
            )
            assert not any(
                event.event_type in ACTIONABLE_DELIVERY_EVENTS for event in timeline
            )
            assert _tenant_count(session, ActionDispatchPermit, scenario.tenant_id) == 1
            assert _tenant_count(session, ActionAttempt, scenario.tenant_id) == 1
            assert offline_interpreter.calls == 0
