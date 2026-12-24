from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest

SCRIPTS_ROOT = Path(__file__).resolve().parents[1]
if str(SCRIPTS_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_ROOT))

from lib.rate_limiter import RateLimitTicket, SharedRateLimiter, parse_retry_after  # noqa: E402


class TestSharedRateLimiter(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(prefix="relayx_rl_test_")
        self.tmp_path = Path(self._tmpdir.name)
        self.state_path = self.tmp_path / "rate_limit_state.json"

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_rejects_rpm_above_hard_ceiling_30(self) -> None:
        for bad_rpm in (0, -5, 31, 60):
            with self.subTest(rpm_limit=bad_rpm):
                with self.assertRaises(ValueError):
                    SharedRateLimiter(state_path=self.state_path, rpm_limit=bad_rpm)

        with self.assertRaises(ValueError):
            SharedRateLimiter(state_path=self.state_path, rpm_limit=24, hard_ceiling=31)

        limiter = SharedRateLimiter(state_path=self.state_path, rpm_limit=30)
        self.assertEqual(limiter.rpm_limit, 30)
        self.assertEqual(limiter.lock_path, self.state_path.with_suffix(".lock"))

    def test_rejects_bool_limits_and_non_finite_retry_after(self) -> None:
        with self.assertRaises(ValueError):
            SharedRateLimiter(state_path=self.state_path, rpm_limit=True)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            SharedRateLimiter(state_path=self.state_path, rpm_limit=24, hard_ceiling=True)  # type: ignore[arg-type]

        for non_finite in ("inf", "-inf", "nan", "NaN", float("inf"), float("-inf"), float("nan")):
            with self.subTest(value=non_finite):
                self.assertIsNone(parse_retry_after(non_finite))

    def test_multithreaded_contention_uses_separate_lock_without_winerror32(self) -> None:
        limiter = SharedRateLimiter(state_path=self.state_path, rpm_limit=30)
        tickets: list[RateLimitTicket] = []
        errors: list[BaseException] = []
        collect_lock = threading.Lock()
        barrier = threading.Barrier(8, timeout=10.0)

        def _worker() -> None:
            try:
                barrier.wait()
                for _ in range(3):
                    t = limiter.acquire()
                    with collect_lock:
                        tickets.append(t)
            except BaseException as exc:  # noqa: BLE001
                with collect_lock:
                    errors.append(exc)

        threads = [threading.Thread(target=_worker, daemon=True) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15.0)

        self.assertEqual(errors, [])
        self.assertEqual(len(tickets), 24)
        self.assertTrue(limiter.lock_path.exists())
        state_data = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual(len(state_data["timestamps"]), 24)

    def test_multiprocess_contention_without_sharing_violations(self) -> None:
        worker_script = (
            "import sys\n"
            f"sys.path.insert(0, {str(SCRIPTS_ROOT)!r})\n"
            "from lib.rate_limiter import SharedRateLimiter\n"
            f"limiter = SharedRateLimiter(state_path={str(self.state_path)!r}, rpm_limit=25)\n"
            "for _ in range(5):\n"
            "    limiter.acquire()\n"
        )
        procs = [
            subprocess.Popen(
                [sys.executable, "-c", worker_script],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for _ in range(4)
        ]
        for proc in procs:
            _, stderr = proc.communicate(timeout=20)
            self.assertEqual(proc.returncode, 0, f"Worker failed: {stderr}")

        state_data = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual(len(state_data["timestamps"]), 20)

    def test_record_retry_after_pauses_other_instances(self) -> None:
        limiter_a = SharedRateLimiter(state_path=self.state_path, rpm_limit=24)
        limiter_b = SharedRateLimiter(state_path=self.state_path, rpm_limit=24)

        limiter_a.record_retry_after(0.6)
        start = time.monotonic()
        ticket = limiter_b.acquire()
        elapsed = time.monotonic() - start

        self.assertIsInstance(ticket, RateLimitTicket)
        self.assertGreaterEqual(elapsed, 0.45)

    def test_sliding_window_throttles_when_full(self) -> None:
        limiter = SharedRateLimiter(
            state_path=self.state_path,
            rpm_limit=2,
            window_seconds=0.5,
        )
        limiter.acquire()
        limiter.acquire()
        start = time.monotonic()
        limiter.acquire()
        elapsed = time.monotonic() - start
        self.assertGreaterEqual(elapsed, 0.35)


if __name__ == "__main__":
    unittest.main()
