"""Phase 1 PostgreSQL schema baseline with tenant RLS and append-only guards.

Revision ID: 0001_phase1
Revises:
Create Date: 2026-12-24

This is the initial immutable baseline for the Phase 1 branch.
"""

from alembic import op

from app.db import models as _models  # noqa: F401
from app.db.base import Base

revision = "0001_phase1"
down_revision = None
branch_labels = None
depends_on = None

TENANT_TABLES = (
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
)

APPEND_ONLY_TABLES = (
    "action_attempts",
    "action_attempt_events",
    "action_dispatch_permits",
    "shipment_timeline_events",
    "consent_records",
    "audit_events",
)


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)

    op.execute("ALTER TABLE tenants ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenants FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY relayx_tenant_isolation ON tenants
        USING (id = NULLIF(current_setting('relayx.tenant_id', true), '')::uuid)
        WITH CHECK (id = NULLIF(current_setting('relayx.tenant_id', true), '')::uuid)
        """
    )

    for table_name in TENANT_TABLES:
        op.execute(f'ALTER TABLE "{table_name}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table_name}" FORCE ROW LEVEL SECURITY')
        op.execute(
            f"""
            CREATE POLICY relayx_tenant_isolation ON "{table_name}"
            USING (tenant_id = NULLIF(current_setting('relayx.tenant_id', true), '')::uuid)
            WITH CHECK (tenant_id = NULLIF(current_setting('relayx.tenant_id', true), '')::uuid)
            """
        )

    op.execute(
        """
        CREATE FUNCTION relayx_reject_append_only_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'table % is append-only; % is not permitted',
                TG_TABLE_NAME, TG_OP
                USING ERRCODE = '55000';
        END;
        $$
        """
    )
    for table_name in APPEND_ONLY_TABLES:
        op.execute(
            f"""
            CREATE TRIGGER relayx_append_only_guard
            BEFORE UPDATE OR DELETE ON "{table_name}"
            FOR EACH ROW EXECUTE FUNCTION relayx_reject_append_only_mutation()
            """
        )

    op.execute(
        """
        CREATE FUNCTION relayx_guard_action_identity()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF ROW(
                NEW.tenant_id, NEW.shipment_id, NEW.conversation_id, NEW.action_type,
                NEW.idempotency_key, NEW.payload_hash, NEW.payload_ciphertext,
                NEW.payload_key_ref, NEW.authorization_evidence_redacted,
                NEW.authorized_by, NEW.authorized_at, NEW.policy_version
            ) IS DISTINCT FROM ROW(
                OLD.tenant_id, OLD.shipment_id, OLD.conversation_id, OLD.action_type,
                OLD.idempotency_key, OLD.payload_hash, OLD.payload_ciphertext,
                OLD.payload_key_ref, OLD.authorization_evidence_redacted,
                OLD.authorized_by, OLD.authorized_at, OLD.policy_version
            ) THEN
                RAISE EXCEPTION 'immutable action identity/payload fields cannot be changed'
                    USING ERRCODE = '55000';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER relayx_action_identity_guard
        BEFORE UPDATE ON actions
        FOR EACH ROW EXECUTE FUNCTION relayx_guard_action_identity()
        """
    )

    op.execute("GRANT USAGE ON SCHEMA public TO relayx_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO relayx_app")
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO relayx_app")
    op.execute(
        """
        DO $relayx$
        DECLARE
            migration_owner name := current_user;
        BEGIN
            EXECUTE format(
                'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public '
                'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO relayx_app',
                migration_owner
            );
            EXECUTE format(
                'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public '
                'GRANT USAGE, SELECT ON SEQUENCES TO relayx_app',
                migration_owner
            );
        END;
        $relayx$
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    for table_name in APPEND_ONLY_TABLES:
        op.execute(f'DROP TRIGGER IF EXISTS relayx_append_only_guard ON "{table_name}"')
    op.execute("DROP TRIGGER IF EXISTS relayx_action_identity_guard ON actions")
    op.execute("DROP FUNCTION IF EXISTS relayx_guard_action_identity()")
    op.execute("DROP FUNCTION IF EXISTS relayx_reject_append_only_mutation()")
    Base.metadata.drop_all(bind=bind)
