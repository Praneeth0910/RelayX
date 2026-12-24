"""Import-time and contract checks for the ORM metadata."""

from sqlalchemy import CheckConstraint, Index

from app.db.base import Base
from app.db.models import (
    CONVERSATION_ACTIVE_STATUSES,
    CONVERSATION_TERMINAL_STATUSES,
    Conversation,
)


def test_metadata_contains_the_phase1_domain_tables() -> None:
    expected = {
        "tenants",
        "brands",
        "customer_references",
        "shipments",
        "ndr_events",
        "conversations",
        "messages",
        "conversation_outcomes",
        "actions",
        "action_attempts",
        "action_attempt_events",
        "action_dispatch_permits",
        "outbox_events",
        "shipment_timeline_events",
        "consent_records",
        "human_interventions",
        "audit_events",
    }
    assert expected.issubset(set(Base.metadata.tables))


def test_conversation_status_contract_matches_adr004() -> None:
    assert len(CONVERSATION_ACTIVE_STATUSES) == 9
    assert len(CONVERSATION_TERMINAL_STATUSES) == 3
    assert set(CONVERSATION_ACTIVE_STATUSES).isdisjoint(CONVERSATION_TERMINAL_STATUSES)
    checks = [
        constraint
        for constraint in Conversation.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    ]
    assert any("NDR_RECEIVED" in str(constraint.sqltext) for constraint in checks)
    active_index = next(
        index
        for index in Conversation.__table__.indexes
        if isinstance(index, Index) and index.name == "uq_conversations_one_active_per_ndr"
    )
    assert active_index.unique is True
