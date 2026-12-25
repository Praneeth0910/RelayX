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
