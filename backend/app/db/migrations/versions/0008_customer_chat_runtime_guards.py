"""Scoped digest bootstrap and strict customer-message lifecycle invariants.

Revision ID: 0008_customer_chat_runtime_guards
Revises: 0007_customer_chat_persistence
"""

import sqlalchemy as sa
from alembic import op

revision = "0008_customer_chat_guards"
down_revision = "0007_customer_chat_persistence"
branch_labels = None
depends_on = None


def _transfer_to_maintenance(functions: tuple[tuple[str, str], ...]) -> None:
    """Transfer only fixed-search-path SECURITY DEFINER helpers to the non-login role."""
    op.execute("GRANT CREATE ON SCHEMA public TO relayx_maintenance")
    op.execute("GRANT relayx_maintenance TO CURRENT_USER")
    for name, signature in functions:
        # Revoke PUBLIC while the migration role still owns the function.
        op.execute(f"REVOKE ALL ON FUNCTION public.{name}{signature} FROM PUBLIC")
        if name == "relayx_customer_token_lookup":
            # Grant the one narrowly-scoped runtime call before ownership transfer.
            op.execute(
                "GRANT EXECUTE ON FUNCTION public.relayx_customer_token_lookup(text, bytea) "
                "TO relayx_app"
            )
        op.execute(f"ALTER FUNCTION public.{name}{signature} OWNER TO relayx_maintenance")
    op.execute("REVOKE relayx_maintenance FROM CURRENT_USER")
    op.execute("REVOKE CREATE ON SCHEMA public FROM relayx_maintenance")


def upgrade() -> None:
    # 0007 has already shipped. Correct names forward so PostgreSQL and the
    # SQLAlchemy naming convention describe the same metadata constraints.
    # 0007 used an unwrapped explicit name with the metadata naming
    # convention, so Alembic may have materialized the double-prefixed names.
    # Accept either historical spelling, but converge on Base.metadata names.
    op.execute(
        """
        DO $relayx$
        DECLARE
            source_name text;
            target_name text;
        BEGIN
            FOREACH source_name IN ARRAY ARRAY[
                'ck_messages_ck_messages_display_state_valid',
                'ck_messages_display_state_valid'
            ] LOOP
                target_name := 'ck_messages_message_display_state_valid';
                IF EXISTS (
                    SELECT 1 FROM pg_catalog.pg_constraint
                    WHERE conrelid = 'public.messages'::regclass
                      AND conname = target_name
                ) THEN
                    EXIT;
                ELSIF EXISTS (
                    SELECT 1 FROM pg_catalog.pg_constraint
                    WHERE conrelid = 'public.messages'::regclass
                      AND conname = source_name
                ) THEN
                    EXECUTE format(
                        'ALTER TABLE public.messages RENAME CONSTRAINT %I TO %I',
                        source_name,
                        target_name
                    );
                    EXIT;
                END IF;
            END LOOP;

            IF NOT EXISTS (
                SELECT 1 FROM pg_catalog.pg_constraint
                WHERE conrelid = 'public.messages'::regclass
                  AND conname = 'ck_messages_message_display_state_valid'
            ) THEN
                RAISE EXCEPTION 'message display-state check constraint not found';
            END IF;

            FOREACH source_name IN ARRAY ARRAY[
                'ck_messages_ck_messages_display_timestamps_valid',
                'ck_messages_display_timestamps_valid'
            ] LOOP
                target_name := 'ck_messages_message_display_timestamps_valid';
                IF EXISTS (
                    SELECT 1 FROM pg_catalog.pg_constraint
                    WHERE conrelid = 'public.messages'::regclass
                      AND conname = target_name
                ) THEN
                    EXIT;
                ELSIF EXISTS (
                    SELECT 1 FROM pg_catalog.pg_constraint
                    WHERE conrelid = 'public.messages'::regclass
                      AND conname = source_name
                ) THEN
                    EXECUTE format(
                        'ALTER TABLE public.messages RENAME CONSTRAINT %I TO %I',
                        source_name,
                        target_name
                    );
                    EXIT;
                END IF;
            END LOOP;

            IF NOT EXISTS (
                SELECT 1 FROM pg_catalog.pg_constraint
                WHERE conrelid = 'public.messages'::regclass
                  AND conname = 'ck_messages_message_display_timestamps_valid'
            ) THEN
                RAISE EXCEPTION 'message display-timestamps check constraint not found';
            END IF;
        END
        $relayx$;
        """
    )

    # The trigger now protects the *first* timestamp assignment, not just
    # subsequent changes. AVAILABLE is only the QUEUED -> AVAILABLE claim
    # transition; DISPLAYED only follows AVAILABLE with a persisted ACK time.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.relayx_guard_message_display_lifecycle()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $relayx$
        BEGIN
            IF OLD.display_state IS DISTINCT FROM NEW.display_state THEN
                IF OLD.display_state = 'QUEUED'
                   AND NEW.display_state NOT IN ('AVAILABLE','SUPPRESSED','UNKNOWN_OUTCOME','FAILED') THEN
                    RAISE EXCEPTION 'invalid message display transition from QUEUED'
                        USING ERRCODE = '23514';
                ELSIF OLD.display_state = 'AVAILABLE'
                   AND NEW.display_state NOT IN ('DISPLAYED','UNKNOWN_OUTCOME','FAILED') THEN
                    RAISE EXCEPTION 'invalid message display transition from AVAILABLE'
                        USING ERRCODE = '23514';
                ELSIF OLD.display_state NOT IN ('QUEUED','AVAILABLE') THEN
                    RAISE EXCEPTION 'message display state is terminal or not applicable'
                        USING ERRCODE = '23514';
                END IF;
            END IF;

            IF OLD.available_at IS NULL AND NEW.available_at IS NOT NULL
               AND NOT (OLD.display_state = 'QUEUED' AND NEW.display_state = 'AVAILABLE') THEN
                RAISE EXCEPTION 'available_at may only be assigned during QUEUED to AVAILABLE'
                    USING ERRCODE = '23514';
            END IF;
            IF OLD.available_at IS NOT NULL AND NEW.available_at IS DISTINCT FROM OLD.available_at THEN
                RAISE EXCEPTION 'message available_at is immutable once recorded'
                    USING ERRCODE = '55000';
            END IF;

            IF OLD.displayed_at IS NULL AND NEW.displayed_at IS NOT NULL
               AND NOT (OLD.display_state = 'AVAILABLE' AND NEW.display_state = 'DISPLAYED') THEN
                RAISE EXCEPTION 'displayed_at may only be assigned during authenticated AVAILABLE to DISPLAYED acknowledgement'
                    USING ERRCODE = '23514';
            END IF;
            IF OLD.displayed_at IS NOT NULL AND NEW.displayed_at IS DISTINCT FROM OLD.displayed_at THEN
                RAISE EXCEPTION 'message displayed_at is immutable once recorded'
                    USING ERRCODE = '55000';
            END IF;
            IF NEW.display_state = 'DISPLAYED'
               AND (OLD.display_state <> 'AVAILABLE' OR NEW.displayed_at IS NULL) THEN
                RAISE EXCEPTION 'DISPLAYED requires an AVAILABLE message and persisted render acknowledgement'
                    USING ERRCODE = '23514';
            END IF;

            RETURN NEW;
        END;
        $relayx$;
        """
    )

    # Raw bearer material is never copied here. This isolated, non-RLS index
    # stores only (kind, SHA-256 digest, tenant UUID, row UUID, deadline).
    # It is not directly readable/writable by relayx_app; that role receives
    # EXECUTE on one fixed-purpose SECURITY DEFINER lookup function only.
    op.create_table(
        "customer_token_bootstrap_index",
        sa.Column("token_kind", sa.String(length=16), nullable=False),
        sa.Column("token_digest", sa.LargeBinary(length=32), nullable=False),
        sa.Column("tenant_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("entity_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "token_kind", "token_digest", name="pk_customer_token_bootstrap_index"
        ),
        sa.CheckConstraint(
            "token_kind IN ('GRANT','SESSION')",
            name="ck_customer_token_bootstrap_index_kind_valid",
        ),
        sa.CheckConstraint(
            "octet_length(token_digest) = 32",
            name="ck_customer_token_bootstrap_index_digest_sha256",
        ),
        sa.CheckConstraint(
            "expires_at > TIMESTAMPTZ '1970-01-01 00:00:00+00'",
            name="ck_customer_token_bootstrap_index_expiry_valid",
        ),
    )
    op.create_index(
        "ix_customer_token_bootstrap_index_expiry",
        "customer_token_bootstrap_index",
        ["expires_at"],
    )
    op.execute(
        """
        DO $relayx$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_catalog.pg_roles
                WHERE rolname = 'relayx_maintenance'
                  AND rolcanlogin = false
                  AND rolsuper = false
                  AND rolbypassrls = false
            ) THEN
                RAISE EXCEPTION 'safe relayx_maintenance role is required';
            END IF;
        END
        $relayx$
        """
    )
    op.execute(
        """
        REVOKE ALL ON TABLE public.customer_token_bootstrap_index FROM PUBLIC;
        REVOKE ALL ON TABLE public.customer_token_bootstrap_index FROM relayx_app;
        GRANT SELECT, INSERT, UPDATE, DELETE
            ON TABLE public.customer_token_bootstrap_index TO relayx_maintenance;
        """
    )

    op.execute(
        """
        CREATE FUNCTION public.relayx_sync_customer_grant_bootstrap_index()
        RETURNS trigger
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $relayx$
        BEGIN
            IF TG_OP IN ('UPDATE','DELETE') THEN
                DELETE FROM public.customer_token_bootstrap_index
                WHERE token_kind = 'GRANT' AND entity_id = OLD.id;
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            IF NEW.status = 'ACTIVE' AND NEW.expires_at > pg_catalog.clock_timestamp() THEN
                INSERT INTO public.customer_token_bootstrap_index
                    (token_kind, token_digest, tenant_id, entity_id, expires_at)
                VALUES ('GRANT', NEW.token_digest, NEW.tenant_id, NEW.id, NEW.expires_at)
                ON CONFLICT (token_kind, token_digest) DO UPDATE
                SET tenant_id = EXCLUDED.tenant_id,
                    entity_id = EXCLUDED.entity_id,
                    expires_at = EXCLUDED.expires_at;
            END IF;
            RETURN NEW;
        END
        $relayx$;

        CREATE FUNCTION public.relayx_sync_customer_session_bootstrap_index()
        RETURNS trigger
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $relayx$
        BEGIN
            IF TG_OP IN ('UPDATE','DELETE') THEN
                DELETE FROM public.customer_token_bootstrap_index
                WHERE token_kind = 'SESSION' AND entity_id = OLD.id;
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            IF NEW.status = 'ACTIVE' AND NEW.expires_at > pg_catalog.clock_timestamp() THEN
                INSERT INTO public.customer_token_bootstrap_index
                    (token_kind, token_digest, tenant_id, entity_id, expires_at)
                VALUES ('SESSION', NEW.session_digest, NEW.tenant_id, NEW.id, NEW.expires_at)
                ON CONFLICT (token_kind, token_digest) DO UPDATE
                SET tenant_id = EXCLUDED.tenant_id,
                    entity_id = EXCLUDED.entity_id,
                    expires_at = EXCLUDED.expires_at;
            END IF;
            RETURN NEW;
        END
        $relayx$;

        CREATE TRIGGER relayx_customer_grant_bootstrap_index
        AFTER INSERT OR UPDATE OR DELETE ON public.customer_access_grants
        FOR EACH ROW EXECUTE FUNCTION public.relayx_sync_customer_grant_bootstrap_index();

        CREATE TRIGGER relayx_customer_session_bootstrap_index
        AFTER INSERT OR UPDATE OR DELETE ON public.customer_sessions
        FOR EACH ROW EXECUTE FUNCTION public.relayx_sync_customer_session_bootstrap_index();
        """
    )
    op.execute(
        """
        CREATE FUNCTION public.relayx_customer_token_lookup(
            p_token_kind text,
            p_token_digest bytea
        )
        RETURNS TABLE (tenant_id uuid, entity_id uuid)
        LANGUAGE sql
        SECURITY DEFINER
        VOLATILE
        SET search_path = pg_catalog, public
        AS $relayx$
            SELECT idx.tenant_id, idx.entity_id
            FROM public.customer_token_bootstrap_index AS idx
            WHERE p_token_kind IN ('GRANT','SESSION')
              AND idx.token_kind = p_token_kind
              AND idx.token_digest = p_token_digest
              AND octet_length(p_token_digest) = 32
              AND idx.expires_at > pg_catalog.clock_timestamp()
            LIMIT 1
        $relayx$;

        CREATE FUNCTION public.relayx_purge_customer_token_bootstrap_index(
            p_batch_size integer DEFAULT 500
        )
        RETURNS integer
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $relayx$
        DECLARE
            deleted_count integer;
        BEGIN
            IF p_batch_size IS NULL OR p_batch_size < 1 OR p_batch_size > 5000 THEN
                RAISE EXCEPTION 'batch size must be between 1 and 5000';
            END IF;
            WITH expired AS (
                SELECT token_kind, token_digest
                FROM public.customer_token_bootstrap_index
                WHERE expires_at <= pg_catalog.clock_timestamp()
                ORDER BY expires_at, token_kind, token_digest
                FOR UPDATE SKIP LOCKED
                LIMIT p_batch_size
            )
            DELETE FROM public.customer_token_bootstrap_index AS idx
            USING expired
            WHERE idx.token_kind = expired.token_kind
              AND idx.token_digest = expired.token_digest;
            GET DIAGNOSTICS deleted_count = ROW_COUNT;
            RETURN deleted_count;
        END
        $relayx$;
        """
    )

    functions = (
        ("relayx_sync_customer_grant_bootstrap_index", "()"),
        ("relayx_sync_customer_session_bootstrap_index", "()"),
        ("relayx_customer_token_lookup", "(text, bytea)"),
        ("relayx_purge_customer_token_bootstrap_index", "(integer)"),
    )
    _transfer_to_maintenance(functions)


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS relayx_customer_session_bootstrap_index ON public.customer_sessions"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS relayx_customer_grant_bootstrap_index "
        "ON public.customer_access_grants"
    )
    op.execute(
        "DROP FUNCTION IF EXISTS public.relayx_purge_customer_token_bootstrap_index(integer)"
    )
    op.execute("DROP FUNCTION IF EXISTS public.relayx_customer_token_lookup(text, bytea)")
    op.execute("DROP FUNCTION IF EXISTS public.relayx_sync_customer_session_bootstrap_index()")
    op.execute("DROP FUNCTION IF EXISTS public.relayx_sync_customer_grant_bootstrap_index()")
    op.drop_index(
        "ix_customer_token_bootstrap_index_expiry",
        table_name="customer_token_bootstrap_index",
    )
    op.drop_table("customer_token_bootstrap_index")
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.relayx_guard_message_display_lifecycle()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $relayx$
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
        """
    )
    op.execute(
        "ALTER TABLE public.messages RENAME CONSTRAINT "
        "ck_messages_message_display_state_valid TO ck_messages_display_state_valid"
    )
    op.execute(
        "ALTER TABLE public.messages RENAME CONSTRAINT "
        "ck_messages_message_display_timestamps_valid TO ck_messages_display_timestamps_valid"
    )
