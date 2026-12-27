"""Bounded execution tests for the manually invoked local demo batch."""

from __future__ import annotations

from datetime import UTC
from uuid import uuid4

import pytest

from app.cli.run_demo_once import run_bounded_demo_batch


class FakeTurnWorker:
    def __init__(self, *, successful_turns: int | None) -> None:
        self.successful_turns = successful_turns
        self.calls = 0

    def run_once(self, **_kwargs):
        self.calls += 1
        if self.successful_turns is None or self.calls <= self.successful_turns:
            return object()
        return None


def test_demo_batch_stops_when_no_more_turns_and_publishes_once() -> None:
    worker = FakeTurnWorker(successful_turns=2)
    publishes: list[dict[str, object]] = []

    def publisher(session_factory, tenant_id, **kwargs):
        publishes.append(
            {
                "session_factory": session_factory,
                "tenant_id": tenant_id,
                **kwargs,
            }
        )
        return 3

    tenant_id = uuid4()
    processed, published = run_bounded_demo_batch(
        worker,
        lambda: None,
        tenant_id,
        max_turns=8,
        publish_limit=7,
        publisher=publisher,
    )

    assert (processed, published) == (2, 3)
    assert worker.calls == 3  # two completions followed by one empty-queue read
    assert len(publishes) == 1
    assert publishes[0]["tenant_id"] == tenant_id
    assert publishes[0]["batch_size"] == 7
    assert publishes[0]["now"].tzinfo is UTC


def test_demo_batch_never_exceeds_the_configured_turn_bound() -> None:
    worker = FakeTurnWorker(successful_turns=None)
    published: list[int] = []

    def publisher(_session_factory, _tenant_id, **_kwargs):
        published.append(1)
        return 0

    processed, count = run_bounded_demo_batch(
        worker,
        lambda: None,
        uuid4(),
        max_turns=4,
        publisher=publisher,
    )

    assert processed == 4
    assert count == 0
    assert worker.calls == 4
    assert len(published) == 1


@pytest.mark.parametrize("max_turns", [0, -1, 26, True, 1.5])
def test_demo_batch_rejects_invalid_turn_bounds(max_turns: object) -> None:
    worker = FakeTurnWorker(successful_turns=0)
    with pytest.raises(ValueError, match="max_turns"):
        run_bounded_demo_batch(
            worker,
            lambda: None,
            uuid4(),
            max_turns=max_turns,  # type: ignore[arg-type]
        )
    assert worker.calls == 0


@pytest.mark.parametrize("publish_limit", [0, -1, 101, True, 2.5])
def test_demo_batch_rejects_invalid_publish_bounds(publish_limit: object) -> None:
    worker = FakeTurnWorker(successful_turns=0)
    with pytest.raises(ValueError, match="publish_limit"):
        run_bounded_demo_batch(
            worker,
            lambda: None,
            uuid4(),
            publish_limit=publish_limit,  # type: ignore[arg-type]
        )
    assert worker.calls == 0
