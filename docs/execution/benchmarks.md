# RelayX — Benchmarks and Measurement Register

> **Live execution overlay — 2026-12-26:** Current `main` is `a836e5fa22113be88a9e44c556c643d7b309fc2b` after PR #144 merged; the active Control Tower is [Issue #142](https://github.com/Praneeth0910/RelayX/issues/142). PR #143's **pre-merge** exact-head correctness CI passed (P0: 20 offline tests on each of Ubuntu and Windows; P1: 744 passed/0 skipped on PostgreSQL 16; P2: 552 passed/10 optional PostgreSQL-only skips in its non-PG lane; Frontend: 103 unit/component + 54 Playwright; aggregate `required-pr-gate`: pass). After the merge, only Frontend Validation [51929292943](https://github.com/Praneeth0910/RelayX/actions/runs/51929292943) is separately recorded as passing; no new post-merge P1/P2 suite is inferred. PR #144's supervisor foundation also passed exact-head checks (P0 [51933193299](https://github.com/Praneeth0910/RelayX/actions/runs/51933193299); P1/PostgreSQL16+Windows [51933193306](https://github.com/Praneeth0910/RelayX/actions/runs/51933193306): PostgreSQL 769 passed/0 skipped/3 warnings, Windows supervisor 24 passed/1 POSIX-only skip; P2 [51933193337](https://github.com/Praneeth0910/RelayX/actions/runs/51933193337): 577 passed/10 PostgreSQL-only skips/1 warning, evaluation pack 24 passed/3 warnings; Frontend [51933193294](https://github.com/Praneeth0910/RelayX/actions/runs/51933193294); aggregate [51933193303](https://github.com/Praneeth0910/RelayX/actions/runs/51933193303) — all PASS.). These are correctness results for infrastructure/test changes, not throughput, latency or operational runtime measurements. PR #143's results are correctness results for a two-file telemetry fix, **not** application performance, model quality, sandbox idempotency, customer outcomes or business impact. Through this refresh, throughput/latency, TMS Experiment A, provider quality/cost, 300-case benchmark and pilot business outcomes remain NOT MEASURED. MIP M7/M9/M10 defines the future methods and gates.

> **Historical interpretation — 2026-12-25:** This register is evidence of measurements, not a delivery roadmap. Phase 5 PR #106 is merged at 2404a060e3dce25479074a6879e5f8a9983d0c3c; its correctness-test results must not be represented as application performance or model quality. The [Master Implementation Plan](master-implementation-plan.md) defines the benchmark protocol, privacy gates, frozen dataset rules and owner-approved thresholds.

> This register records measured engineering evidence. It intentionally distinguishes correctness-test counts from performance benchmarks and offline results from provider or production outcomes.

> **Historical Phase 5 baseline (2026-12-25):** Phase 5 vertical slice (**PR #106**) is merged (`2404a060e3dce25479074a6879e5f8a9983d0c3c`, tested head `e411ec124c8c7cbb5c20541e66373f9e59b63498`); see [Master Implementation Plan v1.0 (`RELAYX-MIP-001`)](master-implementation-plan.md) and [current-status.md](current-status.md).
>
> | Category | Current Status |
> |---|---|
> | Correctness / CI (PR #106 exact head `e411ec1`) | **PASS** — P1 PostgreSQL 16 (653 passed, migrations through `0016`), P2 TMS/unit/contract/platform, eval/pilot-pack (16 passed), P0 Ubuntu/Windows, Frontend lint/typecheck/tests/build/Playwright, aggregate `required-pr-gate` |
> | Live TMS Experiment A (lost-response / dedupe) | **NOT MEASURED / BLOCKED** — awaiting sandbox `TMS_API_KEY` and M4 prerequisites |
> | 300-case LLM benchmark | **NOT MEASURED / BLOCKED** — awaiting independent DLP/privacy approval and approved provider |
> | Performance / load / latency (p50/p95/p99) | **NOT MEASURED** — scheduled for M7 |
> | Pilot business outcomes (rescue/RTO/cost) | **NOT MEASURED** — scheduled for M10 |

## Historical measured evidence (Phase 0 / pre-Phase 5)

| Metric | Recorded result | Source / revision | Confidence |
|---|---:|---|---|
| Prior remediation unit/integration test methods | 44 passed | Agent report; tested remediation source `aa05e3c43e0bcb8bd6e2d1152e1d3518d157f9ea` | PASS-REPORTED |
| Prior remediation subtests | 64 passed | Same report/source | PASS-REPORTED |
| Python files linted | 26; 0 errors | Same report/source | PASS-REPORTED |
| PowerShell files linted | 8; 0 errors | Same report/source | PASS-REPORTED |
| Targeted secret scan | 135 files; 8 pattern classes; 0 non-placeholder matches | Same report/source | PASS-REPORTED; not full secret-scanner coverage |
| New fragment regression | Pending | `phase/0-security-hardening` | NOT YET MEASURED |
| New `sendmsg` guard | Pending / platform-dependent | `phase/0-security-hardening` | NOT YET MEASURED |
| First cross-platform CI attempt | Both Ubuntu and Windows jobs failed at the child-process success-string assertion; compile step passed and unittest suite did not run | [Run 51545888619](https://github.com/Praneeth0910/RelayX/actions/runs/51545888619) | FAIL; runner assertion fixed in commit `62c0106`; retry pending |

The 43-test result in the original baseline is pre-remediation. The 44-test result is the earlier post-remediation full-suite candidate. Do not add these counts together. The current branch adds one proxy regression and extends the network guard; its results must be read from the new CI run.

## Performance benchmarks

No valid application performance benchmarks have been accepted yet. The backend, persistence, frontend and evaluation components now exist and Phase 5 CI is green, but those facts do not constitute measured application throughput, latency, provider behavior or production outcomes. The following are **not measured**:

- HTTP throughput or concurrency under load.
- API p50/p95/p99 latency.
- TMS write latency or reconciliation completion time.
- Worker throughput, queue age or recovery time.
- Memory/CPU footprint.
- LLM tokens, model latency or cost per conversation.
- Cost per rescued shipment or RTO savings.
- Real pilot contact, resolution, reattempt success or rescue rates.

Do not infer business performance from the 300 labelled examples or the offline proxy suite.

## Benchmark protocol by phase

| Phase | Benchmark | Method | Required record |
|---|---|---|---|
| 0 | Proxy correctness and isolation | Cross-platform offline unit tests; synthetic canaries; parent/child network probes | Runtime/platform, exact SHA, command, pass/fail, counts, duration, skipped platform probes |
| 1 | Startup and persistence baseline | Fresh PostgreSQL migration, health/readiness, CRUD and tenant-isolation tests | Migration duration, startup time, query timings, resource use |
| 2 | TMS client resilience | Contract fixtures and authorized sandbox reads; rate-limit and pagination simulation | Requests/min, retry count, backoff, pagination completeness, error classification |
| 3 | Action execution reliability | Fault injection, worker crash, stale lease, concurrency simulation; authorized sandbox only for provider-specific guarantees | Duplicate effects, unknown-outcome count, reconciliation coverage, recovery time |
| 4 | Conversation quality | Curated labelled corpus, deterministic schema/policy assertions, human-rated language quality | Intent/action accuracy, unsafe-action rate, confirmation compliance, escalation rate by language/reason |
| 5 | End-to-end | Synthetic shipment E2E after explicit sandbox authorization | Event-to-resolution latency, correct TMS outcomes, message/action duplicate rate |
| 6 | Operator efficiency | Task-based usability tests and realistic queue fixtures | Time-to-triage, takeover latency, actions per case, operator error rate |
| 7 | Evaluation and hardening | 300 labelled conversations plus adversarial/edge cases, load and security tests | Reproducible scorecard, p50/p95, safety failures, privacy scan, cost metrics |
| 8 | Deployment | Clean-room deploy and recovery drill | Deployment success, RTO/RPO, alert latency, restore duration |

## Measurement rules

1. Record source SHA, branch, environment and command for every number.
2. Include both numerator and denominator for percentages.
3. Separate offline, sandbox and pilot/production measurements.
4. Capture warm-up, sample count, run repetitions and hardware/runtime.
5. Include failed and skipped runs; never report only the best run.
6. Do not set numerical acceptance thresholds after seeing the results. Define them before the relevant benchmark phase.


## Documentation consistency benchmark

- **Checks added:** 4 stdlib unit tests plus a direct validator invocation.
- **Contract dimensions:** 12 canonical conversation statuses; 9 non-terminal/active states; 3 terminal states; 2 explicit human ownership transitions; separation of Action `UNKNOWN_OUTCOME`/`RECONCILING` from conversation state.
- **Measured result:** pending GitHub Actions run on current branch after ADR-004 alignment. No pass is claimed until CI reports the validator tests and full workflow green.
- **Performance relevance:** this is a correctness/consistency guard, not an application performance benchmark.


## Final Phase 0 hardening + documentation CI — 2026-12-24

**Tested commit:** `b67803ac197035554d553a40bc3abdf4e8df44e0` (current PR #3 head at the time of the run).

| Check | Ubuntu 26.04 / Python 3.11.18 | Windows Server 2025 / Python 3.11.9 |
|---|---:|---:|
| Compile `experiments/fault-proxy` and `scripts` | PASS | PASS |
| Documentation contract unit tests | 4 passed, 0 failures/errors | 4 passed, 0 failures/errors |
| Direct canonical conversation status validator | PASS; 9 active / 3 terminal | PASS; 9 active / 3 terminal |
| Offline fault-proxy / network-audit tests | 20 passed, 0 failures/errors; 9.518s | 20 passed, 0 failures/errors; 11.757s |
| Observed network targets | `127.0.0.1`, `::1` only | `127.0.0.1`, `::1` only |
| `sendmsg` coverage | Enabled and exercised | API unavailable on this platform; other supported checks passed |
| `git diff --check origin/main...HEAD` | PASS | PASS |
| Workflow conclusion | PASS | PASS |

- Push-triggered run: [51547379957](https://github.com/Praneeth0910/RelayX/actions/runs/51547379957).
- PR-triggered run: [51547377228](https://github.com/Praneeth0910/RelayX/actions/runs/51547377228).

The two workflow runs were executed against the same commit and both completed successfully. These are engineering correctness checks for the offline harness and documentation consistency—not RelayX app performance, TMS sandbox behavior, or production metrics.


### Latest PR-head verification — `a0a5bfdd1c83f7abcbacdded98b34fe17de7307c`

| Measurement | Ubuntu 26.04 / Python 3.11.18 | Windows Server 2025 / Python 3.11.9 |
|---|---:|---:|
| Documentation unit tests | 4 passed; 0 failures; 0.001s | 4 passed; 0 failures; 0.005s |
| Documentation contract validator | PASS | PASS |
| Proxy/audit tests | 20 passed; 0 failures/errors; 9.997s | 20 passed; 0 failures/errors; 12.198s |
| Observed hosts | 127.0.0.1, ::1 | 127.0.0.1, ::1 |
| sendmsg | Enabled and tested | Not available; capability reported |
| compileall / diff-check | PASS / PASS | PASS / PASS |

**Runs:** [51547683912 (push)](https://github.com/Praneeth0910/RelayX/actions/runs/51547683912) and [51547679675 (PR)](https://github.com/Praneeth0910/RelayX/actions/runs/51547679675), both SUCCESS. These are offline test timings, not product performance measurements.


## Phase 1 measurement baseline (pending)

| Metric | Method | Acceptance record |
|---|---|---|
| Migration duration | Fresh PostgreSQL 16 database, timed `alembic upgrade head` | Exact CI run, revision, duration and exit code |
| Startup time | Container/process ready observation | Median of 5 clean starts; record runtime/host |
| Readiness query | Repeated `/health/ready` requests against local PostgreSQL | Sample count and p50/p95; not a production SLO |
| Tenant isolation | Cross-tenant reads/writes through real PostgreSQL RLS | 0 unauthorized rows returned or mutations committed |
| Connection context reset | Alternate tenant sessions on reused pool connections | 0 cross-tenant visibility across repeated cycles |
| Log leakage | Scan captured test logs for synthetic canaries | 0 raw canary matches |

No Phase 1 benchmark is measured yet. Results will be appended with source SHA, OS/runtime, exact command, sample count and CI link.


## Phase 1 baseline validation — 2026-12-24

No passing Phase 1 end-to-end CI run exists yet. The current values are validation outcomes, not product performance benchmarks.

| Metric | Observed evidence | Confidence |
|---|---|---|
| Compile / Ruff / migration | Successive CI failures identified and fixed: Ruff formatting, OutboxEvent MRO, frozen snapshot future-import order, and import sorting. | FAIL attempts recorded; not a pass |
| PostgreSQL integration suite | An intermediate run reported 25 passed but failed during append-only audit teardown; other runs exposed the pg_roles.superuser query error. | FAIL; no full suite pass |
| Fresh PostgreSQL migration | One attempt failed at model import due to duplicate timestamp mixin. | FAIL; no verified fresh migration |
| Composite model constraints | Added to live ORM, frozen snapshot and schema documentation; regression tests added. | PENDING current-head CI |
| Migration immutability | Frozen Phase 1 snapshot and guard tests added. | PENDING current-head CI |

### CI attempt timing / counts

- Run [51559906089](https://github.com/Praneeth0910/RelayX/actions/runs/51559906089): 25 tests passed, 7 warnings, 1 teardown error; the failure was append-only audit rows being deleted via tenant fixture cascade. This is not a pass.
- Run [51559712585](https://github.com/Praneeth0910/RelayX/actions/runs/51559712585): 24 tests passed, 1 failure, 1 error; invalid role catalog field and append-only fixture cleanup. These were subsequently corrected.
- The current workflow has not yet reached a final green migration + test run. Record exact timings only after a clean successful run; failed runs remain in the experiment registry.

## Phase 1 acceptance metrics (not yet measured)

| Metric | Required method | Status |
|---|---|---|
| Fresh migration duration | Empty PostgreSQL 16 database; time alembic upgrade head | NOT-MEASURED |
| Alembic idempotence | Repeat upgrade and inspect current revision | NOT-MEASURED |
| Unit/integration test counts | Full CI test report on exact head | NOT-MEASURED |
| Tenant RLS | Cross-tenant reads/writes under separate tenant contexts | NOT-MEASURED |
| Pool context reset | Repeat tenant alternation on reused connections | NOT-MEASURED |
| Health/readiness | DB up/down response status | NOT-MEASURED |
| Startup/readiness latency | Repeat clean starts and readiness calls; record p50/p95 | NOT-MEASURED |

No performance or production claim may be inferred from unit-test counts or static checks.


### CI gate measurements after frozen baseline was added — 2026-12-24

| Run | Tested SHA | Passed gates | Failed gate | Measured application / DB benchmark |
|---|---|---|---|---|
| [51563408611](https://github.com/Praneeth0910/RelayX/actions/runs/51563408611) | 6fcbb73 | Compile passed | Ruff lint (I001 import ordering) | None; migration/tests skipped |
| [51563415127](https://github.com/Praneeth0910/RelayX/actions/runs/51563415127) | 44d2398 | Compile and Ruff lint passed | Ruff format in two tests | None; migration/tests skipped |
| [51564011286](https://github.com/Praneeth0910/RelayX/actions/runs/51564011286) and [51564005561](https://github.com/Praneeth0910/RelayX/actions/runs/51564005561) | d908738 | Pending at record time | Pending | None |

The lint/format failures are static quality-gate outcomes; they are not runtime performance data. The first clean PostgreSQL migration duration, Alembic idempotence, full test count, RLS results and health/readiness latency remain NOT-MEASURED.


### PostgreSQL migration attempt — duplicate constraint name

- Run [51564259591](https://github.com/Praneeth0910/RelayX/actions/runs/51564259591), tested head `59688ba1651be4c1559eac8493c1f4b3c0c7a64f`.
- Static results: compile PASS, Ruff lint PASS, Ruff format PASS.
- Fresh migration: FAIL, PostgreSQL 16 returned duplicate constraint name `fk_action_attempts_tenant_id_actions` for `action_attempts`.
- Cause: redundant two-column and three-column foreign keys to `actions` shared a generated name. The extra two-column FK has been removed from live and frozen metadata; uniqueness is still enforced by the remaining composite FK.
- Added pre-migration duplicate constraint name test. Migration duration, Alembic head verification, and PostgreSQL integration test counts remain NOT-MEASURED / NOT-PASSED until a clean run.


### First passing PostgreSQL substeps — run 51564582261

- Tested source SHA: `12d2ccf6debfa24427bd0d8dccc2609af57272c7`.
- PostgreSQL image version: 16.16.
- Fresh migration: PASS; applied `0001_phase1`.
- Alembic current: `0001_phase1 (head)`.
- Backend tests: 32 passed, 1 warning, 0 failed/errors; 0.65 seconds.
- Expected denial cases in PostgreSQL logs: cross-tenant brand INSERT and audit-event UPDATE rejected by RLS/append-only trigger; tests observed these as expected failures.
- Warning: Starlette TestClient emits a deprecation warning for use of `httpx`, recommending `httpx2`. Track for a future dependency compatibility change.
- Full workflow: FAIL at final `git diff --check` because `origin/main` was unavailable. The CI now explicitly fetches main before diff-check. The test run predates the added duplicate-name metadata unit guard, so the current head still requires a full green rerun.


### Base-branch diff-check correction and duplicate-name guard

- Run [51564582261](https://github.com/Praneeth0910/RelayX/actions/runs/51564582261): migration and Alembic head PASS; 32 tests PASS, 1 warning (0.65s); full workflow failed at diff-check because the repository checkout did not contain `origin/main`.
- Workflow fix `ef50723`: fetches `main` into the remote-tracking ref before `git diff --check`.
- Runs [51564830728](https://github.com/Praneeth0910/RelayX/actions/runs/51564830728) and [51564894041](https://github.com/Praneeth0910/RelayX/actions/runs/51564894041) failed Ruff format on the new duplicate-constraint-name test. Exact formatter output applied in commit `98f7bbe`.
- Latest current-head run [51565077067](https://github.com/Praneeth0910/RelayX/actions/runs/51565077067) is pending at this record point.


### Full Phase 1 backend validation stages — run 51565420059

- Tested SHA: `0c7de8b4163d01b73d3f5939e7ed2dfbff4bb40a`.
- PostgreSQL: 16.16; Python: 3.11.18.
- Compile, Ruff lint, Ruff format: PASS.
- Fresh PostgreSQL migration: PASS; revision `0001_phase1` applied.
- Alembic current: PASS; `0001_phase1 (head)`.
- Backend unit + PostgreSQL integration tests: 33 passed, 1 warning, 0 failures/errors; 0.68s.
- Base fetch and merge-base resolution: PASS.
- Final diff-check: FAIL because current-status.md line 3 had two trailing spaces. Removed in the follow-up status edit.
- This run is a partial pass; final workflow acceptance requires a green run on the whitespace-clean head.


### Final Phase 1 backend foundation verification — 2026-12-24

**Run:** [51566364537](https://github.com/Praneeth0910/RelayX/actions/runs/51566364537)
**Commit:** `1347def5af6bea19e46ddd91143c9cf6f1a9d21c`

| Measurement | Result |
|---|---:|
| Python compile | PASS |
| Ruff lint | PASS |
| Ruff format | PASS |
| Fresh PostgreSQL 16.16 migration | PASS, revision `0001_phase1` |
| Repeat `alembic upgrade head` | PASS, idempotent |
| Alembic current | `0001_phase1 (head)` |
| Backend tests | 36 passed, 1 warning, 0 failures/errors |
| Test-suite duration | 0.70s |
| Base branch fetch and merge-base | PASS |
| `git diff --check origin/main...HEAD` | PASS |
| Workflow conclusion | SUCCESS |

Newly covered in this run: DB readiness success and outage behavior, signed JWT tenant claim precedence over caller-supplied `X-Tenant-ID`, and migration idempotence. The one warning is Starlette TestClient's `httpx` deprecation notice. These figures describe a CI test run, not production performance.


### Phase 1 acceptance experiment mapping — run 51566364537

The following acceptance items are now PASS-CI on tested head 1347def5af6bea19e46ddd91143c9cf6f1a9d21c: liveness, database readiness success and 503, signed JWT validation and unsigned tenant-header rejection, PostgreSQL RLS read/write, missing tenant context, transaction-local context reset, runtime role NOSUPERUSER/NOBYPASSRLS, forced RLS, append-only audit mutation rejection, frozen migration immutability, unique constraint names, composite ORM integrity, fresh migration, repeated upgrade idempotence and Alembic head. The full suite measured 36 passed, 1 warning, 0 failures/errors in 0.70 seconds.


### Documentation whitespace check — run 51567103271

All backend functional steps and 36 tests passed. The workflow failed only at the final patch hygiene step due to three trailing Markdown spaces in the current status and benchmark files. Removed in commits b13df0c and cfcbd42. Full workflow rerun on the cleaned docs head is required.


## Phase 2A read-client validation — 2026-12-24

**Run:** [51571877302](https://github.com/Praneeth0910/RelayX/actions/runs/51571877302)
**Tested head:** `5a7b0571079ac27492baf9caaa2a900a1a375bc5`

| Measure | Result |
|---|---:|
| Python compileall | PASS |
| Ruff lint | PASS |
| Ruff format | PASS |
| Unit + TMS contract tests | 59 passed, 1 warning, 0 failures/errors |
| Test duration | 0.76s |
| HTTPS/origin/redirect contracts | PASS |
| GET retry / 429 Retry-After | PASS |
| Pagination guards | PASS |
| Per-key sliding-window limiter | PASS |
| PII DTO omission / sanitized errors | PASS |
| Response size cap | PASS |
| HTTPX AWB/key log suppression | PASS |
| Base branch fetch | PASS |
| `git diff --check origin/main...HEAD` | PASS |
| Full workflow | SUCCESS |

The single warning is Starlette TestClient's existing HTTPX deprecation notice. This is a correctness/contract run, not a live TMS performance benchmark. No API latency, provider throughput, real-world rate compliance or multi-replica coordination has been measured.


### Phase 2A post-sync verification — run 51573522410

- **Merge head:** `2a72999d29e3ea31b8e1b449b660ef682a9860cc`.
- **Base:** latest main `e92e4000fc6f08d45d65f11f3c25178ffabfaac1`, recorded as second parent.
- **Compare:** 55 commits ahead, 0 behind.
- Compile / Ruff lint / Ruff format: PASS.
- Unit + contract tests: 59 passed, 1 warning, 0 failures/errors in 0.71s.
- Base fetch and `git diff --check origin/main...HEAD`: PASS.
- Full workflow: [51573522410](https://github.com/Praneeth0910/RelayX/actions/runs/51573522410) SUCCESS.
