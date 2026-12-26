# RelayX — M0–M10 Completion Plan (Milestone-Gated Waves)

| Field | Value |
|---|---|
| Document ID | RELAYX-COMPLETION-001 |
| Version | 1.0 |
| Status | ACTIVE EXECUTION PLAN — owner-approved 2026-12-26 |
| Planning authority | [Master Implementation Plan (RELAYX-MIP-001)](master-implementation-plan.md) |
| Baseline | `origin/main` @ `ab5168a2132955d0a4998c27f422472ff966ac5a` (owner merges of PR #148/#149, after #144) |
| Execution model | Milestone-gated waves; next wave starts only on ORCHER `GATE PASS` in Issue #142 |
| Owner decisions posture | OD-01/OD-02 cloud/KMS, OD-12 branch protection, ADDR-01 privacy and Experiment A credentials are **available / to be provided by owner**; M4 and M8 are therefore planned as executable, never auto-enabled |

> The [Master Implementation Plan](master-implementation-plan.md) remains the authority for milestone order, ownership, dependencies and exit criteria. This document operationalizes M0–M10 into concrete tasks, agent assignments, gates and evidence. It does **not** authorize production traffic, live TMS writes, external LLM calls, recurring schedulers or agent self-merges. No document merge transfers path ownership.

---

## 1. Starting state

Local checkout note: `feat/m1-m6-live-wiring` @ `c9d8bf5b00ded23b5e4f02c470ac6a02f498529b` was 252 commits behind `origin/main`. Work is based on current `origin/main` @ `ab5168a...` on dedicated branch `docs/orcher-completion-plan-20261226`. Uncommitted `backend/relayx_backend.egg-info/*` line-ending noise and the untracked `1797841775583-dellivery_pack_v1.1 (2).zip` must never be committed (raw dataset and generated metadata are excluded).

### Milestone disposition at baseline

| ID | Milestone | Disposition | Evidence / gap |
|---|---|---|---|
| M0 | Source of truth, governance, release baseline | **HOLD** | PRs #108, #110–#112, #148, #149, #151 merged. `main.protected=false`, rulesets empty, post-PR-#140 monitor first-alert/unchanged-second-run dispatch acceptance NOT RUN |
| M1 | Security, secrets, identity, runtime composition | **PARTIAL** | M1.1 local/dev fail-closed composition accepted (#121/#125/#128); PR #144 one-shot supervisor foundation merged. Cloud KMS/workload identity, rotation/revocation/recovery and operator token handoff open |
| M2 | Bounded workers, scheduler, operational runtime | **PARTIAL (docs + primitive)** | Recovery-lane design (#130), worker invocation contract (#135/#137), supervisor primitive (#144, 64 KiB output bound, POSIX process groups, Windows Job Object, cross-process lock). No bound business callables, scheduler, heartbeat service, recurring cadence, external sender or authoritative TMS GET reconciliation |
| M3 | Deterministic backend reattempt vertical slice | **HOLD / NOT ACCEPTED** | PR #132 evaluation-route reattempt/proposal/confirmation/dispatcher, PR #134 STOP/dispatcher cancellation fix (P1 742 passed / 0 skipped), PR #143 turn-processor fix. Full STOP-01..10 through real services, PG16 fake-executor E2E + append-only PII-minimal timeline and QA-REDTEAM signoff remain |
| M4 | Controlled TMS sandbox Experiment A | **DESIGN ONLY** | Instrumentation design (#131); experiment not run |
| M5 | Privacy-approved LLM provider + 300-case benchmark | **NOT RUN** | Deterministic offline baseline in `eval/reports/latest_summary.md`: 0.8967 accuracy, macro-F1 0.8578, safety gates 64/84. No ADDR-01/DLP signoff, no provider decision |
| M6 | Live frontend/backend integration | **NOT ACCEPTED** | `NEXT_PUBLIC_CUSTOMER_CHAT_MODE` defaults to `mock`; API client/contracts exist but no real-backend browser journey |
| M7 | Security, safety, reliability, performance | **NOT STARTED** | Gated on M3–M6 |
| M8 | Staging deployment and operational readiness | **NOT STARTED** | `infra/` has `.gitkeep` + postgres role SQL; Compose provisions db/migrate/api only |
| M9 | Benchmark-ready release candidate and signoff | **NOT STARTED** | Gated on M0–M8 |
| M10 | Controlled pilot, then live-production decision | **NOT STARTED** | Separate owner decision after M9 |

---

## 2. Agent model

Eight roles with exclusive ownership, defined in [agent-roster-and-ownership.md](agent-roster-and-ownership.md) and `.cursor/agents/*.md`:

| Agent | Type | Ownership summary |
|---|---|---|
| ORCHER | Integrator / architect | Canonical planning/status/log docs, contract freeze, GATE PASS, evidence pack (no production code) |
| FORGE | Implementation | `backend/app/api|domain|services|workers|integrations/**`, `main.py`, `schemas.py`, backend unit/contract/safety tests |
| SENTINEL | Implementation | `backend/app/db|core|evaluation/**`, platform/security tests, migrations, Compose/Docker, `infra/**`, workflows, Makefile, `.env.example` |
| PIXEL | Implementation | `frontend/**` |
| QA-REDTEAM | Independent reviewer (read-only) | Adversarial acceptance matrix, M3/M4/M7 evidence audit |
| SRE-REVIEW | Independent reviewer (read-only) | Deployment topology, identity, alerts, backup/restore, rollback |
| PRIVACY-REVIEW | Independent human/qualified reviewer (read-only) | ADDR-01, M5 data-flow, PII/DLP, provider retention |
| ML-EVAL | Independent reviewer (read-only) | Pre-registered thresholds, frozen split, scorecard reproducibility |

Four independent roles are owner-assigned in Wave 0 (MIP §4.2); until assigned, any milestone requiring them is **HOLD**, not accepted.

### Gate protocol (applies to every wave)

1. One active milestone wave, based on then-current `main`, dedicated branch, zero commits behind at review-ready time.
2. Agents work concurrently inside the wave on exclusive paths; cross-owner dependencies are requested through Issue #142.
3. Every checkpoint uses `[AGENT][M#][IN PROGRESS|BLOCKED|READY FOR GATE|ACCEPTED]` in Issue #142.
4. Exit evidence on **one exact SHA**: branch/base/head SHA, changed paths, exact commands, CI run URLs, passed/failed/skipped counts, PostgreSQL 16 status with zero required DB skips in P1, security/PII canaries, external effects (`none` unless evidenced), risks and rollback notes.
5. ORCHER records `GATE PASS` only after all implementation agents and required independent reviewers post evidence. A green CI job or open PR is not a milestone pass.
6. Project owner alone reviews and merges PRs. No agent self-merges, direct pushes to `main`, force-pushes, or production activation.

---

## 3. Wave 0 — Reconcile, freeze contracts and assign reviewers

**Lead:** ORCHER | **Supporting:** owner, all agents | **Exit:** frozen contract version and assigned reviewer roster in #142

1. Refresh to current `origin/main` @ `ab5168a...`; record exact base SHA and close out superseded local working-state noise without committing raw datasets or egg-info metadata.
2. Owner confirms in Issue #142 / [owner-decision-register.md](owner-decision-register.md):
   - OD-12: enable `main` branch protection (require PRs, `RelayX / required-pr-gate`, block force-push and deletion).
   - OD-01/OD-02: cloud target, region, workload identity and KMS/secret-manager selection for M8.
   - OD-04: trusted operator token delivery/handoff for the pilot.
   - OD-05: permitted origins, cookie domain/secure settings and customer link delivery.
   - ADDR-01 privacy boundary, M5 numeric benchmark thresholds (pre-registered before results), Experiment A sandbox credential reference and replay budget.
   - Owner/operator manual `workflow_dispatch` of `ORCHER five-minute phase PR monitor` twice on merged main to prove least-privilege token, first alert and unchanged-second-run dedup.
3. Owner assigns QA-REDTEAM, SRE-REVIEW, PRIVACY-REVIEW, ML-EVAL; ORCHER publishes the roster in #142.
4. ORCHER freezes versioned contracts from actual OpenAPI/DTO/source (no guessed fields):
   - Customer grant exchange, session read, conversation read, inbound submit, render ACK, explicit proposal confirmation: route, auth, cookie/CSRF, idempotency (canonical 32-byte → 43-char unpadded base64url), replay/conflict, pagination, status and error semantics (401/403/404/409/422/503/timeout).
   - Operator queue route/filters/cursor/masked row fields; takeover/release closed reason enums, confirmation, expiry/lease, permissions and audit.
   - Four metrics (Contacted, Recovery Secured, Resolved, Rescued): evidence source, window, numerator, denominator, `as_of`, timezone and unavailable/reason state.
   - Timeline source/category vocabulary, ordering/cursor, immutability and PII policy.
   - Worker invocation contract: per-callable input bound, one-item/limit, idempotency, session lifetime, network boundary, emitted result, exit codes.
5. Record PR #148 / #149 owner merges (`ab5168a...` / `57a987d...`); keep M0 HOLD until OD-12 and monitor dispatch acceptance are evidenced.

---

## 4. Wave 1 — M1 + M2 + M3 (critical path)

**Leads:** SENTINEL (M1/M2/DB), FORGE (M3 application) | **Supporting:** PIXEL (consumer conformance), QA-REDTEAM (independent audit) | **Exit:** ORCHER M3 GATE PASS

### M1 — Security, secrets, identity, runtime composition

- Extend ADR-008 into an owner-accepted cloud KMS/workload identity decision per OD-01/OD-02; implement the selected secret-manager adapter with least-privilege workload identity (no checked-in key bytes, no shared env fallback).
- Maintain purpose-separated keys (TMS credential, AWB DEK/envelope, AWB lookup HMAC, NDR fingerprint keyring, message/STOP/proposal HMAC, customer payload encryption, session/CSRF, operator idempotency); cross-purpose alias collision fails closed; tenant-bound AES-GCM AAD; nonce reuse prevention.
- Dual-read/reindex AWB lookup-HMAC rotation and independent fingerprint HMAC rotation; missing/revoked/expired/malformed/cross-tenant key fails before DB mutation or outbound request.
- Application-lifespan-owned customer runtime composition (PR #121/#125 M1.1 accepted); customer router default-off, enabled only in explicit non-production acceptance mode with all providers/origins/cookies present; startup diagnostics name settings, never secret values.
- Operator tenant context derived from verified principal, never URL/body/query; operator permission enforcement on every route; secret rotation/revocation/recovery/emergency-disable runbooks; canary scans across logs, traces, exceptions, DB rows, Outbox, artifacts and frontend bundles.
- P1 PostgreSQL 16 migration/RLS/least-privilege tests with zero DB skips.

### M2 — Bounded workers, scheduler, operational runtime

- FORGE publishes and ORCHER freezes a worker invocation contract for every task (recovery, NDR poller, customer-turn worker, customer-message publisher, dispatcher, reconciliation, reminder/maintenance, migration).
- SENTINEL binds the PR #144 one-shot supervisor (`backend/app/core/worker_supervisor.py`) to agreed callables: POSIX process-group / Windows Job Object containment, 64 KiB output bound, per-state cross-process lock, success-after-descendant guard, explicit environment allowlist, bounded result envelope.
- Separate lanes and credentials: recovery DB-only (never resends ambiguous TMS writes; do not wire `reconcile_customer_actions_once()` into recovery-only lane without splitting), poller read-only, customer-turn no TMS write credential, publisher channel credential only, dispatcher sole TMS write lane (default-off, dry-run on), reconciliation read-only TMS GET, migration privileged and isolated from API/workers.
- Claim-and-commit before external network I/O; no DB transaction or row lock held during TMS/LLM/chat calls; lease expiry and monotonically increasing fencing token; bounded retries only for safe reads/transport; shutdown handling, job timeout, poison-work visibility, heartbeat, run IDs, singleton lease/leader protection.
- Queue-depth, oldest-job age, last-success/last-failure timestamps, lease reclaim count and worker-lag metrics; do not hard-code cadence from P7 design — owner approves expected volume, API rate limits, retry budget and recurring schedule.
- Acceptance: duplicate invocations cause no duplicate logical messages/Actions; crash before/after I/O recovers deterministically; stale fence cannot overwrite projection; STOP wins over later send claims; Compose/local stack starts and stops deterministically.

### M3 — Deterministic backend reattempt vertical slice

- Stable versioned API contracts from M0; persistent customer route composed only in explicitly enabled non-production acceptance mode.
- One-time signed grant exchange (plain GET never consumes grant), session idle 30m / absolute 8h, CSRF, HttpOnly/Secure/SameSite cookies, cross-tenant rejection.
- Atomic inbound message + idempotency reservation + Outbox; durable turn claim/lease/fencing and exactly-once completion projection.
- Deterministic STOP and policy before any interpreter call; deterministic no-LLM reattempt/clarification path; IST date/slot validity, non-Sunday restriction, no inferred delivery promise.
- Pending Proposal (not Action) with QUEUED → AVAILABLE → DISPLAYED lifecycle; Contacted only after persisted authenticated render ACK; explicit session-bound CSRF-protected confirmation with policy/STOP/human-ownership revalidation, then immutable Action + canonical payload hash + stable idempotency identity + Attempt + Outbox.
- Only accepted Phase 3B Action/Outbox dispatcher with fake executor; authoritative fake shipment snapshot drives final state; append-only PII-minimal timeline from inbound through authoritative result.
- Truthful operator read/takeover/release path; human ownership blocks automation and never clears STOP; reattempt only in the first slice.
- **Mandatory STOP-01..STOP-10** through actual customer-chat services and PostgreSQL-backed persistence (multilingual opt-out, customer-wide cross-shipment suppression, STOP/send race, in-flight send observed without recall, durable opt-out Action, duplicate STOP, queued cancellation, STOP + takeover, post-STOP inbound, cross-tenant collision).
- P1 on PostgreSQL 16 with `RELAYX_REQUIRE_POSTGRES_TESTS=1`, zero required DB skips; exact-head P0/P1/P2/frontend/platform/aggregate green; QA-REDTEAM independent signoff.

PIXEL during Wave 1: consumer conformance review against generated OpenAPI, no live wiring, keep `Synthetic preview` label.

---

## 5. Wave 2 — M4 + M5 (parallel prep; external calls gated)

**Leads:** FORGE (M4 experiment, M5 harness/benchmark), SENTINEL (DLP infrastructure, evidence redaction) | **Independent:** QA-REDTEAM, PRIVACY-REVIEW, ML-EVAL, owner | **Exit:** ORCHER M4 + M5 GATE PASS or explicit BLOCKED decision

### M4 — Controlled TMS sandbox Experiment A

Preconditions: M1 secret handling and sandbox credential source accepted; M3 fake-executor journey green; harness reviewed against current main (no wholesale copy from divergent branch); sandbox supports operation and authoritative GET fields; post-commit response-drop fault injectable without changing provider business effect; exact retry budget and timing pre-recorded. Any missing prerequisite → `BLOCKED`, never simulated.

Steps: one fresh synthetic shipment/NDR with masked identifiers; immutable Action + canonical payload + stable idempotency key before network I/O; persist each attempt before provider request with DB transaction closed during I/O; dispatch via accepted dispatcher; inject post-commit response loss; classify ambiguous (never ACCEPTED on timeout/transport loss); bounded same-key/same-payload replay only; honour Retry-After and rate limits; authoritative read-only TMS GET; compare intended vs authoritative fields; accept only if one logical effect is proven; otherwise stop and escalate `HUMAN_REVIEW`; store redacted evidence (source SHA, attempt/Action IDs, key digest, payload hash, fault proof ID, timestamps, GET outcome, timeline event IDs); QA-REDTEAM independently inspects for raw AWB/token/customer data; ORCHER submits PASS/FAIL/INCONCLUSIVE to owner. **General retry policy stays disabled until owner accepts the experiment.**

### M5 — ADDR-01 privacy gate and 300-case benchmark

1. Dataset provenance/manifest hash (`29a1c5287bb14d4022de9d16c6a749442c14733f60bb28daef99e2c5bc58c1fb` recorded; never relabel uncertified conversations synthetic); raw archive and customer text never committed; conversation-level split to prevent leakage; immutable gold labels with reviewed adjudications.
2. **ADDR-01 first:** deterministic local address-bearing classifier/capture/bypass; regex redaction alone is insufficient; PostgreSQL acceptance proving address-bearing turn produces zero interpreter calls and zero `complete_json` persistence; PII canaries (phone, AWB, name, exact address, pincode, email, payment link, key, free-text PII); no raw text in logs/traces/audit/artifacts. PRIVACY-REVIEW signs data-flow + provider logging/retention/training/region/deletion.
3. ML-EVAL pre-registers threshold table (overall action/field quality, per-language/per-action minimums, unsafe-action and false-confirmation limits, PII/DLP tolerance, latency, availability, cost) **before** results; freezes prompt/schema/policy/model versions, dataset hash and split.
4. Deterministic no-LLM baseline first; external provider evaluation only after independent privacy/DLP approval and owner provider/data-handling approval; constrained structured outputs, no TMS tools/credentials/browser/SQL to LLM; prompt injection and adversarial text treated as untrusted.
5. Report exact action precision/recall/macro-F1, per-action and per-language metrics, field exact-match, date/slot validity, clarification/abstention, human escalation, unsafe-action, prompt-injection success, PII leak canary rate, availability/timeout, p50/p95/p99 latency, tokens/cost, human-rated multilingual quality. Hard gates: zero phone/AWB/exact-address leakage to unapproved provider, zero LLM-authorized TMS writes, zero success without authoritative outcome, zero STOP bypass, zero cross-tenant access.
6. Reproducible scorecard or explicit `BLOCKED` decision; never report scores from an unapproved external call or leaked/tuned test set.

---

## 6. Wave 3 — M6 Live frontend/backend integration

**Lead:** PIXEL | **Supporting:** FORGE (backend contract gaps), SENTINEL (session/security facts), QA-REDTEAM | **Prerequisite:** M3 + M4 + M5 GATE PASS | **Exit:** ORCHER M6 GATE PASS

- Consume frozen OpenAPI/cookie/CSRF/idempotency contract; explicit API client layer with runtime schema validation and typed errors; mock mode explicit dev/test choice, never silent fallback to mock after live API error.
- Customer chat: one-time link exchange, session read/expiry, CSRF and secure cookies (HttpOnly/Secure/SameSite; no bearer/customer secret in localStorage/sessionStorage; CSRF in memory); conversation read and message submit with stable idempotency; server-issued opaque proposal ID/status/expiry; explicit confirmation with same logical key on retry; QUEUED/AVAILABLE/DISPLAYED distinct; Contacted only after persisted render ACK; permanent STOP with no re-opt-in/undo.
- Operator console: canonical queue filters and masked fields; server metrics with source/window/denominator/`as_of`/unavailable reason; distinct timeline source categories with `audit:read`-gated audit entries; takeover/release with closed reason enums, explicit confirmation, ownership expiry and auditable timeline; Recovery Secured / Resolved / Rescued / Not yet known distinct; API failure visible, never fixture-derived success.
- `[REDACTED_ADDRESS]` localized accessible inline rendering from an already-redacted server projection only (never browser-side PII redaction).
- Unit/component/accessibility + Playwright desktop/tablet/mobile against real backend test services on the exact final commit; assert actual network calls, persisted results, cookie/CSRF behavior and no fixture fallback.

---

## 7. Wave 4 — M7 Security, safety, reliability and performance

**Lead:** QA-REDTEAM | **Implementation owners:** FORGE, SENTINEL, PIXEL | **Review:** PRIVACY-REVIEW, SRE-REVIEW | **Exit:** ORCHER M7 GATE PASS

- Security/authorization: PostgreSQL 16 tenant RLS read/write/missing-context/connection-reuse/forged-context; session expiry, link replay, cookie attributes, CSRF/origin/rotation; operator token issuer/audience/permission/JWKS negative tests; IDOR and cross-customer/cross-conversation proposal access; idempotency replay/changed payload/key rotation/cross-operation collision; injection, prompt injection, oversized/malformed structured output; SSRF and URL allow-lists; SCA, secret scanning, SAST, container/config scanning; rate limit/Retry-After/request size/timeout/concurrency abuse; append-only audit authorization; no secrets/phone/AWB/address/raw provider response in logs/metrics/traces/reports.
- Reliability/fault injection: DB restart and pool recovery; API restart during acceptance; worker crash before claim, after claim, after external I/O; lease expiry reclaim and stale fence rejection; outbox duplicate delivery and provider timeout; TMS read outage, write rejection, rate-limit and ambiguous commit; post-commit response loss (Experiment A pattern); reconciliation with matching/conflicting/stale/missing fields; customer channel delayed/duplicate delivery and ACK loss; STOP vs send and STOP vs confirmation races; human takeover vs worker completion race; scheduler duplication/missed tick/overlap; poison work, bounded retries, dead-letter/HUMAN_REVIEW; backup restore and migration rollback/forward.
- Performance: pre-register workload model and thresholds before running; staged matrix (baseline single-user, expected pilot concurrency, peak burst, sustained soak, degraded dependency, recovery); record hardware, image digest, config, workers, DB sizing, warm-up, duration, sample count, repetitions, p50/p95/p99, errors and skips.
- Exit: zero unresolved critical/high vulnerabilities, all hard safety assertions pass, all pre-registered SLO/thresholds pass, no duplicate logical effect, recovery/rollback evidenced. Unmet target is a blocker or explicitly owner-accepted limitation.

---

## 8. Wave 5 — M8 Staging deployment and operational readiness

**Lead:** SENTINEL | **Support:** FORGE, PIXEL | **Independent:** SRE-REVIEW | **Prerequisite:** M2 + M7 + OD-01/OD-02 cloud decisions | **Exit:** ORCHER M8 GATE PASS

- Versioned deployment manifests/Compose for API, migration, recovery, NDR poller, customer-turn worker, customer publisher, dispatcher and reconciliation lanes; separate service accounts/credentials; migration identity never mounted into API or runtime workers.
- Pin images by immutable digest; SBOM and vulnerability scan; deployment-time secret references only (no keys/tokens in image layers, Compose, GitHub artifacts or source).
- Provision staging DB, migrate from empty state, repeat upgrade, prove restore/rollback procedure; provision only synthetic tenant/brand/shipment/NDR/customer identities; deploy with global TMS writes off, dry-run on, customer acceptance disabled initially.
- Verify health/readiness and worker heartbeat/last-run freshness separately; TLS, CORS/cookie settings, private/allow-listed routes, no public admin interfaces.
- PII-safe structured logs, metrics, traces and alerts; dashboards for ingestion lag, queue age, turn processing, message delivery, STOP suppressions, Action states, UNKNOWN_OUTCOME, reconciliation, TMS rate limits, errors and cost.
- Runbooks for DB/TMS outage, credential revocation, key rotation/compromise, backlog, stuck lease, STOP incident, LLM/DLP outage, rollback and restore; measured backup/restore drill against owner RPO/RTO; rollback drill with no schema downgrade or unsafe outbox replay; independent kill switches for customer acceptance, model/provider calls, scheduled customer messages and TMS writes.
- Alerts fire on stale heartbeat, queue age threshold, TMS errors/rate limits, growing unknown outcomes, DB unavailability and credential resolution failure; each alert has runbook, owner, severity.

---

## 9. Wave 6 — M9 Benchmark-ready release candidate and signoff

**Lead:** ORCHER | **Contributors:** all agents and independent reviewers | **Owner:** final acceptance authority | **Exit:** owner-signed GO/HOLD

1. Freeze RC branch from current main with exact base SHA; freeze commit, migration head, image digests, config manifest, prompt/schema/policy versions, model/provider versions and dataset hash.
2. Confirm M0–M8 ACCEPTED or explicitly `NOT APPLICABLE` with owner approval.
3. On the exact RC SHA: P0 offline/docs; P1 PostgreSQL 16 fresh migration, repeat upgrade, Alembic head, full backend, RLS, security and race matrix (zero required DB skips); P2 TMS/unit/contract/platform (DB-specific skips identified, not represented as passes); frontend lint/typecheck/unit/component/build + desktop/tablet/mobile browser; worker/package/container/deployment validation and fail-closed aggregate `required-pr-gate`.
4. Run fake-executor E2E and controlled Experiment A evidence; approved 300-case benchmark, red-team matrix, performance/load matrix and privacy assessment; check dataset/model/prompt/config immutability and scorecard reproducibility.
5. Independent review of source diff, migrations, secrets, API contracts, frontend behavior, test results and external evidence; diff checks, license/dependency review, secret scan, artifact privacy check.
6. Publish benchmark-ready acceptance report with measured values, limitations, open risks and GO/HOLD recommendation. Benchmark-ready requires: complete web-chat → deterministic policy → explicit confirmation → durable Action/Outbox → controlled TMS reattempt → authoritative GET → timeline path proven; persistent APIs, non-mock frontend in acceptance mode; Experiment A PASS or owner-approved fake-executor-only scope; approved interpreter/privacy boundary (or deterministic/no-LLM-scoped scorecard); reproducible leakage-free 300-case evaluation; hard privacy/safety gates; pre-registered load thresholds passed; all exact-SHA gates green; staging deployment/restore/rollback/monitoring evidence; no unresolved critical/high findings; no raw data/secrets in artifacts; owner signature.

---

## 10. Wave 7 — M10 Controlled pilot, then separate live-production decision

**Owner-only milestone; requires a new authorization after M9.**

1. Select pilot tenant, brand, limited shipment volume, cohort, operating hours and escalation owner.
2. Approve data-processing purpose, customer contact source, retention, deletion, support and incident responsibilities; legal/privacy requirements resolved.
3. Execute capped pilot and record truthful Contacted / Recovery Secured / Resolved / Rescued evidence with authoritative denominators.
4. Live-production approval is a separate later owner decision covering real onboarding, production TMS write controls, model/provider version, staffing, service objectives, risk ownership and rollback/kill-switch tests. This plan does not pre-authorize it.

---

## 11. Priorities, dependencies and evidence rules

- **Critical path:** Wave 0 contracts → Wave 1 M3 STOP/fake-executor E2E → Wave 2 M4/ADDR-01/M5 → Wave 3 M6 → Wave 4 M7 → Wave 5 M8 → Wave 6 M9 → Wave 7 M10.
- **Parallelizable inside a wave:** M1/M2 (SENTINEL) with M3 application (FORGE) and M6 contract prep (PIXEL); M4 (FORGE) with M5 DLP (SENTINEL/FORGE) and M5 threshold/split freeze (ML-EVAL).
- **Blocking gates that cannot be waived by a timebox:** owner branch protection (OD-12), ADDR-01 upstream DLP signoff, Experiment A owner acceptance, pre-registered M5/M7 thresholds, independent QA-REDTEAM/SRE/PRIVACY/ML-EVAL reviews, owner merge and release authority.
- **Evidence labels:** `IMPLEMENTED`, `TESTED-UNIT`, `TESTED-INTEGRATION`, `TESTED-OFFLINE`, `TESTED-SANDBOX`, `OBSERVED-IN-PROVIDER`, `DOCUMENTED`, `ASSUMED`, `UNVERIFIED`; `PASS-CI`, `PASS-LOCAL`, `PASS-SANDBOX`, `PASS-REPORTED`, `FAIL`, `BLOCKED`, `NOT-RUN`.
- **Non-negotiable invariants:** no blind retries of ambiguous writes, no exactly-once claims, durable action intent before side effects, dispatcher is the sole TMS write path, proposal is not an Action, no false success without authoritative TMS evidence, permanent customer-wide STOP with no re-opt-in, no address/phone/AWB sent to third-party LLM, no live external side effects without explicit scoped owner authorization.
