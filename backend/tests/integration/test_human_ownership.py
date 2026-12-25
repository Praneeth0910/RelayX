"""PostgreSQL integration coverage for operator human ownership transactions."""

from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from app.core.config import get_settings
from app.core.operator_auth import OperatorPermission, OperatorPrincipal
from app.db.models import (
    Action,
    AuditEvent,
    Brand,
    Conversation,
    HumanIntervention,
    NdrEvent,
    OutboxEvent,
    Shipment,
    Tenant,
)
from app.db.session import build_engine, set_tenant_context
from app.domain.enums import ActionStatus, ActionType, ConversationStatus
from app.services.actions.dispatcher import (
    ActionDispatchError,
    DispatchClaimStatus,
    claim_next_action,
    enqueue_action_intent,
)
from app.services.actions.write_controls import WriteControlSnapshot
from app.services.conversations.human_ownership import (
    ActionRequiresHumanReview,
    ConversationNotFound,
    HumanClaimConflict,
    HumanReleaseConflict,
    release_conversation,
    takeover_conversation,
)
from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session


@dataclass(frozen=True, slots=True)
class OwnershipScenario:
    tenant_id: UUID
    brand_id: UUID
    shipment_id: UUID
    ndr_event_id: UUID
    conversation_id: UUID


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


def _principal(
    tenant_id: UUID,
    subject: str,
    permission: OperatorPermission = OperatorPermission.CONVERSATION_TAKEOVER,
) -> OperatorPrincipal:
    return OperatorPrincipal(
        tenant_id=tenant_id,
        subject=subject,
        permissions=frozenset({permission}),
        expires_at=datetime(2027, 1, 1, tzinfo=UTC),
        issuer="https://identity.example.test",
    )


def _seed_scenario(
    engine: Engine,
    *,
    conversation_status: str = ConversationStatus.HUMAN_QUEUE.value,
    owner_id: str | None = None,
    active_intervention: bool = False,
) -> OwnershipScenario:
    tenant_id, brand_id, shipment_id, ndr_event_id, conversation_id = (
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
    )
    now = datetime.now(UTC)
    with Session(engine, expire_on_commit=False) as session:
        with session.begin():
            set_tenant_context(session, tenant_id)
            session.add(
                Tenant(
                    id=tenant_id,
                    name=f"human-ownership-tenant-{tenant_id}",
                    tms_secret_ref="secret://test-only-placeholder",
                    config={"tms_writes_enabled": True},
                )
            )
            session.flush()
            session.add(
                Brand(
                    id=brand_id,
                    tenant_id=tenant_id,
                    name=f"human-ownership-brand-{brand_id}",
                    allowed_actions=[ActionType.REATTEMPT.value],
                    supported_languages=["en", "hi", "hinglish", "ta"],
                    config={},
                )
            )
            session.flush()
            session.add(
                Shipment(
                    id=shipment_id,
                    tenant_id=tenant_id,
                    brand_id=brand_id,
                    awb_ciphertext=b"encrypted-awb-human-ownership-fixture",
                    awb_lookup_hmac=uuid4().bytes * 2,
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
                    dedupe_fingerprint=uuid4().bytes * 2,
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
            conversation = Conversation(
                id=conversation_id,
                tenant_id=tenant_id,
                shipment_id=shipment_id,
                ndr_event_id=ndr_event_id,
                status=conversation_status,
                human_owner_id=owner_id,
                reminder_count=0,
            )
            session.add(conversation)
            session.flush()
            if active_intervention:
                session.add(
                    HumanIntervention(
                        tenant_id=tenant_id,
                        conversation_id=conversation_id,
                        owner_id=owner_id,
                        reason="CUSTOMER_REQUEST",
                        status="ACTIVE",
                    )
                )
    return OwnershipScenario(
        tenant_id=tenant_id,
        brand_id=brand_id,
        shipment_id=shipment_id,
        ndr_event_id=ndr_event_id,
        conversation_id=conversation_id,
    )


def _add_action(
    session: Session,
    scenario: OwnershipScenario,
    *,
    status: str,
    with_outbox: bool = False,
) -> Action:
    action = Action(
        tenant_id=scenario.tenant_id,
        shipment_id=scenario.shipment_id,
        conversation_id=scenario.conversation_id,
        action_type=ActionType.REATTEMPT.value,
        idempotency_key=f"human-ownership-action-{uuid4()}",
        payload_hash=hashlib.sha256(uuid4().bytes).hexdigest().encode("ascii"),
        payload_ciphertext=b"encrypted-canonical-action-fixture",
        payload_key_ref="kms://test-key-ref",
        authorization_evidence_redacted={"policy_passed": True},
        authorized_by="synthetic-operator",
        policy_version="test-policy-v1",
        status=status,
    )
    session.add(action)
    session.flush()
    if with_outbox:
        session.add(
            OutboxEvent(
                tenant_id=scenario.tenant_id,
                action_id=action.id,
                message_id=None,
                event_type="TMS_ACTION_DISPATCH",
                dedupe_key=f"human-ownership-outbox-{uuid4()}",
                payload_reference={},
                status="PENDING",
                available_at=datetime.now(UTC),
            )
        )
        session.flush()
    return action


def test_takeover_persists_conversation_intervention_and_audit_atomically(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    principal = _principal(scenario.tenant_id, "operator-a")

    with Session(postgres_engine, expire_on_commit=False) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            result = takeover_conversation(
                session,
                principal,
                scenario.conversation_id,
                "CUSTOMER_REQUEST",
            )
            assert result.status is ConversationStatus.HUMAN_ACTIVE
            assert result.human_owner_id == "operator-a"

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        conversation = session.get(Conversation, scenario.conversation_id)
        interventions = list(
            session.scalars(
                select(HumanIntervention).where(
                    HumanIntervention.tenant_id == scenario.tenant_id,
                    HumanIntervention.conversation_id == scenario.conversation_id,
                )
            ).all()
        )
        audit_events = list(
            session.scalars(
                select(AuditEvent).where(
                    AuditEvent.tenant_id == scenario.tenant_id,
                    AuditEvent.entity_id == scenario.conversation_id,
                    AuditEvent.event_type == "CONVERSATION_TAKEOVER",
                )
            ).all()
        )
        assert conversation is not None
        assert conversation.status == ConversationStatus.HUMAN_ACTIVE.value
        assert conversation.human_owner_id == "operator-a"
        assert len(interventions) == 1
        assert interventions[0].status == "ACTIVE"
        assert interventions[0].reason == "CUSTOMER_REQUEST"
        assert len(audit_events) == 1
        assert audit_events[0].actor_id == "operator-a"
        assert audit_events[0].after_redacted["intervention_id"] == str(interventions[0].id)


def test_two_concurrent_operators_cannot_both_claim_one_conversation(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    barrier = Barrier(2)

    def claim(subject: str) -> str:
        principal = _principal(scenario.tenant_id, subject)
        with Session(postgres_engine, expire_on_commit=False) as session:
            with session.begin():
                set_tenant_context(session, scenario.tenant_id)
                barrier.wait(timeout=10)
                try:
                    takeover_conversation(
                        session,
                        principal,
                        scenario.conversation_id,
                        "CUSTOMER_REQUEST",
                    )
                    return "CLAIMED"
                except HumanClaimConflict:
                    return "CONFLICT"

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(claim, ["operator-a", "operator-b"]))

    assert sorted(outcomes) == ["CLAIMED", "CONFLICT"]

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        conversation = session.get(Conversation, scenario.conversation_id)
        interventions = list(
            session.scalars(
                select(HumanIntervention).where(
                    HumanIntervention.tenant_id == scenario.tenant_id,
                    HumanIntervention.conversation_id == scenario.conversation_id,
                    HumanIntervention.status == "ACTIVE",
                )
            ).all()
        )
        assert conversation is not None
        assert conversation.status == ConversationStatus.HUMAN_ACTIVE.value
        assert conversation.human_owner_id in {"operator-a", "operator-b"}
        assert len(interventions) == 1
        assert interventions[0].owner_id == conversation.human_owner_id


def test_takeover_waits_for_or_rejects_an_already_dispatching_action(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    with Session(postgres_engine) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            _add_action(session, scenario, status=ActionStatus.DISPATCHING.value)

    with Session(postgres_engine) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            with pytest.raises(HumanClaimConflict, match="currently dispatching"):
                takeover_conversation(
                    session,
                    _principal(scenario.tenant_id, "operator-a"),
                    scenario.conversation_id,
                    "NO_REPLY",
                )

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        conversation = session.get(Conversation, scenario.conversation_id)
        assert conversation is not None
        assert conversation.status == ConversationStatus.HUMAN_QUEUE.value
        assert conversation.human_owner_id is None


def test_operator_release_updates_intervention_and_audit_atomically(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(
        postgres_engine,
        conversation_status=ConversationStatus.HUMAN_ACTIVE.value,
        owner_id="operator-a",
        active_intervention=True,
    )
    principal = _principal(
        scenario.tenant_id,
        "operator-a",
        OperatorPermission.CONVERSATION_RELEASE,
    )

    with Session(postgres_engine) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            result = release_conversation(session, principal, scenario.conversation_id)
            assert result.status is ConversationStatus.ACTIVE
            assert result.human_owner_id is None
            assert result.released_at is not None

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        conversation = session.get(Conversation, scenario.conversation_id)
        intervention = session.scalar(
            select(HumanIntervention).where(
                HumanIntervention.tenant_id == scenario.tenant_id,
                HumanIntervention.conversation_id == scenario.conversation_id,
            )
        )
        audit = session.scalar(
            select(AuditEvent).where(
                AuditEvent.tenant_id == scenario.tenant_id,
                AuditEvent.entity_id == scenario.conversation_id,
                AuditEvent.event_type == "CONVERSATION_RELEASE",
            )
        )
        assert conversation is not None
        assert conversation.status == ConversationStatus.ACTIVE.value
        assert conversation.human_owner_id is None
        assert intervention is not None
        assert intervention.status == "RELEASED"
        assert intervention.resolved_at is not None
        assert intervention.resolved_at == result.released_at
        assert audit is not None
        assert audit.before_redacted["human_owner_ref"] == "operator-a"
        assert audit.after_redacted["human_owner_present"] is False


def test_release_is_owner_only(postgres_engine: Engine) -> None:
    scenario = _seed_scenario(
        postgres_engine,
        conversation_status=ConversationStatus.HUMAN_ACTIVE.value,
        owner_id="operator-a",
        active_intervention=True,
    )
    with Session(postgres_engine) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            with pytest.raises(HumanReleaseConflict):
                release_conversation(
                    session,
                    _principal(
                        scenario.tenant_id,
                        "operator-b",
                        OperatorPermission.CONVERSATION_RELEASE,
                    ),
                    scenario.conversation_id,
                )


@pytest.mark.parametrize(
    "action_status",
    [
        ActionStatus.DISPATCHING.value,
        ActionStatus.UNKNOWN_OUTCOME.value,
        ActionStatus.RECONCILING.value,
        ActionStatus.HUMAN_REVIEW.value,
    ],
)
def test_release_is_blocked_while_action_requires_resolution(
    postgres_engine: Engine,
    action_status: str,
) -> None:
    scenario = _seed_scenario(
        postgres_engine,
        conversation_status=ConversationStatus.HUMAN_ACTIVE.value,
        owner_id="operator-a",
        active_intervention=True,
    )
    with Session(postgres_engine) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            _add_action(session, scenario, status=action_status)

    with Session(postgres_engine) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            with pytest.raises(ActionRequiresHumanReview):
                release_conversation(
                    session,
                    _principal(
                        scenario.tenant_id,
                        "operator-a",
                        OperatorPermission.CONVERSATION_RELEASE,
                    ),
                    scenario.conversation_id,
                )

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        conversation = session.get(Conversation, scenario.conversation_id)
        intervention = session.scalar(
            select(HumanIntervention).where(
                HumanIntervention.tenant_id == scenario.tenant_id,
                HumanIntervention.conversation_id == scenario.conversation_id,
            )
        )
        assert conversation is not None
        assert conversation.status == ConversationStatus.HUMAN_ACTIVE.value
        assert conversation.human_owner_id == "operator-a"
        assert intervention is not None
        assert intervention.status == "ACTIVE"


def test_worker_does_not_claim_action_during_human_ownership(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(
        postgres_engine,
        conversation_status=ConversationStatus.HUMAN_ACTIVE.value,
        owner_id="operator-a",
    )
    with Session(postgres_engine) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            action = _add_action(
                session,
                scenario,
                status=ActionStatus.PENDING.value,
                with_outbox=True,
            )
            action_id = action.id

    controls = WriteControlSnapshot(
        global_enabled=True,
        dry_run=False,
        tenant_enabled=True,
        allowed_action_types=frozenset({ActionType.REATTEMPT}),
    )
    with Session(postgres_engine) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            claim = claim_next_action(
                session,
                scenario.tenant_id,
                worker_id="human-ownership-test-worker",
                controls=controls,
                global_writes_enabled=True,
                dry_run=False,
                now=datetime.now(UTC),
            )
            assert claim.status is DispatchClaimStatus.BLOCKED_BY_CONFLICT
            assert claim.reason == "conversation is queued for or owned by a human"

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        action = session.get(Action, action_id)
        outbox = session.scalar(
            select(OutboxEvent).where(
                OutboxEvent.tenant_id == scenario.tenant_id,
                OutboxEvent.action_id == action_id,
            )
        )
        assert action is not None
        assert action.status == ActionStatus.PENDING.value
        assert outbox is not None
        assert outbox.status == "PENDING"
        assert outbox.lease_owner is None


def test_action_intent_cannot_be_created_after_human_queue_begins(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    with Session(postgres_engine) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            conversation = session.get(Conversation, scenario.conversation_id)
            assert conversation is not None
            conversation.status = ConversationStatus.HUMAN_QUEUE.value

    with Session(postgres_engine) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            action = Action(
                tenant_id=scenario.tenant_id,
                shipment_id=scenario.shipment_id,
                conversation_id=scenario.conversation_id,
                action_type=ActionType.REATTEMPT.value,
                idempotency_key=f"blocked-human-action-{uuid4()}",
                payload_hash=hashlib.sha256(b"blocked-human-action").hexdigest().encode("ascii"),
                payload_ciphertext=b"encrypted-action-fixture",
                payload_key_ref="kms://test-key-ref",
                authorization_evidence_redacted={"policy_passed": True},
                authorized_by="synthetic-operator",
                policy_version="test-policy-v1",
                status=ActionStatus.PENDING.value,
            )
            with pytest.raises(ActionDispatchError, match="queued for or owned by a human"):
                enqueue_action_intent(
                    session,
                    action,
                    now=datetime.now(UTC),
                )

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        assert (
            session.scalar(
                select(func.count())
                .select_from(Action)
                .where(
                    Action.tenant_id == scenario.tenant_id,
                    Action.conversation_id == scenario.conversation_id,
                )
            )
            or 0
        ) == 0


def test_wrong_tenant_cannot_claim_conversation(postgres_engine: Engine) -> None:
    scenario = _seed_scenario(postgres_engine)
    foreign_tenant_id = uuid4()
    with Session(postgres_engine) as session:
        with session.begin():
            set_tenant_context(session, foreign_tenant_id)
            with pytest.raises(ConversationNotFound, match="Conversation not found"):
                takeover_conversation(
                    session,
                    _principal(foreign_tenant_id, "foreign-operator"),
                    scenario.conversation_id,
                    "NO_REPLY",
                )


def test_ownership_service_changes_roll_back_with_the_callers_transaction(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    principal = _principal(scenario.tenant_id, "operator-a")

    with Session(postgres_engine) as session:
        transaction = session.begin()
        set_tenant_context(session, scenario.tenant_id)
        takeover_conversation(
            session,
            principal,
            scenario.conversation_id,
            "CUSTOMER_REQUEST",
        )
        transaction.rollback()

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        conversation = session.get(Conversation, scenario.conversation_id)
        intervention_count = session.scalar(
            select(func.count())
            .select_from(HumanIntervention)
            .where(
                HumanIntervention.tenant_id == scenario.tenant_id,
                HumanIntervention.conversation_id == scenario.conversation_id,
            )
        )
        audit_count = session.scalar(
            select(func.count())
            .select_from(AuditEvent)
            .where(
                AuditEvent.tenant_id == scenario.tenant_id,
                AuditEvent.entity_id == scenario.conversation_id,
            )
        )
        assert conversation is not None
        assert conversation.status == ConversationStatus.HUMAN_QUEUE.value
        assert conversation.human_owner_id is None
        assert intervention_count == 0
        assert audit_count == 0
