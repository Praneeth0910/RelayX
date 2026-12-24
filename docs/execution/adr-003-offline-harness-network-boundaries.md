# ADR-003 — Offline Harness Network and Evidence Boundaries

- **Status:** Proposed; offline CI verification pending
- **Date:** 2026-12-24
- **Scope:** Phase 0 fault-injection proxy and offline test harness only
- **Related:** [Phase 0 baseline report](phase-0-baseline-report.md), [experiment registry](experiment-registry.md), [benchmarks](benchmarks.md)

## Context

The Phase 0 fault proxy records request/response evidence while injecting controlled transport failures. Its proof files and logs can contain request targets and headers. Earlier review found that sensitive query parameters and arbitrary credential-bearing headers could escape redaction. A subsequent review found that a fragment could be preserved verbatim and that the Python network guard did not cover `socket.sendmsg` on platforms exposing it.

The harness is intended for offline deterministic testing. It is not a hardened network sandbox and must not be treated as the security boundary for credentials or live TMS traffic.

## Decisions

1. **Reject HTTP request-target fragments.** Origin-form request targets containing `#` are malformed and return HTTP 400 before upstream forwarding.
2. **Redact rejected fragments in evidence.** The path redactor replaces all fragment content with `#***REDACTED***`, including fallback parsing paths. Rejected input is still logged safely.
3. **Guard explicit `sendmsg` destinations where supported.** The audit monkeypatch checks a supplied destination and requires it to be loopback. On platforms without `socket.sendmsg`, the probe is skipped and the platform capability is recorded.
4. **Exercise parent and child Python processes.** The audit runner tests DNS, reverse DNS, bind, connect, connect_ex, sendto and sendmsg (where supported) in the parent process and a Python child instrumented through `sitecustomize`.
5. **Describe the guard accurately.** It is a Python-level test guard, not OS-enforced egress control. It does not constrain native extensions, alternate interpreters, uninstrumented processes, saved references to socket methods, or all possible network APIs.
6. **Do not use as the sole control for credentials.** Live credential use requires independent environment isolation, least-privilege sandbox credentials, secret handling, and owner authorization for the specific operation.

## Security invariants

- No synthetic canary secret may appear in proxy proof JSON or logs.
- Fragment-bearing request targets are never forwarded to the upstream server.
- Non-loopback destinations passed to guarded Python socket entry points are rejected before the underlying call.
- A successful audit run is evidence only for the exercised Python APIs/processes and tested source revision.
- Passing offline tests does not establish TMS provider idempotency, write semantics, or production network isolation.

## Verification plan

Run the following from the repository root:

```powershell
python -m compileall -q experiments/fault-proxy
python experiments/fault-proxy/audit_network.py
```

The audit runner executes the fault-proxy unittest suite with its Python-level loopback guard installed and verifies child-process guard behavior. GitHub Actions runs the same command on Ubuntu and Windows with Python 3.11. A platform without `sendmsg` reports coverage as not applicable; Linux CI exercises it.

The CI workflow and exact run URL, tested commit SHA, OS/Python versions, counts and outcome must be recorded in the Phase 0 report and benchmark register after the run completes. A pending or absent CI run is not a pass.

## Consequences

- Malformed fragment-bearing requests are rejected rather than transparently forwarded.
- Proofs/logs no longer preserve fragment content.
- Linux/POSIX audit coverage includes explicit-destination `sendmsg`.
- This increases confidence in the offline harness but does not authorize credentialed proxy use or any live TMS experiment.
- Any future proxy change that affects parsing, forwarding, proof persistence, or redaction must add a regression test and update the experiment registry.

## Open items

- Independent review of the new fragment and `sendmsg` changes.
- Successful cross-platform CI run on the current branch head.
- A maintained repository secret scanner remains desirable; the prior targeted pattern scan is not equivalent to a full secret-scanning product.
- Live TMS experiments A/B/C remain unverified and separately authorization-gated.
