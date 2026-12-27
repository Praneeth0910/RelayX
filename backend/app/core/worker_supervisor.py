"""Supervised, bounded one-shot worker process primitives.

This module deliberately does not construct databases, provider clients, interpreters,
executors, or schedulers. It supervises a separately configured invocation command.
A child exit is a process observation, not proof that a claimed business operation
committed; business success must be emitted explicitly in the result envelope by
the adapter only after its durable operation has completed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import IntEnum, StrEnum
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4

if os.name == "nt":
    import ctypes
    import msvcrt
    from ctypes import wintypes
else:
    import fcntl

MAX_STDOUT_BYTES = 64 * 1024
_READ_CHUNK_BYTES = 4096
_POST_KILL_WAIT_SECONDS = 2.0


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
    control_directory: Path | None = None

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
        if self.control_directory is not None and not isinstance(self.control_directory, Path):
            raise ValueError("worker control_directory must be a Path")
        if not isinstance(self.environment_allowlist, tuple) or any(
            not isinstance(key, str) or not key or len(key) > 128
            for key in self.environment_allowlist
        ):
            raise ValueError("worker environment allowlist is invalid")
        if len(self.environment_allowlist) != len(set(self.environment_allowlist)):
            raise ValueError("worker environment allowlist contains duplicates")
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
    run_in_progress: bool = False
    launch_committed: bool = False
    child_pid: int | None = None
    process_group_id: int | None = None
    child_start_ticks: int | None = None
    last_interrupted_run_id: str | None = None
    last_interrupted_at: datetime | None = None
    recovery_required: bool = False
    last_unknown_outcome_run_id: str | None = None
    last_unknown_outcome_at: datetime | None = None
    global_stop_requested: bool = False
    lane_stop_requested: bool = False
    operator_stop_state_unavailable: bool = False


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _fsync_directory(directory: Path) -> None:
    """Persist directory-entry changes on POSIX after atomic rename/unlink."""
    if os.name == "nt":
        return
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    descriptor = os.open(directory, flags)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _default_control_directory(state_file: Path) -> Path:
    return state_file.parent / ".relayx-controls"


def _operator_stop_paths(control_directory: Path, lane: str) -> tuple[Path, Path]:
    lane_key = hashlib.sha256(lane.encode("utf-8")).hexdigest()[:24]
    return (
        control_directory / "GLOBAL.stop",
        control_directory / f"LANE-{lane_key}.stop",
    )


def _ensure_operator_control_directory(control_directory: Path) -> None:
    """Provision and validate a private control directory before any worker launch."""
    try:
        control_directory.lstat()
        existed = True
    except FileNotFoundError:
        existed = False
    control_directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    mode = control_directory.lstat().st_mode
    if stat.S_ISLNK(mode) or not stat.S_ISDIR(mode):
        raise OSError("worker operator-control directory is not a real directory")
    if os.name != "nt" and mode & 0o077:
        raise OSError("worker operator-control directory permissions must be 0700")
    if not existed:
        _fsync_directory(control_directory.parent)


def _read_operator_stop_state(path: Path, *, scope: str) -> tuple[bool, int]:
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return False, 0
    if not stat.S_ISREG(mode):
        raise OSError(f"worker operator stop state is not a regular file: {path.name}")
    if os.name != "nt" and mode & 0o077:
        raise OSError(f"worker operator stop state permissions must be 0600: {path.name}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError) as exc:
        raise OSError(f"worker operator stop state is unreadable: {path.name}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != 1 or data.get("scope") != scope:
        raise OSError(f"worker operator stop state has an invalid schema: {path.name}")
    stopped = data.get("stopped")
    generation = data.get("stop_generation")
    if (
        not isinstance(stopped, bool)
        or isinstance(generation, bool)
        or not isinstance(generation, int)
        or generation < 0
    ):
        raise OSError(f"worker operator stop state has invalid values: {path.name}")
    return stopped, generation


def _operator_stop_snapshot(
    control_directory: Path,
    lane: str,
) -> tuple[bool, int, bool, int]:
    try:
        directory_mode = control_directory.lstat().st_mode
    except FileNotFoundError as exc:
        raise OSError("worker operator-control directory is unavailable") from exc
    if stat.S_ISLNK(directory_mode) or not stat.S_ISDIR(directory_mode):
        raise OSError("worker operator-control directory is not a real directory")
    if os.name != "nt" and directory_mode & 0o077:
        raise OSError("worker operator-control directory permissions must be 0700")
    global_path, lane_path = _operator_stop_paths(control_directory, lane)
    global_stop, global_generation = _read_operator_stop_state(
        global_path,
        scope="GLOBAL",
    )
    lane_stop, lane_generation = _read_operator_stop_state(lane_path, scope="LANE")
    return global_stop, global_generation, lane_stop, lane_generation


def _operator_stop_flags(
    control_directory: Path,
    lane: str,
) -> tuple[bool, bool]:
    global_stop, _, lane_stop, _ = _operator_stop_snapshot(control_directory, lane)
    return global_stop, lane_stop


def _operator_stop_scope(
    control_directory: Path,
    lane: str,
) -> str | None:
    global_stop, lane_stop = _operator_stop_flags(control_directory, lane)
    if global_stop:
        return "GLOBAL"
    if lane_stop:
        return "LANE"
    return None


def _operator_stop_since(
    control_directory: Path,
    lane: str,
    baseline: tuple[bool, int, bool, int],
) -> str | None:
    """Detect active stops and stop generations created after this run began."""
    global_stop, global_generation, lane_stop, lane_generation = _operator_stop_snapshot(
        control_directory,
        lane,
    )
    if global_stop or global_generation > baseline[1]:
        return "GLOBAL"
    if lane_stop or lane_generation > baseline[3]:
        return "LANE"
    if global_generation < baseline[1] or lane_generation < baseline[3]:
        raise OSError("worker operator stop generation moved backwards")
    return None


def _operator_control_target(
    control_directory: Path,
    *,
    lane: str | None,
    global_scope: bool,
) -> tuple[Path, str]:
    return (
        (control_directory / "GLOBAL.stop", "GLOBAL")
        if global_scope
        else (_operator_stop_paths(control_directory, lane)[1], "LANE")
    )


def set_operator_stop(
    control_directory: Path,
    *,
    lane: str | None = None,
    global_scope: bool = False,
    reason: str = "operator-requested",
) -> bool:
    """Persist a host-local stop and advance its generation exactly once."""
    if not isinstance(control_directory, Path):
        raise ValueError("worker operator-control directory must be a Path")
    if global_scope == (lane is not None):
        raise ValueError("select exactly one of global_scope or lane")
    if lane is not None and (not lane.strip() or len(lane) > 64):
        raise ValueError("worker lane must contain 1 to 64 characters")
    if (
        not isinstance(reason, str)
        or not reason.strip()
        or len(reason) > 160
        or any(ord(character) < 32 for character in reason)
    ):
        raise ValueError("operator stop reason is invalid")

    _ensure_operator_control_directory(control_directory)
    target, scope = _operator_control_target(
        control_directory,
        lane=lane,
        global_scope=global_scope,
    )
    with _exclusive_control_lock(control_directory / ".operator-control"):
        stopped, generation = _read_operator_stop_state(target, scope=scope)
        if stopped:
            return False
        _atomic_write_json(
            target,
            {
                "schema_version": 1,
                "scope": scope,
                "stopped": True,
                "stop_generation": generation + 1,
                "requested_at": _json_timestamp(_utc_now()),
                "reason": reason,
                "resumed_at": None,
            },
        )
    return True


def clear_operator_stop(
    control_directory: Path,
    *,
    lane: str | None = None,
    global_scope: bool = False,
) -> bool:
    """Resume future invocations without erasing stop generations seen by live runs."""
    if not isinstance(control_directory, Path):
        raise ValueError("worker operator-control directory must be a Path")
    if global_scope == (lane is not None):
        raise ValueError("select exactly one of global_scope or lane")
    if lane is not None and (not lane.strip() or len(lane) > 64):
        raise ValueError("worker lane must contain 1 to 64 characters")

    try:
        directory_mode = control_directory.lstat().st_mode
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(directory_mode) or not stat.S_ISDIR(directory_mode):
        raise OSError("worker operator-control directory is not a real directory")
    if os.name != "nt" and directory_mode & 0o077:
        raise OSError("worker operator-control directory permissions must be 0700")
    target, scope = _operator_control_target(
        control_directory,
        lane=lane,
        global_scope=global_scope,
    )
    with _exclusive_control_lock(control_directory / ".operator-control"):
        stopped, generation = _read_operator_stop_state(target, scope=scope)
        if not stopped:
            return False
        _atomic_write_json(
            target,
            {
                "schema_version": 1,
                "scope": scope,
                "stopped": False,
                "stop_generation": generation,
                "requested_at": None,
                "reason": "operator-resumed",
                "resumed_at": _json_timestamp(_utc_now()),
            },
        )
    return True


class WorkerAlreadyRunningError(RuntimeError):
    """A different process already owns the lane's state-file lock."""


_LANE_THREAD_LOCKS: dict[str, threading.Lock] = {}
_LANE_THREAD_LOCKS_GUARD = threading.Lock()


@contextmanager
def _exclusive_state_lock(path: Path):
    """Hold in-process and cross-process non-blocking locks for one lane."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path = path.resolve()
    lock_key = os.fspath(path)
    with _LANE_THREAD_LOCKS_GUARD:
        thread_lock = _LANE_THREAD_LOCKS.setdefault(lock_key, threading.Lock())
    if not thread_lock.acquire(blocking=False):
        raise WorkerAlreadyRunningError("another in-process invocation owns this worker lane")
    try:
        lock_path = path.with_name(f"{path.name}.lock")
        with lock_path.open("a+b") as handle:
            if os.name == "nt":
                handle.seek(0, os.SEEK_END)
                if handle.tell() == 0:
                    handle.write(b"x")
                    handle.flush()
                handle.seek(0)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError as exc:
                    raise WorkerAlreadyRunningError from exc
            else:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError as exc:
                    raise WorkerAlreadyRunningError from exc
            try:
                yield
            finally:
                if os.name == "nt":
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        thread_lock.release()


@contextmanager
def _exclusive_control_lock(path: Path):
    """Serialize stop/resume and final GO release using a blocking host lock."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path = path.resolve()
    lock_key = os.fspath(path)
    with _LANE_THREAD_LOCKS_GUARD:
        thread_lock = _LANE_THREAD_LOCKS.setdefault(lock_key, threading.Lock())
    thread_lock.acquire()
    try:
        lock_path = path.with_name(f"{path.name}.lock")
        with lock_path.open("a+b") as handle:
            if os.name == "nt":
                handle.seek(0, os.SEEK_END)
                if handle.tell() == 0:
                    handle.write(b"x")
                    handle.flush()
                while True:
                    handle.seek(0)
                    try:
                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        time.sleep(0.02)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                if os.name == "nt":
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        thread_lock.release()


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
        if os.name == "nt":
            # Windows readers may briefly hold the destination without
            # FILE_SHARE_DELETE while polling health. Retry only transient
            # sharing/permission failures, with a bounded total wait.
            for attempt in range(20):
                try:
                    os.replace(temporary_name, path)
                    break
                except PermissionError:
                    if attempt == 19:
                        raise
                    time.sleep(0.01 * min(attempt + 1, 10))
        else:
            os.replace(temporary_name, path)
        _fsync_directory(path.parent)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def _capture_stdout(
    stream: BinaryIO,
    output: bytearray,
    overflow: threading.Event,
    finished: threading.Event,
) -> None:
    """Drain child output while retaining at most MAX_STDOUT_BYTES."""
    try:
        while True:
            chunk = stream.read(_READ_CHUNK_BYTES)
            if not chunk:
                break
            available = MAX_STDOUT_BYTES - len(output)
            if available > 0:
                output.extend(chunk[:available])
            if len(chunk) > available:
                overflow.set()
    except (OSError, ValueError):
        pass
    finally:
        finished.set()


def _process_group_exists(pgid: int, child: subprocess.Popen[bytes]) -> bool:
    child.poll()
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _wait_for_process_group_exit(pgid: int, timeout: float, child: subprocess.Popen[bytes]) -> bool:
    deadline = time.monotonic() + max(0.0, timeout)
    while time.monotonic() < deadline:
        if not _process_group_exists(pgid, child):
            return True
        time.sleep(0.02)
    return not _process_group_exists(pgid, child)


_WINDOWS_BOOTSTRAP_CODE = """\
import json
import subprocess
import sys
from datetime import datetime, timezone

command = json.loads(sys.argv[1])
if sys.stdin.buffer.read(1) != b"G":
    raise SystemExit(50)
try:
    worker = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=sys.stdout.buffer,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        shell=False,
    )
except OSError:
    failure = {
        "status": "PROCESS_FAILURE",
        "operation_id": "worker-bootstrap",
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "processed_count": 0,
        "reason_code": "CHILD_START_FAILED",
    }
    sys.stdout.write(json.dumps(failure) + "\\n")
    sys.stdout.flush()
    raise SystemExit(50)
raise SystemExit(worker.wait())
"""


_POSIX_BOOTSTRAP_CODE = """\
import ctypes
import errno
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

command = json.loads(sys.argv[1])
expected_parent_pid = int(sys.argv[2])
terminate_grace_seconds = float(sys.argv[3])

# Linux PR_SET_PDEATHSIG closes the hard-parent-death window. The parent PID
# check covers the race where the supervisor dies immediately before prctl.
libc = ctypes.CDLL(None, use_errno=True)
if libc.prctl(1, signal.SIGTERM, 0, 0, 0) != 0:
    raise OSError(ctypes.get_errno(), "prctl(PR_SET_PDEATHSIG) failed")
if os.getppid() != expected_parent_pid:
    os._exit(128 + signal.SIGTERM)

# Keep all descendants in the supervisor's recorded process group. A process
# can call setpgid(0, 0) without setsid(), which is enough to escape killpg on
# the original group. Install an inherited seccomp filter before GO is released.
machine = os.uname().machine.lower()
if machine in ("x86_64", "amd64"):
    audit_arch = 0xC000003E  # AUDIT_ARCH_X86_64
    base_syscalls = (109, 112, 272, 308)  # setpgid, setsid, unshare, setns
    # x32 uses the x86_64 audit architecture plus __X32_SYSCALL_BIT.
    blocked_syscalls = base_syscalls + tuple(0x40000000 | number for number in base_syscalls)
elif machine in ("aarch64", "arm64"):
    audit_arch = 0xC00000B7  # AUDIT_ARCH_AARCH64
    blocked_syscalls = (154, 157, 97, 268)
else:
    raise RuntimeError("unsupported Linux architecture for process containment")

class SockFilter(ctypes.Structure):
    _fields_ = [
        ("code", ctypes.c_ushort),
        ("jt", ctypes.c_ubyte),
        ("jf", ctypes.c_ubyte),
        ("k", ctypes.c_uint),
    ]

class SockFprog(ctypes.Structure):
    _fields_ = [
        ("length", ctypes.c_ushort),
        ("filters", ctypes.POINTER(SockFilter)),
    ]

# Validate seccomp_data.arch before interpreting syscall numbers. This kills
# compat ABIs rather than applying the native syscall table to another ABI.
instructions = [
    SockFilter(0x20, 0, 0, 4),  # BPF_LD | BPF_W | BPF_ABS: seccomp_data.arch
    SockFilter(0x15, 1, 0, audit_arch),  # BPF_JEQ: skip KILL_PROCESS for supported ABI
    SockFilter(0x06, 0, 0, 0x80000000),  # SECCOMP_RET_KILL_PROCESS on ABI mismatch
    SockFilter(0x20, 0, 0, 0),  # BPF_LD | BPF_W | BPF_ABS: seccomp_data.nr
]
for syscall_number in blocked_syscalls:
    instructions.append(SockFilter(0x15, 0, 1, syscall_number))
    instructions.append(SockFilter(0x06, 0, 0, 0x00050000 | errno.EPERM))
instructions.append(SockFilter(0x06, 0, 0, 0x7FFF0000))  # SECCOMP_RET_ALLOW
filter_array = (SockFilter * len(instructions))(*instructions)
program = SockFprog(
    len(instructions),
    ctypes.cast(filter_array, ctypes.POINTER(SockFilter)),
)
libc.prctl.argtypes = [
    ctypes.c_int,
    ctypes.c_ulong,
    ctypes.c_void_p,
    ctypes.c_ulong,
    ctypes.c_ulong,
]
libc.prctl.restype = ctypes.c_int
if libc.prctl(38, 1, None, 0, 0) != 0:  # PR_SET_NO_NEW_PRIVS
    raise OSError(ctypes.get_errno(), "prctl(PR_SET_NO_NEW_PRIVS) failed")
if libc.prctl(22, 2, ctypes.byref(program), 0, 0) != 0:  # PR_SET_SECCOMP
    raise OSError(ctypes.get_errno(), "prctl(PR_SET_SECCOMP) failed")

worker = None

def terminate_after_parent_loss(signum, _frame):
    if worker is not None and worker.poll() is None:
        try:
            worker.send_signal(signal.SIGTERM)
        except OSError:
            pass
    deadline = time.monotonic() + terminate_grace_seconds
    while worker is not None and worker.poll() is None and time.monotonic() < deadline:
        time.sleep(0.02)
    # The bootstrap is the process-group leader. Kill the entire trusted
    # process group, including descendants that ignored SIGTERM or redirected
    # stdio. Commands must not daemonize or call setsid().
    try:
        os.killpg(os.getpgrp(), signal.SIGKILL)
    except OSError:
        pass
    os._exit(128 + signum)

signal.signal(signal.SIGTERM, terminate_after_parent_loss)

# The supervisor persists the bootstrap PID/PGID before sending GO. EOF means
# it died before releasing the command; in that case no business process starts.
if sys.stdin.buffer.read(1) != b"G":
    raise SystemExit(50)

try:
    worker = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=sys.stdout.buffer,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        shell=False,
    )
except OSError:
    failure = {
        "status": "PROCESS_FAILURE",
        "operation_id": "worker-bootstrap",
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "processed_count": 0,
        "reason_code": "CHILD_START_FAILED",
    }
    print(json.dumps(failure), flush=True)
    raise SystemExit(50)

while worker.poll() is None:
    time.sleep(0.05)
raise SystemExit(worker.returncode)
"""


if os.name == "nt":

    class _WindowsJob:
        """Kill-on-close Job Object that contains a child and its descendants."""

        def __init__(self, child: subprocess.Popen[bytes]) -> None:
            class BasicLimitInformation(ctypes.Structure):
                _fields_ = [
                    ("PerProcessUserTimeLimit", ctypes.c_longlong),
                    ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD),
                ]

            class IoCounters(ctypes.Structure):
                _fields_ = [
                    ("ReadOperationCount", ctypes.c_ulonglong),
                    ("WriteOperationCount", ctypes.c_ulonglong),
                    ("OtherOperationCount", ctypes.c_ulonglong),
                    ("ReadTransferCount", ctypes.c_ulonglong),
                    ("WriteTransferCount", ctypes.c_ulonglong),
                    ("OtherTransferCount", ctypes.c_ulonglong),
                ]

            class ExtendedLimitInformation(ctypes.Structure):
                _fields_ = [
                    ("BasicLimitInformation", BasicLimitInformation),
                    ("IoInfo", IoCounters),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t),
                ]

            class BasicAccountingInformation(ctypes.Structure):
                _fields_ = [
                    ("TotalUserTime", ctypes.c_longlong),
                    ("TotalKernelTime", ctypes.c_longlong),
                    ("ThisPeriodTotalUserTime", ctypes.c_longlong),
                    ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
                    ("TotalPageFaults", wintypes.DWORD),
                    ("TotalProcesses", wintypes.DWORD),
                    ("ActiveProcesses", wintypes.DWORD),
                    ("TotalTerminatedProcesses", wintypes.DWORD),
                ]

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
            kernel32.CreateJobObjectW.restype = wintypes.HANDLE
            kernel32.SetInformationJobObject.argtypes = [
                wintypes.HANDLE,
                ctypes.c_int,
                wintypes.LPVOID,
                wintypes.DWORD,
            ]
            kernel32.SetInformationJobObject.restype = wintypes.BOOL
            kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
            kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
            kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
            kernel32.TerminateJobObject.restype = wintypes.BOOL
            kernel32.QueryInformationJobObject.argtypes = [
                wintypes.HANDLE,
                ctypes.c_int,
                wintypes.LPVOID,
                wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD),
            ]
            kernel32.QueryInformationJobObject.restype = wintypes.BOOL
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle.restype = wintypes.BOOL

            handle = kernel32.CreateJobObjectW(None, None)
            if not handle:
                raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")
            limits = ExtendedLimitInformation()
            limits.BasicLimitInformation.LimitFlags = 0x00002000
            if not kernel32.SetInformationJobObject(
                handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)
            ):
                error = ctypes.get_last_error()
                kernel32.CloseHandle(handle)
                raise OSError(error, "SetInformationJobObject failed")
            if not kernel32.AssignProcessToJobObject(handle, wintypes.HANDLE(int(child._handle))):
                error = ctypes.get_last_error()
                kernel32.CloseHandle(handle)
                raise OSError(error, "AssignProcessToJobObject failed")
            self._handle = handle
            self._kernel32 = kernel32
            self._accounting_type = BasicAccountingInformation

        def active_processes(self) -> int:
            """Return the active process count for this Job Object."""
            information = self._accounting_type()
            if not self._kernel32.QueryInformationJobObject(
                self._handle,
                1,  # JobObjectBasicAccountingInformation
                ctypes.byref(information),
                ctypes.sizeof(information),
                None,
            ):
                raise OSError(ctypes.get_last_error(), "QueryInformationJobObject failed")
            return int(information.ActiveProcesses)

        def terminate(self, child: subprocess.Popen[bytes]) -> bool:
            return bool(self._kernel32.TerminateJobObject(self._handle, 1))

        def close(self) -> None:
            if self._handle:
                self._kernel32.CloseHandle(self._handle)
                self._handle = None
else:

    class _WindowsJob:
        """POSIX placeholder; process groups provide descendant containment."""

        def __init__(self, child: subprocess.Popen[bytes]) -> None:
            self._handle = None

        def active_processes(self) -> int:
            return 0

        def terminate(self, child: subprocess.Popen[bytes]) -> bool:
            return True

        def close(self) -> None:
            return None


def _pid_is_alive(pid: int) -> bool:
    """Check process liveness without sending a signal or terminating it."""
    if os.name == "nt":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        exit_code = wintypes.DWORD()
        try:
            return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code))) and (
                exit_code.value == 259  # STILL_ACTIVE
            )
        finally:
            kernel32.CloseHandle(handle)

    try:
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError, PermissionError):
        return False


def _linux_process_identity(pid: int) -> tuple[int, int] | None:
    """Return (process_group_id, start_ticks) from /proc without signaling the PID."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
        closing_paren = stat.rfind(")")
        if closing_paren < 0:
            return None
        fields = stat[closing_paren + 2 :].split()
        if len(fields) < 20:
            return None
        # Fields after the command start at field 3: pgrp is field 5,
        # starttime is field 22.
        return int(fields[2]), int(fields[19])
    except (OSError, ValueError, IndexError):
        return None


def _process_group_id_exists(process_group_id: int) -> bool:
    try:
        os.killpg(process_group_id, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _terminate_stale_process_group(process_group_id: int, grace_seconds: float) -> bool:
    """Reap a recorded orphaned process group before a replacement may start."""
    try:
        os.killpg(process_group_id, signal.SIGTERM)
    except ProcessLookupError:
        return True
    deadline = time.monotonic() + max(0.0, grace_seconds)
    while time.monotonic() < deadline:
        if not _process_group_id_exists(process_group_id):
            return True
        time.sleep(0.02)
    if not _process_group_id_exists(process_group_id):
        return True
    try:
        os.killpg(process_group_id, signal.SIGKILL)
    except ProcessLookupError:
        return True
    deadline = time.monotonic() + _POST_KILL_WAIT_SECONDS
    while time.monotonic() < deadline:
        if not _process_group_id_exists(process_group_id):
            return True
        time.sleep(0.02)
    return not _process_group_id_exists(process_group_id)


def read_worker_health(
    path: Path,
    *,
    lane: str,
    control_directory: Path | None = None,
) -> WorkerHealth:
    """Read durable worker state plus the current host-local operator stop flags."""
    if not isinstance(path, Path) or not isinstance(lane, str) or not lane.strip():
        raise ValueError("worker health path and lane are required")
    directory = control_directory or _default_control_directory(path)
    try:
        global_stop, lane_stop = _operator_stop_flags(directory, lane)
        stop_state_unavailable = False
    except OSError:
        global_stop, lane_stop = False, False
        stop_state_unavailable = True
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
            global_stop_requested=global_stop,
            lane_stop_requested=lane_stop,
            operator_stop_state_unavailable=stop_state_unavailable,
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError
        schema_version = data.get("schema_version")
        if schema_version not in {1, 2} or data.get("lane") != lane:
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

        def optional_pid(key: str) -> int | None:
            value = data.get(key)
            if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                return value
            return None

        heartbeat_at = parse("heartbeat_at")
        supervisor_pid = optional_pid("supervisor_pid")
        pid_alive = _pid_is_alive(supervisor_pid) if supervisor_pid is not None else False
        stale_after = data.get("heartbeat_stale_after_seconds", 5.0)
        heartbeat_fresh = (
            isinstance(stale_after, (int, float))
            and not isinstance(stale_after, bool)
            and heartbeat_at is not None
            and 0 <= (_utc_now() - heartbeat_at).total_seconds() <= stale_after
        )
        supervisor_alive = data.get("supervisor_alive") is True and pid_alive and heartbeat_fresh
        run_in_progress = data.get("run_in_progress") is True
        launch_committed = data.get("launch_committed") is True
        recovery_required = data.get("recovery_required") is True
        if schema_version == 1 and data.get("supervisor_alive") is True and not supervisor_alive:
            # Legacy in-flight records have no child identity. Treat the old
            # launch as possibly committed; recovery must fail closed.
            run_in_progress = True
            launch_committed = True
        return WorkerHealth(
            lane=lane,
            supervisor_alive=supervisor_alive,
            last_started_at=parse("last_started_at"),
            last_finished_at=parse("last_finished_at"),
            last_success_at=parse("last_success_at"),
            last_status=last_status,
            last_exit_code=(
                int(data["last_exit_code"]) if data.get("last_exit_code") is not None else None
            ),
            last_run_id=data.get("last_run_id"),
            supervisor_pid=supervisor_pid,
            heartbeat_at=heartbeat_at,
            run_in_progress=run_in_progress,
            launch_committed=launch_committed,
            child_pid=optional_pid("child_pid"),
            process_group_id=optional_pid("process_group_id"),
            child_start_ticks=(
                int(data["child_start_ticks"])
                if isinstance(data.get("child_start_ticks"), int)
                and not isinstance(data.get("child_start_ticks"), bool)
                else None
            ),
            last_interrupted_run_id=data.get("last_interrupted_run_id"),
            last_interrupted_at=parse("last_interrupted_at"),
            recovery_required=recovery_required,
            last_unknown_outcome_run_id=data.get("last_unknown_outcome_run_id"),
            last_unknown_outcome_at=parse("last_unknown_outcome_at"),
            global_stop_requested=global_stop,
            lane_stop_requested=lane_stop,
            operator_stop_state_unavailable=stop_state_unavailable,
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
            global_stop_requested=global_stop,
            lane_stop_requested=lane_stop,
            operator_stop_state_unavailable=True,
        )


class OneShotWorkerSupervisor:
    """Run one caller-supplied child command, enforce a timeout, and record health."""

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
        if os.name != "nt" and sys.platform != "linux":
            now = _utc_now()
            return SupervisorResult(
                lane=self._config.lane,
                run_id=str(uuid4()),
                status=InvocationStatus.PROCESS_FAILURE,
                exit_code=int(WorkerExitCode.PROCESS_FAILURE),
                started_at=now,
                finished_at=now,
                duration_ms=0,
                child_pid=None,
                child_return_code=None,
                correlation_id=correlation,
                reason_code="UNSUPPORTED_PARENT_DEATH_CONTAINMENT",
            )

        try:
            with _exclusive_state_lock(self._config.state_file):
                return self._run_locked(list(command), correlation)
        except WorkerAlreadyRunningError:
            now = _utc_now()
            return SupervisorResult(
                lane=self._config.lane,
                run_id=str(uuid4()),
                status=InvocationStatus.PROCESS_FAILURE,
                exit_code=int(WorkerExitCode.PROCESS_FAILURE),
                started_at=now,
                finished_at=now,
                duration_ms=0,
                child_pid=None,
                child_return_code=None,
                correlation_id=correlation,
                reason_code="WORKER_ALREADY_RUNNING",
            )
        except OSError:
            now = _utc_now()
            return SupervisorResult(
                lane=self._config.lane,
                run_id=str(uuid4()),
                status=InvocationStatus.PROCESS_FAILURE,
                exit_code=int(WorkerExitCode.PROCESS_FAILURE),
                started_at=now,
                finished_at=now,
                duration_ms=0,
                child_pid=None,
                child_return_code=None,
                correlation_id=correlation,
                reason_code="STATE_LOCK_FAILED",
            )

    def _run_locked(self, command: list[str], correlation: str) -> SupervisorResult:
        started_at = _utc_now()
        run_id = str(uuid4())
        start_monotonic = time.monotonic()
        _ensure_operator_control_directory(self._control_directory)
        operator_stop_baseline = _operator_stop_snapshot(
            self._control_directory,
            self._config.lane,
        )
        previous = read_worker_health(
            self._config.state_file,
            lane=self._config.lane,
            control_directory=self._control_directory,
        )
        if previous.recovery_required:
            # A prior containment cleanup may itself have failed. Retry that
            # cleanup while holding the lane lock, but never clear the business
            # outcome latch or launch replacement work automatically.
            if previous.run_in_progress and previous.launch_committed:
                containment_gone = self._recover_stale_run(previous)
                self._write_unknown_outcome_state(
                    previous,
                    containment_gone=containment_gone,
                )
            finished_at = _utc_now()
            return SupervisorResult(
                lane=self._config.lane,
                run_id=str(uuid4()),
                status=InvocationStatus.UNKNOWN_OUTCOME,
                exit_code=int(WorkerExitCode.UNKNOWN_OUTCOME),
                started_at=started_at,
                finished_at=finished_at,
                duration_ms=max(0, int((time.monotonic() - start_monotonic) * 1000)),
                child_pid=previous.child_pid,
                child_return_code=None,
                correlation_id=correlation,
                reason_code="WORKER_REQUIRES_RECONCILIATION",
            )
        if previous.run_in_progress:
            containment_gone = self._recover_stale_run(previous)
            if previous.launch_committed:
                # Process cleanup proves the old process tree is gone, but it cannot
                # prove whether the business operation committed immediately before
                # the supervisor crashed. Never automatically replay this run.
                self._write_unknown_outcome_state(previous, containment_gone=containment_gone)
                finished_at = _utc_now()
                return SupervisorResult(
                    lane=self._config.lane,
                    run_id=str(uuid4()),
                    status=InvocationStatus.UNKNOWN_OUTCOME,
                    exit_code=int(WorkerExitCode.UNKNOWN_OUTCOME),
                    started_at=started_at,
                    finished_at=finished_at,
                    duration_ms=max(0, int((time.monotonic() - start_monotonic) * 1000)),
                    child_pid=previous.child_pid,
                    child_return_code=None,
                    correlation_id=correlation,
                    reason_code=(
                        "STALE_WORKER_OUTCOME_UNKNOWN"
                        if containment_gone
                        else "STALE_WORKER_CONTAINMENT_UNVERIFIED"
                    ),
                )
            if not containment_gone:
                finished_at = _utc_now()
                return SupervisorResult(
                    lane=self._config.lane,
                    run_id=str(uuid4()),
                    status=InvocationStatus.PROCESS_FAILURE,
                    exit_code=int(WorkerExitCode.PROCESS_FAILURE),
                    started_at=started_at,
                    finished_at=finished_at,
                    duration_ms=max(0, int((time.monotonic() - start_monotonic) * 1000)),
                    child_pid=previous.child_pid,
                    child_return_code=None,
                    correlation_id=correlation,
                    reason_code="STALE_WORKER_CONTAINMENT_UNVERIFIED",
                )
            # The GO token was not committed, so the business command provably
            # never started. This is the only crash case automatically retryable.
            self._write_interrupted_state(previous)
            previous = read_worker_health(
                self._config.state_file,
                lane=self._config.lane,
                control_directory=self._control_directory,
            )

        try:
            stop_scope = _operator_stop_since(
                self._control_directory,
                self._config.lane,
                operator_stop_baseline,
            )
        except OSError:
            stop_scope = "UNAVAILABLE"
        if stop_scope is not None:
            finished_at = _utc_now()
            result = SupervisorResult(
                lane=self._config.lane,
                run_id=run_id,
                status=(
                    InvocationStatus.PROCESS_FAILURE
                    if stop_scope == "UNAVAILABLE"
                    else InvocationStatus.INTERRUPTED
                ),
                exit_code=int(
                    WorkerExitCode.PROCESS_FAILURE
                    if stop_scope == "UNAVAILABLE"
                    else WorkerExitCode.INTERRUPTED
                ),
                started_at=started_at,
                finished_at=finished_at,
                duration_ms=max(0, int((time.monotonic() - start_monotonic) * 1000)),
                child_pid=None,
                child_return_code=None,
                correlation_id=correlation,
                reason_code=(
                    "OPERATOR_STOP_STATE_UNAVAILABLE"
                    if stop_scope == "UNAVAILABLE"
                    else f"OPERATOR_STOP_REQUESTED_{stop_scope}"
                ),
            )
            self._write_finished_state(
                result,
                previous,
                containment_gone=True,
                launch_committed=False,
                child_pid=None,
                process_group_id=None,
                child_start_ticks=None,
            )
            return result

        pid = os.getpid()
        heartbeat_at = _utc_now()
        self._write_running_state(pid, started_at, previous, run_id, heartbeat_at)

        child: subprocess.Popen[bytes] | None = None
        job: _WindowsJob | None = None
        reader: threading.Thread | None = None
        reader_finished = threading.Event()
        overflow = threading.Event()
        stdout_buffer = bytearray()
        status: InvocationStatus | None = None
        reason_code: str | None = None
        child_return_code: int | None = None
        launch_committed = False
        containment_gone = True
        child_pid: int | None = None
        process_group_id: int | None = None
        child_start_ticks: int | None = None
        failure_stage = "PREPARE_ENVIRONMENT"

        try:
            inherited_environment = {
                key: value
                for key, value in os.environ.items()
                if key in self._config.environment_allowlist
            }
            launch_stdin = subprocess.PIPE
            if os.name == "nt":
                # The bootstrap waits until it is inside the kill-on-close Job Object.
                # Only then does it spawn the requested worker, which inherits Job membership.
                launch_command = [
                    sys.executable,
                    "-c",
                    _WINDOWS_BOOTSTRAP_CODE,
                    json.dumps(list(command)),
                ]
            else:
                launch_command = [
                    sys.executable,
                    "-c",
                    _POSIX_BOOTSTRAP_CODE,
                    json.dumps(list(command)),
                    str(pid),
                    str(self._config.terminate_grace_seconds),
                ]
            creationflags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
            failure_stage = "BOOTSTRAP_LAUNCH"
            child = subprocess.Popen(
                launch_command,
                stdin=launch_stdin,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=False,
                bufsize=0,
                close_fds=True,
                shell=False,
                env=inherited_environment,
                start_new_session=(os.name != "nt"),
                creationflags=creationflags,
            )
            failure_stage = "PROCESS_TREE_CONTAINMENT_SETUP"
            job = _WindowsJob(child)
            containment_gone = False
            child_pid = child.pid
            process_group_id = None if os.name == "nt" else child.pid
            child_start_ticks = None
            if os.name != "nt":
                identity = _linux_process_identity(child.pid)
                if identity is None or identity[0] != child.pid:
                    raise OSError("unable to persist Linux worker process identity")
                child_start_ticks = identity[1]
            failure_stage = "CONTAINMENT_STATE_PERSIST"
            # Be conservative across an interrupted atomic state write: the GO
            # token is not sent until identity is durable, but a failed write
            # must never make a launched operation look safely retryable.
            launch_committed = True
            self._write_running_state(
                pid,
                started_at,
                previous,
                run_id,
                _utc_now(),
                child_pid=child_pid,
                process_group_id=process_group_id,
                child_start_ticks=child_start_ticks,
                launch_committed=True,
            )
            # Serialize the final stop-generation read with stop/resume and the
            # GO write. The lock release is the ordering boundary: a completed
            # stop before this point prevents launch; one after it is post-GO.
            failure_stage = "BOOTSTRAP_GO_RELEASE"
            assert child.stdin is not None
            stop_scope = None
            go_release_failed = False
            try:
                with _exclusive_control_lock(self._control_directory / ".operator-control"):
                    try:
                        stop_scope = _operator_stop_since(
                            self._control_directory,
                            self._config.lane,
                            operator_stop_baseline,
                        )
                    except OSError:
                        stop_scope = "UNAVAILABLE"
                    if stop_scope is None:
                        try:
                            child.stdin.write(b"G")
                            child.stdin.flush()
                            child.stdin.close()
                        except OSError:
                            go_release_failed = True
                            raise
            except OSError:
                if go_release_failed:
                    status = InvocationStatus.PROCESS_FAILURE
                    reason_code = "BOOTSTRAP_GO_RELEASE_FAILED"
                else:
                    stop_scope = "UNAVAILABLE"

            if go_release_failed:
                cleanup_ok = self._terminate(child, job)
                containment_gone = cleanup_ok
                child_return_code = child.poll()
                if not cleanup_ok:
                    status = InvocationStatus.PROCESS_FAILURE
                    reason_code = "PROCESS_TREE_CLEANUP_FAILED"
            elif stop_scope is not None:
                self._write_running_state(
                    pid,
                    started_at,
                    previous,
                    run_id,
                    _utc_now(),
                    child_pid=child_pid,
                    process_group_id=process_group_id,
                    child_start_ticks=child_start_ticks,
                    launch_committed=False,
                )
                launch_committed = False
                child.stdin.close()
                cleanup_ok = self._terminate(child, job)
                containment_gone = cleanup_ok
                child_return_code = child.poll()
                status = (
                    InvocationStatus.PROCESS_FAILURE
                    if stop_scope == "UNAVAILABLE" or not cleanup_ok
                    else InvocationStatus.INTERRUPTED
                )
                reason_code = (
                    "OPERATOR_STOP_STATE_UNAVAILABLE"
                    if stop_scope == "UNAVAILABLE"
                    else "PROCESS_TREE_CLEANUP_FAILED"
                    if not cleanup_ok
                    else f"OPERATOR_STOP_REQUESTED_BEFORE_GO_{stop_scope}"
                )
            else:
                # The GO byte has been flushed and stdin closed while holding the
                # control lock. Later stop events are unambiguously post-GO.
                assert child.stdout is not None
                reader = threading.Thread(
                    target=_capture_stdout,
                    args=(child.stdout, stdout_buffer, overflow, reader_finished),
                    name=f"relayx-{self._config.lane}-stdout",
                    daemon=True,
                )
                reader.start()
                failure_stage = "SUPERVISE_CHILD"

                deadline = start_monotonic + self._config.timeout_seconds
                next_heartbeat = time.monotonic()
                while child.poll() is None:
                    try:
                        stop_scope = _operator_stop_since(
                            self._control_directory,
                            self._config.lane,
                            operator_stop_baseline,
                        )
                    except OSError:
                        status = InvocationStatus.PROCESS_FAILURE
                        reason_code = "OPERATOR_STOP_STATE_UNAVAILABLE"
                        break
                    if stop_scope is not None:
                        status = InvocationStatus.INTERRUPTED
                        reason_code = f"OPERATOR_STOP_REQUESTED_{stop_scope}"
                        break
                    if overflow.is_set():
                        status = InvocationStatus.PROCESS_FAILURE
                        reason_code = "STDOUT_LIMIT_EXCEEDED"
                        break
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        status = InvocationStatus.TIMED_OUT
                        reason_code = "INVOCATION_TIMEOUT"
                        break
                    time.sleep(min(0.1, remaining))
                    monotonic_now = time.monotonic()
                    heartbeat_elapsed = monotonic_now - next_heartbeat
                    if heartbeat_elapsed >= self._config.heartbeat_interval_seconds:
                        self._write_running_state(
                            pid,
                            started_at,
                            previous,
                            run_id,
                            _utc_now(),
                            child_pid=child_pid,
                            process_group_id=process_group_id,
                            child_start_ticks=child_start_ticks,
                            launch_committed=True,
                        )
                        next_heartbeat = monotonic_now

            child_return_code = child.poll()

            # Reader EOF is not sufficient: a child may have redirected a surviving
            # descendant's stdout/stderr to DEVNULL before exiting successfully.
            if status is None:
                reader.join(timeout=max(0.1, self._config.terminate_grace_seconds))
                if not reader_finished.is_set():
                    status = InvocationStatus.PROCESS_FAILURE
                    reason_code = "PROCESS_TREE_RETAINED_STDOUT"
                elif overflow.is_set():
                    status = InvocationStatus.PROCESS_FAILURE
                    reason_code = "STDOUT_LIMIT_EXCEEDED"
                elif self._contained_processes_remain(child, job):
                    status = InvocationStatus.PROCESS_FAILURE
                    reason_code = "PROCESS_TREE_REMAINS_AFTER_LEADER_EXIT"
                else:
                    containment_gone = True

            if status is not None:
                cleanup_ok = self._terminate(child, job)
                containment_gone = cleanup_ok
                if not cleanup_ok:
                    status = InvocationStatus.PROCESS_FAILURE
                    reason_code = "PROCESS_TREE_CLEANUP_FAILED"
                if reader is not None:
                    reader.join(timeout=_POST_KILL_WAIT_SECONDS)
                child_return_code = child.poll()
            else:
                status, reason_code = self._parse_result(bytes(stdout_buffer), child_return_code)

        except KeyboardInterrupt:
            cleanup_ok = self._terminate(child, job) if child is not None else True
            containment_gone = cleanup_ok
            child_return_code = child.poll() if child is not None else None
            if cleanup_ok:
                status = InvocationStatus.INTERRUPTED
                reason_code = "OPERATOR_SHUTDOWN"
            else:
                status = InvocationStatus.PROCESS_FAILURE
                reason_code = "PROCESS_TREE_CLEANUP_FAILED"
        except OSError:
            if child is not None and os.name == "nt" and job is None:
                # The gated Windows bootstrap has not launched the target worker yet.
                try:
                    child.kill()
                    child.wait(timeout=_POST_KILL_WAIT_SECONDS)
                    cleanup_ok = True
                except (OSError, subprocess.TimeoutExpired):
                    cleanup_ok = False
            else:
                cleanup_ok = self._terminate(child, job) if child is not None else True
            containment_gone = cleanup_ok
            child_return_code = child.poll() if child is not None else None
            status = InvocationStatus.PROCESS_FAILURE
            reason_code = (
                "CHILD_START_FAILED"
                if cleanup_ok and failure_stage == "BOOTSTRAP_LAUNCH"
                else f"SUPERVISOR_SETUP_FAILED_{failure_stage}"
                if cleanup_ok
                else "PROCESS_TREE_CLEANUP_FAILED"
            )
        finally:
            if job is not None:
                job.close()
            if reader is not None and not reader_finished.is_set():
                if child is not None and child.stdout is not None:
                    try:
                        child.stdout.close()
                    except OSError:
                        pass
                reader.join(timeout=0.5)

        if status is None:
            status = InvocationStatus.PROCESS_FAILURE
            reason_code = "SUPERVISOR_DID_NOT_CLASSIFY_RESULT"
        finished_at = _utc_now()
        # A launched command without a valid, definitive outcome is never
        # automatically retryable. Process cleanup is containment, not proof
        # that a business transaction did or did not commit.
        if launch_committed and (
            not containment_gone
            or status
            in {
                InvocationStatus.TIMED_OUT,
                InvocationStatus.INTERRUPTED,
                InvocationStatus.UNKNOWN_OUTCOME,
            }
            or (status is InvocationStatus.PROCESS_FAILURE and reason_code != "CHILD_START_FAILED")
        ):
            if status is not InvocationStatus.UNKNOWN_OUTCOME:
                prior_reason = reason_code or status.value
                reason_code = f"OUTCOME_UNKNOWN_AFTER_{prior_reason}"[:160]
            elif reason_code is None:
                reason_code = "CHILD_REPORTED_UNKNOWN_OUTCOME"
            status = InvocationStatus.UNKNOWN_OUTCOME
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
        self._write_finished_state(
            result,
            previous,
            containment_gone=containment_gone,
            launch_committed=launch_committed,
            child_pid=child_pid,
            process_group_id=process_group_id,
            child_start_ticks=child_start_ticks,
        )
        return result

    def _recover_stale_run(self, previous: WorkerHealth) -> bool:
        """Prove the previous containment unit is gone before replacement work."""
        if not previous.run_in_progress:
            return True
        if previous.child_pid is None:
            # A current-schema record that died before GO cannot have started the
            # business command. A legacy record has no launch phase or PID and
            # is marked launch_committed=True by read_worker_health.
            return not previous.launch_committed and previous.process_group_id is None
        if os.name == "nt":
            # Job Object KILL_ON_JOB_CLOSE should terminate the bootstrap and all
            # descendants when the supervisor process dies. Never launch a
            # replacement while the recorded bootstrap PID is still live.
            deadline = time.monotonic() + _POST_KILL_WAIT_SECONDS
            while _pid_is_alive(previous.child_pid) and time.monotonic() < deadline:
                time.sleep(0.02)
            return not _pid_is_alive(previous.child_pid)
        if sys.platform != "linux" or previous.process_group_id is None:
            return False

        process_group_id = previous.process_group_id
        identity = _linux_process_identity(previous.child_pid)
        if identity is not None:
            if (
                identity[0] != process_group_id
                or previous.child_start_ticks is None
                or identity[1] != previous.child_start_ticks
            ):
                # PID reuse or identity mismatch: do not signal an unrelated group.
                return not _process_group_id_exists(process_group_id)
        elif not _process_group_id_exists(process_group_id):
            return True
        # When the original leader has exited but descendants remain, the PGID
        # remains reserved by that non-empty process group. Reap it before restart.
        try:
            return _terminate_stale_process_group(
                process_group_id,
                self._config.terminate_grace_seconds,
            )
        except OSError:
            return False

    def _write_interrupted_state(self, previous: WorkerHealth) -> None:
        """Persist the recovered crash as an interrupted run before replacement."""
        interrupted_at = _utc_now()
        _atomic_write_json(
            self._config.state_file,
            {
                "schema_version": 2,
                "lane": self._config.lane,
                "supervisor_alive": False,
                "supervisor_pid": None,
                "heartbeat_at": None,
                "heartbeat_stale_after_seconds": self._config.heartbeat_stale_after_seconds,
                "last_started_at": _json_timestamp(previous.last_started_at),
                "last_finished_at": _json_timestamp(interrupted_at),
                "last_success_at": _json_timestamp(previous.last_success_at),
                "last_status": InvocationStatus.INTERRUPTED.value,
                "last_exit_code": int(WorkerExitCode.INTERRUPTED),
                "last_run_id": previous.last_run_id,
                "run_in_progress": False,
                "launch_committed": False,
                "child_pid": None,
                "process_group_id": None,
                "child_start_ticks": None,
                "last_interrupted_run_id": previous.last_run_id,
                "last_interrupted_at": _json_timestamp(interrupted_at),
                "recovery_required": False,
                "last_unknown_outcome_run_id": previous.last_unknown_outcome_run_id,
                "last_unknown_outcome_at": _json_timestamp(previous.last_unknown_outcome_at),
            },
        )

    def _write_unknown_outcome_state(
        self,
        previous: WorkerHealth,
        *,
        containment_gone: bool,
    ) -> None:
        """Persist ambiguous business outcome and latch the lane for reconciliation."""
        unknown_at = _utc_now()
        _atomic_write_json(
            self._config.state_file,
            {
                "schema_version": 2,
                "lane": self._config.lane,
                "supervisor_alive": False,
                "supervisor_pid": None,
                "heartbeat_at": None,
                "heartbeat_stale_after_seconds": self._config.heartbeat_stale_after_seconds,
                "last_started_at": _json_timestamp(previous.last_started_at),
                "last_finished_at": _json_timestamp(unknown_at),
                "last_success_at": _json_timestamp(previous.last_success_at),
                "last_status": InvocationStatus.UNKNOWN_OUTCOME.value,
                "last_exit_code": int(WorkerExitCode.UNKNOWN_OUTCOME),
                "last_run_id": previous.last_run_id,
                "run_in_progress": not containment_gone,
                "launch_committed": True,
                "child_pid": None if containment_gone else previous.child_pid,
                "process_group_id": None if containment_gone else previous.process_group_id,
                "child_start_ticks": None if containment_gone else previous.child_start_ticks,
                "last_interrupted_run_id": previous.last_interrupted_run_id,
                "last_interrupted_at": _json_timestamp(previous.last_interrupted_at),
                "recovery_required": True,
                "last_unknown_outcome_run_id": previous.last_run_id,
                "last_unknown_outcome_at": _json_timestamp(unknown_at),
            },
        )

    def _write_running_state(
        self,
        pid: int,
        started_at: datetime,
        previous: WorkerHealth,
        run_id: str,
        heartbeat_at: datetime,
        *,
        child_pid: int | None = None,
        process_group_id: int | None = None,
        child_start_ticks: int | None = None,
        launch_committed: bool = False,
    ) -> None:
        _atomic_write_json(
            self._config.state_file,
            {
                "schema_version": 2,
                "lane": self._config.lane,
                "supervisor_alive": True,
                "supervisor_pid": pid,
                "heartbeat_at": _json_timestamp(heartbeat_at),
                "heartbeat_stale_after_seconds": self._config.heartbeat_stale_after_seconds,
                "last_started_at": _json_timestamp(started_at),
                "last_finished_at": _json_timestamp(previous.last_finished_at),
                "last_success_at": _json_timestamp(previous.last_success_at),
                "last_status": previous.last_status.value if previous.last_status else None,
                "last_exit_code": previous.last_exit_code,
                "last_run_id": run_id,
                "run_in_progress": True,
                "launch_committed": launch_committed,
                "child_pid": child_pid,
                "process_group_id": process_group_id,
                "child_start_ticks": child_start_ticks,
                "last_interrupted_run_id": previous.last_interrupted_run_id,
                "last_interrupted_at": _json_timestamp(previous.last_interrupted_at),
                "recovery_required": False,
                "last_unknown_outcome_run_id": previous.last_unknown_outcome_run_id,
                "last_unknown_outcome_at": _json_timestamp(previous.last_unknown_outcome_at),
            },
        )

    def _write_finished_state(
        self,
        result: SupervisorResult,
        previous: WorkerHealth,
        *,
        containment_gone: bool,
        launch_committed: bool,
        child_pid: int | None,
        process_group_id: int | None,
        child_start_ticks: int | None,
    ) -> None:
        recovery_required = result.status is InvocationStatus.UNKNOWN_OUTCOME
        _atomic_write_json(
            self._config.state_file,
            {
                "schema_version": 2,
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
                "run_in_progress": not containment_gone,
                "launch_committed": (
                    launch_committed if not containment_gone else recovery_required
                ),
                "child_pid": child_pid if not containment_gone else None,
                "process_group_id": process_group_id if not containment_gone else None,
                "child_start_ticks": child_start_ticks if not containment_gone else None,
                "last_interrupted_run_id": (
                    result.run_id
                    if result.status is InvocationStatus.INTERRUPTED
                    else previous.last_interrupted_run_id
                ),
                "last_interrupted_at": (
                    _json_timestamp(result.finished_at)
                    if result.status is InvocationStatus.INTERRUPTED
                    else _json_timestamp(previous.last_interrupted_at)
                ),
                "recovery_required": recovery_required,
                "last_unknown_outcome_run_id": (
                    result.run_id if recovery_required else previous.last_unknown_outcome_run_id
                ),
                "last_unknown_outcome_at": (
                    _json_timestamp(result.finished_at)
                    if recovery_required
                    else _json_timestamp(previous.last_unknown_outcome_at)
                ),
            },
        )

    def _parse_result(
        self, output: bytes, child_return_code: int | None
    ) -> tuple[InvocationStatus, str | None]:
        if not output.strip():
            return InvocationStatus.PROCESS_FAILURE, "MISSING_RESULT_ENVELOPE"
        try:
            envelope = json.loads(output.decode("utf-8").strip())
            if not isinstance(envelope, dict):
                raise ValueError("result envelope must be an object")
            status = InvocationStatus(envelope["status"])
            if child_return_code != int(_EXIT_CODES[status]):
                raise ValueError("child exit code does not match result envelope")
            InvocationResult(
                status=status,
                operation_id=envelope.get("operation_id", ""),
                completed_at=datetime.fromisoformat(envelope["completed_at"]),
                processed_count=envelope.get("processed_count", 0),
                correlation_id=self._safe_reason(envelope.get("correlation_id")),
                reason_code=self._safe_reason(envelope.get("reason_code")),
            )
            return status, self._safe_reason(envelope.get("reason_code"))
        except (UnicodeDecodeError, ValueError, TypeError, KeyError, json.JSONDecodeError):
            return InvocationStatus.PROCESS_FAILURE, "INVALID_RESULT_ENVELOPE"

    @property
    def _control_directory(self) -> Path:
        return self._config.control_directory or _default_control_directory(self._config.state_file)

    def health(self) -> WorkerHealth:
        """Liveness/readiness facts are distinct from last successful work."""
        return read_worker_health(
            self._config.state_file,
            lane=self._config.lane,
            control_directory=self._control_directory,
        )

    def _contained_processes_remain(
        self,
        child: subprocess.Popen[bytes],
        job: _WindowsJob | None,
    ) -> bool:
        """Check the full containment unit before accepting the leader's result."""
        if os.name == "nt":
            if job is None:
                return True
            try:
                return job.active_processes() > 0
            except OSError:
                # An unreadable Job Object count is not proof that descendants exited.
                return True
        return _process_group_exists(child.pid, child)

    def _terminate(self, child: subprocess.Popen[bytes], job: _WindowsJob | None) -> bool:
        """Terminate the complete isolated process group/job within a hard bound."""
        if os.name == "nt":
            if job is None:
                return False
            # Allow a bounded natural-exit grace window. Avoid CTRL_BREAK_EVENT:
            # console control events can escape a nested hosted-runner console group.
            try:
                child.wait(timeout=self._config.terminate_grace_seconds)
            except subprocess.TimeoutExpired:
                pass
            # Always kill the Job Object even if its leader has already exited.
            if not job.terminate(child):
                return False
            try:
                child.wait(timeout=_POST_KILL_WAIT_SECONDS)
            except subprocess.TimeoutExpired:
                return False
            deadline = time.monotonic() + _POST_KILL_WAIT_SECONDS
            while time.monotonic() < deadline:
                try:
                    if job.active_processes() == 0:
                        return True
                except OSError:
                    return False
                time.sleep(0.02)
            return False

        pgid = child.pid
        try:
            os.killpg(pgid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        if _wait_for_process_group_exit(pgid, self._config.terminate_grace_seconds, child):
            try:
                child.wait(timeout=_POST_KILL_WAIT_SECONDS)
            except subprocess.TimeoutExpired:
                return False
            return True
        try:
            os.killpg(pgid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        group_gone = _wait_for_process_group_exit(pgid, _POST_KILL_WAIT_SECONDS, child)
        try:
            child.wait(timeout=_POST_KILL_WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            return False
        return group_gone

    @staticmethod
    def _safe_reason(value: object) -> str | None:
        if not isinstance(value, str) or not value:
            return None
        if len(value) > 160 or any(ord(character) < 32 for character in value):
            return None
        return value


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.core.worker_supervisor")
    commands = parser.add_subparsers(dest="subcommand", required=True)
    health_parser = commands.add_parser("health")
    health_parser.add_argument("--lane", required=True)
    health_parser.add_argument("--state-file", type=Path, required=True)
    health_parser.add_argument("--control-directory", type=Path, default=None)
    run_parser = commands.add_parser("run-once")
    run_parser.add_argument("--lane", required=True)
    run_parser.add_argument("--state-file", type=Path, required=True)
    run_parser.add_argument("--control-directory", type=Path, default=None)
    run_parser.add_argument("--timeout-seconds", type=float, default=60.0)
    run_parser.add_argument("--terminate-grace-seconds", type=float, default=5.0)
    run_parser.add_argument("--correlation-id", default=None)
    run_parser.add_argument("child_command", nargs=argparse.REMAINDER)

    def add_operator_control_parser(name: str) -> None:
        control_parser = commands.add_parser(name)
        control_parser.add_argument("--control-directory", type=Path, required=True)
        scope = control_parser.add_mutually_exclusive_group(required=True)
        scope.add_argument("--global", dest="global_scope", action="store_true")
        scope.add_argument("--lane", default=None)
        if name == "stop":
            control_parser.add_argument("--reason", default="operator-requested")

    add_operator_control_parser("stop")
    add_operator_control_parser("resume")
    args = parser.parse_args(argv)

    if args.subcommand in {"stop", "resume"}:
        operation = set_operator_stop if args.subcommand == "stop" else clear_operator_stop
        kwargs = {
            "control_directory": args.control_directory,
            "lane": args.lane,
            "global_scope": args.global_scope,
        }
        changed = (
            operation(**kwargs, reason=args.reason)
            if args.subcommand == "stop"
            else operation(**kwargs)
        )
        print(
            json.dumps(
                {
                    "operation": args.subcommand,
                    "scope": "GLOBAL" if args.global_scope else "LANE",
                    "changed": changed,
                    "control_directory": str(args.control_directory),
                    "reconciliation_latch_cleared": False,
                },
                sort_keys=True,
                separators=(",", ":"),
            )
        )
        return 0

    if args.subcommand == "health":
        health = read_worker_health(
            args.state_file,
            lane=args.lane,
            control_directory=args.control_directory,
        )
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
                    "run_in_progress": health.run_in_progress,
                    "launch_committed": health.launch_committed,
                    "child_pid": health.child_pid,
                    "process_group_id": health.process_group_id,
                    "last_interrupted_run_id": health.last_interrupted_run_id,
                    "last_interrupted_at": _json_timestamp(health.last_interrupted_at),
                    "recovery_required": health.recovery_required,
                    "last_unknown_outcome_run_id": health.last_unknown_outcome_run_id,
                    "last_unknown_outcome_at": _json_timestamp(health.last_unknown_outcome_at),
                    "global_stop_requested": health.global_stop_requested,
                    "lane_stop_requested": health.lane_stop_requested,
                    "operator_stop_state_unavailable": health.operator_stop_state_unavailable,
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
            control_directory=args.control_directory,
        )
    )
    previous_handlers = {}

    def request_shutdown(signum, _frame):
        raise KeyboardInterrupt(f"signal {signum}")

    for signum in (signal.SIGINT, signal.SIGTERM):
        previous_handlers[signum] = signal.getsignal(signum)
        signal.signal(signum, request_shutdown)
    try:
        result = supervisor.run(command, correlation_id=args.correlation_id)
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
