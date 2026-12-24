# Phase 0 — Baseline & Architecture Freeze Report

- **Status:** Ready for owner review; recommendation **BLOCKED**
- **Branch:** `phase/0-baseline-architecture-freeze`
- **Base commit:** `10182b56951804779bcc4bb9d4e9a63ebaab9474` (merged PR #1 on `origin/main`)
- **Initial report commit:** `eab7183fb51cf3177243e66529e0e1bee794d460`
- **Pull request:** Not created from this session: GitHub MCP access is read-only, `gh` is unavailable, and the browser is signed out. [Compare branch with main](https://github.com/Praneeth0910/RelayX/compare/main...phase/0-baseline-architecture-freeze) to open the draft PR.
- **Owner authorization:** “authorize Phase 0 reconnaissance and offline validation only”
- **Scope boundary:** No production implementation, no TMS network calls or writes, and no synthetic shipment creation.

## Executive summary

- The application is still a design baseline: all 56 tracked source/config/test files under `backend/`, `frontend/`, `eval/`, and root `scripts/` are zero-byte placeholders. No application tests, migrations, frontend build, or evaluation dataset are present.
- The experiment branch is two commits on an older base (`32d1dba`), with 49 files and 8,971 added lines, all under `experiments/`. Its offline harness passes when overlaid on current `main`, but independent review found a credential-redaction gap in the proxy and a non-reproducible network-isolation claim in its historical report.
- An eight-pattern secret scan found no matches in the 49 tracked experiment files. The TMS credential variables and local experiment `.env` were absent. All 43 test methods passed with socket/DNS guards limiting test traffic to loopback.
- Current architecture docs contain unresolved retry/reconciliation conflicts, incomplete action-attempt/lease/payload schema, a consent/takeover race claim, and inconsistent conversation status vocabularies.
- A conservative ADR-002 proposal is included. It fails closed for ambiguous writes and does not rely on unverified provider idempotency. It is not accepted; the owner must review it and the listed residual risks before Phase 1.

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

### Independent harness review

The read-only code-review agent (independent reviewer; did not run tests) found:

- **Medium — credential leakage in proxy proofs/logs.** `redact_path_and_query` only masks the `awb` query key; an `access_token` query parameter can remain in the persisted path. `redact_headers` masks a fixed sensitive-header set; a credential in an unrecognized header such as `X-Refresh-Token` is passed through `scrub_text(value)` without its header name and can remain. Reproduced using synthetic canary values: both query and header checks reported `True` for leakage. Fix the query-key policy and sensitive header detection, then add proof/log regression tests before using the proxy with credentials.
- **Medium — prior loopback-audit claim is not reproducible from the experiment branch.** `FINAL_OFFLINE_VERIFICATION.md` reports a socket/DNS monkeypatch audit but does not commit an executable runner or exact command. This Phase 0 independently reran all 43 tests under equivalent `socket.connect` and `getaddrinfo` guards; make the audit runner reproducible or remove the claim from the old report.

**Disposition:** retain the branch as a separate experiment toolset; do not merge or use it for live experiments as-is. Reuse offline tests only from a reviewed current-main-based candidate. Reassess the documentation and proxy fixes before any future live use.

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

## 4. ADR-002 recommendation

See [ADR-002 — Durable Action Execution](adr-002-durable-action-execution.md). Recommendation: accept a conservative internal design for durable intent, immutable payload identity, pre-I/O attempt recording, fenced leases, and fail-closed reconciliation, but do not assert provider idempotency or safe retries without endpoint-specific evidence. ADR-002 is **proposed, not accepted**.

## 5. Schema-gap analysis

| Gap in `docs/database-schema.md` | Required decision before migrations |
|---|---|
| `action_attempts.outcome` has only final outcomes; no durable `STARTED` value. | Define an attempt-start record committed before network I/O and append-only result/reconciliation events. |
| Outbox has no explicit lease owner/expiry/fencing fields. | Define atomic claim, expiry, fence, and recovery behavior; expiry with an unfinished attempt means unknown outcome. |
| `actions` stores `payload_hash` but not a usable immutable payload reference. | Choose restricted/encrypted canonical payload storage and retention; hash alone is insufficient to reconstruct identical requests. |
| Generic outbox models action ownership, while architecture also dispatches outbound messages. | Define event aggregate type/identity, cardinality, and dedupe rules for both action and message dispatch. |
| No database-enforced single-flight invariant for conflicting actions. | Define tenant/shipment scope and a partial unique constraint or serialized lock held until terminal/reconciled. |
| Action/outbox state/status vocabularies and cross-table invariants are not complete. | Enumerate allowed states, transitions, terminal states, transaction boundaries, and stale-worker behavior. |
| Active conversation index values differ from workflow-state names. | Align canonical conversation states and index membership with ADR-001 before migration. |
| Consent/takeover pre-send check is described as canceling queued sends without an explicit dispatch serialization boundary. | Define atomic suppression/claim ordering and accurately document the in-flight external-send boundary. |

No schema or migration was modified because ADR-002 and these decisions require owner review first.

## 6. Cross-document conflicts and risks

The independent architecture challenger reported the following:

- **High — write retry conflict:** the TMS state diagram sends transient write `5xx` to `RETRY_SCHEDULED`, but the adjacent retry table classifies write `5xx`/timeout as `UNKNOWN_OUTCOME`; architecture also says “safe write retries.” Resolve to the conservative ADR-002 rule before implementation.
- **High — retry based on unchanged state is not proven safe:** a GET/timeline without a visible state change may be stale or incomplete. Do not retry from absence of evidence.
- **High — action recovery schema incomplete:** no durable `STARTED` attempt lifecycle, outbox owner/expiry/fencing, or recoverable immutable payload.
- **High — consent/takeover race:** an external send can race a later STOP/takeover; a pre-send check cannot cancel an already-dispatched request. Establish serialization and the in-flight boundary.
- **Medium — conversation state vocabulary mismatch:** the active-conversation index includes states not present in the workflow state machine, and vice versa.

These findings are documented in [ADR-002](adr-002-durable-action-execution.md) and must be reconciled in the relevant specifications after owner acceptance.

No GitHub CI workflows or check runs were present for this phase at the time of this report; verification evidence is local and tied to the source revisions listed above.

## 7. Acceptance checklist and recommendation

- [x] Baseline separates empty scaffolding from documented design.
- [x] Experiment merge base and complete 49-file diff inspected.
- [x] Offline harness rerun against a current-main-based candidate.
- [x] Secret scan performed without exposing secrets.
- [x] Independent harness reviewer and architecture challenger findings recorded.
- [x] No live TMS actions, synthetic shipment creation, or production implementation.
- [ ] Owner accepts/revises ADR-002 and residual provider risks.
- [ ] Resolve high retry/reconciliation and consent/takeover contradictions before Phase 1.
- [ ] Correct proxy credential redaction before any credentialed/live harness use.
- [ ] Reconcile schema/status vocabulary and approve the schema direction before migrations.

**Recommendation: BLOCKED.** The offline work is ready for owner review, but Phase 0 is not accepted. The owner must review the proposed ADR, decide whether the identified residual risks are acceptable without live A/B/C evidence, and authorize any follow-on phase explicitly. Do not start Phase 1 or perform live TMS experiments from this report.
