"""Tests for fail-closed, dry-run-first TMS write controls."""
import pytest

from app.domain.enums import ActionType
from app.services.actions.write_controls import (
    WriteControlSnapshot,
    WriteDispatchBlocked,
    WriteMode,
    evaluate_write_controls,
    require_live_write,
)


def test_default_write_controls_never_allow_network_dispatch() -> None:
    decision = evaluate_write_controls(ActionType.REATTEMPT, WriteControlSnapshot())
    assert decision.mode is WriteMode.DRY_RUN
    assert not decision.network_dispatch_allowed
    with pytest.raises(WriteDispatchBlocked):
        require_live_write(decision)


def test_dry_run_never_allows_network_even_when_live_flags_are_enabled() -> None:
    decision = evaluate_write_controls(
        ActionType.RTO,
        WriteControlSnapshot(
            global_enabled=True,
            dry_run=True,
            tenant_enabled=True,
            allowed_action_types=frozenset({ActionType.RTO}),
        ),
    )
    assert decision.mode is WriteMode.DRY_RUN
    assert not decision.network_dispatch_allowed


def test_live_write_requires_global_tenant_and_action_allowlist() -> None:
    controls = WriteControlSnapshot(
        global_enabled=True,
        dry_run=False,
        tenant_enabled=True,
        allowed_action_types=frozenset({ActionType.REATTEMPT}),
    )
    assert evaluate_write_controls(ActionType.REATTEMPT, controls).mode is WriteMode.LIVE
    assert evaluate_write_controls(ActionType.RTO, controls).mode is WriteMode.BLOCKED


def test_global_and_tenant_switches_are_independent() -> None:
    tenant_disabled = WriteControlSnapshot(
        global_enabled=True,
        dry_run=False,
        tenant_enabled=False,
        allowed_action_types=frozenset({ActionType.REATTEMPT}),
    )
    global_disabled = WriteControlSnapshot(
        global_enabled=False,
        dry_run=False,
        tenant_enabled=True,
        allowed_action_types=frozenset({ActionType.REATTEMPT}),
    )
    assert evaluate_write_controls(
        ActionType.REATTEMPT, tenant_disabled
    ).mode is WriteMode.BLOCKED
    assert evaluate_write_controls(
        ActionType.REATTEMPT, global_disabled
    ).mode is WriteMode.BLOCKED


def test_unknown_action_type_fails_closed() -> None:
    decision = evaluate_write_controls("ARBITRARY_WRITE", WriteControlSnapshot())
    assert decision.mode is WriteMode.BLOCKED
