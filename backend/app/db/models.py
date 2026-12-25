"""Tenant-aware SQLAlchemy models for the RelayX foundation.

This module defines durable domain records only. It does not implement TMS
dispatch, message delivery, retry workers, or LLM behavior.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class UUIDPrimaryKey:
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)


class CreatedAt:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class UpdatedAt(CreatedAt):
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class Tenant(Base, UUIDPrimaryKey, CreatedAt):
    __tablename__ = "tenants"

    name: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    tms_secret_ref: Mapped[str] = mapped_column(String(512), nullable=False)
    config: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )


class Brand(Base, UUIDPrimaryKey, UpdatedAt):
    __tablename__ = "brands"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_brands_tenant_id_id"),
        UniqueConstraint("tenant_id", "name", name="uq_brands_tenant_name"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    tone: Mapped[str | None] = mapped_column(String(120))
    allowed_actions: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    supported_languages: Mapped[list] = mapped_column(
        JSONB,
        nullable=False,
        default=lambda: ["en", "hi", "hinglish", "ta"],
        server_default=text('\'["en","hi","hinglish","ta"]\'::jsonb'),
    )
    config: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )


class CustomerReference(Base, UUIDPrimaryKey, CreatedAt):
    __tablename__ = "customer_references"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_customer_references_tenant_id_id"),
        UniqueConstraint(
            "tenant_id", "identity_hmac", name="uq_customer_references_tenant_identity"
        ),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    identity_hmac: Mapped[bytes] = mapped_column(LargeBinary(64), nullable=False)
    encrypted_contact_ref: Mapped[str | None] = mapped_column(String(512))


class Shipment(Base, UUIDPrimaryKey, UpdatedAt):
    __tablename__ = "shipments"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_shipments_tenant_id_id"),
        UniqueConstraint(
            "tenant_id",
            "id",
            "customer_reference_id",
            name="uq_shipments_tenant_id_customer_reference",
        ),
        UniqueConstraint("tenant_id", "awb_lookup_hmac", name="uq_shipments_tenant_awb"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "brand_id"], ["brands.tenant_id", "brands.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "customer_reference_id"],
            ["customer_references.tenant_id", "customer_references.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("cod_amount IS NULL OR cod_amount >= 0", name="cod_amount_nonnegative"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    brand_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    customer_reference_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    awb_ciphertext: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    awb_lookup_hmac: Mapped[bytes] = mapped_column(LargeBinary(64), nullable=False)
    tms_status: Mapped[str] = mapped_column(String(80), nullable=False)
    payment_mode: Mapped[str | None] = mapped_column(String(40))
    cod_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="INR")
    next_attempt_date: Mapped[date | None] = mapped_column(Date)
    next_attempt_slot: Mapped[str | None] = mapped_column(String(20))
    last_tms_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NdrEvent(Base, UUIDPrimaryKey, CreatedAt):
    __tablename__ = "ndr_events"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_ndr_events_tenant_id"),
        UniqueConstraint("tenant_id", "id", "shipment_id", name="uq_ndr_events_tenant_id_shipment"),
        UniqueConstraint(
            "tenant_id",
            "shipment_id",
            "dedupe_fingerprint",
            name="uq_ndr_events_tenant_shipment_fingerprint",
        ),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "shipment_id"],
            ["shipments.tenant_id", "shipments.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("source IN ('WEBHOOK','POLL')", name="source_valid"),
        CheckConstraint("attempt_no IS NULL OR attempt_no >= 0", name="attempt_no_nonnegative"),
        CheckConstraint("fingerprint_key_version > 0", name="fingerprint_key_version_positive"),
        Index(
            "uq_ndr_events_tenant_external_id",
            "tenant_id",
            "external_ndr_id",
            unique=True,
            postgresql_where=text("external_ndr_id IS NOT NULL"),
        ),
        Index("ix_ndr_events_tenant_occurred", "tenant_id", "occurred_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    shipment_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    external_ndr_id: Mapped[str | None] = mapped_column(String(160))
    dedupe_fingerprint: Mapped[bytes] = mapped_column(LargeBinary(64), nullable=False)
    fingerprint_key_version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="1"
    )
    reason_code: Mapped[str] = mapped_column(String(80), nullable=False)
    courier_remark_redacted: Mapped[str | None] = mapped_column(Text)
    attempt_no: Mapped[int | None] = mapped_column(Integer)
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    payload_hash: Mapped[bytes] = mapped_column(LargeBinary(64), nullable=False)


class NdrIngestionReceipt(Base, UUIDPrimaryKey, CreatedAt):
    """Append-only source observation receipt with no raw provider payload."""

    __tablename__ = "ndr_ingestion_receipts"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(
            ["tenant_id", "ndr_event_id"],
            ["ndr_events.tenant_id", "ndr_events.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("source IN ('WEBHOOK','POLL')", name="source_valid"),
        CheckConstraint(
            "disposition IN ('ACCEPTED','DUPLICATE','CONFLICT')",
            name="disposition_valid",
        ),
        CheckConstraint(
            "octet_length(normalized_payload_hash) = 32",
            name="normalized_payload_hash_sha256",
        ),
        Index(
            "ix_ndr_ingestion_receipts_tenant_event_created",
            "tenant_id",
            "ndr_event_id",
            "created_at",
        ),
    )
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    ndr_event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    disposition: Mapped[str] = mapped_column(String(16), nullable=False)
    normalized_payload_hash: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)


class NdrIngestionOutbox(Base, UUIDPrimaryKey, UpdatedAt):
    """Internal work item that references a canonical NDR event only."""

    __tablename__ = "ndr_ingestion_outbox"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "ndr_event_id",
            "event_type",
            name="uq_ndr_ingestion_outbox_event_type",
        ),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(
            ["tenant_id", "ndr_event_id"],
            ["ndr_events.tenant_id", "ndr_events.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("event_type = 'NDR_INGESTED'", name="event_type_valid"),
        CheckConstraint(
            "status IN ('PENDING','LEASED','COMPLETED','DEAD_LETTER','CANCELLED')",
            name="status_valid",
        ),
        CheckConstraint(
            "attempts >= 0 AND fencing_token >= 0",
            name="counters_nonnegative",
        ),
        CheckConstraint(
            "(status = 'LEASED' AND lease_owner IS NOT NULL AND lease_expires_at IS NOT NULL) "
            "OR (status <> 'LEASED' AND lease_owner IS NULL AND lease_expires_at IS NULL)",
            name="lease_fields_match_status",
        ),
        CheckConstraint(
            "(status = 'COMPLETED' AND completed_at IS NOT NULL) "
            "OR (status <> 'COMPLETED' AND completed_at IS NULL)",
            name="completed_at_matches_status",
        ),
        Index("ix_ndr_ingestion_outbox_claim", "status", "available_at", "created_at"),
        Index("ix_ndr_ingestion_outbox_tenant_lease", "tenant_id", "lease_expires_at"),
    )
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    ndr_event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    event_type: Mapped[str] = mapped_column(
        String(80), nullable=False, server_default=text("'NDR_INGESTED'")
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default=text("'PENDING'")
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_owner: Mapped[str | None] = mapped_column(String(160))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fencing_token: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")


CONVERSATION_ACTIVE_STATUSES = (
    "NDR_RECEIVED",
    "CONTACT_PENDING",
    "ACTIVE",
    "REMINDER_SENT",
    "NEEDS_CLARIFICATION",
    "AWAITING_CONFIRMATION",
    "ACTION_PENDING",
    "HUMAN_QUEUE",
    "HUMAN_ACTIVE",
)
CONVERSATION_TERMINAL_STATUSES = ("RESOLVED", "CLOSED_REFUSED", "OPTED_OUT")
CONVERSATION_STATUSES = CONVERSATION_ACTIVE_STATUSES + CONVERSATION_TERMINAL_STATUSES

ACTION_STATUSES = (
    "PENDING",
    "DISPATCHING",
    "RETRY_SCHEDULED",
    "UNKNOWN_OUTCOME",
    "RECONCILING",
    "ACCEPTED",
    "REJECTED",
    "HUMAN_REVIEW",
    "CANCELLED",
)


class Conversation(Base, UUIDPrimaryKey, UpdatedAt):
    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_conversations_tenant_id"),
        UniqueConstraint(
            "tenant_id", "id", "shipment_id", name="uq_conversations_tenant_id_shipment"
        ),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "shipment_id"],
            ["shipments.tenant_id", "shipments.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "ndr_event_id", "shipment_id"],
            ["ndr_events.tenant_id", "ndr_events.id", "ndr_events.shipment_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "status IN (" + ",".join(f"'{s}'" for s in CONVERSATION_STATUSES) + ")",
            name="status_valid",
        ),
        CheckConstraint("reminder_count BETWEEN 0 AND 1", name="reminder_count_valid"),
        CheckConstraint(
            "confidence IS NULL OR confidence BETWEEN 0 AND 1",
            name="confidence_valid",
        ),
        CheckConstraint(
            "(status IN ('RESOLVED','CLOSED_REFUSED','OPTED_OUT') AND closed_at IS NOT NULL) OR "
            "(status NOT IN ('RESOLVED','CLOSED_REFUSED','OPTED_OUT') AND closed_at IS NULL)",
            name="closed_at_matches_terminal_status",
        ),
        Index(
            "uq_conversations_one_active_per_ndr",
            "tenant_id",
            "ndr_event_id",
            unique=True,
            postgresql_where=text(
                "status IN ('NDR_RECEIVED','CONTACT_PENDING','ACTIVE','REMINDER_SENT',"
                "'NEEDS_CLARIFICATION','AWAITING_CONFIRMATION','ACTION_PENDING',"
                "'HUMAN_QUEUE','HUMAN_ACTIVE')"
            ),
        ),
        Index("ix_conversations_tenant_status_started", "tenant_id", "status", "started_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    shipment_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    ndr_event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    language: Mapped[str | None] = mapped_column(String(20))
    script: Mapped[str | None] = mapped_column(String(30))
    current_intent: Mapped[str | None] = mapped_column(String(80))
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    reminder_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    human_owner_id: Mapped[str | None] = mapped_column(String(160))
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Message(Base, UUIDPrimaryKey, CreatedAt):
    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_messages_tenant_id"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("direction IN ('INBOUND','OUTBOUND','SYSTEM')", name="direction_valid"),
        CheckConstraint(
            "display_state IN ('NOT_APPLICABLE','QUEUED','AVAILABLE','DISPLAYED',"
            "'SUPPRESSED','UNKNOWN_OUTCOME','FAILED')",
            name="message_display_state_valid",
        ),
        CheckConstraint(
            "(direction <> 'OUTBOUND' AND display_state = 'NOT_APPLICABLE' "
            "AND available_at IS NULL AND displayed_at IS NULL) OR "
            "(direction = 'OUTBOUND' AND "
            "((display_state IN ('NOT_APPLICABLE','QUEUED','SUPPRESSED') "
            "AND available_at IS NULL AND displayed_at IS NULL) OR "
            "(display_state = 'AVAILABLE' AND available_at IS NOT NULL "
            "AND displayed_at IS NULL) OR "
            "(display_state = 'DISPLAYED' AND available_at IS NOT NULL "
            "AND displayed_at IS NOT NULL AND displayed_at >= available_at) OR "
            "(display_state IN ('UNKNOWN_OUTCOME','FAILED') AND displayed_at IS NULL)))",
            name="message_display_timestamps_valid",
        ),
        Index(
            "uq_messages_provider_dedupe",
            "tenant_id",
            "channel",
            "provider_message_id",
            unique=True,
            postgresql_where=text("provider_message_id IS NOT NULL"),
        ),
        Index(
            "ix_messages_tenant_conversation_created", "tenant_id", "conversation_id", "created_at"
        ),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    conversation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    body_redacted: Mapped[str | None] = mapped_column(Text)
    body_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)
    language: Mapped[str | None] = mapped_column(String(20))
    intent: Mapped[str | None] = mapped_column(String(80))
    display_state: Mapped[str] = mapped_column(
        String(24), nullable=False, server_default="NOT_APPLICABLE"
    )
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    displayed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provider_message_id: Mapped[str | None] = mapped_column(String(200))
    pii_scrubbed: Mapped[bool] = mapped_column(nullable=False, server_default=text("false"))


class ConversationOutcome(Base, UUIDPrimaryKey, CreatedAt):
    __tablename__ = "conversation_outcomes"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_outcomes_tenant_id_id"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "source_message_id"],
            ["messages.tenant_id", "messages.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "confidence IS NULL OR confidence BETWEEN 0 AND 1", name="confidence_valid"
        ),
        CheckConstraint(
            "redaction_replacements >= 0",
            name="ck_conversation_outcomes_redaction_replacements_nonnegative",
        ),
        Index("ix_outcomes_conversation_created", "tenant_id", "conversation_id", "created_at"),
        Index(
            "uq_outcomes_tenant_source_message",
            "tenant_id",
            "source_message_id",
            unique=True,
            postgresql_where=text("source_message_id IS NOT NULL"),
        ),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    conversation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_message_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    action_type: Mapped[str] = mapped_column(String(40), nullable=False)
    structured_payload_redacted: Mapped[dict] = mapped_column(JSONB, nullable=False)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    validation_status: Mapped[str] = mapped_column(String(32), nullable=False)
    redaction_replacements: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    interpreter_used: Mapped[bool] = mapped_column(
        nullable=False, server_default=text("false")
    )
    prompt_version: Mapped[str | None] = mapped_column(String(80))


class Action(Base, UUIDPrimaryKey, UpdatedAt):
    __tablename__ = "actions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_actions_tenant_id"),
        UniqueConstraint("tenant_id", "id", "shipment_id", name="uq_actions_tenant_id_shipment"),
        UniqueConstraint(
            "tenant_id", "id", "payload_hash", name="uq_actions_tenant_id_payload_hash"
        ),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_actions_tenant_idempotency"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "shipment_id"],
            ["shipments.tenant_id", "shipments.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id", "shipment_id"],
            ["conversations.tenant_id", "conversations.id", "conversations.shipment_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "action_type IN ('REATTEMPT','ADDRESS_CORRECTION','PREPAID','RTO','OPT_OUT')",
            name="action_type_valid",
        ),
        CheckConstraint(
            "status IN (" + ",".join(f"'{status}'" for status in ACTION_STATUSES) + ")",
            name="status_valid",
        ),
        CheckConstraint("version > 0", name="version_positive"),
        Index("ix_actions_tenant_status_created", "tenant_id", "status", "created_at"),
        Index("ix_actions_tenant_shipment_created", "tenant_id", "shipment_id", "created_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    shipment_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    conversation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    action_type: Mapped[str] = mapped_column(String(40), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    payload_hash: Mapped[bytes] = mapped_column(LargeBinary(64), nullable=False)
    payload_ciphertext: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    payload_key_ref: Mapped[str] = mapped_column(String(512), nullable=False)
    authorization_evidence_redacted: Mapped[dict] = mapped_column(JSONB, nullable=False)
    authorized_by: Mapped[str] = mapped_column(String(160), nullable=False)
    authorized_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    policy_version: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    last_error_class: Mapped[str | None] = mapped_column(String(80))
    tms_response_redacted: Mapped[dict | None] = mapped_column(JSONB)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")

    __mapper_args__ = {"version_id_col": version}


class ActionAttempt(Base, UUIDPrimaryKey, CreatedAt):
    __tablename__ = "action_attempts"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_action_attempts_tenant_id"),
        UniqueConstraint(
            "tenant_id",
            "action_id",
            "attempt_no",
            name="uq_action_attempts_tenant_action_attempt_no",
        ),
        UniqueConstraint(
            "tenant_id",
            "action_id",
            "id",
            name="uq_action_attempts_tenant_action_id",
        ),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "action_id", "payload_hash"],
            ["actions.tenant_id", "actions.id", "actions.payload_hash"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("attempt_no > 0", name="attempt_no_positive"),
        CheckConstraint("fencing_token > 0", name="fencing_token_positive"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    action_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False)
    worker_id: Mapped[str] = mapped_column(String(160), nullable=False)
    fencing_token: Mapped[int] = mapped_column(Integer, nullable=False)
    payload_hash: Mapped[bytes] = mapped_column(LargeBinary(64), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ActionAttemptEvent(Base, UUIDPrimaryKey, CreatedAt):
    __tablename__ = "action_attempt_events"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "attempt_id"],
            ["action_attempts.tenant_id", "action_attempts.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "event_type IN ('RESPONSE_RECEIVED','TRANSPORT_ERROR','RECONCILIATION_STARTED',"
            "'RECONCILIATION_RESULT','HUMAN_DISPOSITION')",
            name="event_type_valid",
        ),
        Index("ix_attempt_events_tenant_attempt_created", "tenant_id", "attempt_id", "created_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    attempt_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer)
    error_class: Mapped[str | None] = mapped_column(String(80))
    response_hash: Mapped[bytes | None] = mapped_column(LargeBinary(64))
    evidence_redacted: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )


class ActionDispatchPermit(Base, UUIDPrimaryKey, CreatedAt):
    __tablename__ = "action_dispatch_permits"
    __table_args__ = (
        UniqueConstraint("tenant_id", "attempt_id", name="uq_dispatch_permits_attempt"),
        UniqueConstraint(
            "tenant_id", "action_id", "fencing_token", name="uq_dispatch_permits_fence"
        ),
        UniqueConstraint("tenant_id", "outbox_id", name="uq_dispatch_permits_outbox"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "outbox_id", "action_id"],
            [
                "outbox_events.tenant_id",
                "outbox_events.id",
                "outbox_events.action_id",
            ],
            name="fk_action_dispatch_permits_tenant_outbox_action",
            ondelete="RESTRICT",
        ),
        CheckConstraint("action_version > 0", name="action_version_positive"),
        ForeignKeyConstraint(
            ["tenant_id", "action_id"],
            ["actions.tenant_id", "actions.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "action_id", "attempt_id"],
            ["action_attempts.tenant_id", "action_attempts.action_id", "action_attempts.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("fencing_token > 0", name="fencing_token_positive"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    action_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    attempt_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    outbox_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    action_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    fencing_token: Mapped[int] = mapped_column(Integer, nullable=False)


# UpdatedAt already supplies created_at; do not inherit CreatedAt twice.
class OutboxEvent(Base, UUIDPrimaryKey, UpdatedAt):
    __tablename__ = "outbox_events"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_outbox_events_tenant_id"),
        UniqueConstraint("tenant_id", "id", "action_id", name="uq_outbox_events_tenant_id_action"),
        UniqueConstraint("tenant_id", "dedupe_key", name="uq_outbox_tenant_dedupe"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "action_id"],
            ["actions.tenant_id", "actions.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "((action_id IS NOT NULL AND message_id IS NULL) OR "
            "(action_id IS NULL AND message_id IS NOT NULL))",
            name="exactly_one_aggregate",
        ),
        CheckConstraint(
            "status IN ('PENDING','LEASED','PUBLISHED','DEAD_LETTER','CANCELLED')",
            name="status_valid",
        ),
        CheckConstraint("attempts >= 0 AND fencing_token >= 0", name="counters_nonnegative"),
        CheckConstraint(
            "(status = 'LEASED' AND lease_owner IS NOT NULL AND lease_expires_at IS NOT NULL) OR "
            "(status <> 'LEASED' AND lease_owner IS NULL AND lease_expires_at IS NULL)",
            name="lease_fields_match_status",
        ),
        Index("ix_outbox_claim", "status", "available_at", "created_at"),
        Index("ix_outbox_tenant_lease", "tenant_id", "lease_expires_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    action_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    message_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(240), nullable=False)
    payload_reference: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="PENDING")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_owner: Mapped[str | None] = mapped_column(String(160))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fencing_token: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")



class CustomerProposal(Base, UUIDPrimaryKey, CreatedAt):
    """Typed, one-time customer confirmation proposal; never an Action itself."""

    __tablename__ = "customer_proposals"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_customer_proposals_tenant_id"),
        UniqueConstraint(
            "tenant_id", "source_message_id", name="uq_customer_proposals_tenant_source_message"
        ),
        UniqueConstraint("tenant_id", "action_id", name="uq_customer_proposals_tenant_action"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_reference_id"],
            ["customer_references.tenant_id", "customer_references.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id", "shipment_id"],
            [
                "conversations.tenant_id",
                "conversations.id",
                "conversations.shipment_id",
            ],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "shipment_id", "customer_reference_id"],
            [
                "shipments.tenant_id",
                "shipments.id",
                "shipments.customer_reference_id",
            ],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "source_message_id"],
            ["messages.tenant_id", "messages.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "action_id"],
            ["actions.tenant_id", "actions.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "action_type = 'REATTEMPT'",
            name="ck_customer_proposals_action_type_reattempt",
        ),
        CheckConstraint(
            "status IN ('PENDING','CONFIRMED','EXPIRED','CANCELLED','SUPERSEDED')",
            name="ck_customer_proposals_status_valid",
        ),
        CheckConstraint(
            "jsonb_typeof(payload_redacted) = 'object' "
            "AND jsonb_object_length(payload_redacted) = 2 "
            "AND payload_redacted ? 'date' AND payload_redacted ? 'slot' "
            "AND (payload_redacted->>'date') ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}
    __tablename__ = "shipment_timeline_events"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "shipment_id"],
            ["shipments.tenant_id", "shipments.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "ndr_event_id", "shipment_id"],
            ["ndr_events.tenant_id", "ndr_events.id", "ndr_events.shipment_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id", "shipment_id"],
            ["conversations.tenant_id", "conversations.id", "conversations.shipment_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "action_id", "shipment_id"],
            ["actions.tenant_id", "actions.id", "actions.shipment_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("source IN ('TMS','RELAYX')", name="source_valid"),
        Index("ix_timeline_tenant_shipment_occurred", "tenant_id", "shipment_id", "occurred_at"),
        Index(
            "uq_timeline_external_hash",
            "tenant_id",
            "shipment_id",
            "external_event_hash",
            unique=True,
            postgresql_where=text("external_event_hash IS NOT NULL"),
        ),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    shipment_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    ndr_event_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    conversation_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    action_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    external_event_hash: Mapped[bytes | None] = mapped_column(LargeBinary(64))
    detail_redacted: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ConsentRecord(Base, UUIDPrimaryKey, CreatedAt):
    __tablename__ = "consent_records"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_reference_id"],
            ["customer_references.tenant_id", "customer_references.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "shipment_id", "customer_reference_id"],
            [
                "shipments.tenant_id",
                "shipments.id",
                "shipments.customer_reference_id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "source_message_id"],
            ["messages.tenant_id", "messages.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("scope IN ('CUSTOMER','SHIPMENT')", name="scope_valid"),
        CheckConstraint("state IN ('OPTED_IN','OPTED_OUT')", name="state_valid"),
        CheckConstraint(
            "(scope = 'CUSTOMER' AND shipment_id IS NULL) OR "
            "(scope = 'SHIPMENT' AND shipment_id IS NOT NULL)",
            name="scope_target_valid",
        ),
        Index(
            "ix_consent_customer_effective",
            "tenant_id",
            "customer_reference_id",
            "channel",
            "effective_at",
        ),
        Index(
            "ix_consent_shipment_effective",
            "tenant_id",
            "shipment_id",
            "channel",
            "effective_at",
        ),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    customer_reference_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    shipment_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    source_message_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    effective_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class HumanIntervention(Base, UUIDPrimaryKey, CreatedAt):
    __tablename__ = "human_interventions"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            ondelete="CASCADE",
        ),
        Index("ix_human_interventions_tenant_status", "tenant_id", "status", "created_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    conversation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    owner_id: Mapped[str | None] = mapped_column(String(160))
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    resolution_note_redacted: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditEvent(Base, UUIDPrimaryKey, CreatedAt):
    __tablename__ = "audit_events"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        Index(
            "ix_audit_events_entity",
            "tenant_id",
            "entity_type",
            "entity_id",
            "created_at",
        ),
        Index("ix_audit_events_tenant_created", "tenant_id", "created_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String(160))
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    before_redacted: Mapped[dict | None] = mapped_column(JSONB)
    after_redacted: Mapped[dict | None] = mapped_column(JSONB)
    correlation_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))


class OperatorRequestIdempotency(Base, UUIDPrimaryKey, CreatedAt):
    __tablename__ = "operator_request_idempotency"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "tenant_id",
            "operator_subject",
            "operation",
            "idempotency_key_digest",
            name="uq_op_idempotency_scope_key",
        ),
        CheckConstraint(
            "length(trim(operator_subject)) BETWEEN 1 AND 160",
            name="ck_op_idempotency_subject_valid",
        ),
        CheckConstraint(
            "operation IN ('conversation:takeover', 'conversation:release')",
            name="ck_op_idempotency_operation_valid",
        ),
        CheckConstraint(
            "key_version > 0",
            name="ck_op_idempotency_key_version_positive",
        ),
        CheckConstraint(
            "octet_length(idempotency_key_digest) = 32",
            name="ck_op_idempotency_key_digest_sha256",
        ),
        CheckConstraint(
            "octet_length(request_hash) = 32",
            name="ck_op_idempotency_request_hash_sha256",
        ),
        CheckConstraint(
            "status IN ('IN_PROGRESS', 'COMPLETED')",
            name="ck_op_idempotency_status_valid",
        ),
        CheckConstraint(
            "(status = 'COMPLETED' AND completed_at IS NOT NULL "
            "AND response_version IS NOT NULL AND response_version > 0 "
            "AND response_status_code IN (200, 409) "
            "AND response_projection IS NOT NULL "
            "AND jsonb_typeof(response_projection) = 'object') "
            "OR (status = 'IN_PROGRESS' AND completed_at IS NULL "
            "AND response_version IS NULL AND response_status_code IS NULL "
            "AND response_projection IS NULL)",
            name="ck_op_idempotency_completion_fields",
        ),
        CheckConstraint("expires_at > created_at", name="ck_op_idempotency_expiry_after_creation"),
        Index("ix_op_idempotency_tenant_expires", "tenant_id", "expires_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    conversation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    operator_subject: Mapped[str] = mapped_column(String(160), nullable=False)
    operation: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key_digest: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    key_version: Mapped[int] = mapped_column(Integer, nullable=False)
    request_hash: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    response_version: Mapped[int | None] = mapped_column(Integer)
    response_status_code: Mapped[int | None] = mapped_column(Integer)
    response_projection: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CustomerAccessGrant(Base, UUIDPrimaryKey, CreatedAt):
    """One-time customer access grant for web chat (OD-1)."""

    __tablename__ = "customer_access_grants"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "tenant_id",
            "conversation_id",
            "id",
            name="uq_customer_access_grants_tenant_conversation_id",
        ),
        UniqueConstraint("token_digest", name="uq_customer_access_grants_token_digest"),
        CheckConstraint(
            "octet_length(token_digest) = 32",
            name="ck_customer_grants_token_digest_sha256",
        ),
        CheckConstraint(
            "status IN ('ACTIVE', 'EXCHANGED', 'REVOKED', 'EXPIRED')",
            name="ck_customer_grants_status_valid",
        ),
        CheckConstraint(
            "ttl_seconds BETWEEN 60 AND 259200",
            name="ck_customer_grants_ttl_bounded",
        ),
        CheckConstraint("expires_at > created_at", name="ck_customer_grants_expiry_after_creation"),
        Index("ix_customer_grants_tenant_expires", "tenant_id", "expires_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    conversation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    token_digest: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    ttl_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    exchanged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CustomerSession(Base, UUIDPrimaryKey, CreatedAt):
    """HttpOnly cookie-backed customer web-chat session (OD-1, OD-3)."""

    __tablename__ = "customer_sessions"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id", "grant_id"],
            [
                "customer_access_grants.tenant_id",
                "customer_access_grants.conversation_id",
                "customer_access_grants.id",
            ],
            name="fk_customer_sessions_grant_scope",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("session_digest", name="uq_customer_sessions_session_digest"),
        CheckConstraint(
            "octet_length(session_digest) = 32",
            name="digest_sha256",
        ),
        CheckConstraint(
            "status IN ('ACTIVE', 'REVOKED', 'EXPIRED')",
            name="status_valid",
        ),
        CheckConstraint(
            "expires_at > created_at",
            name="expiry_after_creation",
        ),
        CheckConstraint("idle_expires_at > created_at", name="idle_expiry_after_creation"),
        CheckConstraint("absolute_expires_at > created_at", name="absolute_expiry_after_creation"),
        CheckConstraint(
            "absolute_expires_at <= created_at + INTERVAL '8 hours'",
            name="absolute_expiry_within_policy",
        ),
        CheckConstraint("idle_expires_at <= absolute_expires_at", name="idle_not_after_absolute"),
        CheckConstraint(
            "expires_at = LEAST(idle_expires_at, absolute_expires_at)",
            name="effective_expiry_matches_deadlines",
        ),
        CheckConstraint(
            "csrf_version > 0 AND csrf_key_version > 0",
            name="csrf_versions_positive",
        ),
        Index("ix_customer_sessions_tenant_expires", "tenant_id", "expires_at"),
        Index("ix_customer_sessions_tenant_idle_expires", "tenant_id", "idle_expires_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    conversation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    grant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    session_digest: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    # `expires_at` remains the effective deadline for compatibility.
    # The two explicit limits keep sliding idle expiry from extending absolute life.
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    idle_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    absolute_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    csrf_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    csrf_key_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CustomerCommunicationSuppression(Base, UUIDPrimaryKey, CreatedAt):
    """Irreversible tenant/customer-wide customer-chat STOP suppression."""

    __tablename__ = "customer_communication_suppressions"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_reference_id"],
            ["customer_references.tenant_id", "customer_references.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "source_message_id"],
            ["messages.tenant_id", "messages.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "tenant_id",
            "customer_reference_id",
            name="uq_customer_suppression_tenant_customer",
        ),
        CheckConstraint(
            "reason_code = 'CUSTOMER_STOP'",
            name="reason_code_is_customer_stop",
        ),
        CheckConstraint(
            "channel = 'RELAYX_WEB_CHAT'",
            name="channel_is_relayx_web_chat",
        ),
        Index(
            "ix_customer_suppression_tenant_created",
            "tenant_id",
            "created_at",
        ),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    customer_reference_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_message_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    reason_code: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="CUSTOMER_STOP"
    )
    channel: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="RELAYX_WEB_CHAT"
    )


class CustomerMessageIdempotency(Base, UUIDPrimaryKey, CreatedAt):
    """Twenty-four-hour immutable acceptance replay for customer chat messages."""

    __tablename__ = "customer_message_idempotency"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_reference_id"],
            ["customer_references.tenant_id", "customer_references.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "tenant_id",
            "customer_reference_id",
            "operation_namespace",
            "key_digest",
            name="uq_cmi_scope_key",
        ),
        CheckConstraint(
            "length(trim(operation_namespace)) BETWEEN 1 AND 80", name="namespace_valid"
        ),
        CheckConstraint("key_version > 0", name="key_version_positive"),
        CheckConstraint("octet_length(key_digest) = 32", name="key_digest_sha256"),
        CheckConstraint("octet_length(request_hash) = 32", name="request_hash_sha256"),
        CheckConstraint("status IN ('IN_PROGRESS', 'COMPLETED')", name="status_valid"),
        CheckConstraint(
            "(status = 'COMPLETED' AND completed_at IS NOT NULL "
            "AND response_status_code = 202 AND response_projection IS NOT NULL "
            "AND jsonb_typeof(response_projection) = 'object') "
            "OR (status = 'IN_PROGRESS' AND completed_at IS NULL "
            "AND response_status_code IS NULL AND response_projection IS NULL)",
            name="completion_fields_match_status",
        ),
        CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
        CheckConstraint(
            "expires_at <= created_at + INTERVAL '24 hours'",
            name="expiry_within_24_hours",
        ),
        Index("ix_cmi_tenant_expires", "tenant_id", "expires_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    customer_reference_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    operation_namespace: Mapped[str] = mapped_column(String(80), nullable=False)
    key_digest: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    key_version: Mapped[int] = mapped_column(Integer, nullable=False)
    request_hash: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="IN_PROGRESS")
    response_status_code: Mapped[int | None] = mapped_column(Integer)
    response_projection: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CustomerRenderAckIdempotency(Base, UUIDPrimaryKey, CreatedAt):
    """Twenty-four-hour replay record for authenticated render acknowledgements."""

    __tablename__ = "customer_render_ack_idempotency"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_reference_id"],
            ["customer_references.tenant_id", "customer_references.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "tenant_id",
            "customer_reference_id",
            "operation_namespace",
            "key_digest",
            name="uq_crai_scope_key",
        ),
        CheckConstraint(
            "length(trim(operation_namespace)) BETWEEN 1 AND 120",
            name="namespace_valid",
        ),
        CheckConstraint("key_version > 0", name="key_version_positive"),
        CheckConstraint("octet_length(key_digest) = 32", name="key_digest_sha256"),
        CheckConstraint("octet_length(request_hash) = 32", name="request_hash_sha256"),
        CheckConstraint(
            "status = 'COMPLETED' AND response_status_code = 200 "
            "AND response_projection IS NOT NULL "
            "AND jsonb_typeof(response_projection) = 'object' "
            "AND completed_at IS NOT NULL",
            name="completed_response_valid",
        ),
        CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
        CheckConstraint(
            "expires_at <= created_at + INTERVAL '24 hours'",
            name="expiry_within_24_hours",
        ),
        Index("ix_crai_tenant_expires", "tenant_id", "expires_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    customer_reference_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    message_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    operation_namespace: Mapped[str] = mapped_column(String(120), nullable=False)
    key_digest: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    key_version: Mapped[int] = mapped_column(Integer, nullable=False)
    request_hash: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="COMPLETED")
    response_status_code: Mapped[int] = mapped_column(Integer, nullable=False, server_default="200")
    response_projection: Mapped[dict] = mapped_column(JSONB, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
 "
            "AND (payload_redacted->>'slot') IN ('morning','afternoon','evening')",
            name="ck_customer_proposals_payload_allowlisted",
        ),
        CheckConstraint(
            "expires_at > created_at",
            name="ck_customer_proposals_expiry_after_creation",
        ),
        CheckConstraint(
            "(status = 'CONFIRMED' AND confirmed_by = 'CUSTOMER_EXPLICIT_CONFIRMATION' "
            "AND confirmation_source = 'CUSTOMER_WEB_CHAT_CONFIRM_BUTTON' "
            "AND confirmed_at IS NOT NULL AND action_id IS NOT NULL "
            "AND confirmation_key_version > 0 "
            "AND octet_length(confirmation_key_digest) = 32 "
            "AND octet_length(confirmation_request_hash) = 32 "
            "AND confirmation_key_expires_at = confirmed_at + INTERVAL '24 hours') "
            "OR (status <> 'CONFIRMED' AND confirmed_by IS NULL "
            "AND confirmation_source IS NULL AND confirmed_at IS NULL "
            "AND action_id IS NULL AND confirmation_key_version IS NULL "
            "AND confirmation_key_digest IS NULL AND confirmation_request_hash IS NULL "
            "AND confirmation_key_expires_at IS NULL)",
            name="ck_customer_proposals_confirmation_fields_match_status",
        ),
        CheckConstraint(
            "(confirmation_key_digest IS NULL AND confirmation_key_version IS NULL "
            "AND confirmation_request_hash IS NULL AND confirmation_key_expires_at IS NULL) "
            "OR (confirmation_key_digest IS NOT NULL AND confirmation_key_version > 0 "
            "AND confirmation_request_hash IS NOT NULL AND confirmation_key_expires_at IS NOT NULL)",
            name="ck_customer_proposals_confirmation_idempotency_complete",
        ),
        Index(
            "uq_customer_proposals_one_pending_per_conversation",
            "tenant_id",
            "conversation_id",
            unique=True,
            postgresql_where=text("status = 'PENDING'"),
        ),
        Index(
            "ix_customer_proposals_customer_status_expiry",
            "tenant_id",
            "customer_reference_id",
            "status",
            "expires_at",
        ),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    customer_reference_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    conversation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    shipment_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_message_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    action_type: Mapped[str] = mapped_column(String(40), nullable=False)
    payload_redacted: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="PENDING")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    confirmed_by: Mapped[str | None] = mapped_column(String(80))
    confirmation_source: Mapped[str | None] = mapped_column(String(80))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmation_key_version: Mapped[int | None] = mapped_column(Integer)
    confirmation_key_digest: Mapped[bytes | None] = mapped_column(LargeBinary(32))
    confirmation_request_hash: Mapped[bytes | None] = mapped_column(LargeBinary(32))
    confirmation_key_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    action_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))


class CustomerTurnCompletion(Base, UUIDPrimaryKey, CreatedAt):
    """Immutable exactly-once projection for a processed inbound customer message."""

    __tablename__ = "customer_turn_completions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "source_message_id", name="uq_customer_turn_completion_source"),
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "source_message_id"],
            ["messages.tenant_id", "messages.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "outbox_id"],
            ["outbox_events.tenant_id", "outbox_events.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "outcome_id"],
            ["conversation_outcomes.tenant_id", "conversation_outcomes.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "proposal_id"],
            ["customer_proposals.tenant_id", "customer_proposals.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "reply_message_id"],
            ["messages.tenant_id", "messages.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "octet_length(result_hash) = 32",
            name="ck_customer_turn_completions_result_hash_sha256",
        ),
        CheckConstraint(
            "jsonb_typeof(completion_projection) = 'object'",
            name="ck_customer_turn_completions_projection_object",
        ),
        CheckConstraint(
            "length(trim(decision_kind)) BETWEEN 1 AND 80",
            name="ck_customer_turn_completions_decision_kind_valid",
        ),
        Index(
            "ix_customer_turn_completions_tenant_completed",
            "tenant_id",
            "completed_at",
        ),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_message_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    conversation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    outbox_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    outcome_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    proposal_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    reply_message_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    decision_kind: Mapped[str] = mapped_column(String(80), nullable=False)
    conversation_status: Mapped[str] = mapped_column(String(40), nullable=False)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    result_hash: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    completion_projection: Mapped[dict] = mapped_column(JSONB, nullable=False)




class ShipmentTimelineEvent(Base, UUIDPrimaryKey, CreatedAt):
    __tablename__ = "shipment_timeline_events"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "shipment_id"],
            ["shipments.tenant_id", "shipments.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "ndr_event_id", "shipment_id"],
            ["ndr_events.tenant_id", "ndr_events.id", "ndr_events.shipment_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id", "shipment_id"],
            ["conversations.tenant_id", "conversations.id", "conversations.shipment_id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "action_id", "shipment_id"],
            ["actions.tenant_id", "actions.id", "actions.shipment_id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("source IN ('TMS','RELAYX')", name="source_valid"),
        Index("ix_timeline_tenant_shipment_occurred", "tenant_id", "shipment_id", "occurred_at"),
        Index(
            "uq_timeline_external_hash",
            "tenant_id",
            "shipment_id",
            "external_event_hash",
            unique=True,
            postgresql_where=text("external_event_hash IS NOT NULL"),
        ),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    shipment_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    ndr_event_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    conversation_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    action_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    external_event_hash: Mapped[bytes | None] = mapped_column(LargeBinary(64))
    detail_redacted: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ConsentRecord(Base, UUIDPrimaryKey, CreatedAt):
    __tablename__ = "consent_records"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_reference_id"],
            ["customer_references.tenant_id", "customer_references.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "shipment_id", "customer_reference_id"],
            [
                "shipments.tenant_id",
                "shipments.id",
                "shipments.customer_reference_id",
            ],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "source_message_id"],
            ["messages.tenant_id", "messages.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("scope IN ('CUSTOMER','SHIPMENT')", name="scope_valid"),
        CheckConstraint("state IN ('OPTED_IN','OPTED_OUT')", name="state_valid"),
        CheckConstraint(
            "(scope = 'CUSTOMER' AND shipment_id IS NULL) OR "
            "(scope = 'SHIPMENT' AND shipment_id IS NOT NULL)",
            name="scope_target_valid",
        ),
        Index(
            "ix_consent_customer_effective",
            "tenant_id",
            "customer_reference_id",
            "channel",
            "effective_at",
        ),
        Index(
            "ix_consent_shipment_effective",
            "tenant_id",
            "shipment_id",
            "channel",
            "effective_at",
        ),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    customer_reference_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    shipment_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False)
    source_message_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    effective_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class HumanIntervention(Base, UUIDPrimaryKey, CreatedAt):
    __tablename__ = "human_interventions"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            ondelete="CASCADE",
        ),
        Index("ix_human_interventions_tenant_status", "tenant_id", "status", "created_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    conversation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    owner_id: Mapped[str | None] = mapped_column(String(160))
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    resolution_note_redacted: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditEvent(Base, UUIDPrimaryKey, CreatedAt):
    __tablename__ = "audit_events"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        Index(
            "ix_audit_events_entity",
            "tenant_id",
            "entity_type",
            "entity_id",
            "created_at",
        ),
        Index("ix_audit_events_tenant_created", "tenant_id", "created_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String(160))
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    before_redacted: Mapped[dict | None] = mapped_column(JSONB)
    after_redacted: Mapped[dict | None] = mapped_column(JSONB)
    correlation_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))


class OperatorRequestIdempotency(Base, UUIDPrimaryKey, CreatedAt):
    __tablename__ = "operator_request_idempotency"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "tenant_id",
            "operator_subject",
            "operation",
            "idempotency_key_digest",
            name="uq_op_idempotency_scope_key",
        ),
        CheckConstraint(
            "length(trim(operator_subject)) BETWEEN 1 AND 160",
            name="ck_op_idempotency_subject_valid",
        ),
        CheckConstraint(
            "operation IN ('conversation:takeover', 'conversation:release')",
            name="ck_op_idempotency_operation_valid",
        ),
        CheckConstraint(
            "key_version > 0",
            name="ck_op_idempotency_key_version_positive",
        ),
        CheckConstraint(
            "octet_length(idempotency_key_digest) = 32",
            name="ck_op_idempotency_key_digest_sha256",
        ),
        CheckConstraint(
            "octet_length(request_hash) = 32",
            name="ck_op_idempotency_request_hash_sha256",
        ),
        CheckConstraint(
            "status IN ('IN_PROGRESS', 'COMPLETED')",
            name="ck_op_idempotency_status_valid",
        ),
        CheckConstraint(
            "(status = 'COMPLETED' AND completed_at IS NOT NULL "
            "AND response_version IS NOT NULL AND response_version > 0 "
            "AND response_status_code IN (200, 409) "
            "AND response_projection IS NOT NULL "
            "AND jsonb_typeof(response_projection) = 'object') "
            "OR (status = 'IN_PROGRESS' AND completed_at IS NULL "
            "AND response_version IS NULL AND response_status_code IS NULL "
            "AND response_projection IS NULL)",
            name="ck_op_idempotency_completion_fields",
        ),
        CheckConstraint("expires_at > created_at", name="ck_op_idempotency_expiry_after_creation"),
        Index("ix_op_idempotency_tenant_expires", "tenant_id", "expires_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    conversation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    operator_subject: Mapped[str] = mapped_column(String(160), nullable=False)
    operation: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key_digest: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    key_version: Mapped[int] = mapped_column(Integer, nullable=False)
    request_hash: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    response_version: Mapped[int | None] = mapped_column(Integer)
    response_status_code: Mapped[int | None] = mapped_column(Integer)
    response_projection: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CustomerAccessGrant(Base, UUIDPrimaryKey, CreatedAt):
    """One-time customer access grant for web chat (OD-1)."""

    __tablename__ = "customer_access_grants"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "tenant_id",
            "conversation_id",
            "id",
            name="uq_customer_access_grants_tenant_conversation_id",
        ),
        UniqueConstraint("token_digest", name="uq_customer_access_grants_token_digest"),
        CheckConstraint(
            "octet_length(token_digest) = 32",
            name="ck_customer_grants_token_digest_sha256",
        ),
        CheckConstraint(
            "status IN ('ACTIVE', 'EXCHANGED', 'REVOKED', 'EXPIRED')",
            name="ck_customer_grants_status_valid",
        ),
        CheckConstraint(
            "ttl_seconds BETWEEN 60 AND 259200",
            name="ck_customer_grants_ttl_bounded",
        ),
        CheckConstraint("expires_at > created_at", name="ck_customer_grants_expiry_after_creation"),
        Index("ix_customer_grants_tenant_expires", "tenant_id", "expires_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    conversation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    token_digest: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    ttl_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    exchanged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CustomerSession(Base, UUIDPrimaryKey, CreatedAt):
    """HttpOnly cookie-backed customer web-chat session (OD-1, OD-3)."""

    __tablename__ = "customer_sessions"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "conversation_id", "grant_id"],
            [
                "customer_access_grants.tenant_id",
                "customer_access_grants.conversation_id",
                "customer_access_grants.id",
            ],
            name="fk_customer_sessions_grant_scope",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("session_digest", name="uq_customer_sessions_session_digest"),
        CheckConstraint(
            "octet_length(session_digest) = 32",
            name="digest_sha256",
        ),
        CheckConstraint(
            "status IN ('ACTIVE', 'REVOKED', 'EXPIRED')",
            name="status_valid",
        ),
        CheckConstraint(
            "expires_at > created_at",
            name="expiry_after_creation",
        ),
        CheckConstraint("idle_expires_at > created_at", name="idle_expiry_after_creation"),
        CheckConstraint("absolute_expires_at > created_at", name="absolute_expiry_after_creation"),
        CheckConstraint(
            "absolute_expires_at <= created_at + INTERVAL '8 hours'",
            name="absolute_expiry_within_policy",
        ),
        CheckConstraint("idle_expires_at <= absolute_expires_at", name="idle_not_after_absolute"),
        CheckConstraint(
            "expires_at = LEAST(idle_expires_at, absolute_expires_at)",
            name="effective_expiry_matches_deadlines",
        ),
        CheckConstraint(
            "csrf_version > 0 AND csrf_key_version > 0",
            name="csrf_versions_positive",
        ),
        Index("ix_customer_sessions_tenant_expires", "tenant_id", "expires_at"),
        Index("ix_customer_sessions_tenant_idle_expires", "tenant_id", "idle_expires_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    conversation_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    grant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    session_digest: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    # `expires_at` remains the effective deadline for compatibility.
    # The two explicit limits keep sliding idle expiry from extending absolute life.
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    idle_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    absolute_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    csrf_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    csrf_key_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CustomerCommunicationSuppression(Base, UUIDPrimaryKey, CreatedAt):
    """Irreversible tenant/customer-wide customer-chat STOP suppression."""

    __tablename__ = "customer_communication_suppressions"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_reference_id"],
            ["customer_references.tenant_id", "customer_references.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "source_message_id"],
            ["messages.tenant_id", "messages.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "tenant_id",
            "customer_reference_id",
            name="uq_customer_suppression_tenant_customer",
        ),
        CheckConstraint(
            "reason_code = 'CUSTOMER_STOP'",
            name="reason_code_is_customer_stop",
        ),
        CheckConstraint(
            "channel = 'RELAYX_WEB_CHAT'",
            name="channel_is_relayx_web_chat",
        ),
        Index(
            "ix_customer_suppression_tenant_created",
            "tenant_id",
            "created_at",
        ),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    customer_reference_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    source_message_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    reason_code: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="CUSTOMER_STOP"
    )
    channel: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="RELAYX_WEB_CHAT"
    )


class CustomerMessageIdempotency(Base, UUIDPrimaryKey, CreatedAt):
    """Twenty-four-hour immutable acceptance replay for customer chat messages."""

    __tablename__ = "customer_message_idempotency"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_reference_id"],
            ["customer_references.tenant_id", "customer_references.id"],
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "tenant_id",
            "customer_reference_id",
            "operation_namespace",
            "key_digest",
            name="uq_cmi_scope_key",
        ),
        CheckConstraint(
            "length(trim(operation_namespace)) BETWEEN 1 AND 80", name="namespace_valid"
        ),
        CheckConstraint("key_version > 0", name="key_version_positive"),
        CheckConstraint("octet_length(key_digest) = 32", name="key_digest_sha256"),
        CheckConstraint("octet_length(request_hash) = 32", name="request_hash_sha256"),
        CheckConstraint("status IN ('IN_PROGRESS', 'COMPLETED')", name="status_valid"),
        CheckConstraint(
            "(status = 'COMPLETED' AND completed_at IS NOT NULL "
            "AND response_status_code = 202 AND response_projection IS NOT NULL "
            "AND jsonb_typeof(response_projection) = 'object') "
            "OR (status = 'IN_PROGRESS' AND completed_at IS NULL "
            "AND response_status_code IS NULL AND response_projection IS NULL)",
            name="completion_fields_match_status",
        ),
        CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
        CheckConstraint(
            "expires_at <= created_at + INTERVAL '24 hours'",
            name="expiry_within_24_hours",
        ),
        Index("ix_cmi_tenant_expires", "tenant_id", "expires_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    customer_reference_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    operation_namespace: Mapped[str] = mapped_column(String(80), nullable=False)
    key_digest: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    key_version: Mapped[int] = mapped_column(Integer, nullable=False)
    request_hash: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="IN_PROGRESS")
    response_status_code: Mapped[int | None] = mapped_column(Integer)
    response_projection: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CustomerRenderAckIdempotency(Base, UUIDPrimaryKey, CreatedAt):
    """Twenty-four-hour replay record for authenticated render acknowledgements."""

    __tablename__ = "customer_render_ack_idempotency"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_reference_id"],
            ["customer_references.tenant_id", "customer_references.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "tenant_id",
            "customer_reference_id",
            "operation_namespace",
            "key_digest",
            name="uq_crai_scope_key",
        ),
        CheckConstraint(
            "length(trim(operation_namespace)) BETWEEN 1 AND 120",
            name="namespace_valid",
        ),
        CheckConstraint("key_version > 0", name="key_version_positive"),
        CheckConstraint("octet_length(key_digest) = 32", name="key_digest_sha256"),
        CheckConstraint("octet_length(request_hash) = 32", name="request_hash_sha256"),
        CheckConstraint(
            "status = 'COMPLETED' AND response_status_code = 200 "
            "AND response_projection IS NOT NULL "
            "AND jsonb_typeof(response_projection) = 'object' "
            "AND completed_at IS NOT NULL",
            name="completed_response_valid",
        ),
        CheckConstraint("expires_at > created_at", name="expiry_after_creation"),
        CheckConstraint(
            "expires_at <= created_at + INTERVAL '24 hours'",
            name="expiry_within_24_hours",
        ),
        Index("ix_crai_tenant_expires", "tenant_id", "expires_at"),
    )

    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    customer_reference_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    message_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    operation_namespace: Mapped[str] = mapped_column(String(120), nullable=False)
    key_digest: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    key_version: Mapped[int] = mapped_column(Integer, nullable=False)
    request_hash: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default="COMPLETED")
    response_status_code: Mapped[int] = mapped_column(Integer, nullable=False, server_default="200")
    response_projection: Mapped[dict] = mapped_column(JSONB, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
