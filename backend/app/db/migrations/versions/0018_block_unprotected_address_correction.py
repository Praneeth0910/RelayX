"""Block new clear-text ADDRESS_CORRECTION proposal persistence.

Revision ID: 0018_addr_payload_block
Revises: 0017_prop_addr_corr

The current proposal JSONB is not an approved encrypted address envelope.
This trigger blocks new address-correction rows and every update to an existing
address-correction row except a status-only transition. This preserves STOP/expiry
state changes without permitting payload, ownership, linkage or retention edits. It does not
claim to erase or remediate data already stored by the older migration.
"""

from alembic import op

revision = "0018_addr_payload_block"
down_revision = "0017_prop_addr_corr"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION relayx_reject_unprotected_address_proposal()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $relayx$
        BEGIN
            IF TG_OP = 'INSERT' AND NEW.action_type = 'ADDRESS_CORRECTION' THEN
                RAISE EXCEPTION
                    'ADDRESS_CORRECTION proposal persistence is disabled pending protected storage and retention approval'
                    USING ERRCODE = '55000';
            END IF;

            IF TG_OP = 'UPDATE'
               AND (
                   NEW.action_type = 'ADDRESS_CORRECTION'
                   OR OLD.action_type = 'ADDRESS_CORRECTION'
               )
               AND (to_jsonb(NEW) - 'status') IS DISTINCT FROM
                   (to_jsonb(OLD) - 'status') THEN
                RAISE EXCEPTION
                    'ADDRESS_CORRECTION proposal contents are immutable while protected storage is unavailable'
                    USING ERRCODE = '55000';
            END IF;

            RETURN NEW;
        END;
        $relayx$;

        CREATE TRIGGER relayx_customer_proposal_address_payload_guard
        BEFORE INSERT OR UPDATE ON customer_proposals
        FOR EACH ROW
        EXECUTE FUNCTION relayx_reject_unprotected_address_proposal();
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TRIGGER IF EXISTS relayx_customer_proposal_address_payload_guard
            ON customer_proposals;
        DROP FUNCTION IF EXISTS relayx_reject_unprotected_address_proposal();
        """
    )
