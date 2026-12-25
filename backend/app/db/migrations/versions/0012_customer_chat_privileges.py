"""Apply least-privilege privileges to append-only customer chat records.

Revision ID: 0012_customer_chat_privileges
Revises: 0011_session_abs_deadline
"""

from alembic import op

revision = "0012_customer_chat_privileges"
down_revision = "0011_session_abs_deadline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 0001 grants broad default table privileges to relayx_app. Revoke those
    # inherited table-level rights explicitly for records that are append-only.
    # Application reads and inserts only; PostgreSQL triggers remain a second
    # line of defense against mutation.
    op.execute(
        """
        REVOKE ALL PRIVILEGES
        ON TABLE public.customer_communication_suppressions
        FROM PUBLIC, relayx_app;
        GRANT SELECT, INSERT
        ON TABLE public.customer_communication_suppressions
        TO relayx_app;

        REVOKE ALL PRIVILEGES
        ON TABLE public.customer_render_ack_idempotency
        FROM PUBLIC, relayx_app;
        GRANT SELECT, INSERT
        ON TABLE public.customer_render_ack_idempotency
        TO relayx_app;
        """
    )


def downgrade() -> None:
    # These tables encode permanent safety and render-receipt evidence. A
    # downgrade must not restore mutation privileges to the application role.
    op.execute(
        """
        REVOKE ALL PRIVILEGES
        ON TABLE public.customer_communication_suppressions
        FROM PUBLIC, relayx_app;
        GRANT SELECT, INSERT
        ON TABLE public.customer_communication_suppressions
        TO relayx_app;

        REVOKE ALL PRIVILEGES
        ON TABLE public.customer_render_ack_idempotency
        FROM PUBLIC, relayx_app;
        GRANT SELECT, INSERT
        ON TABLE public.customer_render_ack_idempotency
        TO relayx_app;
        """
    )
