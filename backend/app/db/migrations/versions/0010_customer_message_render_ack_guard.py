"""Require persisted render ACK evidence for message DISPLAYED lifecycle.

Revision ID: 0010_customer_message_render_ack_guard
Revises: 0009_customer_render_ack_idempotency
"""

from alembic import op

revision = "0010_customer_message_render_ack_guard"
down_revision = "0009_customer_render_ack_idempotency"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.relayx_guard_message_display_lifecycle()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = pg_catalog, public
        AS $relayx$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.available_at IS NOT NULL OR NEW.displayed_at IS NOT NULL
                   OR NEW.display_state IN ('AVAILABLE','DISPLAYED') THEN
                    RAISE EXCEPTION 'available/displayed timestamps require persisted lifecycle transitions'
                        USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;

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

            IF OLD.displayed_at IS NULL AND NEW.displayed_at IS NOT NULL THEN
                IF NOT (OLD.display_state = 'AVAILABLE' AND NEW.display_state = 'DISPLAYED') THEN
                    RAISE EXCEPTION 'displayed_at may only be assigned during AVAILABLE to DISPLAYED acknowledgement'
                        USING ERRCODE = '23514';
                END IF;
                IF NOT EXISTS (
                    SELECT 1
                    FROM public.customer_render_ack_idempotency AS ack
                    WHERE ack.tenant_id = NEW.tenant_id
                      AND ack.message_id = NEW.id
                      AND ack.status = 'COMPLETED'
                      AND ack.response_status_code = 200
                      AND ack.response_projection ->> 'status' = 'DISPLAYED'
                      AND ack.response_projection ->> 'displayed_at' IS NOT NULL
                ) THEN
                    RAISE EXCEPTION 'DISPLAYED requires a persisted authenticated render acknowledgement'
                        USING ERRCODE = '23514';
                END IF;
            END IF;
            IF OLD.displayed_at IS NOT NULL AND NEW.displayed_at IS DISTINCT FROM OLD.displayed_at THEN
                RAISE EXCEPTION 'message displayed_at is immutable once recorded'
                    USING ERRCODE = '55000';
            END IF;
            IF NEW.display_state = 'DISPLAYED'
               AND (OLD.display_state <> 'AVAILABLE' OR NEW.displayed_at IS NULL) THEN
                RAISE EXCEPTION 'DISPLAYED requires an AVAILABLE message and server timestamp'
                    USING ERRCODE = '23514';
            END IF;

            RETURN NEW;
        END;
        $relayx$;

        DROP TRIGGER IF EXISTS relayx_message_display_lifecycle_guard ON public.messages;
        CREATE TRIGGER relayx_message_display_lifecycle_guard
        BEFORE INSERT OR UPDATE ON public.messages
        FOR EACH ROW EXECUTE FUNCTION public.relayx_guard_message_display_lifecycle();
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS relayx_message_display_lifecycle_guard ON public.messages"
    )
    op.execute(
        """
        CREATE TRIGGER relayx_message_display_lifecycle_guard
        BEFORE UPDATE ON public.messages
        FOR EACH ROW EXECUTE FUNCTION public.relayx_guard_message_display_lifecycle()
        """
    )
