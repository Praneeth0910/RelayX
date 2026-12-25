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
            "AND response_status_code IN (200, 409) "
            "AND response_projection IS NOT NULL "
            "AND jsonb_typeof(response_projection) = 'object') "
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

    # A dedicated non-login role performs tenant-scoped TTL cleanup. It is
    # neither table owner nor superuser and does not bypass FORCE RLS.
    op.execute(
        """
        DO $relayx$
        DECLARE
            role_can_login boolean;
            role_is_superuser boolean;
            role_bypasses_rls boolean;
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_catalog.pg_roles
                WHERE rolname = 'relayx_maintenance'
            ) THEN
                CREATE ROLE relayx_maintenance
                    NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
                    NOINHERIT NOREPLICATION NOBYPASSRLS;
            ELSE
                SELECT rolcanlogin, rolsuper, rolbypassrls
                INTO role_can_login, role_is_superuser, role_bypasses_rls
                FROM pg_catalog.pg_roles
                WHERE rolname = 'relayx_maintenance';
                IF role_can_login OR role_is_superuser OR role_bypasses_rls THEN
                    RAISE EXCEPTION
                        'relayx_maintenance exists with unsafe LOGIN/SUPERUSER/BYPASSRLS attributes';
                END IF;
            END IF;
        END
        $relayx$
        """
    )

    # 0001's default table grants are broad. Revoke them, then grant only the
    # SELECT/INSERT plus specific UPDATE columns needed by the runtime store.
    op.execute(f"REVOKE ALL PRIVILEGES ON TABLE {_TABLE_NAME} FROM PUBLIC")
    op.execute(f"REVOKE ALL PRIVILEGES ON TABLE {_TABLE_NAME} FROM relayx_app")
    op.execute(f"GRANT SELECT, INSERT ON TABLE {_TABLE_NAME} TO relayx_app")
    op.execute(
        f"GRANT UPDATE (conversation_id, key_version, request_hash, status, response_version, "
        f"response_status_code, response_projection, expires_at, created_at, completed_at) "
        f"ON TABLE {_TABLE_NAME} TO relayx_app"
    )
    op.execute("GRANT USAGE ON SCHEMA public TO relayx_maintenance")
    op.execute(f"GRANT SELECT, DELETE ON TABLE {_TABLE_NAME} TO relayx_maintenance")
    # PostgreSQL requires UPDATE on at least one column for SELECT FOR UPDATE.
    # Grant only the immutable primary-key column to the maintenance role.
    op.execute(f"GRANT UPDATE (id) ON TABLE {_TABLE_NAME} TO relayx_maintenance")

    # SECURITY DEFINER is safe here because its owner is a NOLOGIN,
    # non-BYPASSRLS role and FORCE RLS remains enabled on the table.
    op.execute(
        """
        CREATE FUNCTION public.relayx_purge_operator_request_idempotency(
            p_batch_size integer DEFAULT 500
        )
        RETURNS integer
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $relayx$
        DECLARE
            bound_tenant uuid;
            deleted_count integer;
        BEGIN
            IF p_batch_size IS NULL OR p_batch_size < 1 OR p_batch_size > 5000 THEN
                RAISE EXCEPTION 'batch size must be between 1 and 5000';
            END IF;

            bound_tenant :=
                NULLIF(pg_catalog.current_setting('relayx.tenant_id', true), '')::uuid;
            IF bound_tenant IS NULL THEN
                RAISE EXCEPTION 'tenant RLS context is required for idempotency cleanup';
            END IF;

            WITH expired AS (
                SELECT id
                FROM public.operator_request_idempotency
                WHERE tenant_id = bound_tenant
                  AND expires_at <= pg_catalog.clock_timestamp()
                ORDER BY expires_at, id
                FOR UPDATE SKIP LOCKED
                LIMIT p_batch_size
            )
            DELETE FROM public.operator_request_idempotency AS records
            USING expired
            WHERE records.id = expired.id;

            GET DIAGNOSTICS deleted_count = ROW_COUNT;
            RETURN deleted_count;
        END
        $relayx$
        """
    )
    # Ownership transfer requires CREATE on the schema. Grant it only during
    # this migration transaction, then revoke it immediately.
    op.execute("GRANT CREATE ON SCHEMA public TO relayx_maintenance")
    op.execute("GRANT relayx_maintenance TO CURRENT_USER")
    op.execute(
        """
        ALTER FUNCTION public.relayx_purge_operator_request_idempotency(integer)
        OWNER TO relayx_maintenance
        """
    )
    op.execute("REVOKE relayx_maintenance FROM CURRENT_USER")
    op.execute("REVOKE CREATE ON SCHEMA public FROM relayx_maintenance")
    op.execute(
        """
        REVOKE ALL ON FUNCTION
        public.relayx_purge_operator_request_idempotency(integer) FROM PUBLIC
        """
    )
    op.execute(
        """
        GRANT EXECUTE ON FUNCTION
        public.relayx_purge_operator_request_idempotency(integer)
        TO relayx_maintenance
        """
    )
    op.execute(
        """
        CREATE FUNCTION public.relayx_require_completed_operator_request()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $relayx$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM public.operator_request_idempotency
                WHERE id = NEW.id
                  AND status = 'IN_PROGRESS'
            ) THEN
                RAISE EXCEPTION
                    'operator idempotency reservation must complete before transaction commit'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END
        $relayx$
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER ck_operator_request_must_complete
        AFTER INSERT OR UPDATE ON public.operator_request_idempotency
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION public.relayx_require_completed_operator_request()
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS ck_operator_request_must_complete "
        "ON public.operator_request_idempotency"
    )
    op.execute("DROP FUNCTION IF EXISTS public.relayx_require_completed_operator_request()")
    op.execute("DROP FUNCTION IF EXISTS public.relayx_purge_operator_request_idempotency(integer)")
    op.execute(f"DROP POLICY IF EXISTS relayx_tenant_isolation ON {_TABLE_NAME}")
    op.drop_index("ix_op_idempotency_tenant_expires", table_name=_TABLE_NAME)
    op.drop_table(_TABLE_NAME)
