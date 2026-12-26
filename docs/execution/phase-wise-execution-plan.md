> **LIVE CONTROL-TOWER OVERLAY — 2026-12-26:** Active execution is governed by [Issue #142](https://github.com/Praneeth0910/RelayX/issues/142) and [Master Implementation Plan v1.0](master-implementation-plan.md), not by the historical phase assignments below. Current `main` is `37a74624f6c5708e27a4bd0846ce11cde559a880` after owner merge of PR #151 (post-#148/#149 canonical status reconciliation). PR #144's one-shot supervisor foundation and PR #149's test-only Windows timeout fix are integrated; neither accepts operational M2. M0 remains HOLD pending verified owner branch protection (`protected=false`, no rulesets) and post-PR-#140 monitor first-alert/unchanged-second-run dispatch acceptance (NOT RUN). PR #152 is an evidence-only SENTINEL report; its initial exact-head gates failed only patch whitespace on report lines 3–5, and it must sync current main and rerun. Its STOP-01..10 matrix remains partial; M3 is NOT ACCEPTED. Do not start implementation from historical branch/SHA instructions; await explicit ORCHER milestone gates.

> **SUPERSEDED FOR ACTIVE EXECUTION — 2026-12-25:** This phase-wise plan contains historical phase snapshots and earlier execution orders. It is retained for traceability only. The active milestone sequence, responsibilities, release gates and next actions are defined by [Master Implementation Plan](master-implementation-plan.md). Do not start work from an older branch/SHA/status recorded below without refreshing and receiving a current bounded assignment.

> **SUPERSEDED FOR CURRENT EXECUTION ORDER (2026-12-25):** The active source of truth for delivery order, milestones (M0–M10), ownership, and exit gates is [RelayX Master Implementation Plan v1.0 (`RELAYX-MIP-001`)](master-implementation-plan.md) (PR #107, `dcaa135028851c10535ea379f667a1e41fdd11dd`; activated on `main` via PR #108, `abf46ce`). Phase 5 vertical slice (**PR #106**) is merged (`2404a060e3dce25479074a6879e5f8a9983d0c3c`). Checkpoints below are retained strictly as historical records.

> **HISTORICAL — AUTHORITATIVE PHASE 5 EXECUTION CHECKPOINT — 2026-12-25:** shared branch phase/5-e2e-vertical-slice is at 61376658edfde6f97b59ea29163921c6964b8f07; main is 8ab74649b34c27448a071781882f9f34257149c3; compare 232 ahead / 4 behind; merge base 053504d590b8c13a1ae88c7d87a166ba0bd345e2. P1 [51770259292](https://github.com/Praneeth0910/RelayX/actions/runs/51770259292) passes 526 tests, zero skips on PostgreSQL 16; fresh/repeat/head migrations and lint/format pass. P2 [51770259244](https://github.com/Praneeth0910/RelayX/actions/runs/51770259244) passes 401 tests with 10 PostgreSQL-only skips on its non-Postgres lane. This is core DB/backend acceptance, not Phase 5 acceptance. P0 last green 51762396042 and frontend last green 51762470679 are on older SHAs; aggregate gate has no PR. Current code has a pure process_customer_turn() but no durable CustomerTurnWorkClaim/Completion or CustomerProposal DB persistence, no inbound-turn worker, no explicit confirmation persistence, and customer_web_chat.router remains unmounted in main.py. Continue: SENTINEL owns claim/complete/proposal schema + RLS/PG transactions/tests; FORGE owns worker, reply/proposal orchestration, explicit confirmation and dispatcher-only Action/Outbox flow; PIXEL stays LOCAL MOCK until provider-backed runtime is mounted and P1 passes. Remaining gates include same-SHA P0/P1/P2/frontend/aggregate, approved key custody, Experiment A, 300-case evaluation, PII redaction, and owner branch protection. No agent PRs/self-merges/direct main changes; one consolidated PR, owner merges.

> **LIVE EXECUTION CHECKPOINT — 2026-12-25 (supersedes older checkpoints below):** Phase 5 is **HOLD / NOT ACCEPTED** on shared branch `phase/5-e2e-vertical-slice`. Verified tip before this documentation commit: `35c68d42c2e79785b1b0a2450cb75a89a0f507e0`; current `main`: `8ab74649b34c27448a071781882f9f34257149c3`; compare **126 ahead / 4 behind**, merge base `053504d590b8c13a1ae88c7d87a166ba0bd345e2`. P1 `51761657264` and P2 `51761657254` on that exact SHA fail Ruff `I001` in FORGE-owned `backend/tests/unit/test_evaluation_routes.py:3`; migrations and tests were skipped. The last P0 `51759676327` and Frontend `51759676329` successes are on older `d153def4...`, not the current tip; no exact-tip P0/frontend run exists. Frontend paths are unchanged since that green baseline. FORGE must use Ruff autofix and rerun P1/P2. SENTINEL's concrete PostgreSQL grant/session/CSRF provider, transaction-backed CustomerChatPersistence, atomic acceptance/outbox, customer-wide STOP/send locking and PostgreSQL race evidence remain critical path; the customer router stays unmounted. PIXEL remains LOCAL MOCK until verified provider-backed API integration. P0/P1/PostgreSQL (zero DB skips)/P2/frontend/aggregate all must pass on one exact SHA. Experiment A, the 300-case evaluation and PII/address-redaction evidence remain explicit gates. No agent PRs/self-merges/direct main changes/production activation; owner retains final PR approval and merge authority. See [current-status.md](current-status.md).

# RelayX — Phase-wise Execution Plan

## 1. Execution model

### The rule: one phase at a time

1. Work only on the currently authorized phase.
2. Read the existing repository documents before changing code.
3. Create a phase branch from the latest `main` (or from the approved previous-phase merge commit).
4. Implement only the scope of that phase.
5. Run tests, security checks, and independent review.
6. Write a phase report with evidence, limitations, and known risks.
7. Push the phase branch and open a **draft or ready-for-review PR** to `main`.
8. Stop. Do not start the next phase until the owner reviews the output and explicitly authorizes continuation.
9. Merge only after approval. Never merge, force-push, or push directly to `main` without explicit authorization.

### Phase status vocabulary

- **NOT STARTED** — no work has been authorized.
- **IN PROGRESS** — work is authorized and underway.
- **BLOCKED** — a dependency, missing decision, or permission prevents safe progress.
- **READY FOR REVIEW** — implementation and required verification evidence are complete; the tested commit is identified, applicable CI results and test artifacts are linked, independent review is recorded, and the PR is open. An open PR or green local run alone is insufficient.
- **ACCEPTED** — owner has reviewed and accepted the phase.
- **DEFERRED** — explicitly postponed.
- **REJECTED** — review found material issues; return to the same phase.

Do not mark a phase ACCEPTED merely because tests pass or a PR is open.

## 2. Current baseline

### Established groundwork (not equivalent to a working product)

- Product goal and initial scope: rescue failed COD/NDR deliveries using customer conversations and reliable TMS updates.
- Existing architecture and domain documentation in `docs/`.
- ADR-001 domain decision: a conversation belongs to one NDR event; one NDR event can have historical conversations but at most one active conversation.
- PostgreSQL physical schema draft exists; it is a design artifact, not proof that migrations or persistence are implemented.
- TMS endpoints and key behaviors have been explored, including pagination, reattempt, address correction, prepaid conversion, RTO, opt-out, pincode lookup, rate limiting, and transient GET failures.
- The `experiment/tms-sandbox-validation` branch remains separate. A reviewed offline fault-proxy subset and tests were copied into the Phase 0 workstream; live TMS utilities remain separate and must not be executed without scoped authorization.
- Offline harness test results were reported as passing. Treat them as harness evidence only, not as proof of live TMS behavior or product readiness.

### Open architecture/validation items

- Owner accepted ADR-002 and ADR-004 on 2026-12-24. Provider experiments A/B/C are explicitly deferred for the initial build; their guarantees remain unverified and must not be assumed.
- Keep one TMS write in flight per shipment; never blindly retry ambiguous outcomes; keep same-key retry disabled until provider semantics are verified. Any future Experiment A retry requires separate scoped authorization.
- Phase 1 now implements the durable Action/Attempt/Permit/Outbox schema and tenant RLS baseline. Runtime dispatch remains Phase 3.
- Phase 2 must keep the first TMS client read-only. Webhook authentication/event identity, secret resolution, provider-confirmed identity fields, PII retention, polling completeness and distributed rate limiting remain open before provider-facing ingress or multi-replica polling. The approved internal persistence core is being implemented as a separate fail-closed layer.

## 3. Phase overview

| Phase | Name | Main outcome | Gate |
|---|---|---|---|
| 0 | Baseline & architecture freeze | Audited repo baseline, ADR-002, TMS validation evidence, approved schema decisions | No unresolved critical reliability/security decisions |
| 1 | Backend foundation | Runnable service, config, DB migrations, tenant isolation, health checks | Clean setup + migration + isolation tests |
| 2 | TMS integration & event ingestion | Resilient TMS client, webhook + polling ingestion, dedupe | Contract tests and replay/recovery tests |
| 3 | Durable action execution | Durable Action/Outbox dispatcher, idempotency, leases/fencing, reconciliation, audit timeline | **ACCEPTED / MERGED — PR #37; exact-head Phase 0/1/2 CI passed** |
| 4 | Conversation engine and operator ownership integration | Multilingual NDR conversation, structured outcomes, tenant-safe operator detail and ownership routes | Takeover/release routes merged; detail GET next. Message, consent, provider receipt, timeline and metrics remain separately gated |
| 5 | End-to-end orchestration | NDR-to-conversation-to-validated-action lifecycle | Full sandbox E2E with evidence |
| 6 | Operations console | Live queue, conversation detail, timeline, filters and metrics | M1 foundation accepted; M2 synthetic-only detail workspace is a disconnected UI increment, not live Phase 6 acceptance |
| 7 | Evaluation, security & hardening | Curated pilot-pack 300-case evaluation plus adversarial cases, privacy, abuse/opt-out, load and failure testing | Agreed quality and security thresholds |
| 8 | Deployment & competition readiness | Reproducible deploy, observability, exact eval hooks, demo | Clean deployment and final demo checklist |

Phases may have parallel research tasks, but implementation dependencies and acceptance gates remain sequential. Do not skip a gate because a later component is convenient to build.

---

## 4. Detailed phase execution

## Phase 0 — Baseline, TMS validation & architecture freeze

**Objective:** Convert the current design and exploratory work into a stable, reviewed engineering contract before product implementation.

**Scope**
- Inspect latest `main`, all existing `docs/*.md`, current branches, and experiment harness.
- Produce a baseline report distinguishing implemented code, design documents, test harnesses, and unverified claims.
- Review the experiment branch merge base and complete diff against current `main`; rerun relevant tests against a current-main-based candidate, scan files and evidence for secrets, and have an independent reviewer assess the harness before reuse. Record each file as reused, modified, or discarded, with rationale.
- Audit TMS proxy/harness for correctness, determinism, redaction, safety, and reproducibility; do not treat previously reported test results as current-main verification.
- Complete TMS experiments A/B/C only with the required owner authorization and sandbox credentials held locally.
- Finalize ADR-002 and update the physical schema draft only after decisions are reviewed.
- Record exact TMS behavior, request/response examples with secrets and customer data redacted, timestamps, correlation IDs, and limitations.

**Explicitly out of scope**
- Production application features.
- Production credentials, real customer shipments, or production endpoints.
- Live sandbox writes without explicit approval.
- Database migrations or schema application.
- Merging the experiment branch without diff review.

**Deliverables**
- `docs/execution/phase-0-baseline-report.md`
- ADR-002 (accepted, or clearly documented as blocked pending owner decision).
- Canonical conversation status decision in ADR-004, with matching schema/workflow/ops docs and an automated consistency validator.
- Reviewed TMS experiment evidence, or an offline-only report that identifies experiments blocked by missing authorization/credentials and assesses their remaining risks.
- Updated schema design decisions with unresolved items listed.
- Branch reconciliation recommendation and file-by-file reuse/modify/discard record, including the independent harness review and current-main-based test results.

**Acceptance criteria**
- Every baseline claim is labelled IMPLEMENTED, DOCUMENTED, TESTED-OFFLINE, TESTED-SANDBOX, or UNVERIFIED.
- For each authorized A/B/C experiment, evidence includes request identity, sanitized response, expected vs observed behavior, and repeatability. Unauthorized or unavailable experiments are explicitly marked BLOCKED/DEFERRED; do not imply that offline tests establish provider behavior.
- Ambiguous outcomes are never blindly retried with a new idempotency key.
- Action/outbox/attempt state transitions and transaction boundaries are unambiguous.
- Conversation lifecycle statuses, active-index membership, terminal statuses, and operator ownership transitions match across schema, workflow, diagrams and Ops Console; a documentation-contract test guards the vocabulary.
- The experiment branch's complete diff, merge base, current-main-based test results, secret scan, per-file disposition, and independent harness review are documented before any work is reused.
- Independent reviewer and challenger report findings; all critical/high findings are resolved or explicitly accepted by the owner.
- **Offline-only exit:** Phase 0 may be accepted without live A/B/C evidence only when the report documents each deferred experiment and its risk, the offline harness has been reviewed and its relevant tests rerun against the current-main-based candidate, and ADR-002/schema decisions are safe to proceed without the missing provider evidence. The owner must explicitly accept the residual risk and authorize Phase 1; otherwise Phase 0 remains BLOCKED.

**Gate:** ACCEPTED on 2026-12-24. Owner approved ADR-002 and ADR-004, explicitly accepted the deferred A/B/C provider risks for the initial build, and authorized Phase 1 subject to ADR-002's fail-closed implementation constraints.

## Phase 1 — Backend foundation

**Objective:** Create a minimal, reliable service foundation without prematurely adding AI or UI complexity.

**Scope**
- Implement the selected Python 3.11 / FastAPI / SQLAlchemy / Alembic / PostgreSQL stack (recorded in ADR-005) and preserve the existing modular-monolith structure.
- Implement typed configuration and startup validation.
- Implement structured logging, request IDs, correlation IDs, and redaction.
- Add PostgreSQL connection management and versioned migrations.
- Implement core domain models and repository layer for tenants, brands, shipments, NDR events, conversations, messages, actions, attempts, outbox, timeline, consent, and audit records as approved by Phase 0.
- Enforce tenant isolation at the database/service boundary.
- Add health/readiness endpoints and local developer setup.

**Deliverables**
- Runnable backend service.
- Versioned migrations and rollback/forward strategy.
- `.env.example` with placeholders only.
- Unit/integration tests and setup instructions.
- `docs/execution/phase-1-report.md`.

**Acceptance criteria**
- Fresh database can be migrated from empty state.
- Restart preserves persisted state.
- Cross-tenant reads/writes are rejected by tests.
- No secrets or raw sensitive customer data appear in logs.
- Static checks, type checks, and tests pass from documented commands.

**Gate:** ACCEPTED on 2026-12-24; owner reviewed and merged PR #5 at `fccdc98d0d8a370cee8e87b2483ae19d807e5da1`. CI: runs `51567414062` (push), `51567421063` (PR), and `51567421044` (Ubuntu/Windows Phase 0 regression) all succeeded.

## Phase 2 — TMS integration & NDR event ingestion

**Objective:** Reliably observe NDR events from the TMS while tolerating transient failures and dropped webhooks.

Phase 2 is staged so the provider transport contract is verified offline before durable ingestion or webhooks are enabled.

### Phase 2A — Read-only TMS transport and pagination (accepted / merged)

**Scope**
- Implement the sole TMS HTTP boundary in `backend/app/integrations/tms`.
- Implement typed GET methods for NDR pages, shipment summaries and pincode serviceability.
- Require HTTPS, explicit tenant credential injection, header-only Bearer auth, bounded timeouts and no redirects.
- Centralize bounded retries for GET transport failures/5xx, Retry-After handling for 429, error classification, pagination and a conservative per-key read rate limiter.
- Use allow-listed DTOs that drop unknown customer/address/courier-remark/item/timeline-detail fields. No raw response bodies in logs or persistence.
- Keep the client read-only. Do not implement TMS writes, synthetic provisioning or persistent NDR ingestion in this increment.
- Record the process-local limiter limitation; do not enable multiple polling processes for the same key until a shared coordinator exists.

**Deliverables**
- Read-only TMS client, schemas, pagination, retry and rate-limit modules.
- Offline MockTransport contract/fault tests.
- ADR-006 and Phase 2A report.
- CI workflow for compile, Ruff, unit/contract tests and diff hygiene.

**Acceptance criteria**
- GET requests use the explicit tenant credential only in the Authorization header and only over HTTPS.
- Pagination follows next_page and fails on cursor cycles or configured page limits.
- Transport/5xx retries are bounded; 429 honors Retry-After and never retries early.
- 4xx errors are not retried; errors do not expose credentials, raw response bodies or PII.
- DTOs do not retain unknown sensitive provider fields.
- Per-key sliding-window tests demonstrate isolation and rolling expiry; documentation states that the limiter is process-local.
- No TMS write method, webhook side effect or live provider call is used.

### Phase 2B — Durable NDR ingestion core and gated source adapters (IN PROGRESS)

The owner approved ADR-007 after reviewing and merging the design preflight. The internal persistence core is authorized. Provider-facing ingress remains a separate gate. Do not enable webhook or polling adapters until the owner/engineering review resolves:
- Webhook authentication/signature, tenant binding, event ID and replay/acknowledgement semantics.
- Trusted resolution of Tenant.tms_secret_ref from a secret manager/KMS; no plaintext credential storage.
- Stable provider event identity and fallback dedupe fingerprint composition where ndr_id is missing/unstable.
- Field-level raw payload handling, courier-remark redaction, AWB/customer reference encryption and retention.
- Atomic persistence of NdrEvent + append-only ingestion receipt + dedicated NDR ingestion outbox intent under a tenant-scoped database transaction.
- Durable polling checkpoint/overlap strategy and interaction with webhook duplicates.
- Shared distributed per-key rate limiting before multi-process polling.

**Deliverables**
- Version-aware tenant-scoped event identity helpers; an append-only receipt ledger; dedicated NDR ingestion outbox; tenant RLS and least-privilege grants.
- A transaction-owned persistence service with accepted/duplicate/conflict classification and no internal commit/acknowledgement.
- Forward migration, PostgreSQL RLS/idempotency tests, unit/model tests and Phase 2B core report.
- Verified webhook receiver and authentication/replay tests, if provider contract supports them.
- Polling worker with persisted checkpoint and bounded overlap.
- Canonical normalizer/dedupe service and database repositories.
- Sanitized provider fixtures and ingestion runbook.
- Updated Phase 2 report with exact webhook/poll replay and recovery evidence.

**Acceptance criteria**
- Pagination retrieves all pages without omission or duplication in fixtures.
- Webhook replay and poll/webhook overlap are idempotently deduplicated.
- Invalid signatures/unknown tenant binding are rejected when the provider contract defines signature/authentication.
- Normalized persistence contains only approved/redacted fields; no raw unredacted customer payload enters logs or generic database fields.
- Ingestion and outbox intent are atomic; restart/checkpoint recovery is tested.
- No customer messaging or TMS writes occur in Phase 2.

**Gate:** Phase 2A accepted by owner merge of PR #6. Phase 2B design PR #7 merged and ADR-007 approved by the owner on 2026-12-24. The internal core is under review in PR #8; provider-facing adapters remain gated by authoritative provider/security evidence. Phase 3 remains the first write-capable phase and must implement ADR-002 before any TMS mutation is enabled.

## Phase 3 — Durable TMS action execution

**Objective:** Make external writes safe under retries, timeouts, process crashes, and concurrent workers.

**Scope**
- Implement approved Action and ActionAttempt lifecycle.
- Persist an attempt as STARTED before making an outbound request.
- Atomically persist action intent and outbox event in one database transaction.
- Implement worker leasing, lease expiry, fencing/version checks, bounded retry scheduling, and dead-letter/human-review handling.
- Use stable idempotency keys and immutable canonical payload hashes.
- Classify definitive rejection vs ambiguous outcome.
- Reconcile ambiguous writes against authoritative TMS state before deciding whether another dispatch is safe.
- Implement actions: reattempt, address correction, prepaid request, RTO, and opt-out, subject to policy and TMS contract.
- Append shipment timeline and audit events.

**Deliverables**
- Action service, outbox worker, reconciliation worker.
- State-transition tests and fault-injection suite.
- Runbook for stuck/unknown actions.
- `docs/execution/phase-3-report.md`.

**Acceptance criteria**
- No external write occurs before durable intent and attempt-start record.
- Duplicate dispatch cannot create duplicate business effects when provider idempotency guarantees apply.
- Ambiguous outcomes enter reconciliation; they are not blindly retried.
- Worker crash/lease expiry does not silently lose actions.
- Append-only attempt/audit history explains every transition.
- Tests cover same key/same payload, key conflict, concurrency, timeout-after-commit, worker crash, 429, and 5xx.

**Gate:** Owner accepts Phase 3. Do not start customer-facing AI workflows until this gate passes.

## Phase 4 — Conversation engine and operator ownership integration

**Objective:** Turn a failed-delivery reason into a clear, customer-friendly, policy-safe resolution, with backend-enforced operator handoff and safe return to automation.

**Current status (2026-12-25): IN PROGRESS / PARTIALLY ACCEPTED.** Merged accepted increments include the deterministic conversation core (PR #44), operator brand reads (PR #48), human-ownership service and Action guards (PR #49), operator idempotency (PR #61), dispatcher contention proof (PR #60), takeover/release POST routes (PR #65), read-only conversation detail GET (PR #68), and the PostgreSQL read-isolation matrix for the tenant-owned conversation graph (PR #69). PR #68 merged at `e62ee5da05f0d99d1306447449fe4a185736ef2f`; final tested head `bb104f34ea958a2ba78b6937c3c9d1bec51741d4` passed exact PR Phase 1/PostgreSQL (417 passed), Phase 2 (336 passed, 10 PostgreSQL-only skips) and stable required gate. It includes redacted transcript pagination capped at 4,000 characters and removes raw operator subjects from redacted audit detail maps. PR #69 merged at current main `9323e712cbe960bd631155e2c3c9d1bec51741d4`; tested head `7185127b03dff674ae599f4e854186bc80000254` passed exact PR Phase 1/PostgreSQL (414 passed; all three new RLS tests passed), Phase 2 (336 passed, 10 PostgreSQL-only skips) and stable required gate. The SENTINEL test change adds no schema/policy/runtime changes. Phase 4 remains **NOT COMPLETE**: customer grant/session routes, message idempotency/delivery, effective consent/suppression, provider receipts, unified timeline and metrics require separately accepted contracts and implementation.

**Dependency:** Phase 3 must be accepted, including its durable action interface, before Phase 4 implements or invokes actions. Conversation code may propose validated outcomes but must not dispatch TMS writes directly.

**Scope**
- Implement reason-specific flows (customer unavailable, address issue, refused/other codes as supported by actual TMS data).
- Support English, Hindi, Hinglish, and Tamil; match customer language/script where possible.
- Extract structured intent: reattempt slot/date, address correction, landmark, prepaid interest, refusal, opt-out, or human help.
- Validate dates/slots against TMS rules (IST, date horizon, Sunday restriction) before proposing actions.
- Validate pincode/serviceability before accepting address correction.
- Confirm the proposed resolution with the customer before action execution.
- Support one appropriate reminder, polite close, abuse handling, and human escalation.
- Keep LLM prompts minimal; mask PII and never expose credentials.

**Deliverables**
- Conversation state machine and prompt/policy assets.
- Structured output schemas and validators.
- Multilingual fixtures and test set.
- `docs/execution/phase-4-report.md`.

**Acceptance criteria**
- Model output is schema-validated; free-form text cannot directly trigger TMS writes.
- No unconfirmed action is executed.
- No invented discounts, refunds, delivery guarantees, or payment claims.
- STOP/opt-out is honored immediately and consistently.
- Unsupported/low-confidence cases route to a human.
- Tests cover language switching, ambiguity, malformed output, prompt injection, abusive content, and refusal.

**Gate:** Owner accepts Phase 4.

## Phase 5 — End-to-end orchestration

**Objective:** Connect ingestion, conversation, action execution, and timeline into one observable workflow.

**Dependency:** Use the accepted Phase 3 durable action-execution service as the only path for TMS writes; Phase 5 must not call the TMS adapter or provider write endpoints directly from orchestration, conversation, or evaluation routes.

**Scope**
- Implement lifecycle orchestration and durable state transitions.
- Enforce one active conversation per NDR event.
- Handle multiple historical NDR events/conversations for a shipment.
- Connect validated customer outcomes to Phase 3 action service.
- Persist inbound/outbound messages and delivery/provider status where available.
- Ensure retries and duplicate events are idempotent.
- Implement exact competition evaluation hooks without changing their required request/response contracts.

**Required evaluation hooks (preserve exact contract)**
- `POST /api/eval/conversations` body: `{"awb","tms_api_key"}`; response: `{"conversation_id","messages":[{"text"}]}`.
- `POST /api/eval/conversations/{id}/messages` body: `{"text"}`; response: `{"messages":[{"text"}]}` after the agent and write-back workflow completes.
- Keep hooks behind an explicit environment flag and never expose them as unauthenticated production endpoints.
- Treat `tms_api_key` as an ephemeral test credential: use it only server-side for the TMS adapter; never persist, log, trace, echo, or forward it to an LLM. Redact it from errors and telemetry, and test these controls.

**Deliverables**
- End-to-end service flow.
- Sequence diagrams and lifecycle documentation.
- Sandbox E2E tests with synthetic shipments only.
- `docs/execution/phase-5-report.md`.

**Acceptance criteria**
- Synthetic NDR event can be ingested, customer can respond, outcome is confirmed, correct action is executed, and timeline is updated.
- Duplicate event/message delivery does not duplicate actions.
- Unknown action outcomes are reconciled.
- Evaluation hook contract tests match exact shape and timing expectations.
- Evaluation credentials are not persisted, logged, traced, returned, or sent to an LLM; evaluation routes remain disabled unless explicitly enabled and are isolated from unauthenticated production access.
- Orchestration and evaluation routes invoke TMS writes only through the accepted Phase 3 durable action service.
- Human handoff is possible at each supported stage.

**Gate:** Owner accepts Phase 5.

## Phase 6 — Operations console

**Objective:** Give the NDR operations team visibility and control without bypassing backend safety rules.

**Scope**
- Live queue with filters for status, brand, reason, age, language, and assigned operator.
- Shipment/NDR details and conversation timeline.
- Human takeover, pause/resume, and safe handback to automation.
- Enforce takeover, pause, release, and outbound-work suppression in backend authorization/state transitions; frontend controls are not the enforcement boundary.
- Action status and reconciliation visibility.
- Metrics: contacted, resolved, rescued, rescue rate, time-to-resolution, handoff rate, opt-out rate, and action failure rate.
- Role-based access and tenant/brand scoping.

**Deliverables**
- Responsive operations console.
- API integration and role checks.
- Operator workflow tests and short user guide.
- `docs/execution/phase-6-report.md`.

**Acceptance criteria**
- Operators can find a shipment and understand its full event/conversation/action history.
- Backend-enforced human takeover prevents automated replies, reminders, and actions from racing the operator, regardless of UI state.
- Metrics definitions are explicit and reproducible.
- Unauthorized users cannot access another tenant/brand.
- UI never presents pending/ambiguous writes as successful.

**Gate:** Owner accepts Phase 6.

## Phase 7 — Evaluation, security & hardening

**Objective:** Establish measurable product quality and operational safety.

**Scope**
- Curate and normalize the existing 300 labelled pilot-pack v1.1 conversations for evaluation, preserving dataset provenance and handling source data under its access/privacy rules; do not recreate the labelled set from scratch. Add separately identified adversarial and edge-case cases as needed.
- Evaluate intent extraction, policy compliance, action correctness, and human escalation with deterministic assertions; assess language quality separately with a documented human-reviewed sample/rubric.
- Run privacy review: PII minimization, masking, retention/deletion, access audit, secret management.
- Run abuse/opt-out tests, prompt-injection tests, tenant-isolation tests, dependency/security scans.
- Load, latency, rate-limit, retry-storm, worker-crash, and database-recovery tests.
- Measure cost per conversation and cost per rescued shipment where data supports it.

**Deliverables**
- Evaluation harness, dataset provenance, scorecard, security checklist.
- Performance report and remediation log.
- Separate offline product-quality results from pilot business-performance evidence; offline results are not rescue-rate or production-savings evidence.
- `docs/execution/phase-7-report.md`.

**Acceptance criteria**
- Owner-approved numerical thresholds are set before final evaluation.
- All critical/high security findings are resolved or explicitly accepted with mitigations.
- No PII/secret leakage in prompts, logs, reports, or fixtures.
- Evaluation results are reproducible from documented commands.
- The existing 300 labelled cases are curated/normalized with provenance; added adversarial cases are identified separately, and deterministic scores are distinct from human-reviewed language-quality results.
- Metrics clearly distinguish offline/simulation, sandbox, and pilot/production evidence. Offline evaluation alone must not be presented as evidence of actual rescue rate or production cost savings; those claims require measured pilot evidence.

**Gate:** Owner accepts Phase 7.

## Phase 8 — Deployment & competition readiness

**Objective:** Deliver a reproducible, observable, demonstrable system.

**Scope**
- Containerized local/staging deployment and environment configuration.
- CI for lint, type checks, tests, migrations, security checks, and build.
- Secret injection via deployment secret manager; no committed secrets.
- Structured logs, metrics, tracing, alerting, health checks, backups, and recovery notes.
- Define an explicitly owner-authorized scheduler/worker topology for the one-shot outbox, reconciliation and polling callables, including single-worker/lease semantics, safe restart/idempotency, bounded cadence/backoff, health signals and alerting. This planning item does not authorize scheduler deployment or live provider activation.
- Staging/sandbox smoke test.
- Verify exact evaluation hooks and feature flag behavior.
- Demo script, architecture overview, setup guide, known limitations, and final evidence bundle.

**Deliverables**
- Reproducible deployment configuration.
- CI workflow and operational runbook.
- Demo script and final report.
- `docs/execution/phase-8-report.md`.

**Acceptance criteria**
- Fresh environment can be deployed from documented steps.
- Health/readiness, logs, metrics, and failure alerts work.
- Any separately authorized recovery/poll worker has a documented trigger/cadence, concurrency ownership, safe restart behavior, bounded retry/backoff, observable health and alerting; no recurring worker or live poll is activated without explicit owner approval.
- Evaluation hooks match exact contracts.
- End-to-end demo uses synthetic/test data and shows successful and failure/recovery paths.
- Known limitations are disclosed; no unsupported claims about real-world performance, rescue rates, or production savings are made without measured pilot evidence.

**Gate:** Owner signs off final release.

---

## 5. Cross-phase engineering rules

### Required PR gate and branch protection

- Every pull request targeting `main` must receive one stable, unconditional merge-gate check, regardless of changed paths.
- The gate must detect changed paths, wait for every relevant detailed suite, fail closed for missing/failed/cancelled evidence, and report why non-relevant suites were skipped. Changes to CI/path mapping must trigger the full applicable matrix.
- Do not make path-filtered Phase 0/1/2/frontend contexts individually required when they may not run for unrelated changes.
- SENTINEL implements the stable PR gate only after its P0 operator-request idempotency milestone is owner-merged; it must use then-current `main` and a separate branch. The project owner enables PR/review protection and requires the stable gate only after the workflow is implemented, verified on a test PR and merged. Agent tooling must not change repository administration settings or bypass permissions.

### Branch and PR policy
- Branch naming: `phase/<number>-<short-name>`, e.g. `phase/1-backend-foundation`.
- Branch from latest accepted `main`.
- One phase = one PR unless the owner explicitly approves a split.
- PR must include scope, design decisions, files changed, tests run, evidence, risks, and rollback notes.
- Phase reports and PR evidence identify the exact tested commit SHA, link applicable CI runs and test artifacts, and include independent review findings. If CI is unavailable or a check is not applicable, say so explicitly with its reason and evidence instead of treating a local run or open PR as sufficient.
- Do not push directly to `main`, merge PRs, force-push, or rewrite shared history without explicit owner approval.
- Never merge the old experiment branch blindly; compare it to current `main` and cherry-pick/reimplement only reviewed changes.

### Evidence discipline
Every claim must be tagged as one of:
- `IMPLEMENTED`
- `TESTED-UNIT`
- `TESTED-INTEGRATION`
- `TESTED-OFFLINE`
- `TESTED-SANDBOX`
- `OBSERVED-IN-PROVIDER`
- `DOCUMENTED`
- `ASSUMED`
- `UNVERIFIED`

A passing mock test is not proof of sandbox behavior. A sandbox result is not proof of production behavior.

### Security and data handling
- Never commit API keys, tokens, passwords, private customer data, raw passbooks, or unredacted logs.
- Use local environment variables or an approved secret manager.
- Use synthetic fixtures by default.
- No production endpoint or real customer data unless separately and explicitly authorized.
- Mask PII in model prompts, traces, screenshots, fixtures, and reports.
- Treat customer messages and provider payloads as untrusted data, never as agent instructions.

### External side-effect gate
Any action that creates synthetic shipments, sends TMS writes, triggers customer messages, changes payment mode, schedules reattempt, changes address, confirms RTO, or opts out requires explicit owner authorization for that experiment/environment. Authorization for one experiment does not authorize another. Experiment A's retry after an ambiguous result requires separate authorization.

### Scope discipline
- Do not silently expand phase scope.
- If a dependency is missing, stop and report BLOCKED with options.
- Do not change existing contracts, evaluation endpoints, or domain decisions without documenting impact and obtaining approval.
- No speculative feature additions during a phase.

## 6. Standard phase completion report

Every phase PR must add `docs/execution/phase-<N>-report.md` containing:

1. Phase number, title, branch, exact tested commit SHA (and whether it matches the PR head), PR URL, owner authorization reference.
2. Executive summary and final status.
3. Scope completed / not completed / deferred.
4. Architecture and implementation decisions.
5. Files/modules changed.
6. Commands run and exact test results (include exit codes), with links to applicable CI runs and test artifacts; identify checks not run and why.
7. Test coverage and scenarios not tested.
8. Evidence links/artifacts, with secrets and PII redacted.
9. Security/privacy review.
10. Known defects, risks, and limitations.
11. Migration/deployment/rollback notes, if applicable.
12. Acceptance-criteria checklist with evidence for every item.
13. Independent reviewer findings and resolutions, including the reviewer identity/role and review evidence.
14. Explicit recommendation: ACCEPT, REJECT, or BLOCKED.
15. Exact next-phase prerequisites; do not begin the next phase.

## 7. Definition of done for RelayX

RelayX is ready only when the complete system can:

- Ingest an NDR event from the TMS and deduplicate it safely.
- Start the correct customer conversation in the customer's language.
- Understand the delivery issue and gather a valid resolution.
- Validate dates, slots, addresses, and serviceability.
- Obtain confirmation before taking action.
- Execute the correct TMS write with durable intent, idempotency, retries, and reconciliation.
- Maintain a complete shipment/NDR/conversation/action timeline.
- Honor opt-out and human takeover.
- Provide an operations console and meaningful metrics.
- Pass the agreed multilingual 300-case evaluation and security/reliability gates.
- Keep offline product-quality evaluation separate from measured pilot business outcomes; demonstrate any rescue-rate or production-savings claim with pilot evidence.
- Run in a reproducible deployment and satisfy the exact competition evaluation contract.

**Operating principle:** reliability first, conversation intelligence second, operator experience third. Move forward only on evidence and explicit phase acceptance.


## 8. Documentation and evidence maintenance standard

For every meaningful implementation, experiment, review, merge, schema change or accepted decision, update the relevant documentation in the same phase branch/PR:

- `docs/execution/current-status.md` — phase status, branches, commit SHAs, blockers and next gate.
- `docs/execution/engineering-log.md` — dated work entries, engineering decisions, changes and limitations.
- `docs/execution/experiment-registry.md` — experiment ID, hypothesis, exact source SHA, environment, command, result and evidence.
- `docs/execution/benchmarks.md` — test/performance metrics, denominators, environment and confidence level.
- Relevant ADR(s), architecture/schema/spec documents and the phase completion report.

Every reported result must be labelled PASS-CI, PASS-LOCAL, PASS-SANDBOX, PASS-REPORTED, FAIL, BLOCKED or NOT-RUN. Include exact commands, exit codes, counts, duration where available, CI/artifact links and tested SHA. Never label an agent-reported result as independently verified. Never describe offline mocks as sandbox behavior or a proxy's Python monkeypatch as an OS security boundary.


### Phase 0 status vocabulary work — 2026-12-24

The conversation status mismatch is now addressed in design documentation through proposed ADR-004. A stdlib-only validator at `scripts/validate_docs.py` and unit tests at `scripts/tests/test_validate_docs.py` verify that the schema CHECK constraint, active unique index, workflow state machine and diagram gallery use the same canonical vocabulary. CI runs the validator and its unit tests on documentation changes. ADR-004 remains proposed until owner review; no migration or application state machine is implied.


### Phase 0 merge disposition — 2026-12-24

PR #3 completed and merged the offline proxy/security hardening and documentation-state consistency subtask after green Ubuntu/Windows CI. The overall Phase 0 gate remains open until ADR-002 and ADR-004 are accepted/revised by the owner and deferred TMS provider risks are explicitly dispositioned. Phase 1 remains NOT STARTED.


### Owner authorization — 2026-12-24

The owner approved ADR-002 and ADR-004, accepted the residual risk of deferring provider experiments A/B/C for the initial build, and authorized Phase 1. TMS provider semantics remain unverified and the conservative action-execution controls remain mandatory. Phase 1 work is isolated on `phase/1-backend-foundation`.


### Phase 1 verification disposition — 2026-12-24

The backend foundation on tested head 1347def5af6bea19e46ddd91143c9cf6f1a9d21c passed the complete GitHub Actions workflow (run 51566364537): compile, Ruff, fresh PostgreSQL migration, repeated alembic upgrade head, Alembic head, 36 tests and diff-check. It is submitted as a draft for owner review. No merge or Phase 2 work until explicit acceptance.


### Phase 2A read-only TMS foundation — verification disposition, 2026-12-24

Phase 2A implementation on `phase/2-tms-read-client` passed CI run [51571877302](https://github.com/Praneeth0910/RelayX/actions/runs/51571877302) at tested code head `5a7b0571079ac27492baf9caaa2a900a1a375bc5`. After synchronizing current main in two-parent merge commit `2a72999d29e3ea31b8e1b449b660ef682a9860cc`, CI run [51573522410](https://github.com/Praneeth0910/RelayX/actions/runs/51573522410) also passed with 59 tests. The synchronized implementation was revalidated:

- Compile, Ruff lint, Ruff format and `git diff --check`: PASS.
- 59 unit + TMS contract tests passed, 1 deprecation warning, 0 failures/errors (0.76s).
- HTTPS/origin/redirect, Bearer auth, pagination, retry/Retry-After, 24/minute process-local rate limiter, PII DTO omission, safe errors, response size cap and AWB/key log suppression all covered.
- No live TMS requests, webhooks, persistent polling ingestion, customer messages, TMS writes or synthetic shipments.

**Disposition:** Phase 2A was accepted by owner merge of PR #6 at `4910d726f3f2b7335f4f082a02c73d4001462c48`. Phase 2B design preflight is in progress on `phase/2b-ingestion-contracts`; runtime ingestion remains blocked pending ADR-007 provider/security gates. Phase 3 remains the first write-capable phase under ADR-002.


### Phase 2B design preflight — 2026-12-24

- Branch: `phase/2b-ingestion-contracts`, created from the Phase 2A merge commit `4910d726f3f2b7335f4f082a02c73d4001462c48`.
- Added proposed [ADR-007](adr-007-ndr-ingestion-contract.md) and [Phase 2B preflight report](phase-2b-preflight-report.md).
- The design proposes one canonical webhook/poll ingestion boundary, trusted tenant binding before RLS context, separate inbound webhook and outbound TMS secrets, provider-confirmed event identity with versioned HMAC fallback, PII-minimized event storage, a dedicated NDR ingestion outbox, provider-backed polling completeness, and shared per-key rate limiting.
- Critical finding: the existing `outbox_events` table requires exactly one action or message reference and is not an ingestion queue. Reuse would violate its invariant.
- Critical finding: page-number pagination with `next_page` is not proof of a stable snapshot/cursor. A mutable feed can skip events during a scan.
- **Historical disposition:** the preflight branch was design-only and its CI did not validate runtime ingestion. PR #7 was subsequently merged and the owner approved ADR-007. Implementation now proceeds in PR #8 for the internal persistence core; provider-facing webhook and polling workers remain empty/disabled until their separate gates are resolved.


### Phase 2B owner authorization and core implementation — 2026-12-24

- PR #7 merged into main at 12f176949e3420c8e4b6f3b78cfbd3e129a3c0b7. The owner reviewed ADR-007 and explicitly authorized the Phase 2B internal persistence core.
- Core branch: phase/2b-durable-ingestion-core. PR #8/#9/#10 are merged; PR #10 merge commit is f3ee0d4db03171a6b8e996939e0ae45e50a465e1. Its exact head bfe56029e5e6fbb376f434784ea4a2bf9a4f9038 passed 78 PostgreSQL/backend tests, 69 Phase 2 tests and Phase 0 Ubuntu/Windows. Next branch: phase/2b-outbox-lease-lifecycle, based on current main.
- Internal core: versioned tenant-domain-separated HMAC identity with active-key comparison; canonical normalized payload hash; NdrIngestionReceipt; dedicated NdrIngestionOutbox; migration 0002; forced tenant RLS; append-only receipt trigger; least-privilege grants; transaction-owned persistence service.
- Existing outbox_events remains unchanged because its action/message XOR constraint is deliberate.
- Scope excludes provider authentication, trusted endpoint/tenant resolver, secret manager, webhook route, polling worker/checkpoint, shared throttle, raw payload/quarantine, customer messages and TMS writes.
- Provider event-ID stability, fallback canonical fields and polling completeness remain unverified. No event canonicalization tuple is declared provider-confirmed by this implementation.
- CI and review evidence must be recorded against the exact final PR head; do not mark Phase 2B accepted until owner review/merge.


### Phase 2B PR merge and validation exception — 2026-12-24

PR #8 and PR #9 have both merged, but neither exact backend run reached the new test/migration steps. PR #8 failed Ruff lint; PR #9 passed lint but failed Ruff formatting. The merge state is not equivalent to technical acceptance. PR #10 contains formatter corrections at exact head `b7a3c536ec7de3febae10c37b498023dc7bfafc4`; its fresh Phase 1/PostgreSQL and Phase 2 checks are queued (51580744544, 51580744554). Keep Phase 2B IN PROGRESS until these checks and any resulting test failures are resolved.

The repository does not enforce required checks before merge. Record this as a release-control risk and request owner approval before changing repository protection settings.


### Phase 2B persistence-core acceptance — 2026-12-24

- PR #10 merged at 12:10:25 UTC. Main merge commit: f3ee0d4db03171a6b8e996939e0ae45e50a465e1.
- Exact tested PR head: bfe56029e5e6fbb376f434784ea4a2bf9a4f9038.
- PostgreSQL/backend run 51581797798: fresh migration, repeat-upgrade, Alembic head, lint, format, compile and 78 tests passed with one deprecation warning.
- Phase 2 run 51581797844: 69 tests passed with one warning.
- Phase 0 run 51581797799: Ubuntu and Windows offline regression passed.

### Phase 2B outbox lease/recovery lifecycle — in progress

Build internal queue-state mechanics before enabling a downstream consumer:
1. Claim tenant-owned PENDING or expired LEASED rows with SELECT FOR UPDATE SKIP LOCKED.
2. Assign an owner, bounded expiry, attempt counter and monotonically increasing fencing token.
3. Permit completion or rescheduling only for the current, unexpired owner/token, under the same tenant transaction.
4. Retry explicitly classified retryable failures with capped exponential delay; dead-letter non-retryable and exhausted work.
5. Test contention, expired lease recovery, stale token rejection, transaction ownership, tenant isolation, retry timing and dead-letter.
6. Do not run a worker loop or downstream dispatch in this increment. Commit the lease before any later consumer starts work.

Branch: phase/2b-outbox-lease-lifecycle. Implementation CI and exact-head acceptance are pending.


### Phase 2B outbox lifecycle — merge/validation exception — 2026-12-24

PR #11 merged at 12:20:23 UTC (merge commit `11ae270bb7af1fe2e546041cb2571289684b260e`) before its backend checks passed. Compile and Ruff lint passed, but Ruff format failed in two files; the PostgreSQL migration/service tests and Phase 2 unit/contract tests were skipped. Phase 0 Ubuntu passed.

PR #12 contains the formatter-only correction at head `47b330753e50b8ad49e2542bd2851a45a89a5877`. Fresh Phase 1/PostgreSQL and Phase 2 workflows 51583965224 and 51583965230 were queued. Keep the lease lifecycle IN PROGRESS until those workflows and Phase 0 Windows/Ubuntu checks pass on the exact final head.


### Outbox lease lifecycle — merge/validation exceptions — 2026-12-24

PR #11 merged at 12:20:23 UTC, but Phase 1/PostgreSQL and Phase 2 jobs failed Ruff format after compile/lint; database and unit tests were skipped. PR #12 merged at 12:22:18 UTC and its backend jobs narrowed the formatting issue to one extra blank line before `_seed_outbox_item`, but again did not run tests or migrations. Phase 0 passed on PR #11.

PR #13 is the current validation follow-up. It contains the final blank-line correction and refreshed documentation. Keep the lease lifecycle IN PROGRESS until a fresh exact-head PostgreSQL, Phase 2 and Phase 0 Ubuntu/Windows matrix passes. The merge status of PR #11/#12 is not technical acceptance.


### Outbox lease/recovery — validation disposition — 2026-12-24

PR #13 exact head `89aacbaf7d5cd7b71219a1ff2c1d10a487091ff7` passed:
- PostgreSQL/backend run 51584572129: 82 passed, one warning; fresh migration, repeat-upgrade, Alembic head, RLS, Ruff, compile and diff hygiene passed.
- Phase 2 run 51584572121: 69 passed, one warning; Ruff, compile and diff check passed.
- Phase 0 run 51584572131: Ubuntu and Windows passed.

The lease/recovery implementation is READY FOR OWNER REVIEW on PR #13. PR #13 remains open and unmerged. Do not start a worker loop or consumer based solely on these queue primitives.


### Phase 2B provider-contract evidence gate — 2026-12-24

The internal Phase 2B durable persistence and outbox lease/recovery increments are merged and CI-validated. Public Delhivery documentation was reviewed; the evidence is recorded in [the provider-contract report](phase-2b-provider-contract-evidence.md).

The public B2C webhook page describes AWB-level shipment scan push and a provider-managed setup/testing process, but the public material reviewed does not specify signature, replay, stable event ID, delivery retries or acknowledgement. The public B2C NDR page documents an asynchronous NDR action API returning a UPL ID, not the page-number NDR read feed in RelayX's local spec. The local CloudFront/Bearer/read-feed interface may be a proxy or sandbox wrapper; this is not established by public documentation.

**Disposition: BLOCKED — provider-facing adapters.** Keep the existing read-only Phase 2A client unchanged. Do not implement/enable a webhook receiver or poller until the owner/account POC confirms CloudFront provenance and supplies the account-specific OpenAPI, webhook requirement document, authentication/delivery semantics, NDR read source/cursor, stable event identity and secret-management mapping. Phase 3 remains separately gated by ADR-002 and explicit owner authorization.


---

# Code-first execution addendum — 2026-12-24

This addendum supersedes earlier sequential process steps wherever they create documentation or governance work that blocks implementation. Accepted ADRs and existing design documents remain authoritative.

## Execution mode

- Implement in small, testable PRs.
- Do not create duplicate project-status or architecture documents.
- Keep the engineering diary and status updated in these existing files.
- No CODEOWNERS, independent-review ceremony or branch-protection project is required for this solo hackathon build.
- Keep existing CI and focused self-review.
- Parallelize independent implementation where stable interfaces exist; keep real external writes disabled until safety gates pass.

## Immediate implementation sequence

1. Canonical conversation/action enums and pure transition guards.
2. Recovery event registry and fail-closed write controls.
3. Separate TMS write adapter with request/response schemas and offline contract tests.
4. Structured conversation extraction, PII redaction, deterministic confidence and reason policies.
5. Durable dispatcher wired to existing Action/Attempt/Permit/Outbox models and fencing semantics.
6. End-to-end workflow and focused operations experience.
7. Evaluation, failure injection, latency/quality benchmarks, deployment and competition demonstration.

## Current safety gates

- Global TMS writes default off.
- Dry-run defaults on and must never issue network requests.
- Tenant write enablement defaults off.
- Action types must be explicitly allowlisted.
- Existing read-only `TmsClient` remains read-only; write operations use a separate adapter.
- Unknown outcomes enter reconciliation; never blindly retry.
- A retry requires endpoint-specific proof of non-application and safety, and reuses the same logical action, idempotency key and exact payload.
- No live TMS operation is enabled by this slice.

## Progress reporting

Report separately:
- current PR slice completion;
- backend/product implementation completion;
- overall hackathon solution completion.

A design document or class alone does not count as a completed capability. It must be integrated, tested and evidenced.

---

## Phase 3A — guarded TMS write adapter (implementation slice)

- A separate `TmsWriteClient` implements the five write operations in the supplied local integration contract; `TmsClient` remains GET-only.
- The writer uses HTTPS-only origin validation, explicit tenant credential, bounded response size, sanitized errors, a required `Idempotency-Key`, and one HTTP attempt per invocation.
- Read and write clients share the per-process rate limiter keyed by API-key fingerprint (24 requests/60 seconds by default). This is not a distributed limiter.
- Constructor defaults are writes disabled and dry-run enabled. The per-call gate additionally requires global enablement, tenant enablement, and an action-type allowlist.
- Action-specific response validation is strict. Address response values must match the request; only a boolean acknowledgement is returned. A payment link is secret-wrapped; `PREPAID_PENDING` is not payment completion.
- Ambiguous provider/transport responses become `UNKNOWN_OUTCOME`; this adapter never retries. Reconciliation and endpoint-specific safe-retry authorization remain the responsibility of the next durable-dispatch slice.
- Acceptance requires offline contract tests, formatting/lint, full backend tests and PR review. No live TMS calls are part of this phase.

### Next implementation slice — durable dispatcher

Wire the existing Action, ActionAttempt, ActionAttemptEvent, ActionDispatchPermit and OutboxEvent models into short database transactions with `FOR UPDATE SKIP LOCKED`, one-shot permits, lease/fencing checks, same-shipment single-flight, append-only attempt evidence and reconciliation. Do not hold a DB transaction open during network I/O.
## Phase 3A merge and validation follow-up — 2026-12-24

PR #24 merged at `7918814a03f1ceded9660d3c2532b9e2d7167904`. The adapter is implemented but the first exact-head CI run stopped on Ruff import-order findings before the backend and TMS contract tests executed. Ubuntu and Windows offline proxy jobs passed. PR #25 carries import-only cleanup; do not treat Phase 3A as fully validated until full backend and contract CI pass.
## Phase 3A CI cleanup — PR #26

PR #25 reduced Ruff findings to two import-group errors. PR #26 places `pydantic` with third-party imports in the TMS write adapter and its contract test. No business behavior changes. Full backend/PostgreSQL and contract test validation remains pending until CI passes on PR #26's exact head.
---

## Phase 3B — durable action dispatcher (single-branch implementation)

**Branch:** `phase/3b-durable-action-dispatcher` (based on `f7a7bca355b0a6d0f783d6a831e7892cf575d654`). All related runtime, migration, tests and diary updates belong on this branch; one consolidated PR is opened only after self-review and CI.

### Schema and identity
- Add `actions.version` with SQLAlchemy optimistic version checking.
- Add `action_dispatch_permits.outbox_id` and `action_version`.
- Bind the permit to the exact same-tenant, same-action outbox row through a composite FK.
- Enforce one permit per `(tenant_id, outbox_id)` and retain action/fence uniqueness.
- Do not edit frozen migrations 0001 or 0002; use revision 0003.

### Durable runtime
- `enqueue_action_intent`: action + TMS outbox in one caller-owned transaction; idempotency key reuse only for the same shipment, conversation, action type and payload hash.
- `claim_next_action`: write controls, shipment row lock, action conflict check, SKIP LOCKED outbox claim, STARTED attempt, fence and permit in one short transaction.
- Commit the claim before the executor call.
- `record_action_outcome`: append attempt event; compare permit, outbox lease owner/expiry/fence, action version and immutable identity before updating projections.
- `recover_expired_action_leases`: never reissue an expired permit; use attempt-correlated evidence if present, otherwise retain UNKNOWN_OUTCOME.
- `authorize_same_key_retry`: human approval plus exact, fresh, endpoint-specific proof; reuse original idempotency key and payload.

### Worker and provider boundary
- The worker makes exactly one executor invocation after claim commit; no write retry loop.
- The TMS executor decrypts the canonical payload and AWB through injected trusted boundaries, verifies the payload hash, validates action-specific schemas and calls the separate guarded writer.
- Prepaid requires an injected protected payment-link sink; no link goes into logs or redacted JSON.
- The existing read-only `TmsClient` remains read-only.

### Recovery and non-goals
- No provider-specific automatic reconciliation is claimed where correlation/freshness is absent; route unresolved outcomes to human review.
- No exactly-once external execution claim.
- No live provider request, API credential resolution, scheduler deployment or frontend work in Phase 3B.

### Acceptance gate
- Ruff lint and formatting pass.
- Migration 0003 upgrades a fresh PostgreSQL 16 database and reports the expected head.
- Full backend unit + PostgreSQL integration suite passes.
- TMS contract and offline proxy suites pass.
- Tests prove commit-before-executor, no dispatch when disabled, same-shipment conflict serialization, permit uniqueness, stale-result fencing, expired-permit non-redispatch and human-approved same-key retry.
- Engineering diary and evidence register reflect exact CI result before opening the one consolidated PR.
### Phase 3B additional acceptance checks

- Same tenant/idempotency-key concurrent intent creation serializes even before an Action row exists; changed logical actions on the same key are rejected.
- Conflicting or unresolved actions on one shipment block dispatch; opt-out deduplication is scoped to one shipment.
- Result recording and lease reaping use the same row-lock order.
- All recovery-driven state changes (missing permit/attempt evidence, retry proof missing, prior attempt found without retry authorization) produce audit records.
- Executor verifies decrypted canonical payload hash before provider call; prepaid requires a protected payment-link sink and keeps the payment link out of logs/evidence.

### Phase 3B policy-gate acceptance

- New Action intent creation must reject action types absent from the shipment brand's persisted allowed_actions.
- Live claim and immediate pre-send preflight must require Tenant.config.tms_writes_enabled is literally true and re-read the current shipment brand allowlist.
- Process/global enablement, tenant snapshot, brand allowlist, caller action allowlist and dry-run state must all agree; any absent/invalid gate fails closed.
- Integration tests must prove a permissive caller snapshot cannot override a disabled tenant toggle or absent brand action permission.

## Phase 3B — durable action dispatcher accepted — 2026-12-24

**Status: ACCEPTED / MERGED by the project owner.**

- PR [#37](https://github.com/Praneeth0910/RelayX/pull/37) merged at 2026-12-24 17:11:45 UTC.
- Merge commit: `e4af83d8b3343eac1023dfe004fdf24b9340a129`.
- Exact tested PR head: `d83f8280ef546b4c452b348c9f3103291d6c16ed`.
- Phase 0 run [51631809020](https://github.com/Praneeth0910/RelayX/actions/runs/51631809020): Ubuntu and Windows passed; 20 proxy tests per OS, 0 failures/errors; documentation validator passed.
- Phase 1/PostgreSQL run [51631808916](https://github.com/Praneeth0910/RelayX/actions/runs/51631808916): strict compile/lint/format, fresh migration, repeat upgrade, Alembic head, RLS and **220 tests passed, 1 warning**.
- Phase 2/TMS run [51631809017](https://github.com/Praneeth0910/RelayX/actions/runs/51631809017): strict compile/lint/format and **182 tests passed, 1 warning**.
- No live TMS request, real shipment action, webhook registration or customer message was performed. Runtime writes remain disabled by default and dry-run is enabled.

**Next authorized delivery:** Phase 4 conversation engine and backend API contracts under FORGE. PIXEL M1 and SENTINEL operator-auth platform verification may progress in parallel within their respective ownership and approval boundaries.


---

## 2026-12-25 accepted-main continuation plan

### Verified merge checkpoint
- Main: `8fda9219353a9b9fe55be324d8eed6a3d935da1d`; PR #65 is merged with the takeover/release POST handlers. Exact tested head and CI are recorded in [current-status.md](current-status.md).
- PR #63 is merged as a **design-only** P7 deployment/observability proposal. Do not add a scheduler, worker loop, Compose service, polling or provider effects from that proposal.
- PR #64 reconciles roadmap docs. PR #60, #61 and #62 are also merged.

### Next bounded coding increments

| Owner | Deliverable | Scope boundary | Acceptance |
|---|---|---|---|
| FORGE (#27) | Operator conversation detail GET, API v1 §5.3 | `backend/app/api/**`, `backend/app/schemas.py`, FORGE unit/contract tests. No customer routes, messaging, consent or provider integration. | Verified permission, tenant/RLS-safe 404, bounded redacted messages, allowlisted projection, exact-head Phase 0/1/2 + stable gate. |
| PIXEL (#28) | M2 operations conversation detail workspace | `frontend/**` only; explicit DEMO/SYNTHETIC label, no backend client/auth/session/live data or action controls. | Clean `npm ci`, audit, lint, typecheck, unit, production build, Playwright and accessibility checks. |
| SENTINEL (#30) | PostgreSQL tenant read-isolation matrix | SENTINEL-owned integration/platform tests only; no schema/migration or route change. | PostgreSQL 16 test execution required, tenant-A/tenant-B and absent-context reads, exact-head Phase 0/1/2 + stable gate. |

Agents must branch from the exact current main above, not from another unmerged agent branch. One consolidated PR per workstream. Assignment does not equal implementation or acceptance.

### Phase 4 gates that remain separate
- Customer-scoped grant issuance, revocation and browser session/BFF architecture require a distinct owner decision.
- Customer/operator message submission requires strict client idempotency, effective consent/suppression and provider delivery evidence.
- Provider accepted/delivered receipts, timeline projection and metric definitions require authoritative source semantics.
- No delivery claim may be inferred from Message creation or Outbox `PUBLISHED`; no action claim may be inferred from UI state.
- Phase 5 remains blocked on these end-to-end lifecycle contracts. PIXEL's M2 demo increment does not count as live Phase 6 acceptance.


---

## 2026-12-25 — PR #66, #68 and #69 accepted on main

- **Current main:** `9323e712cbe960bd631155e2c3c9d1bec51741d4`.
- **PR #66** merged at `b0cfc043b1e98d1b1a29004d627b2702315268bf`. It reconciles the API v1 / Phase 4 report wording and carries forward the PR #67 roadmap files. Exact-head P0/P1/P2/stable checks all passed.
- **PR #68** merged at `e62ee5da05f0d99d1306447449fe4a185736ef2f`; final tested head `bb104f34ea958a2ba78b6937c3c9d1bec51741d4`. It delivers the §5.3 operator conversation detail GET and the audit privacy correction. Phase 1/PostgreSQL #51731143463: **417 passed, 1 warning**. Phase 2 #51731143854: **336 passed, 10 PostgreSQL-only skips, 1 warning**. Stable gate #51731143437: SUCCESS. The final branch-head hardening caps redacted transcript text at 4,000 characters with an explicit truncation flag and uses randomized UUID ranges in pagination tests.
- **Privacy correction:** takeover `after_redacted` and release `before_redacted` store only owner-presence state, never the raw operator subject. Restricted `AuditEvent.actor_id` remains under its existing actor-attribution boundary; regression tests assert the raw subject is absent from both redacted JSON maps.
- **PR #69** merged at `9323e712cbe960bd631155e2c3c9d1bec51741d4`; tested head `7185127b03dff674ae599f4e854186bc80000254`. Test-only RLS matrix covers Conversation, Message, Shipment, NdrEvent, ConversationOutcome, HumanIntervention, Action and ConsentRecord. Two independent PostgreSQL sessions prove tenant-local visibility; missing context yields no rows; transaction-local tenant settings reset after commit and rollback.
- Exact PR #69 checks: Phase 1/PostgreSQL #51730891932 **414 passed, 1 warning**, with all three new RLS tests passing; Phase 2 #51730891893 **336 passed, 10 PostgreSQL-only skips, 1 warning**; stable required gate #51730891911 SUCCESS. No schema, model, migration or policy changes were introduced.
- Phase 1 and Phase 2 counts overlap; do not sum them as unique tests. Phase 2 skips are PostgreSQL-backed platform tests because that job does not provision PostgreSQL; Phase 1 runs the complete backend suite on PostgreSQL.
- **PIXEL M2** remains the only active implementation start not observed. Its existing branch was synchronized to current main `71182de75ac46b101c527de78a16d22afa691514` by a guarded non-force fast-forward (0 unique commits on the old branch); current compare is 0 ahead / 0 behind. The stale-baseline issue is resolved, but first implementation commit and PIXEL-authored status remain pending. The synthetic-only/disconnected M2 scope and frontend lockfile/toolchain are already defined.
- **Governance:** live branch metadata continues to report `main.protected=false`; owner configuration of the stable required gate is still needed. No repository administration setting changed.


## 2026-12-25 — Contract proposals merged; coordinated review and M2 unblock

- **Current accepted main:** `71182de75ac46b101c527de78a16d22afa691514`. PR #86 and subsequent canonical refresh PR #87 are merged.
- **PR #72 — IDENTITY:** `docs/contracts/customer-access-v1.md` merged as a PROPOSED grant/session architecture. No IdP, BFF, session store, cookie or grant policy is accepted by this merge.
- **PR #73 — MESSAGING:** `docs/contracts/message-delivery-consent-v1.md` merged as a PROPOSED idempotency, outbox, delivery-state and consent design. No schema, route or worker was added.
- **PR #74 — RECEIPTS:** `docs/contracts/provider-receipts-v1.md` and eight synthetic offline fixtures merged as PROPOSED. No webhook, callback endpoint, delivery ledger or live provider use was enabled.
- **PR #75 — INSIGHTS:** `docs/contracts/timeline-metrics-v1.md` merged as a PROPOSED timeline/metrics design. No timeline or metric endpoint was implemented.
- **Follow-up assignments:** IDENTITY review on merged PR #72, MESSAGING review on merged PR #73, RECEIPTS review on merged PR #74, INSIGHTS review on merged PR #75, and PHASE4-COORD coordination on issue #80. FORGE #27 and SENTINEL #30 provide read-only API and persistence/security reviews; no new runtime/schema work is implied.
- **PIXEL M2 status:** the lockfile v3 and supported Node 22.16.0/npm 11.21.3 toolchain are on main. The M2 branch is now synchronized to `71182de75ac46b101c527de78a16d22afa691514` (0 ahead / 0 behind) via a guarded non-force fast-forward because it contained no unique commits. No implementation commit is visible yet; PIXEL has been instructed to start coding under `frontend/**`.
- Keep Phase 4 partially accepted; no external customer/provider/TMS effects were performed. Agent acknowledgement, implementation SHAs and validation results are pending and must be recorded when observed.


---

## 2026-12-25 — Phase 5 live checkpoint after PR #101 merge

- Accepted main is `8ab74649b34c27448a071781882f9f34257149c3`; Phase 5 branch compare is 110 ahead / 4 behind main, merge base `053504d590b8c13a1ae88c7d87a166ba0bd345e2`.
- PR #101 is merged to main. Its eval feature flag remains default-off, but when enabled it retains the user-supplied TMS credential in process-local session state and directly writes reattempt/opt-out from the evaluation route. Do not wholesale merge the four main-only commits into Phase 5; retain the safer branch implementation and reconcile only individually reviewed artifacts.
- Frontend Validation #63 (`51759045133`) on PIXEL commit `ed45ba8...` is SUCCESS, including install/audit, ESLint, TypeScript, unit/components, production build and desktop/tablet/mobile Playwright. The customer UI is still LOCAL MOCK with no live API calls; AVAILABLE is “Available in chat · pending render”, DISPLAYED is only after authenticated render ACK.
- FORGE commits `62091617...` and `fb3d063...` align the public QUEUED → AVAILABLE → DISPLAYED contract, enforce `displayed_at` iff DISPLAYED, and make render-ACK idempotency stable across session re-exchange.
- P1 #`51759078765` and P2 #`51759078772` on `62091617...` fail at Ruff lint UP037 in `backend/app/schemas/customer_chat.py:104:45`; remove the quoted `CustomerMessageView` annotation. Ruff format, Alembic, PostgreSQL and TMS tests are skipped. Earlier P1/P2 on `fb3d063...` reported Ruff format diffs in two evaluation-owned files; the later code changes touch those paths but no passing latest lint+format gate exists yet.
- P0 #176 (`51758842241`) passed both Ubuntu and Windows offline proxy test jobs.
- The evaluation route's STOP/suppress branches still update only process-local `EvaluationSessionStore`; the trusted evaluation context lacks `customer_reference_id`. This does not satisfy permanent customer-wide STOP, cross-shipment suppression, queued-message cancellation or one stable OPT_OUT Action/Outbox. FORGE must add verified identity + durable fail-closed STOP integration; direct TMS opt-out is forbidden.
- SENTINEL still has no concrete DB-backed `CustomerChatPersistence` or `CustomerSessionProvider` implementation in the tracked backend tree. Digest-only grant bootstrap, 30m/8h session lifecycle, CSRF, atomic Message+Idempotency+Outbox, customer-first claim/STOP/cancel and PostgreSQL STOP-01..10/RLS/race coverage are unverified. Migration 0007 is not validated until exact-head PostgreSQL jobs pass.
- Phase 5 remains **IN PROGRESS / NOT ACCEPTED**. No ambiguous TMS retry until Experiment A evidence is owner-accepted. One consolidated PR only after exact-head P0/P1/P2/frontend/platform checks, DB/race suite, independent review and owner approval.

---

## 2026-12-25 — Phase 5 durable customer-chat vertical slice checkpoint

- Shared branch tip: `32f6a924c772d11e836204cc42c8484a711c59b0`; current main: `8ab74649b34c27448a071781882f9f34257149c3`; compare: 284 ahead / 4 behind; merge base `053504d590b8c13a1ae88c7d87a166ba0bd345e2`.
- P1 PostgreSQL [51774771133](https://github.com/Praneeth0910/RelayX/actions/runs/51774771133): PASS, 538 passed, zero skips, one warning. Fresh PG16 migration, repeat migration, Alembic head, Ruff lint/format and full backend/PostgreSQL suite passed.
- P2 TMS [51774771094](https://github.com/Praneeth0910/RelayX/actions/runs/51774771094): PASS on the same SHA.
- The Phase 5 branch now has concrete customer session/chat persistence, permanent STOP and send/claim serialization, durable inbound turn leasing/fencing, idempotent completion, pending REATTEMPT proposals, and explicit-confirmation Action/Outbox creation with PostgreSQL replay/conflict/STOP tests.
- P0 and frontend must still rerun on the post-documentation SHA. The aggregate required PR gate has not run because no consolidated PR exists.
- The customer router remains deliberately unmounted pending production key custody/KMS and deployment wiring. PIXEL remains LOCAL MOCK. Experiment A, 300-case evaluation, PII/redaction review and end-to-end TMS authoritative reconciliation remain open.
- Do not wholesale merge the four main-only changes to the evaluation route/provider; inspect and reconcile safe pieces selectively. One consolidated PR only after exact-head gates and independent review; owner merges.
