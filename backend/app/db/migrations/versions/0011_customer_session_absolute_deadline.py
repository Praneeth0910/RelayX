"""Enforce immutable customer-session absolute lifetime.

Revision ID: 0011_customer_session_absolute_deadline
Revises: 0010_customer_message_render_ack_guard
"""

from alembic import op

revision = "0011_session_abs_deadline"
down_revision = "0010_message_render_ack"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Normalize the already-deployed 0005/0007 checks by their column sets,
    # not their historical names. PostgreSQL truncates identifiers to 63 bytes,
    # and the old naming convention double-prefixed some explicit names.
    op.execute(
        """
        DO $relayx$
        DECLARE
            item record;
            source_name text;
        BEGIN
            FOR item IN
                SELECT * FROM (VALUES
                    ('ck_customer_sessions_digest_sha256', ARRAY['session_digest']::text[]),
                    ('ck_customer_sessions_status_valid', ARRAY['status']::text[]),
                    ('ck_customer_sessions_expiry_after_creation', ARRAY['created_at','expires_at']::text[]),
                    ('ck_customer_sessions_idle_expiry_after_creation', ARRAY['created_at','idle_expires_at']::text[]),
                    ('ck_customer_sessions_absolute_expiry_after_creation', ARRAY['absolute_expires_at','created_at']::text[]),
                    ('ck_customer_sessions_idle_not_after_absolute', ARRAY['absolute_expires_at','idle_expires_at']::text[]),
                    ('ck_customer_sessions_csrf_versions_positive', ARRAY['csrf_key_version','csrf_version']::text[]),
                    ('ck_customer_sessions_effective_expiry_matches_deadlines', ARRAY['absolute_expires_at','expires_at','idle_expires_at']::text[])
                ) AS expected(target_name, expected_columns)
            LOOP
                source_name := NULL;
                SELECT constraint_row.conname
                INTO source_name
                FROM pg_catalog.pg_constraint AS constraint_row
                WHERE constraint_row.conrelid = 'public.customer_sessions'::regclass
                  AND constraint_row.contype = 'c'
                  AND ARRAY(
                      SELECT attribute.attname::text
                      FROM unnest(constraint_row.conkey) AS key_column(attnum)
                      JOIN pg_catalog.pg_attribute AS attribute
                        ON attribute.attrelid = constraint_row.conrelid
                       AND attribute.attnum = key_column.attnum
                      ORDER BY attribute.attname
                  ) = item.expected_columns
                LIMIT 1;

                IF source_name IS NULL THEN
                    RAISE EXCEPTION 'customer session check constraint not found for columns %',
                        item.expected_columns;
                ELSIF source_name <> item.target_name THEN
                    EXECUTE format(
                        'ALTER TABLE public.customer_sessions RENAME CONSTRAINT %I TO %I',
                        source_name,
                        item.target_name
                    );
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
    op.execute("DROP FUNCTION IF EXISTS public.relayx_guard_customer_session_absolute_deadline()")
    op.drop_constraint(
        op.f("ck_customer_sessions_absolute_expiry_within_policy"),
        "customer_sessions",
        type_="check",
    )
