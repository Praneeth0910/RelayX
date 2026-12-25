"""Customer one-time access grants and HttpOnly session persistence (OD-1)."""

import sqlalchemy as sa
from alembic import op

revision = "0005_customer_grant_sessions"
down_revision = "0004_operator_idempotency"
branch_labels = None
depends_on = None

_GRANTS_TABLE = "customer_access_grants"
_SESSIONS_TABLE = "customer_sessions"


def _enable_tenant_rls(table_name: str, policy_name: str) -> None:
    op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"""
        CREATE POLICY {policy_name} ON {table_name}
        USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
        """
    )


def upgrade() -> None:
    op.create_table(
        _GRANTS_TABLE,
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("conversation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("token_digest", sa.LargeBinary(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("ttl_seconds", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("exchanged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_access_grants")),
        sa.UniqueConstraint("token_digest", name="uq_customer_access_grants_token_digest"),
        sa.CheckConstraint(
            "octet_length(token_digest) = 32",
            name="ck_customer_grants_token_digest_sha256",
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'EXCHANGED', 'REVOKED', 'EXPIRED')",
            name="ck_customer_grants_status_valid",
        ),
        sa.CheckConstraint(
            "ttl_seconds BETWEEN 60 AND 259200",
            name="ck_customer_grants_ttl_bounded",
        ),
        sa.CheckConstraint(
            "expires_at > created_at",
            name="ck_customer_grants_expiry_after_creation",
        ),
    )
    op.create_index(
        "ix_customer_grants_tenant_expires",
        _GRANTS_TABLE,
        ["tenant_id", "expires_at"],
    )
    _enable_tenant_rls(_GRANTS_TABLE, "tenant_isolation_customer_access_grants")

    op.create_table(
        _SESSIONS_TABLE,
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("conversation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("grant_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("session_digest", sa.LargeBinary(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["grant_id"],
            ["customer_access_grants.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_sessions")),
        sa.UniqueConstraint("session_digest", name="uq_customer_sessions_session_digest"),
        sa.CheckConstraint(
            "octet_length(session_digest) = 32",
            name="ck_customer_sessions_digest_sha256",
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'REVOKED', 'EXPIRED')",
            name="ck_customer_sessions_status_valid",
        ),
        sa.CheckConstraint(
            "expires_at > created_at",
            name="ck_customer_sessions_expiry_after_creation",
        ),
    )
    op.create_index(
        "ix_customer_sessions_tenant_expires",
        _SESSIONS_TABLE,
        ["tenant_id", "expires_at"],
    )
    _enable_tenant_rls(_SESSIONS_TABLE, "tenant_isolation_customer_sessions")


def downgrade() -> None:
    op.drop_index("ix_customer_sessions_tenant_expires", table_name=_SESSIONS_TABLE)
    op.drop_table(_SESSIONS_TABLE)
    op.drop_index("ix_customer_grants_tenant_expires", table_name=_GRANTS_TABLE)
    op.drop_table(_GRANTS_TABLE)
