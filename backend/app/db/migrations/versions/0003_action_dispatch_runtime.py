"""Durable action dispatch versioning and one-shot permit/outbox binding."""

import sqlalchemy as sa
from alembic import op

revision = "0003_action_dispatch_runtime"
down_revision = "0002_phase2b_ingestion"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "actions",
        sa.Column(
            "version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
    )
    op.create_check_constraint(
        op.f("ck_actions_version_positive"),
        "actions",
        "version > 0",
    )

    # Composite references prove that the permit belongs to the same action
    # and tenant as its outbox item; unique(outbox_id) enforces one permit/row.
    op.create_unique_constraint(
        "uq_outbox_events_tenant_id",
        "outbox_events",
        ["tenant_id", "id"],
    )
    op.create_unique_constraint(
        "uq_outbox_events_tenant_id_action",
        "outbox_events",
        ["tenant_id", "id", "action_id"],
    )
    op.add_column(
        "action_dispatch_permits",
        sa.Column("outbox_id", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.add_column(
        "action_dispatch_permits",
        sa.Column(
            "action_version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
    )
    op.create_check_constraint(
        op.f("ck_action_dispatch_permits_action_version_positive"),
        "action_dispatch_permits",
        "action_version > 0",
    )
    op.create_unique_constraint(
        "uq_dispatch_permits_outbox",
        "action_dispatch_permits",
        ["tenant_id", "outbox_id"],
    )
    op.create_foreign_key(
        "fk_action_dispatch_permits_tenant_outbox_action",
        "action_dispatch_permits",
        "outbox_events",
        ["tenant_id", "outbox_id", "action_id"],
        ["tenant_id", "id", "action_id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_action_dispatch_permits_tenant_outbox_action",
        "action_dispatch_permits",
        type_="foreignkey",
    )
    op.drop_constraint(
        "uq_dispatch_permits_outbox",
        "action_dispatch_permits",
        type_="unique",
    )
    op.drop_constraint(
        "ck_action_dispatch_permits_action_version_positive",
        "action_dispatch_permits",
        type_="check",
    )
    op.drop_column("action_dispatch_permits", "action_version")
    op.drop_column("action_dispatch_permits", "outbox_id")
    op.drop_constraint(
        "uq_outbox_events_tenant_id_action",
        "outbox_events",
        type_="unique",
    )
    op.drop_constraint(
        "uq_outbox_events_tenant_id",
        "outbox_events",
        type_="unique",
    )
    op.drop_constraint("ck_actions_version_positive", "actions", type_="check")
    op.drop_column("actions", "version")
