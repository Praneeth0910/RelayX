"""Unit tests for row-locked human ownership service boundaries."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.core.operator_auth import OperatorPermission, OperatorPrincipal
from app.domain.enums import ConversationStatus
from app.services.conversations.human_ownership import (
    ActionRequiresHumanReview,
    HumanClaimConflict,
    HumanOwnershipResult,
    HumanReleaseConflict,
    HumanTakeoverReason,
    release_conversation,
    takeover_conversation,
)


class FakeRows:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class FakeTenantResult:
    def __init__(self, tenant_id):
        self._tenant_id = tenant_id

    def scalar_one_or_none(self):
        return self._tenant_id


class FakeSession:
    def __init__(
        self,
        conversation,
        *,
        tenant_id,
        interventions=None,
        actions=None,
        active=True,
    ):
        self.conversation = conversation
        self.tenant_id = str(tenant_id)
        self.interventions = interventions or []
        self.actions = actions or []
        self.active = active
        self.scalar_statements = []
        self.scalars_statements = []
        self.added = []
        self.flush_count = 0
        self.commit_called = False

    def in_transaction(self):
        return self.active

    def execute(self, statement):
        return FakeTenantResult(self.tenant_id)

    def scalar(self, statement):
        self.scalar_statements.append(statement)
        return self.conversation

    def scalars(self, statement):
        self.scalars_statements.append(statement)
        index = len(self.scalars_statements) - 1
        return FakeRows(self.interventions if index == 0 else self.actions)

    def add(self, value):
        self.added.append(value)

    def flush(self):
        self.flush_count += 1

    def commit(self):
        self.commit_called = True


def _principal(tenant_id, subject="operator-a", permission=None):
    selected = permission or OperatorPermission.CONVERSATION_TAKEOVER
    return OperatorPrincipal(
        tenant_id=tenant_id,
        subject=subject,
        permissions=frozenset({selected}),
        expires_at=datetime(2027, 1, 1, tzinfo=UTC),
        issuer="https://identity.example.test",
    )


def _conversation(status="HUMAN_QUEUE", owner=None):
    return type(
        "ConversationFixture",
        (),
        {
            "id": uuid4(),
            "tenant_id": uuid4(),
            "status": status,
            "human_owner_id": owner,
            "reminder_count": 0,
        },
    )()


def test_takeover_writes_intervention_and_audit_without_committing() -> None:
    tenant_id = uuid4()
    conversation = _conversation()
    conversation.tenant_id = tenant_id
    session = FakeSession(conversation, tenant_id=tenant_id)

    result = takeover_conversation(
        session,
        _principal(tenant_id),
        conversation.id,
        HumanTakeoverReason.CUSTOMER_REQUEST,
    )

    assert isinstance(result, HumanOwnershipResult)
    assert result.status is ConversationStatus.HUMAN_ACTIVE
    assert result.human_owner_id == "operator-a"
    assert result.reason_code == "CUSTOMER_REQUEST"
    assert conversation.status == ConversationStatus.HUMAN_ACTIVE.value
    assert conversation.human_owner_id == "operator-a"
    assert [item.__class__.__name__ for item in session.added] == [
        "HumanIntervention",
        "AuditEvent",
    ]
    assert session.flush_count == 2
    assert session.commit_called is False


def test_takeover_locks_conversation_with_explicit_tenant_scope_first() -> None:
    tenant_id = uuid4()
    conversation = _conversation()
    conversation.tenant_id = tenant_id
    session = FakeSession(conversation, tenant_id=tenant_id)

    takeover_conversation(
        session,
        _principal(tenant_id),
        conversation.id,
        "LOW_CONFIDENCE",
    )

    statement = session.scalar_statements[0]
    sql = str(statement)
    assert "conversations.tenant_id" in sql
    assert "conversations.id" in sql
    assert "FOR UPDATE" in sql
    assert "ORDER BY human_interventions.created_at" in str(session.scalars_statements[0])


def test_takeover_rejects_non_queue_state() -> None:
    tenant_id = uuid4()
    conversation = _conversation(status="ACTIVE")
    conversation.tenant_id = tenant_id
    session = FakeSession(conversation, tenant_id=tenant_id)

    with pytest.raises(HumanClaimConflict):
        takeover_conversation(session, _principal(tenant_id), conversation.id, "NO_REPLY")

    assert session.added == []


def test_takeover_rejects_an_existing_active_intervention() -> None:
    tenant_id = uuid4()
    conversation = _conversation()
    conversation.tenant_id = tenant_id
    session = FakeSession(
        conversation,
        tenant_id=tenant_id,
        interventions=[object()],
    )

    with pytest.raises(HumanClaimConflict):
        takeover_conversation(session, _principal(tenant_id), conversation.id, "NO_REPLY")

    assert len(session.scalars_statements) == 1
    assert session.added == []


def test_takeover_rejects_unknown_reason_codes() -> None:
    tenant_id = uuid4()
    conversation = _conversation()
    conversation.tenant_id = tenant_id
    session = FakeSession(conversation, tenant_id=tenant_id)

    with pytest.raises(ValueError, match="unsupported human takeover reason"):
        takeover_conversation(session, _principal(tenant_id), conversation.id, "FREE_TEXT")

    assert session.scalar_statements == []


def test_wrong_tenant_transaction_context_fails_closed() -> None:
    tenant_id = uuid4()
    conversation = _conversation()
    session = FakeSession(conversation, tenant_id=uuid4())

    with pytest.raises(PermissionError, match="differs from transaction RLS context"):
        takeover_conversation(session, _principal(tenant_id), conversation.id, "NO_REPLY")

    assert session.scalar_statements == []


def test_service_requires_an_active_transaction() -> None:
    tenant_id = uuid4()
    conversation = _conversation()
    session = FakeSession(conversation, tenant_id=tenant_id, active=False)

    with pytest.raises(RuntimeError, match="active transaction"):
        takeover_conversation(session, _principal(tenant_id), conversation.id, "NO_REPLY")


def test_takeover_requires_the_server_side_permission() -> None:
    tenant_id = uuid4()
    conversation = _conversation()
    session = FakeSession(conversation, tenant_id=tenant_id)
    principal = _principal(tenant_id, permission=OperatorPermission.CONVERSATION_RELEASE)

    with pytest.raises(PermissionError, match="permission denied"):
        takeover_conversation(session, principal, conversation.id, "NO_REPLY")

    assert session.scalar_statements == []


def test_release_requires_the_verified_current_owner_and_active_intervention() -> None:
    tenant_id = uuid4()
    conversation = _conversation(status="HUMAN_ACTIVE", owner="operator-a")
    conversation.tenant_id = tenant_id
    intervention = type(
        "HumanInterventionFixture",
        (),
        {
            "id": uuid4(),
            "owner_id": "operator-a",
            "status": "ACTIVE",
            "resolution_note_redacted": None,
            "resolved_at": None,
        },
    )()
    session = FakeSession(
        conversation,
        tenant_id=tenant_id,
        interventions=[intervention],
    )
    principal = _principal(
        tenant_id,
        permission=OperatorPermission.CONVERSATION_RELEASE,
    )

    result = release_conversation(session, principal, conversation.id)

    assert result.status is ConversationStatus.ACTIVE
    assert result.human_owner_id is None
    assert conversation.status == ConversationStatus.ACTIVE.value
    assert conversation.human_owner_id is None
    assert intervention.status == "RELEASED"
    assert intervention.resolution_note_redacted == "OPERATOR_RELEASED"
    assert [item.__class__.__name__ for item in session.added] == ["AuditEvent"]
    assert session.commit_called is False


def test_release_rejects_non_owner() -> None:
    tenant_id = uuid4()
    conversation = _conversation(status="HUMAN_ACTIVE", owner="operator-b")
    conversation.tenant_id = tenant_id
    session = FakeSession(conversation, tenant_id=tenant_id)
    principal = _principal(
        tenant_id,
        permission=OperatorPermission.CONVERSATION_RELEASE,
    )

    with pytest.raises(HumanReleaseConflict):
        release_conversation(session, principal, conversation.id)

    assert session.added == []


def test_release_rejects_ambiguous_action_states() -> None:
    tenant_id = uuid4()
    conversation = _conversation(status="HUMAN_ACTIVE", owner="operator-a")
    conversation.tenant_id = tenant_id
    intervention = type(
        "HumanInterventionFixture",
        (),
        {"id": uuid4(), "owner_id": "operator-a", "status": "ACTIVE"},
    )()
    session = FakeSession(
        conversation,
        tenant_id=tenant_id,
        interventions=[intervention],
        actions=[object()],
    )
    principal = _principal(
        tenant_id,
        permission=OperatorPermission.CONVERSATION_RELEASE,
    )

    with pytest.raises(ActionRequiresHumanReview):
        release_conversation(session, principal, conversation.id)

    assert conversation.status == ConversationStatus.HUMAN_ACTIVE.value
    assert conversation.human_owner_id == "operator-a"
    assert intervention.status == "ACTIVE"
    assert session.added == []
