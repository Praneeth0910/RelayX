# SENTINEL — one-shot worker supervisor runtime boundary

**Status:** bounded supervisor primitive implemented; operational M2 acceptance remains separate.  
**Implementation:** `backend/app/core/worker_runtime.py`  
**Security tests:** `backend/tests/platform/test_worker_runtime.py`

## Supported process boundary

The current implementation is POSIX-only. It launches the configured child in a new session and supervises the process group identified by the original child PID. On timeout, output overflow, or operator interruption it sends `SIGTERM`, waits for the configured grace period, then sends `SIGKILL` to that original process group. The group is checked even after the direct child exits, so an ordinary descendant retaining inherited stdout cannot evade escalation merely by outliving its group leader.

The child command is trusted configuration and must not daemonize, call `setsid()`, or otherwise escape its process group. POSIX process-group containment is not a kernel Job Object/cgroup boundary against a malicious child deliberately creating a new session. Do not use this primitive to supervise untrusted commands. Deployments requiring a stronger adversarial boundary must add and independently validate a cgroup/container policy before enabling it.

Windows is deliberately fail-closed and unsupported until the implementation can create the child suspended, assign it to a Job Object with kill-on-close semantics, and only then resume it. On Windows `run()` returns `PROCESS_FAILURE` / `UNSUPPORTED_PROCESS_TREE_CONTAINMENT` without launching the configured command or updating the state file. Direct-child `terminate()` / `kill()` is not represented as process-tree containment.

## Output and environment controls

- Total child stdout is capped at **65,536 bytes** (64 KiB). The configured cap may be lowered, never raised above this hard ceiling.
- Stdout is read incrementally in fixed-size chunks. The process group is terminated when the cap is exceeded; output is not persisted in health state or logs.
- Child stderr is discarded and stdin is disabled. Commands are argument arrays with `shell=False`.
- The child environment is an explicit allowlist. `PYTHONPATH` and `PYTHONHOME` are prohibited because they can change import resolution; arbitrary parent secrets are not inherited.
- Only the final JSON result envelope is parsed. It must be UTF-8, contain a known status, bounded operation ID, timezone-aware completion timestamp, valid processed count, and an exit code matching the declared status.

## Same-lane serialization and state

A POSIX `flock(LOCK_EX | LOCK_NB)` lock is held from before the previous-state read through child execution, heartbeat writes, and finalization. It is backed by a separate `.lock` file; the kernel releases the lock if the supervisor exits. A second invocation for the same state file fails before it starts a child or overwrites the first invocation's heartbeat. Atomic replacement is retained for crash-safe JSON state writes.

Health records contain only lane/process timing, process status, PID/heartbeat, and run identifiers. They do not store stdout, stderr, result payloads, operation/customer identifiers from the child envelope, or credentials. A process exit status is not itself proof of a durable business commit; a trusted adapter may emit `SUCCEEDED` only after its durable operation has completed.

## Explicit exclusions

This module is a supervisor primitive only. It does not create a worker schedule, queue poller, worker service, database adapter, callable binding, retry policy, TMS client, provider call, customer-message path, or deployment. It does not activate any runtime. M2 operational acceptance remains a separate gate and requires an approved adapter contract, persistence/lease/fencing/recovery design, PostgreSQL evidence, deployment/observability review, and explicit owner approval.

## Adversarial regression coverage

The tests exercise:
- fixed output ceiling and fail-closed overflow;
- a surviving grandchild that ignores `SIGTERM` while retaining stdout after its parent exits;
- SIGTERM delivery to the CLI in a separate process and verification that the child does not continue;
- concurrent same-lane invocation rejection before the second child is created;
- environment allowlist isolation, including `PYTHONPATH` and parent-secret exclusion;
- result-envelope/exit-code mismatch and malformed health-state rejection;
- explicit Windows fail-closed behavior (no child launch) rather than unsafe direct-child termination.

The Windows Job Object path is not implemented and is not claimed as supported or tested. All tests are local synthetic process tests; they do not exercise customer data, databases, external providers, TMS writes, production AWBs, or deployed workers.
