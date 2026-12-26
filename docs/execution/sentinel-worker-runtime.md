# SENTINEL — one-shot worker supervisor boundary

**Implementation:** `backend/app/core/worker_supervisor.py`  
**Platform/security tests:** `backend/tests/platform/test_worker_supervisor.py`  
**Status:** implementation candidate; M2 operational acceptance remains separate.

## Process containment

The supervisor starts one trusted configured command and contains its descendants.

- **POSIX:** the child starts a new session and is supervised through its process group. On timeout, output overflow, retained stdout, interruption, or a descendant remaining after leader exit, the supervisor signals the original process group with `SIGTERM`, waits the configured grace period, then escalates to `SIGKILL`. It checks the group even after the direct child exits and before accepting a success envelope.
- **Windows:** the supervisor creates a kill-on-close Job Object. A gated Python bootstrap waits until it has been assigned to the Job Object before launching the configured worker; the worker and its descendants inherit the Job Object. Before accepting a success result, the supervisor queries the Job Object's active process count. Remaining processes cause failure and Job Object termination.
- **POSIX trust boundary:** process groups do **not** contain a descendant that deliberately calls `setsid()` (or otherwise escapes its session). The configured child must therefore be trusted not to daemonize or escape its process group. This primitive is not a hostile-code sandbox. A deployment that must run untrusted commands requires a stronger cgroup/container/sandbox boundary and independent validation before use.
- A leader exiting with a valid `SUCCEEDED` envelope is not enough: the supervisor returns success only after the contained process group / Job Object has no active descendants.

## Output and environment controls

- Child stdout is read incrementally in fixed-size chunks, retaining no more than **65,536 bytes (64 KiB)**. The hard ceiling cannot be raised by configuration.
- Overflow fails closed, terminates the full contained process tree, and never stores the output in the health record.
- Child stderr is discarded, stdin is disabled unless used by the gated Windows bootstrap, and the command is an argument sequence with `shell=False`.
- The child receives an explicit environment allowlist. `PYTHONPATH` and `PYTHONHOME` are excluded to prevent parent-controlled import-path changes.
- The result envelope must be valid UTF-8 JSON with a known status, bounded operation ID, timezone-aware completion timestamp, valid processed count, and an exit code matching the declared status.

## Same-lane serialization and health state

A non-blocking exclusive lock is held from before the prior state read through heartbeat writes, child execution, and finalization. POSIX uses `flock`; Windows uses `msvcrt.locking`. A second independent process using the same state file returns `WORKER_ALREADY_RUNNING` before its configured child is launched and cannot overwrite the first process's heartbeat/result. JSON state updates remain atomic.

Health records contain only lane/process timing, process status, PID/heartbeat and run identifiers. Child stdout, stderr, operation payloads, customer identifiers and secrets are not persisted. Process completion is not proof of a durable business operation; only a trusted adapter may emit `SUCCEEDED` after its own durable commit.

## Explicit exclusions and acceptance

This is a one-shot supervisor primitive only. It does not bind business worker callables, create a scheduler/queue poller/worker service, add a Docker service, alter database roles, enable providers, contact customers, perform TMS writes, run the sandbox experiment, or deploy anything.

M2 operational acceptance remains separate and requires the complete adapter/lease/fencing/recovery contract, PostgreSQL evidence, security/platform review, deployment/observability review and explicit owner approval. This PR does not pass M0, accept M2, or authorize runtime activation.

## Regression coverage

The platform suite includes output-overflow fail-closed behavior; a leader that exits with a valid success envelope while a long-lived descendant redirects stdout/stderr to `DEVNULL`; a stubborn descendant retaining stdout; same-lane contention from both threads and an independent Python process; environment filtering; timeout/signal handling; malformed result and health records; and Windows Job Object behavior on the dedicated Windows test runner.
