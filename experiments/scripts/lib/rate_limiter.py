"""Cross-process and intra-process shared rate limiter for RelayX TMS harness."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import math
import os
from pathlib import Path
import random
import tempfile
import threading
import time
from typing import Iterator

from .redaction import utc_now_iso

if os.name == "nt":
    import msvcrt
else:
    import fcntl

_PROCESS_LOCKS_GUARD = threading.Lock()
_PROCESS_LOCKS: dict[str, threading.Lock] = {}


def _get_process_lock(lock_path: Path) -> threading.Lock:
    key = os.path.abspath(str(lock_path))
    with _PROCESS_LOCKS_GUARD:
        lock = _PROCESS_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _PROCESS_LOCKS[key] = lock
        return lock


@dataclass(frozen=True)
class RateLimitTicket:
    """Ticket proving a rate-limit slot was reserved before outbound dispatch."""

    acquired_at_epoch: float
    acquired_at_utc: str
    rpm_limit: int
    window_count: int
    state_path: str


MAX_RETRY_AFTER_SECONDS: float = 300.0
MAX_FUTURE_TIMESTAMP_SKEW_SECONDS: float = 1.0


def parse_retry_after(
    value: int | float | str, now_epoch: float | None = None
) -> float | None:
    """Parse an HTTP Retry-After header (seconds or HTTP-date) into bounded finite delay seconds >= 0, or None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        numeric = float(value)
        if not math.isfinite(numeric) or numeric < 0.0:
            return None
        return min(numeric, MAX_RETRY_AFTER_SECONDS)
    raw = str(value).strip()
    if not raw:
        return None
    try:
        numeric = float(raw)
        if not math.isfinite(numeric) or numeric < 0.0:
            return None
        return min(numeric, MAX_RETRY_AFTER_SECONDS)
    except ValueError:
        pass
    try:
        target_dt = parsedate_to_datetime(raw)
        if target_dt.tzinfo is None:
            target_dt = target_dt.replace(tzinfo=timezone.utc)
        now = time.time() if now_epoch is None else now_epoch
        delta = target_dt.timestamp() - now
        if not math.isfinite(delta):
            return None
        return min(max(0.0, delta), MAX_RETRY_AFTER_SECONDS)
    except (TypeError, ValueError, OverflowError):
        return None


class SharedRateLimiter:
    """Sliding-window rate limiter coordinated across threads and processes.

    Critical sections are guarded by an intra-process ``threading.Lock`` and an
    OS file lock on a separate ``.lock`` file (never locking ``state_path``
    directly so atomic ``os.replace`` writes succeed reliably on Windows).
    Locks are always released before sleeping.
    """

    def __init__(
        self,
        state_path: str | Path,
        lock_path: str | Path | None = None,
        rpm_limit: int = 24,
        hard_ceiling: int = 30,
        window_seconds: float = 60.0,
        lock_timeout_seconds: float = 30.0,
    ) -> None:
        if isinstance(hard_ceiling, bool) or not isinstance(hard_ceiling, int):
            raise ValueError(f"hard_ceiling must be an int in 1..30, got {hard_ceiling!r}")
        if isinstance(rpm_limit, bool) or not isinstance(rpm_limit, int):
            raise ValueError(f"rpm_limit must be an int in 1..{hard_ceiling}, got {rpm_limit!r}")
        if hard_ceiling <= 0 or hard_ceiling > 30:
            raise ValueError(f"hard_ceiling must be in 1..30, got {hard_ceiling}")
        if rpm_limit <= 0 or rpm_limit > hard_ceiling:
            raise ValueError(
                f"rpm_limit must be in 1..{hard_ceiling}, got {rpm_limit}"
            )
        if isinstance(window_seconds, bool) or window_seconds <= 0:
            raise ValueError(f"window_seconds must be > 0, got {window_seconds}")

        self.state_path = Path(state_path)
        self.lock_path = (
            Path(lock_path)
            if lock_path is not None
            else self.state_path.with_suffix(".lock")
        )
        self.rpm_limit = int(rpm_limit)
        self.hard_ceiling = int(hard_ceiling)
        self.window_seconds = float(window_seconds)
        self.lock_timeout_seconds = float(lock_timeout_seconds)

        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def _locked(self) -> Iterator[None]:
        thread_lock = _get_process_lock(self.lock_path)
        with thread_lock:
            fd = os.open(
                str(self.lock_path),
                os.O_RDWR | os.O_CREAT,
                0o600,
            )
            try:
                if os.name == "nt":
                    # Ensure at least 1 byte exists before locking byte 0 on Windows.
                    size = os.fstat(fd).st_size
                    if size == 0:
                        os.write(fd, b"\x00")
                    deadline = time.monotonic() + self.lock_timeout_seconds
                    while True:
                        os.lseek(fd, 0, os.SEEK_SET)
                        try:
                            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                            break
                        except OSError as exc:
                            if time.monotonic() >= deadline:
                                raise TimeoutError(
                                    f"Timed out waiting for lock {self.lock_path}"
                                ) from exc
                            time.sleep(random.uniform(0.005, 0.02))
                    try:
                        yield
                    finally:
                        os.lseek(fd, 0, os.SEEK_SET)
                        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(fd, fcntl.LOCK_EX)
                    try:
                        yield
                    finally:
                        fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)

    def _read_state_unlocked(self, now_epoch: float) -> dict[str, object]:
        timestamps: list[float] = []
        retry_after_until = 0.0
        if self.state_path.exists():
            try:
                raw = self.state_path.read_text(encoding="utf-8")
                if raw.strip():
                    data = json.loads(raw)
                    if isinstance(data, dict):
                        raw_ts = data.get("timestamps", [])
                        if isinstance(raw_ts, list):
                            cutoff = now_epoch - self.window_seconds
                            max_future = now_epoch + MAX_FUTURE_TIMESTAMP_SKEW_SECONDS
                            valid_ts: list[float] = []
                            for ts in raw_ts:
                                if isinstance(ts, bool) or not isinstance(ts, (int, float)):
                                    continue
                                val = float(ts)
                                if not math.isfinite(val):
                                    continue
                                if cutoff < val <= max_future:
                                    valid_ts.append(val)
                            timestamps = sorted(valid_ts)
                        raw_retry = data.get("retry_after_until_epoch", 0.0)
                        if not isinstance(raw_retry, bool) and isinstance(raw_retry, (int, float)):
                            retry_val = float(raw_retry)
                            if math.isfinite(retry_val) and retry_val > 0.0:
                                retry_after_until = min(
                                    retry_val, now_epoch + MAX_RETRY_AFTER_SECONDS
                                )
            except (json.JSONDecodeError, UnicodeDecodeError, ValueError, TypeError, OSError):
                return {
                    "timestamps": [],
                    "retry_after_until_epoch": 0.0,
                }
        return {
            "timestamps": timestamps,
            "retry_after_until_epoch": retry_after_until,
        }

    def _write_state_unlocked(self, state: dict[str, object]) -> None:
        payload = json.dumps(state, separators=(",", ":"), sort_keys=True)
        tmp_fd, tmp_name = tempfile.mkstemp(
            prefix=".rl_tmp_",
            suffix=".json",
            dir=str(self.state_path.parent),
        )
        try:
            with os.fdopen(tmp_fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, self.state_path)
        except BaseException:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

    def acquire(self) -> RateLimitTicket:
        """Reserve one request slot, sleeping outside all locks if window/Retry-After full."""
        while True:
            wait_seconds = 0.0
            with self._locked():
                now_epoch = time.time()
                state = self._read_state_unlocked(now_epoch)
                timestamps = list(state["timestamps"])  # type: ignore[arg-type]
                retry_after_until = float(state["retry_after_until_epoch"])  # type: ignore[arg-type]

                if now_epoch < retry_after_until:
                    wait_seconds = max(wait_seconds, retry_after_until - now_epoch)

                if len(timestamps) >= self.rpm_limit:
                    oldest = timestamps[0]
                    window_wait = (oldest + self.window_seconds) - now_epoch
                    wait_seconds = max(wait_seconds, window_wait)

                if wait_seconds <= 0.0:
                    timestamps.append(now_epoch)
                    self._write_state_unlocked(
                        {
                            "timestamps": timestamps,
                            "retry_after_until_epoch": retry_after_until,
                        }
                    )
                    utc_str = datetime.fromtimestamp(
                        now_epoch, tz=timezone.utc
                    ).isoformat().replace("+00:00", "Z")
                    return RateLimitTicket(
                        acquired_at_epoch=now_epoch,
                        acquired_at_utc=utc_str if utc_str else utc_now_iso(),
                        rpm_limit=self.rpm_limit,
                        window_count=len(timestamps),
                        state_path=str(self.state_path),
                    )

            # Always sleep outside both intra-process and OS file locks.
            time.sleep(wait_seconds + 0.005)

    def record_retry_after(self, value: int | float | str) -> float:
        """Update global retry_after_until_epoch across all processes."""
        now_epoch = time.time()
        delay_seconds = parse_retry_after(value, now_epoch=now_epoch)
        target_epoch = now_epoch + (delay_seconds if delay_seconds is not None else 0.0)
        with self._locked():
            now_locked = time.time()
            state = self._read_state_unlocked(now_locked)
            existing = float(state["retry_after_until_epoch"])  # type: ignore[arg-type]
            updated = max(existing, target_epoch)
            self._write_state_unlocked(
                {
                    "timestamps": state["timestamps"],
                    "retry_after_until_epoch": updated,
                }
            )
            return updated

    def snapshot_state(self) -> dict[str, object]:
        """Return a thread/process-safe snapshot of current limiter state."""
        with self._locked():
            return self._read_state_unlocked(time.time())
