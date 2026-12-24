# RelayX — Phase-wise Execution Plan

> **Purpose:** Deliver RelayX in small, verifiable phases. Each phase ends with evidence, a reviewable GitHub pull request, and an explicit go/no-go decision before the next phase starts.
>
> **Status as of 2026-12-24:** Phase 0 is accepted via the offline-only exit. The owner approved ADR-002 and ADR-004 and explicitly deferred provider experiments A/B/C; their provider semantics remain unverified and conservative ADR-002 controls remain mandatory. Phase 1 — Backend foundation was merged to `main` via PR #5 at `fccdc98d0d8a370cee8e87b2483ae19d807e5da1` after the owner reviewed and merged it. Phase 1 code verification passed (36 PostgreSQL/backend tests, fresh migration, idempotence, Alembic head, Ruff and whitespace checks). Phase 2A — read-only TMS client is implemented and CI-verified on `phase/2-tms-read-client`; latest full CI [51571877302](https://github.com/Praneeth0910/RelayX/actions/runs/51571877302) succeeded on tested code head `5a7b0571079ac27492baf9caaa2a900a1a375bc5` (59 passed, 1 warning). The client includes guarded pagination and a 2 MiB streamed response cap. Phase 2A is ready for owner review, not accepted. Phase 2B webhook/polling ingestion remains blocked pending provider trust, stable event identity, secret resolution, PII-safe persistence and distributed rate-limit decisions.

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
- Close schema gaps: durable STARTED attempt state, lease ownership/expiry/fencing, immutable action payload reference, append-only attempt history, and transaction boundaries.
- Reconcile the experiment branch with current `main`: establish the merge base, inspect the complete diff, rerun relevant tests against the current-main-based candidate, scan candidate files and evidence for secrets, obtain independent harness review, and record which files are reused, modified, or discarded.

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

**Gate:** ACCEPTED by owner merge of PR #5 on 2026-12-24; merge commit `fccdc98d0d8a370cee8e87b2483ae19d807e5da1`.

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

**Gate:** Owner accepts Phase 2A after independent review and PR disposition; Phase 2B has separate prerequisite decisions.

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
- Known limitations are disclosed; no unsupported claims about real-world performance, rescue rates, or production savings are made without measured pilot evidence.

**Gate:** Owner signs off final release.

---

## 5. Cross-phase engineering rules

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


### Phase 1 post-merge disposition — 2026-12-24

PR #5 was reviewed and merged by the owner at `fccdc98d0d8a370cee8e87b2483ae19d807e5da1`. The reviewed code head `1347def5af6bea19e46ddd91143c9cf6f1a9d21c` passed the complete workflow (run 51566364537): compile, Ruff, fresh PostgreSQL migration, repeated Alembic upgrade, Alembic head, 36 tests and diff-check. Phase 1 is accepted by owner merge; the backend foundation is not a complete product.

### Phase 2A verification disposition — 2026-12-24

Phase 2A's read-only TMS client passed [CI run 51571877302](https://github.com/Praneeth0910/RelayX/actions/runs/51571877302) on tested code head `5a7b0571079ac27492baf9caaa2a900a1a375bc5`: compile, Ruff lint/format, 59 tests (1 warning, 0 failures/errors in 0.76s), base fetch and diff-check. HTTPS/redirect refusal, Bearer auth, PII DTO omission, retries/Retry-After, pagination, process-local rate limiting, sanitized errors, request-target log suppression and the 2 MiB streamed body cap are covered offline. No live TMS call or write was made. Phase 2A is ready for owner review; Phase 2B remains blocked by webhook/identity/secret/PII/distributed-throttle prerequisites.
