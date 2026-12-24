"""Operator-request idempotency store with tenant RLS and least-privilege grants."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004_operator_idempotency"
down_revision = "0003_action_dispatch_runtime"
branch_labels = None
depends_on = None

_TABLE_NAME = "operator_request_idempotency"


def upgrade() -> None:
    op.create_table(
        _TABLE_NAME,
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("conversation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("operator_subject", sa.String(length=160), nullable=False),
        sa.Column("operation", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key_digest", sa.LargeBinary(length=32), nullable=False),
        sa.Column("key_version", sa.Integer(), nullable=False),
        sa.Column("request_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("response_version", sa.Integer(), nullable=True),
        sa.Column("response_status_code", sa.Integer(), nullable=True),
        sa.Column("response_projection", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_operator_request_idempotency")),
        sa.UniqueConstraint(
            "tenant_id",
            "operator_subject",
            "operation",
            "idempotency_key_digest",
            name="uq_op_idempotency_scope_key",
        ),
        sa.CheckConstraint(
            "length(trim(operator_subject)) BETWEEN 1 AND 160",
            name="ck_op_idempotency_subject_nonempty",
        ),
        sa.CheckConstraint(
            "operation IN ('conversation:takeover', 'conversation:release')",
            name="ck_op_idempotency_operation_valid",
        ),
        sa.CheckConstraint(
            "key_version > 0",
            name="ck_op_idempotency_key_version_positive",
        ),
        sa.CheckConstraint(
            "octet_length(idempotency_key_digest) = 32",
            name="ck_op_idempotency_key_digest_sha256",
        ),
        sa.CheckConstraint(
            "octet_length(request_hash) = 32",
            name="ck_op_idempotency_request_hash_sha256",
        ),
        sa.CheckConstraint(
            "expires_at > created_at",
            name="ck_op_idempotency_expiry_after_creation",
        ),
        sa.CheckConstraint(
            "status IN ('IN_PROGRESS', 'COMPLETED')",
            name="ck_op_idempotency_status_valid",
        ),
        sa.CheckConstraint(
            "(status = 'COMPLETED' AND completed_at IS NOT NULL "
            "AND response_version IS NOT NULL AND response_version > 0 "
            "AND response_status_code IS NOT NULL "
            "AND response_status_code BETWEEN 100 AND 599 "
            "AND response_projection IS NOT NULL) "
            "OR (status = 'IN_PROGRESS' AND completed_at IS NULL "
            "AND response_version IS NULL AND response_status_code IS NULL "
            "AND response_projection IS NULL)",
            name="ck_op_idempotency_completion_fields",
        ),
    )
    op.create_index(
        "ix_op_idempotency_tenant_expires",
        _TABLE_NAME,
        ["tenant_id", "expires_at"],
    )

    op.execute(f"ALTER TABLE {_TABLE_NAME} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {_TABLE_NAME} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"""
        CREATE POLICY relayx_tenant_isolation ON {_TABLE_NAME}
        USING (tenant_id = NULLIF(current_setting('relayx.tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('relayx.tenant_id', true), '')::uuid)
        """
    )

    # Account for 0001's broad default table grants to relayx_app:
    # live requests reuse expired rows via UPDATE and do not need DELETE.
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON {_TABLE_NAME} TO relayx_app")
    op.execute(f"REVOKE DELETE ON {_TABLE_NAME} FROM relayx_app")


def downgrade() -> None:
    op.execute(f"DROP POLICY IF EXISTS relayx_tenant_isolation ON {_TABLE_NAME}")
    op.drop_index("ix_op_idempotency_tenant_expires", table_name=_TABLE_NAME)
    op.drop_table(_TABLE_NAME)
