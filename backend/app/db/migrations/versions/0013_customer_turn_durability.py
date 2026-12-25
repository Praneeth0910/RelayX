"""Persist customer turn work, immutable outcomes and explicit proposals.

Revision ID: 0013_customer_turn_durability
Revises: 0012_customer_chat_privileges
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013_customer_turn_durability"
down_revision = "0012_customer_chat_privileges"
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
    # One source-message outcome is the authoritative result of processing.
    op.add_column(
        "conversation_outcomes",
        sa.Column("source_message_id", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.add_column(
        "conversation_outcomes",
        sa.Column(
            "redaction_replacements",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )
    op.add_column(
        "conversation_outcomes",
        sa.Column(
            "interpreter_used",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    op.add_column(
        "conversation_outcomes",
        sa.Column("prompt_version", sa.String(length=80), nullable=True),
    )
    op.create_unique_constraint(
        "uq_outcomes_tenant_id_id",
        "conversation_outcomes",
        ["tenant_id", "id"],
    )
    op.create_foreign_key(
        "fk_outcomes_tenant_source_message",
        "conversation_outcomes",
        "messages",
        ["tenant_id", "source_message_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_conversation_outcomes_redaction_replacements_nonnegative",
        "conversation_outcomes",
        "redaction_replacements >= 0",
    )
    op.create_index(
        "uq_outcomes_tenant_source_message",
        "conversation_outcomes",
        ["tenant_id", "source_message_id"],
        unique=True,
        postgresql_where=sa.text("source_message_id IS NOT NULL"),
    )
    op.execute(
        """
        CREATE TRIGGER relayx_conversation_outcomes_append_only
        BEFORE UPDATE OR DELETE ON conversation_outcomes
        FOR EACH ROW EXECUTE FUNCTION relayx_reject_append_only_mutation()
        """
    )
    op.execute(
        """
        REVOKE UPDATE, DELETE ON conversation_outcomes FROM PUBLIC, relayx_app;
        GRANT SELECT, INSERT ON conversation_outcomes TO relayx_app;
        """
    )

    op.create_table(
        "customer_proposals",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("customer_reference_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("conversation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("shipment_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_message_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("action_type", sa.String(length=40), nullable=False),
        sa.Column("payload_redacted", postgresql.JSONB(none_as_null=True), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="PENDING", nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_by", sa.String(length=80), nullable=True),
        sa.Column("confirmation_source", sa.String(length=80), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmation_key_version", sa.Integer(), nullable=True),
        sa.Column("confirmation_key_digest", sa.LargeBinary(length=32), nullable=True),
        sa.Column("confirmation_request_hash", sa.LargeBinary(length=32), nullable=True),
        sa.Column(
            "confirmation_key_expires_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column("action_id", sa.Uuid(as_uuid=True), nullable=True),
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
            ["tenant_id", "conversation_id", "shipment_id"],
            [
                "conversations.tenant_id",
                "conversations.id",
                "conversations.shipment_id",
            ],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "shipment_id", "customer_reference_id"],
            [
                "shipments.tenant_id",
                "shipments.id",
                "shipments.customer_reference_id",
            ],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "source_message_id"],
            ["messages.tenant_id", "messages.id"],
            name="fk_customer_turn_completions_source_message",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "action_id"],
            ["actions.tenant_id", "actions.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_proposals")),
        sa.UniqueConstraint("tenant_id", "id", name="uq_customer_proposals_tenant_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "source_message_id",
            name="uq_customer_proposals_tenant_source_message",
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "action_id",
            name="uq_customer_proposals_tenant_action",
        ),
        sa.CheckConstraint(
            "action_type = 'REATTEMPT'",
            name="ck_customer_proposals_action_type_reattempt",
        ),
        sa.CheckConstraint(
            "status IN ('PENDING','CONFIRMED','EXPIRED','CANCELLED','SUPERSEDED')",
            name="ck_customer_proposals_status_valid",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(payload_redacted) = 'object' "
            "AND payload_redacted ? 'date' AND payload_redacted ? 'slot' "
            "AND (payload_redacted - 'date' - 'slot') = '{}'::jsonb "
            "AND (payload_redacted->>'date') ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' "
            "AND (payload_redacted->>'slot') IN ('morning','afternoon','evening')",
            name="ck_customer_proposals_payload_allowlisted",
        ),
        sa.CheckConstraint(
            "expires_at > created_at",
            name="ck_customer_proposals_expiry_after_creation",
        ),
        sa.CheckConstraint(
            "(status = 'CONFIRMED' AND confirmed_by = 'CUSTOMER_EXPLICIT_CONFIRMATION' "
            "AND confirmation_source = 'CUSTOMER_WEB_CHAT_CONFIRM_BUTTON' "
            "AND confirmed_at IS NOT NULL AND action_id IS NOT NULL "
            "AND confirmation_key_version > 0 "
            "AND octet_length(confirmation_key_digest) = 32 "
            "AND octet_length(confirmation_request_hash) = 32 "
            "AND confirmation_key_expires_at = confirmed_at + INTERVAL '24 hours') "
            "OR (status <> 'CONFIRMED' AND confirmed_by IS NULL "
            "AND confirmation_source IS NULL AND confirmed_at IS NULL "
            "AND action_id IS NULL AND confirmation_key_version IS NULL "
            "AND confirmation_key_digest IS NULL AND confirmation_request_hash IS NULL "
            "AND confirmation_key_expires_at IS NULL)",
            name="ck_customer_proposals_confirmation_fields_match_status",
        ),
        sa.CheckConstraint(
            "(confirmation_key_digest IS NULL AND confirmation_key_version IS NULL "
            "AND confirmation_request_hash IS NULL AND confirmation_key_expires_at IS NULL) "
            "OR (confirmation_key_digest IS NOT NULL AND confirmation_key_version > 0 "
            "AND confirmation_request_hash IS NOT NULL AND confirmation_key_expires_at IS NOT NULL)",
            name="ck_customer_proposals_confirmation_idempotency_complete",
        ),
    )
    op.create_index(
        "uq_customer_proposals_one_pending_per_conversation",
        "customer_proposals",
        ["tenant_id", "conversation_id"],
        unique=True,
        postgresql_where=sa.text("status = 'PENDING'"),
    )
    op.create_index(
        "ix_customer_proposals_customer_status_expiry",
        "customer_proposals",
        ["tenant_id", "customer_reference_id", "status", "expires_at"],
    )
    _tenant_rls(
        "customer_proposals",
        "tenant_isolation_customer_proposals",
    )
    op.execute(
        """
        CREATE FUNCTION relayx_guard_customer_proposal_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $relayx$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'customer proposals cannot be deleted'
                    USING ERRCODE = '55000';
            END IF;

            IF ROW(
                NEW.id, NEW.tenant_id, NEW.customer_reference_id, NEW.conversation_id,
                NEW.shipment_id, NEW.source_message_id, NEW.action_type,
                NEW.payload_redacted, NEW.expires_at, NEW.created_at
            ) IS DISTINCT FROM ROW(
                OLD.id, OLD.tenant_id, OLD.customer_reference_id, OLD.conversation_id,
                OLD.shipment_id, OLD.source_message_id, OLD.action_type,
                OLD.payload_redacted, OLD.expires_at, OLD.created_at
            ) THEN
                RAISE EXCEPTION 'customer proposal identity and payload are immutable'
                    USING ERRCODE = '55000';
            END IF;

            IF OLD.status <> 'PENDING'
               OR NEW.status NOT IN ('CONFIRMED','EXPIRED','CANCELLED','SUPERSEDED')
               OR NEW.status = OLD.status THEN
                RAISE EXCEPTION 'customer proposal may transition from PENDING exactly once'
                    USING ERRCODE = '55000';
            END IF;

            IF NEW.status = 'CONFIRMED' THEN
                IF NEW.confirmed_by <> 'CUSTOMER_EXPLICIT_CONFIRMATION'
                   OR NEW.confirmation_source <> 'CUSTOMER_WEB_CHAT_CONFIRM_BUTTON'
                   OR NEW.confirmed_at IS NULL
                   OR NEW.action_id IS NULL
                   OR NEW.confirmation_key_version IS NULL
                   OR NEW.confirmation_key_digest IS NULL
                   OR NEW.confirmation_request_hash IS NULL
                   OR NEW.confirmation_key_expires_at IS DISTINCT FROM
                      NEW.confirmed_at + INTERVAL '24 hours' THEN
                    RAISE EXCEPTION 'customer proposal confirmation evidence is incomplete'
                        USING ERRCODE = '23514';
                END IF;
            ELSIF NEW.confirmed_by IS NOT NULL
               OR NEW.confirmation_source IS NOT NULL
               OR NEW.confirmed_at IS NOT NULL
               OR NEW.action_id IS NOT NULL
               OR NEW.confirmation_key_version IS NOT NULL
               OR NEW.confirmation_key_digest IS NOT NULL
               OR NEW.confirmation_request_hash IS NOT NULL
               OR NEW.confirmation_key_expires_at IS NOT NULL THEN
                RAISE EXCEPTION 'unconfirmed proposal cannot contain confirmation evidence'
                    USING ERRCODE = '23514';
            END IF;

            RETURN NEW;
        END;
        $relayx$;

        CREATE TRIGGER relayx_customer_proposal_transition_guard
        BEFORE UPDATE OR DELETE ON customer_proposals
        FOR EACH ROW EXECUTE FUNCTION relayx_guard_customer_proposal_mutation();

        REVOKE ALL PRIVILEGES ON TABLE customer_proposals FROM PUBLIC, relayx_app;
        GRANT SELECT, INSERT, UPDATE ON TABLE customer_proposals TO relayx_app;
        REVOKE DELETE ON TABLE customer_proposals FROM relayx_app;
        """
    )

    op.create_table(
        "customer_turn_completions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("tenant_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_message_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("conversation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("outbox_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("outcome_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("proposal_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("reply_message_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("decision_kind", sa.String(length=80), nullable=False),
        sa.Column("conversation_status", sa.String(length=40), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("result_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column(
            "completion_projection",
            postgresql.JSONB(none_as_null=True),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "source_message_id"],
            ["messages.tenant_id", "messages.id"],
            name="fk_customer_turn_completions_source_message",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "outbox_id"],
            ["outbox_events.tenant_id", "outbox_events.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "outcome_id"],
            ["conversation_outcomes.tenant_id", "conversation_outcomes.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "proposal_id"],
            ["customer_proposals.tenant_id", "customer_proposals.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "reply_message_id"],
            ["messages.tenant_id", "messages.id"],
            name="fk_customer_turn_completions_reply_message",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customer_turn_completions")),
        sa.UniqueConstraint(
            "tenant_id",
            "source_message_id",
            name="uq_customer_turn_completion_source",
        ),
        sa.CheckConstraint(
            "octet_length(result_hash) = 32",
            name="ck_customer_turn_completions_result_hash_sha256",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(completion_projection) = 'object'",
            name="ck_customer_turn_completions_projection_object",
        ),
        sa.CheckConstraint(
            "length(trim(decision_kind)) BETWEEN 1 AND 80",
            name="ck_customer_turn_completions_decision_kind_valid",
        ),
    )
    op.create_index(
        "ix_customer_turn_completions_tenant_completed",
        "customer_turn_completions",
        ["tenant_id", "completed_at"],
    )
    _tenant_rls(
        "customer_turn_completions",
        "tenant_isolation_customer_turn_completions",
    )
    op.execute(
        """
        CREATE TRIGGER relayx_customer_turn_completions_append_only
        BEFORE UPDATE OR DELETE ON customer_turn_completions
        FOR EACH ROW EXECUTE FUNCTION relayx_reject_append_only_mutation()
        """
    )
    op.execute(
        """
        REVOKE ALL PRIVILEGES ON TABLE customer_turn_completions FROM PUBLIC, relayx_app;
        GRANT SELECT, INSERT ON TABLE customer_turn_completions TO relayx_app;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TRIGGER IF EXISTS relayx_customer_turn_completions_append_only
            ON customer_turn_completions;
        DROP TRIGGER IF EXISTS relayx_customer_proposal_transition_guard
            ON customer_proposals;
        DROP FUNCTION IF EXISTS relayx_guard_customer_proposal_mutation();
        DROP TRIGGER IF EXISTS relayx_conversation_outcomes_append_only
            ON conversation_outcomes;
        """
    )
    op.drop_table("customer_turn_completions")
    op.drop_table("customer_proposals")
    op.drop_index(
        "uq_outcomes_tenant_source_message",
        table_name="conversation_outcomes",
    )
    op.drop_constraint(
        "ck_conversation_outcomes_redaction_replacements_nonnegative",
        "conversation_outcomes",
        type_="check",
    )
    op.drop_constraint(
        "fk_outcomes_tenant_source_message",
        "conversation_outcomes",
        type_="foreignkey",
    )
    op.drop_constraint(
        "uq_outcomes_tenant_id_id",
        "conversation_outcomes",
        type_="unique",
    )
    op.drop_column("conversation_outcomes", "prompt_version")
    op.drop_column("conversation_outcomes", "interpreter_used")
    op.drop_column("conversation_outcomes", "redaction_replacements")
    op.drop_column("conversation_outcomes", "source_message_id")
    # Do not re-grant UPDATE/DELETE on conversation_outcomes during downgrade:
    # these rows contain model-derived evidence and remain append-only.
