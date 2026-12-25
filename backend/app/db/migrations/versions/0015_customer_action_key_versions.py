"""Persist explicit HMAC and payload-encryption versions on customer Actions.

Revision ID: 0015_customer_action_keys
Revises: 0014_customer_msg_claim
"""

import sqlalchemy as sa
from alembic import op

revision = "0015_customer_action_keys"
down_revision = "0014_customer_msg_claim"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "actions",
        sa.Column("idempotency_key_version", sa.Integer(), nullable=True),
    )
    op.add_column(
        "actions",
        sa.Column("payload_key_version", sa.Integer(), nullable=True),
    )

    # The version embedded in already-issued customer Action idempotency keys
    # is authoritative. Do not guess encryption versions for legacy payloads:
    # their key reference remains available, and payload_key_version stays NULL.
    op.execute(
        """
        UPDATE public.actions
        SET idempotency_key_version =
            (regexp_match(
                idempotency_key,
                '^customer-(proposal|opt-out)' || chr(58) || 'v([1-9][0-9]*):'
            ))[2]::integer
        WHERE idempotency_key ~ (
            '^customer-(proposal|opt-out)' || chr(58) || 'v[1-9][0-9]*:'
        )
        """
    )

    op.create_check_constraint(
        "ck_actions_idempotency_key_version_positive",
        "actions",
        "idempotency_key_version IS NULL OR idempotency_key_version > 0",
    )
    op.create_check_constraint(
        "ck_actions_payload_key_version_positive",
        "actions",
        "payload_key_version IS NULL OR payload_key_version > 0",
    )

    op.execute(
        """
        CREATE FUNCTION relayx_guard_customer_action_key_versions()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            version_match text[];
            expected_hmac_version integer;
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                IF ROW(NEW.idempotency_key_version, NEW.payload_key_version)
                   IS DISTINCT FROM
                   ROW(OLD.idempotency_key_version, OLD.payload_key_version) THEN
                    RAISE EXCEPTION 'customer Action key versions are immutable'
                        USING ERRCODE = '55000';
                END IF;
                RETURN NEW;
            END IF;

            IF NEW.idempotency_key LIKE 'customer-proposal' || chr(58) || 'v%'
               OR NEW.idempotency_key LIKE 'customer-opt-out' || chr(58) || 'v%' THEN
                version_match := regexp_match(
                    NEW.idempotency_key,
                    '^customer-(proposal|opt-out)' || chr(58) || 'v([1-9][0-9]*):'
                );
                IF version_match IS NULL THEN
                    RAISE EXCEPTION 'customer Action idempotency key version is invalid'
                        USING ERRCODE = '23514';
                END IF;
                expected_hmac_version := version_match[2]::integer;
                IF NEW.idempotency_key_version IS DISTINCT FROM expected_hmac_version
                   OR NEW.payload_key_version IS NULL
                   OR NEW.payload_key_version < 1
                   OR NEW.payload_key_ref IS NULL
                   OR length(btrim(NEW.payload_key_ref)) = 0 THEN
                    RAISE EXCEPTION 'customer Action HMAC and payload key versions are required'
                        USING ERRCODE = '23514';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER relayx_customer_action_key_versions_guard
        BEFORE INSERT OR UPDATE OF idempotency_key_version, payload_key_version
        ON actions
        FOR EACH ROW
        EXECUTE FUNCTION relayx_guard_customer_action_key_versions()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS relayx_customer_action_key_versions_guard ON actions")
    op.execute("DROP FUNCTION IF EXISTS relayx_guard_customer_action_key_versions()")
    op.drop_constraint(
        "ck_actions_payload_key_version_positive",
        "actions",
        type_="check",
    )
    op.drop_constraint(
        "ck_actions_idempotency_key_version_positive",
        "actions",
        type_="check",
    )
    op.drop_column("actions", "payload_key_version")
    op.drop_column("actions", "idempotency_key_version")
