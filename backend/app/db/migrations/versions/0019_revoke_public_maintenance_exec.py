"""Revoke PUBLIC execution on the maintenance-only operator cleanup function."""

from alembic import op

revision = "0019_revoke_public_maintenance_exec"
down_revision = "0018_unverified_exec_event"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The historical 0004 migration transfers ownership before revoking PUBLIC
    # execution. Rejoin the restricted owner role only for this ACL correction.
    op.execute("GRANT relayx_maintenance TO CURRENT_USER")
    op.execute(
        """
        REVOKE ALL ON FUNCTION
        public.relayx_purge_operator_request_idempotency(integer)
        FROM PUBLIC
        """
    )
    op.execute("REVOKE relayx_maintenance FROM CURRENT_USER")


def downgrade() -> None:
    # Deliberately irreversible: restoring PUBLIC execution would widen access.
    raise RuntimeError("PUBLIC execution on maintenance functions cannot be restored")
