"""PostgreSQL integration coverage for operator human ownership transactions."""

from __future__ import annotations

import hashlib
import secrets
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from app.api.routes import operations as operations_routes
from app.core.config import get_settings
from app.core.operator_auth import (
    OperatorPermission,
    OperatorPrincipal,
    get_current_operator,
)
from app.db.models import (
    Action,
    AuditEvent,
    Brand,
    Conversation,
    HumanIntervention,
    NdrEvent,
    OperatorRequestIdempotency,
    OutboxEvent,
    Shipment,
    Tenant,
)
from app.db.session import build_engine, set_tenant_context
from app.domain.enums import ActionStatus, ActionType, ConversationStatus
from app.main import create_app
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
from fastapi.testclient import TestClient
from pydantic import SecretStr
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


# ---------------------------------------------------------------------------
# HTTP takeover/release integration: authentication, idempotency and replay
# ---------------------------------------------------------------------------

_TEST_OPERATOR_IDEMPOTENCY_SECRET = SecretStr("test-only-operator-idempotency-hmac-secret-32chars")


def _operator_route_principal(tenant_id: UUID) -> OperatorPrincipal:
    return OperatorPrincipal(
        tenant_id=tenant_id,
        subject="synthetic-route-operator",
        permissions=frozenset(
            {
                OperatorPermission.CONVERSATION_TAKEOVER,
                OperatorPermission.CONVERSATION_RELEASE,
            }
        ),
        expires_at=datetime(2027, 1, 1, tzinfo=UTC),
        issuer="https://identity.example.test",
    )


def _operator_route_app(principal: OperatorPrincipal):
    """Build a test app with a verified synthetic principal and a separate DB engine."""

    settings = get_settings().model_copy(
        update={"operator_idempotency_hmac_secret": _TEST_OPERATOR_IDEMPOTENCY_SECRET}
    )
    application = create_app(settings)
    application.dependency_overrides[get_current_operator] = lambda: principal
    return application


def _route_headers(idempotency_key: str, request_id: UUID | None = None) -> dict[str, str]:
    return {
        "Idempotency-Key": idempotency_key,
        "X-Request-ID": str(request_id or uuid4()),
    }


def _count_route_interventions(engine: Engine, scenario: OwnershipScenario) -> int:
    with Session(engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        return int(
            session.scalar(
                select(func.count())
                .select_from(HumanIntervention)
                .where(
                    HumanIntervention.tenant_id == scenario.tenant_id,
                    HumanIntervention.conversation_id == scenario.conversation_id,
                )
            )
            or 0
        )


def test_operator_takeover_and_release_return_durable_operation_scoped_replays(
    postgres_engine: Engine,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Replay restores the original intervention result, even after a later transition."""
    scenario = _seed_scenario(postgres_engine)
    principal = _operator_route_principal(scenario.tenant_id)
    idempotency_key = secrets.token_urlsafe(32)
    takeover_request_id = uuid4()
    release_request_id = uuid4()

    with TestClient(_operator_route_app(principal)) as client:
        with caplog.at_level("INFO", logger="relayx.http"):
            takeover = client.post(
                f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
                json={"reason": "CUSTOMER_REQUEST"},
                headers=_route_headers(idempotency_key, takeover_request_id),
            )
            assert takeover.status_code == 200, takeover.text
            takeover_payload = takeover.json()
            assert takeover_payload["conversation"]["status"] == "HUMAN_ACTIVE"
            assert takeover_payload["conversation"]["updated_at"]
            assert takeover_payload["conversation"]["human_owner"]["operator_ref"] == (
                "current_operator"
            )
            assert takeover_payload["intervention"]["status"] == "ACTIVE"
            assert takeover_payload["intervention"]["reason_code"] == "CUSTOMER_REQUEST"
            assert takeover_payload["intervention"]["released_at"] is None
            assert takeover_payload["request_id"] == str(takeover_request_id)

            # The same raw key is valid in the other P0 operation scope.
            released = client.post(
                f"/api/v1/ops/conversations/{scenario.conversation_id}/release",
                json={"reason": "OPERATOR_RELEASED"},
                headers=_route_headers(idempotency_key, release_request_id),
            )
            assert released.status_code == 200, released.text
            release_payload = released.json()
            assert release_payload["conversation"]["status"] == "ACTIVE"
            assert release_payload["conversation"]["human_owner"] is None
            assert (
                release_payload["conversation"]["updated_at"]
                == release_payload["intervention"]["released_at"]
            )
            assert release_payload["intervention"]["status"] == "RELEASED"
            assert release_payload["intervention"]["reason_code"] == "OPERATOR_RELEASED"
            assert release_payload["intervention"]["released_at"] is not None
            assert release_payload["request_id"] == str(release_request_id)

            # A release replay recovers its exact durable timestamp from the
            # tenant/conversation-scoped HumanIntervention row.
            release_replay = client.post(
                f"/api/v1/ops/conversations/{scenario.conversation_id}/release",
                json={"reason": "OPERATOR_RELEASED"},
                headers=_route_headers(idempotency_key),
            )
            assert release_replay.status_code == 200, release_replay.text
            assert release_replay.json()["intervention"] == release_payload["intervention"]
            assert release_replay.json()["conversation"] == release_payload["conversation"]
            assert (
                release_replay.json()["conversation"]["updated_at"]
                == release_payload["conversation"]["updated_at"]
            )

            # A takeover replay remains the original ACTIVE takeover result
            # even though the same intervention has since been released.
            takeover_replay = client.post(
                f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
                json={"reason": "CUSTOMER_REQUEST"},
                headers=_route_headers(idempotency_key),
            )
            assert takeover_replay.status_code == 200, takeover_replay.text
            assert takeover_replay.json()["conversation"] == takeover_payload["conversation"]
            assert takeover_replay.json()["intervention"] == takeover_payload["intervention"]
            assert (
                takeover_replay.json()["conversation"]["updated_at"]
                == takeover_payload["conversation"]["updated_at"]
            )

            # Reusing a key inside the same operation with a changed canonical
            # payload is rejected and cannot execute another takeover.
            changed = client.post(
                f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
                json={"reason": "OTHER"},
                headers=_route_headers(idempotency_key),
            )
            assert changed.status_code == 409
            assert changed.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"

        assert idempotency_key not in caplog.text

    assert _count_route_interventions(postgres_engine, scenario) == 1
    with Session(postgres_engine) as observer, observer.begin():
        set_tenant_context(observer, scenario.tenant_id)
        events = list(
            observer.scalars(
                select(AuditEvent)
                .where(
                    AuditEvent.tenant_id == scenario.tenant_id,
                    AuditEvent.entity_id == scenario.conversation_id,
                    AuditEvent.event_type.in_({"CONVERSATION_TAKEOVER", "CONVERSATION_RELEASE"}),
                )
                .order_by(AuditEvent.event_type.asc())
            ).all()
        )
        correlations = {event.correlation_id for event in events}
        assert takeover_request_id in correlations
        assert release_request_id in correlations
        conversation = observer.get(Conversation, scenario.conversation_id)
        intervention = observer.scalar(
            select(HumanIntervention).where(
                HumanIntervention.tenant_id == scenario.tenant_id,
                HumanIntervention.conversation_id == scenario.conversation_id,
            )
        )
        assert conversation is not None and intervention is not None
        assert conversation.updated_at == intervention.resolved_at
        assert (
            datetime.fromisoformat(
                takeover_payload["conversation"]["updated_at"].replace("Z", "+00:00")
            )
            == intervention.created_at
        )


def test_operator_ownership_routes_enforce_permissions_keys_schema_and_tenant(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    principal = _operator_route_principal(scenario.tenant_id)
    idempotency_key = secrets.token_urlsafe(32)

    with TestClient(_operator_route_app(principal)) as client:
        # Closed permission dependencies run before either mutation.
        release_only = OperatorPrincipal(
            tenant_id=principal.tenant_id,
            subject=principal.subject,
            permissions=frozenset({OperatorPermission.CONVERSATION_RELEASE}),
            expires_at=principal.expires_at,
            issuer=principal.issuer,
        )
        client.app.dependency_overrides[get_current_operator] = lambda: release_only
        denied = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            json={"reason": "CUSTOMER_REQUEST"},
            headers=_route_headers(idempotency_key),
        )
        assert denied.status_code == 403
        denied_payload = denied.json()
        assert denied_payload["error"]["code"] == "FORBIDDEN"
        assert denied_payload["error"]["message"] == "Operator permission denied."
        assert denied_payload["error"]["request_id"] == denied.headers["X-Request-ID"]
        assert "detail" not in denied_payload

        client.app.dependency_overrides[get_current_operator] = lambda: principal
        missing_key = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            json={"reason": "CUSTOMER_REQUEST"},
        )
        assert missing_key.status_code == 400

        malformed_key = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            json={"reason": "CUSTOMER_REQUEST"},
            headers={"Idempotency-Key": "not-a-csprng-key"},
        )
        assert malformed_key.status_code == 400

        bad_reason = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            json={"reason": "NOT_A_VALID_REASON"},
            headers=_route_headers(secrets.token_urlsafe(32)),
        )
        assert bad_reason.status_code == 422

        untrusted_tenant = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            json={"reason": "CUSTOMER_REQUEST", "tenant_id": str(uuid4())},
            headers=_route_headers(secrets.token_urlsafe(32)),
        )
        assert untrusted_tenant.status_code == 422

        foreign_tenant_principal = _operator_route_principal(uuid4())
        client.app.dependency_overrides[get_current_operator] = lambda: foreign_tenant_principal
        hidden_conversation = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            json={"reason": "CUSTOMER_REQUEST"},
            headers=_route_headers(secrets.token_urlsafe(32)),
        )
        assert hidden_conversation.status_code == 404

        # Non-ownership endpoints keep FastAPI's standard validation contract.
        brand_reader = OperatorPrincipal(
            tenant_id=principal.tenant_id,
            subject=principal.subject,
            permissions=frozenset({OperatorPermission.BRAND_READ}),
            expires_at=principal.expires_at,
            issuer=principal.issuer,
        )
        client.app.dependency_overrides[get_current_operator] = lambda: brand_reader
        unrelated_validation = client.get("/api/v1/ops/brands/not-a-uuid")
        assert unrelated_validation.status_code == 422
        assert "detail" in unrelated_validation.json()
        assert "error" not in unrelated_validation.json()

        openapi = client.get("/openapi.json").json()
        takeover_path = openapi["paths"]["/api/v1/ops/conversations/{conversation_id}/takeover"][
            "post"
        ]
        release_path = openapi["paths"]["/api/v1/ops/conversations/{conversation_id}/release"][
            "post"
        ]
        takeover_parameters = {
            parameter["name"]: parameter for parameter in takeover_path["parameters"]
        }
        release_parameters = {
            parameter["name"]: parameter for parameter in release_path["parameters"]
        }
        assert takeover_parameters["Idempotency-Key"]["required"] is True
        assert release_parameters["Idempotency-Key"]["required"] is True
        assert (
            "tenant_id"
            not in openapi["components"]["schemas"]["OperatorTakeoverRequest"]["properties"]
        )

    assert _count_route_interventions(postgres_engine, scenario) == 0
    with Session(postgres_engine) as observer, observer.begin():
        set_tenant_context(observer, scenario.tenant_id)
        conversation = observer.get(Conversation, scenario.conversation_id)
        assert conversation is not None
        assert conversation.status == ConversationStatus.HUMAN_QUEUE.value
        assert conversation.human_owner_id is None


def test_operator_takeover_duplicate_requests_serialize_to_one_intervention(
    postgres_engine: Engine,
    caplog: pytest.LogCaptureFixture,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    principal = _operator_route_principal(scenario.tenant_id)
    idempotency_key = secrets.token_urlsafe(32)
    start_barrier = Barrier(2)

    def submit() -> dict[str, object]:
        application = _operator_route_app(principal)
        with TestClient(application) as client:
            start_barrier.wait(timeout=10)
            response = client.post(
                f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
                json={"reason": "LOW_CONFIDENCE"},
                headers=_route_headers(idempotency_key),
            )
            assert response.status_code == 200, response.text
            return response.json()

    with caplog.at_level("INFO", logger="relayx.http"):
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: submit(), range(2)))

    assert results[0]["conversation"] == results[1]["conversation"]
    assert results[0]["intervention"] == results[1]["intervention"]
    assert results[0]["intervention"]["id"] == results[1]["intervention"]["id"]
    assert idempotency_key not in caplog.text
    assert _count_route_interventions(postgres_engine, scenario) == 1


def test_operator_takeover_route_rolls_back_reservation_and_domain_writes_on_failure(
    postgres_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    principal = _operator_route_principal(scenario.tenant_id)
    idempotency_key = secrets.token_urlsafe(32)
    original_takeover = operations_routes.takeover_conversation

    def mutate_then_fail(*args, **kwargs):
        original_takeover(*args, **kwargs)
        raise RuntimeError("synthetic route transaction failure")

    monkeypatch.setattr(operations_routes, "takeover_conversation", mutate_then_fail)
    with TestClient(_operator_route_app(principal), raise_server_exceptions=False) as client:
        response = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            json={"reason": "CUSTOMER_REQUEST"},
            headers=_route_headers(idempotency_key),
        )
        assert response.status_code == 500

    assert _count_route_interventions(postgres_engine, scenario) == 0
    with Session(postgres_engine) as observer, observer.begin():
        set_tenant_context(observer, scenario.tenant_id)
        conversation = observer.get(Conversation, scenario.conversation_id)
        reservation_count = observer.scalar(
            select(func.count())
            .select_from(OperatorRequestIdempotency)
            .where(
                OperatorRequestIdempotency.tenant_id == scenario.tenant_id,
                OperatorRequestIdempotency.conversation_id == scenario.conversation_id,
            )
        )
        audit_count = observer.scalar(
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
        assert reservation_count == 0
        assert audit_count == 0


def test_operator_takeover_conflict_is_replayed_without_reattempting_transition(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        _add_action(session, scenario, status=ActionStatus.DISPATCHING.value)

    principal = _operator_route_principal(scenario.tenant_id)
    idempotency_key = secrets.token_urlsafe(32)
    with TestClient(_operator_route_app(principal)) as client:
        first = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            json={"reason": "CUSTOMER_REQUEST"},
            headers=_route_headers(idempotency_key),
        )
        second = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            json={"reason": "CUSTOMER_REQUEST"},
            headers=_route_headers(idempotency_key),
        )
        assert first.status_code == second.status_code == 409
        assert first.json()["error"]["code"] == "CONVERSATION_CONFLICT"
        assert second.json()["error"]["code"] == "CONVERSATION_CONFLICT"

    assert _count_route_interventions(postgres_engine, scenario) == 0


def test_operator_release_action_review_conflict_is_stored_and_replayed(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    principal = _operator_route_principal(scenario.tenant_id)
    takeover_key = secrets.token_urlsafe(32)
    release_key = secrets.token_urlsafe(32)

    with TestClient(_operator_route_app(principal)) as client:
        takeover = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            json={"reason": "CUSTOMER_REQUEST"},
            headers=_route_headers(takeover_key),
        )
        assert takeover.status_code == 200, takeover.text

        with Session(postgres_engine) as session, session.begin():
            set_tenant_context(session, scenario.tenant_id)
            _add_action(session, scenario, status=ActionStatus.HUMAN_REVIEW.value)

        first = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/release",
            json={"reason": "OPERATOR_RELEASED"},
            headers=_route_headers(release_key),
        )
        replay = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/release",
            json={"reason": "OPERATOR_RELEASED"},
            headers=_route_headers(release_key),
        )

    assert first.status_code == 409
    assert first.json()["error"]["code"] == "ACTION_REQUIRES_HUMAN_REVIEW"
    assert replay.status_code == 409
    assert replay.json()["error"]["code"] == "ACTION_REQUIRES_HUMAN_REVIEW"
    with Session(postgres_engine) as observer, observer.begin():
        set_tenant_context(observer, scenario.tenant_id)
        conversation = observer.get(Conversation, scenario.conversation_id)
        intervention = observer.scalar(
            select(HumanIntervention).where(
                HumanIntervention.tenant_id == scenario.tenant_id,
                HumanIntervention.conversation_id == scenario.conversation_id,
            )
        )
        assert conversation is not None
        assert conversation.status == ConversationStatus.HUMAN_ACTIVE.value
        assert conversation.human_owner_id == principal.subject
        assert intervention is not None
        assert intervention.status == "ACTIVE"


def test_invalid_route_values_are_not_echoed_in_validation_errors(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    principal = _operator_route_principal(scenario.tenant_id)
    with TestClient(_operator_route_app(principal)) as client:
        invalid_reason = "PRIVATE-CUSTOMER-INPUT"
        invalid_extra = "PRIVATE-UNAPPROVED-FIELD"
        response = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            json={"reason": invalid_reason, "unexpected": invalid_extra},
            headers=_route_headers(secrets.token_urlsafe(32)),
        )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "POLICY_VALIDATION_FAILED"
    assert invalid_reason not in response.text
    assert invalid_extra not in response.text
