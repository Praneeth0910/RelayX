# SENTINEL — one-shot worker supervisor boundary

**Implementation:** `backend/app/core/worker_supervisor.py`

**Platform/security tests:** `backend/tests/platform/test_worker_supervisor.py`
**Status:** implementation candidate; M2 operational acceptance remains separate.

## Process containment

The supervisor starts one caller-supplied argument sequence and contains its descendants. It does not enforce an executable or argv allowlist; the caller/launcher must be trusted to select the command. The CLI accepts the child command after `--`, so do not expose this interface to an untrusted caller.

- **POSIX:** the child starts a new session and is supervised through its process group. On timeout, output overflow, retained stdout, interruption, or a descendant remaining after leader exit, the supervisor signals the original process group with `SIGTERM`, waits the configured grace period, then escalates to `SIGKILL`. It checks the group even after the direct child exits and before accepting a success envelope.
- **Windows:** the supervisor creates a kill-on-close Job Object. A gated Python bootstrap waits until it has been assigned to the Job Object before launching the configured worker; the worker and its descendants inherit the Job Object. Before accepting a success result, the supervisor queries the Job Object's active process count. Remaining processes cause failure and Job Object termination.
- **Linux process-group boundary:** before the GO token is released, the bootstrap installs `PR_SET_NO_NEW_PRIVS` plus an inherited seccomp filter. It verifies `seccomp_data.arch` against the host's supported native ABI before interpreting syscall numbers, kills the process on ABI mismatch, and denies `setpgid`, `setsid`, `unshare` and `setns`. On x86_64 it also denies x32 syscall-number variants. Descendants therefore cannot detach into a different process group/session or change namespaces through those syscalls; the supervisor's recorded process group remains the cleanup boundary. The kernel filter is installed before the configured command starts and failure to install it is fail-closed.
- **POSIX trust boundary:** this is still not a general hostile-code sandbox. It does not claim comprehensive syscall isolation or protect against kernel exploits/privileged external actors. The configured command must remain trusted; deployments requiring arbitrary untrusted code should use an independently validated delegated cgroup/container sandbox.
- A leader exiting with a valid `SUCCEEDED` envelope is not enough: the supervisor returns success only after the contained process group / Job Object has no active descendants.

## Output and environment controls

- Child stdout is read incrementally in fixed-size chunks, retaining no more than **65,536 bytes (64 KiB)**. The hard ceiling cannot be raised by configuration.
- Overflow fails closed, terminates the full contained process tree, and never stores the output in the health record.
- Child stderr is discarded, stdin is disabled unless used by the gated Windows bootstrap, and the command is an argument sequence with `shell=False`. This prevents shell interpretation but does not restrict which executable or arguments a caller selects.
- The child receives an explicit environment allowlist. `PYTHONPATH` and `PYTHONHOME` are excluded to prevent parent-controlled import-path changes.
- The result envelope must be valid UTF-8 JSON with a known status, bounded operation ID, timezone-aware completion timestamp, valid processed count, and an exit code matching the declared status.

## Same-lane serialization and health state

A non-blocking exclusive lock is held from before the prior state read through heartbeat writes, child execution, and finalization. POSIX uses `flock`; Windows uses `msvcrt.locking`. A second independent process using the same state file returns `WORKER_ALREADY_RUNNING` before its configured child is launched and cannot overwrite the first process's heartbeat/result. JSON state updates remain atomic.

Health records contain only lane/process timing, process status, PID/heartbeat and run identifiers. Child stdout, stderr, operation payloads, customer identifiers and secrets are not persisted. The CLI emits one structured result JSON object, but the supervisor does not retain a durable run history or capture worker diagnostic stderr; operators must not mistake the latest state file for an audit log. Process completion is not proof of a durable business operation; only a trusted adapter may emit `SUCCEEDED` after its own durable commit.

## Explicit exclusions and acceptance

This is a one-shot supervisor primitive only. It does not bind business worker callables, create a scheduler/queue poller/worker service, add a Docker service, alter database roles, enable providers, contact customers, perform TMS writes, run the sandbox experiment, or deploy anything.

M2 operational acceptance remains separate and requires the complete adapter/lease/fencing/recovery contract, PostgreSQL evidence, security/platform review, deployment/observability review and explicit owner approval. This PR does not pass M0, accept M2, or authorize runtime activation.

## Regression coverage

The platform suite includes output-overflow fail-closed behavior; a leader that exits with a valid success envelope while a long-lived descendant redirects stdout/stderr to `DEVNULL`; a stubborn descendant retaining stdout; same-lane contention from both threads and an independent Python process; environment filtering; timeout/signal handling; malformed result and health records; and Windows Job Object behavior on the dedicated Windows test runner.


## Restart and ambiguous outcomes

Once the durable state records `launch_committed=true`, the configured command may have begun. A timeout, supervisor SIGINT/SIGTERM, missing or malformed result envelope, process-tree cleanup failure, or explicit `UNKNOWN_OUTCOME` is therefore recorded as `UNKNOWN_OUTCOME` and latches the lane for reconciliation. Killing the process tree is not evidence that a TMS or database-side effect did not commit.

The latch survives clean process exit and blocks every subsequent invocation. When cleanup could not be verified, the recorded child/process-group identity is retained; later invocations may retry containment cleanup while the lane remains blocked. They must not clear the outcome latch or replay the command. Only a run whose durable state proves that GO was never released may be recorded as `INTERRUPTED` and retried automatically. A bootstrap-level `CHILD_START_FAILED` is retained as a known start failure.

## Stop and observability limits

SIGINT/SIGTERM to the one-shot supervisor requests shutdown of that invocation; after launch commit, the business outcome is quarantined as unknown. This primitive does **not** provide an independent persisted global or per-lane operator kill switch. `ENABLE_WORKER_SCHEDULER=false` prevents a future scheduler tick only; it is not an in-flight cancellation mechanism.

The supervisor exposes structured one-shot JSON output and an atomic latest-state file with process liveness, heartbeat, run identifiers, outcome status and reconciliation latch. It does not export metrics, retain a run history, publish queue-age/backlog telemetry, or provide alert delivery. The scheduler scaffold's heartbeat is in-memory and its structured logs do not constitute durable worker observability.

The repository currently has no worker or scheduler Compose service. No business callable is bound to this supervisor, and no recurring schedule is configured. The deployment/observability architecture document is a target design, not evidence that these runtime components are deployed.
