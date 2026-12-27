"""Allow durable ADDRESS_CORRECTION proposals alongside REATTEMPT.

Revision ID: 0017_customer_proposal_address_correction
Revises: 0016_proposal_request_id

This widens only the proposal type/payload constraints. It does not enable
Action creation or provider writes for ADDRESS_CORRECTION.
"""

import sqlalchemy as sa
from alembic import op

revision = "0017_customer_proposal_address_correction"
down_revision = "0016_proposal_request_id"
branch_labels = None
depends_on = None

_OLD_ACTION_TYPE = "action_type = 'REATTEMPT'"
_NEW_ACTION_TYPE = "action_type IN ('REATTEMPT','ADDRESS_CORRECTION')"

_OLD_PAYLOAD = (
    "jsonb_typeof(payload_redacted) = 'object' "
    "AND (payload_redacted - 'date' - 'slot') = '{}'::jsonb "
    "AND payload_redacted ? 'date' AND payload_redacted ? 'slot' "
    "AND (payload_redacted->>'date') ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' "
    "AND (payload_redacted->>'slot') IN ('morning','afternoon','evening')"
)

_NEW_PAYLOAD = (
    "("
    "action_type = 'REATTEMPT' "
    "AND jsonb_typeof(payload_redacted) = 'object' "
    "AND (payload_redacted - 'date' - 'slot') = '{}'::jsonb "
    "AND payload_redacted ? 'date' AND payload_redacted ? 'slot' "
    "AND jsonb_typeof(payload_redacted->'date') = 'string' "
    "AND jsonb_typeof(payload_redacted->'slot') = 'string' "
    "AND (payload_redacted->>'date') ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' "
    "AND (payload_redacted->>'slot') IN ('morning','afternoon','evening')"
    ") OR ("
    "action_type = 'ADDRESS_CORRECTION' "
    "AND jsonb_typeof(payload_redacted) = 'object' "
    "AND (payload_redacted - 'line1' - 'landmark' - 'city' - 'pincode') = '{}'::jsonb "
    "AND payload_redacted ? 'line1' AND payload_redacted ? 'landmark' "
    "AND payload_redacted ? 'city' AND payload_redacted ? 'pincode' "
    "AND jsonb_typeof(payload_redacted->'line1') = 'string' "
    "AND jsonb_typeof(payload_redacted->'landmark') = 'string' "
    "AND jsonb_typeof(payload_redacted->'city') = 'string' "
    "AND jsonb_typeof(payload_redacted->'pincode') = 'string' "
    "AND length(btrim(payload_redacted->>'line1')) BETWEEN 1 AND 240 "
    "AND length(btrim(payload_redacted->>'landmark')) BETWEEN 1 AND 240 "
    "AND length(btrim(payload_redacted->>'city')) BETWEEN 1 AND 120 "
    "AND (payload_redacted->>'pincode') ~ '^[0-9]{6}$'"
    ")"
)


def upgrade() -> None:
    op.drop_constraint("action_type_reattempt", "customer_proposals", type_="check")
    op.drop_constraint("payload_allowlisted", "customer_proposals", type_="check")
    op.create_check_constraint(
        "action_type_proposal_allowlisted",
        "customer_proposals",
        _NEW_ACTION_TYPE,
    )
    op.create_check_constraint(
        "payload_allowlisted",
        "customer_proposals",
        _NEW_PAYLOAD,
    )


def downgrade() -> None:
    bind = op.get_bind()
    has_address_proposals = bind.execute(
        sa.text(
            "SELECT 1 FROM customer_proposals "
            "WHERE action_type = 'ADDRESS_CORRECTION' LIMIT 1"
        )
    ).first()
    if has_address_proposals is not None:
        raise RuntimeError(
            "cannot downgrade while ADDRESS_CORRECTION customer proposals exist"
        )

    op.drop_constraint("payload_allowlisted", "customer_proposals", type_="check")
    op.drop_constraint(
        "action_type_proposal_allowlisted",
        "customer_proposals",
        type_="check",
    )
    op.create_check_constraint(
        "action_type_reattempt",
        "customer_proposals",
        _OLD_ACTION_TYPE,
    )
    op.create_check_constraint(
        "payload_allowlisted",
        "customer_proposals",
        _OLD_PAYLOAD,
    )
