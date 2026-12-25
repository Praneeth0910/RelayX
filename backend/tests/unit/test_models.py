"""Import-time and contract checks for the ORM metadata."""

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index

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
        "ndr_ingestion_receipts",
        "ndr_ingestion_outbox",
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


def _foreign_key_pairs(table) -> set[tuple[tuple[str, ...], tuple[str, ...]]]:
    """Return local-column to remote-column mappings for composite FK assertions."""

    pairs = set()
    for constraint in table.constraints:
        if isinstance(constraint, ForeignKeyConstraint):
            local = tuple(element.parent.name for element in constraint.elements)
            remote = tuple(element.target_fullname for element in constraint.elements)
            pairs.add((local, remote))
    return pairs


def test_timeline_foreign_keys_bind_related_records_to_same_shipment() -> None:
    from app.db.models import Action, NdrEvent, ShipmentTimelineEvent

    pairs = _foreign_key_pairs(ShipmentTimelineEvent.__table__)
    assert (
        ("tenant_id", "ndr_event_id", "shipment_id"),
        ("ndr_events.tenant_id", "ndr_events.id", "ndr_events.shipment_id"),
    ) in pairs
    assert (
        ("tenant_id", "conversation_id", "shipment_id"),
        ("conversations.tenant_id", "conversations.id", "conversations.shipment_id"),
    ) in pairs
    assert (
        ("tenant_id", "action_id", "shipment_id"),
        ("actions.tenant_id", "actions.id", "actions.shipment_id"),
    ) in pairs
    assert "shipments" in Base.metadata.tables
    assert Action.__table__.c.shipment_id is not None
    assert NdrEvent.__table__.c.shipment_id is not None


def test_action_attempt_payload_hash_must_match_parent_action() -> None:
    from app.db.models import ActionAttempt

    pairs = _foreign_key_pairs(ActionAttempt.__table__)
    assert (
        ("tenant_id", "action_id", "payload_hash"),
        ("actions.tenant_id", "actions.id", "actions.payload_hash"),
    ) in pairs


def test_consent_evidence_is_bound_to_shipment_customer_and_source_message() -> None:
    from app.db.models import ConsentRecord

    pairs = _foreign_key_pairs(ConsentRecord.__table__)
    assert (
        ("tenant_id", "shipment_id", "customer_reference_id"),
        ("shipments.tenant_id", "shipments.id", "shipments.customer_reference_id"),
    ) in pairs
    assert (
        ("tenant_id", "source_message_id"),
        ("messages.tenant_id", "messages.id"),
    ) in pairs


def test_conversation_terminal_timestamp_and_outbox_lease_constraints_exist() -> None:
    from app.db.models import OutboxEvent

    conversation_checks = [
        constraint.sqltext
        for constraint in Conversation.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    ]
    outbox_checks = [
        constraint.sqltext
        for constraint in OutboxEvent.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    ]
    assert any(
        "closed_at" in str(sqltext) and "OPTED_OUT" in str(sqltext)
        for sqltext in conversation_checks
    )
    assert any(
        "LEASED" in str(sqltext) and "lease_owner" in str(sqltext) for sqltext in outbox_checks
    )


def test_phase2b_ingestion_models_have_explicit_constraints() -> None:
    from app.db.models import NdrEvent, NdrIngestionOutbox, NdrIngestionReceipt

    ndr_checks = [
        c.sqltext for c in NdrEvent.__table__.constraints if isinstance(c, CheckConstraint)
    ]
    assert any("fingerprint_key_version" in str(c) for c in ndr_checks)
    receipt_checks = [
        c.sqltext
        for c in NdrIngestionReceipt.__table__.constraints
        if isinstance(c, CheckConstraint)
    ]
    assert any("DUPLICATE" in str(c) for c in receipt_checks)
    assert any("octet_length" in str(c) for c in receipt_checks)
    outbox_checks = [
        c.sqltext
        for c in NdrIngestionOutbox.__table__.constraints
        if isinstance(c, CheckConstraint)
    ]
    assert any("LEASED" in str(c) and "lease_owner" in str(c) for c in outbox_checks)
    assert any("COMPLETED" in str(c) and "completed_at" in str(c) for c in outbox_checks)


def test_action_dispatch_runtime_links_permit_to_outbox_and_versions_action() -> None:
    from app.db.models import Action, ActionDispatchPermit, OutboxEvent

    assert Action.__table__.c.version is not None
    assert Action.__mapper__.version_id_col is Action.__table__.c.version
    assert ActionDispatchPermit.__table__.c.outbox_id is not None
    assert ActionDispatchPermit.__table__.c.action_version is not None
    permit_unique = {
        tuple(column.name for column in constraint.columns)
        for constraint in ActionDispatchPermit.__table__.constraints
        if constraint.__class__.__name__ == "UniqueConstraint"
    }
    assert ("tenant_id", "outbox_id") in permit_unique

    permit_pairs = _foreign_key_pairs(ActionDispatchPermit.__table__)
    assert (
        ("tenant_id", "outbox_id", "action_id"),
        (
            "outbox_events.tenant_id",
            "outbox_events.id",
            "outbox_events.action_id",
        ),
    ) in permit_pairs

    outbox_uniques = {
        tuple(column.name for column in constraint.columns)
        for constraint in OutboxEvent.__table__.constraints
        if hasattr(constraint, "columns") and constraint.__class__.__name__ == "UniqueConstraint"
    }
    assert ("tenant_id", "id") in outbox_uniques
    assert ("tenant_id", "id", "action_id") in outbox_uniques
