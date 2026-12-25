"""Persist the original request ID for idempotent proposal confirmation replay.

Revision ID: 0016_customer_proposal_request_id
Revises: 0015_customer_action_keys
"""

import sqlalchemy as sa
from alembic import op

revision = "0016_customer_proposal_request_id"
down_revision = "0015_customer_action_keys"
branch_labels = None
depends_on = None


_OLD_STATUS_CONSTRAINT = (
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
    "AND confirmation_key_expires_at IS NULL)"
)

_NEW_STATUS_CONSTRAINT = (
    "(status = 'CONFIRMED' AND confirmed_by = 'CUSTOMER_EXPLICIT_CONFIRMATION' "
    "AND confirmation_source = 'CUSTOMER_WEB_CHAT_CONFIRM_BUTTON' "
    "AND confirmed_at IS NOT NULL AND action_id IS NOT NULL "
    "AND confirmation_key_version > 0 "
    "AND octet_length(confirmation_key_digest) = 32 "
    "AND octet_length(confirmation_request_hash) = 32 "
    "AND confirmation_request_id IS NOT NULL "
    "AND length(btrim(confirmation_request_id)) BETWEEN 1 AND 160 "
    "AND confirmation_key_expires_at = confirmed_at + INTERVAL '24 hours') "
    "OR (status <> 'CONFIRMED' AND confirmed_by IS NULL "
    "AND confirmation_source IS NULL AND confirmed_at IS NULL "
    "AND action_id IS NULL AND confirmation_key_version IS NULL "
    "AND confirmation_key_digest IS NULL AND confirmation_request_hash IS NULL "
    "AND confirmation_key_expires_at IS NULL AND confirmation_request_id IS NULL)"
)

_OLD_IDEMPOTENCY_CONSTRAINT = (
    "(confirmation_key_digest IS NULL AND confirmation_key_version IS NULL "
    "AND confirmation_request_hash IS NULL AND confirmation_key_expires_at IS NULL) "
    "OR (confirmation_key_digest IS NOT NULL AND confirmation_key_version > 0 "
    "AND confirmation_request_hash IS NOT NULL AND confirmation_key_expires_at IS NOT NULL)"
)

_NEW_IDEMPOTENCY_CONSTRAINT = (
    "(confirmation_key_digest IS NULL AND confirmation_key_version IS NULL "
    "AND confirmation_request_hash IS NULL AND confirmation_key_expires_at IS NULL "
    "AND confirmation_request_id IS NULL) "
    "OR (confirmation_key_digest IS NOT NULL AND confirmation_key_version > 0 "
    "AND confirmation_request_hash IS NOT NULL AND confirmation_key_expires_at IS NOT NULL "
    "AND confirmation_request_id IS NOT NULL "
    "AND length(btrim(confirmation_request_id)) BETWEEN 1 AND 160)"
)


def upgrade() -> None:
    # Confirmation replay must return the original durable request ID. The
    # application sets this atomically with the CONFIRMED transition.
    op.add_column(
        "customer_proposals",
        sa.Column("confirmation_request_id", sa.String(length=160), nullable=True),
    )
    op.drop_constraint(
        "confirmation_fields_match_status",
        "customer_proposals",
        type_="check",
    )
    op.drop_constraint(
        "confirmation_idempotency_complete",
        "customer_proposals",
        type_="check",
    )
    op.create_check_constraint(
        "confirmation_fields_match_status",
        "customer_proposals",
        _NEW_STATUS_CONSTRAINT,
    )
    op.create_check_constraint(
        "confirmation_idempotency_complete",
        "customer_proposals",
        _NEW_IDEMPOTENCY_CONSTRAINT,
    )


def downgrade() -> None:
    op.drop_constraint(
        "confirmation_idempotency_complete",
        "customer_proposals",
        type_="check",
    )
    op.drop_constraint(
        "confirmation_fields_match_status",
        "customer_proposals",
        type_="check",
    )
    op.create_check_constraint(
        "confirmation_fields_match_status",
        "customer_proposals",
        _OLD_STATUS_CONSTRAINT,
    )
    op.create_check_constraint(
        "confirmation_idempotency_complete",
        "customer_proposals",
        _OLD_IDEMPOTENCY_CONSTRAINT,
    )
    op.drop_column("customer_proposals", "confirmation_request_id")
