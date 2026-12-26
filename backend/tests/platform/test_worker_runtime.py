"""Tests for the bounded one-shot worker process supervisor."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from app.core.worker_runtime import (
    InvocationStatus,
    OneShotWorkerSupervisor,
    SupervisorConfig,
    WorkerExitCode,
    read_worker_health,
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


@pytest.mark.skipif(os.name != "posix", reason="POSIX process-group containment required")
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


@pytest.mark.skipif(os.name != "posix", reason="POSIX process-group containment required")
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
@pytest.mark.skipif(os.name != "posix", reason="POSIX process-group containment required")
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


@pytest.mark.skipif(os.name != "posix", reason="POSIX process-group containment required")
def test_result_envelope_exit_code_mismatch_fails_closed(tmp_path: Path) -> None:
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig("offline-probe", tmp_path / "health.json")
    )
    result = supervisor.run(_child(_envelope("SUCCEEDED", 31)))
    assert result.status is InvocationStatus.PROCESS_FAILURE
    assert result.reason_code == "INVALID_RESULT_ENVELOPE"


@pytest.mark.skipif(os.name != "posix", reason="POSIX process-group containment required")
def test_missing_result_envelope_is_not_success(tmp_path: Path) -> None:
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig("offline-probe", tmp_path / "health.json")
    )
    result = supervisor.run(_child("print('not a result')"))
    assert result.status is InvocationStatus.PROCESS_FAILURE
    assert result.reason_code == "INVALID_RESULT_ENVELOPE"


@pytest.mark.skipif(os.name != "posix", reason="POSIX process-group containment required")
def test_child_start_failure_is_classified_without_success(tmp_path: Path) -> None:
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig("offline-probe", tmp_path / "health.json")
    )
    result = supervisor.run([str(tmp_path / "missing-executable")])
    assert result.status is InvocationStatus.PROCESS_FAILURE
    assert result.reason_code == "CHILD_START_FAILED"


@pytest.mark.skipif(os.name != "posix", reason="POSIX process-group containment required")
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
    assert second.status is InvocationStatus.TIMED_OUT
    assert second.exit_code == int(WorkerExitCode.TIMED_OUT)
    health = supervisor.health()
    assert health.last_status is InvocationStatus.TIMED_OUT
    assert health.last_success_at == first.finished_at


@pytest.mark.skipif(os.name != "posix", reason="POSIX process-group containment required")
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
    }
    state.write_text("{truncated", encoding="utf-8")
    health = read_worker_health(state, lane="offline-probe")
    assert health.supervisor_alive is False
    assert health.last_success_at is None


@pytest.mark.skipif(os.name != "posix", reason="POSIX process-group containment required")
def test_health_does_not_claim_fresh_success_from_a_liveness_flag(tmp_path: Path) -> None:
    state = tmp_path / "health.json"
    supervisor = OneShotWorkerSupervisor(SupervisorConfig("offline-probe", state))
    result = supervisor.run(_child(_envelope()))
    health = supervisor.health()
    assert health.supervisor_alive is False
    assert health.last_success_at == result.finished_at
    assert health.last_finished_at == result.finished_at


@pytest.mark.skipif(os.name != "posix", reason="POSIX process-group containment required")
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


@pytest.mark.skipif(os.name != "posix", reason="POSIX process-group containment required")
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
    assert result_holder[0].status is InvocationStatus.PROCESS_FAILURE
    assert supervisor.health().supervisor_alive is False


@pytest.mark.skipif(os.name == "nt", reason="POSIX signal delivery is required")
@pytest.mark.skipif(os.name != "posix", reason="POSIX process-group containment required")
def test_cli_sigterm_terminates_child_and_records_interrupted_state(tmp_path: Path) -> None:
    state = tmp_path / "health.json"
    marker = tmp_path / "child-survived"
    child_code = f"import time; time.sleep(1.5); open({str(marker)!r}, 'w').write('alive')"
    parent = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "app.core.worker_runtime",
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
    assert parent.returncode == int(WorkerExitCode.INTERRUPTED), (stdout, stderr)

    final_health = read_worker_health(state, lane="signal-probe")
    assert final_health.supervisor_alive is False
    assert final_health.last_status is InvocationStatus.INTERRUPTED
    assert final_health.last_success_at is None
    time.sleep(1.7)
    assert marker.exists() is False


@pytest.mark.skipif(os.name != "posix", reason="POSIX process-group containment required")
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
@pytest.mark.skipif(os.name != "posix", reason="POSIX process-group containment required")
def test_invalid_health_shapes_fail_closed(tmp_path: Path, payload: str) -> None:
    state = tmp_path / "health.json"
    state.write_text(payload, encoding="utf-8")
    health = read_worker_health(state, lane="offline-probe")
    assert health.supervisor_alive is False
    assert health.last_success_at is None


def test_stdout_limit_fails_closed_without_persisting_child_output(tmp_path: Path) -> None:
    state = tmp_path / "health.json"
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig("offline-probe", state, max_output_bytes=1024)
    )
    marker = "SECRET-OUTPUT-MUST-NOT-BE-PERSISTED"
    result = supervisor.run(_child(f"print({marker!r} * 200)"))
    assert result.status is InvocationStatus.PROCESS_FAILURE
    assert result.reason_code == "OUTPUT_LIMIT_EXCEEDED"
    assert marker not in state.read_text(encoding="utf-8")


def test_grandchild_is_killed_when_group_leader_exits_first(tmp_path: Path) -> None:
    state = tmp_path / "health.json"
    marker = tmp_path / "grandchild-survived"
    grandchild = (
        "import signal, time; "
        "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
        f"time.sleep(1.2); open({str(marker)!r}, 'w').write('alive')"
    )
    parent = (
        "import subprocess, sys; "
        f"subprocess.Popen([sys.executable, '-c', {grandchild!r}]); "
        "raise SystemExit(0)"
    )
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig(
            "offline-probe",
            state,
            timeout_seconds=5,
            terminate_grace_seconds=0.1,
            heartbeat_interval_seconds=0.1,
            heartbeat_stale_after_seconds=1,
        )
    )
    result = supervisor.run(_child(parent))
    assert result.status is InvocationStatus.PROCESS_FAILURE
    assert result.reason_code == "DESCENDANT_PROCESS_REMAINS"
    time.sleep(1.4)
    assert marker.exists() is False


def test_same_lane_lock_rejects_second_child_before_creation(tmp_path: Path) -> None:
    state = tmp_path / "health.json"
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig(
            "offline-probe",
            state,
            timeout_seconds=5,
            heartbeat_interval_seconds=0.1,
            heartbeat_stale_after_seconds=1,
        )
    )
    first_results = []
    first = threading.Thread(
        target=lambda: first_results.append(
            supervisor.run(_child("import time; time.sleep(0.5); " + _envelope()))
        ),
        daemon=True,
    )
    first.start()
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and not supervisor.health().supervisor_alive:
        time.sleep(0.02)
    assert supervisor.health().supervisor_alive is True

    second_marker = tmp_path / "second-child-started"
    with pytest.raises(RuntimeError, match="already holds"):
        supervisor.run(
            _child(f"open({str(second_marker)!r}, 'w').write('started'); " + _envelope())
        )
    first.join(timeout=4)
    assert not first.is_alive()
    assert first_results[0].status is InvocationStatus.SUCCEEDED
    assert second_marker.exists() is False


def test_environment_allowlist_rejects_python_path_overrides(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="PYTHONPATH and PYTHONHOME"):
        SupervisorConfig(
            "offline-probe",
            tmp_path / "health.json",
            environment_allowlist=("PATH", "PYTHONPATH"),
        )


@pytest.mark.skipif(os.name != "nt", reason="Windows-only fail-closed contract")
def test_windows_runtime_fails_closed_before_child_start(tmp_path: Path) -> None:
    marker = tmp_path / "must-not-start"
    supervisor = OneShotWorkerSupervisor(
        SupervisorConfig("offline-probe", tmp_path / "health.json")
    )
    result = supervisor.run(_child(f"open({str(marker)!r}, 'w').write('started')"))
    assert result.status is InvocationStatus.PROCESS_FAILURE
    assert result.reason_code == "UNSUPPORTED_PROCESS_TREE_CONTAINMENT"
    assert marker.exists() is False
