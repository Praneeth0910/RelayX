"""Tests for the bounded one-shot worker process supervisor."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from app.core.worker_supervisor import (
    MAX_STDOUT_BYTES,
    InvocationStatus,
    OneShotWorkerSupervisor,
    SupervisorConfig,
    WorkerExitCode,
    clear_operator_stop,
    main,
    read_worker_health,
    set_operator_stop,
)


def _child(code: str) -> list[str]:
    return [sys.executable, "-c", code]


def _envelope(status: str = "SUCCEEDED", exit_code: int = 0) -> str:
    return (
        "import json; "
        "from datetime import datetime, timezone; "
        "print(json.dumps({"
        f"'status': {status!r}, "
        "'operation_id': 'synthetic-op-1', "
        "'completed_at': datetime.now(timezone.utc).isoformat(), "
        "'processed_count': 1, "
        "'correlation_id': 'corr-1', "
        "'reason_code': None"
        "})) ; "
        f"raise SystemExit({exit_code})"
    )


def test_supervisor_runs_one_child_and_records_success_without_payload(tmp_path: Path) -> None:
    state = tmp_path / "health.json"
    supervisor = OneShotWorkerSupervisor(SupervisorConfig("offline-probe", state))
    result = supervisor.run(_child(_envelope()), correlation_id="corr-test")

    assert result.status is InvocationStatus.SUCCEEDED
    assert result.exit_code == int(WorkerExitCode.SUCCEEDED)
    assert result.correlation_id == "corr-test"
    health = supervisor.health()
    assert health.supervisor_alive is False
    assert health.supervisor_pid is None
    assert health.last_status is InvocationStatus.SUCCEEDED
    assert health.last_success_at is not None
    text = state.read_text(encoding="utf-8")
    assert "synthetic-op-1" not in text
    assert "corr-1" not in text


def test_no_work_is_success_but_not_a_processed_item(tmp_path: Path) -> None:
    state = tmp_path / "health.json"
    supervisor = OneShotWorkerSupervisor(SupervisorConfig("offline-probe", state))
    result = supervisor.run(_child(_envelope("NO_WORK", 0)))
    assert result.status is InvocationStatus.NO_WORK
    assert result.exit_code == 0
    assert supervisor.health().last_success_at is not None


@pytest.mark.parametrize(
    ("status", "exit_code", "expected"),
    [
        ("RETRYABLE_FAILURE", 10, InvocationStatus.RETRYABLE_FAILURE),
        ("PERMANENT_FAILURE", 20, InvocationStatus.PERMANENT_FAILURE),
        ("HUMAN_REVIEW", 30, InvocationStatus.HUMAN_REVIEW),
        ("UNKNOWN_OUTCOME", 31, InvocationStatus.UNKNOWN_OUTCOME),
    ],
)
def test_business_failure_classifications_remain_distinct(
    tmp_path: Path,
    status: str,
    exit_code: int,
    expected: InvocationStatus,
) -> None:
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig("offline-probe", tmp_path / "health.json")
    )
    result = supervisor.run(_child(_envelope(status, exit_code)))
    assert result.status is expected
    assert result.exit_code == exit_code
    if expected in {InvocationStatus.HUMAN_REVIEW, InvocationStatus.UNKNOWN_OUTCOME}:
        assert result.exit_code != 0


def test_explicit_unknown_outcome_latches_lane_until_reconciliation(tmp_path: Path) -> None:
    state = tmp_path / "health.json"
    supervisor = OneShotWorkerSupervisor(SupervisorConfig("offline-probe", state))
    result = supervisor.run(_child(_envelope("UNKNOWN_OUTCOME", 31)))
    assert result.status is InvocationStatus.UNKNOWN_OUTCOME
    health = supervisor.health()
    assert health.recovery_required is True
    assert health.run_in_progress is False
    assert health.last_unknown_outcome_run_id == result.run_id

    marker = tmp_path / "must-not-replay-unknown"
    blocked = supervisor.run(_child(f"open({str(marker)!r}, 'w').write('started')"))
    assert blocked.status is InvocationStatus.UNKNOWN_OUTCOME
    assert blocked.reason_code == "WORKER_REQUIRES_RECONCILIATION"
    assert marker.exists() is False


def test_result_envelope_exit_code_mismatch_fails_closed(tmp_path: Path) -> None:
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig("offline-probe", tmp_path / "health.json")
    )
    result = supervisor.run(_child(_envelope("SUCCEEDED", 31)))
    assert result.status is InvocationStatus.UNKNOWN_OUTCOME
    assert result.reason_code == "OUTCOME_UNKNOWN_AFTER_INVALID_RESULT_ENVELOPE"
    assert supervisor.health().recovery_required is True


def test_missing_result_envelope_is_not_success(tmp_path: Path) -> None:
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig("offline-probe", tmp_path / "health.json")
    )
    result = supervisor.run(_child("print('not a result')"))
    assert result.status is InvocationStatus.UNKNOWN_OUTCOME
    assert result.reason_code == "OUTCOME_UNKNOWN_AFTER_INVALID_RESULT_ENVELOPE"
    assert supervisor.health().recovery_required is True


def test_child_start_failure_is_classified_without_success(tmp_path: Path) -> None:
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig("offline-probe", tmp_path / "health.json")
    )
    result = supervisor.run([str(tmp_path / "missing-executable")])
    assert result.status is InvocationStatus.PROCESS_FAILURE
    assert result.reason_code == "CHILD_START_FAILED"
    assert supervisor.health().recovery_required is False


def test_timeout_terminates_process_and_preserves_last_success(tmp_path: Path) -> None:
    state = tmp_path / "health.json"
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig(
            "offline-probe",
            state,
            timeout_seconds=2.0,
            terminate_grace_seconds=0.1,
        )
    )
    first = supervisor.run(_child(_envelope()))
    assert first.status is InvocationStatus.SUCCEEDED
    second = supervisor.run(_child("import time; time.sleep(5)"))
    assert second.status is InvocationStatus.UNKNOWN_OUTCOME
    assert second.exit_code == int(WorkerExitCode.UNKNOWN_OUTCOME)
    assert second.reason_code == "OUTCOME_UNKNOWN_AFTER_INVOCATION_TIMEOUT"
    health = supervisor.health()
    assert health.last_status is InvocationStatus.UNKNOWN_OUTCOME
    assert health.recovery_required is True
    assert health.last_unknown_outcome_run_id == second.run_id
    assert health.last_success_at == first.finished_at
    marker = tmp_path / "must-not-replay-timeout"
    blocked = supervisor.run(_child(f"open({str(marker)!r}, 'w').write('started')"))
    assert blocked.status is InvocationStatus.UNKNOWN_OUTCOME
    assert blocked.reason_code == "WORKER_REQUIRES_RECONCILIATION"
    assert marker.exists() is False


def test_health_is_atomic_redacted_and_missing_or_corrupt_state_is_unhealthy(
    tmp_path: Path,
) -> None:
    state = tmp_path / "health.json"
    assert read_worker_health(state, lane="offline-probe").supervisor_alive is False
    supervisor = OneShotWorkerSupervisor(SupervisorConfig("offline-probe", state))
    supervisor.run(_child(_envelope()))
    content = json.loads(state.read_text(encoding="utf-8"))
    assert content["supervisor_alive"] is False
    assert content["supervisor_pid"] is None
    assert content["heartbeat_at"] is None
    assert content["heartbeat_stale_after_seconds"] == 5.0
    assert content["run_in_progress"] is False
    assert content["launch_committed"] is False
    assert content["child_pid"] is None
    assert content["process_group_id"] is None
    assert set(content) == {
        "schema_version",
        "lane",
        "supervisor_alive",
        "supervisor_pid",
        "heartbeat_at",
        "heartbeat_stale_after_seconds",
        "last_started_at",
        "last_finished_at",
        "last_success_at",
        "last_status",
        "last_exit_code",
        "last_run_id",
        "run_in_progress",
        "launch_committed",
        "child_pid",
        "process_group_id",
        "child_start_ticks",
        "last_interrupted_run_id",
        "last_interrupted_at",
        "recovery_required",
        "last_unknown_outcome_run_id",
        "last_unknown_outcome_at",
    }
    state.write_text("{truncated", encoding="utf-8")
    health = read_worker_health(state, lane="offline-probe")
    assert health.supervisor_alive is False
    assert health.last_success_at is None


def test_health_does_not_claim_fresh_success_from_a_liveness_flag(tmp_path: Path) -> None:
    state = tmp_path / "health.json"
    supervisor = OneShotWorkerSupervisor(SupervisorConfig("offline-probe", state))
    result = supervisor.run(_child(_envelope()))
    health = supervisor.health()
    assert health.supervisor_alive is False
    assert health.last_success_at == result.finished_at
    assert health.last_finished_at == result.finished_at


def test_child_does_not_inherit_parent_secrets_by_default(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("RELAYX_TEST_PARENT_SECRET", "must-not-cross-process-boundary")
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig("offline-probe", tmp_path / "health.json")
    )
    code = (
        "import json, os; "
        "from datetime import datetime, timezone; "
        "print(json.dumps({"
        "'status':'NO_WORK','operation_id':'probe','completed_at':datetime.now(timezone.utc).isoformat(),"
        "'processed_count':0,'reason_code':'SECRET_IN_CHILD' if 'RELAYX_TEST_PARENT_SECRET' in os.environ else 'NO_SECRET_IN_CHILD'"
        "}));"
        "raise SystemExit(0)"
    )
    result = supervisor.run(_child(code))
    assert result.status is InvocationStatus.NO_WORK
    assert result.reason_code == "NO_SECRET_IN_CHILD"
    assert "must-not-cross-process-boundary" not in (tmp_path / "health.json").read_text()


def test_health_checks_supervisor_pid_without_signalling_current_process(tmp_path: Path) -> None:
    state = tmp_path / "health.json"
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig(
            "offline-probe",
            state,
            timeout_seconds=5.0,
            heartbeat_interval_seconds=0.1,
            heartbeat_stale_after_seconds=1.0,
        )
    )
    results = []
    worker = threading.Thread(
        target=lambda: results.append(supervisor.run(_child("import time; time.sleep(0.5)"))),
        daemon=True,
    )
    worker.start()
    deadline = time.monotonic() + 2.0
    observed = False
    while time.monotonic() < deadline and worker.is_alive():
        health = supervisor.health()
        if health.supervisor_alive and health.supervisor_pid == os.getpid():
            observed = True
            break
        time.sleep(0.02)
    worker.join(timeout=3)
    assert observed is True
    assert results[0].status is InvocationStatus.UNKNOWN_OUTCOME
    assert supervisor.health().recovery_required is True


def test_health_reports_live_supervisor_only_while_invocation_runs(tmp_path: Path) -> None:
    state = tmp_path / "health.json"
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig(
            "offline-probe",
            state,
            timeout_seconds=5.0,
            heartbeat_interval_seconds=0.1,
            heartbeat_stale_after_seconds=1.0,
        )
    )
    result_holder = []
    worker = threading.Thread(
        target=lambda: result_holder.append(supervisor.run(_child("import time; time.sleep(0.4)"))),
        daemon=True,
    )
    worker.start()
    deadline = time.monotonic() + 2.0
    observed_live = False
    while time.monotonic() < deadline and worker.is_alive():
        if supervisor.health().supervisor_alive:
            observed_live = True
            break
        time.sleep(0.02)
    worker.join(timeout=3)
    assert observed_live is True
    assert result_holder[0].status is InvocationStatus.UNKNOWN_OUTCOME
    assert supervisor.health().supervisor_alive is False
    assert supervisor.health().recovery_required is True


@pytest.mark.skipif(os.name == "nt", reason="POSIX signal delivery is required")
def test_cli_sigterm_terminates_child_and_records_interrupted_state(tmp_path: Path) -> None:
    state = tmp_path / "health.json"
    marker = tmp_path / "child-survived"
    child_code = f"import time; time.sleep(1.5); open({str(marker)!r}, 'w').write('alive')"
    parent = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "app.core.worker_supervisor",
            "run-once",
            "--lane",
            "signal-probe",
            "--state-file",
            str(state),
            "--timeout-seconds",
            "10",
            "--",
            sys.executable,
            "-c",
            child_code,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 5.0
    health = read_worker_health(state, lane="signal-probe")
    while time.monotonic() < deadline and not health.supervisor_alive:
        if parent.poll() is not None:
            stdout, stderr = parent.communicate()
            raise AssertionError(f"supervisor exited before heartbeat: {stdout} {stderr}")
        time.sleep(0.02)
        health = read_worker_health(state, lane="signal-probe")
    assert health.supervisor_alive is True

    parent.send_signal(signal.SIGTERM)
    stdout, stderr = parent.communicate(timeout=5)
    assert parent.returncode == int(WorkerExitCode.UNKNOWN_OUTCOME), (stdout, stderr)

    final_health = read_worker_health(state, lane="signal-probe")
    assert final_health.supervisor_alive is False
    assert final_health.last_status is InvocationStatus.UNKNOWN_OUTCOME
    assert final_health.recovery_required is True
    assert final_health.last_unknown_outcome_run_id == health.last_run_id
    assert final_health.last_success_at is None
    time.sleep(1.7)
    assert marker.exists() is False


def test_signal_exit_code_is_distinct_from_business_outcomes() -> None:
    assert int(WorkerExitCode.INTERRUPTED) == 41
    assert int(WorkerExitCode.UNKNOWN_OUTCOME) == 31
    assert int(WorkerExitCode.HUMAN_REVIEW) == 30


@pytest.mark.parametrize(
    "payload",
    [
        "[]",
        '{"schema_version":1,"lane":"offline-probe","supervisor_alive":true,"heartbeat_at":"2026-12-26T08:00:00"}',
    ],
)
def test_invalid_health_shapes_fail_closed(tmp_path: Path, payload: str) -> None:
    state = tmp_path / "health.json"
    state.write_text(payload, encoding="utf-8")
    health = read_worker_health(state, lane="offline-probe")
    assert health.supervisor_alive is False
    assert health.last_success_at is None


def test_stdout_overflow_fails_closed_and_is_bounded(tmp_path: Path) -> None:
    state = tmp_path / "health.json"
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig(
            "offline-probe",
            state,
            timeout_seconds=5,
            terminate_grace_seconds=0.1,
        )
    )
    code = (
        "import sys,time; sys.stdout.write('X' * (1024 * 1024)); sys.stdout.flush(); time.sleep(10)"
    )
    started = time.monotonic()
    result = supervisor.run(_child(code))
    assert result.status is InvocationStatus.UNKNOWN_OUTCOME
    assert result.reason_code == "OUTCOME_UNKNOWN_AFTER_STDOUT_LIMIT_EXCEEDED"
    assert supervisor.health().recovery_required is True
    assert time.monotonic() - started < 4
    assert MAX_STDOUT_BYTES == 64 * 1024


def test_leader_exit_with_sigterm_resistant_descendant_is_bounded(tmp_path: Path) -> None:
    state = tmp_path / "health.json"
    marker = tmp_path / "descendant-survived"
    grandchild = (
        "import signal,time; "
        "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
        "time.sleep(2); "
        f"open({str(marker)!r}, 'w').write('alive')"
    )
    parent = (
        "import subprocess,sys,time; "
        "time.sleep(0.15); "
        "subprocess.Popen([sys.executable, '-c', "
        f"{grandchild!r}], stdout=sys.stdout, stderr=sys.stderr); "
        "print('leader exiting', flush=True)"
    )
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig(
            "offline-probe",
            state,
            timeout_seconds=1.0,
            terminate_grace_seconds=0.1,
        )
    )
    started = time.monotonic()
    result = supervisor.run(_child(parent))
    assert result.status is InvocationStatus.UNKNOWN_OUTCOME
    assert result.reason_code in {
        "OUTCOME_UNKNOWN_AFTER_PROCESS_TREE_RETAINED_STDOUT",
        "OUTCOME_UNKNOWN_AFTER_PROCESS_TREE_CLEANUP_FAILED",
        "OUTCOME_UNKNOWN_AFTER_INVOCATION_TIMEOUT",
    }
    assert supervisor.health().recovery_required is True
    assert time.monotonic() - started < 4
    time.sleep(2.2)
    assert marker.exists() is False


def test_same_state_file_rejects_concurrent_invocation_before_child_start(
    tmp_path: Path,
) -> None:
    state = tmp_path / "health.json"
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig(
            "offline-probe",
            state,
            timeout_seconds=15,
            heartbeat_interval_seconds=0.1,
            heartbeat_stale_after_seconds=1.0,
        )
    )
    marker = tmp_path / "second-child-started"
    first_code = "import time; time.sleep(0.5); " + _envelope()
    first_result = []
    first = threading.Thread(
        target=lambda: first_result.append(supervisor.run(_child(first_code))),
        daemon=True,
    )
    first.start()

    deadline = time.monotonic() + 3
    health = read_worker_health(state, lane="offline-probe")
    while time.monotonic() < deadline and not health.supervisor_alive:
        time.sleep(0.02)
        health = read_worker_health(state, lane="offline-probe")
    assert health.supervisor_alive is True

    second_code = f"open({str(marker)!r}, 'w').write('started')"
    second = supervisor.run(_child(second_code))
    assert second.status is InvocationStatus.PROCESS_FAILURE
    assert second.reason_code == "WORKER_ALREADY_RUNNING"

    first.join(timeout=18)
    assert not first.is_alive()
    assert first_result[0].status is InvocationStatus.SUCCEEDED
    assert marker.exists() is False


def test_default_child_environment_excludes_python_path_and_home(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("PYTHONPATH", "do-not-inherit")
    monkeypatch.setenv("PYTHONHOME", "do-not-inherit")
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig("offline-probe", tmp_path / "health.json")
    )
    code = (
        "import json,os; "
        "from datetime import datetime,timezone; "
        "print(json.dumps({"
        "'status':'NO_WORK','operation_id':'probe',"
        "'completed_at':datetime.now(timezone.utc).isoformat(),"
        "'processed_count':0,"
        "'reason_code':'LEAKED' if any(k in os.environ for k in ('PYTHONPATH','PYTHONHOME')) "
        "else 'CLEAN'})); raise SystemExit(0)"
    )
    result = supervisor.run(_child(code))
    assert result.status is InvocationStatus.NO_WORK
    assert result.reason_code == "CLEAN"


def test_success_is_rejected_when_redirected_descendant_survives(tmp_path: Path) -> None:
    state = tmp_path / "health.json"
    marker = tmp_path / "detached-descendant-survived"
    grandchild = f"import time; time.sleep(1.5); open({str(marker)!r}, 'w').write('alive')"
    parent = (
        "import subprocess,sys; "
        "subprocess.Popen("
        f"[sys.executable, '-c', {grandchild!r}], "
        "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, "
        "stderr=subprocess.DEVNULL, close_fds=True); "
        f"exec({_envelope()!r})"
    )
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig(
            "offline-probe",
            state,
            timeout_seconds=4.0,
            terminate_grace_seconds=0.1,
            heartbeat_interval_seconds=0.1,
            heartbeat_stale_after_seconds=1.0,
        )
    )

    result = supervisor.run(_child(parent))

    assert result.status is InvocationStatus.UNKNOWN_OUTCOME
    assert result.reason_code in {
        "OUTCOME_UNKNOWN_AFTER_PROCESS_TREE_REMAINS_AFTER_LEADER_EXIT",
        "OUTCOME_UNKNOWN_AFTER_PROCESS_TREE_CLEANUP_FAILED",
    }
    assert supervisor.health().recovery_required is True
    time.sleep(1.7)
    assert marker.exists() is False


def test_cross_process_same_state_lock_rejects_second_child_before_start(
    tmp_path: Path,
) -> None:
    state = tmp_path / "health.json"
    marker = tmp_path / "cross-process-child-started"
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig(
            "offline-probe",
            state,
            timeout_seconds=5.0,
            heartbeat_interval_seconds=0.1,
            heartbeat_stale_after_seconds=1.0,
        )
    )
    first_results = []
    first = threading.Thread(
        target=lambda: first_results.append(
            supervisor.run(_child("import time; time.sleep(1.2); " + _envelope()))
        ),
        daemon=True,
    )
    first.start()

    deadline = time.monotonic() + 4.0
    health = read_worker_health(state, lane="offline-probe")
    while time.monotonic() < deadline and not health.supervisor_alive:
        time.sleep(0.02)
        health = read_worker_health(state, lane="offline-probe")
    assert health.supervisor_alive is True
    in_flight_run_id = health.last_run_id
    assert in_flight_run_id is not None

    second_process_code = (
        "import json,sys; "
        "from pathlib import Path; "
        "from app.core.worker_supervisor import OneShotWorkerSupervisor,SupervisorConfig; "
        "state=Path(sys.argv[1]); marker=Path(sys.argv[2]); "
        "supervisor=OneShotWorkerSupervisor(SupervisorConfig('offline-probe',state)); "
        "command=[sys.executable,'-c',\"open(%r,'w').write('started')\" % str(marker)]; "
        "result=supervisor.run(command); "
        "print(json.dumps({'status':result.status.value,'reason_code':result.reason_code}))"
    )
    second = subprocess.run(
        [
            sys.executable,
            "-c",
            second_process_code,
            str(state),
            str(marker),
        ],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        text=True,
        timeout=5.0,
        check=False,
    )
    assert second.returncode == 0, second.stderr
    payload = json.loads(second.stdout.strip().splitlines()[-1])
    assert payload["status"] == InvocationStatus.PROCESS_FAILURE.value
    assert payload["reason_code"] == "WORKER_ALREADY_RUNNING"
    assert marker.exists() is False
    assert read_worker_health(state, lane="offline-probe").last_run_id == in_flight_run_id

    first.join(timeout=5.0)
    assert not first.is_alive()
    assert first_results[0].status is InvocationStatus.SUCCEEDED
    assert read_worker_health(state, lane="offline-probe").last_run_id == first_results[0].run_id
    assert marker.exists() is False


@pytest.mark.skipif(
    sys.platform != "linux", reason="Linux seccomp process-group containment required"
)
def test_linux_worker_cannot_escape_process_group_with_setpgid_or_setsid(
    tmp_path: Path,
) -> None:
    state = tmp_path / "health.json"
    command = chr(10).join(
        [
            "import json, os",
            "from datetime import datetime, timezone",
            "denied = 0",
            "try:",
            "    os.setpgid(0, 0)",
            "except PermissionError:",
            "    denied += 1",
            "try:",
            "    os.setsid()",
            "except PermissionError:",
            "    denied += 1",
            "print(json.dumps({'status':'NO_WORK','operation_id':'seccomp-probe',"
            "'completed_at':datetime.now(timezone.utc).isoformat(),"
            "'processed_count':denied,'reason_code':'PROCESS_GROUP_SYSCALLS_DENIED'}))",
            "raise SystemExit(0 if denied == 2 else 50)",
        ]
    )
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig("seccomp-probe", state, timeout_seconds=5)
    )
    result = supervisor.run(_child(command))
    assert result.status is InvocationStatus.NO_WORK
    assert result.reason_code == "PROCESS_GROUP_SYSCALLS_DENIED"


@pytest.mark.skipif(sys.platform != "linux", reason="Linux seccomp ABI validation required")
def test_linux_seccomp_filter_checks_audit_arch_and_x32_syscall_bit() -> None:
    from app.core.worker_supervisor import _POSIX_BOOTSTRAP_CODE

    assert "audit_arch = 0xC000003E" in _POSIX_BOOTSTRAP_CODE
    assert "audit_arch = 0xC00000B7" in _POSIX_BOOTSTRAP_CODE
    assert "seccomp_data.arch" in _POSIX_BOOTSTRAP_CODE
    assert "0x80000000" in _POSIX_BOOTSTRAP_CODE
    assert "0x40000000 | number" in _POSIX_BOOTSTRAP_CODE


@pytest.mark.skipif(sys.platform != "linux", reason="Linux x32 seccomp syscall filter required")
def test_linux_seccomp_denies_x32_setpgid_syscall(tmp_path: Path) -> None:
    if os.uname().machine.lower() not in ("x86_64", "amd64"):
        pytest.skip("x32 ABI is specific to x86_64")

    state = tmp_path / "health.json"
    command = chr(10).join(
        [
            "import ctypes, errno, json",
            "from datetime import datetime, timezone",
            "libc = ctypes.CDLL(None, use_errno=True)",
            "libc.syscall.restype = ctypes.c_long",
            "ctypes.set_errno(0)",
            "result = libc.syscall(0x40000000 | 109, 0, 0)",
            "denied = result == -1 and ctypes.get_errno() == errno.EPERM",
            "print(json.dumps({'status':'NO_WORK','operation_id':'x32-seccomp-probe',"
            "'completed_at':datetime.now(timezone.utc).isoformat(),"
            "'processed_count':int(denied),'reason_code':'X32_SETPGID_DENIED'}))",
            "raise SystemExit(0 if denied else 50)",
        ]
    )
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig("x32-seccomp-probe", state, timeout_seconds=5)
    )
    result = supervisor.run(_child(command))
    assert result.status is InvocationStatus.NO_WORK
    assert result.reason_code == "X32_SETPGID_DENIED"


@pytest.mark.skipif(sys.platform != "linux", reason="Linux PR_SET_PDEATHSIG containment required")
def test_cli_sigkill_parent_kills_worker_group_and_latches_unknown_outcome(
    tmp_path: Path,
) -> None:
    state = tmp_path / "health.json"
    marker = tmp_path / "grandchild-survived"
    grandchild_ready = tmp_path / "grandchild-ready"
    grandchild = (
        "import os,signal,time; "
        "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
        "escape_denied=False; "
        "try: os.setpgid(0,0); "
        "except PermissionError: escape_denied=True; "
        "time.sleep(0.6); "
        f"open({str(marker)!r}, 'w').write('alive:' + str(escape_denied))"
    )
    worker_code = (
        "import subprocess,sys,time; "
        f"subprocess.Popen([sys.executable, '-c', {grandchild!r}], "
        "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, "
        "stderr=subprocess.DEVNULL, close_fds=True); "
        f"open({str(grandchild_ready)!r}, 'w').write('started'); "
        "time.sleep(15)"
    )
    parent = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "app.core.worker_supervisor",
            "run-once",
            "--lane",
            "hard-kill-probe",
            "--state-file",
            str(state),
            "--timeout-seconds",
            "20",
            "--terminate-grace-seconds",
            "0.1",
            "--",
            sys.executable,
            "-c",
            worker_code,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 5.0
    health = read_worker_health(state, lane="hard-kill-probe")
    while time.monotonic() < deadline and (not health.run_in_progress or health.child_pid is None):
        if parent.poll() is not None:
            stdout, stderr = parent.communicate()
            raise AssertionError(f"supervisor exited before child identity: {stdout} {stderr}")
        time.sleep(0.02)
        health = read_worker_health(state, lane="hard-kill-probe")
    assert health.run_in_progress is True
    assert health.launch_committed is True
    assert health.child_pid is not None
    assert health.process_group_id == health.child_pid
    crashed_run_id = health.last_run_id
    assert crashed_run_id is not None
    ready_deadline = time.monotonic() + 5.0
    while not grandchild_ready.exists() and time.monotonic() < ready_deadline:
        if parent.poll() is not None:
            stdout, stderr = parent.communicate()
            raise AssertionError(f"worker exited before grandchild started: {stdout} {stderr}")
        time.sleep(0.02)
    assert grandchild_ready.exists() is True

    parent.kill()
    parent.wait(timeout=5.0)
    # Wait beyond the descendant's write deadline: a missing marker now proves
    # parent-death cleanup, not merely a later replacement cleanup.
    time.sleep(0.9)
    assert marker.exists() is False

    replacement = OneShotWorkerSupervisor(
        SupervisorConfig("hard-kill-probe", state, terminate_grace_seconds=0.1)
    )
    result = replacement.run(_child(_envelope("NO_WORK", 0)))
    assert result.status is InvocationStatus.UNKNOWN_OUTCOME
    assert result.reason_code == "STALE_WORKER_OUTCOME_UNKNOWN"
    recovered = replacement.health()
    assert recovered.run_in_progress is False
    assert recovered.recovery_required is True
    assert recovered.last_unknown_outcome_run_id == crashed_run_id
    assert recovered.last_unknown_outcome_at is not None
    assert recovered.last_status is InvocationStatus.UNKNOWN_OUTCOME
    blocked = replacement.run(_child(_envelope("NO_WORK", 0)))
    assert blocked.status is InvocationStatus.UNKNOWN_OUTCOME
    assert blocked.reason_code == "WORKER_REQUIRES_RECONCILIATION"
    time.sleep(1.2)
    assert marker.exists() is False


@pytest.mark.skipif(sys.platform != "linux", reason="Linux PR_SET_PDEATHSIG containment required")
def test_posix_bootstrap_eof_before_go_never_starts_command(tmp_path: Path) -> None:
    from app.core.worker_supervisor import _POSIX_BOOTSTRAP_CODE

    marker = tmp_path / "must-not-run"
    command = [
        sys.executable,
        "-c",
        f"open({str(marker)!r}, 'w').write('started')",
    ]
    bootstrap = subprocess.Popen(
        [
            sys.executable,
            "-c",
            _POSIX_BOOTSTRAP_CODE,
            json.dumps(command),
            str(os.getpid()),
            "0.1",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    assert bootstrap.stdin is not None
    bootstrap.stdin.close()
    bootstrap.stdin = None
    stdout, _ = bootstrap.communicate(timeout=5.0)
    assert bootstrap.returncode == int(WorkerExitCode.PROCESS_FAILURE)
    assert stdout == b""
    assert marker.exists() is False


@pytest.mark.skipif(os.name != "nt", reason="Windows Job Object kill-on-close contract")
def test_windows_forced_parent_death_kills_worker_before_replacement(tmp_path: Path) -> None:
    state = tmp_path / "health.json"
    marker = tmp_path / "windows-child-survived"
    child_code = f"import time; time.sleep(1.5); open({str(marker)!r}, 'w').write('alive')"
    parent = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "app.core.worker_supervisor",
            "run-once",
            "--lane",
            "windows-hard-kill-probe",
            "--state-file",
            str(state),
            "--timeout-seconds",
            "20",
            "--",
            sys.executable,
            "-c",
            child_code,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 5.0
    health = read_worker_health(state, lane="windows-hard-kill-probe")
    while time.monotonic() < deadline and (not health.run_in_progress or health.child_pid is None):
        if parent.poll() is not None:
            stdout, stderr = parent.communicate()
            raise AssertionError(f"supervisor exited before child identity: {stdout} {stderr}")
        time.sleep(0.02)
        health = read_worker_health(state, lane="windows-hard-kill-probe")
    assert health.run_in_progress is True
    assert health.launch_committed is True
    assert health.child_pid is not None
    parent.kill()
    parent.wait(timeout=5.0)
    time.sleep(2.0)
    assert marker.exists() is False

    replacement = OneShotWorkerSupervisor(SupervisorConfig("windows-hard-kill-probe", state))
    result = replacement.run(_child(_envelope("NO_WORK", 0)))
    assert result.status is InvocationStatus.UNKNOWN_OUTCOME
    assert result.reason_code == "STALE_WORKER_OUTCOME_UNKNOWN"
    health_after_recovery = replacement.health()
    assert health_after_recovery.recovery_required is True
    assert health_after_recovery.last_status is InvocationStatus.UNKNOWN_OUTCOME
    blocked = replacement.run(_child(_envelope("NO_WORK", 0)))
    assert blocked.status is InvocationStatus.UNKNOWN_OUTCOME
    assert blocked.reason_code == "WORKER_REQUIRES_RECONCILIATION"
    assert marker.exists() is False


def test_legacy_inflight_state_without_child_identity_blocks_replacement(tmp_path: Path) -> None:
    state = tmp_path / "health.json"
    payload = {
        "schema_version": 1,
        "lane": "legacy-probe",
        "supervisor_alive": True,
        "supervisor_pid": 99999999,
        "heartbeat_at": "2026-12-26T08:00:00+00:00",
        "heartbeat_stale_after_seconds": 5.0,
        "last_started_at": "2026-12-26T07:59:00+00:00",
        "last_finished_at": None,
        "last_success_at": None,
        "last_status": None,
        "last_exit_code": None,
        "last_run_id": "legacy-run",
    }
    state.write_text(json.dumps(payload), encoding="utf-8")
    marker = tmp_path / "must-not-overlap"
    supervisor = OneShotWorkerSupervisor(SupervisorConfig("legacy-probe", state))
    result = supervisor.run(_child(f"open({str(marker)!r}, 'w').write('started'); " + _envelope()))
    assert result.status is InvocationStatus.UNKNOWN_OUTCOME
    assert result.reason_code == "STALE_WORKER_CONTAINMENT_UNVERIFIED"
    health = supervisor.health()
    assert health.recovery_required is True
    assert health.last_status is InvocationStatus.UNKNOWN_OUTCOME
    assert health.last_unknown_outcome_run_id == "legacy-run"
    blocked = supervisor.run(_child(_envelope("NO_WORK", 0)))
    assert blocked.status is InvocationStatus.UNKNOWN_OUTCOME
    assert blocked.reason_code == "WORKER_REQUIRES_RECONCILIATION"
    assert marker.exists() is False


def test_pre_go_stale_state_is_interrupted_and_safe_to_retry(tmp_path: Path) -> None:
    state = tmp_path / "health.json"
    payload = {
        "schema_version": 2,
        "lane": "pre-go-probe",
        "supervisor_alive": False,
        "supervisor_pid": None,
        "heartbeat_at": None,
        "heartbeat_stale_after_seconds": 5.0,
        "last_started_at": "2026-12-26T07:59:00+00:00",
        "last_finished_at": None,
        "last_success_at": None,
        "last_status": None,
        "last_exit_code": None,
        "last_run_id": "pre-go-run",
        "run_in_progress": True,
        "launch_committed": False,
        "child_pid": None,
        "process_group_id": None,
        "child_start_ticks": None,
        "last_interrupted_run_id": None,
        "last_interrupted_at": None,
        "recovery_required": False,
        "last_unknown_outcome_run_id": None,
        "last_unknown_outcome_at": None,
    }
    state.write_text(json.dumps(payload), encoding="utf-8")
    marker = tmp_path / "replacement-started"
    supervisor = OneShotWorkerSupervisor(SupervisorConfig("pre-go-probe", state))
    result = supervisor.run(
        _child(f"open({str(marker)!r}, 'w').write('started'); " + _envelope("NO_WORK", 0))
    )
    assert result.status is InvocationStatus.NO_WORK
    assert marker.exists() is True
    recovered = supervisor.health()
    assert recovered.recovery_required is False
    assert recovered.last_interrupted_run_id == "pre-go-run"
    assert recovered.last_interrupted_at is not None


@pytest.mark.skipif(os.name != "nt", reason="Windows sharing-violation retry contract")
def test_atomic_state_replace_retries_transient_windows_reader_lock(
    tmp_path: Path, monkeypatch
) -> None:
    import app.core.worker_supervisor as supervisor_module

    state = tmp_path / "health.json"
    original_replace = supervisor_module.os.replace
    attempts = []

    def transient_replace(source: str, destination: str) -> None:
        if len(attempts) < 2:
            attempts.append((source, destination))
            raise PermissionError("simulated transient Windows reader lock")
        original_replace(source, destination)

    monkeypatch.setattr(supervisor_module.os, "replace", transient_replace)
    supervisor_module._atomic_write_json(
        state,
        {
            "schema_version": 2,
            "lane": "windows-atomic-probe",
            "supervisor_alive": False,
        },
    )

    assert len(attempts) == 2
    assert json.loads(state.read_text(encoding="utf-8"))["lane"] == "windows-atomic-probe"
    assert list(tmp_path.glob(".health.json.*.tmp")) == []


@pytest.mark.skipif(sys.platform != "linux", reason="Linux process-group recovery required")
def test_unknown_outcome_retries_cleanup_but_never_replays_business_command(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import app.core.worker_supervisor as supervisor_module

    state = tmp_path / "health.json"
    state.write_text(
        json.dumps(
            {
                "schema_version": 2,
                "lane": "cleanup-probe",
                "supervisor_alive": False,
                "supervisor_pid": None,
                "heartbeat_at": None,
                "heartbeat_stale_after_seconds": 5.0,
                "last_started_at": "2026-12-27T00:00:00+00:00",
                "last_finished_at": None,
                "last_success_at": None,
                "last_status": None,
                "last_exit_code": None,
                "last_run_id": "uncertain-run",
                "run_in_progress": True,
                "launch_committed": True,
                "child_pid": 23456,
                "process_group_id": 23456,
                "child_start_ticks": 123,
                "last_interrupted_run_id": None,
                "last_interrupted_at": None,
                "recovery_required": False,
                "last_unknown_outcome_run_id": None,
                "last_unknown_outcome_at": None,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        supervisor_module,
        "_linux_process_identity",
        lambda _pid: (23456, 123),
    )
    monkeypatch.setattr(
        supervisor_module,
        "_terminate_stale_process_group",
        lambda _pgid, _grace: False,
    )
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig("cleanup-probe", state, terminate_grace_seconds=0.1)
    )
    marker = tmp_path / "must-not-start-during-unverified-cleanup"
    command = _child(f"open({str(marker)!r}, 'w').write('started')")

    first = supervisor.run(command)
    assert first.status is InvocationStatus.UNKNOWN_OUTCOME
    assert first.reason_code == "STALE_WORKER_CONTAINMENT_UNVERIFIED"
    first_health = supervisor.health()
    assert first_health.recovery_required is True
    assert first_health.run_in_progress is True
    assert first_health.child_pid == 23456

    monkeypatch.setattr(
        supervisor_module,
        "_terminate_stale_process_group",
        lambda _pgid, _grace: True,
    )
    second = supervisor.run(command)
    assert second.status is InvocationStatus.UNKNOWN_OUTCOME
    assert second.reason_code == "WORKER_REQUIRES_RECONCILIATION"
    second_health = supervisor.health()
    assert second_health.recovery_required is True
    assert second_health.run_in_progress is False
    assert second_health.child_pid is None
    assert second_health.last_unknown_outcome_run_id == "uncertain-run"
    assert marker.exists() is False


def test_lane_stop_blocks_only_selected_lane_before_child_launch(tmp_path: Path) -> None:
    control = tmp_path / "controls"
    marker_a = tmp_path / "lane-a-started"
    marker_b = tmp_path / "lane-b-started"
    assert set_operator_stop(control, lane="lane-a", reason="maintenance") is True
    assert set_operator_stop(control, lane="lane-a", reason="duplicate") is False

    lane_a = OneShotWorkerSupervisor(
        SupervisorConfig("lane-a", tmp_path / "a.json", control_directory=control)
    )
    lane_b = OneShotWorkerSupervisor(
        SupervisorConfig("lane-b", tmp_path / "b.json", control_directory=control)
    )
    blocked = lane_a.run(_child(f"open({str(marker_a)!r}, 'w').write('started'); " + _envelope()))
    assert blocked.status is InvocationStatus.INTERRUPTED
    assert blocked.reason_code == "OPERATOR_STOP_REQUESTED_LANE"
    assert marker_a.exists() is False
    assert lane_a.health().lane_stop_requested is True
    assert lane_a.health().global_stop_requested is False

    allowed = lane_b.run(
        _child(f"open({str(marker_b)!r}, 'w').write('started'); " + _envelope("NO_WORK", 0))
    )
    assert allowed.status is InvocationStatus.NO_WORK
    assert marker_b.exists() is True
    assert lane_b.health().lane_stop_requested is False

    assert clear_operator_stop(control, lane="lane-a") is True
    assert clear_operator_stop(control, lane="lane-a") is False
    resumed = lane_a.run(_child(_envelope("NO_WORK", 0)))
    assert resumed.status is InvocationStatus.NO_WORK


def test_global_stop_blocks_every_lane_before_child_launch(tmp_path: Path) -> None:
    control = tmp_path / "controls"
    marker = tmp_path / "must-not-start-under-global-stop"
    assert set_operator_stop(control, global_scope=True, reason="operator-maintenance") is True

    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig("any-lane", tmp_path / "health.json", control_directory=control)
    )
    result = supervisor.run(_child(f"open({str(marker)!r}, 'w').write('started'); " + _envelope()))
    assert result.status is InvocationStatus.INTERRUPTED
    assert result.reason_code == "OPERATOR_STOP_REQUESTED_GLOBAL"
    assert marker.exists() is False
    assert supervisor.health().global_stop_requested is True

    assert clear_operator_stop(control, global_scope=True) is True
    assert supervisor.health().global_stop_requested is False


def test_global_stop_terminates_inflight_child_and_resume_keeps_unknown_latch(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import app.core.worker_supervisor as supervisor_module

    control = tmp_path / "controls"
    state = tmp_path / "health.json"
    ready = tmp_path / "child-ready"
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig(
            "inflight-stop",
            state,
            timeout_seconds=20,
            terminate_grace_seconds=0.1,
            control_directory=control,
        )
    )
    original_stop_check = supervisor_module._operator_stop_since
    poll_entered = threading.Event()
    release_poll = threading.Event()
    stop_check_count = 0

    def gated_stop_check(directory, lane, baseline):
        nonlocal stop_check_count
        stop_check_count += 1
        if stop_check_count == 3:
            poll_entered.set()
            if not release_poll.wait(timeout=5):
                raise OSError("test stop-poll gate timed out")
        return original_stop_check(directory, lane, baseline)

    monkeypatch.setattr(
        supervisor_module,
        "_operator_stop_since",
        gated_stop_check,
    )

    results = []

    def run_worker() -> None:
        results.append(
            supervisor.run(
                _child(f"open({str(ready)!r}, 'w').write('ready'); import time; time.sleep(30)")
            )
        )

    worker = threading.Thread(target=run_worker, daemon=True)
    worker.start()
    deadline = time.monotonic() + 5
    while not ready.exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert ready.exists() is True
    assert poll_entered.wait(timeout=5) is True

    # Deliberately complete stop + resume between supervisor polls.
    assert set_operator_stop(control, global_scope=True, reason="incident-stop") is True
    assert clear_operator_stop(control, global_scope=True) is True
    release_poll.set()

    worker.join(timeout=8)
    assert not worker.is_alive()
    assert len(results) == 1
    assert results[0].status is InvocationStatus.UNKNOWN_OUTCOME
    assert results[0].reason_code == ("OUTCOME_UNKNOWN_AFTER_OPERATOR_STOP_REQUESTED_GLOBAL")
    resumed_health = supervisor.health()
    assert resumed_health.global_stop_requested is False
    assert resumed_health.recovery_required is True
    assert resumed_health.last_unknown_outcome_run_id == results[0].run_id

    marker = tmp_path / "must-not-replay-after-resume"
    blocked = supervisor.run(_child(f"open({str(marker)!r}, 'w').write('started')"))
    assert blocked.status is InvocationStatus.UNKNOWN_OUTCOME
    assert blocked.reason_code == "WORKER_REQUIRES_RECONCILIATION"
    assert marker.exists() is False


def test_stop_appearing_before_go_never_starts_business_command(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import app.core.worker_supervisor as supervisor_module

    control = tmp_path / "controls"
    marker = tmp_path / "must-not-run-before-go"
    scopes = iter((None, "GLOBAL"))
    monkeypatch.setattr(
        supervisor_module,
        "_operator_stop_since",
        lambda _directory, _lane, _baseline: next(scopes),
    )
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig(
            "pre-go-stop",
            tmp_path / "health.json",
            control_directory=control,
            terminate_grace_seconds=0.1,
        )
    )
    result = supervisor.run(_child(f"open({str(marker)!r}, 'w').write('started'); " + _envelope()))
    assert result.status is InvocationStatus.INTERRUPTED
    assert result.reason_code == "OPERATOR_STOP_REQUESTED_BEFORE_GO_GLOBAL"
    assert result.child_return_code is not None
    assert supervisor.health().recovery_required is False
    assert marker.exists() is False


@pytest.mark.skipif(os.name == "nt", reason="POSIX directory fsync contract")
def test_atomic_state_write_fsyncs_containing_directory(tmp_path: Path, monkeypatch) -> None:
    import app.core.worker_supervisor as supervisor_module

    calls = []
    monkeypatch.setattr(
        supervisor_module,
        "_fsync_directory",
        lambda directory: calls.append(directory),
    )
    state = tmp_path / "health.json"
    supervisor_module._atomic_write_json(
        state,
        {"schema_version": 2, "lane": "fsync-probe"},
    )
    assert calls == [tmp_path]
    assert json.loads(state.read_text(encoding="utf-8"))["lane"] == "fsync-probe"


@pytest.mark.skipif(os.name == "nt", reason="POSIX operator-control directory durability")
def test_operator_stop_state_write_and_resume_fsync_directory(tmp_path: Path, monkeypatch) -> None:
    import app.core.worker_supervisor as supervisor_module

    calls = []
    monkeypatch.setattr(
        supervisor_module,
        "_fsync_directory",
        lambda directory: calls.append(directory),
    )
    control = tmp_path / "controls"
    assert set_operator_stop(control, lane="fsync-lane") is True
    assert clear_operator_stop(control, lane="fsync-lane") is True
    assert calls == [tmp_path, control, control]


def test_operator_stop_cli_is_idempotent_and_resume_does_not_clear_unknown_state(
    tmp_path: Path,
    capsys,
) -> None:
    control = tmp_path / "controls"
    state = tmp_path / "health.json"

    assert (
        main(
            [
                "stop",
                "--control-directory",
                str(control),
                "--lane",
                "cli-lane",
                "--reason",
                "planned-maintenance",
            ]
        )
        == 0
    )
    stopped = json.loads(capsys.readouterr().out)
    assert stopped["operation"] == "stop"
    assert stopped["scope"] == "LANE"
    assert stopped["changed"] is True
    assert stopped["reconciliation_latch_cleared"] is False

    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig("cli-lane", state, control_directory=control)
    )
    blocked = supervisor.run(_child(_envelope("NO_WORK", 0)))
    assert blocked.status is InvocationStatus.INTERRUPTED

    assert (
        main(
            [
                "resume",
                "--control-directory",
                str(control),
                "--lane",
                "cli-lane",
            ]
        )
        == 0
    )
    resumed = json.loads(capsys.readouterr().out)
    assert resumed["operation"] == "resume"
    assert resumed["changed"] is True
    assert resumed["reconciliation_latch_cleared"] is False


@pytest.mark.skipif(os.name == "nt", reason="POSIX operator-control permission boundary")
def test_operator_control_directory_with_group_or_world_access_fails_closed(
    tmp_path: Path,
) -> None:
    control = tmp_path / "controls"
    control.mkdir(mode=0o700)
    os.chmod(control, 0o755)
    marker = tmp_path / "must-not-run-with-insecure-control-dir"
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig("insecure-control", tmp_path / "health.json", control_directory=control)
    )
    result = supervisor.run(_child(f"open({str(marker)!r}, 'w').write('started'); " + _envelope()))
    assert result.status is InvocationStatus.PROCESS_FAILURE
    assert marker.exists() is False


@pytest.mark.skipif(os.name == "nt", reason="POSIX control-directory replacement check")
def test_operator_control_directory_replacement_with_symlink_fails_closed(
    tmp_path: Path,
) -> None:
    real = tmp_path / "real-controls"
    real.mkdir(mode=0o700)
    alias = tmp_path / "controls"
    alias.symlink_to(real, target_is_directory=True)
    marker = tmp_path / "must-not-run-with-control-symlink"
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig("symlink-control", tmp_path / "health.json", control_directory=alias)
    )
    result = supervisor.run(_child(f"open({str(marker)!r}, 'w').write('started'); " + _envelope()))
    assert result.status is InvocationStatus.PROCESS_FAILURE
    assert marker.exists() is False


def test_stop_request_waits_for_go_lock_and_quarantines_after_release(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import app.core.worker_supervisor as supervisor_module

    control = tmp_path / "controls"
    state = tmp_path / "health.json"
    child_started = tmp_path / "child-started"
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig(
            "stop-go-linearization",
            state,
            timeout_seconds=20,
            terminate_grace_seconds=0.1,
            control_directory=control,
        )
    )
    original_stop_check = supervisor_module._operator_stop_since
    final_check_complete = threading.Event()
    allow_go_release = threading.Event()
    stop_completed = threading.Event()
    calls = 0

    def gate_final_stop_check(directory, lane, baseline):
        nonlocal calls
        calls += 1
        scope = original_stop_check(directory, lane, baseline)
        if calls == 2:
            final_check_complete.set()
            if not allow_go_release.wait(timeout=5):
                raise OSError("test GO gate timed out")
        return scope

    monkeypatch.setattr(
        supervisor_module,
        "_operator_stop_since",
        gate_final_stop_check,
    )
    results = []

    def run_worker() -> None:
        results.append(
            supervisor.run(
                _child(
                    f"open({str(child_started)!r}, 'w').write('started'); "
                    "import time; time.sleep(30)"
                )
            )
        )

    worker = threading.Thread(target=run_worker, daemon=True)
    worker.start()
    assert final_check_complete.wait(timeout=5) is True

    stop_results = []

    def request_stop() -> None:
        stop_results.append(set_operator_stop(control, global_scope=True, reason="concurrent-stop"))
        stop_completed.set()

    stopper = threading.Thread(target=request_stop, daemon=True)
    stopper.start()
    # The supervisor still owns the control lock between final read and GO close.
    assert stop_completed.wait(timeout=0.1) is False

    allow_go_release.set()
    stopper.join(timeout=5)
    worker.join(timeout=8)
    assert not stopper.is_alive()
    assert not worker.is_alive()
    assert stop_results == [True]
    assert child_started.exists() is True
    assert len(results) == 1
    assert results[0].status is InvocationStatus.UNKNOWN_OUTCOME
    assert results[0].reason_code == ("OUTCOME_UNKNOWN_AFTER_OPERATOR_STOP_REQUESTED_GLOBAL")
    assert supervisor.health().recovery_required is True


def test_stop_holding_control_lock_before_go_prevents_business_start(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from contextlib import contextmanager

    import app.core.worker_supervisor as supervisor_module

    control = tmp_path / "controls"
    supervisor_module._ensure_operator_control_directory(control)
    marker = tmp_path / "must-not-start-when-stop-wins"
    state = tmp_path / "health.json"
    lock_path = control / ".operator-control"
    original_control_lock = supervisor_module._exclusive_control_lock
    lock_attempted = threading.Event()

    @contextmanager
    def observed_control_lock(path):
        if path.resolve() == lock_path.resolve():
            lock_attempted.set()
        with original_control_lock(path):
            yield

    monkeypatch.setattr(
        supervisor_module,
        "_exclusive_control_lock",
        observed_control_lock,
    )
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig(
            "stop-wins-before-go",
            state,
            timeout_seconds=10,
            terminate_grace_seconds=0.1,
            control_directory=control,
        )
    )
    results = []

    def run_worker() -> None:
        results.append(
            supervisor.run(_child(f"open({str(marker)!r}, 'w').write('started'); " + _envelope()))
        )

    with original_control_lock(lock_path):
        worker = threading.Thread(target=run_worker, daemon=True)
        worker.start()
        assert lock_attempted.wait(timeout=5) is True
        # Write the same persistent control record while this test represents
        # the operator that acquired the control lock before the supervisor.
        supervisor_module._atomic_write_json(
            control / "GLOBAL.stop",
            {
                "schema_version": 1,
                "scope": "GLOBAL",
                "stopped": True,
                "stop_generation": 1,
                "requested_at": "2026-12-27T00:00:00+00:00",
                "reason": "stop-wins",
                "resumed_at": None,
            },
        )

    worker.join(timeout=8)
    assert not worker.is_alive()
    assert len(results) == 1
    assert results[0].status is InvocationStatus.INTERRUPTED
    assert results[0].reason_code == "OPERATOR_STOP_REQUESTED_BEFORE_GO_GLOBAL"
    assert supervisor.health().recovery_required is False
    assert marker.exists() is False


def test_control_directory_disappearing_inflight_stops_and_latches_unknown(
    tmp_path: Path,
) -> None:
    control = tmp_path / "controls"
    state = tmp_path / "health.json"
    ready = tmp_path / "child-ready"
    # Provision the directory before launching so removal is an unexpected loss.
    assert set_operator_stop(control, global_scope=True, reason="provision") is True
    assert clear_operator_stop(control, global_scope=True) is True
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig(
            "control-loss",
            state,
            timeout_seconds=20,
            terminate_grace_seconds=0.1,
            control_directory=control,
        )
    )
    results = []
    worker = threading.Thread(
        target=lambda: results.append(
            supervisor.run(
                _child(f"open({str(ready)!r}, 'w').write('ready'); import time; time.sleep(30)")
            )
        ),
        daemon=True,
    )
    worker.start()
    deadline = time.monotonic() + 5
    while not ready.exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert ready.exists() is True

    shutil.rmtree(control)
    worker.join(timeout=8)
    assert not worker.is_alive()
    assert len(results) == 1
    assert results[0].status is InvocationStatus.UNKNOWN_OUTCOME
    assert results[0].reason_code == ("OUTCOME_UNKNOWN_AFTER_OPERATOR_STOP_STATE_UNAVAILABLE")
    assert supervisor.health().recovery_required is True
    assert supervisor.health().operator_stop_state_unavailable is True
