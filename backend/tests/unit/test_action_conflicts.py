"""Unit tests for the accepted ADR-002 shipment action conflict matrix."""

import pytest

from app.domain.enums import ActionType
from app.services.actions.conflicts import actions_conflict, is_action_effect_active


@pytest.mark.parametrize(
    ("existing", "proposed", "expected"),
    [
        (ActionType.REATTEMPT, ActionType.REATTEMPT, True),
        (ActionType.REATTEMPT, ActionType.ADDRESS_CORRECTION, True),
        (ActionType.REATTEMPT, ActionType.PREPAID, False),
        (ActionType.REATTEMPT, ActionType.RTO, True),
        (ActionType.REATTEMPT, ActionType.OPT_OUT, False),
        (ActionType.ADDRESS_CORRECTION, ActionType.ADDRESS_CORRECTION, True),
        (ActionType.ADDRESS_CORRECTION, ActionType.PREPAID, False),
        (ActionType.ADDRESS_CORRECTION, ActionType.RTO, True),
        (ActionType.PREPAID, ActionType.PREPAID, True),
        (ActionType.PREPAID, ActionType.RTO, True),
        (ActionType.PREPAID, ActionType.OPT_OUT, False),
        (ActionType.RTO, ActionType.OPT_OUT, False),
        (ActionType.OPT_OUT, ActionType.OPT_OUT, False),
    ],
)
def test_action_conflict_matrix(
    existing: ActionType,
    proposed: ActionType,
    expected: bool,
) -> None:
    assert actions_conflict(existing, proposed) is expected


@pytest.mark.parametrize(
    ("action_type", "status", "expected"),
    [
        (ActionType.REATTEMPT, "PENDING", True),
        (ActionType.REATTEMPT, "DISPATCHING", True),
        (ActionType.REATTEMPT, "UNKNOWN_OUTCOME", True),
        (ActionType.REATTEMPT, "HUMAN_REVIEW", True),
        (ActionType.REATTEMPT, "ACCEPTED", True),
        (ActionType.PREPAID, "ACCEPTED", True),
        (ActionType.RTO, "ACCEPTED", True),
        (ActionType.OPT_OUT, "ACCEPTED", False),
        (ActionType.REATTEMPT, "REJECTED", False),
        (ActionType.REATTEMPT, "CANCELLED", False),
    ],
)
def test_effective_status_for_conflict_checks(
    action_type: ActionType,
    status: str,
    expected: bool,
) -> None:
    assert is_action_effect_active(action_type, status) is expected


def test_unknown_action_type_is_rejected() -> None:
    with pytest.raises(ValueError):
        actions_conflict("UNSUPPORTED", ActionType.RTO)
