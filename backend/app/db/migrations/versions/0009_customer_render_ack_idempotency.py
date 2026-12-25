"""Persist operation-scoped render-ack idempotency receipts.

Revision ID: 0009_customer_render_ack_idempotency
Revises: 0008_customer_chat_runtime_guards
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009_customer_render_ack_idempotency"
down_revision = "0008_customer_chat_runtime_guards"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "customer_render_ack_idempotency",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("customer_reference_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("message_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("operation_namespace", sa.String(length=120), nullable=False),
        sa.Column("key_digest", sa.LargeBinary(length=32), nullable=False),
        sa.Column("key_version", sa.Integer(), nullable=False),
        sa.Column("request_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="COMPLETED", nullable=False),
        sa.Column("response_status_code", sa.Integer(), server_default="200", nullable=False),
        sa.Column("response_projection", postgresql.JSONB(none_as_null=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_reference_id"],
            ["customer_references.tenant_id", "customer_references.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "message_id"],
            ["messages.tenant_id", "messages.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_render_ack_idempotency")),
        sa.UniqueConstraint(
            "tenant_id",
            "customer_reference_id",
            "operation_namespace",
            "key_digest",
            name="uq_crai_scope_key",
        ),
        sa.CheckConstraint(
            "length(trim(operation_namespace)) BETWEEN 1 AND 120",
            name=op.f("ck_customer_render_ack_idempotency_namespace_valid"),
        ),
        sa.CheckConstraint(
            "key_version > 0",
            name=op.f("ck_customer_render_ack_idempotency_key_version_positive"),
        ),
        sa.CheckConstraint(
            "octet_length(key_digest) = 32",
            name=op.f("ck_customer_render_ack_idempotency_key_digest_sha256"),
        ),
        sa.CheckConstraint(
            "octet_length(request_hash) = 32",
            name=op.f("ck_customer_render_ack_idempotency_request_hash_sha256"),
        ),
        sa.CheckConstraint(
            "status = 'COMPLETED' AND response_status_code = 200 "
            "AND response_projection IS NOT NULL "
            "AND jsonb_typeof(response_projection) = 'object' "
            "AND completed_at IS NOT NULL",
            name=op.f("ck_customer_render_ack_idempotency_completed_response_valid"),
        ),
        sa.CheckConstraint(
            "expires_at > created_at",
            name=op.f("ck_customer_render_ack_idempotency_expiry_after_creation"),
        ),
        sa.CheckConstraint(
            "expires_at <= created_at + INTERVAL '24 hours'",
            name=op.f("ck_customer_render_ack_idempotency_expiry_within_24_hours"),
        ),
    )
    op.create_index(
        "ix_crai_tenant_expires",
        "customer_render_ack_idempotency",
        ["tenant_id", "expires_at"],
    )
    op.execute("ALTER TABLE customer_render_ack_idempotency ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE customer_render_ack_idempotency FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation_customer_render_ack_idempotency
        ON customer_render_ack_idempotency
        USING (tenant_id = NULLIF(current_setting('relayx.tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('relayx.tenant_id', true), '')::uuid)
        """
    )
    op.execute(
        """
        CREATE TRIGGER relayx_customer_render_ack_append_only
        BEFORE UPDATE OR DELETE ON customer_render_ack_idempotency
        FOR EACH ROW EXECUTE FUNCTION relayx_reject_append_only_mutation()
        """
    )
    op.execute("GRANT SELECT, INSERT ON customer_render_ack_idempotency TO relayx_app")


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS relayx_customer_render_ack_append_only "
        "ON customer_render_ack_idempotency"
    )
    op.drop_index("ix_crai_tenant_expires", table_name="customer_render_ack_idempotency")
    op.drop_table("customer_render_ack_idempotency")
