"""Offline tests for the disabled-by-default worker scheduler and voice fallback."""

from uuid import uuid4

from app.integrations.voice import (
    DisabledOutboundVoiceProvider,
    OutboundVoiceRequest,
    evaluate_voice_eligibility,
)
from app.workers.scheduler import BoundedWorkerScheduler, WorkerLane


def test_scheduler_skips_when_globally_disabled(monkeypatch) -> None:
    monkeypatch.delenv("ENABLE_WORKER_SCHEDULER", raising=False)
    calls = 0

    def _handler() -> int:
        nonlocal calls
        calls += 1
        return 3

    scheduler = BoundedWorkerScheduler(
        lanes=(WorkerLane(name="recovery", interval_seconds=60, handler=_handler, enabled=True),)
    )
    hbs = scheduler.run_once()
    assert calls == 0
    assert hbs["recovery"].last_run_at is None


def test_scheduler_runs_enabled_lane_only_when_flag_true(monkeypatch) -> None:
    monkeypatch.setenv("ENABLE_WORKER_SCHEDULER", "true")
    scheduler = BoundedWorkerScheduler(
        lanes=(
            WorkerLane(name="enabled", interval_seconds=60, handler=lambda: 2, enabled=True),
            WorkerLane(name="disabled", interval_seconds=60, handler=lambda: 9, enabled=False),
        )
    )
    hbs = scheduler.run_once()
    assert hbs["enabled"].last_processed_count == 2
    assert hbs["enabled"].last_success_at is not None
    assert hbs["disabled"].last_run_at is None


def test_voice_eligibility_blocks_opt_out_takeover_and_early_reminder() -> None:
    base = dict(
        tenant_id=uuid4(),
        conversation_id=uuid4(),
        language="hinglish",
        reason_code="CUSTOMER_NOT_REACHABLE",
        idempotency_key="voice-key-1",
    )
    assert (
        evaluate_voice_eligibility(
            OutboundVoiceRequest(
                **base, customer_opted_out=True, human_owner_active=False, reminder_count=1
            )
        )
        == "CUSTOMER_OPTED_OUT"
    )
    assert (
        evaluate_voice_eligibility(
            OutboundVoiceRequest(
                **base, customer_opted_out=False, human_owner_active=True, reminder_count=1
            )
        )
        == "HUMAN_OWNER_ACTIVE"
    )
    assert (
        evaluate_voice_eligibility(
            OutboundVoiceRequest(
                **base, customer_opted_out=False, human_owner_active=False, reminder_count=0
            )
        )
        == "REMINDER_NOT_YET_SENT"
    )
    result = DisabledOutboundVoiceProvider().place_call(
        OutboundVoiceRequest(
            **base, customer_opted_out=False, human_owner_active=False, reminder_count=1
        )
    )
    assert result.status == "SUPPRESSED"
    assert result.suppression_reason == "VOICE_PROVIDER_DISABLED"
