"""Process-local sliding-window limiter keyed by a credential fingerprint."""

from __future__ import annotations

import hashlib
import threading
import time
from collections import deque
from collections.abc import Callable


class SlidingWindowRateLimiter:
    """Enforce a strict rolling request budget without retaining API keys.

    The limiter is shared by clients that receive the same instance. Its state is
    process-local; multi-process/replica deployments need a shared coordinator
    before claiming a tenant-wide limit.
    """

    def __init__(
        self,
        requests_per_window: int = 24,
        window_seconds: float = 60.0,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        if requests_per_window < 1:
            raise ValueError("requests_per_window must be positive")
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        self.requests_per_window = requests_per_window
        self.window_seconds = window_seconds
        self._clock = clock
        self._sleep = sleeper
        self._lock = threading.Lock()
        self._events: dict[bytes, deque[float]] = {}

    @staticmethod
    def _fingerprint(api_key: str) -> bytes:
        return hashlib.sha256(api_key.encode("utf-8")).digest()

    def acquire(self, api_key: str) -> None:
        """Block until one request slot is available for this credential."""
        fingerprint = self._fingerprint(api_key)
        while True:
            with self._lock:
                now = self._clock()
                events = self._events.setdefault(fingerprint, deque())
                while events and now - events[0] >= self.window_seconds:
                    events.popleft()
                if len(events) < self.requests_per_window:
                    events.append(now)
                    return
                wait_seconds = self.window_seconds - (now - events[0])
            self._sleep(max(wait_seconds, 0.001))


# Read and write clients share one per-process budget per API-key fingerprint.
DEFAULT_TMS_RATE_LIMITER = SlidingWindowRateLimiter()
