"""Enforce immutable customer-session absolute lifetime.

Revision ID: 0011_customer_session_absolute_deadline
Revises: 0010_customer_message_render_ack_guard
"""

import sqlalchemy as sa
from alembic import op

revision = "0011_customer_session_absolute_deadline"
down_revision = "0010_customer_message_render_ack_guard"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Normalize historical double-prefixed CHECK names created by 0005/0007
    # under the metadata naming convention. These migrations are already
    # deployed in shared environments, so only rename forward.
    op.execute(
        """
        DO $relayx$
        DECLARE
            item record;
        BEGIN
            FOR item IN
                SELECT * FROM (VALUES
                    ('ck_customer_sessions_ck_customer_sessions_digest_sha256', 'ck_customer_sessions_digest_sha256'),
                    ('ck_customer_sessions_ck_customer_sessions_status_valid', 'ck_customer_sessions_status_valid'),
                    ('ck_customer_sessions_ck_customer_sessions_expiry_after_creation', 'ck_customer_sessions_expiry_after_creation'),
                    ('ck_customer_sessions_ck_customer_sessions_idle_expiry_after_creation', 'ck_customer_sessions_idle_expiry_after_creation'),
                    ('ck_customer_sessions_ck_customer_sessions_absolute_expiry_after_creation', 'ck_customer_sessions_absolute_expiry_after_creation'),
                    ('ck_customer_sessions_ck_customer_sessions_idle_not_after_absolute', 'ck_customer_sessions_idle_not_after_absolute'),
                    ('ck_customer_sessions_ck_customer_sessions_csrf_versions_positive', 'ck_customer_sessions_csrf_versions_positive'),
                    ('ck_customer_sessions_ck_customer_sessions_effective_expiry_matches_deadlines', 'ck_customer_sessions_effective_expiry_matches_deadlines')
                ) AS names(source_name, target_name)
            LOOP
                IF EXISTS (
                    SELECT 1 FROM pg_catalog.pg_constraint
                    WHERE conrelid = 'public.customer_sessions'::regclass
                      AND conname = item.target_name
                ) THEN
                    CONTINUE;
                ELSIF EXISTS (
                    SELECT 1 FROM pg_catalog.pg_constraint
                    WHERE conrelid = 'public.customer_sessions'::regclass
                      AND conname = item.source_name
                ) THEN
                    EXECUTE format(
                        'ALTER TABLE public.customer_sessions RENAME CONSTRAINT %I TO %I',
                        item.source_name,
                        item.target_name
                    );
                ELSE
                    RAISE EXCEPTION 'customer session check constraint not found: %', item.target_name;
                END IF;
            END LOOP;
        END
        $relayx$;
        """
    )
    op.create_check_constraint(
        op.f("ck_customer_sessions_absolute_expiry_within_policy"),
        "customer_sessions",
        "absolute_expires_at <= created_at + INTERVAL '8 hours'",
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.relayx_guard_customer_session_absolute_deadline()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $relayx$
        BEGIN
            IF NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'customer session created_at is immutable'
                    USING ERRCODE = '55000';
            END IF;
            IF NEW.absolute_expires_at IS DISTINCT FROM OLD.absolute_expires_at THEN
                RAISE EXCEPTION 'customer session absolute expiry is immutable'
                    USING ERRCODE = '55000';
            END IF;
            RETURN NEW;
        END;
        $relayx$;

        DROP TRIGGER IF EXISTS relayx_customer_session_absolute_deadline_guard
            ON public.customer_sessions;
        CREATE TRIGGER relayx_customer_session_absolute_deadline_guard
        BEFORE UPDATE ON public.customer_sessions
        FOR EACH ROW
        EXECUTE FUNCTION public.relayx_guard_customer_session_absolute_deadline();
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS relayx_customer_session_absolute_deadline_guard "
        "ON public.customer_sessions"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.relayx_guard_customer_session_absolute_deadline()"
    )
    op.drop_constraint(
        op.f("ck_customer_sessions_absolute_expiry_within_policy"),
        "customer_sessions",
        type_="check",
    )
