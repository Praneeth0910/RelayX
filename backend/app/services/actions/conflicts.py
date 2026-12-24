"""Action conflict policy copied from accepted ADR-002."""

from app.domain.enums import ActionType


def actions_conflict(existing: ActionType | str, proposed: ActionType | str) -> bool:
    """Return whether two shipment intents must serialize.

    Opt-out is an independent consent operation; duplicate opt-outs are
    deduplicated separately at action-intent creation time. RTO serializes with
    every delivery/payment operation. Reattempt and address correction
    serialize with one another; prepaid serializes with itself.
    """
    left = ActionType(existing)
    right = ActionType(proposed)

    if left is ActionType.OPT_OUT or right is ActionType.OPT_OUT:
        return False
    if left is ActionType.RTO or right is ActionType.RTO:
        return True
    if left is right and left in {
        ActionType.REATTEMPT,
        ActionType.ADDRESS_CORRECTION,
        ActionType.PREPAID,
    }:
        return True
    return {left, right} == {
        ActionType.REATTEMPT,
        ActionType.ADDRESS_CORRECTION,
    }


def is_action_effect_active(
    action_type: ActionType | str,
    status: str,
) -> bool:
    """Statuses whose external effect can still constrain a new shipment action."""
    action = ActionType(action_type)
    if status in {
        "PENDING",
        "DISPATCHING",
        "RETRY_SCHEDULED",
        "UNKNOWN_OUTCOME",
        "RECONCILING",
        "HUMAN_REVIEW",
    }:
        return True
    if status == "ACCEPTED":
        # Accepted means TMS acknowledged the operation, not necessarily that
        # its downstream business effect has ended (e.g. PREPAID_PENDING).
        return action in {
            ActionType.REATTEMPT,
            ActionType.ADDRESS_CORRECTION,
            ActionType.PREPAID,
            ActionType.RTO,
        }
    return False
