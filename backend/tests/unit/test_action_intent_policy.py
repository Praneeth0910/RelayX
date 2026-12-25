"""Safety policy tests for mandatory customer STOP action dispatch."""

from app.domain.enums import ActionType
from app.services.actions.dispatcher import _bypasses_human_ownership_and_brand_enqueue_gates


def test_only_opt_out_bypasses_human_ownership_and_brand_enqueue_gates() -> None:
    for action_type in ActionType:
        assert _bypasses_human_ownership_and_brand_enqueue_gates(action_type) is (
            action_type is ActionType.OPT_OUT
        )
