"""PostgreSQL 16 security, race and HTTP evaluation tests for M3.

The suite exercises trusted persistence, the durable Action dispatcher and the
read-only evaluation HTTP route using synthetic NDR data. The separate
customer-chat dispatch E2E owns the test-only fake-executor journey.
No TMS writer or external provider is invoked.
"""

from __future__ import annotations

import hashlib
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from threading import Event, local
from uuid import UUID, uuid4

import pytest
from app.api.routes.evaluation import EvaluationTrustedContext
from app.core.config import Settings, get_settings
from app.db.customer_runtime import CustomerChatRuntime, build_customer_chat_runtime
from app.db.evaluation_persistence import (
    EvaluationPersistenceError,
    TrustedEvaluationIdentity,
)
from app.db.models import (
    Action,
    ActionAttempt,
    ActionAttemptEvent,
    ActionDispatchPermit,
    AuditEvent,
    Brand,
    Conversation,
    CustomerCommunicationSuppression,
    CustomerProposal,
    CustomerReference,
    Message,
    NdrEvent,
    OutboxEvent,
    Shipment,
    ShipmentTimelineEvent,
    Tenant,
)
from app.db.session import build_engine, set_tenant_context
from app.domain.enums import ActionStatus, ActionType, ConversationStatus
from app.integrations.tms.schemas import TmsNdrPage, TmsNdrRecord
from app.main import create_app
from app.services.actions.dispatcher import (
    ActionExecutionResult,
    ActionIntentError,
    DispatchClaimStatus,
    claim_next_action,
)
from app.services.actions.evaluation_dispatcher import DurableEvaluationActionDispatcher
from app.services.actions.write_controls import WriteControlSnapshot
from app.workers.process_outbox import dispatch_next_action
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import event, func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from tests.support.customer_chat_keys import deterministic_customer_chat_key_providers


@dataclass(frozen=True, slots=True)
class EvaluationScenario:
    tenant_id: UUID
    brand_id: UUID
    customer_reference_id: UUID
    shipment_ids: tuple[UUID, UUID]
    ndr_event_ids: tuple[UUID, UUID]
    conversation_ids: tuple[UUID, UUID]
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
            pytest.fail(f"PostgreSQL 16 evaluation tests are required but DB is unavailable: {exc}")
        pytest.skip(f"PostgreSQL evaluation test database unavailable: {exc}")

    with engine.connect() as connection:
        version_num = int(connection.execute(text("SHOW server_version_num")).scalar_one())
    if version_num < 160000:
        engine.dispose()
        pytest.fail(f"M3 evaluation security tests require PostgreSQL 16+, found {version_num}")

    yield engine
    engine.dispose()


@pytest.fixture
def scenario(postgres_engine: Engine) -> EvaluationScenario:
    now = datetime.now(UTC).replace(microsecond=0)
    tenant_id, brand_id, customer_reference_id = uuid4(), uuid4(), uuid4()
    shipment_ids = (uuid4(), uuid4())
    ndr_event_ids = (uuid4(), uuid4())
    conversation_ids = (uuid4(), uuid4())

    with Session(postgres_engine, expire_on_commit=False) as db, db.begin():
        set_tenant_context(db, tenant_id)
        db.add(
            Tenant(
                id=tenant_id,
                name=f"m3-eval-tenant-{tenant_id}",
                tms_secret_ref="secret://m3-eval-test-only",
                config={"tms_writes_enabled": True},
            )
        )
        db.flush()
        db.add(
            Brand(
                id=brand_id,
                tenant_id=tenant_id,
                name=f"m3-eval-brand-{brand_id}",
                allowed_actions=[ActionType.REATTEMPT.value, ActionType.OPT_OUT.value],
                supported_languages=["en", "hi", "hinglish", "ta"],
                config={},
            )
        )
        db.add(
            CustomerReference(
                id=customer_reference_id,
                tenant_id=tenant_id,
                identity_hmac=hashlib.sha512(uuid4().bytes).digest(),
                encrypted_contact_ref="synthetic://m3-evaluation-customer",
            )
        )
        db.flush()

        for index in range(2):
            db.add(
                Shipment(
                    id=shipment_ids[index],
                    tenant_id=tenant_id,
                    brand_id=brand_id,
                    customer_reference_id=customer_reference_id,
                    awb_ciphertext=b"m3-synthetic-awb-ciphertext",
                    awb_lookup_hmac=hashlib.sha512(uuid4().bytes).digest(),
                    tms_status="NDR",
                    currency="INR",
                )
            )
            db.flush()
            db.add(
                NdrEvent(
                    id=ndr_event_ids[index],
                    tenant_id=tenant_id,
                    shipment_id=shipment_ids[index],
                    external_ndr_id=None,
                    dedupe_fingerprint=hashlib.sha512(uuid4().bytes).digest(),
                    fingerprint_key_version=1,
                    reason_code="CUSTOMER_UNAVAILABLE",
                    courier_remark_redacted=None,
                    attempt_no=1,
                    attempted_at=now,
                    occurred_at=now,
                    source="POLL",
                    payload_hash=hashlib.sha512(uuid4().bytes).digest(),
                )
            )
            db.flush()
            db.add(
                Conversation(
                    id=conversation_ids[index],
                    tenant_id=tenant_id,
                    shipment_id=shipment_ids[index],
                    ndr_event_id=ndr_event_ids[index],
                    status=ConversationStatus.ACTIVE.value,
                    language="en",
                    script="LATIN",
                    reminder_count=0,
                    started_at=now,
                )
            )

    runtime = build_customer_chat_runtime(
        postgres_engine,
        keys=deterministic_customer_chat_key_providers(),
    )
    return EvaluationScenario(
        tenant_id=tenant_id,
        brand_id=brand_id,
        customer_reference_id=customer_reference_id,
        shipment_ids=shipment_ids,
        ndr_event_ids=ndr_event_ids,
        conversation_ids=conversation_ids,
        runtime=runtime,
        now=now,
    )


def _identity(
    scenario: EvaluationScenario,
    index: int = 0,
    allowed_action_types: frozenset[ActionType] | None = None,
) -> TrustedEvaluationIdentity:
    return TrustedEvaluationIdentity(
        tenant_id=scenario.tenant_id,
        customer_reference_id=scenario.customer_reference_id,
        brand_id=scenario.brand_id,
        shipment_id=scenario.shipment_ids[index],
        conversation_id=scenario.conversation_ids[index],
        allowed_action_types=(
            allowed_action_types
            if allowed_action_types is not None
            else frozenset({ActionType.REATTEMPT})
        ),
        tenant_writes_enabled=True,
    )


def _reattempt_date(now: datetime) -> date:
    candidate = now.date() + timedelta(days=1)
    if candidate.weekday() == 6:
        candidate += timedelta(days=1)
    return candidate


def _record_proposal(
    scenario: EvaluationScenario,
    *,
    index: int = 0,
    proposal_id: UUID | None = None,
):
    proposal_id = proposal_id or uuid4()
    receipt = scenario.runtime.evaluation_persistence.record_reattempt_proposal(
        identity=_identity(scenario, index),
        proposal_id=proposal_id,
        source_message_id=uuid4(),
        payload={"date": _reattempt_date(scenario.now).isoformat(), "slot": "afternoon"},
        message_redacted="Please arrange another delivery attempt.",
        now=scenario.now,
    )
    return proposal_id, receipt


def _confirm(scenario: EvaluationScenario, proposal_id: UUID, *, index: int = 0):
    return scenario.runtime.evaluation_persistence.confirm_reattempt_proposal(
        identity=_identity(scenario, index),
        proposal_id=proposal_id,
        request_id=f"m3-confirm-{uuid4()}",
        now=scenario.now + timedelta(seconds=1),
    )


def _count(db: Session, model, tenant_id: UUID, **filters) -> int:
    statement = select(func.count()).select_from(model).where(model.tenant_id == tenant_id)
    for name, value in filters.items():
        statement = statement.where(getattr(model, name) == value)
    return int(db.scalar(statement) or 0)


def _live_controls() -> WriteControlSnapshot:
    return WriteControlSnapshot(
        global_enabled=True,
        dry_run=False,
        tenant_enabled=True,
        allowed_action_types=frozenset({ActionType.REATTEMPT}),
    )


def _session_factory(engine: Engine):
    return lambda: Session(engine, expire_on_commit=False)


def _fake_evaluation_dispatcher(
    scenario: EvaluationScenario,
    executor,
) -> DurableEvaluationActionDispatcher:
    return DurableEvaluationActionDispatcher(
        persistence=scenario.runtime.evaluation_persistence,
        session_factory=_session_factory(scenario.runtime.persistence._engine),
        payload_decryptor=lambda *_args: b"not-used-by-fake-executor",
        awb_resolver=lambda *_args: "synthetic-awb-not-used",
        writer_factory=lambda *_args, **_kwargs: pytest.fail(
            "The PostgreSQL evaluation test must never construct a TMS writer."
        ),
        controls_resolver=lambda *_args: WriteControlSnapshot(
            global_enabled=False,
            dry_run=True,
            tenant_enabled=False,
            allowed_action_types=frozenset(),
        ),
        global_writes_enabled=False,
        dry_run=True,
        worker_id="evaluation-api-test",
        executor_factory=lambda: executor,
    )


def _queue_outbound_message(
    scenario: EvaluationScenario,
    *,
    index: int,
    message_id: UUID | None = None,
) -> tuple[UUID, UUID]:
    message_id = message_id or uuid4()
    outbox_id = uuid4()
    with Session(scenario.runtime.persistence._engine, expire_on_commit=False) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        db.add(
            Message(
                id=message_id,
                tenant_id=scenario.tenant_id,
                conversation_id=scenario.conversation_ids[index],
                direction="OUTBOUND",
                channel="RELAYX_WEB_CHAT",
                body_redacted="Synthetic queued delivery update.",
                body_ciphertext=None,
                language="en",
                intent="DELIVERY_UPDATE",
                display_state="QUEUED",
                pii_scrubbed=True,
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
                dedupe_key=f"m3-eval-outbound-{uuid4()}",
                payload_reference={"message_id": str(message_id)},
                status="PENDING",
                attempts=0,
                available_at=scenario.now,
                fencing_token=0,
            )
        )
    return message_id, outbox_id


def test_pending_proposal_has_no_action_until_explicit_confirmation_and_replays_stably(
    postgres_engine: Engine,
    scenario: EvaluationScenario,
) -> None:
    proposal_id, first = _record_proposal(scenario)
    assert first.status == "PENDING"
    assert first.replayed is False

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        proposal = db.get(CustomerProposal, proposal_id)
        assert proposal is not None and proposal.status == "PENDING"
        assert _count(db, Action, scenario.tenant_id) == 0
        assert _count(db, OutboxEvent, scenario.tenant_id, event_type="TMS_ACTION_DISPATCH") == 0

    same_replay = scenario.runtime.evaluation_persistence.record_reattempt_proposal(
        identity=_identity(scenario),
        proposal_id=proposal_id,
        source_message_id=uuid4(),
        payload={"date": _reattempt_date(scenario.now).isoformat(), "slot": "afternoon"},
        message_redacted="Please arrange another delivery attempt.",
        now=scenario.now,
    )
    assert same_replay.replayed is True
    with pytest.raises(EvaluationPersistenceError, match="proposal replay conflicts"):
        scenario.runtime.evaluation_persistence.record_reattempt_proposal(
            identity=_identity(scenario),
            proposal_id=proposal_id,
            source_message_id=uuid4(),
            payload={
                "date": (_reattempt_date(scenario.now) + timedelta(days=1)).isoformat(),
                "slot": "evening",
            },
            message_redacted="Changed proposal payload.",
            now=scenario.now,
        )

    confirmed = _confirm(scenario, proposal_id)
    replayed = scenario.runtime.evaluation_persistence.confirm_reattempt_proposal(
        identity=_identity(scenario),
        proposal_id=proposal_id,
        request_id="same-proposal-replay",
        now=scenario.now + timedelta(seconds=2),
    )
    assert confirmed.action_id == replayed.action_id
    assert confirmed.outbox_id == replayed.outbox_id
    assert confirmed.replayed is False
    assert replayed.replayed is True

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        proposal = db.get(CustomerProposal, proposal_id)
        action = db.get(Action, confirmed.action_id)
        outbox = db.get(OutboxEvent, confirmed.outbox_id)
        assert proposal is not None and proposal.status == "CONFIRMED"
        assert proposal.action_id == confirmed.action_id
        assert action is not None and action.status == ActionStatus.PENDING.value
        assert action.action_type == ActionType.REATTEMPT.value
        assert outbox is not None and outbox.event_type == "TMS_ACTION_DISPATCH"
        assert outbox.action_id == action.id and outbox.status == "PENDING"
        assert _count(db, Action, scenario.tenant_id) == 1
        assert _count(db, OutboxEvent, scenario.tenant_id, event_type="TMS_ACTION_DISPATCH") == 1
        assert _count(db, ActionAttempt, scenario.tenant_id, action_id=action.id) == 0
        assert _count(db, ActionDispatchPermit, scenario.tenant_id, action_id=action.id) == 0


def test_stop_suppresses_two_shipments_cancels_queued_work_and_emits_one_local_only_event(
    postgres_engine: Engine,
    scenario: EvaluationScenario,
) -> None:
    proposal_a, _ = _record_proposal(scenario, index=0)
    proposal_b, _ = _record_proposal(scenario, index=1)
    confirmation = _confirm(scenario, proposal_a, index=0)
    message_a, outbound_a = _queue_outbound_message(scenario, index=0)
    message_b, outbound_b = _queue_outbound_message(scenario, index=1)

    stop_receipt = scenario.runtime.evaluation_persistence.record_stop(
        identity=_identity(scenario, index=1),
        now=scenario.now + timedelta(seconds=3),
    )
    duplicate_stop = scenario.runtime.evaluation_persistence.record_stop(
        identity=_identity(scenario, index=0),
        now=scenario.now + timedelta(seconds=4),
    )
    assert stop_receipt.suppressed is True and stop_receipt.replayed is False
    assert confirmation.action_id in stop_receipt.cancelled_action_ids
    assert duplicate_stop.suppressed is True and duplicate_stop.replayed is True

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        assert (
            _count(
                db,
                CustomerCommunicationSuppression,
                scenario.tenant_id,
                customer_reference_id=scenario.customer_reference_id,
            )
            == 1
        )
        conversations = list(
            db.scalars(
                select(Conversation).where(
                    Conversation.tenant_id == scenario.tenant_id,
                    Conversation.id.in_(scenario.conversation_ids),
                )
            ).all()
        )
        assert len(conversations) == 2
        assert {row.status for row in conversations} == {ConversationStatus.OPTED_OUT.value}

        proposal_a_row = db.get(CustomerProposal, proposal_a)
        proposal_b_row = db.get(CustomerProposal, proposal_b)
        assert proposal_a_row is not None and proposal_a_row.status == "CONFIRMED"
        assert proposal_b_row is not None and proposal_b_row.status == "CANCELLED"

        reattempt_action = db.get(Action, confirmation.action_id)
        assert reattempt_action is not None
        assert reattempt_action.status == ActionStatus.CANCELLED.value
        tms_outbox = db.get(OutboxEvent, confirmation.outbox_id)
        assert tms_outbox is not None and tms_outbox.event_type == "TMS_ACTION_DISPATCH"

        for message_id, outbox_id in ((message_a, outbound_a), (message_b, outbound_b)):
            message = db.get(Message, message_id)
            outbound = db.get(OutboxEvent, outbox_id)
            assert message is not None and message.display_state == "SUPPRESSED"
            assert outbound is not None and outbound.status == "CANCELLED"

        local_actions = list(
            db.scalars(
                select(Action).where(
                    Action.tenant_id == scenario.tenant_id,
                    Action.action_type == ActionType.OPT_OUT.value,
                )
            ).all()
        )
        assert len(local_actions) == 1
        local_action = local_actions[0]
        assert local_action.status == ActionStatus.CANCELLED.value
        assert local_action.authorization_evidence_redacted["local_suppression_only"] is True
        local_events = list(
            db.scalars(
                select(OutboxEvent).where(
                    OutboxEvent.tenant_id == scenario.tenant_id,
                    OutboxEvent.action_id == local_action.id,
                )
            ).all()
        )
        assert len(local_events) == 1
        local_event = local_events[0]
        local_event_id = local_event.id
        assert local_event.event_type == "CUSTOMER_STOP_SUPPRESSION_RECORDED"
        assert local_event.status == "PUBLISHED"
        assert _count(db, OutboxEvent, scenario.tenant_id, event_type="TMS_ACTION_DISPATCH") == 1
        assert _count(db, ActionAttempt, scenario.tenant_id, action_id=local_action.id) == 0
        assert _count(db, ActionDispatchPermit, scenario.tenant_id, action_id=local_action.id) == 0

    # The local STOP audit event is not a TMS-dispatch aggregate and is not claimable.
    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        local_claim = claim_next_action(
            db,
            scenario.tenant_id,
            worker_id="m3-local-stop-claim-test",
            controls=_live_controls(),
            global_writes_enabled=True,
            dry_run=False,
            outbox_id=local_event_id,
            now=scenario.now + timedelta(seconds=5),
        )
        assert local_claim.status is DispatchClaimStatus.EMPTY

    # A TMS reattempt event left pending by STOP is seen as cancelled before
    # a new Attempt or Permit can be created.
    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        cancelled_claim = claim_next_action(
            db,
            scenario.tenant_id,
            worker_id="m3-stop-cancelled-action-test",
            controls=_live_controls(),
            global_writes_enabled=True,
            dry_run=False,
            outbox_id=confirmation.outbox_id,
            now=scenario.now + timedelta(seconds=6),
        )
        assert cancelled_claim.status is DispatchClaimStatus.ACTION_NOT_READY

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        tms_outbox = db.get(OutboxEvent, confirmation.outbox_id)
        local_event_after = db.get(OutboxEvent, local_event_id)
        assert tms_outbox is not None and tms_outbox.status == "CANCELLED"
        assert local_event_after is not None and local_event_after.status == "PUBLISHED"
        assert _count(db, ActionAttempt, scenario.tenant_id) == 0
        assert _count(db, ActionDispatchPermit, scenario.tenant_id) == 0


def test_stop_audit_preserves_retry_scheduled_previous_action_status(
    postgres_engine: Engine,
    scenario: EvaluationScenario,
) -> None:
    proposal_id, _ = _record_proposal(scenario)
    confirmation = _confirm(scenario, proposal_id)

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        action = db.get(Action, confirmation.action_id)
        assert action is not None and action.status == ActionStatus.PENDING.value
        action.status = ActionStatus.RETRY_SCHEDULED.value

    stop_receipt = scenario.runtime.evaluation_persistence.record_stop(
        identity=_identity(scenario, index=1),
        now=scenario.now + timedelta(seconds=2),
    )
    assert confirmation.action_id in stop_receipt.cancelled_action_ids

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        audit = db.scalar(
            select(AuditEvent).where(
                AuditEvent.tenant_id == scenario.tenant_id,
                AuditEvent.entity_type == "ACTION",
                AuditEvent.entity_id == confirmation.action_id,
                AuditEvent.event_type == "ACTION_CANCELLED_BY_CUSTOMER_STOP",
            )
        )
        assert audit is not None
        assert audit.before_redacted == {"status": ActionStatus.RETRY_SCHEDULED.value}
        assert audit.after_redacted == {"status": ActionStatus.CANCELLED.value}


def test_stop_first_rejects_later_proposal_and_confirmation(
    postgres_engine: Engine,
    scenario: EvaluationScenario,
) -> None:
    proposal_id, _ = _record_proposal(scenario)
    scenario.runtime.evaluation_persistence.record_stop(
        identity=_identity(scenario),
        now=scenario.now + timedelta(seconds=1),
    )

    with pytest.raises(EvaluationPersistenceError, match="no longer pending"):
        scenario.runtime.evaluation_persistence.confirm_reattempt_proposal(
            identity=_identity(scenario),
            proposal_id=proposal_id,
            request_id="confirmation-after-stop",
            now=scenario.now + timedelta(seconds=2),
        )
    with pytest.raises(EvaluationPersistenceError, match="permanently suppressed"):
        scenario.runtime.evaluation_persistence.record_reattempt_proposal(
            identity=_identity(scenario),
            proposal_id=uuid4(),
            source_message_id=uuid4(),
            payload={"date": _reattempt_date(scenario.now).isoformat(), "slot": "afternoon"},
            message_redacted="A new proposal after STOP.",
            now=scenario.now + timedelta(seconds=3),
        )

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        assert _count(db, Action, scenario.tenant_id, action_type=ActionType.REATTEMPT.value) == 0
        proposal = db.get(CustomerProposal, proposal_id)
        assert proposal is not None and proposal.status == "CANCELLED"


def test_dispatcher_claim_commits_before_executor_but_fake_ack_is_non_authoritative(
    postgres_engine: Engine,
    scenario: EvaluationScenario,
) -> None:
    proposal_id, _ = _record_proposal(scenario)
    observation: list[tuple[str, int, int, str]] = []
    response_digest = hashlib.sha256(b"m3-synthetic-accepted-response").hexdigest()

    def fake_executor(lease):
        with Session(postgres_engine) as observer, observer.begin():
            set_tenant_context(observer, scenario.tenant_id)
            action = observer.get(Action, lease.action_id)
            outbox = observer.get(OutboxEvent, lease.outbox_id)
            assert action is not None and action.status == ActionStatus.DISPATCHING.value
            assert outbox is not None and outbox.status == "LEASED"
            assert outbox.lease_owner == lease.worker_id
            assert outbox.fencing_token == lease.fencing_token
            attempt_count = _count(
                observer, ActionAttempt, scenario.tenant_id, action_id=lease.action_id
            )
            permit_count = _count(
                observer, ActionDispatchPermit, scenario.tenant_id, action_id=lease.action_id
            )
            assert attempt_count == 1 and permit_count == 1
            observation.append((action.status, attempt_count, permit_count, outbox.status))

        return ActionExecutionResult(
            status=ActionStatus.ACCEPTED,
            provider_acknowledged=True,
            response_hash=response_digest.encode("ascii"),
            evidence_redacted={
                "provider_status": "REATTEMPT_SCHEDULED",
                "next_attempt_date": _reattempt_date(scenario.now).isoformat(),
                "next_attempt_slot": "afternoon",
                "response_sha256": response_digest,
            },
        )

    dispatcher = _fake_evaluation_dispatcher(scenario, fake_executor)
    result = dispatcher.confirm_reattempt_proposal(
        trusted_context=_identity(scenario),
        proposal_id=proposal_id,
        request_id="m3-confirm-fake-ack-unverified",
        now=scenario.now + timedelta(seconds=1),
    )

    assert observation == [("DISPATCHING", 1, 1, "LEASED")]
    assert result.status is ActionStatus.HUMAN_REVIEW
    assert result.acknowledged is False

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        action = db.get(Action, result.action_id)
        outbox = db.get(OutboxEvent, result.outbox_id)
        assert action is not None and action.status == ActionStatus.HUMAN_REVIEW.value
        proposal = db.get(CustomerProposal, proposal_id)
        assert proposal is not None and proposal.confirmed_at is not None
        assert action.authorized_at == proposal.confirmed_at
        assert action.confirmed_at is None
        assert action.tms_response_redacted is None
        assert outbox is not None and outbox.status == "PUBLISHED"
        assert _count(db, ActionAttempt, scenario.tenant_id, action_id=result.action_id) == 1
        assert _count(db, ActionDispatchPermit, scenario.tenant_id, action_id=result.action_id) == 1

        attempt = db.scalar(
            select(ActionAttempt).where(
                ActionAttempt.tenant_id == scenario.tenant_id,
                ActionAttempt.action_id == result.action_id,
            )
        )
        assert attempt is not None
        attempt_event = db.scalar(
            select(ActionAttemptEvent).where(
                ActionAttemptEvent.tenant_id == scenario.tenant_id,
                ActionAttemptEvent.attempt_id == attempt.id,
            )
        )
        assert attempt_event is not None
        assert attempt_event.event_type == "EXECUTOR_RESULT_UNVERIFIED"
        assert attempt_event.response_hash is None
        assert attempt_event.evidence_redacted == {
            "evidence_source": "UNVERIFIED_EXECUTOR",
            "reason_code": "EXECUTOR_RESULT_NOT_PROVIDER_VERIFIED",
            "result_status": ActionStatus.HUMAN_REVIEW.value,
            "provider_acknowledged": False,
            "definitive_rejection": False,
        }

        timeline = list(
            db.scalars(
                select(ShipmentTimelineEvent).where(
                    ShipmentTimelineEvent.tenant_id == scenario.tenant_id,
                    ShipmentTimelineEvent.action_id == result.action_id,
                )
            ).all()
        )
        assert {row.event_type for row in timeline} == {
            "ACTION_ENQUEUED",
            "REATTEMPT_HUMAN_REVIEW",
        }
        assert len(timeline) == 2
        enqueue_event = next(row for row in timeline if row.event_type == "ACTION_ENQUEUED")
        review_event = next(row for row in timeline if row.event_type == "REATTEMPT_HUMAN_REVIEW")
        assert enqueue_event.source == "RELAYX"
        assert review_event.source == "RELAYX"
        assert "provider_status" not in review_event.detail_redacted
        assert "next_attempt_date" not in review_event.detail_redacted
        assert "next_attempt_slot" not in review_event.detail_redacted


def test_unknown_fake_executor_outcome_is_never_acknowledged_as_success(
    postgres_engine: Engine,
    scenario: EvaluationScenario,
) -> None:
    proposal_id, _ = _record_proposal(scenario)

    def fake_executor(_lease):
        return ActionExecutionResult(
            status=ActionStatus.UNKNOWN_OUTCOME,
            error_class="SyntheticTransportUnknown",
            evidence_redacted={"reason_code": "SYNTHETIC_AMBIGUOUS_OUTCOME"},
        )

    dispatcher = _fake_evaluation_dispatcher(scenario, fake_executor)
    result = dispatcher.confirm_reattempt_proposal(
        trusted_context=_identity(scenario),
        proposal_id=proposal_id,
        request_id="m3-confirm-unknown",
        now=scenario.now + timedelta(seconds=1),
    )
    assert result.status is ActionStatus.UNKNOWN_OUTCOME
    assert result.acknowledged is False

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        action = db.get(Action, result.action_id)
        assert action is not None and action.status == ActionStatus.UNKNOWN_OUTCOME.value
        proposal = db.get(CustomerProposal, proposal_id)
        assert proposal is not None and proposal.confirmed_at is not None
        assert action.authorized_at == proposal.confirmed_at
        assert action.confirmed_at is None
        assert action.tms_response_redacted is None
        assert _count(db, ActionAttempt, scenario.tenant_id, action_id=result.action_id) == 1
        assert _count(db, ActionDispatchPermit, scenario.tenant_id, action_id=result.action_id) == 1
        attempt = db.scalar(
            select(ActionAttempt).where(
                ActionAttempt.tenant_id == scenario.tenant_id,
                ActionAttempt.action_id == result.action_id,
            )
        )
        assert attempt is not None
        attempt_event = db.scalar(
            select(ActionAttemptEvent).where(
                ActionAttemptEvent.tenant_id == scenario.tenant_id,
                ActionAttemptEvent.attempt_id == attempt.id,
            )
        )
        assert attempt_event is not None
        assert attempt_event.event_type == "EXECUTOR_RESULT_UNVERIFIED"
        assert attempt_event.response_hash is None
        assert attempt_event.evidence_redacted["evidence_source"] == "UNVERIFIED_EXECUTOR"
        assert (
            attempt_event.evidence_redacted["result_status"] == ActionStatus.UNKNOWN_OUTCOME.value
        )
        event_rows = list(
            db.scalars(
                select(ShipmentTimelineEvent).where(
                    ShipmentTimelineEvent.tenant_id == scenario.tenant_id,
                    ShipmentTimelineEvent.action_id == result.action_id,
                )
            ).all()
        )
        assert {row.event_type for row in event_rows} == {
            "ACTION_ENQUEUED",
            "REATTEMPT_OUTCOME_UNKNOWN",
        }
        assert len(event_rows) == 2
        enqueue_event = next(row for row in event_rows if row.event_type == "ACTION_ENQUEUED")
        unknown_event = next(
            row for row in event_rows if row.event_type == "REATTEMPT_OUTCOME_UNKNOWN"
        )
        assert enqueue_event.source == "RELAYX"
        assert unknown_event.source == "RELAYX"


def test_dispatcher_wins_stop_race_and_already_permitted_attempt_is_not_recalled(
    postgres_engine: Engine,
    scenario: EvaluationScenario,
) -> None:
    proposal_id, _ = _record_proposal(scenario)
    executor_entered = Event()
    finish_executor = Event()
    observed_claim: list[tuple[str, int, int]] = []
    response_digest = hashlib.sha256(b"m3-inflight-accepted-response").hexdigest()

    def blocking_fake_executor(lease):
        with Session(postgres_engine) as observer, observer.begin():
            set_tenant_context(observer, scenario.tenant_id)
            action = observer.get(Action, lease.action_id)
            assert action is not None and action.status == ActionStatus.DISPATCHING.value
            assert observer.get(OutboxEvent, lease.outbox_id).status == "LEASED"
            attempts = _count(
                observer, ActionAttempt, scenario.tenant_id, action_id=lease.action_id
            )
            permits = _count(
                observer, ActionDispatchPermit, scenario.tenant_id, action_id=lease.action_id
            )
            observed_claim.append((action.status, attempts, permits))
        executor_entered.set()
        assert finish_executor.wait(timeout=15), "test did not release the in-flight fake executor"
        return ActionExecutionResult(
            status=ActionStatus.ACCEPTED,
            provider_acknowledged=True,
            response_hash=response_digest.encode("ascii"),
            evidence_redacted={
                "provider_status": "REATTEMPT_SCHEDULED",
                "next_attempt_date": _reattempt_date(scenario.now).isoformat(),
                "next_attempt_slot": "afternoon",
                "response_sha256": response_digest,
            },
        )

    dispatcher = _fake_evaluation_dispatcher(scenario, blocking_fake_executor)
    with ThreadPoolExecutor(max_workers=1) as pool:
        dispatch_future = pool.submit(
            dispatcher.confirm_reattempt_proposal,
            trusted_context=_identity(scenario),
            proposal_id=proposal_id,
            request_id="m3-confirm-before-stop",
            now=scenario.now + timedelta(seconds=1),
        )
        assert executor_entered.wait(timeout=10), "dispatcher did not enter the fake executor"
        # The dispatcher committed DISPATCHING + Attempt + Permit before this STOP.
        stop_receipt = scenario.runtime.evaluation_persistence.record_stop(
            identity=_identity(scenario, index=1),
            now=scenario.now + timedelta(seconds=2),
        )
        assert stop_receipt.suppressed is True

        with Session(postgres_engine) as db, db.begin():
            set_tenant_context(db, scenario.tenant_id)
            action = db.get(
                Action,
                observed_action_id := db.scalar(
                    select(CustomerProposal.action_id).where(
                        CustomerProposal.tenant_id == scenario.tenant_id,
                        CustomerProposal.id == proposal_id,
                    )
                ),
            )
            assert action is not None and action.status == ActionStatus.DISPATCHING.value
            assert _count(db, ActionAttempt, scenario.tenant_id, action_id=observed_action_id) == 1
            assert (
                _count(db, ActionDispatchPermit, scenario.tenant_id, action_id=observed_action_id)
                == 1
            )

        finish_executor.set()
        result = dispatch_future.result(timeout=15)

    assert observed_claim == [("DISPATCHING", 1, 1)]
    assert result.status is ActionStatus.HUMAN_REVIEW
    assert result.acknowledged is False

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        action = db.get(Action, result.action_id)
        assert action is not None and action.status == ActionStatus.HUMAN_REVIEW.value
        proposal = db.get(CustomerProposal, proposal_id)
        assert proposal is not None and proposal.confirmed_at is not None
        assert action.authorized_at == proposal.confirmed_at
        assert action.confirmed_at is None
        assert action.tms_response_redacted is None
        assert (
            _count(
                db,
                CustomerCommunicationSuppression,
                scenario.tenant_id,
                customer_reference_id=scenario.customer_reference_id,
            )
            == 1
        )
        assert _count(db, ActionAttempt, scenario.tenant_id, action_id=result.action_id) == 1
        assert _count(db, ActionDispatchPermit, scenario.tenant_id, action_id=result.action_id) == 1
        attempt = db.scalar(
            select(ActionAttempt).where(
                ActionAttempt.tenant_id == scenario.tenant_id,
                ActionAttempt.action_id == result.action_id,
            )
        )
        assert attempt is not None
        attempt_event = db.scalar(
            select(ActionAttemptEvent).where(
                ActionAttemptEvent.tenant_id == scenario.tenant_id,
                ActionAttemptEvent.attempt_id == attempt.id,
            )
        )
        assert attempt_event is not None
        assert attempt_event.event_type == "EXECUTOR_RESULT_UNVERIFIED"
        assert attempt_event.response_hash is None
        assert attempt_event.evidence_redacted["provider_acknowledged"] is False
        assert attempt_event.evidence_redacted["result_status"] == ActionStatus.HUMAN_REVIEW.value
        timeline = list(
            db.scalars(
                select(ShipmentTimelineEvent).where(
                    ShipmentTimelineEvent.tenant_id == scenario.tenant_id,
                    ShipmentTimelineEvent.action_id == result.action_id,
                )
            ).all()
        )
        assert {row.event_type for row in timeline} == {
            "ACTION_ENQUEUED",
            "REATTEMPT_HUMAN_REVIEW",
        }
        assert len(timeline) == 2
        enqueue_event = next(row for row in timeline if row.event_type == "ACTION_ENQUEUED")
        review_event = next(row for row in timeline if row.event_type == "REATTEMPT_HUMAN_REVIEW")
        assert enqueue_event.source == "RELAYX"
        assert review_event.source == "RELAYX"
        assert "provider_status" not in review_event.detail_redacted
        assert "next_attempt_date" not in review_event.detail_redacted
        assert "next_attempt_slot" not in review_event.detail_redacted


def test_stop_wins_dispatcher_shipment_lock_race_without_attempt_or_permit(
    postgres_engine: Engine,
    scenario: EvaluationScenario,
) -> None:
    proposal_id, _ = _record_proposal(scenario)
    confirmation = _confirm(scenario, proposal_id)
    stop_shipment_locked = Event()
    dispatcher_waiting_for_shipment = Event()
    thread_context = local()

    def before_cursor_execute(_connection, _cursor, statement, _parameters, _context, _executemany):
        normalized = " ".join(statement.lower().split())
        if (
            getattr(thread_context, "role", None) == "dispatcher"
            and "from shipments" in normalized
            and "for update" in normalized
            and "shipments.id =" in normalized
        ):
            dispatcher_waiting_for_shipment.set()

    def after_cursor_execute(_connection, _cursor, statement, _parameters, _context, _executemany):
        normalized = " ".join(statement.lower().split())
        if (
            getattr(thread_context, "role", None) == "stop"
            and not stop_shipment_locked.is_set()
            and "from shipments" in normalized
            and "customer_reference_id" in normalized
            and "for update" in normalized
        ):
            stop_shipment_locked.set()
            assert dispatcher_waiting_for_shipment.wait(timeout=15), (
                "dispatcher never reached its Shipment lock while STOP held the customer scope"
            )
            # Give the worker time to enter the blocked PostgreSQL row-lock request.
            time.sleep(0.1)

    event.listen(postgres_engine, "before_cursor_execute", before_cursor_execute)
    event.listen(postgres_engine, "after_cursor_execute", after_cursor_execute)

    def stop_worker():
        thread_context.role = "stop"
        return scenario.runtime.evaluation_persistence.record_stop(
            identity=_identity(scenario),
            now=scenario.now + timedelta(seconds=2),
        )

    executor_calls: list[UUID] = []

    def should_not_execute(lease):
        executor_calls.append(lease.action_id)
        raise AssertionError("STOP-first must cancel the unclaimed Action before executor entry")

    def dispatcher_worker():
        thread_context.role = "dispatcher"
        return dispatch_next_action(
            _session_factory(postgres_engine),
            scenario.tenant_id,
            worker_id="m3-stop-first-pg16-test",
            controls=_live_controls(),
            executor=should_not_execute,
            global_writes_enabled=True,
            dry_run=False,
            outbox_id=confirmation.outbox_id,
            now=scenario.now + timedelta(seconds=1),
        )

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            stop_future = pool.submit(stop_worker)
            assert stop_shipment_locked.wait(timeout=10), (
                "STOP did not acquire the customer Shipment locks"
            )
            dispatch_future = pool.submit(dispatcher_worker)
            stop_receipt = stop_future.result(timeout=20)
            dispatch_result = dispatch_future.result(timeout=20)
    finally:
        event.remove(postgres_engine, "before_cursor_execute", before_cursor_execute)
        event.remove(postgres_engine, "after_cursor_execute", after_cursor_execute)

    assert stop_receipt.suppressed is True
    assert dispatch_result.status == DispatchClaimStatus.ACTION_NOT_READY.value
    assert executor_calls == []

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        proposal = db.scalar(
            select(CustomerProposal).where(
                CustomerProposal.tenant_id == scenario.tenant_id,
                CustomerProposal.id == proposal_id,
            )
        )
        assert proposal is not None and proposal.status == "CONFIRMED"
        action = db.get(Action, proposal.action_id)
        outbox = db.get(OutboxEvent, confirmation.outbox_id)
        assert action is not None and action.status == ActionStatus.CANCELLED.value
        assert outbox is not None and outbox.status == "CANCELLED"
        assert _count(db, ActionAttempt, scenario.tenant_id, action_id=action.id) == 0
        assert _count(db, ActionDispatchPermit, scenario.tenant_id, action_id=action.id) == 0


def test_missing_tenant_guc_and_cross_tenant_identity_fail_closed(
    postgres_engine: Engine,
    scenario: EvaluationScenario,
) -> None:
    other = _seed_other_tenant(postgres_engine)
    scenario.runtime.evaluation_persistence.record_stop(
        identity=_identity(other),
        now=other.now + timedelta(seconds=1),
    )
    spoofed = TrustedEvaluationIdentity(
        tenant_id=scenario.tenant_id,
        customer_reference_id=other.customer_reference_id,
        brand_id=other.brand_id,
        shipment_id=other.shipment_ids[0],
        conversation_id=other.conversation_ids[0],
        allowed_action_types=frozenset({ActionType.REATTEMPT}),
        tenant_writes_enabled=True,
    )
    with pytest.raises(EvaluationPersistenceError, match="trusted customer scope"):
        scenario.runtime.evaluation_persistence.record_stop(identity=spoofed)

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        visible_foreign_customer = db.scalar(
            select(CustomerReference.id).where(
                CustomerReference.tenant_id == other.tenant_id,
                CustomerReference.id == other.customer_reference_id,
            )
        )
        visible_foreign_suppression = db.scalar(
            select(CustomerCommunicationSuppression.id).where(
                CustomerCommunicationSuppression.tenant_id == other.tenant_id,
                CustomerCommunicationSuppression.customer_reference_id
                == other.customer_reference_id,
            )
        )
        assert visible_foreign_customer is None
        assert visible_foreign_suppression is None

    with Session(postgres_engine) as db, db.begin():
        with pytest.raises(PermissionError, match="tenant differs from transaction RLS context"):
            claim_next_action(
                db,
                scenario.tenant_id,
                worker_id="m3-missing-guc-test",
                controls=_live_controls(),
                global_writes_enabled=True,
                dry_run=False,
            )


def _seed_other_tenant(engine: Engine) -> EvaluationScenario:
    """Create a second, RLS-isolated tenant with the same structural fixture."""
    now = datetime.now(UTC).replace(microsecond=0)
    tenant_id, brand_id, customer_reference_id = uuid4(), uuid4(), uuid4()
    shipment_ids, ndr_event_ids, conversation_ids = (
        (uuid4(), uuid4()),
        (uuid4(), uuid4()),
        (uuid4(), uuid4()),
    )
    with Session(engine, expire_on_commit=False) as db, db.begin():
        set_tenant_context(db, tenant_id)
        db.add(
            Tenant(
                id=tenant_id,
                name=f"m3-eval-other-tenant-{tenant_id}",
                tms_secret_ref="secret://m3-eval-other-test-only",
                config={"tms_writes_enabled": True},
            )
        )
        db.flush()
        db.add(
            Brand(
                id=brand_id,
                tenant_id=tenant_id,
                name=f"m3-eval-other-brand-{brand_id}",
                allowed_actions=[ActionType.REATTEMPT.value, ActionType.OPT_OUT.value],
                supported_languages=["en", "hi", "hinglish", "ta"],
                config={},
            )
        )
        db.add(
            CustomerReference(
                id=customer_reference_id,
                tenant_id=tenant_id,
                identity_hmac=hashlib.sha512(uuid4().bytes).digest(),
                encrypted_contact_ref="synthetic://m3-evaluation-other-customer",
            )
        )
        db.flush()
        for index in range(2):
            db.add(
                Shipment(
                    id=shipment_ids[index],
                    tenant_id=tenant_id,
                    brand_id=brand_id,
                    customer_reference_id=customer_reference_id,
                    awb_ciphertext=b"m3-other-synthetic-awb-ciphertext",
                    awb_lookup_hmac=hashlib.sha512(uuid4().bytes).digest(),
                    tms_status="NDR",
                    currency="INR",
                )
            )
            db.flush()
            db.add(
                NdrEvent(
                    id=ndr_event_ids[index],
                    tenant_id=tenant_id,
                    shipment_id=shipment_ids[index],
                    external_ndr_id=None,
                    dedupe_fingerprint=hashlib.sha512(uuid4().bytes).digest(),
                    fingerprint_key_version=1,
                    reason_code="CUSTOMER_UNAVAILABLE",
                    courier_remark_redacted=None,
                    attempt_no=1,
                    attempted_at=now,
                    occurred_at=now,
                    source="POLL",
                    payload_hash=hashlib.sha512(uuid4().bytes).digest(),
                )
            )
            db.flush()
            db.add(
                Conversation(
                    id=conversation_ids[index],
                    tenant_id=tenant_id,
                    shipment_id=shipment_ids[index],
                    ndr_event_id=ndr_event_ids[index],
                    status=ConversationStatus.ACTIVE.value,
                    language="en",
                    script="LATIN",
                    reminder_count=0,
                    started_at=now,
                )
            )
    runtime = build_customer_chat_runtime(
        engine,
        keys=deterministic_customer_chat_key_providers(),
    )
    return EvaluationScenario(
        tenant_id=tenant_id,
        brand_id=brand_id,
        customer_reference_id=customer_reference_id,
        shipment_ids=shipment_ids,
        ndr_event_ids=ndr_event_ids,
        conversation_ids=conversation_ids,
        runtime=runtime,
        now=now,
    )


def test_confirmation_commits_before_stop_then_stop_cancels_before_dispatch(
    postgres_engine: Engine,
    scenario: EvaluationScenario,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Confirmation-first is still cancellable when STOP wins before worker claim."""
    import app.services.actions.evaluation_dispatcher as evaluation_dispatcher_module

    proposal_id, _ = _record_proposal(scenario)
    dispatcher_entered_dispatch = Event()
    allow_dispatcher_claim = Event()
    executor_calls: list[UUID] = []

    def fake_executor(lease):
        executor_calls.append(lease.action_id)
        raise AssertionError("STOP-before-claim must prevent executor entry")

    dispatcher = _fake_evaluation_dispatcher(scenario, fake_executor)
    actual_dispatch_next_action = evaluation_dispatcher_module.dispatch_next_action

    def wait_after_confirmation_commit(*args, **kwargs):
        # confirm_reattempt_proposal() has already committed the proposal,
        # Action and TMS_ACTION_DISPATCH Outbox before this function is called.
        dispatcher_entered_dispatch.set()
        assert allow_dispatcher_claim.wait(timeout=15), (
            "test did not release dispatcher after STOP committed"
        )
        return actual_dispatch_next_action(*args, **kwargs)

    monkeypatch.setattr(
        evaluation_dispatcher_module,
        "dispatch_next_action",
        wait_after_confirmation_commit,
    )

    with ThreadPoolExecutor(max_workers=1) as pool:
        confirmation_future = pool.submit(
            dispatcher.confirm_reattempt_proposal,
            trusted_context=_identity(scenario),
            proposal_id=proposal_id,
            request_id="m3-confirmation-committed-before-stop",
            now=scenario.now + timedelta(seconds=1),
        )
        assert dispatcher_entered_dispatch.wait(timeout=10), (
            "confirmation did not commit before dispatcher entry"
        )

        # Independent observer proves confirmation committed, but no worker
        # claim/Attempt/Permit was created while dispatch was gated.
        with Session(postgres_engine) as observer, observer.begin():
            set_tenant_context(observer, scenario.tenant_id)
            proposal = observer.get(CustomerProposal, proposal_id)
            assert proposal is not None and proposal.status == "CONFIRMED"
            action = observer.get(Action, proposal.action_id)
            assert action is not None and action.status == ActionStatus.PENDING.value
            assert _count(observer, ActionAttempt, scenario.tenant_id, action_id=action.id) == 0
            assert (
                _count(observer, ActionDispatchPermit, scenario.tenant_id, action_id=action.id) == 0
            )
            action_id = action.id

        stop_receipt = scenario.runtime.evaluation_persistence.record_stop(
            identity=_identity(scenario, index=1),
            now=scenario.now + timedelta(seconds=2),
        )
        assert stop_receipt.suppressed is True
        assert action_id in stop_receipt.cancelled_action_ids

        with Session(postgres_engine) as observer, observer.begin():
            set_tenant_context(observer, scenario.tenant_id)
            action = observer.get(Action, action_id)
            assert action is not None and action.status == ActionStatus.CANCELLED.value
            assert _count(observer, ActionAttempt, scenario.tenant_id, action_id=action_id) == 0
            assert (
                _count(observer, ActionDispatchPermit, scenario.tenant_id, action_id=action_id) == 0
            )

        allow_dispatcher_claim.set()
        result = confirmation_future.result(timeout=15)

    assert executor_calls == []
    assert result.action_id == action_id
    assert result.status is ActionStatus.CANCELLED
    assert result.acknowledged is False

    with Session(postgres_engine) as observer, observer.begin():
        set_tenant_context(observer, scenario.tenant_id)
        action = observer.get(Action, action_id)
        assert action is not None and action.status == ActionStatus.CANCELLED.value
        matching_outbox = list(
            observer.scalars(
                select(OutboxEvent).where(
                    OutboxEvent.tenant_id == scenario.tenant_id,
                    OutboxEvent.action_id == action_id,
                    OutboxEvent.event_type == "TMS_ACTION_DISPATCH",
                )
            ).all()
        )
        assert len(matching_outbox) == 1
        assert matching_outbox[0].status == "CANCELLED"
        assert _count(observer, ActionAttempt, scenario.tenant_id, action_id=action_id) == 0
        assert _count(observer, ActionDispatchPermit, scenario.tenant_id, action_id=action_id) == 0


def test_read_only_reattempt_simulation_creates_no_provider_artifacts(
    postgres_engine: Engine,
    scenario: EvaluationScenario,
) -> None:
    proposal_id, receipt = _record_proposal(scenario)
    assert receipt.status == "PENDING"

    dispatcher = DurableEvaluationActionDispatcher(
        persistence=scenario.runtime.evaluation_persistence,
        session_factory=_session_factory(postgres_engine),
        payload_decryptor=lambda *_args: pytest.fail(
            "read-only simulation must not decrypt an Action payload"
        ),
        awb_resolver=lambda *_args: pytest.fail(
            "read-only simulation must not resolve a provider AWB"
        ),
        writer_factory=lambda *_args, **_kwargs: pytest.fail(
            "read-only simulation must never construct a TMS writer"
        ),
        controls_resolver=lambda *_args: pytest.fail(
            "read-only simulation must not resolve live write controls"
        ),
        global_writes_enabled=False,
        dry_run=True,
        worker_id="evaluation-api-simulation",
    )

    simulated = dispatcher.simulate_pending_confirmation(
        action_type=ActionType.REATTEMPT,
        trusted_context=_identity(scenario),
        proposal_id=proposal_id,
        now=scenario.now + timedelta(seconds=1),
    )
    assert simulated.proposal_id == proposal_id
    assert simulated.action_type is ActionType.REATTEMPT
    assert simulated.outcome == "SIMULATED_ONLY"
    assert simulated.provider_request_sent is False
    assert not hasattr(simulated, "status")
    assert not hasattr(simulated, "acknowledged")
    assert not hasattr(simulated, "action_id")
    assert dispatcher.test_fake_executor_enabled is False

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        proposal = db.get(CustomerProposal, proposal_id)
        conversation = db.get(Conversation, scenario.conversation_ids[0])
        assert proposal is not None
        assert proposal.status == "PENDING"
        assert proposal.action_id is None
        assert conversation is not None
        assert conversation.status == ConversationStatus.AWAITING_CONFIRMATION.value
        assert _count(db, Action, scenario.tenant_id) == 0
        assert _count(db, OutboxEvent, scenario.tenant_id, event_type="TMS_ACTION_DISPATCH") == 0
        assert _count(db, ActionAttempt, scenario.tenant_id) == 0
        assert _count(db, ActionDispatchPermit, scenario.tenant_id) == 0
        timeline = list(
            db.scalars(
                select(ShipmentTimelineEvent).where(
                    ShipmentTimelineEvent.tenant_id == scenario.tenant_id,
                    ShipmentTimelineEvent.shipment_id == scenario.shipment_ids[0],
                )
            ).all()
        )
        assert all(event.source != "TMS" for event in timeline)
        assert all(event.event_type != "REATTEMPT_ACCEPTED" for event in timeline)


def test_stopped_reattempt_proposal_cannot_be_simulated(
    postgres_engine: Engine,
    scenario: EvaluationScenario,
) -> None:
    proposal_id, _receipt = _record_proposal(scenario)
    stop = scenario.runtime.evaluation_persistence.record_stop(
        identity=_identity(scenario),
        now=scenario.now + timedelta(seconds=1),
    )
    assert stop.suppressed is True

    dispatcher = DurableEvaluationActionDispatcher(
        persistence=scenario.runtime.evaluation_persistence,
        session_factory=_session_factory(postgres_engine),
        payload_decryptor=lambda *_args: pytest.fail("simulation must not decrypt payloads"),
        awb_resolver=lambda *_args: pytest.fail("simulation must not resolve AWBs"),
        writer_factory=lambda *_args, **_kwargs: pytest.fail(
            "simulation must not construct writers"
        ),
        controls_resolver=lambda *_args: pytest.fail("simulation must not resolve write controls"),
        global_writes_enabled=False,
        dry_run=True,
        worker_id="evaluation-api-simulation",
    )
    with pytest.raises(ActionIntentError, match="no longer eligible"):
        dispatcher.simulate_pending_confirmation(
            action_type=ActionType.REATTEMPT,
            trusted_context=_identity(scenario),
            proposal_id=proposal_id,
            now=scenario.now + timedelta(seconds=2),
        )

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        proposal = db.get(CustomerProposal, proposal_id)
        assert proposal is not None and proposal.status == "CANCELLED"
        assert _count(db, Action, scenario.tenant_id) == 1
        assert _count(db, OutboxEvent, scenario.tenant_id, event_type="TMS_ACTION_DISPATCH") == 0
        assert _count(db, ActionAttempt, scenario.tenant_id) == 0
        assert _count(db, ActionDispatchPermit, scenario.tenant_id) == 0


def _enable_address_correction_brand_policy(
    postgres_engine: Engine, scenario: EvaluationScenario
) -> None:
    with Session(postgres_engine, expire_on_commit=False) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        brand = db.get(Brand, scenario.brand_id)
        assert brand is not None
        brand.allowed_actions = list(
            dict.fromkeys([*(brand.allowed_actions or []), ActionType.ADDRESS_CORRECTION.value])
        )


def test_address_correction_proposal_persists_allowlisted_payload_without_creating_action(
    postgres_engine: Engine,
    scenario: EvaluationScenario,
) -> None:
    _enable_address_correction_brand_policy(postgres_engine, scenario)
    identity = _identity(
        scenario,
        allowed_action_types=frozenset({ActionType.ADDRESS_CORRECTION}),
    )
    proposal_id = uuid4()
    payload = {
        "line1": "29 Green Road",
        "landmark": "Near main road",
        "city": "Chennai",
        "pincode": "600001",
    }
    receipt = scenario.runtime.evaluation_persistence.record_proposal(
        action_type=ActionType.ADDRESS_CORRECTION,
        identity=identity,
        proposal_id=proposal_id,
        source_message_id=uuid4(),
        payload=payload,
        message_redacted="Please update my delivery address.",
        now=scenario.now,
    )

    assert receipt.status == "PENDING"
    assert receipt.replayed is False
    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        proposal = db.get(CustomerProposal, proposal_id)
        assert proposal is not None
        assert proposal.action_type == ActionType.ADDRESS_CORRECTION.value
        assert dict(proposal.payload_redacted) == payload
        assert proposal.status == "PENDING"
        assert proposal.action_id is None
        assert _count(db, Action, scenario.tenant_id) == 0
        assert _count(db, OutboxEvent, scenario.tenant_id, event_type="TMS_ACTION_DISPATCH") == 0
        timeline = db.scalar(
            select(ShipmentTimelineEvent).where(
                ShipmentTimelineEvent.tenant_id == scenario.tenant_id,
                ShipmentTimelineEvent.shipment_id == scenario.shipment_ids[0],
                ShipmentTimelineEvent.event_type == "CUSTOMER_ADDRESS_CORRECTION_PROPOSED",
            )
        )
        assert timeline is not None
        assert timeline.detail_redacted["action_type"] == ActionType.ADDRESS_CORRECTION.value


def test_address_correction_persistence_requires_persisted_brand_allowlist(
    postgres_engine: Engine,
    scenario: EvaluationScenario,
) -> None:
    identity = _identity(
        scenario,
        allowed_action_types=frozenset({ActionType.ADDRESS_CORRECTION}),
    )
    with pytest.raises(
        EvaluationPersistenceError,
        match="address_correction is not enabled by the persisted brand policy",
    ):
        scenario.runtime.evaluation_persistence.record_proposal(
            action_type=ActionType.ADDRESS_CORRECTION,
            identity=identity,
            proposal_id=uuid4(),
            source_message_id=uuid4(),
            payload={
                "line1": "29 Green Road",
                "landmark": "Near main road",
                "city": "Chennai",
                "pincode": "600001",
            },
            message_redacted="Please update my delivery address.",
            now=scenario.now,
        )


def test_stop_cancels_pending_address_correction_proposal(
    postgres_engine: Engine,
    scenario: EvaluationScenario,
) -> None:
    _enable_address_correction_brand_policy(postgres_engine, scenario)
    identity = _identity(
        scenario,
        allowed_action_types=frozenset({ActionType.ADDRESS_CORRECTION}),
    )
    proposal_id = uuid4()
    scenario.runtime.evaluation_persistence.record_proposal(
        action_type=ActionType.ADDRESS_CORRECTION,
        identity=identity,
        proposal_id=proposal_id,
        source_message_id=uuid4(),
        payload={
            "line1": "29 Green Road",
            "landmark": "Near main road",
            "city": "Chennai",
            "pincode": "600001",
        },
        message_redacted="Please update my delivery address.",
        now=scenario.now,
    )
    stop = scenario.runtime.evaluation_persistence.record_stop(
        identity=identity,
        now=scenario.now + timedelta(seconds=1),
    )
    assert stop.suppressed is True
    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        proposal = db.get(CustomerProposal, proposal_id)
        assert proposal is not None and proposal.status == "CANCELLED"


class _PostgresFakeNdrReader:
    """A request-scoped fake start reader; it never performs network I/O."""

    def __init__(self, *, api_key: SecretStr, awb: str) -> None:
        self.received_key = bool(api_key.get_secret_value())
        self.awb = awb
        self.closed = False
        self.read_calls = 0

    def get_ndr_page(self, *, status: str, page: int, per_page: int) -> TmsNdrPage:
        assert status == "open"
        assert page == 1
        assert per_page == 500
        self.read_calls += 1
        return TmsNdrPage(
            data=[
                TmsNdrRecord(
                    ndr_id="SYNTHETIC-M3-HTTP-NDR",
                    awb=self.awb,
                    brand="Synthetic M3 Brand",
                    reason_code="FUTURE_DELIVERY_REQUESTED",
                    attempt_no=1,
                )
            ],
            next_page=None,
            page=1,
            per_page=500,
            total=1,
        )

    def close(self) -> None:
        self.closed = True


@pytest.mark.parametrize(
    ("confirmation", "expected_phrases"),
    [
        (
            "Yes correct",
            (
                "simulated only",
                "no carrier request was sent",
                "no shipment change was made",
            ),
        ),
        (
            "haan sahi hai",
            (
                "sirf simulate hui",
                "koi request nahi bheji gayi",
                "koi badlav nahi hua",
            ),
        ),
        (
            "हाँ सही है",
            (
                "केवल सिमुलेट की गई",
                "कोई अनुरोध नहीं भेजा गया",
                "कोई बदलाव नहीं हुआ",
            ),
        ),
        (
            "ஆம் சரி",
            (
                "ஒத்திகையாக மட்டுமே செய்யப்பட்டது",
                "எந்தக் கோரிக்கையும் அனுப்பப்படவில்லை",
                "மாற்றமும் செய்யப்படவில்லை",
            ),
        ),
    ],
)
def test_http_to_postgres_confirmation_is_read_only_simulation(
    postgres_engine: Engine,
    scenario: EvaluationScenario,
    confirmation: str,
    expected_phrases: tuple[str, ...],
) -> None:
    """Prove multilingual HTTP confirmation is read-only and never dispatches."""
    readers: list[_PostgresFakeNdrReader] = []
    forbidden_adapter_calls: list[str] = []
    read_only_statements: list[str] = []
    simulation_receipts = []

    def reader_factory(*, base_url: str, api_key: SecretStr) -> _PostgresFakeNdrReader:
        del base_url
        reader = _PostgresFakeNdrReader(api_key=api_key, awb="SYNTHETIC-M3-AWB")
        readers.append(reader)
        return reader

    def context_resolver(*, awb: str, ndr_record: TmsNdrRecord, conversation_id: UUID):
        assert awb == "SYNTHETIC-M3-AWB"
        assert ndr_record.awb == awb
        assert readers and readers[-1].closed
        now = datetime.now(UTC).replace(microsecond=0)
        ndr_event_id = uuid4()
        with Session(postgres_engine, expire_on_commit=False) as db, db.begin():
            set_tenant_context(db, scenario.tenant_id)
            db.add(
                NdrEvent(
                    id=ndr_event_id,
                    tenant_id=scenario.tenant_id,
                    shipment_id=scenario.shipment_ids[0],
                    external_ndr_id=f"m3-http-{uuid4()}",
                    dedupe_fingerprint=hashlib.sha512(uuid4().bytes).digest(),
                    fingerprint_key_version=1,
                    reason_code="FUTURE_DELIVERY_REQUESTED",
                    courier_remark_redacted=None,
                    attempt_no=2,
                    attempted_at=now,
                    occurred_at=now,
                    source="POLL",
                    payload_hash=hashlib.sha512(uuid4().bytes).digest(),
                )
            )
            db.flush()
            db.add(
                Conversation(
                    id=conversation_id,
                    tenant_id=scenario.tenant_id,
                    shipment_id=scenario.shipment_ids[0],
                    ndr_event_id=ndr_event_id,
                    status=ConversationStatus.ACTIVE.value,
                    language="en",
                    script="LATIN",
                    reminder_count=0,
                    started_at=now,
                )
            )
        return EvaluationTrustedContext(
            tenant_id=scenario.tenant_id,
            customer_reference_id=scenario.customer_reference_id,
            brand_id=scenario.brand_id,
            shipment_id=scenario.shipment_ids[0],
            conversation_id=conversation_id,
            allowed_action_types=frozenset({ActionType.REATTEMPT}),
            tenant_writes_enabled=True,
        )

    def forbidden_adapter(name: str):
        def invoke(*_args, **_kwargs):
            forbidden_adapter_calls.append(name)
            raise AssertionError(f"{name} must never be invoked by read-only simulation")

        return invoke

    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=postgres_engine.url.render_as_string(hide_password=False),
        auth_jwt_secret=SecretStr("m3-test-only-auth-signing-secret-at-least-32-chars"),
        enable_eval_endpoints=True,
        tms_writes_enabled=False,
        tms_dry_run=True,
    )
    app = create_app(
        settings,
        customer_chat_keys=deterministic_customer_chat_key_providers(),
        evaluation_context_resolver=context_resolver,
        evaluation_payload_decryptor=forbidden_adapter("payload_decryptor"),
        evaluation_awb_resolver=forbidden_adapter("awb_resolver"),
        evaluation_writer_factory=forbidden_adapter("tms_writer_factory"),
        evaluation_controls_resolver=lambda *_args: WriteControlSnapshot(
            global_enabled=False,
            dry_run=True,
            tenant_enabled=False,
            allowed_action_types=frozenset(),
        ),
    )
    app.state.evaluation_tms_client_factory = reader_factory

    with TestClient(app) as client:
        dispatcher = app.state.evaluation_action_dispatcher
        assert dispatcher.test_fake_executor_enabled is False
        original_simulate = dispatcher.simulate_pending_confirmation

        def capture_simulation(**kwargs):
            receipt = original_simulate(**kwargs)
            simulation_receipts.append(receipt)
            return receipt

        dispatcher.simulate_pending_confirmation = capture_simulation
        persistence_engine = app.state.evaluation_persistence.engine

        def capture_read_only(_connection, _cursor, statement, _parameters, _context, _many):
            if statement.strip().upper().startswith("SET TRANSACTION READ ONLY"):
                read_only_statements.append(statement)

        event.listen(persistence_engine, "before_cursor_execute", capture_read_only)
        try:
            created = client.post(
                "/api/eval/conversations",
                json={
                    "awb": "SYNTHETIC-M3-AWB",
                    "tms_api_key": "synthetic-request-scoped-key",
                },
            )
            assert created.status_code == 200, created.text
            conversation_id = UUID(created.json()["conversation_id"])
            assert readers and readers[0].received_key
            assert readers[0].read_calls == 1
            assert readers[0].closed

            proposal_response = client.post(
                f"/api/eval/conversations/{conversation_id}/messages",
                json={"text": "Please reattempt tomorrow afternoon."},
            )
            assert proposal_response.status_code == 200, proposal_response.text
            assert "confirm" in proposal_response.json()["messages"][0]["text"].lower()
            session = app.state.evaluation_sessions.get(conversation_id)
            assert session is not None and session.pending_proposal_id is not None
            proposal_id = session.pending_proposal_id
            assert session.simulation_completed is False
            assert session.action_completed is False

            with Session(postgres_engine) as db, db.begin():
                set_tenant_context(db, scenario.tenant_id)
                pending = db.scalar(
                    select(CustomerProposal).where(
                        CustomerProposal.tenant_id == scenario.tenant_id,
                        CustomerProposal.conversation_id == conversation_id,
                    )
                )
                assert pending is not None and pending.id == proposal_id
                assert pending.status == "PENDING"
                assert pending.action_id is None
                assert _count(db, Action, scenario.tenant_id) == 0
                assert (
                    _count(db, OutboxEvent, scenario.tenant_id, event_type="TMS_ACTION_DISPATCH")
                    == 0
                )
                assert _count(db, ActionAttempt, scenario.tenant_id) == 0
                assert _count(db, ActionDispatchPermit, scenario.tenant_id) == 0

            confirmed_response = client.post(
                f"/api/eval/conversations/{conversation_id}/messages",
                json={"text": confirmation},
            )
            assert confirmed_response.status_code == 200, confirmed_response.text
            assert confirmed_response.json()["messages"]
            reply = confirmed_response.json()["messages"][0]["text"].lower()
            for phrase in expected_phrases:
                assert phrase in reply

            session = app.state.evaluation_sessions.get(conversation_id)
            assert session is not None
            assert session.simulation_completed is True
            assert session.action_completed is False
            assert session.context.status is ConversationStatus.AWAITING_CONFIRMATION
            assert session.pending_proposal_id == proposal_id
            assert dispatcher.test_fake_executor_enabled is False
            assert forbidden_adapter_calls == []
        finally:
            event.remove(persistence_engine, "before_cursor_execute", capture_read_only)

    assert len(simulation_receipts) == 1
    receipt = simulation_receipts[0]
    assert receipt.proposal_id == proposal_id
    assert receipt.action_type is ActionType.REATTEMPT
    assert receipt.outcome == "SIMULATED_ONLY"
    assert receipt.provider_request_sent is False
    assert not hasattr(receipt, "status")
    assert not hasattr(receipt, "acknowledged")
    assert not hasattr(receipt, "action_id")
    assert read_only_statements

    with Session(postgres_engine) as db, db.begin():
        set_tenant_context(db, scenario.tenant_id)
        proposal = db.scalar(
            select(CustomerProposal).where(
                CustomerProposal.tenant_id == scenario.tenant_id,
                CustomerProposal.conversation_id == conversation_id,
            )
        )
        assert proposal is not None
        assert proposal.id == proposal_id
        assert proposal.status == "PENDING"
        assert proposal.action_id is None
        assert _count(db, Action, scenario.tenant_id) == 0
        assert _count(db, OutboxEvent, scenario.tenant_id, event_type="TMS_ACTION_DISPATCH") == 0
        assert _count(db, ActionAttempt, scenario.tenant_id) == 0
        assert _count(db, ActionDispatchPermit, scenario.tenant_id) == 0
        timeline = list(
            db.scalars(
                select(ShipmentTimelineEvent).where(
                    ShipmentTimelineEvent.tenant_id == scenario.tenant_id,
                    ShipmentTimelineEvent.shipment_id == scenario.shipment_ids[0],
                )
            ).all()
        )
        assert all(row.source != "TMS" for row in timeline)
        assert all(row.event_type != "REATTEMPT_ACCEPTED" for row in timeline)
