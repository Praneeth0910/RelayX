"""Fail-closed TMS write controls.

This is a pure policy gate. The dispatcher must call it immediately before
network I/O and must never interpret DRY_RUN as permission to call the provider.
"""

from dataclasses import dataclass
from enum import StrEnum

from app.domain.enums import ActionType


class WriteMode(StrEnum):
    BLOCKED = "BLOCKED"
    DRY_RUN = "DRY_RUN"
    LIVE = "LIVE"


@dataclass(frozen=True, slots=True)
class WriteControlSnapshot:
    global_enabled: bool = False
    dry_run: bool = True
    tenant_enabled: bool = False
    allowed_action_types: frozenset[ActionType] = frozenset()


@dataclass(frozen=True, slots=True)
class WriteControlDecision:
    mode: WriteMode
    reasons: tuple[str, ...]

    @property
    def network_dispatch_allowed(self) -> bool:
        return self.mode is WriteMode.LIVE


class WriteDispatchBlocked(RuntimeError):
    """Raised when a caller attempts network dispatch without a LIVE decision."""


def evaluate_write_controls(
    action_type: ActionType | str,
    controls: WriteControlSnapshot,
) -> WriteControlDecision:
    """Return BLOCKED, DRY_RUN, or LIVE; default configuration never writes."""
    try:
        normalized_action = ActionType(action_type)
    except ValueError:
        return WriteControlDecision(
            mode=WriteMode.BLOCKED,
            reasons=("unknown_action_type",),
        )

    # Dry-run can exercise a policy path but can never authorize network I/O.
    if controls.dry_run:
        return WriteControlDecision(
            mode=WriteMode.DRY_RUN,
            reasons=("dry_run_enabled_no_network_dispatch",),
        )

    reasons: list[str] = []
    if not controls.global_enabled:
        reasons.append("global_tms_writes_disabled")
    if not controls.tenant_enabled:
        reasons.append("tenant_tms_writes_disabled")
    if normalized_action not in controls.allowed_action_types:
        reasons.append("action_type_not_allowlisted")

    if reasons:
        return WriteControlDecision(
            mode=WriteMode.BLOCKED,
            reasons=tuple(reasons),
        )

    return WriteControlDecision(mode=WriteMode.LIVE, reasons=())


def require_live_write(decision: WriteControlDecision) -> None:
    """Fail closed unless the immediately evaluated decision is explicitly LIVE."""
    if not decision.network_dispatch_allowed:
        reasons = ",".join(decision.reasons) or decision.mode.value.lower()
        raise WriteDispatchBlocked(f"TMS write blocked: {reasons}")
