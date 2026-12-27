"""Allow unverified executor provenance events in the append-only attempt ledger."""

import sqlalchemy as sa
from alembic import op

revision = "0018_unverified_exec_event"
down_revision = "0017_prop_addr_corr"
branch_labels = None
depends_on = None

_OLD_EVENT_TYPES = (
    "event_type IN ('RESPONSE_RECEIVED','TRANSPORT_ERROR','RECONCILIATION_STARTED',"
    "'RECONCILIATION_RESULT','HUMAN_DISPOSITION')"
)
_NEW_EVENT_TYPES = (
    "event_type IN ('RESPONSE_RECEIVED','TRANSPORT_ERROR','RECONCILIATION_STARTED',"
    "'RECONCILIATION_RESULT','HUMAN_DISPOSITION','EXECUTOR_RESULT_UNVERIFIED')"
)


def upgrade() -> None:
    op.drop_constraint(
        op.f("ck_action_attempt_events_event_type_valid"),
        "action_attempt_events",
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_action_attempt_events_event_type_valid"),
        "action_attempt_events",
        _NEW_EVENT_TYPES,
    )


def downgrade() -> None:
    bind = op.get_bind()
    has_unverified_events = bind.execute(
        sa.text(
            "SELECT 1 FROM action_attempt_events "
            "WHERE event_type = 'EXECUTOR_RESULT_UNVERIFIED' LIMIT 1"
        )
    ).first()
    if has_unverified_events is not None:
        raise RuntimeError(
            "cannot downgrade while EXECUTOR_RESULT_UNVERIFIED attempt events exist"
        )

    op.drop_constraint(
        op.f("ck_action_attempt_events_event_type_valid"),
        "action_attempt_events",
        type_="check",
    )
    op.create_check_constraint(
        op.f("ck_action_attempt_events_event_type_valid"),
        "action_attempt_events",
        _OLD_EVENT_TYPES,
    )
