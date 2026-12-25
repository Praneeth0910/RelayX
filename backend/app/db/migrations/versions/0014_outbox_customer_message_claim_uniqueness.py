"""Enforce one durable accepted-message event per inbound message.

Revision ID: 0014_outbox_customer_message_claim
Revises: 0013_customer_turn_durability
"""

import sqlalchemy as sa
from alembic import op

revision = "0014_outbox_customer_message_claim"
down_revision = "0013_customer_turn_durability"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Do not silently discard or merge historical accepted events. Operators
    # must reconcile any legacy duplicates before this safety constraint lands.
    op.execute(
        """
        DO $relayx$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM public.outbox_events
                WHERE event_type = 'CUSTOMER_CHAT_MESSAGE_ACCEPTED'
                  AND message_id IS NOT NULL
                GROUP BY tenant_id, message_id
                HAVING COUNT(*) > 1
            ) THEN
                RAISE EXCEPTION
                    'duplicate CUSTOMER_CHAT_MESSAGE_ACCEPTED outbox events require reconciliation'
                    USING ERRCODE = '23505';
            END IF;
        END;
        $relayx$;
        """
    )
    op.create_index(
        "uq_outbox_customer_message_accepted",
        "outbox_events",
        ["tenant_id", "message_id"],
        unique=True,
        postgresql_where=sa.text(
            "event_type = 'CUSTOMER_CHAT_MESSAGE_ACCEPTED' AND message_id IS NOT NULL"
        ),
    )


def downgrade() -> None:
    # Removing this constraint would allow duplicate durable turn claims again.
    # Keep it in place on downgrade as a permanent safety invariant.
    pass
