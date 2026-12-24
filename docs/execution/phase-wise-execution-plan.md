# RelayX — Phase-wise Execution Plan

> **Purpose:** Deliver RelayX in small, verifiable phases. Each phase ends with evidence, a reviewable GitHub pull request, and an explicit go/no-go decision before the next phase starts.
>
> **Status as of 2026-12-24:** Discovery and architecture groundwork exist. TMS behavior has been explored, and an offline fault-injection validation harness has been reported as passing. The product application is **not yet complete**. Live TMS fault experiments remain gated by explicit authorization.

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
- **READY FOR REVIEW** — implementation and evidence are complete; PR is open.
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
- A separate experiment branch contains fault-injection/harness work. It is not merged into `main`; inspect and reconcile it deliberately, not by blind merge.
- Offline harness test results were reported as passing. Treat them as harness evidence only, not as proof of live TMS behavior or product readiness.

### Open architecture/validation items

- Complete the TMS failure-mode experiments (lost response after commit, same idempotency key with changed payload, concurrent duplicate dispatch) only after the required explicit authorization.
- Experiment A's retry-after-ambiguous-result requires its own explicit authorization.
- Finalize ADR-002 for durable action execution, attempts, outbox, idempotency, reconciliation, and worker recovery.
- Close schema gaps: durable STARTED attempt state, lease ownership/expiry/fencing, immutable action payload reference, append-only attempt history, and transaction boundaries.
- Reconcile the experiment branch with current `main` after reviewing its complete diff and tests.

## 3. Phase overview

| Phase | Name | Main outcome | Gate |
|---|---|---|---|
| 0 | Baseline & architecture freeze | Audited repo baseline, ADR-002, TMS validation evidence, approved schema decisions | No unresolved critical reliability/security decisions |
| 1 | Backend foundation | Runnable service, config, DB migrations, tenant isolation, health checks | Clean setup + migration + isolation tests |
| 2 | TMS integration & event ingestion | Resilient TMS client, webhook + polling ingestion, dedupe | Contract tests and replay/recovery tests |
| 3 | Durable action execution | Outbox workers, idempotency, retries, reconciliation, audit timeline | Fault-injection and duplicate-dispatch tests |
| 4 | Conversation engine | Multilingual, reason-specific NDR conversation and structured outcomes | Conversation evaluation and safety tests |
| 5 | End-to-end orchestration | NDR-to-conversation-to-validated-action lifecycle | Full sandbox E2E with evidence |
| 6 | Operations console | Live queue, conversation timeline, filters, takeover, metrics | Operator workflow acceptance |
| 7 | Evaluation, security & hardening | 300-case eval, privacy, abuse/opt-out, load and failure testing | Agreed quality and security thresholds |
| 8 | Deployment & competition readiness | Reproducible deploy, observability, exact eval hooks, demo | Clean deployment and final demo checklist |

Phases may have parallel research tasks, but implementation dependencies and acceptance gates remain sequential. Do not skip a gate because a later component is convenient to build.

---

## 4. Detailed phase execution

## Phase 0 — Baseline, TMS validation & architecture freeze

**Objective:** Convert the current design and exploratory work into a stable, reviewed engineering contract before product implementation.

**Scope**
- Inspect latest `main`, all existing `docs/*.md`, current branches, and experiment harness.
- Produce a baseline report distinguishing implemented code, design documents, test harnesses, and unverified claims.
- Review experiment branch files and complete diff; identify reusable work and conflicts with current `main`.
- Audit TMS proxy/harness for correctness, determinism, redaction, safety, and reproducibility.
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
- Accepted ADR-002 (or a clearly documented blocked decision list).
- Reviewed TMS experiment evidence, or a BLOCKED report explaining missing authorization/credentials.
- Updated schema design decisions with unresolved items listed.
- Branch reconciliation recommendation.

**Acceptance criteria**
- Every baseline claim is labelled IMPLEMENTED, DOCUMENTED, TESTED-OFFLINE, TESTED-SANDBOX, or UNVERIFIED.
- A/B/C evidence includes request identity, sanitized response, expected vs observed behavior, and repeatability.
- Ambiguous outcomes are never blindly retried with a new idempotency key.
- Action/outbox/attempt state transitions and transaction boundaries are unambiguous.
- Independent reviewer and challenger report findings; all critical/high findings are resolved or explicitly accepted by the owner.

**Gate:** Owner accepts the architecture and authorizes Phase 1.

## Phase 1 — Backend foundation

**Objective:** Create a minimal, reliable service foundation without prematurely adding AI or UI complexity.

**Scope**
- Confirm backend language/framework and project structure from existing repository conventions.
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

**Gate:** Owner reviews PR and accepts Phase 1.

## Phase 2 — TMS integration & NDR event ingestion

**Objective:** Reliably observe NDR events from the TMS while tolerating transient failures and dropped webhooks.

**Scope**
- Implement typed TMS client for documented endpoints.
- Centralize auth, timeouts, retry policy, backoff, jitter, rate limiting, pagination, and error classification.
- Respect 429 `Retry-After`; retry safe reads on transient failures.
- Implement webhook registration/verification/ingestion if supported by the contract.
- Implement scheduled polling/reconciliation as webhook-loss fallback.
- Deduplicate events using the approved stable identity/fingerprint strategy.
- Store raw provider payload only where justified, encrypted/retained according to policy; otherwise store normalized fields.

**Deliverables**
- TMS client and contract tests.
- Webhook receiver and polling worker.
- NDR normalization/deduplication pipeline.
- Sanitized fixtures and operational runbook.
- `docs/execution/phase-2-report.md`.

**Acceptance criteria**
- Pagination retrieves all pages without duplication or omission in fixtures.
- Transient read failures recover within bounded policy.
- Rate-limit behavior respects provider instructions.
- Duplicate webhook + poll observations do not create duplicate active work.
- Invalid signatures/unknown tenants are rejected if signature verification is part of the provider contract.
- Tests do not depend on live customer data.

**Gate:** Owner accepts Phase 2.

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

## Phase 4 — Conversation engine

**Objective:** Turn a failed-delivery reason into a clear, customer-friendly, policy-safe resolution.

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
- Human handoff is possible at each supported stage.

**Gate:** Owner accepts Phase 5.

## Phase 6 — Operations console

**Objective:** Give the NDR operations team visibility and control without bypassing backend safety rules.

**Scope**
- Live queue with filters for status, brand, reason, age, language, and assigned operator.
- Shipment/NDR details and conversation timeline.
- Human takeover, pause/resume, and safe handback to automation.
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
- Human takeover prevents automation from racing the operator.
- Metrics definitions are explicit and reproducible.
- Unauthorized users cannot access another tenant/brand.
- UI never presents pending/ambiguous writes as successful.

**Gate:** Owner accepts Phase 6.

## Phase 7 — Evaluation, security & hardening

**Objective:** Establish measurable product quality and operational safety.

**Scope**
- Build at least 300 deterministic conversation evaluation cases across languages, reasons, edge cases, and adversarial inputs.
- Evaluate intent extraction, policy compliance, action correctness, language quality, resolution rate, and human escalation.
- Run privacy review: PII minimization, masking, retention/deletion, access audit, secret management.
- Run abuse/opt-out tests, prompt-injection tests, tenant-isolation tests, dependency/security scans.
- Load, latency, rate-limit, retry-storm, worker-crash, and database-recovery tests.
- Measure cost per conversation and cost per rescued shipment where data supports it.

**Deliverables**
- Evaluation harness, dataset provenance, scorecard, security checklist.
- Performance report and remediation log.
- `docs/execution/phase-7-report.md`.

**Acceptance criteria**
- Owner-approved numerical thresholds are set before final evaluation.
- All critical/high security findings are resolved or explicitly accepted with mitigations.
- No PII/secret leakage in prompts, logs, reports, or fixtures.
- Evaluation results are reproducible from documented commands.
- Metrics clearly distinguish simulation, sandbox, and production evidence.

**Gate:** Owner accepts Phase 7.

## Phase 8 — Deployment & competition readiness

**Objective:** Deliver a reproducible, observable, demonstrable system.

**Scope**
- Containerized local/staging deployment and environment configuration.
- CI for lint, type checks, tests, migrations, security checks, and build.
- Secret injection via deployment secret manager; no committed secrets.
- Structured logs, metrics, tracing, alerting, health checks, backups, and recovery notes.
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
- Evaluation hooks match exact contracts.
- End-to-end demo uses synthetic/test data and shows successful and failure/recovery paths.
- Known limitations are disclosed; no unsupported claims about real-world performance.

**Gate:** Owner signs off final release.

---

## 5. Cross-phase engineering rules

### Branch and PR policy
- Branch naming: `phase/<number>-<short-name>`, e.g. `phase/1-backend-foundation`.
- Branch from latest accepted `main`.
- One phase = one PR unless the owner explicitly approves a split.
- PR must include scope, design decisions, files changed, tests run, evidence, risks, and rollback notes.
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

1. Phase number, title, branch, commit SHA, PR URL, owner authorization reference.
2. Executive summary and final status.
3. Scope completed / not completed / deferred.
4. Architecture and implementation decisions.
5. Files/modules changed.
6. Commands run and exact test results (include exit codes).
7. Test coverage and scenarios not tested.
8. Evidence links/artifacts, with secrets and PII redacted.
9. Security/privacy review.
10. Known defects, risks, and limitations.
11. Migration/deployment/rollback notes, if applicable.
12. Acceptance-criteria checklist with evidence for every item.
13. Independent reviewer findings and resolutions.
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
- Run in a reproducible deployment and satisfy the exact competition evaluation contract.

**Operating principle:** reliability first, conversation intelligence second, operator experience third. Move forward only on evidence and explicit phase acceptance.
