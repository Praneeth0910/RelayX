"""Disabled-by-default bounded worker scheduler scaffold with heartbeats.

Per RELAYX-MIP-001 (M2), no recurring worker loop or TMS write schedule is
enabled implicitly. Set ENABLE_WORKER_SCHEDULER=true only in an approved
environment with separate least-privilege lane credentials.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

logger = logging.getLogger("relayx.workers.scheduler")


@dataclass(frozen=True, slots=True)
class WorkerLane:
    """One bounded, independently scheduled worker lane."""

    name: str
    interval_seconds: float
    handler: Callable[[], int]
    enabled: bool = False


@dataclass(slots=True)
class WorkerHeartbeat:
    """Latest execution health record for a worker lane."""

    lane: str
    last_run_at: datetime | None = None
    last_success_at: datetime | None = None
    last_error: str | None = None
    last_processed_count: int = 0
    consecutive_failures: int = 0


@dataclass(slots=True)
class BoundedWorkerScheduler:
    """Runs registered worker lanes explicitly one tick at a time."""

    lanes: tuple[WorkerLane, ...]
    heartbeats: dict[str, WorkerHeartbeat] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for lane in self.lanes:
            self.heartbeats.setdefault(lane.name, WorkerHeartbeat(lane=lane.name))

    @staticmethod
    def is_globally_enabled() -> bool:
        return os.environ.get("ENABLE_WORKER_SCHEDULER", "").strip().lower() == "true"

    def run_once(self) -> dict[str, WorkerHeartbeat]:
        """Execute one bounded pass for all explicitly enabled lanes."""
        if not self.is_globally_enabled():
            logger.info("worker scheduler skipped: ENABLE_WORKER_SCHEDULER is not true")
            return dict(self.heartbeats)

        now = datetime.now(UTC)
        for lane in self.lanes:
            if not lane.enabled:
                continue
            hb = self.heartbeats[lane.name]
            hb.last_run_at = now
            started = time.monotonic()
            try:
                processed = int(lane.handler())
                hb.last_success_at = datetime.now(UTC)
                hb.last_error = None
                hb.last_processed_count = processed
                hb.consecutive_failures = 0
                logger.info(
                    "worker lane completed",
                    extra={
                        "lane": lane.name,
                        "processed": processed,
                        "duration_ms": round((time.monotonic() - started) * 1000, 2),
                    },
                )
            except Exception as exc:
                hb.consecutive_failures += 1
                hb.last_error = type(exc).__name__
                logger.warning(
                    "worker lane failed",
                    extra={
                        "lane": lane.name,
                        "error_type": type(exc).__name__,
                        "consecutive_failures": hb.consecutive_failures,
                    },
                )
        return dict(self.heartbeats)
