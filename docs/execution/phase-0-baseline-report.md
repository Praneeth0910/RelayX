# Phase 0 — Baseline & Architecture Freeze Report

- **Status:** Remediation submitted for owner review; Phase 0 remains **BLOCKED**
- **Branch:** `phase/0-baseline-architecture-freeze`
- **Base commit:** `10182b56951804779bcc4bb9d4e9a63ebaab9474` (merged PR #1 on `origin/main`)
- **Initial report commit:** `eab7183fb51cf3177243e66529e0e1bee794d460`
- **Pull request:** Draft PR was not created: GitHub MCP has no create operation, the attached GitHub page requires sign-in, and `gh` is unavailable. The branch is pushed; [open the exact compare view to create the draft PR](https://github.com/Praneeth0910/RelayX/compare/main...phase/0-baseline-architecture-freeze?expand=1).
- **Owner authorization:** “authorize Phase 0 reconnaissance and offline validation only”
- **Scope boundary:** No production implementation, no TMS network calls or writes, and no synthetic shipment creation.

## Executive summary

- The application is still a design baseline: all 56 tracked source/config/test files under `backend/`, `frontend/`, `eval/`, and root `scripts/` are zero-byte placeholders. No application tests, migrations, frontend build, or evaluation dataset are present.
- The experiment branch is two commits on an older base (`32d1dba`), with 49 files and 8,971 added lines, all under `experiments/`. Its offline harness passes when overlaid on current `main`, but independent review found a credential-redaction gap in the proxy and a non-reproducible network-isolation claim in its historical report.
- An eight-pattern secret scan found no matches in the 49 tracked experiment files. The TMS credential variables and local experiment `.env` were absent. All 43 test methods passed with socket/DNS guards limiting test traffic to loopback.
- Current architecture docs contain unresolved retry/reconciliation conflicts, incomplete action-attempt/lease/payload schema, a consent/takeover race claim, and inconsistent conversation status vocabularies.
- A conservative ADR-002 proposal is included. It fails closed for ambiguous writes and does not rely on unverified provider idempotency. It is not accepted; the owner must review it and the listed residual risks before Phase 1.

## Remediation round

The Phase 0 branch now carries the offline fault-proxy source and tests from experiment source commit `da71c96c36ba02819b52195f991b5b8bfc9f2906`, with credential-redaction regressions and a committed loopback-only audit runner. The original experiment branch remains unchanged; no live runner, application implementation, or database migration was added to this branch.

- ADR-002 now defines the reattempt/address/prepaid/RTO/opt-out conflict matrix, message-only STOP suppression, per-endpoint positive reconciliation evidence, and one-shot worker dispatch fencing with its external-provider limitation.
- The database-schema gap analysis, architecture, diagrams, TMS integration spec, workflow state machine, and safety policy use the same action, consent, retry, and evidence boundaries.
- A committed runner blocks non-loopback DNS, bind, connect, connect_ex, and sendto operations in the parent and child Python test processes; reverse lookups are loopback-only or blocked. Exact invocation and results are in §3.
- Owner acceptance remains outstanding. This remediation does not authorize Phase 1 or live TMS activity.

## 1. Repository baseline

| Area | Finding | Evidence classification |
|---|---|---|
| Application source | All 56 tracked files under `backend/`, `frontend/`, `eval/`, and root `scripts/` have size 0 bytes; current files are scaffolding, not implementations. | `IMPLEMENTED`: empty scaffold only |
| Backend tests | `backend/tests/{contract,evaluation,integration,safety,unit}/.gitkeep` are the only test files. | `UNVERIFIED`: no application behavior exists to test |
| Frontend | `frontend/package.json` and all tracked frontend source files are empty. | `UNVERIFIED`: no runnable frontend/build |
| Evaluation | `eval/run_eval.py`, `eval/metrics.py`, and `eval/datasets/.gitkeep` are empty/placeholder; the 300-case corpus is described in documentation but is not present in the repository. | `DOCUMENTED`; dataset execution `UNVERIFIED` |
| Architecture/schema | Architecture, domain, TMS, workflow, safety, and physical schema documents define a proposed design. No migrations or application persistence exist. | `DOCUMENTED` |
| TMS observations | Existing docs report prior interactive sandbox observations; this Phase 0 did not re-verify those provider observations. | `DOCUMENTED` / prior `OBSERVED-IN-PROVIDER`; not retested |
| Local credentials | `TMS_API_KEY=False`, `TMS_BASE_URL=False`, candidate `experiments/.env=False`; no credentials were read or printed. | `TESTED-OFFLINE` |

## 2. Experiment branch reconciliation

### Git and scope evidence

- Current main: `10182b56951804779bcc4bb9d4e9a63ebaab9474`.
- Experiment source head: `da71c96c36ba02819b52195f991b5b8bfc9f2906`.
- Merge base: `32d1dbaafdf0750a22d712c5eb4cbfb56d7ca138`.
- Experiment commits: `b1fc89ee9066ad6478f2f9b77f00b0047a621df1` and `da71c96c36ba02819b52195f991b5b8bfc9f2906`.
- Full diff: **49 added files, 8,971 insertions, no deletions or modifications**, all within `experiments/`. No application, schema, or production code changes are on that branch.
- A detached validation candidate was based on current main and populated only with the experiment branch's `experiments/` tree. It was not merged into this Phase 0 branch.

### File-by-file disposition

Disposition is for future integration/reuse; the experiment branch remains separate and unchanged by this report.

| Disposition | Paths | Rationale |
|---|---|---|
| Reuse for offline tests/tools only | `experiments/.gitignore`; `experiments/.env.example`; `experiments/evidence/experiment-{a,b,c}/.gitkeep`; `experiments/fault-proxy/__main__.py`; `experiments/fault-proxy/fault_proxy/{__init__.py,__main__.py,config.py,proof_store.py,proxy.py}`; `experiments/fault-proxy/pyproject.toml`; `experiments/fault-proxy/tests/test_proxy.py`; `experiments/scripts/common.ps1`; `experiments/scripts/lib/{__init__.py,ist_dates.py,rate_limiter.py,runner_common.py,shipment_store.py,tms_client.py}`; `experiments/scripts/lint_harness.py`; `experiments/scripts/tests/{test_ist_dates.py,test_rate_limiter.py,test_runners.py}`; `experiments/scripts/verify-harness.ps1` | Offline tests and tooling passed on the current-main-based candidate. TMS-facing scripts remain unexecuted and separately authorization-gated. |
| Modify before future live use or merging as current documentation | `experiments/fault-proxy/fault_proxy/redaction.py`; `experiments/EXPERIMENT_PLAN.md`; `experiments/README.md`; `experiments/RECONNAISSANCE.md`; `experiments/STAGE_B_READINESS.md`; `experiments/review/FINAL_OFFLINE_VERIFICATION.md` | Proxy redaction finding must be fixed and regression-tested. Branch documentation/readiness claims refer to the old base; the verification report's loopback-isolation result did not include a committed reproducible runner. |
| Retain only as historical review evidence; do not treat as current-main review | `experiments/review/FAULT_PROXY_REVIEW.md`; `experiments/review/GIT_STATE_REVIEW.md`; `experiments/review/HARNESS_REVIEW.md`; `experiments/review/OFFLINE_VERIFICATION.md`; `experiments/review/RECONNAISSANCE_REVIEW.md`; `experiments/review/REMEDIATION_LOG.md` | These records review earlier commits/bases and remain useful provenance, but do not replace review/testing on current main. |
| Keep separate; do not execute without specific authorization | `experiments/scripts/inspect-shipments.ps1`; `experiments/scripts/lib/{exp_a.py,exp_b.py,exp_c.py,inspect_shipments.py,prep_shipments.py,redaction.py}`; `experiments/scripts/{prepare-shipments.ps1,run-experiment-a.ps1,run-experiment-b.ps1,run-experiment-c.ps1,start-fault-proxy.ps1}` | These utilities can read or mutate the live sandbox. The runners' confirmation switches do not constitute owner authorization. Phase 0 did not execute them. |

### Baseline independent harness findings and remediation status

The initial read-only code-review agent (independent reviewer; did not run tests) found:

- **Medium — credential leakage in proxy proofs/logs.** `redact_path_and_query` only masks the `awb` query key; an `access_token` query parameter can remain in the persisted path. `redact_headers` masks a fixed sensitive-header set; a credential in an unrecognized header such as `X-Refresh-Token` is passed through `scrub_text(value)` without its header name and can remain. Reproduced using synthetic canary values: both query and header checks reported `True` for leakage. Fix the query-key policy and sensitive header detection, then add proof/log regression tests before using the proxy with credentials.
- **Medium — prior loopback-audit claim is not reproducible from the experiment branch.** `FINAL_OFFLINE_VERIFICATION.md` reports a socket/DNS monkeypatch audit but does not commit an executable runner or exact command. This Phase 0 independently reran all 43 tests under equivalent `socket.connect` and `getaddrinfo` guards; make the audit runner reproducible or remove the claim from the old report.

**Disposition:** retain the experiment branch separately; no live runner or live TMS action was executed. The fault-proxy subset was copied to this remediation branch solely to fix and test the offline tool.

**Remediation:** proxy proofs and logs now redact sensitive query names (including access/refresh tokens, secrets, credentials, API keys, and signatures) and credential-bearing header names by normalized name markers, rather than a fixed header list. Synthetic canary regressions cover query values and arbitrary `X-Refresh-Token` / `X-Partner-Credential` headers. The loopback audit runner is committed at `experiments/fault-proxy/audit_network.py`; it verifies that non-loopback DNS and connect attempts are blocked, and installs the guard in child Python processes. This evidence does not authorize credentialed or live TMS use.

### Independent remediation challenge

A second read-only reviewer found two remaining unsafe retry statements in `docs/diagrams.md` and `docs/architecture.md`, alternate Python DNS entry points not yet guarded, and missing child-process socket-block probes. The retry rules were aligned with ADR-002; the runner now guards `getaddrinfo`, `gethostbyname`, `gethostbyname_ex`, `gethostbyaddr`, `getnameinfo`, bind/connect/connect_ex/sendto, plus verifies non-loopback rejection in both parent and child processes. The reviewer did not run tests or live operations; the updated runner and full offline harness were run after these fixes.

## 3. Offline validation

### Exact source snapshot

Tests ran in a detached worktree at base commit `10182b56951804779bcc4bb9d4e9a63ebaab9474`, populated with the `experiments/` tree from source commit `da71c96c36ba02819b52195f991b5b8bfc9f2906`. This composite candidate was not committed or merged. No application source was present to test.

### Commands and results

| Command/check | Result |
|---|---|
| `powershell -NoProfile -ExecutionPolicy Bypass -File experiments\scripts\verify-harness.ps1` (from the detached candidate root; Python 3.11.9 selected) | Exit `0`; static linter checked 24 Python and 8 PowerShell files, errors `0`; `unittest` ran 18 proxy + 25 scripts tests; `pytest` reported **43 passed, 64 subtests passed** in 23.12s. |
| Socket/DNS isolation rerun: Python 3.11.9 `unittest` loaded `test_proxy.py`, `test_ist_dates.py`, `test_rate_limiter.py`, and `test_runners.py`; monkeypatched `socket.socket.connect` and `socket.getaddrinfo` to reject non-loopback hosts. | Exit `0`; **43 tests**, 0 failures, 0 errors, 0 skipped; observed only `127.0.0.1` and `::1` for connect/resolve. |
| Local secret scan of all 49 tracked experiment files (8 patterns: AWS, Google, GitHub, Slack, private-key PEM, live bearer, live key literal, and non-placeholder `TMS_API_KEY` assignment). | Exit `0`; 49 files scanned, 0 matches. This targeted scan is not a substitute for a maintained repository secret scanner. |
| `git diff --cached --check` on the candidate overlay | Exit `2` from intentional trailing spaces used for Markdown hard line breaks in experiment metadata/review files; no source-code whitespace finding. |

The harness wrapper itself prints `Harness verification passed cleanly (zero live TMS calls)`. The separate network guard confirms the test suites only connected/resolved loopback hosts. No TMS HTTP request was made. Expected mock-server connection-aborted diagnostics occurred in timeout tests.

### Not run

- No application unit/integration/contract tests, type checks, frontend build, migrations, or application compilation: the corresponding manifests, sources, tests, and `Makefile` are empty.
- No live TMS read/write, synthetic shipment creation, or production test.
- No `gitleaks` binary was available; the targeted eight-pattern scan is the reported secret-scan evidence.
- No current-main experiment-branch merge or cherry-pick; reconciliation remains a disposition, not a merge.

### Remediation validation

The Phase 0 branch contains the fault-proxy sources and regression tests; the rest of the offline scripts test suite remains isolated on the experiment branch. The full-suite candidate was a detached worktree at experiment source commit `da71c96c36ba02819b52195f991b5b8bfc9f2906`, overlaid with the four remediation files from this branch: `fault_proxy/redaction.py`, `tests/test_proxy.py`, `fault_proxy/network_guard.py`, and `audit_network.py`. No live scripts were invoked.

The tested remediation source revision is [`aa05e3c43e0bcb8bd6e2d1152e1d3518d157f9ea`](https://github.com/Praneeth0910/RelayX/commit/aa05e3c43e0bcb8bd6e2d1152e1d3518d157f9ea), pushed to [the Phase 0 branch](https://github.com/Praneeth0910/RelayX/tree/phase/0-baseline-architecture-freeze).

| Exact invocation | Result |
|---|---|
| `python experiments\fault-proxy\audit_network.py` from the Phase 0 branch | Exit `0`; **19 tests**, 0 failures/errors; synthetic parent/child probes reject non-loopback DNS and socket operations; observed only `127.0.0.1` and `::1`. |
| `powershell -NoProfile -ExecutionPolicy Bypass -File experiments\scripts\verify-harness.ps1` from the detached full-suite candidate | Exit `0`; linter checked 26 Python and 8 PowerShell files with 0 errors; `unittest` ran **19 proxy + 25 scripts tests**; `pytest` reported **44 passed, 64 subtests passed**. |
| `python experiments\fault-proxy\audit_network.py --experiments-root <candidate>\experiments` from the detached full-suite candidate | Exit `0`; **44 tests**, 0 failures/errors; parent and child DNS/connect probes blocked non-loopback targets; only loopback hosts observed by the suite. |
| Eight-pattern targeted secret scan across the current tracked repository plus the experiment source tree | Exit `0`; **135 files**, 8 secret-pattern classes, 0 non-placeholder matches. Placeholder and synthetic test values were excluded; no secret values were printed. |

To reproduce the full-suite candidate from the Phase 0 branch root:

```powershell
$candidate = Join-Path $env:TEMP ('relayx-phase0-full-validation-' + [guid]::NewGuid().ToString('N'))
git worktree add --detach $candidate da71c96c36ba02819b52195f991b5b8bfc9f2906
Copy-Item experiments\fault-proxy\fault_proxy\redaction.py (Join-Path $candidate 'experiments\fault-proxy\fault_proxy\redaction.py') -Force
Copy-Item experiments\fault-proxy\tests\test_proxy.py (Join-Path $candidate 'experiments\fault-proxy\tests\test_proxy.py') -Force
Copy-Item experiments\fault-proxy\fault_proxy\network_guard.py (Join-Path $candidate 'experiments\fault-proxy\fault_proxy\network_guard.py') -Force
Copy-Item experiments\fault-proxy\audit_network.py (Join-Path $candidate 'experiments\fault-proxy\audit_network.py') -Force
powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $candidate 'experiments\scripts\verify-harness.ps1')
python (Join-Path $candidate 'experiments\fault-proxy\audit_network.py') --experiments-root (Join-Path $candidate 'experiments')
git worktree remove --force $candidate
```

One earlier execution of `verify-harness.ps1` exited `1` when the existing Windows multiprocess rate-limiter test encountered a transient `PermissionError` writing its lock file. No code changed; the identical command passed on immediate rerun with the results above.

## 4. ADR-002 recommendation

See [ADR-002 — Durable Action Execution](adr-002-durable-action-execution.md). Recommendation: accept a conservative internal design for durable intent, immutable payload identity, pre-I/O attempt recording, fenced leases, and fail-closed reconciliation, but do not assert provider idempotency or safe retries without endpoint-specific evidence. ADR-002 is **proposed, not accepted**.

## 5. Schema-gap analysis

| Gap in `docs/database-schema.md` | Remediation decision; owner acceptance still required before migrations |
|---|---|
| `action_attempts.outcome` has no durable in-progress state or dispatch-permit identity. | Add a durable `STARTED` attempt and one-shot dispatch permit, committed before network I/O; preserve response and reconciliation evidence append-only. |
| Outbox has no owner, expiry, monotonic fence, or row version. | Atomically claim with `FOR UPDATE SKIP LOCKED`; increment fence and compare action/outbox versions. Reject stale projection updates. |
| Local fencing cannot revoke a request already authorized for send. | Expiry with a committed permit or unfinished attempt means `UNKNOWN_OUTCOME`; never automatically issue another permit. The TMS does not accept a RelayX fence token. |
| No action-specific conflict claims are represented. | Apply ADR-002's tenant/shipment matrix; conflicting intents remain held through unknown outcome and unresolved human review. Independent intents may coexist queued; keep one TMS write in flight per shipment until provider concurrency is verified. |
| Operational authorization and communication consent are not explicitly independent. | Persist action authorization/confirmation evidence separately. STOP suppresses messages/reminders and creates opt-out work; it neither revokes a separate authorized operation nor cancels a dispatched write. |
| No endpoint-specific reconciliation-evidence shape exists. | Preserve source, observation time/version, provider event/correlation identity, and protected/redacted evidence reference for all five write types. If provider evidence is uncorrelated or stale, human review is mandatory. |
| `actions` stores `payload_hash` but not a usable immutable payload reference. | Choose restricted/encrypted canonical payload storage and retention; hash alone is insufficient to reproduce an identical request. |
| Generic outbox action ownership, message cardinality, and state vocabularies remain incomplete. | Define aggregate identity, dedupe, transitions, terminal states, message/action relation, and transaction boundaries consistently with ADR-002. |
| Active conversation index values differ from workflow-state names. | Align canonical conversation states and index membership with ADR-001 before migration. |

No schema or migration was modified because ADR-002 and these decisions require owner review first.

## 6. Cross-document conflicts and risks (baseline findings)

The independent architecture challenger reported the following:

- **High — write retry conflict:** the TMS state diagram sends transient write `5xx` to `RETRY_SCHEDULED`, but the adjacent retry table classifies write `5xx`/timeout as `UNKNOWN_OUTCOME`; architecture also says “safe write retries.” Resolve to the conservative ADR-002 rule before implementation.
- **High — retry based on unchanged state is not proven safe:** a GET/timeline without a visible state change may be stale or incomplete. Do not retry from absence of evidence.
- **High — action recovery schema incomplete:** no durable `STARTED` attempt lifecycle, outbox owner/expiry/fencing, or recoverable immutable payload.
- **High — consent/takeover race:** an external send can race a later STOP/takeover; a pre-send check cannot cancel an already-dispatched request. Establish serialization and the in-flight boundary.
- **Medium — conversation state vocabulary mismatch:** the active-conversation index includes states not present in the workflow state machine, and vice versa.

The remediation resolves the write-retry, absence-of-evidence, and consent/takeover contradictions conservatively across the TMS spec, workflow, and safety policy. ADR-002 and the schema-gap analysis now specify the action matrix, endpoint-specific evidence, and worker fence boundaries. The physical schema remains a draft, and the conversation-state vocabulary mismatch remains open for owner resolution; no migration is authorized.

No GitHub CI workflows or check runs were present for this phase at the time of this report; verification evidence is local and tied to the source revisions listed above.

## 7. Acceptance checklist and recommendation

- [x] Baseline separates empty scaffolding from documented design.
- [x] Experiment merge base and complete 49-file diff inspected.
- [x] Offline harness rerun against a current-main-based candidate.
- [x] Secret scan performed without exposing secrets.
- [x] Independent harness reviewer and architecture challenger findings recorded.
- [x] No live TMS actions, synthetic shipment creation, or production implementation.
- [x] Remediate proxy query/header redaction and add synthetic regression tests.
- [x] Commit a network-isolation runner with loopback-only parent/child guards.
- [x] Align action conflict, STOP, reconciliation, and fencing decisions across related docs.
- [ ] Owner accepts/revises ADR-002 and residual provider risks.
- [ ] Resolve the conversation-state vocabulary mismatch and approve the schema direction before migrations.

**Recommendation: BLOCKED.** The remediation is submitted for owner review, but Phase 0 is not accepted. The owner must review ADR-002, decide whether the residual provider evidence/concurrency risks are acceptable without live A/B/C evidence, resolve the remaining state-vocabulary gap, and authorize any follow-on phase explicitly. Do not start Phase 1 or perform live TMS experiments from this report.


## 8. Security-hardening follow-up — 2026-12-24

This follow-up is being developed on `phase/0-security-hardening`, based on the merged Phase 0 baseline commit `d9a4c38652d4b804f89a67f8e8c801ede96d362f`.

### Changes made

- `experiments/fault-proxy/fault_proxy/redaction.py`: fragment contents are replaced with `#***REDACTED***` in both normal and fallback URL parsing paths.
- `experiments/fault-proxy/fault_proxy/proxy.py`: origin-form request targets containing `#` are rejected with HTTP 400 before upstream forwarding.
- `experiments/fault-proxy/fault_proxy/network_guard.py`: `socket.sendmsg` explicit destinations are checked for loopback where that API exists.
- `experiments/fault-proxy/audit_network.py`: parent and child Python probes include `sendmsg` where available; output clarifies that this is a Python-level guard, not an OS sandbox.
- `experiments/fault-proxy/tests/test_proxy.py`: synthetic fragment-credential regression asserts redaction, rejection, no upstream forwarding, no proof creation and no canary in logs.
- `.github/workflows/phase0-offline.yml`: cross-platform Ubuntu/Windows Python 3.11 CI runs compileall, the loopback-guarded offline suite and diff whitespace checks.

### Validation state

- First workflow run: [51545888619](https://github.com/Praneeth0910/RelayX/actions/runs/51545888619), tested commit `c0a7e3c95f201d88828cccf5819ab2065acb9a6a`. Both Ubuntu and Windows jobs failed at the child-process output sentinel after compile succeeded; unittest discovery was not reached. The child probes themselves returned the success phrase, but the parent asserted the old phrase.
- Fix: `62c010627f4328ad4e03417277d486ed1877ed16` updates the parent assertion to match the new child phrase. A fresh CI run must pass on the corrected code before the changes are accepted.
- This report does not claim the new regression or sendmsg probes passed until CI completes on the final PR head.
- A direct local clone attempt from this execution environment failed at DNS resolution for github.com; no local test result is claimed from that attempt.
- No live TMS calls, synthetic shipments, external writes, credentials, migrations or application implementation were used.

### Remaining Phase 0 gate

- Confirm green CI on Ubuntu and Windows at the exact PR head.
- Obtain an independent review of fragment handling and sendmsg guard.
- Review proposed ADR-004 and its canonical state vocabulary; the schema, workflow and Ops Console docs now use the same names, but owner acceptance and migration/runtime implementation remain pending.
- Owner accepts/revises ADR-002 and explicitly accepts deferred provider risks if A/B/C stay unrun.

Phase 0 remains **IN PROGRESS / BLOCKED FOR ACCEPTANCE**. Phase 1 has not started. See [current-status.md](current-status.md), [engineering-log.md](engineering-log.md), [experiment-registry.md](experiment-registry.md), [benchmarks.md](benchmarks.md) and [ADR-003](adr-003-offline-harness-network-boundaries.md).

### Cross-platform run evidence — 2026-12-24

GitHub Actions run [51546327232](https://github.com/Praneeth0910/RelayX/actions/runs/51546327232), source SHA `62c010627f4328ad4e03417277d486ed1877ed16`:

- Ubuntu / Python 3.11.18: compileall passed; 20 tests, 0 failures/errors, 9.497s; observed `127.0.0.1` and `::1` only.
- Windows / Python 3.11.9: compileall passed; 20 tests, 0 failures/errors, 11.686s; observed `127.0.0.1` and `::1` only.
- The fragment credential regression passed on both platforms. Parent/child network probes completed successfully. Deliberate timeout tests emitted mock-server BrokenPipe diagnostics; suite conclusion was OK.
- The overall workflow then failed at `git diff --check` due to two trailing spaces on line 3 of this report's status register file (`docs/execution/current-status.md`). The formatting was removed in commit `56f5764827a936b26bcc6c32c6e298eea5fc41c8`.
- Latest network audit now prints whether `sendmsg` is enabled or unavailable on a platform; see commit `22ec065964367c6147436675a1b26d8b45e0d017`.

A final run on the corrected current head is still required; the previous test-step pass does not make the workflow green because the whitespace check failed.

### Conversation state vocabulary alignment — 2026-12-24

The prior mismatch between the database partial unique index and workflow diagram has been addressed in the design documents:

- Added [ADR-004 — Canonical Conversation Lifecycle States](adr-004-canonical-conversation-states.md), marked Proposed for owner review.
- Updated the schema to constrain conversation status to nine non-terminal states and three terminal states; the active unique index includes only the nine non-terminal values.
- Updated the workflow and architecture diagram galleries with `HUMAN_QUEUE -> HUMAN_ACTIVE` operator claiming and explicit release back to `ACTIVE`.
- Kept `UNKNOWN_OUTCOME` and `RECONCILING` in the separate Action lifecycle, not in `conversations.status`.
- Updated Ops Console ownership language and ADR-002's schema dependency.

This resolves the design-document vocabulary mismatch, not runtime behavior. No migration or application code has been generated. Owner acceptance of ADR-004 remains pending.


### Final hardening and state-contract verification — 2026-12-24

The final PR #3 head used for verification was `b67803ac197035554d553a40bc3abdf4e8df44e0`. Both the push-triggered run [51547379957](https://github.com/Praneeth0910/RelayX/actions/runs/51547379957) and PR-triggered run [51547377228](https://github.com/Praneeth0910/RelayX/actions/runs/51547377228) completed successfully.

| Check | Ubuntu 26.04 / Python 3.11.18 | Windows Server 2025 / Python 3.11.9 |
|---|---:|---:|
| Compile offline proxy + scripts | PASS | PASS |
| Documentation contract tests | 4/4 passed | 4/4 passed |
| Direct conversation status validator | PASS | PASS |
| Loopback-guarded proxy suite | 20/20 passed; 9.518s | 20/20 passed; 11.757s |
| Observed network hosts | `127.0.0.1`, `::1` | `127.0.0.1`, `::1` |
| `sendmsg` | Enabled and exercised | Not available; other guards exercised |
| `git diff --check` | PASS | PASS |
| Workflow conclusion | SUCCESS | SUCCESS |

The canonical status validator confirmed the schema CHECK, nine-state active index, workflow state machine and diagram gallery agree; three terminal states are excluded from the active index. The action lifecycle's `UNKNOWN_OUTCOME` and `RECONCILING` remain separate. ADR-004 remains Proposed pending owner acceptance. This verification is offline only and does not establish TMS provider behavior or real-world application readiness.


### Latest verification at PR head — 2026-12-24

The final branch head at the time of the run was `a0a5bfdd1c83f7abcbacdded98b34fe17de7307c`. Both workflows completed successfully:

- [Push run 51547683912](https://github.com/Praneeth0910/RelayX/actions/runs/51547683912)
- [PR run 51547679675](https://github.com/Praneeth0910/RelayX/actions/runs/51547679675)

Each run passed on Ubuntu 26.04 / Python 3.11.18 and Windows Server 2025 / Python 3.11.9. Each platform: compileall PASS; documentation contract tests 4/4; direct validator PASS (9 active / 3 terminal conversation statuses); offline proxy/audit tests 20/20; loopback-only hosts observed; diff-check PASS. Ubuntu exercised `sendmsg`; Windows reported the API unavailable. Proxy suite durations were 9.997s Ubuntu and 12.198s Windows. Documentation unit tests completed in 0.001s and 0.005s respectively.

This is offline design/harness validation, not app runtime, TMS sandbox, staging or production evidence. ADR-002 and ADR-004 remain Proposed for owner review; Phase 0 is not accepted and Phase 1 is not started.


## 9. Merge record — 2026-12-24

The offline proxy/security and conversation-status consistency remediation was merged in [PR #3](https://github.com/Praneeth0910/RelayX/pull/3) using squash commit `0abee682f8ee6fe763881a37920fd12dad16f0bd`. The merged branch head had been verified at `727d2d9c6d13820f6d31b08238fe2cd78b4c777f` by successful push and PR workflows [51547936155](https://github.com/Praneeth0910/RelayX/actions/runs/51547936155) and [51547940083](https://github.com/Praneeth0910/RelayX/actions/runs/51547940083), both green on Ubuntu and Windows.

**Subtask disposition:** Phase 0 offline proxy/security hardening is complete and merged. The overall Phase 0 is not accepted: ADR-002 and ADR-004 remain Proposed for owner review, and provider-specific TMS A/B/C semantics remain unverified/deferred pending explicit authorization. No application implementation, database migration, synthetic shipment or live TMS operation was performed. Phase 1 remains NOT STARTED.


## 10. Owner acceptance and offline-only Phase 0 exit — 2026-12-24

The project owner explicitly approved ADR-002 and ADR-004 on 2026-12-24 and authorized Phase 1. The owner also explicitly deferred provider experiments P0-TMS-A, P0-TMS-B and P0-TMS-C for the initial build and accepted the residual provider uncertainty subject to the controls recorded in ADR-002.

**Phase 0 disposition: ACCEPTED — offline-only architecture exit.** This acceptance permits conservative local backend/schema implementation. It does not claim TMS idempotency semantics are verified and does not authorize live TMS writes. At-most-one-write-per-shipment, durable STARTED/dispatch permit, immutable action identity, fail-closed ambiguous outcomes, reconciliation/human review, and no blind retries remain mandatory.

Owner decisions:
- [ADR-002 — Accepted](adr-002-durable-action-execution.md)
- [ADR-004 — Accepted](adr-004-canonical-conversation-states.md)

The provider behavior experiments remain deferred/unverified. Any future live experiment or action requires its own scoped authorization and synthetic-shipment prerequisites.
