# RelayX — Experiment Registry

> Every experiment is recorded with an ID, hypothesis, exact source revision, environment, command, observed result, artifacts and limitations. Never upgrade an agent-reported result into independently verified evidence without rerunning it.

## Status legend

- **PASS-REPORTED** — result recorded by an execution agent; not independently rerun in this session.
- **PASS-CI** — GitHub Actions completed successfully on the identified commit and platform.
- **IN-PROGRESS** — execution is still running.
- **BLOCKED** — permission, credential or environment prerequisite is missing.
- **NOT-RUN** — no execution evidence exists.
- **FAIL** — the experiment ran and failed.

## Phase 0 offline experiments

| ID | Experiment | Source revision | Environment / command | Result | Evidence / limitation |
|---|---|---|---|---|---|
| P0-OFF-001 | Initial offline harness baseline | `da71c96c36ba02819b52195f991b5b8bfc9f2906` plus current-main detached candidate | Python 3.11.9; PowerShell `verify-harness.ps1` | PASS-REPORTED: 43 tests, 64 subtests | Earlier Phase 0 report. Pre-redaction-remediation baseline only. |
| P0-OFF-002 | Credential redaction canaries for query/header values | `aa05e3c43e0bcb8bd6e2d1152e1d3518d157f9ea` | Synthetic values through localhost mock upstream | PASS-REPORTED as part of 44-test run | Earlier report says 44 tests/64 subtests; includes no real credentials. |
| P0-OFF-003 | Parent/child Python network guard | `aa05e3c43e0bcb8bd6e2d1152e1d3518d157f9ea` | `python experiments/fault-proxy/audit_network.py` and detached full-suite candidate | PASS-REPORTED: 19 standalone tests; full candidate 44 tests | Python-level monkeypatch only; prior audit did not cover `sendmsg`. |
| P0-OFF-004 | Targeted secret-pattern scan | `aa05e3c43e0bcb8bd6e2d1152e1d3518d157f9ea` | 135 tracked repository/experiment files; 8 pattern classes | PASS-REPORTED: zero non-placeholder matches | Not a substitute for maintained secret scanning (e.g. gitleaks); absence of matches does not prove no secret exists. |
| P0-OFF-005 | Fragment rejection and evidence redaction | Current branch; initial implementation commits `e54f716` and `39f6955` | Synthetic `access_token` in HTTP request-target fragment; localhost proxy | IN-PROGRESS until CI | Expected: HTTP 400, no upstream request, no proof written, canary absent from logs, fragment masked. |
| P0-OFF-006 | `socket.sendmsg` network guard | Current branch; implementation commits `8c42eb4` and `5b64aff` | Parent and child Python process; non-loopback TEST-NET destination; platform capability check | IN-PROGRESS until CI | Expected: assertion before underlying send on platforms exposing `sendmsg`; platform skips when unavailable. |
| P0-OFF-007 | Initial cross-platform CI attempt | `c0a7e3c95f201d88828cccf5819ab2065acb9a6a` | GitHub Actions; Ubuntu + Windows; Python 3.11 | FAIL — both jobs stopped at a child-process success-string assertion before unittest discovery. | [Run 51545888619](https://github.com/Praneeth0910/RelayX/actions/runs/51545888619). Compile step passed; the child probes returned the new success phrase, but the parent asserted the old phrase. Not evidence of a network escape. |
| P0-OFF-008 | CI assertion sentinel correction and rerun | `62c010627f4328ad4e03417277d486ed1877ed16` | GitHub Actions; Ubuntu Python 3.11.18 and Windows Python 3.11.9 | Test step PASS on both: 20/20 tests, zero failures/errors; workflow FAIL at diff-check | [Run 51546327232](https://github.com/Praneeth0910/RelayX/actions/runs/51546327232). Fragment regression passed on both. `git diff --check` found trailing whitespace in current-status.md; fixed in `56f5764`. |
| P0-OFF-009 | Final cross-platform rerun after docs/workflow correction | Latest `phase/0-security-hardening` head | GitHub Actions; Ubuntu + Windows; Python 3.11 | PENDING | Workflow now checks diff and code; push triggers limited to harness/workflow changes so later docs-only updates do not churn CI. Record final run id and tested SHA here. |

## Deferred live TMS experiments

These are intentionally not run by the current offline phase.

| ID | Experiment | Purpose | Required prerequisites | Status |
|---|---|---|---|---|
| P0-TMS-A | Lost response after provider commit | Prove whether an identical-key retry after a committed write is deduplicated | Fresh sandbox credentials held outside chat/repo; synthetic shipment creation permission; explicit separate authorization for the retry-after-ambiguous-result; isolated proxy and evidence capture | BLOCKED — not run |
| P0-TMS-B | Same idempotency key, different payload | Determine provider behavior for conflicting payload under a reused key | Fresh sandbox credentials; synthetic shipment; explicit authorization for both write variants | BLOCKED — not run |
| P0-TMS-C | Concurrent duplicate dispatch | Determine provider behavior for genuinely concurrent duplicate requests | Fresh sandbox credentials; synthetic shipment; explicit authorization for concurrent writes | BLOCKED — not run |

### Live experiment safety rules

- No production endpoint, real AWB or customer record.
- Credentials remain in a local secret store or environment variable and are never placed in prompts, logs, fixtures or GitHub.
- Provisioning a synthetic shipment and performing each action are separate permissions.
- Experiment A's retry after an ambiguous outcome requires its own explicit authorization.
- A tool's `--confirm` flag is not owner authorization.
- Record each request's redacted identity, time, idempotency-key digest, payload hash, response, correlated provider state, and expected-vs-observed result.
- If the outcome is ambiguous, stop and reconcile; do not generate a fresh idempotency key.

## Recording template for future experiments

For every run, append an entry with:

1. Experiment ID and question/hypothesis.
2. Date/time with timezone.
3. Branch, commit SHA and clean/dirty working tree.
4. OS, runtime and dependency versions.
5. Environment (offline mock, sandbox, staging or production—production is out of scope here).
6. Exact command/API operation and sanitized input identity.
7. Expected result and observed result.
8. Exit code, test counts, duration and artifact links.
9. Deviations, failures, retries and whether the run was repeated.
10. Evidence confidence and explicit limitations.


## Documentation contract experiment

| ID | Experiment | Source / environment | Expected result | Status |
|---|---|---|---|---|
| P0-DOC-001 | Canonical conversation state consistency | `scripts/validate_docs.py`; stdlib unittest in `scripts/tests/test_validate_docs.py`; CI on Ubuntu + Windows | PASS-CI: 4/4 documentation contract tests and direct validator passed on both OS | Push run 51547936155 and PR run 51547940083, both tested head `727d2d9c6d13820f6d31b08238fe2cd78b4c777f`. Confirmed 9 active / 3 terminal states and separation of Action unknown outcomes. |

This is a documentation consistency test only. It does not test application runtime transitions or an applied SQL migration.


| P0-OFF-010 | Final hardened proxy + network guard cross-platform suite | PR head `b67803ac197035554d553a40bc3abdf4e8df44e0`; GitHub Actions Ubuntu 26.04 / Python 3.11.18 and Windows Server 2025 / Python 3.11.9 | PASS-CI: 20/20 proxy tests on each OS; compileall and `git diff --check` passed. Only loopback hosts observed. Ubuntu `sendmsg=enabled`; Windows `sendmsg=not available`. | [Push run 51547379957](https://github.com/Praneeth0910/RelayX/actions/runs/51547379957), [PR run 51547377228](https://github.com/Praneeth0910/RelayX/actions/runs/51547377228). Not a live TMS or OS-level network sandbox test. |


| P0-OFF-011 | Final PR-head combined validation | `a0a5bfdd1c83f7abcbacdded98b34fe17de7307c` | Push run 51547683912 and PR run 51547679675; Ubuntu 26.04/Python 3.11.18 + Windows Server 2025/Python 3.11.9 | PASS-CI: 4 documentation tests, direct status validator, 20 proxy tests, compileall and diff check passed on both OS | [Push run](https://github.com/Praneeth0910/RelayX/actions/runs/51547683912) · [PR run](https://github.com/Praneeth0910/RelayX/actions/runs/51547679675). No live TMS calls. |


### Merge disposition

- PR #3 merged with squash commit `0abee682f8ee6fe763881a37920fd12dad16f0bd` after both platform workflows passed.
- No live TMS experiments were run. Deferred experiment IDs P0-TMS-A/B/C remain BLOCKED/UNVERIFIED.


## Phase 1 experiments

| ID | Experiment | Purpose | Status |
|---|---|---|---|
| P1-BOOT-001 | Liveness without DB | Verify process liveness is independent from PostgreSQL | PASS-CI — run 51566364537 |
| P1-DB-001 | Fresh PostgreSQL migration | Upgrade a clean PostgreSQL 16 database to Alembic head | PASS-CI — run 51566364537, revision 0001_phase1 |
| P1-DB-002 | Alembic head idempotence | Run upgrade twice and inspect current revision | PASS-CI — second upgrade no-op; current 0001_phase1 (head), run 51566364537 |
| P1-TEN-001 | Signed JWT tenant context | Verify valid/missing/malformed/expired/issuer/audience cases and reject unsigned tenant-header override | PASS-CI — run 51566364537 |
| P1-RLS-001 | Cross-tenant read | Ensure tenant A cannot see tenant B rows even without query filter | PASS-CI — run 51566364537 |
| P1-RLS-002 | Cross-tenant write | Ensure tenant A cannot create/update tenant B rows | PASS-CI — run 51566364537 |
| P1-RLS-003 | Connection-pool context reset | Alternate two tenants through reused connections without context bleed | PASS-CI — run 51566364537 |
| P1-LOG-001 | Sensitive-data log canaries | Ensure bearer/API key/password/phone-like canaries do not appear | PASS-CI — run 51566364537 |
| P1-READY-001 | Database readiness | Ready when DB responds; 503 when unavailable | PASS-CI — run 51566364537 |

### Provider-risk disposition

On 2026-12-24 the owner explicitly deferred P0-TMS-A/B/C for the initial build and accepted proceeding only with ADR-002's conservative controls. These experiments remain BLOCKED/DEFERRED and UNVERIFIED; no Phase 1 test may call the TMS sandbox or perform a TMS write.


## Phase 1 CI experiments and failure evidence — 2026-12-24

| ID | Run | Tested SHA | Environment | Result | Notes |
|---|---|---|---|---|---|
| P1-CI-001 | [51559297713](https://github.com/Praneeth0910/RelayX/actions/runs/51559297713) | Early Phase 1 head | GitHub Actions, PostgreSQL 16, Python 3.11.18 | FAIL — Ruff format | Initial formatting correction. |
| P1-CI-002 | [51559476728](https://github.com/Praneeth0910/RelayX/actions/runs/51559476728) | Early Phase 1 head | Same | FAIL — migration | Duplicate CreatedAt/UpdatedAt mixin caused OutboxEvent MRO failure; corrected. |
| P1-CI-003 | [51559642944](https://github.com/Praneeth0910/RelayX/actions/runs/51559642944), [51559712585](https://github.com/Praneeth0910/RelayX/actions/runs/51559712585) | Intermediate heads | Same | FAIL — PostgreSQL tests | Wrong pg_roles column and append-only cascade cleanup; corrected. |
| P1-CI-004 | [51559906089](https://github.com/Praneeth0910/RelayX/actions/runs/51559906089) | Intermediate head | Same | FAIL — test teardown | 25 tests passed, but append-only audit cascade caused one teardown error; fixture corrected. |
| P1-CI-005 | [51559915146](https://github.com/Praneeth0910/RelayX/actions/runs/51559915146), [51559923902](https://github.com/Praneeth0910/RelayX/actions/runs/51559923902) | b1c1e0c / cd18e21 | Same | FAIL — Ruff lint | Unused SQLAlchemy delete import; fixed in 2e28be3. |
| P1-CI-006 | [51562684493](https://github.com/Praneeth0910/RelayX/actions/runs/51562684493) | f62da76 | Same | FAIL — Ruff format | Fixed unique constraint formatting in 8a46e7c. |
| P1-CI-007 | [51562956688](https://github.com/Praneeth0910/RelayX/actions/runs/51562956688), [51562963556](https://github.com/Praneeth0910/RelayX/actions/runs/51562963556), [51562970965](https://github.com/Praneeth0910/RelayX/actions/runs/51562970965), [51562979022](https://github.com/Praneeth0910/RelayX/actions/runs/51562979022) | Initial schema snapshot heads | Same | FAIL — compile | Duplicate module docstring invalidated placement of future import; fixed in 8346db1. |
| P1-CI-008 | [51563098225](https://github.com/Praneeth0910/RelayX/actions/runs/51563098225) | 8a46e7c | Same | FAIL — compile | Same frozen-snapshot syntax error; corrected afterward. |
| P1-CI-009 | [51563107555](https://github.com/Praneeth0910/RelayX/actions/runs/51563107555), [51563115677](https://github.com/Praneeth0910/RelayX/actions/runs/51563115677) | 8346db1 / 3f5bdc2 | Same | FAIL — Ruff lint | Import ordering in Alembic env and migration immutability test; corrected in 6fcbb73 and 44d2398. |
| P1-CI-010 | [51563408611](https://github.com/Praneeth0910/RelayX/actions/runs/51563408611) | 6fcbb73 | Same | FAIL — Ruff lint (I001) | The test import block had not yet been updated; corrected in 44d2398. |

## Phase 1 experiments — current disposition

| ID | Experiment | Status | Evidence required |
|---|---|---|---|
| P1-BOOT-001 | Liveness without DB | NOT-RUN | TestClient /health/live while PostgreSQL is unavailable |
| P1-DB-001 | Fresh migration | NOT-PASSED | Empty PostgreSQL 16 database upgraded to Alembic head |
| P1-DB-002 | Migration idempotent head check | NOT-RUN | Repeat Alembic upgrade; Alembic current remains at one head |
| P1-TEN-001 | Signed JWT tenant context | NOT-PASSED | Valid, missing, malformed, expired, issuer and audience cases |
| P1-RLS-001 | Cross-tenant read | NOT-PASSED | Tenant A cannot read tenant B without explicit query filters |
| P1-RLS-002 | Cross-tenant write | NOT-PASSED | Tenant A cannot insert/update tenant B rows |
| P1-RLS-003 | Connection context reset | NOT-PASSED | Reuse pooled connections while alternating two tenants without context bleed |
| P1-LOG-001 | Sensitive-data log canaries | NOT-PASSED | Synthetic canary absent from captured logs |
| P1-READY-001 | Database readiness | NOT-PASSED | Ready with PostgreSQL; 503 when unavailable |
| P1-MIG-001 | Frozen initial migration metadata | PASS-CI — migration immutability tests and unique constraint-name guard passed, run 51566364537 | Revision 0001 imports only frozen snapshot; immutability guard tests pass |
| P1-MOD-001 | Composite ORM integrity constraints | PASS-CI — metadata and PostgreSQL integration tests passed, run 51566364537 | Timeline same-shipment FKs, ActionAttempt payload-hash FK, Consent source/message/customer FKs, conversation close and Outbox lease constraints pass metadata and PostgreSQL tests |

No Phase 1 experiment is counted as passed until the current exact branch head has a green workflow and its test logs are recorded. No live TMS experiment is included in Phase 1.


| P1-CI-011 | [51563415127](https://github.com/Praneeth0910/RelayX/actions/runs/51563415127) | 44d2398773ebc90ab4aad49c469fa2410bceced6 | Same | FAIL — Ruff format | Compile and Ruff lint passed; formatter requested a one-line Path return and a compact generator assertion. Fixed in d7bd8f7 and d908738. Migration and tests were skipped. |
| P1-CI-012 | [51564011286](https://github.com/Praneeth0910/RelayX/actions/runs/51564011286) push and [51564005561](https://github.com/Praneeth0910/RelayX/actions/runs/51564005561) PR | d90873889ce16c2ba4edf104c82e6e23724ba667 | Same | QUEUED at last observation | Verify compile, lint, format, migration, migration head and PostgreSQL tests on this exact latest head. |


| P1-CI-013 | [51564259591](https://github.com/Praneeth0910/RelayX/actions/runs/51564259591) | 59688ba1651be4c1559eac8493c1f4b3c0c7a64f | PostgreSQL 16 / Python 3.11.18 | FAIL — fresh migration | Compile, Ruff lint and Ruff format passed. Alembic failed because two ActionAttempt FKs generated the same PostgreSQL constraint name. Removed redundant two-column FK; three-column FK remains. Added duplicate-constraint-name unit guard in 44b05b5. Migration-head and DB integration tests were not reached. |


| P1-CI-014 | [51564582261](https://github.com/Praneeth0910/RelayX/actions/runs/51564582261) | 12d2ccf6debfa24427bd0d8dccc2609af57272c7 | PostgreSQL 16.16 / Python 3.11.18 | PARTIAL PASS — migration + tests PASS; workflow FAIL at final diff-check | Fresh migration succeeded to 0001_phase1; Alembic current reported head; 32 tests passed, 1 Starlette deprecation warning, 0 failures/errors in 0.65s. Final git diff check could not resolve origin/main because checkout did not fetch base branch. Workflow fixed in ef50723. This run predates duplicate-constraint-name unit guard 44b05b5; rerun latest head. |


| P1-CI-015 | [51564582261](https://github.com/Praneeth0910/RelayX/actions/runs/51564582261) | 12d2ccf6debfa24427bd0d8dccc2609af57272c7 | PostgreSQL 16.16 / Python 3.11.18 | PARTIAL PASS — migration, Alembic head and 32 tests pass; final diff check fails | Run shows 0001_phase1 (head), 32 passed / 1 warning in 0.65s. `origin/main` missing from checkout; corrected by workflow commit ef50723. This run predates duplicate-name guard test. |
| P1-CI-016 | [51564830728](https://github.com/Praneeth0910/RelayX/actions/runs/51564830728), [51564894041](https://github.com/Praneeth0910/RelayX/actions/runs/51564894041) | 4834b6f / ef50723 | PostgreSQL 16.16 / Python 3.11.18 | FAIL — Ruff format | New metadata guard's list comprehension was not Ruff formatted. Fixed in 98f7bbe. |
| P1-CI-017 | [51565077067](https://github.com/Praneeth0910/RelayX/actions/runs/51565077067) | 98f7bbeeed5b37e3627acaa5d24a837c1b0c0973 | PostgreSQL 16.16 / Python 3.11.18 | FAIL — Ruff format | Superseded intermediate run; formatting corrected in later tests. |


| P1-CI-018 | [51565420059](https://github.com/Praneeth0910/RelayX/actions/runs/51565420059) | 0c7de8b4163d01b73d3f5939e7ed2dfbff4bb40a | PostgreSQL 16.16 / Python 3.11.18 | PARTIAL PASS — all backend/migration/test stages pass; final diff-check fails | Fresh migration to 0001_phase1, Alembic current reports head; compile, Ruff lint/format pass; 33 tests passed, 1 warning, 0 failures/errors (0.68s). Base fetch and merge-base succeeded. Diff check found two trailing spaces in docs/execution/current-status.md line 3; fixed after run. |


| P1-CI-019 | [51566364537](https://github.com/Praneeth0910/RelayX/actions/runs/51566364537) | `1347def5af6bea19e46ddd91143c9cf6f1a9d21c` | Ubuntu 26.04 / Python 3.11.18 / PostgreSQL 16.16 | PASS-CI | Compile, Ruff lint/format, restricted runtime role, fresh migration, second `alembic upgrade head` idempotence check, Alembic current (`0001_phase1 (head)`), 36 tests (1 deprecation warning), base fetch and whitespace diff-check all passed. 0 failures/errors. |


| P1-CI-020 | [51566364537](https://github.com/Praneeth0910/RelayX/actions/runs/51566364537) | 1347def5af6bea19e46ddd91143c9cf6f1a9d21c | Ubuntu 26.04 / Python 3.11.18 / PostgreSQL 16.16 | PASS-CI — full workflow | Compile, Ruff, fresh migration, repeat Alembic upgrade, Alembic head, 36 tests, base fetch and diff-check all passed. 1 Starlette deprecation warning; 0 failures/errors. |


| P1-CI-021 | [51567103271](https://github.com/Praneeth0910/RelayX/actions/runs/51567103271) | a9b317a251817d0db282472d75bee28d9cb0db6b | Ubuntu 26.04 / Python 3.11.18 / PostgreSQL 16.16 | PARTIAL PASS — backend/migration/tests PASS; diff-check FAIL | Full workflow passed compile, Ruff lint/format, fresh migration, repeated Alembic upgrade, Alembic head and 36 tests (1 warning). Final diff-check found three trailing-space Markdown lines in benchmarks.md/current-status.md; removed in b13df0c and cfcbd42. This is a docs whitespace failure after functional gates passed. |


## Phase 2A read-only TMS client experiments — 2026-12-24

| ID | Experiment | Tested head / run | Environment / command | Result | Evidence / limitation |
|---|---|---|---|---|---|
| P2A-CI-001 | Read-only TMS transport contracts | `5a7b0571079ac27492baf9caaa2a900a1a375bc5` / [51571877302](https://github.com/Praneeth0910/RelayX/actions/runs/51571877302) | Ubuntu / Python 3.11.18; `pytest backend/tests/unit backend/tests/contract` | PASS-CI | 59 passed, 1 warning, 0 failures/errors; 0.76s. |
| P2A-HTTP-001 | HTTPS origin and redirect boundary | Same | HTTPX MockTransport | PASS-CI | Rejects HTTP, URL credentials, path, query and fragment in base URL. A 302 is not followed and no request reaches the redirect host. |
| P2A-HTTP-002 | Bearer auth and PII minimization | Same | HTTPX MockTransport | PASS-CI | API key appears only in Authorization header; unknown customer/address/courier remark/item/timeline fields are dropped from typed DTOs. |
| P2A-PAG-001 | NDR page traversal | Same | Synthetic multi-page feed | PASS-CI | Follows next_page; rejects repeated/backward cursor and max-page overflow. No deduplication claim is made because provider event identity is unverified. |
| P2A-RET-001 | Bounded GET retries and server errors | Same | Mock 500/transport timeouts | PASS-CI | Bounded attempts with full jitter; no write methods or writes are included. |
| P2A-RET-002 | HTTP 429 Retry-After | Same | Mock 429 responses | PASS-CI | Supports delta seconds and HTTP date; honours delays and fails without early retry when beyond local wait budget. |
| P2A-RATE-001 | Per-key rolling read rate | Same | Fake clock/sleeper | PASS-CI | Sliding window per SHA-256 key fingerprint; default 24/60s. Process-local only, not distributed. |
| P2A-ERR-001 | Sanitized provider failures | Same | Mock 4xx/5xx/invalid JSON/schema/oversize | PASS-CI | Typed exceptions do not echo response bodies, API key or PII. |
| P2A-LOG-001 | HTTPX request-target privacy | Same | caplog at INFO with AWB/key canaries | PASS-CI | HTTPX `HTTP Request:` INFO line is suppressed; AWB and API key absent from captured logs. |
| P2A-SIZE-001 | Bounded response body | Same | Mock Content-Length and streamed chunks | PASS-CI | Declared length and streamed bytes are checked against 2 MiB default before JSON parsing. |
| P2A-CI-002 | Static quality and patch hygiene | Same | Compileall, Ruff check, Ruff format, base fetch, diff check | PASS-CI | All gates completed successfully in run 51571877302. |

Earlier failed/intermediate runs are retained below/above as historical evidence. They are not counted as passes. No experiment in this section called a live TMS endpoint or used a sandbox credential.


| P2A-CI-003 | [51573522410](https://github.com/Praneeth0910/RelayX/actions/runs/51573522410) | `2a72999d29e3ea31b8e1b449b660ef682a9860cc` | Ubuntu / Python 3.11.18 | PASS-CI | Phase 2 branch synchronized with latest main (`e92e400...`) using a two-parent merge commit; 55 ahead, 0 behind. Compile, Ruff, all 59 unit/contract tests, base fetch and diff check passed; 1 deprecation warning, 0 failures/errors in 0.71s. |


## Phase 2A merge verification and Phase 2B design gate — 2026-12-24

| ID | Experiment / verification | Revision / run | Result | Evidence / limitation |
|---|---|---|---|---|
| P2A-MERGE-001 | Phase 2A merge and post-merge workflow checks | PR #6 merge 4910d726f3f2b7335f4f082a02c73d4001462c48; reviewed head 67ad00db59b7b3a6971281017f6be0bd2504f1d9 | PASS-CI | Phase2 push 51574000688, Phase2 PR 51574002529, Phase1 PostgreSQL PR 51574002511, Phase0 Ubuntu/Windows regression 51574002517 all succeeded. |
| P2B-DESIGN-001 | Public provider webhook contract review | Delhivery One Webhook Functionality + FAQ + API Token Generation docs | REVIEWED / OPEN QUESTIONS | Public docs describe AWB scan status push separate from NDR feed; client provides endpoint/auth details. Signature algorithm, stable scan event ID, replay window and complete acknowledgement semantics are not published. Obtain account-specific requirement document. |
| P2B-SCHEMA-001 | NDR event/outbox readiness | Phase 1 merged SQLAlchemy model and initial Alembic schema | BLOCKED | NdrEvent identity/time and AWB resolver require confirmation; OutboxEvent currently supports only Action or Message aggregates, so NDR insert + downstream intent cannot be atomic without a reviewed schema change. |
| P2B-POLL-001 | Poll pagination/checkpoint correctness | Observed page/next_page API contract | NOT-RUN / BLOCKED | Stable snapshot/order/updated_since semantics are not established; offset pages may shift while records change. |
| P2B-WEBHOOK-001 | Scan Push authentication/replay contract | Public Delhivery docs + account-specific doc pending | NOT-RUN / BLOCKED | Do not invent HMAC/signature or replay ID. No webhook receiver enabled. |
| P2B-SECRET-001 | Tenant TMS and AWB HMAC secret resolution | Phase 1 Tenant.tms_secret_ref / Shipment.awb_lookup_hmac model | NOT-IMPLEMENTED | Dedicated secret manager binding and separate AWB HMAC key reference required. Never reuse TMS API token as HMAC key. |

No Phase 2B webhook, polling worker, persistence or write experiment has been run. P0-TMS-A/B/C remain DEFERRED / UNVERIFIED.


## Phase 2B contract research and design gates — 2026-12-24

| ID | Experiment / question | Status | Required evidence |
|---|---|---|---|
| P2B-ID-001 | ndr_id stable uniqueness across attempts/updates | BLOCKED / NOT-VERIFIED | Provider confirmation and fixtures covering same ID updates, repeated attempts and open-to-closed changes |
| P2B-TIME-001 | attempted_at meaning/timezone and event timestamp | BLOCKED / NOT-VERIFIED | Provider field contract plus sample values with timezone |
| P2B-PAGE-001 | Page ordering/snapshot/next_page consistency under concurrent updates | NOT-RUN | Sandbox or provider-approved fixture/fault test; verify no omission with shifting pages |
| P2B-AWB-001 | Tenant-scoped AWB HMAC lookup | NOT-IMPLEMENTED | Dedicated HMAC key reference/provider and exact one-shipment lookup tests |
| P2B-OUTBOX-001 | Atomic NDR insert + downstream intent | BLOCKED / SCHEMA CHANGE REQUIRED | Extend OutboxEvent aggregate ownership or add dedicated NDR ingestion outbox and PostgreSQL transaction tests |
| P2B-WEB-001 | Scan Push authentication/header/signature/event ID/replay contract | BLOCKED / DOCUMENT REQUIRED | Account-specific Scan Push requirement document and provider POC confirmation |
| P2B-WEB-002 | Scan Push retry/ack/order semantics | PARTIAL PUBLIC EVIDENCE | Public FAQ documents immediate retry once and Track API recovery after a missed scan; exact account-specific acknowledgement/order remains unverified |
| P2B-SEC-001 | Tenant TMS/AWB HMAC/webhook secret resolution | NOT-IMPLEMENTED | Secret manager interface, distinct refs, rotation/revocation and log-canary tests |
| P2B-RATE-001 | Shared per-key poller throttling/single flight | NOT-IMPLEMENTED | Multi-process tests and provider-safe 24/minute rolling behavior |

These are design blockers, not passing tests. No Phase 2B webhook receiver, polling worker, database ingestion or live TMS operation has been performed.
