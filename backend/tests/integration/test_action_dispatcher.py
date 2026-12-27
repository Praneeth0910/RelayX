"""PostgreSQL integration tests for durable action dispatch (ADR-002)."""

from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Barrier, local
from uuid import UUID, uuid4

import pytest
from app.core.config import get_settings
from app.db.models import (
    Action,
    ActionAttempt,
    ActionAttemptEvent,
    ActionDispatchPermit,
    Brand,
    Conversation,
    NdrEvent,
    OutboxEvent,
    Shipment,
    ShipmentTimelineEvent,
    Tenant,
)
from app.db.session import build_engine, set_tenant_context
from app.domain.enums import ActionStatus, ActionType
from app.services.actions.dispatcher import (
    ActionExecutionResult,
    ActionIntentError,
    DispatchClaimStatus,
    DispatchRecordStatus,
    ReconciliationProof,
    authorize_same_key_retry,
    claim_next_action,
    enqueue_action_intent,
    record_action_outcome,
    recover_expired_action_leases,
    validate_action_dispatch_lease,
)
from app.services.actions.write_controls import WriteControlSnapshot
from sqlalchemy import event, func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session


@dataclass(frozen=True, slots=True)
class ActionScenario:
    tenant_id: UUID
    shipment_id: UUID
    conversation_id: UUID
    action_id: UUID
    outbox_id: UUID
    idempotency_key: str
    payload_hash: bytes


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
            and __import__("os").environ.get("RELAYX_REQUIRE_POSTGRES_TESTS") == "1"
        ):
            pytest.fail(f"PostgreSQL integration tests are required but DB is unavailable: {exc}")
        pytest.skip(f"PostgreSQL integration database unavailable: {exc}")
    yield engine
    engine.dispose()


@pytest.fixture
def scenario(postgres_engine: Engine) -> ActionScenario:
    tenant_id, brand_id, shipment_id, ndr_id, conversation_id = (
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
    )
    action_id = uuid4()
    now = datetime.now(UTC)
    idempotency_key = f"test-action-{uuid4()}"
    payload_hash = (
        hashlib.sha256(b'{"date":"2026-12-26","slot":"afternoon"}').hexdigest().encode("ascii")
    )

    with Session(postgres_engine, expire_on_commit=False) as session:
        with session.begin():
            set_tenant_context(session, tenant_id)
            session.add(
                Tenant(
                    id=tenant_id,
                    name=f"dispatcher-test-{tenant_id}",
                    tms_secret_ref="secret://test-only-placeholder",
                    config={"tms_writes_enabled": True},
                )
            )
            session.flush()
            session.add(
                Brand(
                    id=brand_id,
                    tenant_id=tenant_id,
                    name=f"dispatcher-brand-{brand_id}",
                    allowed_actions=[
                        ActionType.REATTEMPT.value,
                        ActionType.RTO.value,
                        ActionType.OPT_OUT.value,
                    ],
                    supported_languages=["en"],
                    config={},
                )
            )
            session.flush()
            session.add(
                Shipment(
                    id=shipment_id,
                    tenant_id=tenant_id,
                    brand_id=brand_id,
                    customer_reference_id=None,
                    awb_ciphertext=b"encrypted-awb-fixture",
                    awb_lookup_hmac=b"h" * 64,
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
                    dedupe_fingerprint=b"d" * 64,
                    fingerprint_key_version=1,
                    reason_code="CUSTOMER_UNAVAILABLE",
                    courier_remark_redacted=None,
                    attempt_no=1,
                    attempted_at=now,
                    occurred_at=now,
                    source="POLL",
                    payload_hash=b"n" * 64,
                )
            )
            session.flush()
            session.add(
                Conversation(
                    id=conversation_id,
                    tenant_id=tenant_id,
                    shipment_id=shipment_id,
                    ndr_event_id=ndr_id,
                    status="NDR_RECEIVED",
                    reminder_count=0,
                )
            )
            session.flush()

            action = Action(
                id=action_id,
                tenant_id=tenant_id,
                shipment_id=shipment_id,
                conversation_id=conversation_id,
                action_type=ActionType.REATTEMPT.value,
                idempotency_key=idempotency_key,
                idempotency_key_version=2,
                payload_hash=payload_hash,
                payload_key_version=2,
                payload_ciphertext=b"encrypted-canonical-action-fixture",
                payload_key_ref="kms://test-key-ref",
                authorization_evidence_redacted={
                    "policy_passed": True,
                    "confirmation_ref": "synthetic-confirmation-1",
                },
                authorized_by="synthetic-operator",
                policy_version="test-policy-v1",
                status=ActionStatus.PENDING.value,
            )
            result = enqueue_action_intent(session, action)
            assert result.deduplicated is False
            outbox_id = result.outbox_id
            assert outbox_id is not None

    return ActionScenario(
        tenant_id=tenant_id,
        shipment_id=shipment_id,
        conversation_id=conversation_id,
        action_id=action_id,
        outbox_id=outbox_id,
        idempotency_key=idempotency_key,
        payload_hash=payload_hash,
    )


@pytest.fixture
def live_controls() -> WriteControlSnapshot:
    return WriteControlSnapshot(
        global_enabled=True,
        dry_run=False,
        tenant_enabled=True,
        allowed_action_types=frozenset({ActionType.REATTEMPT}),
    )


def _session_factory(engine: Engine):
    return lambda: Session(engine, expire_on_commit=False)


def _count(session: Session, model, tenant_id: UUID) -> int:
    return (
        session.scalar(select(func.count()).select_from(model).where(model.tenant_id == tenant_id))
        or 0
    )


def test_action_and_outbox_are_enqueued_atomically(
    postgres_engine: Engine,
    scenario: ActionScenario,
) -> None:
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        action = session.get(Action, scenario.action_id)
        outbox = session.get(OutboxEvent, scenario.outbox_id)
        assert action is not None and action.status == ActionStatus.PENDING.value
        assert outbox is not None and outbox.status == "PENDING"
        assert outbox.action_id == action.id
        assert outbox.message_id is None
        assert outbox.event_type == "TMS_ACTION_DISPATCH"
        timeline = list(
            session.scalars(
                select(ShipmentTimelineEvent).where(
                    ShipmentTimelineEvent.tenant_id == scenario.tenant_id,
                    ShipmentTimelineEvent.conversation_id == scenario.conversation_id,
                    ShipmentTimelineEvent.action_id == scenario.action_id,
                )
            ).all()
        )
        assert len(timeline) == 1
        assert timeline[0].event_type == "ACTION_ENQUEUED"
        assert timeline[0].source == "RELAYX"
        assert timeline[0].detail_redacted == {
            "action_type": ActionType.REATTEMPT.value,
            "action_status": ActionStatus.PENDING.value,
        }


def test_fake_executor_ack_is_excluded_from_authoritative_progress_and_metrics(
    postgres_engine: Engine,
    scenario: ActionScenario,
    live_controls: WriteControlSnapshot,
) -> None:
    """A fake positive ACK is local test evidence, never a TMS receipt or recovery metric."""

    def executor(lease):
        # This independent session can only see the claim if the claim transaction
        # committed before the executor was invoked.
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
            assert action is not None and action.status == ActionStatus.DISPATCHING.value
            assert action.idempotency_key_version == 2
            assert action.payload_key_version == 2
            assert lease.idempotency_key_version == action.idempotency_key_version
            assert lease.payload_key_version == action.payload_key_version
            assert len(attempts) == 1
            assert attempts[0].fencing_token == lease.fencing_token
            assert len(permits) == 1
            assert permits[0].outbox_id == lease.outbox_id
            assert permits[0].action_version == lease.action_version

        # Deliberately mimic a test fake claiming that TMS accepted the action.
        return ActionExecutionResult(
            status=ActionStatus.ACCEPTED,
            provider_acknowledged=True,
            response_hash=b"a" * 64,
            evidence_redacted={"provider_status": "REATTEMPT_SCHEDULED"},
        )

    from app.workers.process_outbox import dispatch_next_action

    result = dispatch_next_action(
        _session_factory(postgres_engine),
        scenario.tenant_id,
        worker_id="integration-worker-1",
        controls=live_controls,
        executor=executor,
        global_writes_enabled=True,
        dry_run=False,
    )

    assert result.status == DispatchRecordStatus.RECORDED.value
    assert result.action_id == scenario.action_id
    assert result.action_status is ActionStatus.HUMAN_REVIEW

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        action = session.get(Action, scenario.action_id)
        outbox = session.get(OutboxEvent, scenario.outbox_id)
        assert action is not None and action.status == ActionStatus.HUMAN_REVIEW.value
        assert action.tms_response_redacted is None
        assert outbox is not None and outbox.status == "PUBLISHED"
        assert _count(session, ActionAttempt, scenario.tenant_id) == 1
        assert _count(session, ActionDispatchPermit, scenario.tenant_id) == 1

        attempt_events = list(
            session.scalars(
                select(ActionAttemptEvent).where(
                    ActionAttemptEvent.tenant_id == scenario.tenant_id,
                )
            ).all()
        )
        assert len(attempt_events) == 1
        assert attempt_events[0].event_type == "EXECUTOR_RESULT_UNVERIFIED"
        assert attempt_events[0].response_hash is None
        assert attempt_events[0].evidence_redacted == {
            "evidence_source": "UNVERIFIED_EXECUTOR",
            "reason_code": "EXECUTOR_RESULT_NOT_PROVIDER_VERIFIED",
            "result_status": ActionStatus.HUMAN_REVIEW.value,
            "provider_acknowledged": False,
            "definitive_rejection": False,
        }

        timeline = list(
            session.scalars(
                select(ShipmentTimelineEvent)
                .where(
                    ShipmentTimelineEvent.tenant_id == scenario.tenant_id,
                    ShipmentTimelineEvent.conversation_id == scenario.conversation_id,
                    ShipmentTimelineEvent.action_id == scenario.action_id,
                )
                .order_by(ShipmentTimelineEvent.occurred_at, ShipmentTimelineEvent.id)
            ).all()
        )
        assert [item.event_type for item in timeline] == [
            "ACTION_ENQUEUED",
            "REATTEMPT_HUMAN_REVIEW",
        ]
        assert timeline[-1].source == "RELAYX"
        assert "provider_status" not in timeline[-1].detail_redacted

        # Mirror the recovery-progress metric's authoritative source filter.
        authoritative_recovery_count = session.scalar(
            select(func.count())
            .select_from(ShipmentTimelineEvent)
            .where(
                ShipmentTimelineEvent.tenant_id == scenario.tenant_id,
                ShipmentTimelineEvent.conversation_id == scenario.conversation_id,
                ShipmentTimelineEvent.source == "TMS",
                ShipmentTimelineEvent.event_type == "REATTEMPT_ACCEPTED",
            )
        )
        assert authoritative_recovery_count == 0


def test_global_dry_run_does_not_claim_or_create_permit(
    postgres_engine: Engine,
    scenario: ActionScenario,
) -> None:
    from app.workers.process_outbox import dispatch_next_action

    called = False

    def executor(lease):
        nonlocal called
        called = True
        raise AssertionError("dry-run must never invoke the executor")

    result = dispatch_next_action(
        _session_factory(postgres_engine),
        scenario.tenant_id,
        worker_id="dry-run-worker",
        controls=WriteControlSnapshot(
            global_enabled=True,
            dry_run=False,
            tenant_enabled=True,
            allowed_action_types=frozenset({ActionType.REATTEMPT}),
        ),
        executor=executor,
        global_writes_enabled=True,
        dry_run=True,
    )
    assert result.status == DispatchClaimStatus.WRITES_DISABLED.value
    assert called is False

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        action = session.get(Action, scenario.action_id)
        outbox = session.get(OutboxEvent, scenario.outbox_id)
        assert action is not None and action.status == ActionStatus.PENDING.value
        assert outbox is not None and outbox.status == "PENDING"
        assert _count(session, ActionAttempt, scenario.tenant_id) == 0
        assert _count(session, ActionDispatchPermit, scenario.tenant_id) == 0


def test_expired_permit_becomes_unknown_and_is_never_redispatched(
    postgres_engine: Engine,
    scenario: ActionScenario,
    live_controls: WriteControlSnapshot,
) -> None:
    now = datetime.now(UTC)
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        claim = claim_next_action(
            session,
            scenario.tenant_id,
            worker_id="crashed-worker",
            controls=live_controls,
            global_writes_enabled=True,
            dry_run=False,
            lease_ttl=timedelta(seconds=1),
            now=now,
        )
        assert claim.lease is not None

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        count = recover_expired_action_leases(
            session,
            scenario.tenant_id,
            now=now + timedelta(seconds=2),
        )
        assert count == 1

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        action = session.get(Action, scenario.action_id)
        outbox = session.get(OutboxEvent, scenario.outbox_id)
        assert action is not None and action.status == ActionStatus.UNKNOWN_OUTCOME.value
        assert outbox is not None and outbox.status == "PUBLISHED"
        assert _count(session, ActionAttempt, scenario.tenant_id) == 1
        assert _count(session, ActionDispatchPermit, scenario.tenant_id) == 1

        claim_again = claim_next_action(
            session,
            scenario.tenant_id,
            worker_id="recovery-worker",
            controls=live_controls,
            global_writes_enabled=True,
            dry_run=False,
            now=now + timedelta(seconds=3),
        )
        assert claim_again.lease is None
        assert claim_again.status is DispatchClaimStatus.EMPTY


def test_expired_fake_executor_ack_stays_non_authoritative_after_recovery(
    postgres_engine: Engine,
    scenario: ActionScenario,
    live_controls: WriteControlSnapshot,
) -> None:
    """A stale fake ACK cannot become provider acceptance through lease recovery."""
    now = datetime.now(UTC)
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        claim = claim_next_action(
            session,
            scenario.tenant_id,
            worker_id="fake-expired-worker",
            controls=live_controls,
            global_writes_enabled=True,
            dry_run=False,
            lease_ttl=timedelta(seconds=1),
            now=now,
        )
        lease = claim.lease
        assert lease is not None

    # This fake reports a positive ACK only after the lease has expired. The
    # recorder must persist it as unverified, not as a provider result.
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        recorded = record_action_outcome(
            session,
            scenario.tenant_id,
            lease,
            ActionExecutionResult(
                status=ActionStatus.ACCEPTED,
                provider_acknowledged=True,
                response_hash=b"f" * 64,
                evidence_redacted={"provider_status": "REATTEMPT_SCHEDULED"},
            ),
            now=now + timedelta(seconds=2),
        )
        assert recorded is DispatchRecordStatus.STALE_RESULT

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        count = recover_expired_action_leases(
            session,
            scenario.tenant_id,
            now=now + timedelta(seconds=3),
        )
        assert count == 1

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        action = session.get(Action, scenario.action_id)
        outbox = session.get(OutboxEvent, scenario.outbox_id)
        assert action is not None
        assert action.status == ActionStatus.HUMAN_REVIEW.value
        assert action.confirmed_at is None
        assert action.tms_response_redacted is None
        assert outbox is not None and outbox.status == "PUBLISHED"

        attempt_events = list(
            session.scalars(
                select(ActionAttemptEvent).where(
                    ActionAttemptEvent.tenant_id == scenario.tenant_id,
                )
            ).all()
        )
        unverified_event = next(
            event for event in attempt_events if event.event_type == "EXECUTOR_RESULT_UNVERIFIED"
        )
        assert unverified_event.response_hash is None
        assert unverified_event.evidence_redacted == {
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
                    ShipmentTimelineEvent.action_id == scenario.action_id,
                )
            ).all()
        )
        assert not any(event.source == "TMS" for event in timeline)
        assert not any(event.event_type == "REATTEMPT_ACCEPTED" for event in timeline)


def test_expired_legacy_ack_boolean_without_adapter_provenance_is_not_accepted(
    postgres_engine: Engine,
    scenario: ActionScenario,
    live_controls: WriteControlSnapshot,
) -> None:
    """A persisted ACK flag from an older result event is not provider proof."""
    now = datetime.now(UTC)
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        claim = claim_next_action(
            session,
            scenario.tenant_id,
            worker_id="legacy-result-worker",
            controls=live_controls,
            global_writes_enabled=True,
            dry_run=False,
            lease_ttl=timedelta(seconds=1),
            now=now,
        )
        lease = claim.lease
        assert lease is not None

    # Simulate a pre-provenance result event: the boolean is present, but there
    # is no recorder-minted TMS_WRITE_ADAPTER source marker.
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        session.add(
            ActionAttemptEvent(
                tenant_id=scenario.tenant_id,
                attempt_id=lease.attempt_id,
                event_type="RESPONSE_RECEIVED",
                response_hash=b"l" * 64,
                evidence_redacted={
                    "result_status": ActionStatus.ACCEPTED.value,
                    "provider_acknowledged": True,
                },
            )
        )

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        count = recover_expired_action_leases(
            session,
            scenario.tenant_id,
            now=now + timedelta(seconds=3),
        )
        assert count == 1

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        action = session.get(Action, scenario.action_id)
        outbox = session.get(OutboxEvent, scenario.outbox_id)
        assert action is not None
        assert action.status == ActionStatus.UNKNOWN_OUTCOME.value
        assert action.confirmed_at is None
        assert action.tms_response_redacted is None
        assert outbox is not None and outbox.status == "PUBLISHED"


def test_stale_worker_result_is_appended_but_does_not_change_projection(
    postgres_engine: Engine,
    scenario: ActionScenario,
    live_controls: WriteControlSnapshot,
) -> None:
    now = datetime.now(UTC)
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        claim = claim_next_action(
            session,
            scenario.tenant_id,
            worker_id="slow-worker",
            controls=live_controls,
            global_writes_enabled=True,
            dry_run=False,
            lease_ttl=timedelta(seconds=1),
            now=now,
        )
        lease = claim.lease
        assert lease is not None

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        recover_expired_action_leases(
            session,
            scenario.tenant_id,
            now=now + timedelta(seconds=2),
        )

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        recorded = record_action_outcome(
            session,
            scenario.tenant_id,
            lease,
            ActionExecutionResult(
                status=ActionStatus.ACCEPTED,
                provider_acknowledged=True,
                response_hash=b"b" * 64,
                evidence_redacted={"provider_status": "REATTEMPT_SCHEDULED"},
            ),
            now=now + timedelta(seconds=3),
        )
        assert recorded is DispatchRecordStatus.STALE_RESULT

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        action = session.get(Action, scenario.action_id)
        assert action is not None and action.status == ActionStatus.UNKNOWN_OUTCOME.value
        assert _count(session, ActionDispatchPermit, scenario.tenant_id) == 1
        events = list(
            session.scalars(
                select(ActionAttemptEvent).where(
                    ActionAttemptEvent.tenant_id == scenario.tenant_id,
                )
            ).all()
        )
        assert any(event.event_type == "EXECUTOR_RESULT_UNVERIFIED" for event in events)
        assert any(event.event_type == "RECONCILIATION_STARTED" for event in events)


def test_same_key_retry_requires_human_approved_endpoint_proof(
    postgres_engine: Engine,
    scenario: ActionScenario,
    live_controls: WriteControlSnapshot,
) -> None:
    now = datetime.now(UTC)
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        claim = claim_next_action(
            session,
            scenario.tenant_id,
            worker_id="lost-response-worker",
            controls=live_controls,
            global_writes_enabled=True,
            dry_run=False,
            lease_ttl=timedelta(seconds=1),
            now=now,
        )
        assert claim.lease is not None

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        recover_expired_action_leases(
            session,
            scenario.tenant_id,
            now=now + timedelta(seconds=2),
        )

    from app.workers.reconcile_actions import route_old_unknown_actions_to_human_review

    route_old_unknown_actions_to_human_review(
        _session_factory(postgres_engine),
        scenario.tenant_id,
        minimum_age=timedelta(0),
    )

    proof = ReconciliationProof(
        provider_no_effect=True,
        endpoint_retry_safe=True,
        same_idempotency_key=True,
        same_payload=True,
        event_fresh=True,
        exact_match=True,
        evidence_source="synthetic-authoritative-provider-proof",
        human_approved=True,
    )
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        outbox_id = authorize_same_key_retry(
            session,
            scenario.tenant_id,
            scenario.action_id,
            operator_id="integration-operator",
            proof=proof,
        )
        action = session.get(Action, scenario.action_id)
        assert action is not None
        assert action.status == ActionStatus.RETRY_SCHEDULED.value
        assert action.idempotency_key == scenario.idempotency_key
        assert action.payload_hash == scenario.payload_hash

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        retry_claim = claim_next_action(
            session,
            scenario.tenant_id,
            worker_id="manual-retry-worker",
            controls=live_controls,
            global_writes_enabled=True,
            dry_run=False,
        )
        assert retry_claim.lease is not None
        assert retry_claim.lease.outbox_id == outbox_id
        assert retry_claim.lease.idempotency_key == scenario.idempotency_key
        assert retry_claim.lease.payload_hash == scenario.payload_hash
        assert retry_claim.lease.attempt_no == 2
        assert retry_claim.lease.fencing_token > 1


def test_same_idempotency_key_deduplicates_exact_intent_and_rejects_payload_change(
    postgres_engine: Engine,
    scenario: ActionScenario,
) -> None:
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        repeated = Action(
            id=uuid4(),
            tenant_id=scenario.tenant_id,
            shipment_id=scenario.shipment_id,
            conversation_id=scenario.conversation_id,
            action_type=ActionType.REATTEMPT.value,
            idempotency_key=scenario.idempotency_key,
            payload_hash=scenario.payload_hash,
            payload_ciphertext=b"same-logical-payload-encrypted-again",
            payload_key_ref="kms://test-key-ref",
            authorization_evidence_redacted={"policy_passed": True},
            authorized_by="synthetic-operator",
            policy_version="test-policy-v1",
            status=ActionStatus.PENDING.value,
        )
        result = enqueue_action_intent(session, repeated)
        assert result.deduplicated is True
        assert result.action_id == scenario.action_id
        assert result.outbox_id == scenario.outbox_id

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        changed_payload = Action(
            id=uuid4(),
            tenant_id=scenario.tenant_id,
            shipment_id=scenario.shipment_id,
            conversation_id=scenario.conversation_id,
            action_type=ActionType.REATTEMPT.value,
            idempotency_key=scenario.idempotency_key,
            payload_hash=hashlib.sha256(b"different-payload").hexdigest().encode("ascii"),
            payload_ciphertext=b"different-payload",
            payload_key_ref="kms://test-key-ref",
            authorization_evidence_redacted={"policy_passed": True},
            authorized_by="synthetic-operator",
            policy_version="test-policy-v1",
            status=ActionStatus.PENDING.value,
        )
        with pytest.raises(ActionIntentError, match="different logical action"):
            enqueue_action_intent(session, changed_payload)


def test_existing_unresolved_shipment_action_blocks_a_second_dispatch(
    postgres_engine: Engine,
    scenario: ActionScenario,
    live_controls: WriteControlSnapshot,
) -> None:
    now = datetime.now(UTC)
    other_action = Action(
        id=uuid4(),
        tenant_id=scenario.tenant_id,
        shipment_id=scenario.shipment_id,
        conversation_id=scenario.conversation_id,
        action_type=ActionType.RTO.value,
        idempotency_key=f"blocking-action-{uuid4()}",
        payload_hash=hashlib.sha256(b'{"reason":"customer-refused"}').hexdigest().encode("ascii"),
        payload_ciphertext=b"encrypted-rto-fixture",
        payload_key_ref="kms://test-key-ref",
        authorization_evidence_redacted={"policy_passed": True},
        authorized_by="synthetic-operator",
        policy_version="test-policy-v1",
        status=ActionStatus.UNKNOWN_OUTCOME.value,
    )
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        session.add(other_action)
        session.flush()
        claim = claim_next_action(
            session,
            scenario.tenant_id,
            worker_id="blocked-worker",
            controls=live_controls,
            global_writes_enabled=True,
            dry_run=False,
            now=now,
        )
        assert claim.status is DispatchClaimStatus.BLOCKED_BY_CONFLICT
        assert claim.lease is None
        outbox = session.get(OutboxEvent, scenario.outbox_id)
        assert outbox is not None
        assert outbox.status == "PENDING"
        assert outbox.available_at >= now + timedelta(seconds=14)
        assert _count(session, ActionAttempt, scenario.tenant_id) == 0
        assert _count(session, ActionDispatchPermit, scenario.tenant_id) == 0


def test_opt_out_intents_deduplicate_per_shipment_even_with_new_keys(
    postgres_engine: Engine,
    scenario: ActionScenario,
) -> None:
    first = Action(
        id=uuid4(),
        tenant_id=scenario.tenant_id,
        shipment_id=scenario.shipment_id,
        conversation_id=scenario.conversation_id,
        action_type=ActionType.OPT_OUT.value,
        idempotency_key=f"optout-first-{uuid4()}",
        payload_hash=hashlib.sha256(b"{}").hexdigest().encode("ascii"),
        payload_ciphertext=b"encrypted-optout-fixture",
        payload_key_ref="kms://test-key-ref",
        authorization_evidence_redacted={"scope": "SHIPMENT", "explicit_stop": True},
        authorized_by="synthetic-operator",
        policy_version="test-policy-v1",
        status=ActionStatus.PENDING.value,
    )
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        first_result = enqueue_action_intent(session, first)
        assert first_result.deduplicated is False

    second = Action(
        id=uuid4(),
        tenant_id=scenario.tenant_id,
        shipment_id=scenario.shipment_id,
        conversation_id=scenario.conversation_id,
        action_type=ActionType.OPT_OUT.value,
        idempotency_key=f"optout-second-{uuid4()}",
        payload_hash=hashlib.sha256(b"{}").hexdigest().encode("ascii"),
        payload_ciphertext=b"another-encrypted-optout-fixture",
        payload_key_ref="kms://test-key-ref",
        authorization_evidence_redacted={"scope": "SHIPMENT", "explicit_stop": True},
        authorized_by="synthetic-operator",
        policy_version="test-policy-v1",
        status=ActionStatus.PENDING.value,
    )
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        second_result = enqueue_action_intent(session, second)
        assert second_result.deduplicated is True
        assert second_result.action_id == first_result.action_id
        assert second_result.outbox_id == first_result.outbox_id


def test_expired_permit_is_rejected_before_executor_boundary(
    postgres_engine: Engine,
    scenario: ActionScenario,
    live_controls: WriteControlSnapshot,
) -> None:
    now = datetime.now(UTC)
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        claim = claim_next_action(
            session,
            scenario.tenant_id,
            worker_id="slow-start-worker",
            controls=live_controls,
            global_writes_enabled=True,
            dry_run=False,
            lease_ttl=timedelta(seconds=1),
            now=now,
        )
        assert claim.lease is not None
        lease = claim.lease

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        current = validate_action_dispatch_lease(
            session,
            scenario.tenant_id,
            lease,
            controls=live_controls,
            global_writes_enabled=True,
            dry_run=False,
            now=now + timedelta(seconds=2),
        )
        assert current is False

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        events = list(
            session.scalars(
                select(ActionAttemptEvent).where(
                    ActionAttemptEvent.tenant_id == scenario.tenant_id,
                    ActionAttemptEvent.attempt_id == lease.attempt_id,
                )
            ).all()
        )
        assert any(
            event.event_type == "RECONCILIATION_STARTED"
            and event.evidence_redacted.get("reason_code") == "STALE_PERMIT_BLOCKED_BEFORE_EXECUTOR"
            for event in events
        )


@pytest.mark.parametrize(
    ("other_status", "expected_status"),
    [
        ("UNKNOWN_OUTCOME", DispatchClaimStatus.CLAIMED),
        ("HUMAN_REVIEW", DispatchClaimStatus.CLAIMED),
        ("DISPATCHING", DispatchClaimStatus.BLOCKED_BY_CONFLICT),
    ],
)
def test_opt_out_is_independent_of_unresolved_actions_but_not_concurrent_writes(
    postgres_engine: Engine,
    scenario: ActionScenario,
    other_status: str,
    expected_status: DispatchClaimStatus,
) -> None:
    now = datetime.now(UTC)
    optout_id = uuid4()

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        original = session.get(Action, scenario.action_id)
        original_outbox = session.get(OutboxEvent, scenario.outbox_id)
        assert original is not None and original_outbox is not None
        original.status = ActionStatus.CANCELLED.value
        original_outbox.status = "CANCELLED"
        original_outbox.lease_owner = None
        original_outbox.lease_expires_at = None

        unresolved = Action(
            id=uuid4(),
            tenant_id=scenario.tenant_id,
            shipment_id=scenario.shipment_id,
            conversation_id=scenario.conversation_id,
            action_type=ActionType.RTO.value,
            idempotency_key=f"unresolved-rto-{uuid4()}",
            payload_hash=hashlib.sha256(b'{"reason":"customer-refused"}')
            .hexdigest()
            .encode("ascii"),
            payload_ciphertext=b"encrypted-unresolved-rto",
            payload_key_ref="kms://test-key-ref",
            authorization_evidence_redacted={"policy_passed": True},
            authorized_by="synthetic-operator",
            policy_version="test-policy-v1",
            status=other_status,
        )
        session.add(unresolved)
        session.flush()

        optout = Action(
            id=optout_id,
            tenant_id=scenario.tenant_id,
            shipment_id=scenario.shipment_id,
            conversation_id=scenario.conversation_id,
            action_type=ActionType.OPT_OUT.value,
            idempotency_key=f"optout-{uuid4()}",
            payload_hash=hashlib.sha256(b"{}").hexdigest().encode("ascii"),
            payload_ciphertext=b"encrypted-optout",
            payload_key_ref="kms://test-key-ref",
            authorization_evidence_redacted={"scope": "SHIPMENT", "explicit_stop": True},
            authorized_by="synthetic-operator",
            policy_version="test-policy-v1",
            status=ActionStatus.PENDING.value,
        )
        enqueue_action_intent(session, optout, now=now)

    controls = WriteControlSnapshot(
        global_enabled=True,
        dry_run=False,
        tenant_enabled=True,
        allowed_action_types=frozenset({ActionType.OPT_OUT}),
    )
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        claim = claim_next_action(
            session,
            scenario.tenant_id,
            worker_id="opt-out-worker",
            controls=controls,
            global_writes_enabled=True,
            dry_run=False,
            now=now,
        )
        assert claim.status is expected_status
        if expected_status is DispatchClaimStatus.CLAIMED:
            assert claim.lease is not None
            assert claim.lease.action_id == optout_id
        else:
            assert claim.lease is None


def test_worker_skips_executor_when_permit_preflight_fails(
    postgres_engine: Engine,
    scenario: ActionScenario,
    live_controls: WriteControlSnapshot,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.workers import process_outbox

    monkeypatch.setattr(
        process_outbox,
        "validate_action_dispatch_lease",
        lambda session, tenant_id, lease, *, controls, global_writes_enabled, dry_run, now=None: (
            False
        ),
    )
    called = False

    def executor(lease):
        nonlocal called
        called = True
        raise AssertionError("executor must not run after permit preflight fails")

    result = process_outbox.dispatch_next_action(
        lambda: Session(postgres_engine, expire_on_commit=False),
        scenario.tenant_id,
        worker_id="stale-permit-worker",
        controls=live_controls,
        executor=executor,
        global_writes_enabled=True,
        dry_run=False,
    )

    assert result.status == "STALE_PERMIT"
    assert result.action_id == scenario.action_id
    assert called is False


def test_tenant_database_toggle_is_required_even_with_enabled_snapshot(
    postgres_engine: Engine,
    scenario: ActionScenario,
    live_controls: WriteControlSnapshot,
) -> None:
    from app.workers.process_outbox import dispatch_next_action

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        tenant = session.get(Tenant, scenario.tenant_id)
        assert tenant is not None
        tenant.config = {"tms_writes_enabled": False}

    called = False

    def executor(lease):
        nonlocal called
        called = True
        raise AssertionError("tenant-level kill switch must block executor")

    result = dispatch_next_action(
        lambda: Session(postgres_engine, expire_on_commit=False),
        scenario.tenant_id,
        worker_id="tenant-disabled-worker",
        controls=live_controls,
        executor=executor,
        global_writes_enabled=True,
        dry_run=False,
    )
    assert result.status == DispatchClaimStatus.WRITES_DISABLED.value
    assert called is False


def test_brand_database_allowlist_is_required_even_with_enabled_snapshot(
    postgres_engine: Engine,
    scenario: ActionScenario,
    live_controls: WriteControlSnapshot,
) -> None:
    from app.workers.process_outbox import dispatch_next_action

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        shipment = session.get(Shipment, scenario.shipment_id)
        assert shipment is not None
        brand = session.get(Brand, shipment.brand_id)
        assert brand is not None
        brand.allowed_actions = []

    called = False

    def executor(lease):
        nonlocal called
        called = True
        raise AssertionError("brand allowlist must block executor")

    result = dispatch_next_action(
        lambda: Session(postgres_engine, expire_on_commit=False),
        scenario.tenant_id,
        worker_id="brand-blocked-worker",
        controls=live_controls,
        executor=executor,
        global_writes_enabled=True,
        dry_run=False,
    )
    assert result.status == DispatchClaimStatus.WRITES_DISABLED.value
    assert called is False


def test_action_intent_is_rejected_when_brand_disallows_action_type(
    postgres_engine: Engine,
    scenario: ActionScenario,
) -> None:
    action = Action(
        id=uuid4(),
        tenant_id=scenario.tenant_id,
        shipment_id=scenario.shipment_id,
        conversation_id=scenario.conversation_id,
        action_type=ActionType.REATTEMPT.value,
        idempotency_key=f"brand-denied-{uuid4()}",
        payload_hash=hashlib.sha256(b'{"date":"2026-12-26","slot":"afternoon"}')
        .hexdigest()
        .encode("ascii"),
        payload_ciphertext=b"encrypted-brand-denied-action",
        payload_key_ref="kms://test-key-ref",
        authorization_evidence_redacted={"policy_passed": True},
        authorized_by="synthetic-operator",
        policy_version="test-policy-v1",
        status=ActionStatus.PENDING.value,
    )
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        shipment = session.get(Shipment, scenario.shipment_id)
        assert shipment is not None
        brand = session.get(Brand, shipment.brand_id)
        assert brand is not None
        brand.allowed_actions = [ActionType.OPT_OUT.value]

        with pytest.raises(ActionIntentError, match="not allowlisted"):
            enqueue_action_intent(session, action)

        assert _count(session, Action, scenario.tenant_id) == 1
        assert _count(session, OutboxEvent, scenario.tenant_id) == 1


def test_concurrent_workers_same_shipment_only_one_claims_permit(
    postgres_engine: Engine,
    scenario: ActionScenario,
) -> None:
    """Two independent workers may claim at most one action for one shipment."""
    now = datetime.now(UTC)
    second_action_id = uuid4()
    second_payload_hash = hashlib.sha256(b'{"consent":"stop"}').hexdigest().encode("ascii")

    # OPT_OUT is intentionally independent of REATTEMPT in ADR-002. The
    # dispatch invariant is stronger: only one provider write may be in flight
    # for a shipment, even when the business action types do not conflict.
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        second_action = Action(
            id=second_action_id,
            tenant_id=scenario.tenant_id,
            shipment_id=scenario.shipment_id,
            conversation_id=scenario.conversation_id,
            action_type=ActionType.OPT_OUT.value,
            idempotency_key=f"concurrent-opt-out-{uuid4()}",
            payload_hash=second_payload_hash,
            payload_ciphertext=b"encrypted-opt-out-fixture",
            payload_key_ref="kms://test-key-ref",
            authorization_evidence_redacted={"explicit_stop": True},
            authorized_by="synthetic-operator",
            policy_version="test-policy-v1",
            status=ActionStatus.PENDING.value,
        )
        second_intent = enqueue_action_intent(session, second_action, now=now)
        assert second_intent.deduplicated is False
        assert second_intent.action_id == second_action_id
        assert second_intent.outbox_id is not None

    controls = WriteControlSnapshot(
        global_enabled=True,
        dry_run=False,
        tenant_enabled=True,
        allowed_action_types=frozenset({ActionType.REATTEMPT, ActionType.OPT_OUT}),
    )
    # Both transactions must reach the Shipment SELECT FOR UPDATE before
    # either is allowed to proceed. At that point each has already selected
    # and locked a different pending outbox row with SKIP LOCKED, so the
    # barrier forces overlap at the actual same-shipment serialization point.
    shipment_lock_barrier = Barrier(2)
    worker_state = local()

    def pause_at_shipment_lock(
        connection,
        cursor,
        statement,
        parameters,
        context,
        executemany,
    ) -> None:
        del connection, cursor, parameters, context, executemany
        if (
            getattr(worker_state, "pause_at_shipment_lock", False)
            and "from shipments" in statement.casefold()
            and "for update" in statement.casefold()
        ):
            worker_state.pause_at_shipment_lock = False
            shipment_lock_barrier.wait(timeout=15)

    event.listen(postgres_engine, "before_cursor_execute", pause_at_shipment_lock)

    def _claim(worker_id: str):
        # Each worker owns a distinct SQLAlchemy Session and PostgreSQL backend.
        with Session(postgres_engine, expire_on_commit=False) as session, session.begin():
            set_tenant_context(session, scenario.tenant_id)
            backend_pid = session.scalar(text("SELECT pg_backend_pid()"))
            worker_state.pause_at_shipment_lock = True
            claim = claim_next_action(
                session,
                scenario.tenant_id,
                worker_id=worker_id,
                controls=controls,
                global_writes_enabled=True,
                dry_run=False,
                now=now,
            )
            return backend_pid, claim

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(_claim, ("contention-worker-a", "contention-worker-b")))
    finally:
        event.remove(postgres_engine, "before_cursor_execute", pause_at_shipment_lock)

    backend_pids = [backend_pid for backend_pid, _ in results]
    assert len(set(backend_pids)) == 2, "workers must use independent PostgreSQL connections"
    claims = [claim for _, claim in results]

    assert sum(claim.status is DispatchClaimStatus.CLAIMED for claim in claims) == 1
    assert sum(claim.status is DispatchClaimStatus.BLOCKED_BY_CONFLICT for claim in claims) == 1
    winning_claim = next(claim for claim in claims if claim.status is DispatchClaimStatus.CLAIMED)
    losing_claim = next(
        claim for claim in claims if claim.status is DispatchClaimStatus.BLOCKED_BY_CONFLICT
    )
    assert winning_claim.lease is not None
    assert losing_claim.lease is None

    # Re-read committed state from a third independent Session. Exactly one
    # action has an active dispatch, one one-shot permit and one STARTED
    # attempt. The losing intent remains pending and has not been claimed.
    action_ids = (scenario.action_id, second_action_id)
    with Session(postgres_engine) as observer, observer.begin():
        set_tenant_context(observer, scenario.tenant_id)
        actions = list(
            observer.scalars(
                select(Action)
                .where(
                    Action.tenant_id == scenario.tenant_id,
                    Action.id.in_(action_ids),
                )
                .order_by(Action.id)
            ).all()
        )
        assert len(actions) == 2
        assert sum(action.status == ActionStatus.DISPATCHING.value for action in actions) == 1
        assert sum(action.status == ActionStatus.PENDING.value for action in actions) == 1

        permits = list(
            observer.scalars(
                select(ActionDispatchPermit).where(
                    ActionDispatchPermit.tenant_id == scenario.tenant_id,
                    ActionDispatchPermit.action_id.in_(action_ids),
                )
            ).all()
        )
        attempts = list(
            observer.scalars(
                select(ActionAttempt).where(
                    ActionAttempt.tenant_id == scenario.tenant_id,
                    ActionAttempt.action_id.in_(action_ids),
                )
            ).all()
        )
        assert len(permits) == 1
        assert len(attempts) == 1
        assert permits[0].action_id == winning_claim.lease.action_id
        assert permits[0].attempt_id == attempts[0].id
        assert attempts[0].action_id == winning_claim.lease.action_id
        assert attempts[0].worker_id == winning_claim.lease.worker_id
        assert attempts[0].started_at is not None
        pending_action = next(
            action for action in actions if action.status == ActionStatus.PENDING.value
        )
        assert pending_action.id != winning_claim.lease.action_id
        pending_outbox = observer.scalar(
            select(OutboxEvent).where(
                OutboxEvent.tenant_id == scenario.tenant_id,
                OutboxEvent.action_id == pending_action.id,
            )
        )
        assert pending_outbox is not None
        assert pending_outbox.status == "PENDING"
        assert pending_outbox.lease_owner is None
        assert pending_outbox.lease_expires_at is None
        assert pending_outbox.available_at >= now + timedelta(seconds=15)

    # Submit a fake positive acknowledgement without a trusted executor capability.
    # It must become HUMAN_REVIEW, not provider acceptance, without invoking TMS.
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        recorded = record_action_outcome(
            session,
            scenario.tenant_id,
            winning_claim.lease,
            ActionExecutionResult(
                status=ActionStatus.ACCEPTED,
                provider_acknowledged=True,
                response_hash=b"r" * 64,
                evidence_redacted={"provider_status": "SYNTHETIC_ACK"},
            ),
            now=now + timedelta(seconds=1),
        )
        assert recorded is DispatchRecordStatus.RECORDED

    # The second intent is the independent OPT_OUT/REATTEMPT partner, so it
    # must now be claimable once the first one is terminal. It receives its
    # own permit and STARTED attempt; it never overlaps the first dispatch.
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        follow_up = claim_next_action(
            session,
            scenario.tenant_id,
            worker_id="contention-follow-up",
            controls=controls,
            global_writes_enabled=True,
            dry_run=False,
            now=now + timedelta(seconds=16),
        )
        assert follow_up.status is DispatchClaimStatus.CLAIMED
        assert follow_up.lease is not None
        assert follow_up.lease.action_id != winning_claim.lease.action_id

    with Session(postgres_engine) as observer, observer.begin():
        set_tenant_context(observer, scenario.tenant_id)
        actions = list(
            observer.scalars(
                select(Action).where(
                    Action.tenant_id == scenario.tenant_id,
                    Action.id.in_(action_ids),
                )
            ).all()
        )
        assert sum(action.status == ActionStatus.HUMAN_REVIEW.value for action in actions) == 1
        assert sum(action.status == ActionStatus.DISPATCHING.value for action in actions) == 1
        review_action = next(
            action for action in actions if action.status == ActionStatus.HUMAN_REVIEW.value
        )
        assert review_action.confirmed_at is None
        assert review_action.tms_response_redacted is None
        assert (
            _count(
                observer,
                ActionDispatchPermit,
                scenario.tenant_id,
            )
            == 2
        )
        assert (
            _count(
                observer,
                ActionAttempt,
                scenario.tenant_id,
            )
            == 2
        )
