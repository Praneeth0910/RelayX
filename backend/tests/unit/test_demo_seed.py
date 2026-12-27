"""Deterministic helper tests for the local synthetic demo seed."""

from datetime import UTC, datetime, date

from app.cli.seed_demo_data import next_demo_reattempt_date


def test_demo_seed_chooses_a_non_sunday_date_within_three_days() -> None:
    now = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)  # Sunday
    selected = date.fromisoformat(next_demo_reattempt_date(now))

    assert selected > now.date()
    assert (selected - now.date()).days <= 3
    assert selected.weekday() != 6
