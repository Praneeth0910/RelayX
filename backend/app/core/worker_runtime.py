"""Supervised, bounded one-shot worker process primitives.

This module deliberately does not construct databases, provider clients, interpreters,
executors, or schedulers. It supervises a separately configured invocation command.
A child exit is a process observation, not proof that a claimed business operation
committed; business success must be emitted explicitly in the result envelope by
the adapter only after its durable operation has completed.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import tempfile
import threading
import time
from collections.abc import Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import IntEnum, StrEnum
from pathlib import Path
from typing import BinaryIO, Iterator
from uuid import uuid4


class InvocationStatus(StrEnum):
    SUCCEEDED = "SUCCEEDED"
    NO_WORK = "NO_WORK"
    RETRYABLE_FAILURE = "RETRYABLE_FAILURE"
    PERMANENT_FAILURE = "PERMANENT_FAILURE"
    HUMAN_REVIEW = "HUMAN_REVIEW"
    UNKNOWN_OUTCOME = "UNKNOWN_OUTCOME"
    TIMED_OUT = "TIMED_OUT"
    INTERRUPTED = "INTERRUPTED"
    PROCESS_FAILURE = "PROCESS_FAILURE"


class WorkerExitCode(IntEnum):
    """Disjoint process results; UNKNOWN/HUMAN_REVIEW are non-zero operator states."""

    SUCCEEDED = 0
    NO_WORK = 0
    RETRYABLE_FAILURE = 10
    PERMANENT_FAILURE = 20
    HUMAN_REVIEW = 30
    UNKNOWN_OUTCOME = 31
    TIMED_OUT = 40
    INTERRUPTED = 41
    PROCESS_FAILURE = 50


_EXIT_CODES: dict[InvocationStatus, WorkerExitCode] = {
    InvocationStatus.SUCCEEDED: WorkerExitCode.SUCCEEDED,
    InvocationStatus.NO_WORK: WorkerExitCode.NO_WORK,
    InvocationStatus.RETRYABLE_FAILURE: WorkerExitCode.RETRYABLE_FAILURE,
    InvocationStatus.PERMANENT_FAILURE: WorkerExitCode.PERMANENT_FAILURE,
    InvocationStatus.HUMAN_REVIEW: WorkerExitCode.HUMAN_REVIEW,
    InvocationStatus.UNKNOWN_OUTCOME: WorkerExitCode.UNKNOWN_OUTCOME,
    InvocationStatus.TIMED_OUT: WorkerExitCode.TIMED_OUT,
    InvocationStatus.INTERRUPTED: WorkerExitCode.INTERRUPTED,
    InvocationStatus.PROCESS_FAILURE: WorkerExitCode.PROCESS_FAILURE,
}


@dataclass(frozen=True, slots=True)
class InvocationResult:
    """Sanitized child result envelope; no provider/customer payload is accepted."""

    status: InvocationStatus
    operation_id: str
    completed_at: datetime
    processed_count: int = 0
    correlation_id: str | None = None
    reason_code: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, InvocationStatus):
            raise ValueError("worker result status is invalid")
        if not isinstance(self.operation_id, str) or not self.operation_id.strip():
            raise ValueError("worker operation_id is required")
        if len(self.operation_id) > 160:
            raise ValueError("worker operation_id is too long")
        if (
            isinstance(self.processed_count, bool)
            or not isinstance(self.processed_count, int)
            or self.processed_count < 0
        ):
            raise ValueError("worker processed_count is invalid")
        if (
            not isinstance(self.completed_at, datetime)
            or self.completed_at.tzinfo is None
            or self.completed_at.utcoffset() is None
        ):
            raise ValueError("worker completed_at must be timezone-aware")
        for value in (self.correlation_id, self.reason_code):
            if value is not None and (
                not isinstance(value, str) or not value.strip() or len(value) > 160
            ):
                raise ValueError("worker correlation/reason metadata is invalid")

    @property
    def exit_code(self) -> int:
        return int(_EXIT_CODES[self.status])


@dataclass(frozen=True, slots=True)
class SupervisorConfig:
    lane: str
    state_file: Path
    timeout_seconds: float = 60.0
    terminate_grace_seconds: float = 5.0
    environment_allowlist: tuple[str, ...] = (
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "PATHEXT",
        "COMSPEC",
        "TEMP",
        "TMP",
        "TMPDIR",
        "LANG",
        "LC_ALL",
        "TZ",
        "PYTHONUTF8",
    )
    heartbeat_interval_seconds: float = 1.0
    heartbeat_stale_after_seconds: float = 5.0
    max_output_bytes: int = 65_536

    def __post_init__(self) -> None:
        if not isinstance(self.lane, str) or not self.lane.strip() or len(self.lane) > 64:
            raise ValueError("worker lane must contain 1 to 64 characters")
        if (
            isinstance(self.timeout_seconds, bool)
            or not isinstance(self.timeout_seconds, (int, float))
            or self.timeout_seconds <= 0
            or self.timeout_seconds > 3600
        ):
            raise ValueError("worker timeout must be in (0, 3600] seconds")
        if (
            isinstance(self.terminate_grace_seconds, bool)
            or not isinstance(self.terminate_grace_seconds, (int, float))
            or self.terminate_grace_seconds < 0
            or self.terminate_grace_seconds > 60
        ):
            raise ValueError("terminate grace must be between 0 and 60 seconds")
        if not isinstance(self.state_file, Path):
            raise ValueError("worker state_file must be a Path")
        if not isinstance(self.environment_allowlist, tuple) or any(
            not isinstance(key, str) or not key or len(key) > 128
            for key in self.environment_allowlist
        ):
            raise ValueError("worker environment allowlist is invalid")
        if len(self.environment_allowlist) != len(set(self.environment_allowlist)):
            raise ValueError("worker environment allowlist contains duplicates")
        if any(key in self.environment_allowlist for key in ("PYTHONPATH", "PYTHONHOME")):
            raise ValueError("PYTHONPATH and PYTHONHOME are forbidden in the child allowlist")
        if (
            isinstance(self.heartbeat_interval_seconds, bool)
            or not isinstance(self.heartbeat_interval_seconds, (int, float))
            or not 0.1 <= self.heartbeat_interval_seconds <= 5
        ):
            raise ValueError("worker heartbeat interval must be between 0.1 and 5 seconds")
        if (
            isinstance(self.heartbeat_stale_after_seconds, bool)
            or not isinstance(self.heartbeat_stale_after_seconds, (int, float))
            or not self.heartbeat_interval_seconds <= self.heartbeat_stale_after_seconds <= 30
        ):
            raise ValueError(
                "worker heartbeat stale window must be between the interval and 30 seconds"
            )
        if (
            isinstance(self.max_output_bytes, bool)
            or not isinstance(self.max_output_bytes, int)
            or not 1024 <= self.max_output_bytes <= 65_536
        ):
            raise ValueError("max_output_bytes must be between 1024 and 65536")


@dataclass(frozen=True, slots=True)
class SupervisorResult:
    lane: str
    run_id: str
    status: InvocationStatus
    exit_code: int
    started_at: datetime
    finished_at: datetime
    duration_ms: int
    child_pid: int | None
    child_return_code: int | None
    correlation_id: str
    reason_code: str | None = None


@dataclass(frozen=True, slots=True)
class WorkerHealth:
    lane: str
    supervisor_alive: bool
    last_started_at: datetime | None
    last_finished_at: datetime | None
    last_success_at: datetime | None
    last_status: InvocationStatus | None
    last_exit_code: int | None
    last_run_id: str | None
    supervisor_pid: int | None = None
    heartbeat_at: datetime | None = None


class WorkerLaneAlreadyRunningError(RuntimeError):
    """A second invocation attempted to reuse an active lane state file."""


@contextmanager
def _exclusive_lane_lock(state_file: Path) -> Iterator[None]:
    """Hold a kernel-released exclusive lock from state read through finalization."""
    if os.name != "posix" or not hasattr(os, "killpg"):
        raise RuntimeError("POSIX process-group containment is required")
    import fcntl

    state_file.parent.mkdir(parents=True, exist_ok=True)
    lock_path = state_file.with_name(f"{state_file.name}.lock")
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(lock_path, flags, 0o600)
    try:
        os.fchmod(descriptor, 0o600)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise WorkerLaneAlreadyRunningError(
                "another invocation already holds the worker lane state lock"
            ) from exc
        yield
    finally:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
        finally:
            os.close(descriptor)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _json_timestamp(value: datetime | None) -> str | None:
    return value.astimezone(UTC).isoformat() if value is not None else None


def _atomic_write_json(path: Path, payload: dict[str, object]) -> None:
    """Replace the health/result file atomically; never publish a partial heartbeat."""
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    file_descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(file_descriptor, "wb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def read_worker_health(path: Path, *, lane: str) -> WorkerHealth:
    """Read a last-run record. Missing/invalid health never means healthy work."""
    if not isinstance(path, Path) or not isinstance(lane, str) or not lane.strip():
        raise ValueError("worker health path and lane are required")
    if not path.exists():
        return WorkerHealth(
            lane=lane,
            supervisor_alive=False,
            last_started_at=None,
            last_finished_at=None,
            last_success_at=None,
            last_status=None,
            last_exit_code=None,
            last_run_id=None,
            supervisor_pid=None,
            heartbeat_at=None,
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError
        if data.get("schema_version") != 1 or data.get("lane") != lane:
            raise ValueError
        last_status = InvocationStatus(data["last_status"]) if data.get("last_status") else None

        def parse(key: str) -> datetime | None:
            value = data.get(key)
            if value is None:
                return None
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                raise ValueError("worker health timestamps must be timezone-aware")
            return parsed.astimezone(UTC)

        heartbeat_at = parse("heartbeat_at")
        supervisor_pid = data.get("supervisor_pid")
        pid_alive = False
        if (
            isinstance(supervisor_pid, int)
            and not isinstance(supervisor_pid, bool)
            and supervisor_pid > 0
        ):
            try:
                os.kill(supervisor_pid, 0)
                pid_alive = True
            except (OSError, ProcessLookupError, PermissionError):
                pid_alive = False
        stale_after = data.get("heartbeat_stale_after_seconds", 5.0)
        heartbeat_fresh = (
            isinstance(stale_after, (int, float))
            and not isinstance(stale_after, bool)
            and heartbeat_at is not None
            and 0 <= (_utc_now() - heartbeat_at).total_seconds() <= stale_after
        )
        return WorkerHealth(
            lane=lane,
            supervisor_alive=data.get("supervisor_alive") is True and pid_alive and heartbeat_fresh,
            last_started_at=parse("last_started_at"),
            last_finished_at=parse("last_finished_at"),
            last_success_at=parse("last_success_at"),
            last_status=last_status,
            last_exit_code=(
                int(data["last_exit_code"]) if data.get("last_exit_code") is not None else None
            ),
            last_run_id=data.get("last_run_id"),
            supervisor_pid=supervisor_pid if isinstance(supervisor_pid, int) else None,
            heartbeat_at=heartbeat_at,
        )
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        return WorkerHealth(
            lane=lane,
            supervisor_alive=False,
            last_started_at=None,
            last_finished_at=None,
            last_success_at=None,
            last_status=None,
            last_exit_code=None,
            last_run_id=None,
            supervisor_pid=None,
            heartbeat_at=None,
        )


class OneShotWorkerSupervisor:
    """Run one allowlisted child command, enforce a wall timeout, and record health."""

    def __init__(self, config: SupervisorConfig) -> None:
        self._config = config

    def run(self, command: Sequence[str], *, correlation_id: str | None = None) -> SupervisorResult:
        if isinstance(command, (str, bytes)) or not command:
            raise ValueError("worker command must be a non-empty argument sequence")
        if any(not isinstance(arg, str) or not arg for arg in command):
            raise ValueError("worker command arguments must be non-empty strings")
        correlation = correlation_id or str(uuid4())
        if not isinstance(correlation, str) or not correlation.strip() or len(correlation) > 160:
            raise ValueError("worker correlation id is invalid")

        started_at = _utc_now()
        start_monotonic = time.monotonic()
        if os.name != "posix" or not hasattr(os, "killpg"):
            finished_at = _utc_now()
            return SupervisorResult(
                lane=self._config.lane,
                run_id=str(uuid4()),
                status=InvocationStatus.PROCESS_FAILURE,
                exit_code=int(WorkerExitCode.PROCESS_FAILURE),
                started_at=started_at,
                finished_at=finished_at,
                duration_ms=max(0, int((time.monotonic() - start_monotonic) * 1000)),
                child_pid=None,
                child_return_code=None,
                correlation_id=correlation,
                reason_code="UNSUPPORTED_PROCESS_TREE_CONTAINMENT",
            )

        # Acquire before reading or writing state, and retain through child completion.
        with _exclusive_lane_lock(self._config.state_file):
            return self._run_locked(
                command,
                correlation=correlation,
                started_at=started_at,
                start_monotonic=start_monotonic,
            )

    def _run_locked(
        self,
        command: Sequence[str],
        *,
        correlation: str,
        started_at: datetime,
        start_monotonic: float,
    ) -> SupervisorResult:
        run_id = str(uuid4())
        previous = read_worker_health(self._config.state_file, lane=self._config.lane)
        supervisor_pid = os.getpid()
        self._write_running_state(supervisor_pid, run_id, started_at, previous, _utc_now())

        child: subprocess.Popen[bytes] | None = None
        output = bytearray()
        output_overflow = threading.Event()
        reader: threading.Thread | None = None
        status = InvocationStatus.PROCESS_FAILURE
        reason_code: str | None = None
        child_return_code: int | None = None

        try:
            inherited_environment = {
                key: value
                for key, value in os.environ.items()
                if key in self._config.environment_allowlist
            }
            child = subprocess.Popen(
                list(command),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=False,
                close_fds=True,
                shell=False,
                env=inherited_environment,
                start_new_session=True,
            )
            assert child.stdout is not None
            reader = threading.Thread(
                target=self._read_bounded_output,
                args=(child.stdout, output, output_overflow),
                name=f"relayx-{self._config.lane}-stdout",
                daemon=True,
            )
            reader.start()
            deadline = start_monotonic + self._config.timeout_seconds
            next_heartbeat = time.monotonic() + self._config.heartbeat_interval_seconds

            while child.poll() is None:
                if output_overflow.is_set():
                    terminated = self._terminate_process_group(child)
                    child_return_code = child.returncode
                    status = InvocationStatus.PROCESS_FAILURE
                    reason_code = (
                        "OUTPUT_LIMIT_EXCEEDED"
                        if terminated
                        else "PROCESS_TREE_TERMINATION_FAILED"
                    )
                    break
                now = time.monotonic()
                if now >= deadline:
                    terminated = self._terminate_process_group(child)
                    child_return_code = child.returncode
                    status = (
                        InvocationStatus.TIMED_OUT
                        if terminated
                        else InvocationStatus.PROCESS_FAILURE
                    )
                    reason_code = (
                        "INVOCATION_TIMEOUT"
                        if terminated
                        else "PROCESS_TREE_TERMINATION_FAILED"
                    )
                    break
                if now >= next_heartbeat:
                    self._write_running_state(
                        supervisor_pid, run_id, started_at, previous, _utc_now()
                    )
                    next_heartbeat = now + self._config.heartbeat_interval_seconds
                time.sleep(min(0.05, max(0.005, deadline - now)))

            if reason_code is None:
                child_return_code = child.wait()
                assert reader is not None
                reader.join(timeout=self._config.terminate_grace_seconds)
                if reader.is_alive():
                    # The leader has exited; target its original PGID so descendants
                    # retaining stdout are still signalled and escalated.
                    terminated = self._terminate_process_group(child)
                    reader.join(timeout=max(1.0, self._config.terminate_grace_seconds))
                    status = InvocationStatus.PROCESS_FAILURE
                    reason_code = (
                        "DESCENDANT_PROCESS_REMAINS"
                        if terminated and not reader.is_alive()
                        else "PROCESS_TREE_TERMINATION_FAILED"
                    )
                elif output_overflow.is_set():
                    status = InvocationStatus.PROCESS_FAILURE
                    reason_code = "OUTPUT_LIMIT_EXCEEDED"
                else:
                    status, reason_code = self._parse_child_result(
                        bytes(output), child_return_code
                    )
        except KeyboardInterrupt:
            terminated = child is None or self._terminate_process_group(child)
            if child is not None:
                child_return_code = child.returncode
            status = (
                InvocationStatus.INTERRUPTED
                if terminated
                else InvocationStatus.PROCESS_FAILURE
            )
            reason_code = (
                "OPERATOR_SHUTDOWN"
                if terminated
                else "PROCESS_TREE_TERMINATION_FAILED"
            )
        except OSError:
            if child is not None:
                self._terminate_process_group(child)
                child_return_code = child.returncode
            status = InvocationStatus.PROCESS_FAILURE
            reason_code = "CHILD_START_FAILED"
        finally:
            if reader is not None and reader.is_alive():
                if child is not None:
                    self._terminate_process_group(child)
                reader.join(timeout=max(1.0, self._config.terminate_grace_seconds))
            if child is not None and child.stdout is not None:
                child.stdout.close()

        finished_at = _utc_now()
        result = SupervisorResult(
            lane=self._config.lane,
            run_id=run_id,
            status=status,
            exit_code=int(_EXIT_CODES[status]),
            started_at=started_at,
            finished_at=finished_at,
            duration_ms=max(0, int((time.monotonic() - start_monotonic) * 1000)),
            child_pid=child.pid if child else None,
            child_return_code=child_return_code,
            correlation_id=correlation,
            reason_code=reason_code,
        )
        self._write_finished_state(result, previous)
        return result

    def _read_bounded_output(
        self,
        stream: BinaryIO,
        output: bytearray,
        overflow: threading.Event,
    ) -> None:
        while True:
            chunk = os.read(stream.fileno(), 4096)
            if not chunk:
                return
            if len(output) + len(chunk) > self._config.max_output_bytes:
                overflow.set()
                return
            output.extend(chunk)

    @staticmethod
    def _group_exists(process_group_id: int) -> bool:
        try:
            os.killpg(process_group_id, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True

    @classmethod
    def _wait_for_group_exit(cls, child: subprocess.Popen[bytes], timeout: float) -> bool:
        deadline = time.monotonic() + max(0.0, timeout)
        while True:
            child.poll()  # Reap the leader; otherwise its zombie keeps the PGID visible.
            if not cls._group_exists(child.pid):
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.02)

    def _terminate_process_group(self, child: subprocess.Popen[bytes]) -> bool:
        """Signal the original process group even after the group leader has exited."""
        process_group_id = child.pid
        try:
            os.killpg(process_group_id, signal.SIGTERM)
        except ProcessLookupError:
            pass
        if not self._wait_for_group_exit(child, self._config.terminate_grace_seconds):
            try:
                os.killpg(process_group_id, signal.SIGKILL)
            except ProcessLookupError:
                pass
            self._wait_for_group_exit(
                child, max(1.0, self._config.terminate_grace_seconds)
            )
        try:
            child.wait(timeout=max(1.0, self._config.terminate_grace_seconds))
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process_group_id, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                child.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                return False
        return not self._group_exists(process_group_id)

    def _parse_child_result(
        self, output: bytes, child_return_code: int | None
    ) -> tuple[InvocationStatus, str | None]:
        if not output.strip():
            return InvocationStatus.PROCESS_FAILURE, "MISSING_RESULT_ENVELOPE"
        try:
            text = output.decode("utf-8", errors="strict")
            envelope = json.loads(text.strip().splitlines()[-1])
            if not isinstance(envelope, dict):
                raise ValueError("result envelope must be a JSON object")
            status = InvocationStatus(envelope["status"])
            reason_code = self._safe_reason(envelope.get("reason_code"))
            completed_at_value = envelope.get("completed_at")
            if not isinstance(completed_at_value, str):
                raise ValueError("completed_at must be an ISO timestamp")
            completed_at = datetime.fromisoformat(completed_at_value)
            if child_return_code != _EXIT_CODES[status]:
                raise ValueError("child exit code does not match result envelope")
            InvocationResult(
                status=status,
                operation_id=envelope.get("operation_id"),
                completed_at=completed_at,
                processed_count=envelope.get("processed_count", 0),
                correlation_id=self._safe_reason(envelope.get("correlation_id")),
                reason_code=reason_code,
            )
            return status, reason_code
        except (ValueError, TypeError, KeyError, UnicodeDecodeError, json.JSONDecodeError):
            return InvocationStatus.PROCESS_FAILURE, "INVALID_RESULT_ENVELOPE"

    def _write_running_state(
        self,
        supervisor_pid: int,
        run_id: str,
        started_at: datetime,
        previous: WorkerHealth,
        heartbeat_at: datetime,
    ) -> None:
        _atomic_write_json(
            self._config.state_file,
            {
                "schema_version": 1,
                "lane": self._config.lane,
                "supervisor_alive": True,
                "supervisor_pid": supervisor_pid,
                "heartbeat_at": _json_timestamp(heartbeat_at),
                "heartbeat_stale_after_seconds": self._config.heartbeat_stale_after_seconds,
                "last_started_at": _json_timestamp(started_at),
                "last_finished_at": _json_timestamp(previous.last_finished_at),
                "last_success_at": _json_timestamp(previous.last_success_at),
                "last_status": previous.last_status.value if previous.last_status else None,
                "last_exit_code": previous.last_exit_code,
                "last_run_id": run_id,
            },
        )

    def _write_finished_state(self, result: SupervisorResult, previous: WorkerHealth) -> None:
        _atomic_write_json(
            self._config.state_file,
            {
                "schema_version": 1,
                "lane": self._config.lane,
                "supervisor_alive": False,
                "supervisor_pid": None,
                "heartbeat_at": None,
                "heartbeat_stale_after_seconds": self._config.heartbeat_stale_after_seconds,
                "last_started_at": _json_timestamp(result.started_at),
                "last_finished_at": _json_timestamp(result.finished_at),
                "last_success_at": _json_timestamp(
                    result.finished_at
                    if result.status in {InvocationStatus.SUCCEEDED, InvocationStatus.NO_WORK}
                    else previous.last_success_at
                ),
                "last_status": result.status.value,
                "last_exit_code": result.exit_code,
                "last_run_id": result.run_id,
            },
        )

    def health(self) -> WorkerHealth:
        """Liveness/readiness facts are distinct from last successful work."""
        return read_worker_health(self._config.state_file, lane=self._config.lane)

    def _terminate(self, child: subprocess.Popen[str]) -> None:
        if child.poll() is not None:
            return
        try:
            if os.name == "nt":
                child.terminate()
            else:
                os.killpg(child.pid, signal.SIGTERM)
            child.wait(timeout=self._config.terminate_grace_seconds)
        except subprocess.TimeoutExpired:
            try:
                if os.name == "nt":
                    child.kill()
                else:
                    os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait()
        except ProcessLookupError:
            pass
        finally:
            child.communicate()

    @staticmethod
    def _safe_reason(value: object) -> str | None:
        if not isinstance(value, str) or not value:
            return None
        if len(value) > 160 or any(ord(character) < 32 for character in value):
            return None
        return value


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.core.worker_runtime")
    commands = parser.add_subparsers(dest="subcommand", required=True)
    health_parser = commands.add_parser("health")
    health_parser.add_argument("--lane", required=True)
    health_parser.add_argument("--state-file", type=Path, required=True)
    run_parser = commands.add_parser("run-once")
    run_parser.add_argument("--lane", required=True)
    run_parser.add_argument("--state-file", type=Path, required=True)
    run_parser.add_argument("--timeout-seconds", type=float, default=60.0)
    run_parser.add_argument("--terminate-grace-seconds", type=float, default=5.0)
    run_parser.add_argument("--correlation-id", default=None)
    run_parser.add_argument("child_command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)

    if args.subcommand == "health":
        health = read_worker_health(args.state_file, lane=args.lane)
        print(
            json.dumps(
                {
                    "lane": health.lane,
                    "supervisor_alive": health.supervisor_alive,
                    "last_started_at": _json_timestamp(health.last_started_at),
                    "last_finished_at": _json_timestamp(health.last_finished_at),
                    "last_success_at": _json_timestamp(health.last_success_at),
                    "last_status": health.last_status.value if health.last_status else None,
                    "last_exit_code": health.last_exit_code,
                    "last_run_id": health.last_run_id,
                },
                sort_keys=True,
                separators=(",", ":"),
            )
        )
        return 0

    command = args.child_command
    if not command:
        parser.error("run-once requires a command after --")
    if command[0] == "--":
        command = command[1:]
    if not command:
        parser.error("run-once requires a command after --")
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig(
            lane=args.lane,
            state_file=args.state_file,
            timeout_seconds=args.timeout_seconds,
            terminate_grace_seconds=args.terminate_grace_seconds,
        )
    )
    previous_handlers = {}

    def request_shutdown(signum, _frame):
        raise KeyboardInterrupt(f"signal {signum}")

    for signum in (signal.SIGINT, signal.SIGTERM):
        previous_handlers[signum] = signal.getsignal(signum)
        signal.signal(signum, request_shutdown)
    try:
        try:
            result = supervisor.run(command, correlation_id=args.correlation_id)
        except WorkerLaneAlreadyRunningError:
            return int(WorkerExitCode.PROCESS_FAILURE)
    finally:
        for signum, handler in previous_handlers.items():
            signal.signal(signum, handler)
    print(
        json.dumps(
            {
                "lane": result.lane,
                "run_id": result.run_id,
                "status": result.status.value,
                "exit_code": result.exit_code,
                "started_at": _json_timestamp(result.started_at),
                "finished_at": _json_timestamp(result.finished_at),
                "duration_ms": result.duration_ms,
                "child_pid": result.child_pid,
                "child_return_code": result.child_return_code,
                "correlation_id": result.correlation_id,
                "reason_code": result.reason_code,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
    )
    return result.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
