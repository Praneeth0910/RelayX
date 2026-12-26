"""PG16 end-to-end acceptance for the persistent customer web-chat route.

This test exercises the real session/message routes, turn worker, outbound
read-model publication, render acknowledgement, explicit proposal confirmation,
and the accepted Action/Outbox dispatcher with a test-only fake executor.

It deliberately does not construct a production TMS writer, make a provider
request, call an external interpreter, or enable a recurring worker. The app
settings remain TMS_WRITES_ENABLED=false and TMS_DRY_RUN=true. The dispatcher
receives a synthetic live-control snapshot only inside this isolated test, and
its executor is an in-process fake.

A positive fake POST acknowledgement is not delivery completion. The test
requires the conversation to remain ACTION_PENDING (not RESOLVED/RESCUED).
Authoritative TMS GET reconciliation is deliberately not asserted here:
SENTINEL's separate readback persistence interface and ADR-002 UNKNOWN_OUTCOME
correlation requirements remain separate acceptance work.
"""

from __future__ import annotations

import hashlib
import os
import secrets
from datetime import UTC, datetime, timedelta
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
    Conversation,
    CustomerAccessGrant,
    CustomerProposal,
    CustomerReference,
    NdrEvent,
    OutboxEvent,
    Shipment,
    ShipmentTimelineEvent,
    Tenant,
)
from app.db.session import build_engine, set_tenant_context
from app.domain.enums import ActionStatus, ActionType, ConversationStatus
from app.services.actions.dispatcher import (
    ActionExecutionResult,
    DispatchRecordStatus,
)
from app.services.actions.write_controls import WriteControlSnapshot
from app.workers.process_customer_turns import CustomerTurnWorker
from app.workers.process_outbox import dispatch_next_action
from app.workers.publish_customer_chat import publish_customer_outbound_messages
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from tests.support.customer_chat_keys import deterministic_customer_chat_key_providers


@pytest.fixture(scope="module")
def postgres_engine() -> Engine:
    """Use the required PostgreSQL 16 service; never silently skip in required CI."""
    engine = build_engine(get_settings().database_url)
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            version_num = int(connection.execute(text("SHOW server_version_num")).scalar_one())
    except Exception as exc:
        engine.dispose()
        if (
            get_settings().app_env == "test"
            and os.environ.get("RELAYX_REQUIRE_POSTGRES_TESTS") == "1"
        ):
            pytest.fail(f"PostgreSQL 16 customer-chat E2E is required but DB is unavailable: {exc}")
        pytest.skip(f"PostgreSQL customer-chat E2E database unavailable: {exc}")

    if version_num < 160000:
        engine.dispose()
        pytest.fail(f"Customer-chat E2E requires PostgreSQL 16+, found {version_num}")

    yield engine
    engine.dispose()


def _count(session: Session, model, tenant_id) -> int:
    return int(
        session.scalar(
            select(func.count()).select_from(model).where(model.tenant_id == tenant_id)
        )
        or 0
    )


def _seed_active_grant(engine: Engine) -> tuple[UUID, str]:
    """Create one synthetic tenant/shipment/conversation and a real one-time grant."""
    now = datetime.now(UTC)
    tenant_id, brand_id, customer_ref_id = uuid4(), uuid4(), uuid4()
    shipment_id, ndr_id, conversation_id, grant_id = uuid4(), uuid4(), uuid4(), uuid4()
    raw_token = f"relayx-pg16-e2e-{secrets.token_urlsafe(40)}"

    with Session(engine, expire_on_commit=False) as session, session.begin():
        set_tenant_context(session, tenant_id)
        session.add(
            Tenant(
                id=tenant_id,
                name=f"customer-chat-e2e-{tenant_id}",
                tms_secret_ref="secret://pg16-e2e-synthetic-only",
                config={"tms_writes_enabled": True},
            )
        )
        session.flush()
        session.add(
            Brand(
                id=brand_id,
                tenant_id=tenant_id,
                name=f"customer-chat-e2e-brand-{brand_id}",
                allowed_actions=[ActionType.REATTEMPT.value, ActionType.OPT_OUT.value],
                supported_languages=["en", "hi", "hinglish", "ta"],
                config={},
            )
        )
        session.add(
            CustomerReference(
                id=customer_ref_id,
                tenant_id=tenant_id,
                identity_hmac=hashlib.sha512(f"customer:{customer_ref_id}".encode()).digest(),
                encrypted_contact_ref="synthetic://pg16-customer-chat-e2e",
            )
        )
        session.flush()
        session.add(
            Shipment(
                id=shipment_id,
                tenant_id=tenant_id,
                brand_id=brand_id,
                customer_reference_id=customer_ref_id,
                awb_ciphertext=b"synthetic-only-awb-ciphertext",
                awb_lookup_hmac=hashlib.sha512(f"awb:{shipment_id}".encode()).digest(),
                tms_status="NDR",
                currency="INR",
            )
        )
        session.flush()
        session.add(
            NdrEvent(
                id=ndr_id,
                tenant_id=tenant_id,
                shipment_id=shipment_id,
                external_ndr_id=None,
                dedupe_fingerprint=hashlib.sha512(f"ndr:{ndr_id}".encode()).digest(),
                fingerprint_key_version=1,
                reason_code="CUSTOMER_UNAVAILABLE",
                courier_remark_redacted=None,
                attempt_no=1,
                attempted_at=now,
                occurred_at=now,
                source="POLL",
                payload_hash=hashlib.sha512(f"payload:{ndr_id}".encode()).digest(),
            )
        )
        session.flush()
        session.add(
            Conversation(
                id=conversation_id,
                tenant_id=tenant_id,
                shipment_id=shipment_id,
                ndr_event_id=ndr_id,
                status=ConversationStatus.ACTIVE.value,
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
                token_digest=hashlib.sha256(raw_token.encode("utf-8")).digest(),
                status="ACTIVE",
                ttl_seconds=3600,
                expires_at=now + timedelta(hours=1),
                created_at=now,
            )
        )

    return tenant_id, raw_token


def _settings(database_url: str) -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=database_url,
        auth_jwt_secret=SecretStr("test-only-signing-secret-not-for-production-0001"),
        customer_chat_acceptance_enabled=True,
        customer_chat_allowed_origins=["https://testserver"],
        enable_eval_endpoints=False,
        tms_writes_enabled=False,
        tms_dry_run=True,
    )


def _session_factory(engine: Engine):
    return lambda: Session(engine, expire_on_commit=False)


def test_real_customer_routes_to_pg16_action_outbox_and_fake_executor(
    postgres_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Prove the true customer route → worker → confirmation → dispatcher journey."""
    import app.main as main_module

    create_app = main_module.create_app

    tenant_id, raw_token = _seed_active_grant(postgres_engine)
    settings = _settings(get_settings().database_url)

    # The persistent app owns a separate Engine for the lifespan; no connection
    # is shared with the fixture's observer/seed Engine.
    monkeypatch.setattr(
        main_module,
        "build_engine",
        lambda database_url: build_engine(database_url),
    )
    application = create_app(
        settings,
        customer_chat_keys=deterministic_customer_chat_key_providers(),
    )

    with TestClient(application, base_url="https://testserver") as client:
        origin = {"Origin": "https://testserver"}

        exchanged = client.post(
            "/api/v1/customer/session/exchange",
            json={"token": raw_token},
            headers=origin,
        )
        assert exchanged.status_code == 200, exchanged.text

        session_response = client.get("/api/v1/customer/session", headers=origin)
        assert session_response.status_code == 200, session_response.text
        csrf_token = session_response.json()["csrf_token"]
        assert len(csrf_token) >= 32

        local_today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        target_date = local_today + timedelta(days=1)
        if target_date.weekday() == 6:
            target_date += timedelta(days=1)
        canonical_message = f"REATTEMPT {target_date.isoformat()} afternoon"

        queued = client.post(
            "/api/v1/customer/conversation/messages",
            json={"text": canonical_message, "language_hint": "en"},
            headers={
                **origin,
                "X-CSRF-Token": csrf_token,
                "Idempotency-Key": f"customer-message-e2e-{uuid4().hex}",
            },
        )
        assert queued.status_code == 202, queued.text
        assert queued.json()["status"] == "QUEUED"
        inbound_message_id = queued.json()["message_id"]

        class OfflineInterpreter:
            calls = 0

            def interpret(self, **kwargs):
                self.calls += 1
                raise AssertionError("external/customer interpreter must remain offline in M3 E2E")

        offline_interpreter = OfflineInterpreter()
        turn_worker = CustomerTurnWorker(
            persistence=application.state.customer_chat_persistence,
            interpreter=offline_interpreter,
            deterministic_first=True,
        )
        turn_now = datetime.now(UTC)
        turn_completion = turn_worker.run_once(
            tenant_id=tenant_id,
            worker_id="pg16-customer-chat-e2e-turn-worker",
            now=turn_now,
        )
        assert turn_completion is not None
        assert turn_completion.source_message_id == inbound_message_id
        assert turn_completion.proposal_id is not None
        assert turn_completion.decision_kind == "AWAIT_CUSTOMER_CONFIRMATION"
        assert offline_interpreter.calls == 0

        published = publish_customer_outbound_messages(
            application.state.customer_chat_worker_session_factory,
            tenant_id,
            worker_id="pg16-customer-chat-e2e-publisher",
            now=datetime.now(UTC) + timedelta(seconds=1),
        )
        assert published == 1

        conversation_response = client.get(
            "/api/v1/customer/conversation",
            headers=origin,
        )
        assert conversation_response.status_code == 200, conversation_response.text
        conversation_payload = conversation_response.json()
        proposal = conversation_payload["conversation"]["pending_proposal"]
        assert proposal is not None
        assert proposal["proposal_id"] == str(turn_completion.proposal_id)

        outbound = [
            item
            for item in conversation_payload["messages"]
            if item["direction"] == "OUTBOUND" and item["display_state"] == "AVAILABLE"
        ]
        assert len(outbound) == 1
        outbound_message_id = outbound[0]["id"]

        # The read above represents the real authenticated renderable projection.
        # Only now does the test exercise the browser's explicit render ACK.
        csrf_token = client.get("/api/v1/customer/session", headers=origin).json()["csrf_token"]
        render_ack = client.post(
            f"/api/v1/customer/conversation/messages/{outbound_message_id}/render-ack",
            headers={
                **origin,
                "X-CSRF-Token": csrf_token,
                "Idempotency-Key": f"render-ack-e2e-{uuid4().hex}",
            },
        )
        assert render_ack.status_code == 200, render_ack.text
        assert render_ack.json()["status"] == "DISPLAYED"

        rendered_conversation = client.get(
            "/api/v1/customer/conversation",
            headers=origin,
        )
        assert rendered_conversation.status_code == 200, rendered_conversation.text
        rendered_outbound = next(
            item
            for item in rendered_conversation.json()["messages"]
            if item["id"] == outbound_message_id
        )
        assert rendered_outbound["display_state"] == "DISPLAYED"

        # A pending proposal is not an Action: no dispatchable intent exists
        # until the customer's separate, CSRF-protected confirmation POST.
        with Session(postgres_engine) as observer, observer.begin():
            set_tenant_context(observer, tenant_id)
            assert _count(observer, Action, tenant_id) == 0
            pending = observer.get(CustomerProposal, turn_completion.proposal_id)
            assert pending is not None and pending.status == "PENDING"
            assert _count(observer, ActionAttempt, tenant_id) == 0
            assert _count(observer, ActionDispatchPermit, tenant_id) == 0

        csrf_token = client.get("/api/v1/customer/session", headers=origin).json()["csrf_token"]
        confirmation = client.post(
            f"/api/v1/customer/conversation/proposals/{proposal['proposal_id']}/confirm",
            headers={
                **origin,
                "X-CSRF-Token": csrf_token,
                "Idempotency-Key": f"proposal-confirm-e2e-{uuid4().hex}",
            },
        )
        assert confirmation.status_code == 200, confirmation.text
        assert confirmation.json()["status"] == "CONFIRMED"
        assert confirmation.json()["proposal_id"] == proposal["proposal_id"]

        with Session(postgres_engine) as observer, observer.begin():
            set_tenant_context(observer, tenant_id)
            confirmed = observer.get(CustomerProposal, turn_completion.proposal_id)
            assert confirmed is not None and confirmed.status == "CONFIRMED"
            assert confirmed.action_id is not None
            action_id = confirmed.action_id
            action = observer.get(Action, action_id)
            assert action is not None
            assert action.action_type == ActionType.REATTEMPT.value
            assert action.status == ActionStatus.PENDING.value
            assert action.conversation_id is not None
            action_conversation_id = action.conversation_id
            outboxes = list(
                observer.scalars(
                    select(OutboxEvent).where(
                        OutboxEvent.tenant_id == tenant_id,
                        OutboxEvent.action_id == action_id,
                        OutboxEvent.event_type == "TMS_ACTION_DISPATCH",
                    )
                ).all()
            )
            assert len(outboxes) == 1
            assert outboxes[0].status == "PENDING"
            assert _count(observer, ActionAttempt, tenant_id) == 0
            assert _count(observer, ActionDispatchPermit, tenant_id) == 0
            conversation = observer.get(Conversation, action.conversation_id)
            assert conversation is not None
            assert conversation.status == ConversationStatus.ACTION_PENDING.value
            action_outbox_id = outboxes[0].id

        live_test_controls = WriteControlSnapshot(
            global_enabled=True,
            dry_run=False,
            tenant_enabled=True,
            allowed_action_types=frozenset({ActionType.REATTEMPT}),
        )

        def fake_executor(lease) -> ActionExecutionResult:
            # Independent connection proves that the fenced claim and one-shot
            # permit were committed before the executor boundary was entered.
            with Session(postgres_engine) as observer, observer.begin():
                set_tenant_context(observer, lease.tenant_id)
                action = observer.get(Action, lease.action_id)
                attempts = list(
                    observer.scalars(
                        select(ActionAttempt).where(
                            ActionAttempt.tenant_id == lease.tenant_id,
                            ActionAttempt.action_id == lease.action_id,
                        )
                    ).all()
                )
                permits = list(
                    observer.scalars(
                        select(ActionDispatchPermit).where(
                            ActionDispatchPermit.tenant_id == lease.tenant_id,
                            ActionDispatchPermit.action_id == lease.action_id,
                        )
                    ).all()
                )
                assert action is not None
                assert action.status == ActionStatus.DISPATCHING.value
                assert len(attempts) == 1
                assert attempts[0].fencing_token == lease.fencing_token
                assert len(permits) == 1
                assert permits[0].outbox_id == lease.outbox_id
                assert permits[0].action_version == lease.action_version

            return ActionExecutionResult(
                status=ActionStatus.ACCEPTED,
                provider_acknowledged=True,
                response_hash=b"e" * 64,
                evidence_redacted={"provider_status": "REATTEMPT_SCHEDULED"},
            )

        dispatch_result = dispatch_next_action(
            application.state.customer_chat_worker_session_factory,
            tenant_id,
            worker_id="pg16-customer-chat-e2e-fake-dispatcher",
            controls=live_test_controls,
            executor=fake_executor,
            global_writes_enabled=True,
            dry_run=False,
        )
        assert dispatch_result.status == DispatchRecordStatus.RECORDED.value
        assert dispatch_result.action_id == action_id
        assert dispatch_result.action_status is ActionStatus.ACCEPTED

        with Session(postgres_engine) as observer, observer.begin():
            set_tenant_context(observer, tenant_id)
            final_action = observer.get(Action, action_id)
            final_outbox = observer.get(OutboxEvent, action_outbox_id)
            final_conversation = observer.get(Conversation, action_conversation_id)
            assert final_action is not None and final_action.status == ActionStatus.ACCEPTED.value
            assert final_outbox is not None and final_outbox.status == "PUBLISHED"
            assert _count(observer, ActionAttempt, tenant_id) == 1
            assert _count(observer, ActionDispatchPermit, tenant_id) == 1
            assert _count(observer, ActionAttemptEvent, tenant_id) == 1
            assert final_conversation is not None
            assert final_conversation.status == ConversationStatus.ACTION_PENDING.value
            timeline = list(
                observer.scalars(
                    select(ShipmentTimelineEvent)
                    .where(
                        ShipmentTimelineEvent.tenant_id == tenant_id,
                        ShipmentTimelineEvent.action_id == action_id,
                    )
                    .order_by(ShipmentTimelineEvent.occurred_at, ShipmentTimelineEvent.id)
                ).all()
            )
            assert [item.event_type for item in timeline] == [
                "ACTION_ENQUEUED",
                "REATTEMPT_ACCEPTED",
            ]
            assert timeline[-1].source == "TMS"
            assert timeline[-1].detail_redacted["provider_status"] == "REATTEMPT_SCHEDULED"
