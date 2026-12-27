"""PostgreSQL integration coverage for operator human ownership transactions."""

from __future__ import annotations

import hashlib
import secrets
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from app.api.routes import operations as operations_routes
from app.core.config import get_settings
from app.core.operator_auth import (
    OperatorPermission,
    OperatorPrincipal,
    get_current_operator,
)
from app.db import customer_chat_persistence as customer_chat_persistence_module
from app.db.customer_chat_persistence import (
    PostgresCustomerChatPersistence,
    claim_customer_outbound_message,
)
from app.db.customer_sessions import (
    MappingCustomerCsrfKeyResolver,
    PostgresCustomerSessionProvider,
)
from app.db.models import (
    Action,
    ActionAttempt,
    ActionAttemptEvent,
    AuditEvent,
    Brand,
    Conversation,
    ConversationOutcome,
    CustomerAccessGrant,
    CustomerCommunicationSuppression,
    CustomerMessageIdempotency,
    CustomerProposal,
    CustomerReference,
    CustomerRenderAckIdempotency,
    CustomerSession,
    HumanIntervention,
    Message,
    NdrEvent,
    OperatorRequestIdempotency,
    OutboxEvent,
    Shipment,
    ShipmentTimelineEvent,
    Tenant,
)
from app.db.models import CustomerTurnCompletion as CustomerTurnCompletionRecord
from app.db.session import build_engine, set_tenant_context
from app.domain.enums import ActionStatus, ActionType, ConversationStatus
from app.main import create_app
from app.services.actions.customer_opt_out import (
    CustomerOptOutActionError,
    CustomerOptOutActionFactory,
    CustomerOptOutHmacKeyMaterial,
)
from app.services.actions.customer_payload_encryption import EncryptedCustomerPayload
from app.services.actions.customer_proposal import (
    CustomerProposalActionFactory,
    CustomerProposalHmacKeyMaterial,
)
from app.services.actions.dispatcher import (
    ActionDispatchError,
    DispatchClaimStatus,
    claim_next_action,
    enqueue_action_intent,
)
from app.services.actions.write_controls import WriteControlSnapshot
from app.services.conversations.engine import ConversationDecision, DecisionKind
from app.services.conversations.human_ownership import (
    ActionRequiresHumanReview,
    ConversationNotFound,
    HumanClaimConflict,
    HumanReleaseConflict,
    release_conversation,
    takeover_conversation,
)
from app.services.conversations.turn_processor import ConversationTurnResult
from app.services.customer_chat import (
    CustomerChatPersistenceError,
    CustomerChatRequestError,
    CustomerMessageCommand,
)
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import event, func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session


@dataclass(frozen=True, slots=True)
class OwnershipScenario:
    tenant_id: UUID
    brand_id: UUID
    shipment_id: UUID
    ndr_event_id: UUID
    conversation_id: UUID
    customer_reference_id: UUID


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
    tenant_id, brand_id, shipment_id, ndr_event_id, conversation_id, customer_reference_id = (
        uuid4(),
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
                CustomerReference(
                    id=customer_reference_id,
                    tenant_id=tenant_id,
                    identity_hmac=uuid4().bytes * 4,
                    encrypted_contact_ref=None,
                )
            )
            session.flush()
            session.add(
                Shipment(
                    id=shipment_id,
                    tenant_id=tenant_id,
                    brand_id=brand_id,
                    customer_reference_id=customer_reference_id,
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
        customer_reference_id=customer_reference_id,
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
        assert audit_events[0].before_redacted["human_owner_present"] is False
        assert audit_events[0].after_redacted["human_owner_present"] is True
        assert audit_events[0].after_redacted["intervention_id"] == str(interventions[0].id)
        assert "operator-a" not in repr(
            (audit_events[0].before_redacted, audit_events[0].after_redacted)
        )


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
        assert audit.actor_id == "operator-a"
        assert audit.before_redacted["human_owner_present"] is True
        assert audit.after_redacted["human_owner_present"] is False
        assert "operator-a" not in repr((audit.before_redacted, audit.after_redacted))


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


def _operator_timeline_principal(tenant_id: UUID, *, audit_read: bool) -> OperatorPrincipal:
    permissions = {OperatorPermission.CONVERSATION_READ}
    if audit_read:
        permissions.add(OperatorPermission.AUDIT_READ)
    return OperatorPrincipal(
        tenant_id=tenant_id,
        subject="synthetic-timeline-operator",
        permissions=frozenset(permissions),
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


def _operator_detail_principal(
    tenant_id: UUID,
    *,
    subject: str = "operator-detail-subject-secret",
    permissions: frozenset[OperatorPermission] | None = None,
) -> OperatorPrincipal:
    return OperatorPrincipal(
        tenant_id=tenant_id,
        subject=subject,
        permissions=permissions or frozenset({OperatorPermission.CONVERSATION_READ}),
        expires_at=datetime(2027, 1, 1, tzinfo=UTC),
        issuer="https://identity.example.test",
    )


def test_operator_conversation_detail_uses_same_404_for_missing_and_foreign_tenant(
    postgres_engine: Engine,
) -> None:
    own = _seed_scenario(postgres_engine)
    foreign = _seed_scenario(postgres_engine)
    principal = _operator_detail_principal(own.tenant_id)

    with TestClient(_operator_route_app(principal)) as client:
        missing = client.get(f"/api/v1/ops/conversations/{uuid4()}")
        foreign_response = client.get(f"/api/v1/ops/conversations/{foreign.conversation_id}")

    assert missing.status_code == foreign_response.status_code == 404
    assert missing.json() == foreign_response.json()
    assert missing.json() == {"detail": "Conversation not found."}


def test_operator_conversation_detail_requires_conversation_read_permission(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    principal = _operator_detail_principal(
        scenario.tenant_id,
        permissions=frozenset({OperatorPermission.BRAND_READ}),
    )

    with TestClient(_operator_route_app(principal)) as client:
        response = client.get(f"/api/v1/ops/conversations/{scenario.conversation_id}")

    assert response.status_code == 403
    assert response.json()["detail"] == "Operator permission denied"


def test_operator_conversation_detail_returns_allowlisted_redacted_projection(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(
        postgres_engine,
        conversation_status=ConversationStatus.HUMAN_ACTIVE.value,
        owner_id="operator-detail-subject-secret",
        active_intervention=True,
    )
    principal = _operator_detail_principal(scenario.tenant_id)
    occurred_at = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)

    with Session(postgres_engine, expire_on_commit=False) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        conversation = session.scalar(
            select(Conversation).where(
                Conversation.id == scenario.conversation_id,
                Conversation.tenant_id == scenario.tenant_id,
            )
        )
        shipment = session.scalar(
            select(Shipment).where(
                Shipment.id == scenario.shipment_id,
                Shipment.tenant_id == scenario.tenant_id,
            )
        )
        assert conversation is not None
        assert shipment is not None
        conversation.language = "ta"
        conversation.script = "TAMIL"
        conversation.last_message_at = occurred_at
        shipment.payment_mode = "COD"
        shipment.tms_status = "NDR"
        shipment.last_tms_sync_at = occurred_at

        session.add_all(
            [
                Message(
                    tenant_id=scenario.tenant_id,
                    conversation_id=scenario.conversation_id,
                    direction="INBOUND",
                    channel="WHATSAPP",
                    body_redacted="Safe redacted transcript text" + ("x" * 5_000),
                    body_ciphertext=b"MESSAGE_CIPHERTEXT_SECRET",
                    language="ta",
                    provider_message_id="PROVIDER_MESSAGE_ID_SECRET",
                    pii_scrubbed=True,
                    created_at=occurred_at,
                ),
                Message(
                    tenant_id=scenario.tenant_id,
                    conversation_id=scenario.conversation_id,
                    direction="OUTBOUND",
                    channel="WHATSAPP",
                    body_redacted="UNSCRUBBED_BODY_SHOULD_NOT_RENDER",
                    body_ciphertext=b"SECOND_MESSAGE_CIPHERTEXT_SECRET",
                    language="ta",
                    provider_message_id="SECOND_PROVIDER_MESSAGE_ID_SECRET",
                    pii_scrubbed=False,
                    created_at=occurred_at.replace(microsecond=1),
                ),
                ConversationOutcome(
                    tenant_id=scenario.tenant_id,
                    conversation_id=scenario.conversation_id,
                    action_type=ActionType.REATTEMPT.value,
                    structured_payload_redacted={
                        "date": "2026-12-26",
                        "slot": "afternoon",
                        "phone": "PHONE_SECRET_9876543210",
                        "address": "ADDRESS_SECRET_PRIVATE_LOCATION",
                        "raw_model_output": "RAW_MODEL_OUTPUT_SECRET",
                        "nested": {"customer_token": "NESTED_SECRET"},
                    },
                    confidence=0.91,
                    validation_status="VALIDATED",
                    created_at=occurred_at,
                ),
            ]
        )
        session.flush()
        action = _add_action(
            session,
            scenario,
            status=ActionStatus.UNKNOWN_OUTCOME.value,
        )
        action.last_error_class = "PROVIDER_CORRELATION_UNAVAILABLE"
        action.confirmed_at = occurred_at
        accepted_action = _add_action(
            session,
            scenario,
            status=ActionStatus.ACCEPTED.value,
        )
        accepted_action.confirmed_at = occurred_at

    with TestClient(_operator_route_app(principal)) as client:
        response = client.get(
            f"/api/v1/ops/conversations/{scenario.conversation_id}",
            params={"message_limit": 10},
        )

    assert response.status_code == 200, response.text
    payload = response.json()
    conversation = payload["conversation"]
    assert conversation["status"] == ConversationStatus.HUMAN_ACTIVE.value
    assert conversation["language"] == "ta"
    assert conversation["script"] == "TAMIL"
    assert conversation["human_owner"] == {"operator_ref": "current_operator"}
    assert conversation["intervention_status"] == "ACTIVE"
    assert "operator-detail-subject-secret" not in response.text

    shipment = payload["shipment"]
    assert shipment["masked_awb"] is None
    assert shipment["awb_display_state"] == "UNAVAILABLE"
    assert shipment["tms_status"] == "NDR"
    assert shipment["tms_status_state"] == "LAST_RECORDED_SNAPSHOT"
    assert shipment["tms_status_as_of"] == occurred_at.isoformat().replace("+00:00", "Z")
    assert shipment["payment_mode"] == "COD"

    assert payload["ndr"]["reason_code"] == "CUSTOMER_UNAVAILABLE"
    assert payload["ndr"]["attempt_no"] == 1
    assert payload["ndr"]["courier_remark_redacted"] is None

    messages = payload["messages"]["items"]
    assert len(messages) == 2
    safe_prefix = "Safe redacted transcript text"
    assert messages[0]["text"] == safe_prefix + ("x" * (4_000 - len(safe_prefix)))
    assert messages[0]["text_truncated"] is True
    assert messages[0]["redaction_state"] == "PII_SCRUBBED"
    assert messages[0]["processing_state"] == "UNAVAILABLE"
    assert messages[1]["text"] is None
    assert messages[1]["redaction_state"] == "SCRUB_NOT_CONFIRMED"

    outcome = payload["latest_outcome"]
    assert outcome["action_type"] == ActionType.REATTEMPT.value
    assert outcome["validation_status"] == "VALIDATED"
    assert outcome["confidence"] == 0.91
    assert outcome["fields"] == {"date": "2026-12-26", "slot": "afternoon"}

    assert len(payload["actions"]) == 2
    action_read = next(
        item for item in payload["actions"] if item["status"] == ActionStatus.UNKNOWN_OUTCOME.value
    )
    assert action_read["type"] == ActionType.REATTEMPT.value
    assert action_read["accepted_at"] is None
    assert action_read["reason_code"] == "PROVIDER_CORRELATION_UNAVAILABLE"
    accepted_action_read = next(
        item for item in payload["actions"] if item["status"] == ActionStatus.ACCEPTED.value
    )
    assert accepted_action_read["accepted_at"] == occurred_at.isoformat().replace("+00:00", "Z")
    assert payload["conversation"]["status"] != action_read["status"]

    for secret in (
        "MESSAGE_CIPHERTEXT_SECRET",
        "SECOND_MESSAGE_CIPHERTEXT_SECRET",
        "UNSCRUBBED_BODY_SHOULD_NOT_RENDER",
        "PROVIDER_MESSAGE_ID_SECRET",
        "SECOND_PROVIDER_MESSAGE_ID_SECRET",
        "PHONE_SECRET_9876543210",
        "ADDRESS_SECRET_PRIVATE_LOCATION",
        "RAW_MODEL_OUTPUT_SECRET",
        "NESTED_SECRET",
        "MESSAGE_CIPHERTEXT_SECRET",
        "encrypted-awb-human-ownership-fixture",
        "encrypted-canonical-action-fixture",
        "human-ownership-action-",
        "synthetic-operator",
        "operator-detail-subject-secret",
    ):
        assert secret not in response.text


def test_operator_conversation_detail_paginates_messages_stably_by_created_at_and_id(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    principal = _operator_detail_principal(scenario.tenant_id)
    tied_timestamp = datetime(2026, 12, 25, 11, 0, tzinfo=UTC)
    first_message_uuid = uuid4().int
    message_ids = [UUID(int=first_message_uuid + offset) for offset in range(5)]

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        session.add_all(
            [
                Message(
                    id=message_id,
                    tenant_id=scenario.tenant_id,
                    conversation_id=scenario.conversation_id,
                    direction="INBOUND",
                    channel="WHATSAPP",
                    body_redacted=f"page-safe-{index}",
                    body_ciphertext=b"pagination-ciphertext",
                    language="en",
                    pii_scrubbed=True,
                    created_at=tied_timestamp,
                )
                for index, message_id in enumerate(message_ids, start=1)
            ]
        )

    with TestClient(_operator_route_app(principal)) as client:
        first = client.get(
            f"/api/v1/ops/conversations/{scenario.conversation_id}",
            params={"message_limit": 2},
        )
        assert first.status_code == 200, first.text
        first_page = first.json()["messages"]
        assert first_page["limit"] == 2
        assert first_page["has_more"] is True
        assert [UUID(item["id"]) for item in first_page["items"]] == message_ids[3:5]

        second = client.get(
            f"/api/v1/ops/conversations/{scenario.conversation_id}",
            params={
                "message_limit": 2,
                "message_cursor": first_page["next_cursor"],
            },
        )
        assert second.status_code == 200, second.text
        second_page = second.json()["messages"]
        assert second_page["has_more"] is True
        assert [UUID(item["id"]) for item in second_page["items"]] == message_ids[1:3]

        third = client.get(
            f"/api/v1/ops/conversations/{scenario.conversation_id}",
            params={
                "message_limit": 2,
                "message_cursor": second_page["next_cursor"],
            },
        )
        assert third.status_code == 200, third.text
        third_page = third.json()["messages"]
        assert third_page["has_more"] is False
        assert third_page["next_cursor"] is None
        assert [UUID(item["id"]) for item in third_page["items"]] == message_ids[:1]

        malformed = client.get(
            f"/api/v1/ops/conversations/{scenario.conversation_id}",
            params={"message_cursor": "not-a-valid-cursor!"},
        )
        wrong_scope_cursor = operations_routes._encode_detail_message_cursor(
            scenario.tenant_id,
            uuid4(),
            tied_timestamp,
            uuid4(),
        )
        wrong_scope = client.get(
            f"/api/v1/ops/conversations/{scenario.conversation_id}",
            params={"message_cursor": wrong_scope_cursor},
        )
        wrong_tenant_cursor = operations_routes._encode_detail_message_cursor(
            uuid4(),
            scenario.conversation_id,
            tied_timestamp,
            uuid4(),
        )
        wrong_tenant = client.get(
            f"/api/v1/ops/conversations/{scenario.conversation_id}",
            params={"message_cursor": wrong_tenant_cursor},
        )
        invalid_low_limit = client.get(
            f"/api/v1/ops/conversations/{scenario.conversation_id}",
            params={"message_limit": 0},
        )
        invalid_high_limit = client.get(
            f"/api/v1/ops/conversations/{scenario.conversation_id}",
            params={"message_limit": 101},
        )

    assert malformed.status_code == 400
    assert "not-a-valid-cursor" not in malformed.text
    assert wrong_scope.status_code == 400
    assert wrong_tenant.status_code == 400
    assert invalid_low_limit.status_code == 422
    assert invalid_high_limit.status_code == 422


def test_operator_conversation_detail_handles_empty_related_data_and_is_read_only(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    principal = _operator_detail_principal(scenario.tenant_id)
    app = _operator_route_app(principal)
    statements: list[str] = []

    def capture_sql(
        connection: object,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        statements.append(statement)

    event.listen(postgres_engine, "before_cursor_execute", capture_sql)
    try:
        with TestClient(app) as client:
            response = client.get(f"/api/v1/ops/conversations/{scenario.conversation_id}")
    finally:
        event.remove(postgres_engine, "before_cursor_execute", capture_sql)

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["messages"]["items"] == []
    assert payload["messages"]["has_more"] is False
    assert payload["messages"]["next_cursor"] is None
    assert payload["latest_outcome"] is None
    assert payload["actions"] == []
    assert payload["actions_truncated"] is False
    assert payload["conversation"]["human_owner"] is None
    assert payload["conversation"]["intervention_status"] is None
    assert payload["request_id"]

    executed_sql = "\n".join(statements).lower()
    for forbidden_column in (
        "body_ciphertext",
        "awb_ciphertext",
        "awb_lookup_hmac",
        "payload_ciphertext",
        "payload_key_ref",
        "idempotency_key",
        "provider_message_id",
        "tms_response_redacted",
    ):
        assert forbidden_column not in executed_sql
    for statement in statements:
        normalized = statement.lstrip().upper()
        assert not normalized.startswith(("INSERT", "UPDATE", "DELETE", "MERGE"))


def test_operator_conversation_detail_cursor_codec_rejects_noncanonical_payloads() -> None:
    created_at = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
    conversation_id = uuid4()
    message_id = uuid4()
    tenant_id = uuid4()
    encoded = operations_routes._encode_detail_message_cursor(
        tenant_id,
        conversation_id,
        created_at,
        message_id,
    )
    decoded_time, decoded_id = operations_routes._decode_detail_message_cursor(
        encoded,
        tenant_id,
        conversation_id,
    )

    assert decoded_time == created_at
    assert decoded_id == message_id
    with pytest.raises(ValueError):
        operations_routes._decode_detail_message_cursor(
            encoded + "=",
            tenant_id,
            conversation_id,
        )


def test_operator_timeline_is_tenant_scoped_and_audit_requires_separate_permission(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    foreign_scenario = _seed_scenario(postgres_engine)
    first_at = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
    second_at = datetime(2026, 12, 25, 10, 5, tzinfo=UTC)
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        session.add_all(
            [
                ShipmentTimelineEvent(
                    tenant_id=scenario.tenant_id,
                    shipment_id=scenario.shipment_id,
                    ndr_event_id=scenario.ndr_event_id,
                    conversation_id=scenario.conversation_id,
                    action_id=None,
                    source="RELAYX",
                    event_type="CUSTOMER_MESSAGE_DELIVERED",
                    detail_redacted={"delivery_status": "DELIVERED"},
                    occurred_at=first_at,
                ),
                ShipmentTimelineEvent(
                    tenant_id=scenario.tenant_id,
                    shipment_id=scenario.shipment_id,
                    ndr_event_id=scenario.ndr_event_id,
                    conversation_id=scenario.conversation_id,
                    action_id=None,
                    source="TMS",
                    event_type="REATTEMPT_ACCEPTED",
                    detail_redacted={
                        "action_type": "REATTEMPT",
                        "action_status": "ACCEPTED",
                        "provider_status": "REATTEMPT_SCHEDULED",
                    },
                    occurred_at=second_at,
                ),
                AuditEvent(
                    tenant_id=scenario.tenant_id,
                    actor_type="HUMAN",
                    actor_id="must-not-be-exposed",
                    entity_type="CONVERSATION",
                    entity_id=scenario.conversation_id,
                    event_type="CONVERSATION_STATUS_CHANGED",
                    before_redacted={"status": "ACTIVE"},
                    after_redacted={"status": "RESOLVED"},
                ),
            ]
        )

    normal_principal = _operator_timeline_principal(scenario.tenant_id, audit_read=False)
    with TestClient(_operator_route_app(normal_principal)) as client:
        normal = client.get(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/timeline",
            params={"limit": 10},
        )
        first_page = client.get(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/timeline",
            params={"limit": 1},
        )
        assert first_page.status_code == 200, first_page.text
        cursor = first_page.json()["next_cursor"]
        assert cursor is not None
        second_page = client.get(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/timeline",
            params={"limit": 1, "cursor": cursor},
        )

    assert normal.status_code == 200, normal.text
    normal_payload = normal.json()
    assert normal_payload["progress_status"] == "RECOVERY_SECURED"
    assert normal_payload["progress_label"] == "Recovery secured"
    assert len(normal_payload["items"]) == 2
    assert all(item["source"] != "AUDIT" for item in normal_payload["items"])
    assert all("must-not-be-exposed" not in repr(item) for item in normal_payload["items"])
    assert first_page.json()["items"][0]["event_type"] == "REATTEMPT_ACCEPTED"
    assert second_page.status_code == 200, second_page.text
    assert second_page.json()["items"][0]["event_type"] == "CUSTOMER_MESSAGE_DELIVERED"

    audit_principal = _operator_timeline_principal(scenario.tenant_id, audit_read=True)
    with TestClient(_operator_route_app(audit_principal)) as client:
        audited = client.get(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/timeline",
            params={"limit": 10},
        )
        foreign = client.get(
            f"/api/v1/ops/conversations/{foreign_scenario.conversation_id}/timeline",
        )

    assert audited.status_code == 200, audited.text
    audit_items = audited.json()["items"]
    assert len(audit_items) == 3
    audit_item = next(item for item in audit_items if item["source"] == "AUDIT")
    assert audit_item["details"] == {"before_status": "ACTIVE", "after_status": "RESOLVED"}
    assert "must-not-be-exposed" not in repr(audit_items)
    assert foreign.status_code == 404


def test_operator_timeline_cursor_rejects_scope_mismatch() -> None:
    occurred_at = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
    tenant_id = uuid4()
    conversation_id = uuid4()
    event_id = uuid4()
    encoded = operations_routes._encode_timeline_cursor(
        tenant_id,
        conversation_id,
        occurred_at,
        event_id,
    )

    decoded_time, decoded_id = operations_routes._decode_timeline_cursor(
        encoded,
        tenant_id,
        conversation_id,
    )
    assert decoded_time == occurred_at
    assert decoded_id == event_id

    with pytest.raises(ValueError):
        operations_routes._decode_timeline_cursor(
            encoded,
            tenant_id,
            uuid4(),
        )


def test_customer_grant_and_session_rls_and_same_conversation_tenant_scope(
    postgres_engine: Engine,
) -> None:
    tenant_a = _seed_scenario(postgres_engine)
    tenant_b = _seed_scenario(postgres_engine)
    now = datetime.now(UTC)
    grant_a_id = uuid4()
    grant_b_id = uuid4()

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, tenant_a.tenant_id)
        grant_a = CustomerAccessGrant(
            id=grant_a_id,
            tenant_id=tenant_a.tenant_id,
            conversation_id=tenant_a.conversation_id,
            token_digest=hashlib.sha256(b"tenant-a-customer-grant").digest(),
            status="ACTIVE",
            ttl_seconds=86_400,
            expires_at=now + timedelta(hours=24),
        )
        session.add(grant_a)
        session.flush()
        session.add(
            CustomerSession(
                tenant_id=tenant_a.tenant_id,
                conversation_id=tenant_a.conversation_id,
                grant_id=grant_a.id,
                session_digest=hashlib.sha256(b"tenant-a-customer-session").digest(),
                status="ACTIVE",
                expires_at=now + timedelta(minutes=30),
                idle_expires_at=now + timedelta(minutes=30),
                absolute_expires_at=now + timedelta(hours=8),
                csrf_version=1,
                csrf_key_version=1,
            )
        )

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, tenant_b.tenant_id)
        grant_b = CustomerAccessGrant(
            id=grant_b_id,
            tenant_id=tenant_b.tenant_id,
            conversation_id=tenant_b.conversation_id,
            token_digest=hashlib.sha256(b"tenant-b-customer-grant").digest(),
            status="ACTIVE",
            ttl_seconds=86_400,
            expires_at=now + timedelta(hours=24),
        )
        session.add(grant_b)
        session.flush()
        session.add(
            CustomerSession(
                tenant_id=tenant_b.tenant_id,
                conversation_id=tenant_b.conversation_id,
                grant_id=grant_b.id,
                session_digest=hashlib.sha256(b"tenant-b-customer-session").digest(),
                status="ACTIVE",
                expires_at=now + timedelta(minutes=30),
                idle_expires_at=now + timedelta(minutes=30),
                absolute_expires_at=now + timedelta(hours=8),
                csrf_version=1,
                csrf_key_version=1,
            )
        )

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, tenant_a.tenant_id)
        assert session.scalar(select(func.count()).select_from(CustomerAccessGrant)) == 1
        assert session.scalar(select(func.count()).select_from(CustomerSession)) == 1

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, tenant_b.tenant_id)
        assert session.scalar(select(func.count()).select_from(CustomerAccessGrant)) == 1
        assert session.scalar(select(func.count()).select_from(CustomerSession)) == 1

    with Session(postgres_engine) as session, session.begin():
        assert session.scalar(select(func.count()).select_from(CustomerAccessGrant)) == 0
        assert session.scalar(select(func.count()).select_from(CustomerSession)) == 0

    with pytest.raises(IntegrityError):
        with Session(postgres_engine) as session, session.begin():
            set_tenant_context(session, tenant_b.tenant_id)
            session.add(
                CustomerSession(
                    tenant_id=tenant_b.tenant_id,
                    conversation_id=tenant_b.conversation_id,
                    grant_id=grant_a_id,
                    session_digest=hashlib.sha256(b"cross-tenant-grant-session").digest(),
                    status="ACTIVE",
                    expires_at=now + timedelta(minutes=30),
                    idle_expires_at=now + timedelta(minutes=30),
                    absolute_expires_at=now + timedelta(hours=8),
                    csrf_version=1,
                    csrf_key_version=1,
                )
            )
            session.flush()


@pytest.mark.parametrize("terminal_state", ["FAILED", "UNKNOWN_OUTCOME"])
def test_terminal_message_cannot_receive_first_available_at(
    postgres_engine: Engine,
    terminal_state: str,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    now = datetime.now(UTC)

    with pytest.raises(IntegrityError):
        with Session(postgres_engine, expire_on_commit=False) as session:
            with session.begin():
                set_tenant_context(session, scenario.tenant_id)
                message = Message(
                    tenant_id=scenario.tenant_id,
                    conversation_id=scenario.conversation_id,
                    direction="OUTBOUND",
                    channel="RELAYX_WEB_CHAT",
                    body_redacted="A redacted synthetic prompt.",
                    pii_scrubbed=True,
                    display_state=terminal_state,
                )
                session.add(message)
                session.flush()
                message.available_at = now
                session.flush()


def test_available_and_displayed_timestamps_follow_one_way_lifecycle(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    available_at = datetime.now(UTC)
    displayed_at = available_at + timedelta(seconds=3)
    message_id = uuid4()

    with Session(postgres_engine, expire_on_commit=False) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            message = Message(
                id=message_id,
                tenant_id=scenario.tenant_id,
                conversation_id=scenario.conversation_id,
                direction="OUTBOUND",
                channel="RELAYX_WEB_CHAT",
                body_redacted="A redacted synthetic prompt.",
                pii_scrubbed=True,
                display_state="QUEUED",
            )
            session.add(message)
            session.flush()

            message.display_state = "AVAILABLE"
            message.available_at = available_at
            session.flush()

            # A timestamp without the state transition is not a render ACK.
            with pytest.raises(IntegrityError):
                with session.begin_nested():
                    message.displayed_at = displayed_at
                    session.flush()
            assert message.displayed_at is None

            session.add(
                CustomerRenderAckIdempotency(
                    id=uuid4(),
                    tenant_id=scenario.tenant_id,
                    customer_reference_id=scenario.customer_reference_id,
                    message_id=message_id,
                    operation_namespace="customer-render-ack-lifecycle-test",
                    key_digest=hashlib.sha256(b"render-ack-lifecycle-key-000001").digest(),
                    key_version=1,
                    request_hash=hashlib.sha256(message_id.bytes).digest(),
                    status="COMPLETED",
                    response_status_code=200,
                    response_projection={
                        "message_id": str(message_id),
                        "status": "DISPLAYED",
                        "displayed_at": displayed_at.isoformat(),
                        "request_id": "lifecycle-ack",
                    },
                    expires_at=available_at + timedelta(hours=24),
                    completed_at=available_at,
                    created_at=available_at,
                )
            )
            session.flush()
            message.display_state = "DISPLAYED"
            message.displayed_at = displayed_at
            session.flush()

    with pytest.raises(DBAPIError):
        with Session(postgres_engine, expire_on_commit=False) as session:
            with session.begin():
                set_tenant_context(session, scenario.tenant_id)
                message = session.get(Message, message_id)
                assert message is not None
                message.available_at = available_at + timedelta(seconds=1)
                session.flush()

    with pytest.raises(DBAPIError) as exc_info:
        with Session(postgres_engine, expire_on_commit=False) as session:
            with session.begin():
                set_tenant_context(session, scenario.tenant_id)
                message = session.get(Message, message_id)
                assert message is not None
                message.displayed_at = displayed_at + timedelta(seconds=1)
                session.flush()

    assert getattr(exc_info.value.orig, "sqlstate", None) == "55000"
    assert "displayed_at is immutable once recorded" in str(exc_info.value.orig)


@pytest.mark.parametrize("terminal_state", ["FAILED", "UNKNOWN_OUTCOME", "SUPPRESSED"])
def test_available_at_cannot_be_first_assigned_after_terminal_state(
    postgres_engine: Engine,
    terminal_state: str,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    message_id = uuid4()
    available_at = datetime.now(UTC)

    with Session(postgres_engine, expire_on_commit=False) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            message = Message(
                id=message_id,
                tenant_id=scenario.tenant_id,
                conversation_id=scenario.conversation_id,
                direction="OUTBOUND",
                channel="RELAYX_WEB_CHAT",
                body_redacted="A redacted synthetic prompt.",
                pii_scrubbed=True,
                display_state="QUEUED",
            )
            session.add(message)
            session.flush()

            # A terminal state may be assigned from QUEUED, but it may never
            # acquire a first availability timestamp in a later UPDATE.
            message.display_state = terminal_state
            session.flush()
            with pytest.raises(DBAPIError):
                with session.begin_nested():
                    message.available_at = available_at
                    session.flush()
            assert message.available_at is None


def test_customer_token_bootstrap_lookup_works_without_tenant_guc(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    now = datetime.now(UTC)
    grant_id = uuid4()
    session_id = uuid4()
    grant_digest = hashlib.sha256(secrets.token_bytes(32)).digest()
    session_digest = hashlib.sha256(secrets.token_bytes(32)).digest()

    with Session(postgres_engine, expire_on_commit=False) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            session.add(
                CustomerAccessGrant(
                    id=grant_id,
                    tenant_id=scenario.tenant_id,
                    conversation_id=scenario.conversation_id,
                    token_digest=grant_digest,
                    status="ACTIVE",
                    ttl_seconds=3600,
                    expires_at=now + timedelta(hours=1),
                    created_at=now,
                )
            )
            session.flush()
            session.add(
                CustomerSession(
                    id=session_id,
                    tenant_id=scenario.tenant_id,
                    conversation_id=scenario.conversation_id,
                    grant_id=grant_id,
                    session_digest=session_digest,
                    status="ACTIVE",
                    expires_at=now + timedelta(minutes=30),
                    idle_expires_at=now + timedelta(minutes=30),
                    absolute_expires_at=now + timedelta(hours=8),
                    csrf_version=1,
                    csrf_key_version=1,
                    created_at=now,
                )
            )
            session.flush()

    # No tenant GUC is present: base tables remain hidden by FORCE RLS, while
    # the narrow function reveals only the tenant and opaque row UUID for a
    # matching active SHA-256 token digest.
    with Session(postgres_engine) as session:
        assert session.scalar(select(func.count()).select_from(CustomerAccessGrant)) == 0
        assert session.scalar(select(func.count()).select_from(CustomerSession)) == 0
        grant_scope = session.execute(
            text(
                "SELECT tenant_id, entity_id "
                "FROM public.relayx_customer_token_lookup('GRANT', :digest)"
            ),
            {"digest": grant_digest},
        ).one()
        session_scope = session.execute(
            text(
                "SELECT tenant_id, entity_id "
                "FROM public.relayx_customer_token_lookup('SESSION', :digest)"
            ),
            {"digest": session_digest},
        ).one()
        missing = session.execute(
            text(
                "SELECT tenant_id, entity_id "
                "FROM public.relayx_customer_token_lookup('SESSION', :digest)"
            ),
            {"digest": hashlib.sha256(b"not-a-session-token").digest()},
        ).all()

    assert grant_scope == (scenario.tenant_id, grant_id)
    assert session_scope == (scenario.tenant_id, session_id)
    assert missing == []

    with Session(postgres_engine, expire_on_commit=False) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            grant = session.get(CustomerAccessGrant, grant_id)
            assert grant is not None
            grant.status = "EXCHANGED"

    with Session(postgres_engine) as session:
        no_longer_exchangeable = session.execute(
            text(
                "SELECT tenant_id, entity_id "
                "FROM public.relayx_customer_token_lookup('GRANT', :digest)"
            ),
            {"digest": grant_digest},
        ).all()
    assert no_longer_exchangeable == []


def _customer_session_provider(engine: Engine) -> PostgresCustomerSessionProvider:
    return PostgresCustomerSessionProvider(
        engine,
        MappingCustomerCsrfKeyResolver(
            current_version=1,
            keys={1: b"customer-session-csrf-test-key-0001"},
        ),
    )


def _exchange_customer_session(
    engine: Engine,
    scenario: OwnershipScenario,
    *,
    now: datetime | None = None,
) -> tuple[PostgresCustomerSessionProvider, str, object]:
    current_time = now or datetime.now(UTC)
    raw_grant = secrets.token_urlsafe(32)
    grant_id = uuid4()
    with Session(engine, expire_on_commit=False) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            session.add(
                CustomerAccessGrant(
                    id=grant_id,
                    tenant_id=scenario.tenant_id,
                    conversation_id=scenario.conversation_id,
                    token_digest=hashlib.sha256(raw_grant.encode("utf-8")).digest(),
                    status="ACTIVE",
                    ttl_seconds=3600,
                    expires_at=current_time + timedelta(hours=1),
                    created_at=current_time,
                )
            )
    provider = _customer_session_provider(engine)
    exchanged = provider.exchange_grant(raw_grant, now=current_time)
    assert exchanged is not None
    return provider, raw_grant, exchanged


def _customer_message_command(
    context,
    *,
    text_value: str,
    key_digest: bytes,
    request_id: str,
    now: datetime | None = None,
    request_hash: bytes | None = None,
) -> CustomerMessageCommand:
    current_time = now or datetime.now(UTC)
    return CustomerMessageCommand(
        text=text_value,
        language_hint=None,
        operation_namespace="customer-message",
        key_version=1,
        key_digest=key_digest,
        request_hash=request_hash
        or hashlib.sha256(
            (str(context.conversation_id) + "|" + text_value).encode("utf-8")
        ).digest(),
        request_id=request_id,
        now=current_time,
    )


def _customer_chat_persistence(
    engine: Engine,
    *,
    with_proposals: bool = False,
) -> PostgresCustomerChatPersistence:
    class _Resolver:
        @staticmethod
        def current_key() -> CustomerOptOutHmacKeyMaterial:
            return CustomerOptOutHmacKeyMaterial(
                key_version=1,
                secret=b"customer-opt-out-hmac-test-key-0001",
            )

    factory = CustomerOptOutActionFactory(
        key_resolver=_Resolver(),
        payload_encryptor=lambda _tenant_id, plaintext: EncryptedCustomerPayload(
            ciphertext=b"test-encrypted:" + plaintext,
            key_ref="kms://test/customer-opt-out",
            key_version=1,
        ),
    )
    proposal_factory = None
    if with_proposals:

        class _ProposalResolver:
            @staticmethod
            def current_key() -> CustomerProposalHmacKeyMaterial:
                return CustomerProposalHmacKeyMaterial(
                    key_version=3,
                    secret=b"customer-proposal-hmac-test-key-0003",
                )

        proposal_factory = CustomerProposalActionFactory(
            key_resolver=_ProposalResolver(),
            payload_encryptor=lambda _tenant_id, plaintext: EncryptedCustomerPayload(
                ciphertext=b"test-encrypted-proposal:" + plaintext,
                key_ref="kms://test/customer-proposal",
                key_version=1,
            ),
        )
    return PostgresCustomerChatPersistence(
        engine,
        opt_out_action_factory=factory,
        proposal_action_factory=proposal_factory,
    )


def _add_customer_outbound_message(
    engine: Engine,
    scenario: OwnershipScenario,
    *,
    conversation_id: UUID | None = None,
    now: datetime | None = None,
) -> UUID:
    message_id = uuid4()
    current_time = now or datetime.now(UTC)
    with Session(engine, expire_on_commit=False) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            session.add(
                Message(
                    id=message_id,
                    tenant_id=scenario.tenant_id,
                    conversation_id=conversation_id or scenario.conversation_id,
                    direction="OUTBOUND",
                    channel="RELAYX_WEB_CHAT",
                    body_redacted="A synthetic delivery update.",
                    pii_scrubbed=True,
                    display_state="QUEUED",
                    created_at=current_time,
                )
            )
            session.flush()
            session.add(
                OutboxEvent(
                    id=uuid4(),
                    tenant_id=scenario.tenant_id,
                    action_id=None,
                    message_id=message_id,
                    event_type="CUSTOMER_CHAT_OUTBOUND_READY",
                    dedupe_key=f"customer-chat-outbound:{message_id}",
                    payload_reference={"message_id": str(message_id)},
                    status="PENDING",
                    attempts=0,
                    available_at=current_time,
                    fencing_token=0,
                )
            )
    return message_id


def _add_second_customer_conversation(
    engine: Engine,
    scenario: OwnershipScenario,
) -> UUID:
    shipment_id, ndr_event_id, conversation_id = uuid4(), uuid4(), uuid4()
    now = datetime.now(UTC)
    with Session(engine, expire_on_commit=False) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            session.add(
                Shipment(
                    id=shipment_id,
                    tenant_id=scenario.tenant_id,
                    brand_id=scenario.brand_id,
                    customer_reference_id=scenario.customer_reference_id,
                    awb_ciphertext=b"encrypted-awb-second-customer-fixture",
                    awb_lookup_hmac=uuid4().bytes * 2,
                    tms_status="NDR",
                    currency="INR",
                )
            )
            session.flush()
            session.add(
                NdrEvent(
                    id=ndr_event_id,
                    tenant_id=scenario.tenant_id,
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
                    payload_hash=b"z" * 64,
                )
            )
            session.flush()
            session.add(
                Conversation(
                    id=conversation_id,
                    tenant_id=scenario.tenant_id,
                    shipment_id=shipment_id,
                    ndr_event_id=ndr_event_id,
                    status=ConversationStatus.ACTIVE.value,
                    reminder_count=0,
                    started_at=now,
                )
            )
    return conversation_id


def test_customer_grant_exchange_single_use_csrf_stability_and_cas_rotation(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    now = datetime.now(UTC)
    provider, raw_grant, exchanged = _exchange_customer_session(
        postgres_engine,
        scenario,
        now=now,
    )

    assert exchanged.context.idle_expires_at == now + timedelta(minutes=30)
    assert exchanged.context.absolute_expires_at == now + timedelta(hours=8)
    assert exchanged.context.expires_at == min(
        exchanged.context.idle_expires_at,
        exchanged.context.absolute_expires_at,
    )
    assert raw_grant not in repr(exchanged)
    assert provider.exchange_grant(raw_grant, now=now) is None

    resolved = provider.resolve_session(
        exchanged.cookie_value,
        now=now,
        touch_idle=True,
    )
    assert resolved is not None
    assert resolved.session_id == exchanged.context.session_id
    assert provider.current_csrf_token(resolved) == provider.current_csrf_token(resolved)
    old_csrf = provider.current_csrf_token(resolved)
    assert provider.validate_csrf_token(resolved, old_csrf) is True

    rotated = provider.rotate_csrf_token(
        resolved,
        supplied_token=old_csrf,
        now=now,
    )
    assert rotated is not None
    assert rotated.csrf_version == resolved.csrf_version + 1
    new_csrf = provider.current_csrf_token(rotated)
    assert new_csrf != old_csrf
    assert provider.validate_csrf_token(resolved, old_csrf) is False
    assert provider.validate_csrf_token(rotated, new_csrf) is True
    assert (
        provider.rotate_csrf_token(
            resolved,
            supplied_token=old_csrf,
            now=now,
        )
        is None
    )

    with Session(postgres_engine) as session:
        set_tenant_context(session, scenario.tenant_id)
        grant = session.scalar(
            select(CustomerAccessGrant).where(
                CustomerAccessGrant.tenant_id == scenario.tenant_id,
                CustomerAccessGrant.conversation_id == scenario.conversation_id,
            )
        )
        stored_session = session.get(CustomerSession, exchanged.context.session_id)
        assert grant is not None and stored_session is not None
        assert bytes(grant.token_digest) == hashlib.sha256(raw_grant.encode("utf-8")).digest()
        assert (
            bytes(stored_session.session_digest)
            == hashlib.sha256(exchanged.cookie_value.encode("utf-8")).digest()
        )
        assert raw_grant.encode("utf-8") not in bytes(grant.token_digest)
        assert exchanged.cookie_value.encode("utf-8") not in bytes(stored_session.session_digest)


def test_customer_grant_exchange_has_exactly_one_concurrent_winner(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    provider = _customer_session_provider(postgres_engine)
    now = datetime.now(UTC)
    raw_grant = secrets.token_urlsafe(32)
    with Session(postgres_engine, expire_on_commit=False) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            session.add(
                CustomerAccessGrant(
                    id=uuid4(),
                    tenant_id=scenario.tenant_id,
                    conversation_id=scenario.conversation_id,
                    token_digest=hashlib.sha256(raw_grant.encode("utf-8")).digest(),
                    status="ACTIVE",
                    ttl_seconds=3600,
                    expires_at=now + timedelta(hours=1),
                    created_at=now,
                )
            )

    barrier = Barrier(2)

    def exchange(_index: int):
        barrier.wait(timeout=10)
        return provider.exchange_grant(raw_grant, now=datetime.now(UTC))

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(exchange, (1, 2)))
    assert sum(outcome is not None for outcome in outcomes) == 1
    assert sum(outcome is None for outcome in outcomes) == 1


def test_customer_session_idle_extension_and_absolute_deadline_are_enforced(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    now = datetime.now(UTC)
    provider, _raw_grant, exchanged = _exchange_customer_session(
        postgres_engine,
        scenario,
        now=now,
    )
    absolute_deadline = exchanged.context.absolute_expires_at

    with Session(postgres_engine, expire_on_commit=False) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            row = session.get(CustomerSession, exchanged.context.session_id)
            assert row is not None
            row.idle_expires_at = now + timedelta(minutes=15)
            row.expires_at = min(row.idle_expires_at, row.absolute_expires_at)

    touched = provider.resolve_session(
        exchanged.cookie_value,
        now=datetime.now(UTC),
        touch_idle=True,
    )
    assert touched is not None
    assert touched.idle_expires_at > now + timedelta(minutes=15)
    assert touched.idle_expires_at <= now + timedelta(minutes=30, seconds=5)
    assert touched.absolute_expires_at == absolute_deadline

    absolute_expired = provider.resolve_session(
        exchanged.cookie_value,
        now=absolute_deadline + timedelta(seconds=1),
        touch_idle=False,
    )
    assert absolute_expired is None


def test_customer_chat_acceptance_is_atomic_redacted_and_idempotent(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    provider, _grant, exchanged = _exchange_customer_session(postgres_engine, scenario)
    context = provider.resolve_session(
        exchanged.cookie_value,
        now=datetime.now(UTC),
        touch_idle=False,
    )
    assert context is not None
    persistence = _customer_chat_persistence(postgres_engine)
    command = _customer_message_command(
        context,
        text_value="Please email me at customer@example.test about the delivery.",
        key_digest=hashlib.sha256(b"same-customer-idempotency-key-0001").digest(),
        request_id="request-original",
    )

    response = persistence.accept_customer_message(context=context, command=command)
    replay = persistence.accept_customer_message(context=context, command=command)
    assert replay == response
    assert replay.request_id == "request-original"

    changed = _customer_message_command(
        context,
        text_value="Please change the delivery date.",
        key_digest=command.key_digest,
        request_id="request-changed",
    )
    with pytest.raises(CustomerChatRequestError) as conflict:
        persistence.accept_customer_message(context=context, command=changed)
    assert conflict.value.status_code == 409

    with Session(postgres_engine) as session:
        set_tenant_context(session, scenario.tenant_id)
        message = session.get(Message, response.message_id)
        idempotency = session.scalar(
            select(CustomerMessageIdempotency).where(
                CustomerMessageIdempotency.tenant_id == scenario.tenant_id,
                CustomerMessageIdempotency.customer_reference_id == scenario.customer_reference_id,
                CustomerMessageIdempotency.key_digest == command.key_digest,
            )
        )
        outbox = session.scalar(
            select(OutboxEvent).where(
                OutboxEvent.tenant_id == scenario.tenant_id,
                OutboxEvent.message_id == response.message_id,
            )
        )
        assert message is not None
        assert "customer@example.test" not in (message.body_redacted or "")
        assert "[REDACTED]" in (message.body_redacted or "")
        assert message.body_ciphertext is None
        assert message.pii_scrubbed is True
        assert idempotency is not None
        assert idempotency.expires_at - idempotency.created_at == timedelta(hours=24)
        assert idempotency.response_status_code == 202
        assert outbox is not None
        assert outbox.status == "PENDING"
        assert outbox.event_type == "CUSTOMER_CHAT_MESSAGE_ACCEPTED"


def test_customer_render_ack_is_server_timestamped_and_replayable(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine, conversation_status=ConversationStatus.ACTIVE.value)
    provider, _grant, exchanged = _exchange_customer_session(postgres_engine, scenario)
    context = provider.resolve_session(
        exchanged.cookie_value,
        now=datetime.now(UTC),
        touch_idle=False,
    )
    assert context is not None
    message_id = _add_customer_outbound_message(postgres_engine, scenario)

    with Session(postgres_engine, expire_on_commit=False) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            claim = claim_customer_outbound_message(
                session,
                tenant_id=scenario.tenant_id,
                customer_reference_id=scenario.customer_reference_id,
                message_id=message_id,
                worker_id="customer-webchat-test-worker",
                now=datetime.now(UTC),
            )
            assert claim is not None

    persistence = _customer_chat_persistence(postgres_engine)
    key_digest = hashlib.sha256(b"render-ack-idempotency-key-000001").digest()
    response = persistence.record_render_ack(
        context=context,
        message_id=message_id,
        operation_namespace=f"customer-render-ack:{message_id}",
        key_version=1,
        key_digest=key_digest,
        request_id="render-ack-original",
        now=datetime.now(UTC),
    )
    replay = persistence.record_render_ack(
        context=context,
        message_id=message_id,
        operation_namespace=f"customer-render-ack:{message_id}",
        key_version=1,
        key_digest=key_digest,
        request_id="render-ack-replay",
        now=datetime.now(UTC),
    )
    assert replay == response
    assert replay.request_id == "render-ack-original"

    with Session(postgres_engine) as session:
        set_tenant_context(session, scenario.tenant_id)
        message = session.get(Message, message_id)
        ack_rows = list(
            session.scalars(
                select(CustomerRenderAckIdempotency).where(
                    CustomerRenderAckIdempotency.tenant_id == scenario.tenant_id,
                    CustomerRenderAckIdempotency.message_id == message_id,
                )
            ).all()
        )
        assert message is not None
        assert message.display_state == "DISPLAYED"
        assert message.displayed_at == response.displayed_at
        assert len(ack_rows) == 1
        assert ack_rows[0].expires_at - ack_rows[0].created_at == timedelta(hours=24)


def test_stop_01_permanent_customer_suppression_cancels_queued_messages_and_enqueues_opt_out(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    second_conversation_id = _add_second_customer_conversation(postgres_engine, scenario)
    provider, _grant, exchanged = _exchange_customer_session(postgres_engine, scenario)
    context = provider.resolve_session(
        exchanged.cookie_value,
        now=datetime.now(UTC),
        touch_idle=False,
    )
    assert context is not None
    first_message_id = _add_customer_outbound_message(postgres_engine, scenario)
    second_message_id = _add_customer_outbound_message(
        postgres_engine,
        scenario,
        conversation_id=second_conversation_id,
    )
    persistence = _customer_chat_persistence(postgres_engine)
    command = _customer_message_command(
        context,
        text_value="STOP",
        key_digest=hashlib.sha256(b"stop-idempotency-key-00000000001").digest(),
        request_id="stop-01",
    )

    response = persistence.record_customer_stop(context=context, command=command)
    assert response.status == "QUEUED"

    with Session(postgres_engine) as session:
        set_tenant_context(session, scenario.tenant_id)
        suppression = session.scalar(
            select(CustomerCommunicationSuppression).where(
                CustomerCommunicationSuppression.tenant_id == scenario.tenant_id,
                CustomerCommunicationSuppression.customer_reference_id
                == scenario.customer_reference_id,
            )
        )
        messages = {
            row.id: row
            for row in session.scalars(
                select(Message).where(
                    Message.tenant_id == scenario.tenant_id,
                    Message.id.in_([first_message_id, second_message_id]),
                )
            ).all()
        }
        outboxes = {
            row.message_id: row
            for row in session.scalars(
                select(OutboxEvent).where(
                    OutboxEvent.tenant_id == scenario.tenant_id,
                    OutboxEvent.message_id.in_([first_message_id, second_message_id]),
                )
            ).all()
        }
        action_rows = list(
            session.scalars(
                select(Action).where(
                    Action.tenant_id == scenario.tenant_id,
                    Action.action_type == ActionType.OPT_OUT.value,
                )
            ).all()
        )
        conversations = list(
            session.scalars(
                select(Conversation).where(
                    Conversation.tenant_id == scenario.tenant_id,
                    Conversation.id.in_([scenario.conversation_id, second_conversation_id]),
                )
            ).all()
        )

    assert suppression is not None
    assert suppression.source_message_id == response.message_id
    assert {item.display_state for item in messages.values()} == {"SUPPRESSED"}
    assert {item.status for item in outboxes.values()} == {"CANCELLED"}
    assert {item.status for item in conversations} == {ConversationStatus.OPTED_OUT.value}
    assert len(action_rows) == 1
    assert action_rows[0].payload_ciphertext.startswith(b"test-encrypted:")
    assert action_rows[0].payload_ciphertext != b"{}"
    assert action_rows[0].authorization_evidence_redacted == {
        "confirmation_source": "CUSTOMER_WEB_CHAT_STOP",
        "explicit_stop": True,
        "policy_version": "customer-chat-stop-v1",
    }
    with Session(postgres_engine) as session:
        set_tenant_context(session, scenario.tenant_id)
        action_outbox_rows = list(
            session.scalars(
                select(OutboxEvent).where(
                    OutboxEvent.tenant_id == scenario.tenant_id,
                    OutboxEvent.action_id == action_rows[0].id,
                )
            ).all()
        )
    assert len(action_outbox_rows) == 1
    assert action_outbox_rows[0].status == "PENDING"


def test_stop_02_same_key_replays_original_acceptance_without_duplicate_side_effects(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    provider, _grant, exchanged = _exchange_customer_session(postgres_engine, scenario)
    context = provider.resolve_session(
        exchanged.cookie_value, now=datetime.now(UTC), touch_idle=False
    )
    assert context is not None
    persistence = _customer_chat_persistence(postgres_engine)
    command = _customer_message_command(
        context,
        text_value="STOP",
        key_digest=hashlib.sha256(b"stop-replay-idempotency-key-00001").digest(),
        request_id="stop-02-original",
    )
    first = persistence.record_customer_stop(context=context, command=command)
    second = persistence.record_customer_stop(context=context, command=command)
    assert first == second
    assert second.request_id == "stop-02-original"
    with Session(postgres_engine) as session:
        set_tenant_context(session, scenario.tenant_id)
        assert (
            session.scalar(
                select(func.count())
                .select_from(CustomerCommunicationSuppression)
                .where(
                    CustomerCommunicationSuppression.tenant_id == scenario.tenant_id,
                    CustomerCommunicationSuppression.customer_reference_id
                    == scenario.customer_reference_id,
                )
            )
            == 1
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(Action)
                .where(
                    Action.tenant_id == scenario.tenant_id,
                    Action.action_type == ActionType.OPT_OUT.value,
                )
            )
            == 1
        )


def test_stop_03_same_idempotency_key_with_changed_request_hash_conflicts(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    provider, _grant, exchanged = _exchange_customer_session(postgres_engine, scenario)
    context = provider.resolve_session(
        exchanged.cookie_value, now=datetime.now(UTC), touch_idle=False
    )
    assert context is not None
    persistence = _customer_chat_persistence(postgres_engine)
    digest = hashlib.sha256(b"stop-conflict-idempotency-key-0001").digest()
    first = _customer_message_command(
        context,
        text_value="STOP",
        key_digest=digest,
        request_id="stop-03-original",
    )
    persistence.record_customer_stop(context=context, command=first)
    changed = _customer_message_command(
        context,
        text_value="STOP",
        key_digest=digest,
        request_id="stop-03-changed",
        request_hash=hashlib.sha256(b"changed-canonical-request-hash").digest(),
    )
    with pytest.raises(CustomerChatRequestError) as conflict:
        persistence.record_customer_stop(context=context, command=changed)
    assert conflict.value.status_code == 409


def test_stop_04_stop_first_blocks_later_outbound_send_claim(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    provider, _grant, exchanged = _exchange_customer_session(postgres_engine, scenario)
    context = provider.resolve_session(
        exchanged.cookie_value, now=datetime.now(UTC), touch_idle=False
    )
    assert context is not None
    message_id = _add_customer_outbound_message(postgres_engine, scenario)
    persistence = _customer_chat_persistence(postgres_engine)
    stop = _customer_message_command(
        context,
        text_value="STOP",
        key_digest=hashlib.sha256(b"stop-first-ordering-key-00000001").digest(),
        request_id="stop-04",
    )
    persistence.record_customer_stop(context=context, command=stop)

    with Session(postgres_engine, expire_on_commit=False) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            claim = claim_customer_outbound_message(
                session,
                tenant_id=scenario.tenant_id,
                customer_reference_id=scenario.customer_reference_id,
                message_id=message_id,
                worker_id="stop-first-test-worker",
                now=datetime.now(UTC),
            )
    assert claim is None
    with Session(postgres_engine) as session:
        set_tenant_context(session, scenario.tenant_id)
        message = session.get(Message, message_id)
        outbox = session.scalar(
            select(OutboxEvent).where(
                OutboxEvent.tenant_id == scenario.tenant_id,
                OutboxEvent.message_id == message_id,
            )
        )
        assert message is not None and message.display_state == "SUPPRESSED"
        assert outbox is not None and outbox.status == "CANCELLED"


def test_stop_05_send_claim_first_remains_in_flight_after_stop(
    postgres_engine: Engine,
) -> None:
    # This race test exercises a send claim acquired before STOP in an ordinary
    # customer conversation. HUMAN_QUEUE is covered separately by the final
    # transactional outbound-claim authorization tests.
    scenario = _seed_scenario(
        postgres_engine,
        conversation_status=ConversationStatus.AWAITING_CONFIRMATION.value,
    )
    provider, _grant, exchanged = _exchange_customer_session(postgres_engine, scenario)
    context = provider.resolve_session(
        exchanged.cookie_value, now=datetime.now(UTC), touch_idle=False
    )
    assert context is not None
    message_id = _add_customer_outbound_message(postgres_engine, scenario)
    with Session(postgres_engine, expire_on_commit=False) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            claim = claim_customer_outbound_message(
                session,
                tenant_id=scenario.tenant_id,
                customer_reference_id=scenario.customer_reference_id,
                message_id=message_id,
                worker_id="claim-first-test-worker",
                now=datetime.now(UTC),
            )
            assert claim is not None

    persistence = _customer_chat_persistence(postgres_engine)
    stop = _customer_message_command(
        context,
        text_value="STOP",
        key_digest=hashlib.sha256(b"claim-first-ordering-key-0000001").digest(),
        request_id="stop-05",
    )
    persistence.record_customer_stop(context=context, command=stop)
    with Session(postgres_engine) as session:
        set_tenant_context(session, scenario.tenant_id)
        message = session.get(Message, message_id)
        outbox = session.scalar(
            select(OutboxEvent).where(
                OutboxEvent.tenant_id == scenario.tenant_id,
                OutboxEvent.message_id == message_id,
            )
        )
        assert message is not None and message.display_state == "AVAILABLE"
        assert message.available_at == claim.lease_expires_at - timedelta(seconds=45)
        assert outbox is not None and outbox.status == "LEASED"
        assert outbox.lease_owner == "claim-first-test-worker"


def test_stop_06_duplicate_stop_with_new_key_does_not_enqueue_second_opt_out_action(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    provider, _grant, exchanged = _exchange_customer_session(postgres_engine, scenario)
    context = provider.resolve_session(
        exchanged.cookie_value, now=datetime.now(UTC), touch_idle=False
    )
    assert context is not None
    persistence = _customer_chat_persistence(postgres_engine)
    for index in (1, 2):
        command = _customer_message_command(
            context,
            text_value="STOP",
            key_digest=hashlib.sha256(f"duplicate-stop-key-{index}-000000".encode()).digest(),
            request_id=f"stop-06-{index}",
        )
        persistence.record_customer_stop(context=context, command=command)
    with Session(postgres_engine) as session:
        set_tenant_context(session, scenario.tenant_id)
        assert (
            session.scalar(
                select(func.count())
                .select_from(CustomerCommunicationSuppression)
                .where(
                    CustomerCommunicationSuppression.tenant_id == scenario.tenant_id,
                    CustomerCommunicationSuppression.customer_reference_id
                    == scenario.customer_reference_id,
                )
            )
            == 1
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(Action)
                .where(
                    Action.tenant_id == scenario.tenant_id,
                    Action.action_type == ActionType.OPT_OUT.value,
                )
            )
            == 1
        )


def test_stop_07_new_inbound_message_is_rejected_after_permanent_suppression(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    provider, _grant, exchanged = _exchange_customer_session(postgres_engine, scenario)
    context = provider.resolve_session(
        exchanged.cookie_value, now=datetime.now(UTC), touch_idle=False
    )
    assert context is not None
    persistence = _customer_chat_persistence(postgres_engine)
    stop = _customer_message_command(
        context,
        text_value="STOP",
        key_digest=hashlib.sha256(b"stop-07-idempotency-key-00000001").digest(),
        request_id="stop-07",
    )
    persistence.record_customer_stop(context=context, command=stop)
    normal = _customer_message_command(
        context,
        text_value="Please resume delivery updates.",
        key_digest=hashlib.sha256(b"no-reopt-in-idempotency-key-0001").digest(),
        request_id="stop-07-reoptin",
    )
    with pytest.raises(CustomerChatRequestError) as denied:
        persistence.accept_customer_message(context=context, command=normal)
    assert denied.value.code == "CUSTOMER_OPTED_OUT"


def test_stop_08_suppression_is_append_only_under_application_role(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    provider, _grant, exchanged = _exchange_customer_session(postgres_engine, scenario)
    context = provider.resolve_session(
        exchanged.cookie_value, now=datetime.now(UTC), touch_idle=False
    )
    assert context is not None
    persistence = _customer_chat_persistence(postgres_engine)
    stop = _customer_message_command(
        context,
        text_value="STOP",
        key_digest=hashlib.sha256(b"stop-08-idempotency-key-00000001").digest(),
        request_id="stop-08",
    )
    persistence.record_customer_stop(context=context, command=stop)
    with Session(postgres_engine) as session:
        with pytest.raises(Exception):
            with session.begin():
                set_tenant_context(session, scenario.tenant_id)
                suppression = session.scalar(
                    select(CustomerCommunicationSuppression).where(
                        CustomerCommunicationSuppression.tenant_id == scenario.tenant_id,
                        CustomerCommunicationSuppression.customer_reference_id
                        == scenario.customer_reference_id,
                    )
                )
                assert suppression is not None
                session.delete(suppression)


def test_stop_09_concurrent_stop_and_send_claim_are_customer_row_serialized(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    provider, _grant, exchanged = _exchange_customer_session(postgres_engine, scenario)
    context = provider.resolve_session(
        exchanged.cookie_value, now=datetime.now(UTC), touch_idle=False
    )
    assert context is not None
    message_id = _add_customer_outbound_message(postgres_engine, scenario)
    persistence = _customer_chat_persistence(postgres_engine)
    barrier = Barrier(2)

    def claim_send():
        with Session(postgres_engine, expire_on_commit=False) as session:
            with session.begin():
                set_tenant_context(session, scenario.tenant_id)
                barrier.wait(timeout=10)
                return claim_customer_outbound_message(
                    session,
                    tenant_id=scenario.tenant_id,
                    customer_reference_id=scenario.customer_reference_id,
                    message_id=message_id,
                    worker_id="concurrent-ordering-worker",
                    now=datetime.now(UTC),
                )

    def record_stop():
        barrier.wait(timeout=10)
        command = _customer_message_command(
            context,
            text_value="STOP",
            key_digest=hashlib.sha256(b"stop-race-idempotency-key-000001").digest(),
            request_id="stop-09-race",
        )
        persistence.record_customer_stop(context=context, command=command)
        return True

    with ThreadPoolExecutor(max_workers=2) as executor:
        claim_future = executor.submit(claim_send)
        stop_future = executor.submit(record_stop)
        claimed = claim_future.result(timeout=20)
        assert stop_future.result(timeout=20) is True

    with Session(postgres_engine) as session:
        set_tenant_context(session, scenario.tenant_id)
        message = session.get(Message, message_id)
        outbox = session.scalar(
            select(OutboxEvent).where(
                OutboxEvent.tenant_id == scenario.tenant_id,
                OutboxEvent.message_id == message_id,
            )
        )
        assert message is not None and outbox is not None
        if claimed is None:
            assert message.display_state == "SUPPRESSED"
            assert outbox.status == "CANCELLED"
        else:
            assert message.display_state == "AVAILABLE"
            assert outbox.status == "LEASED"


def test_stop_10_customer_timeline_contains_only_redacted_stop_metadata(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    provider, _grant, exchanged = _exchange_customer_session(postgres_engine, scenario)
    context = provider.resolve_session(
        exchanged.cookie_value, now=datetime.now(UTC), touch_idle=False
    )
    assert context is not None
    persistence = _customer_chat_persistence(postgres_engine)
    command = _customer_message_command(
        context,
        text_value="STOP",
        key_digest=hashlib.sha256(b"stop-10-idempotency-key-00000001").digest(),
        request_id="stop-10",
    )
    persistence.record_customer_stop(context=context, command=command)
    with Session(postgres_engine) as session:
        set_tenant_context(session, scenario.tenant_id)
        timeline = list(
            session.scalars(
                select(ShipmentTimelineEvent).where(
                    ShipmentTimelineEvent.tenant_id == scenario.tenant_id,
                    ShipmentTimelineEvent.conversation_id == scenario.conversation_id,
                )
            ).all()
        )
    assert timeline
    assert all(
        "STOP" not in str(event.detail_redacted).upper()
        or "CUSTOMER_STOP" in str(event.detail_redacted)
        for event in timeline
    )
    assert all(
        "customer" not in str(event.detail_redacted).lower()
        or "customer_stop" in str(event.detail_redacted).lower()
        for event in timeline
    )

    with pytest.raises(DBAPIError):
        with Session(postgres_engine, expire_on_commit=False) as session:
            with session.begin():
                set_tenant_context(session, scenario.tenant_id)
                event_row = session.get(ShipmentTimelineEvent, timeline[0].id)
                assert event_row is not None
                event_row.detail_redacted = {"tampered": "operator supplied customer text"}
                session.flush()


def test_customer_grant_expired_and_revoked_tokens_cannot_resolve(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    provider = _customer_session_provider(postgres_engine)
    now = datetime.now(UTC)
    expired_grant = secrets.token_urlsafe(32)
    with Session(postgres_engine, expire_on_commit=False) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            session.add(
                CustomerAccessGrant(
                    id=uuid4(),
                    tenant_id=scenario.tenant_id,
                    conversation_id=scenario.conversation_id,
                    token_digest=hashlib.sha256(expired_grant.encode("utf-8")).digest(),
                    status="ACTIVE",
                    ttl_seconds=3600,
                    created_at=now - timedelta(hours=2),
                    expires_at=now - timedelta(hours=1),
                )
            )
    assert provider.exchange_grant(expired_grant, now=now) is None

    provider, _raw_grant, exchanged = _exchange_customer_session(
        postgres_engine,
        scenario,
        now=now,
    )
    with Session(postgres_engine, expire_on_commit=False) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            row = session.get(CustomerSession, exchanged.context.session_id)
            assert row is not None
            row.status = "REVOKED"
            row.revoked_at = now
    assert (
        provider.resolve_session(
            exchanged.cookie_value,
            now=now,
            touch_idle=False,
        )
        is None
    )


def test_customer_persistence_rejects_forged_cross_tenant_context(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    provider, _grant, exchanged = _exchange_customer_session(postgres_engine, scenario)
    context = provider.resolve_session(
        exchanged.cookie_value,
        now=datetime.now(UTC),
        touch_idle=False,
    )
    assert context is not None
    forged_context = replace(context, tenant_id=uuid4())
    persistence = _customer_chat_persistence(postgres_engine)
    with pytest.raises(CustomerChatRequestError) as denied:
        persistence.get_customer_conversation(
            context=forged_context,
            request_id="forged-cross-tenant",
        )
    assert denied.value.status_code == 401


def test_customer_message_acceptance_rolls_back_message_idempotency_and_outbox_together(
    postgres_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    provider, _grant, exchanged = _exchange_customer_session(postgres_engine, scenario)
    context = provider.resolve_session(
        exchanged.cookie_value,
        now=datetime.now(UTC),
        touch_idle=False,
    )
    assert context is not None
    persistence = _customer_chat_persistence(postgres_engine)
    command = _customer_message_command(
        context,
        text_value="I need to change the delivery date.",
        key_digest=hashlib.sha256(b"rollback-atomic-message-key-00001").digest(),
        request_id="rollback-atomic-message",
    )

    def fail_before_outbox(**_kwargs):
        raise RuntimeError("synthetic outbox persistence failure")

    monkeypatch.setattr(
        customer_chat_persistence_module,
        "_message_outbox",
        fail_before_outbox,
    )
    with pytest.raises(RuntimeError, match="synthetic outbox"):
        persistence.accept_customer_message(context=context, command=command)

    with Session(postgres_engine) as session:
        set_tenant_context(session, scenario.tenant_id)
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
            == 0
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(CustomerMessageIdempotency)
                .where(
                    CustomerMessageIdempotency.tenant_id == scenario.tenant_id,
                    CustomerMessageIdempotency.customer_reference_id
                    == scenario.customer_reference_id,
                    CustomerMessageIdempotency.key_digest == command.key_digest,
                )
            )
            == 0
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(OutboxEvent)
                .where(
                    OutboxEvent.tenant_id == scenario.tenant_id,
                    OutboxEvent.event_type == "CUSTOMER_CHAT_MESSAGE_ACCEPTED",
                )
            )
            == 0
        )


@pytest.mark.parametrize(
    ("display_state", "available_at", "displayed_at"),
    [
        ("AVAILABLE", datetime.now(UTC), None),
        ("DISPLAYED", datetime.now(UTC), datetime.now(UTC) + timedelta(seconds=1)),
    ],
)
def test_customer_message_cannot_be_inserted_as_available_or_displayed(
    postgres_engine: Engine,
    display_state: str,
    available_at: datetime | None,
    displayed_at: datetime | None,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    with pytest.raises(IntegrityError):
        with Session(postgres_engine, expire_on_commit=False) as session:
            with session.begin():
                set_tenant_context(session, scenario.tenant_id)
                session.add(
                    Message(
                        id=uuid4(),
                        tenant_id=scenario.tenant_id,
                        conversation_id=scenario.conversation_id,
                        direction="OUTBOUND",
                        channel="RELAYX_WEB_CHAT",
                        body_redacted="Synthetic delivery notice.",
                        pii_scrubbed=True,
                        display_state=display_state,
                        available_at=available_at,
                        displayed_at=displayed_at,
                    )
                )
                session.flush()


def test_customer_session_created_at_and_absolute_deadline_are_immutable(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    provider, _grant, exchanged = _exchange_customer_session(postgres_engine, scenario)
    assert (
        provider.resolve_session(
            exchanged.cookie_value,
            now=datetime.now(UTC),
            touch_idle=False,
        )
        is not None
    )

    with pytest.raises(DBAPIError):
        with Session(postgres_engine, expire_on_commit=False) as session:
            with session.begin():
                set_tenant_context(session, scenario.tenant_id)
                row = session.get(CustomerSession, exchanged.context.session_id)
                assert row is not None
                row.absolute_expires_at += timedelta(minutes=1)
                row.expires_at = min(row.idle_expires_at, row.absolute_expires_at)
                session.flush()

    with pytest.raises(DBAPIError):
        with Session(postgres_engine, expire_on_commit=False) as session:
            with session.begin():
                set_tenant_context(session, scenario.tenant_id)
                row = session.get(CustomerSession, exchanged.context.session_id)
                assert row is not None
                row.created_at += timedelta(seconds=1)
                session.flush()


def test_stop_factory_prepares_crypto_before_database_session_and_builds_inside(
    postgres_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    provider, _grant, exchanged = _exchange_customer_session(postgres_engine, scenario)
    context = provider.resolve_session(
        exchanged.cookie_value,
        now=datetime.now(UTC),
        touch_idle=False,
    )
    assert context is not None

    class _Resolver:
        @staticmethod
        def current_key() -> CustomerOptOutHmacKeyMaterial:
            return CustomerOptOutHmacKeyMaterial(
                key_version=1,
                secret=b"stop-boundary-test-hmac-key-00001",
            )

    delegate = CustomerOptOutActionFactory(
        key_resolver=_Resolver(),
        payload_encryptor=lambda _tenant_id, plaintext: EncryptedCustomerPayload(
            ciphertext=b"prepared:" + plaintext,
            key_ref="kms://test/customer-stop",
            key_version=1,
        ),
    )
    phases: list[str] = []
    session_open = False

    class _TrackingFactory:
        def prepare_opt_out_action(self, *, tenant_id, customer_reference_id):
            assert session_open is False
            phases.append("prepare")
            return delegate.prepare_opt_out_action(
                tenant_id=tenant_id,
                customer_reference_id=customer_reference_id,
            )

        def build_opt_out_action(self, **kwargs):
            assert session_open is True
            assert kwargs["session"].in_transaction() is True
            phases.append("build")
            return delegate.build_opt_out_action(**kwargs)

    real_session = customer_chat_persistence_module.Session

    class _SessionContext:
        def __init__(self, *args, **kwargs):
            self._session = real_session(*args, **kwargs)

        def __enter__(self):
            nonlocal session_open
            session_open = True
            return self._session.__enter__()

        def __exit__(self, exc_type, exc_value, traceback):
            nonlocal session_open
            try:
                return self._session.__exit__(exc_type, exc_value, traceback)
            finally:
                session_open = False

    monkeypatch.setattr(customer_chat_persistence_module, "Session", _SessionContext)
    persistence = PostgresCustomerChatPersistence(
        postgres_engine,
        opt_out_action_factory=_TrackingFactory(),
    )
    command = _customer_message_command(
        context,
        text_value="STOP",
        key_digest=hashlib.sha256(b"prepared-stop-boundary-key-00001").digest(),
        request_id="prepared-stop-boundary",
    )
    persistence.record_customer_stop(context=context, command=command)
    assert phases == ["prepare", "build"]
    assert session_open is False


def test_stop_preparation_failure_is_sanitized_before_any_database_write(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    provider, _grant, exchanged = _exchange_customer_session(postgres_engine, scenario)
    context = provider.resolve_session(
        exchanged.cookie_value,
        now=datetime.now(UTC),
        touch_idle=False,
    )
    assert context is not None

    class _FailingFactory:
        def prepare_opt_out_action(self, **_kwargs):
            raise CustomerOptOutActionError("secret-manager internal detail")

        def build_opt_out_action(self, **_kwargs):
            raise AssertionError("builder must not run after failed preparation")

    persistence = PostgresCustomerChatPersistence(
        postgres_engine,
        opt_out_action_factory=_FailingFactory(),
    )
    command = _customer_message_command(
        context,
        text_value="STOP",
        key_digest=hashlib.sha256(b"failed-stop-preparation-key-0001").digest(),
        request_id="failed-stop-preparation",
    )
    with pytest.raises(CustomerChatPersistenceError) as failure:
        persistence.record_customer_stop(context=context, command=command)
    assert failure.value.code == "PERSISTENCE_UNAVAILABLE"
    assert "secret-manager" not in str(failure.value)

    with Session(postgres_engine) as session:
        set_tenant_context(session, scenario.tenant_id)
        assert (
            session.scalar(
                select(func.count())
                .select_from(CustomerCommunicationSuppression)
                .where(
                    CustomerCommunicationSuppression.tenant_id == scenario.tenant_id,
                    CustomerCommunicationSuppression.customer_reference_id
                    == scenario.customer_reference_id,
                )
            )
            == 0
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(Action)
                .where(
                    Action.tenant_id == scenario.tenant_id,
                    Action.action_type == ActionType.OPT_OUT.value,
                )
            )
            == 0
        )


def test_customer_turn_claim_is_serialized_for_two_workers(postgres_engine: Engine) -> None:
    scenario = _seed_scenario(postgres_engine)
    provider, _grant, exchanged = _exchange_customer_session(postgres_engine, scenario)
    now = datetime.now(UTC)
    context = provider.resolve_session(exchanged.cookie_value, now=now, touch_idle=False)
    assert context is not None
    persistence = _customer_chat_persistence(postgres_engine)
    command = _customer_message_command(
        context,
        text_value="Please contact me about my delivery.",
        key_digest=hashlib.sha256(b"customer-turn-race-key-000000001").digest(),
        request_id="customer-turn-race",
        now=now,
    )
    queued = persistence.accept_customer_message(context=context, command=command)
    barrier = Barrier(2)

    def claim(worker_id: str):
        barrier.wait(timeout=10)
        return persistence.claim_next_customer_turn(
            tenant_id=scenario.tenant_id,
            worker_id=worker_id,
            now=now,
            lease_seconds=30,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(claim, "turn-worker-a")
        second = executor.submit(claim, "turn-worker-b")
        claims = [first.result(timeout=20), second.result(timeout=20)]

    winners = [claim for claim in claims if claim is not None]
    assert len(winners) == 1
    with Session(postgres_engine) as session:
        set_tenant_context(session, scenario.tenant_id)
        outbox = session.scalar(
            select(OutboxEvent).where(
                OutboxEvent.tenant_id == scenario.tenant_id,
                OutboxEvent.message_id == queued.message_id,
            )
        )
        assert outbox is not None
        assert outbox.status == "LEASED"
        assert outbox.fencing_token == 1
        assert outbox.lease_owner == winners[0].worker_id


def test_customer_turn_expired_lease_fences_stale_worker_and_completion_replays_once(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    provider, _grant, exchanged = _exchange_customer_session(postgres_engine, scenario)
    started_at = datetime.now(UTC)
    context = provider.resolve_session(
        exchanged.cookie_value,
        now=started_at,
        touch_idle=False,
    )
    assert context is not None
    persistence = _customer_chat_persistence(postgres_engine)
    command = _customer_message_command(
        context,
        text_value="Please contact me about my delivery.",
        key_digest=hashlib.sha256(b"customer-turn-lease-key-00000001").digest(),
        request_id="customer-turn-lease",
        now=started_at,
    )
    queued = persistence.accept_customer_message(context=context, command=command)

    stale_claim = persistence.claim_next_customer_turn(
        tenant_id=scenario.tenant_id,
        worker_id="turn-worker-stale",
        now=started_at,
        lease_seconds=5,
    )
    assert stale_claim is not None
    reclaimed_at = started_at + timedelta(seconds=6)
    current_claim = persistence.claim_next_customer_turn(
        tenant_id=scenario.tenant_id,
        worker_id="turn-worker-current",
        now=reclaimed_at,
        lease_seconds=5,
    )
    assert current_claim is not None
    assert current_claim.outbox_id == stale_claim.outbox_id
    assert current_claim.fencing_token == stale_claim.fencing_token + 1
    assert current_claim.worker_id == "turn-worker-current"

    result = ConversationTurnResult(
        extraction=None,
        decision=ConversationDecision(
            kind=DecisionKind.SUPPRESS_OUTBOUND,
            suppress_outbound=True,
            reason="human-owned conversation is not eligible for automated outbound",
        ),
        reply_text="",
        redaction_replacements=0,
        interpreter_used=False,
        prompt_version=None,
    )
    with pytest.raises(CustomerChatRequestError) as stale:
        persistence.complete_customer_turn(
            claim=stale_claim,
            result=result,
            now=reclaimed_at,
        )
    assert stale.value.code == "CUSTOMER_TURN_CLAIM_STALE"

    completed_at = reclaimed_at + timedelta(seconds=1)
    first_completion = persistence.complete_customer_turn(
        claim=current_claim,
        result=result,
        now=completed_at,
    )
    replay = persistence.complete_customer_turn(
        claim=current_claim,
        result=result,
        now=completed_at + timedelta(seconds=1),
    )
    assert first_completion.replayed is False
    assert replay.replayed is True
    assert replay.source_message_id == first_completion.source_message_id == queued.message_id
    assert replay.outcome_id == first_completion.outcome_id
    assert replay.reply_message_id == first_completion.reply_message_id is None

    with Session(postgres_engine) as session:
        set_tenant_context(session, scenario.tenant_id)
        completion_records = list(
            session.scalars(
                select(CustomerTurnCompletionRecord).where(
                    CustomerTurnCompletionRecord.tenant_id == scenario.tenant_id,
                    CustomerTurnCompletionRecord.source_message_id == queued.message_id,
                )
            ).all()
        )
        outcomes = list(
            session.scalars(
                select(ConversationOutcome).where(
                    ConversationOutcome.tenant_id == scenario.tenant_id,
                    ConversationOutcome.source_message_id == queued.message_id,
                )
            ).all()
        )
        outbox = session.scalar(
            select(OutboxEvent).where(
                OutboxEvent.tenant_id == scenario.tenant_id,
                OutboxEvent.message_id == queued.message_id,
                OutboxEvent.event_type == "CUSTOMER_CHAT_MESSAGE_ACCEPTED",
            )
        )
        assert len(completion_records) == 1
        assert len(outcomes) == 1
        assert len(completion_records[0].result_hash) == 32
        assert outbox is not None
        assert outbox.status == "PUBLISHED"
        assert outbox.lease_owner is None
        assert outbox.lease_expires_at is None


def _add_customer_proposal(
    engine: Engine,
    scenario: OwnershipScenario,
    *,
    source_message_id: UUID,
    now: datetime,
) -> UUID:
    local_date = (now + timedelta(days=1)).astimezone(ZoneInfo("Asia/Kolkata")).date()
    while local_date.weekday() == 6:
        local_date += timedelta(days=1)
    proposal_id = uuid4()
    with Session(engine, expire_on_commit=False) as session:
        with session.begin():
            set_tenant_context(session, scenario.tenant_id)
            session.add(
                CustomerProposal(
                    id=proposal_id,
                    tenant_id=scenario.tenant_id,
                    customer_reference_id=scenario.customer_reference_id,
                    conversation_id=scenario.conversation_id,
                    shipment_id=scenario.shipment_id,
                    source_message_id=source_message_id,
                    action_type=ActionType.REATTEMPT.value,
                    payload_redacted={
                        "date": local_date.isoformat(),
                        "slot": "morning",
                    },
                    status="PENDING",
                    expires_at=now + timedelta(minutes=10),
                    created_at=now,
                )
            )
            session.flush()
    return proposal_id


def test_customer_proposal_explicit_confirmation_is_idempotent_and_conflict_safe(
    postgres_engine: Engine,
) -> None:
    now = datetime.now(UTC)
    scenario = _seed_scenario(
        postgres_engine,
        conversation_status=ConversationStatus.AWAITING_CONFIRMATION.value,
    )
    provider, _grant, exchanged = _exchange_customer_session(
        postgres_engine,
        scenario,
        now=now,
    )
    context = provider.resolve_session(exchanged.cookie_value, now=now, touch_idle=False)
    assert context is not None
    persistence = _customer_chat_persistence(postgres_engine, with_proposals=True)
    queued = persistence.accept_customer_message(
        context=context,
        command=_customer_message_command(
            context,
            text_value="Please try delivery tomorrow morning.",
            key_digest=hashlib.sha256(b"proposal-source-message-key").digest(),
            request_id="proposal-source-message",
            now=now,
        ),
    )
    proposal_id = _add_customer_proposal(
        postgres_engine,
        scenario,
        source_message_id=queued.message_id,
        now=now,
    )
    key_digest = hashlib.sha256(b"explicit-proposal-confirmation-key").digest()
    request_hash = hashlib.sha256(b"explicit-proposal-confirmation-request").digest()
    confirmation_args = {
        "context": context,
        "proposal_id": proposal_id,
        "operation_namespace": customer_chat_persistence_module.CUSTOMER_PROPOSAL_CONFIRMATION_NAMESPACE,
        "key_version": 3,
        "key_digest": key_digest,
        "request_hash": request_hash,
        "request_id": "proposal-confirmation-request",
    }

    first = persistence.confirm_customer_proposal(
        **confirmation_args,
        now=now + timedelta(seconds=1),
    )
    replay = persistence.confirm_customer_proposal(
        **confirmation_args,
        now=now + timedelta(seconds=2),
    )
    assert first.status == replay.status == "CONFIRMED"
    assert first.replayed is False
    assert replay.replayed is True
    assert replay.action_id == first.action_id
    assert replay.outbox_id == first.outbox_id

    with pytest.raises(CustomerChatRequestError) as conflict:
        persistence.confirm_customer_proposal(
            **{**confirmation_args, "request_hash": hashlib.sha256(b"changed-request").digest()},
            now=now + timedelta(seconds=3),
        )
    assert conflict.value.code == "IDEMPOTENCY_CONFLICT"

    with Session(postgres_engine) as session:
        set_tenant_context(session, scenario.tenant_id)
        proposal = session.get(CustomerProposal, proposal_id)
        conversation = session.get(Conversation, scenario.conversation_id)
        actions = list(
            session.scalars(
                select(Action).where(
                    Action.tenant_id == scenario.tenant_id,
                    Action.action_type == ActionType.REATTEMPT.value,
                )
            ).all()
        )
        outbox = session.scalar(
            select(OutboxEvent).where(
                OutboxEvent.tenant_id == scenario.tenant_id,
                OutboxEvent.action_id == first.action_id,
                OutboxEvent.event_type == "TMS_ACTION_DISPATCH",
            )
        )
        confirmations = list(
            session.scalars(
                select(ShipmentTimelineEvent).where(
                    ShipmentTimelineEvent.tenant_id == scenario.tenant_id,
                    ShipmentTimelineEvent.event_type == "CUSTOMER_PROPOSAL_CONFIRMED",
                )
            ).all()
        )
        assert proposal is not None and proposal.status == "CONFIRMED"
        assert proposal.confirmed_by == "CUSTOMER_EXPLICIT_CONFIRMATION"
        assert proposal.confirmation_source == "CUSTOMER_WEB_CHAT_CONFIRM_BUTTON"
        assert proposal.confirmation_key_digest == key_digest
        assert proposal.confirmation_request_hash == request_hash
        assert conversation is not None
        assert conversation.status == ConversationStatus.ACTION_PENDING.value
        assert len(actions) == 1
        assert actions[0].id == first.action_id
        assert actions[0].authorized_by == "CUSTOMER_EXPLICIT_CONFIRMATION"
        assert actions[0].authorization_evidence_redacted["explicit_confirmation"] is True
        assert outbox is not None
        assert len(confirmations) == 1


def test_customer_stop_cancels_pending_proposal_before_action_creation(
    postgres_engine: Engine,
) -> None:
    now = datetime.now(UTC)
    scenario = _seed_scenario(
        postgres_engine,
        conversation_status=ConversationStatus.AWAITING_CONFIRMATION.value,
    )
    provider, _grant, exchanged = _exchange_customer_session(
        postgres_engine,
        scenario,
        now=now,
    )
    context = provider.resolve_session(exchanged.cookie_value, now=now, touch_idle=False)
    assert context is not None
    persistence = _customer_chat_persistence(postgres_engine, with_proposals=True)
    queued = persistence.accept_customer_message(
        context=context,
        command=_customer_message_command(
            context,
            text_value="Please try delivery tomorrow morning.",
            key_digest=hashlib.sha256(b"stop-proposal-source-message-key").digest(),
            request_id="stop-proposal-source-message",
            now=now,
        ),
    )
    proposal_id = _add_customer_proposal(
        postgres_engine,
        scenario,
        source_message_id=queued.message_id,
        now=now,
    )
    persistence.record_customer_stop(
        context=context,
        command=_customer_message_command(
            context,
            text_value="STOP",
            key_digest=hashlib.sha256(b"customer-stop-before-confirmation").digest(),
            request_id="customer-stop-before-confirmation",
            now=now + timedelta(seconds=1),
        ),
    )

    with pytest.raises(CustomerChatRequestError) as blocked:
        persistence.confirm_customer_proposal(
            context=context,
            proposal_id=proposal_id,
            operation_namespace=customer_chat_persistence_module.CUSTOMER_PROPOSAL_CONFIRMATION_NAMESPACE,
            key_version=3,
            key_digest=hashlib.sha256(b"stop-confirmation-key").digest(),
            request_hash=hashlib.sha256(b"stop-confirmation-request").digest(),
            request_id="stop-confirmation-request",
            now=now + timedelta(seconds=2),
        )
    assert blocked.value.code == "CUSTOMER_COMMUNICATION_SUPPRESSED"

    with Session(postgres_engine) as session:
        set_tenant_context(session, scenario.tenant_id)
        proposal = session.get(CustomerProposal, proposal_id)
        actions = list(
            session.scalars(
                select(Action).where(
                    Action.tenant_id == scenario.tenant_id,
                    Action.action_type == ActionType.REATTEMPT.value,
                )
            ).all()
        )
        suppressions = list(
            session.scalars(
                select(CustomerCommunicationSuppression).where(
                    CustomerCommunicationSuppression.tenant_id == scenario.tenant_id,
                    CustomerCommunicationSuppression.customer_reference_id
                    == scenario.customer_reference_id,
                )
            ).all()
        )
        assert proposal is not None and proposal.status == "CANCELLED"
        assert len(suppressions) == 1
        assert actions == []


def test_shipment_timeline_event_delete_and_parent_cascade_are_rejected(
    postgres_engine: Engine,
) -> None:
    """Append-only timeline evidence survives direct deletion and shipment cascade."""
    scenario = _seed_scenario(postgres_engine)
    timeline_id = uuid4()
    now = datetime.now(UTC)

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        session.add(
            ShipmentTimelineEvent(
                id=timeline_id,
                tenant_id=scenario.tenant_id,
                shipment_id=scenario.shipment_id,
                ndr_event_id=None,
                conversation_id=None,
                action_id=None,
                source="RELAYX",
                event_type="APPEND_ONLY_DELETE_REGRESSION",
                external_event_hash=None,
                detail_redacted={"fixture": "synthetic-append-only-canary"},
                occurred_at=now,
            )
        )

    with pytest.raises(DBAPIError) as direct_delete:
        with Session(postgres_engine) as session, session.begin():
            set_tenant_context(session, scenario.tenant_id)
            row = session.get(ShipmentTimelineEvent, timeline_id)
            assert row is not None
            session.delete(row)
            session.flush()
    assert "shipment_timeline_events" in str(direct_delete.value.orig)
    assert "append-only" in str(direct_delete.value.orig).lower()

    # A parent deletion would normally cascade to its timeline children. The
    # trigger must reject that implicit DELETE too, preserving the evidence.
    with pytest.raises(DBAPIError) as cascade_delete:
        with Session(postgres_engine) as session, session.begin():
            set_tenant_context(session, scenario.tenant_id)
            shipment = session.get(Shipment, scenario.shipment_id)
            assert shipment is not None
            session.delete(shipment)
            session.flush()
    assert "shipment_timeline_events" in str(cascade_delete.value.orig)
    assert "append-only" in str(cascade_delete.value.orig).lower()

    with Session(postgres_engine) as session:
        set_tenant_context(session, scenario.tenant_id)
        assert session.get(Shipment, scenario.shipment_id) is not None
        assert session.get(ShipmentTimelineEvent, timeline_id) is not None


def test_action_attempt_event_update_and_delete_are_rejected(
    postgres_engine: Engine,
) -> None:
    """Executor provenance events cannot be rewritten or removed after commit."""
    scenario = _seed_scenario(postgres_engine)
    action_id = uuid4()
    attempt_id = uuid4()
    event_id = uuid4()
    payload_hash = b"p" * 64
    now = datetime.now(UTC)

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        session.add(
            Action(
                id=action_id,
                tenant_id=scenario.tenant_id,
                shipment_id=scenario.shipment_id,
                conversation_id=scenario.conversation_id,
                action_type=ActionType.REATTEMPT.value,
                idempotency_key=f"append-only-event:{action_id}",
                idempotency_key_version=1,
                payload_hash=payload_hash,
                payload_ciphertext=b"synthetic-encrypted-payload",
                payload_key_ref="test-only:append-only",
                payload_key_version=1,
                authorization_evidence_redacted={"fixture": "synthetic"},
                authorized_by="APPEND_ONLY_REGRESSION",
                authorized_at=now,
                policy_version="append-only-test-v1",
                status=ActionStatus.PENDING.value,
            )
        )
        session.flush()
        session.add(
            ActionAttempt(
                id=attempt_id,
                tenant_id=scenario.tenant_id,
                action_id=action_id,
                attempt_no=1,
                worker_id="append-only-regression",
                fencing_token=1,
                payload_hash=payload_hash,
                started_at=now,
            )
        )
        session.flush()
        session.add(
            ActionAttemptEvent(
                id=event_id,
                tenant_id=scenario.tenant_id,
                attempt_id=attempt_id,
                event_type="EXECUTOR_RESULT_UNVERIFIED",
                http_status=None,
                error_class="UnverifiedExecutorResult",
                response_hash=None,
                evidence_redacted={
                    "evidence_source": "UNVERIFIED_EXECUTOR",
                    "provider_acknowledged": False,
                },
            )
        )

    with pytest.raises(DBAPIError) as update_error:
        with Session(postgres_engine) as session, session.begin():
            set_tenant_context(session, scenario.tenant_id)
            row = session.get(ActionAttemptEvent, event_id)
            assert row is not None
            row.evidence_redacted = {"provider_acknowledged": True}
            session.flush()
    assert "action_attempt_events" in str(update_error.value.orig)
    assert "append-only" in str(update_error.value.orig).lower()

    with pytest.raises(DBAPIError) as delete_error:
        with Session(postgres_engine) as session, session.begin():
            set_tenant_context(session, scenario.tenant_id)
            row = session.get(ActionAttemptEvent, event_id)
            assert row is not None
            session.delete(row)
            session.flush()
    assert "action_attempt_events" in str(delete_error.value.orig)
    assert "append-only" in str(delete_error.value.orig).lower()

    # The parent attempt may not be deleted either: its immutable event
    # history is protected by the composite RESTRICT foreign key.
    with pytest.raises(DBAPIError) as parent_delete_error:
        with Session(postgres_engine) as session, session.begin():
            set_tenant_context(session, scenario.tenant_id)
            parent = session.get(ActionAttempt, attempt_id)
            assert parent is not None
            session.delete(parent)
            session.flush()
    assert "action_attempt_events" in str(parent_delete_error.value.orig)
    assert "foreign key constraint" in str(parent_delete_error.value.orig).lower()

    with Session(postgres_engine) as session:
        set_tenant_context(session, scenario.tenant_id)
        row = session.get(ActionAttemptEvent, event_id)
        assert row is not None
        assert row.event_type == "EXECUTOR_RESULT_UNVERIFIED"
        assert row.evidence_redacted == {
            "evidence_source": "UNVERIFIED_EXECUTOR",
            "provider_acknowledged": False,
        }
        assert session.get(ActionAttempt, attempt_id) is not None
