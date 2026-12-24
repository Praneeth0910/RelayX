"""Phase 2B durable NDR ingestion persistence primitives."""

import sqlalchemy as sa
from alembic import op

revision = "0002_phase2b_ingestion"
down_revision = "0001_phase1"
branch_labels = None
depends_on = None


def _rls(table: str) -> None:
    op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
    op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
    op.execute(
        f"""
        CREATE POLICY relayx_tenant_isolation ON "{table}"
        USING (tenant_id = NULLIF(current_setting('relayx.tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('relayx.tenant_id', true), '')::uuid)
        """
    )


def upgrade() -> None:
    op.add_column(
        "ndr_events",
        sa.Column(
            "fingerprint_key_version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
    )
    op.create_check_constraint(
        "ck_ndr_events_fingerprint_key_version_positive",
        "ndr_events",
        "fingerprint_key_version > 0",
    )
    op.create_table(
        "ndr_ingestion_receipts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("ndr_event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("disposition", sa.String(16), nullable=False),
        sa.Column("normalized_payload_hash", sa.LargeBinary(32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_ndr_ingestion_receipts_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "ndr_event_id"],
            ["ndr_events.tenant_id", "ndr_events.id"],
            name="fk_ndr_ingestion_receipts_event_tenant",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "source IN ('WEBHOOK','POLL')",
            name="ck_ndr_ingestion_receipts_source_valid",
        ),
        sa.CheckConstraint(
            "disposition IN ('ACCEPTED','DUPLICATE','CONFLICT')",
            name="ck_ndr_ingestion_receipts_disposition_valid",
        ),
        sa.CheckConstraint(
            "octet_length(normalized_payload_hash) = 32",
            name="ck_ndr_ingestion_receipts_normalized_payload_hash_sha256",
        ),
    )
    op.create_index(
        "ix_ndr_ingestion_receipts_tenant_event_created",
        "ndr_ingestion_receipts",
        ["tenant_id", "ndr_event_id", "created_at"],
    )
    op.create_table(
        "ndr_ingestion_outbox",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("ndr_event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "event_type",
            sa.String(80),
            nullable=False,
            server_default=sa.text("'NDR_INGESTED'"),
        ),
        sa.Column(
            "status",
            sa.String(24),
            nullable=False,
            server_default=sa.text("'PENDING'"),
        ),
        sa.Column(
            "attempts", sa.Integer(), nullable=False, server_default=sa.text("0")
        ),
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_owner", sa.String(160), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "fencing_token",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "ndr_event_id",
            "event_type",
            name="uq_ndr_ingestion_outbox_event_type",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_ndr_ingestion_outbox_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "ndr_event_id"],
            ["ndr_events.tenant_id", "ndr_events.id"],
            name="fk_ndr_ingestion_outbox_event_tenant",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "event_type = 'NDR_INGESTED'",
            name="ck_ndr_ingestion_outbox_event_type_valid",
        ),
        sa.CheckConstraint(
            "status IN ('PENDING','LEASED','COMPLETED','DEAD_LETTER','CANCELLED')",
            name="ck_ndr_ingestion_outbox_status_valid",
        ),
        sa.CheckConstraint(
            "attempts >= 0 AND fencing_token >= 0",
            name="ck_ndr_ingestion_outbox_counters_nonnegative",
        ),
        sa.CheckConstraint(
            "(status = 'LEASED' AND lease_owner IS NOT NULL AND lease_expires_at IS NOT NULL) "
            "OR (status <> 'LEASED' AND lease_owner IS NULL AND lease_expires_at IS NULL)",
            name="ck_ndr_ingestion_outbox_lease_fields_match_status",
        ),
        sa.CheckConstraint(
            "(status = 'COMPLETED' AND completed_at IS NOT NULL) "
            "OR (status <> 'COMPLETED' AND completed_at IS NULL)",
            name="ck_ndr_ingestion_outbox_completed_at_matches_status",
        ),
    )
    op.create_index(
        "ix_ndr_ingestion_outbox_claim",
        "ndr_ingestion_outbox",
        ["status", "available_at", "created_at"],
    )
    op.create_index(
        "ix_ndr_ingestion_outbox_tenant_lease",
        "ndr_ingestion_outbox",
        ["tenant_id", "lease_expires_at"],
    )
    _rls("ndr_ingestion_receipts")
    _rls("ndr_ingestion_outbox")
    op.execute(
        """
        CREATE TRIGGER relayx_append_only_guard
        BEFORE UPDATE OR DELETE ON ndr_ingestion_receipts
        FOR EACH ROW EXECUTE FUNCTION relayx_reject_append_only_mutation()
        """
    )
    op.execute("GRANT SELECT, INSERT ON ndr_ingestion_receipts TO relayx_app")
    op.execute("REVOKE UPDATE, DELETE ON ndr_ingestion_receipts FROM relayx_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON ndr_ingestion_outbox TO relayx_app")
    op.execute("REVOKE DELETE ON ndr_ingestion_outbox FROM relayx_app")


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS relayx_append_only_guard ON ndr_ingestion_receipts"
    )
    op.drop_table("ndr_ingestion_outbox")
    op.drop_table("ndr_ingestion_receipts")
    op.drop_constraint(
        "ck_ndr_events_fingerprint_key_version_positive",
        "ndr_events",
        type_="check",
    )
    op.drop_column("ndr_events", "fingerprint_key_version")
