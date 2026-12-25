"""Durable customer STOP suppression, message idempotency and session expiry.

Revision ID: 0007_customer_chat_persistence
Revises: 0006_customer_grant_scope
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007_customer_chat_persistence"
down_revision = "0006_customer_grant_scope"
branch_labels = None
depends_on = None


def _tenant_rls(table: str, policy: str) -> None:
    op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
    op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
    op.execute(
        f"""
        CREATE POLICY {policy} ON "{table}"
        USING (tenant_id = NULLIF(current_setting('relayx.tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('relayx.tenant_id', true), '')::uuid)
        """
    )


def upgrade() -> None:
    # Historical messages are NOT_APPLICABLE; do not infer prior delivery.
    op.add_column(
        "messages",
        sa.Column(
            "display_state", sa.String(length=24), server_default="NOT_APPLICABLE", nullable=False
        ),
    )
    op.add_column("messages", sa.Column("available_at", sa.DateTime(timezone=True)))
    op.add_column("messages", sa.Column("displayed_at", sa.DateTime(timezone=True)))
    op.create_check_constraint(
        "ck_messages_display_state_valid",
        "messages",
        "display_state IN ('NOT_APPLICABLE','QUEUED','AVAILABLE','DISPLAYED','SUPPRESSED','UNKNOWN_OUTCOME','FAILED')",
    )
    op.create_check_constraint(
        "ck_messages_display_timestamps_valid",
        "messages",
        "(direction <> 'OUTBOUND' AND display_state = 'NOT_APPLICABLE' AND available_at IS NULL AND displayed_at IS NULL) OR "
        "(direction = 'OUTBOUND' AND ((display_state IN ('NOT_APPLICABLE','QUEUED','SUPPRESSED') AND available_at IS NULL AND displayed_at IS NULL) OR "
        "(display_state = 'AVAILABLE' AND available_at IS NOT NULL AND displayed_at IS NULL) OR "
        "(display_state = 'DISPLAYED' AND available_at IS NOT NULL AND displayed_at IS NOT NULL AND displayed_at >= available_at) OR "
        "(display_state IN ('UNKNOWN_OUTCOME','FAILED') AND displayed_at IS NULL)))",
    )
    op.execute(
        """
        CREATE FUNCTION relayx_guard_message_display_lifecycle()
        RETURNS trigger LANGUAGE plpgsql AS $relayx$
        BEGIN
            IF OLD.display_state IS DISTINCT FROM NEW.display_state THEN
                IF OLD.display_state = 'QUEUED'
                   AND NEW.display_state NOT IN ('AVAILABLE','SUPPRESSED','UNKNOWN_OUTCOME','FAILED') THEN
                    RAISE EXCEPTION 'invalid message display transition from QUEUED' USING ERRCODE = '23514';
                ELSIF OLD.display_state = 'AVAILABLE'
                   AND NEW.display_state NOT IN ('DISPLAYED','UNKNOWN_OUTCOME','FAILED') THEN
                    RAISE EXCEPTION 'invalid message display transition from AVAILABLE' USING ERRCODE = '23514';
                ELSIF OLD.display_state NOT IN ('QUEUED','AVAILABLE') THEN
                    RAISE EXCEPTION 'message display state is terminal or not applicable' USING ERRCODE = '23514';
                END IF;
            END IF;
            IF OLD.available_at IS NOT NULL AND NEW.available_at IS DISTINCT FROM OLD.available_at THEN
                RAISE EXCEPTION 'message available_at is immutable once recorded' USING ERRCODE = '55000';
            END IF;
            IF OLD.displayed_at IS NOT NULL AND NEW.displayed_at IS DISTINCT FROM OLD.displayed_at THEN
                RAISE EXCEPTION 'message displayed_at is immutable once recorded' USING ERRCODE = '55000';
            END IF;
            RETURN NEW;
        END;
        $relayx$;
        CREATE TRIGGER relayx_message_display_lifecycle_guard
        BEFORE UPDATE ON messages FOR EACH ROW
        EXECUTE FUNCTION relayx_guard_message_display_lifecycle();
        """
    )
    # Upgrade existing sessions without extending their original lifetime:
    # the existing expires_at is the legacy absolute deadline.
    op.add_column(
        "customer_sessions",
        sa.Column("idle_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "customer_sessions",
        sa.Column("absolute_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "customer_sessions",
        sa.Column("csrf_version", sa.Integer(), server_default="1", nullable=False),
    )
    op.add_column(
        "customer_sessions",
        sa.Column("csrf_key_version", sa.Integer(), server_default="1", nullable=False),
    )
    op.execute(
        """
        UPDATE customer_sessions
        SET idle_expires_at = LEAST(expires_at, created_at + INTERVAL '30 minutes'),
            absolute_expires_at = LEAST(expires_at, created_at + INTERVAL '8 hours')
        """
    )
    op.execute(
        """
        UPDATE customer_sessions
        SET expires_at = LEAST(idle_expires_at, absolute_expires_at)
        """
    )
    op.alter_column("customer_sessions", "idle_expires_at", nullable=False)
    op.alter_column("customer_sessions", "absolute_expires_at", nullable=False)
    op.create_check_constraint(
        "ck_customer_sessions_idle_expiry_after_creation",
        "customer_sessions",
        "idle_expires_at > created_at",
    )
    op.create_check_constraint(
        "ck_customer_sessions_absolute_expiry_after_creation",
        "customer_sessions",
        "absolute_expires_at > created_at",
    )
    op.create_check_constraint(
        "ck_customer_sessions_idle_not_after_absolute",
        "customer_sessions",
        "idle_expires_at <= absolute_expires_at",
    )
    op.create_check_constraint(
        "ck_customer_sessions_csrf_versions_positive",
        "customer_sessions",
        "csrf_version > 0 AND csrf_key_version > 0",
    )
    op.create_check_constraint(
        "ck_customer_sessions_effective_expiry_matches_deadlines",
        "customer_sessions",
        "expires_at = LEAST(idle_expires_at, absolute_expires_at)",
    )
    op.create_index(
        "ix_customer_sessions_tenant_idle_expires",
        "customer_sessions",
        ["tenant_id", "idle_expires_at"],
    )
    op.execute(
        """
        CREATE FUNCTION relayx_guard_customer_session_deadlines()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $relayx$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.absolute_expires_at > NEW.created_at + INTERVAL '8 hours'
                   OR NEW.idle_expires_at > NEW.created_at + INTERVAL '30 minutes' THEN
                    RAISE EXCEPTION 'customer session deadlines exceed initial policy limits'
                        USING ERRCODE = '23514';
                END IF;
            ELSE
                IF ROW(
                    NEW.tenant_id, NEW.conversation_id, NEW.grant_id,
                    NEW.session_digest, NEW.created_at, NEW.absolute_expires_at
                ) IS DISTINCT FROM ROW(
                    OLD.tenant_id, OLD.conversation_id, OLD.grant_id,
                    OLD.session_digest, OLD.created_at, OLD.absolute_expires_at
                ) THEN
                    RAISE EXCEPTION 'customer session identity and absolute expiry are immutable'
                        USING ERRCODE = '55000';
                END IF;
                IF NEW.idle_expires_at > LEAST(
                    NEW.absolute_expires_at,
                    clock_timestamp() + INTERVAL '30 minutes' + INTERVAL '5 seconds'
                ) THEN
                    RAISE EXCEPTION 'customer session idle expiry exceeds sliding idle limit'
                        USING ERRCODE = '23514';
                END IF;
                IF NEW.csrf_version < OLD.csrf_version
                   OR NEW.csrf_version > OLD.csrf_version + 1
                   OR NEW.csrf_key_version < OLD.csrf_key_version THEN
                    RAISE EXCEPTION 'customer session CSRF versions cannot move backwards'
                        USING ERRCODE = '55000';
                END IF;
            END IF;
            IF NEW.expires_at <> LEAST(NEW.idle_expires_at, NEW.absolute_expires_at) THEN
                RAISE EXCEPTION 'customer session effective expiry must equal the earlier deadline'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $relayx$;

        CREATE TRIGGER relayx_customer_session_deadlines_guard
        BEFORE INSERT OR UPDATE ON customer_sessions
        FOR EACH ROW EXECUTE FUNCTION relayx_guard_customer_session_deadlines();
        """
    )

    op.create_table(
        "customer_communication_suppressions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("customer_reference_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_message_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "reason_code", sa.String(length=32), server_default="CUSTOMER_STOP", nullable=False
        ),
        sa.Column(
            "channel", sa.String(length=32), server_default="RELAYX_WEB_CHAT", nullable=False
        ),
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
            ["tenant_id", "source_message_id"],
            ["messages.tenant_id", "messages.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_communication_suppressions")),
        sa.UniqueConstraint(
            "tenant_id",
            "customer_reference_id",
            name="uq_customer_suppression_tenant_customer",
        ),
        sa.CheckConstraint(
            "reason_code = 'CUSTOMER_STOP'",
            name="ck_customer_communication_suppressions_reason_code_is_customer_stop",
        ),
        sa.CheckConstraint(
            "channel = 'RELAYX_WEB_CHAT'",
            name="ck_customer_communication_suppressions_channel_is_relayx_web_chat",
        ),
    )
    op.create_index(
        "ix_customer_suppression_tenant_created",
        "customer_communication_suppressions",
        ["tenant_id", "created_at"],
    )
    _tenant_rls(
        "customer_communication_suppressions",
        "tenant_isolation_customer_communication_suppressions",
    )
    op.execute(
        """
        CREATE TRIGGER relayx_append_only_guard
        BEFORE UPDATE OR DELETE ON customer_communication_suppressions
        FOR EACH ROW EXECUTE FUNCTION relayx_reject_append_only_mutation()
        """
    )

    op.create_table(
        "customer_message_idempotency",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("customer_reference_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("operation_namespace", sa.String(length=80), nullable=False),
        sa.Column("key_digest", sa.LargeBinary(length=32), nullable=False),
        sa.Column("key_version", sa.Integer(), nullable=False),
        sa.Column("request_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="IN_PROGRESS", nullable=False),
        sa.Column("response_status_code", sa.Integer(), nullable=True),
        sa.Column("response_projection", postgresql.JSONB(none_as_null=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_message_idempotency")),
        sa.UniqueConstraint(
            "tenant_id",
            "customer_reference_id",
            "operation_namespace",
            "key_digest",
            name="uq_cmi_scope_key",
        ),
        sa.CheckConstraint(
            "length(trim(operation_namespace)) BETWEEN 1 AND 80",
            name="ck_customer_message_idempotency_namespace_valid",
        ),
        sa.CheckConstraint(
            "key_version > 0", name="ck_customer_message_idempotency_key_version_positive"
        ),
        sa.CheckConstraint(
            "octet_length(key_digest) = 32",
            name="ck_customer_message_idempotency_key_digest_sha256",
        ),
        sa.CheckConstraint(
            "octet_length(request_hash) = 32",
            name="ck_customer_message_idempotency_request_hash_sha256",
        ),
        sa.CheckConstraint(
            "status IN ('IN_PROGRESS', 'COMPLETED')",
            name="ck_customer_message_idempotency_status_valid",
        ),
        sa.CheckConstraint(
            "(status = 'COMPLETED' AND completed_at IS NOT NULL "
            "AND response_status_code = 202 AND response_projection IS NOT NULL "
            "AND jsonb_typeof(response_projection) = 'object') "
            "OR (status = 'IN_PROGRESS' AND completed_at IS NULL "
            "AND response_status_code IS NULL AND response_projection IS NULL)",
            name="ck_customer_message_idempotency_completion_fields_match_status",
        ),
        sa.CheckConstraint(
            "expires_at > created_at",
            name="ck_customer_message_idempotency_expiry_after_creation",
        ),
        sa.CheckConstraint(
            "expires_at <= created_at + INTERVAL '24 hours'",
            name="ck_customer_message_idempotency_expiry_within_24_hours",
        ),
    )
    op.create_index(
        "ix_cmi_tenant_expires",
        "customer_message_idempotency",
        ["tenant_id", "expires_at"],
    )
    _tenant_rls(
        "customer_message_idempotency",
        "tenant_isolation_customer_message_idempotency",
    )
    op.execute(
        """
        CREATE FUNCTION relayx_guard_customer_message_idempotency()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $relayx$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.expires_at > now() THEN
                    RAISE EXCEPTION 'customer message idempotency rows cannot be deleted before expiry'
                        USING ERRCODE = '55000';
                END IF;
                RETURN OLD;
            END IF;

            IF ROW(
                NEW.id, NEW.tenant_id, NEW.customer_reference_id, NEW.operation_namespace,
                NEW.key_digest, NEW.key_version, NEW.request_hash, NEW.created_at, NEW.expires_at
            ) IS DISTINCT FROM ROW(
                OLD.id, OLD.tenant_id, OLD.customer_reference_id, OLD.operation_namespace,
                OLD.key_digest, OLD.key_version, OLD.request_hash, OLD.created_at, OLD.expires_at
            ) THEN
                RAISE EXCEPTION 'customer message idempotency identity is immutable'
                    USING ERRCODE = '55000';
            END IF;
            IF OLD.status <> 'IN_PROGRESS' OR NEW.status <> 'COMPLETED' THEN
                RAISE EXCEPTION 'customer message idempotency may only complete once'
                    USING ERRCODE = '55000';
            END IF;
            RETURN NEW;
        END;
        $relayx$;

        CREATE TRIGGER relayx_customer_message_idempotency_guard
        BEFORE UPDATE OR DELETE ON customer_message_idempotency
        FOR EACH ROW EXECUTE FUNCTION relayx_guard_customer_message_idempotency();

        REVOKE DELETE ON customer_message_idempotency FROM relayx_app;
        REVOKE UPDATE, DELETE ON customer_communication_suppressions FROM relayx_app;
        GRANT SELECT, INSERT, UPDATE ON customer_message_idempotency TO relayx_app;
        GRANT SELECT, INSERT ON customer_communication_suppressions TO relayx_app;
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS relayx_message_display_lifecycle_guard ON messages")
    op.execute("DROP FUNCTION IF EXISTS relayx_guard_message_display_lifecycle()")
    op.drop_constraint("ck_messages_display_timestamps_valid", "messages", type_="check")
    op.drop_constraint("ck_messages_display_state_valid", "messages", type_="check")
    op.drop_column("messages", "displayed_at")
    op.drop_column("messages", "available_at")
    op.drop_column("messages", "display_state")
    op.execute(
        "DROP TRIGGER IF EXISTS relayx_customer_session_deadlines_guard ON customer_sessions"
    )
    op.execute("DROP FUNCTION IF EXISTS relayx_guard_customer_session_deadlines()")
    op.execute(
        "DROP TRIGGER IF EXISTS relayx_customer_message_idempotency_guard ON customer_message_idempotency"
    )
    op.execute("DROP FUNCTION IF EXISTS relayx_guard_customer_message_idempotency()")
    op.drop_table("customer_message_idempotency")
    op.execute(
        "DROP TRIGGER IF EXISTS relayx_append_only_guard ON customer_communication_suppressions"
    )
    op.drop_table("customer_communication_suppressions")
    op.drop_index("ix_customer_sessions_tenant_idle_expires", table_name="customer_sessions")
    op.drop_constraint(
        "ck_customer_sessions_csrf_versions_positive",
        "customer_sessions",
        type_="check",
    )
    op.drop_constraint(
        "ck_customer_sessions_idle_not_after_absolute",
        "customer_sessions",
        type_="check",
    )
    op.drop_constraint(
        "ck_customer_sessions_absolute_expiry_after_creation",
        "customer_sessions",
        type_="check",
    )
    op.drop_constraint(
        "ck_customer_sessions_idle_expiry_after_creation",
        "customer_sessions",
        type_="check",
    )
    op.drop_column("customer_sessions", "csrf_key_version")
    op.drop_column("customer_sessions", "csrf_version")
    op.drop_column("customer_sessions", "absolute_expires_at")
    op.drop_column("customer_sessions", "idle_expires_at")
