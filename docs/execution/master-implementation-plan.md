# RelayX — Master Implementation Plan

| Field | Value |
|---|---|
| Document ID | RELAYX-MIP-001 |
| Version | 1.0 |
| Status | ACTIVE SOURCE OF TRUTH — accepted and merged via PR #107 |
| Prepared | 2026-12-25 |
| Project owner | Praneeth Gupta |
| Technical coordinator | ORCHER |
| Repository | https://github.com/Praneeth0910/RelayX |
| Baseline at plan creation | `ea758c316df56672850789fd9c98054be3205982` — main after PR #105, including Phase 5 PR #106 |
| Plan acceptance commit | `dcaa135028851c10535ea379f667a1e41fdd11dd` — PR #107 merge commit |
| Target outcome | Reproducible secure end-to-end RelayX build ready for controlled sandbox benchmarking and independent testing |

---

## 1. Purpose and authority

This is the accepted master plan for taking RelayX from the merged Phase 5 implementation to a demonstrably working, benchmark-ready delivery-recovery product. It is the active source of truth for planning and execution. Acceptance of this plan does not mean that RelayX is production-ready or authorize production traffic.

It defines:

- The ordered delivery milestones from the current merged baseline to final acceptance.
- The tasks, ownership, dependencies and evidence required at every milestone.
- The agents and independent review roles required.
- The technical, safety, privacy, reliability, benchmark and deployment gates.
- The owner decisions that must be made before particular capabilities can be enabled.
- The exact meaning of benchmark-ready, controlled-pilot-ready and live-production-approved.

### 1.1 Source-of-truth hierarchy

Now that the owner has accepted and merged this document through PR #107, use this hierarchy:

1. **Owner-approved product decisions and accepted ADRs** are binding. This plan cannot silently override them.
2. **This Master Implementation Plan** governs delivery order, milestone boundaries, owners, dependencies and exit criteria.
3. **docs/execution/current-status.md** records the latest verified branch, commit, CI, implementation and blocker evidence. It must never contradict this plan or claim unverified completion.
4. **docs/execution/engineering-log.md** is the append-only chronology of material decisions, changes, tests and acceptance evidence.
5. **Agent workstream issues** (#27 FORGE, #28 PIXEL, #30 SENTINEL and #32 control tower) carry bounded task assignments and implementation updates. They do not override this plan.
6. **Historical phase plans, reports and old issue snapshots** remain useful evidence of prior work but are not current execution instructions where they conflict with this plan.

If a conflict is found, stop the affected implementation, record the exact conflicting text and source in the control-tower issue, and ask the owner for a decision. Do not resolve a product or safety conflict by assumption.

### 1.2 What this plan authorizes

This document authorizes planning, repository reconciliation, bounded implementation proposals and the preparation of evidence. Implementation work must still be dispatched to the relevant workstream with an exact base SHA and scope. External side effects remain separately gated.

It does **not** authorize:

- Production customer data ingestion, real customer messages or production customer sessions.
- Production TMS writes, webhook registration or uncontrolled shipment mutation.
- General-purpose automatic retry of ambiguous TMS writes.
- Selecting or activating an external LLM provider before independent privacy/DLP acceptance.
- Running the 300-case pack through an unapproved external provider.
- Enabling a scheduler or worker merely because its code exists.
- Deploying to production, opening a public pilot or changing the default-off safety switches.
- WhatsApp Business API, Telegram, provider receipts/callbacks or new channels that are explicitly out of the first vertical slice.

The owner remains the final authority for scope, acceptance, provider selection, credentials, risky experiments, release and merge.

---

## 2. Verified starting point

### 2.1 Accepted repository baseline

- PR #106, “Phase 5 final acceptance: customer proposal projection and evaluation”, merged on 2026-12-25.
- Tested PR head: e411ec124c8c7cbb5c20541e66373f9e59b63498.
- Phase 5 PR #106 merge commit: 2404a060e3dce25479074a6879e5f8a9983d0c3c. PR #105 monitor-hardening merge commit: ea758c316df56672850789fd9c98054be3205982. PR #107 MIP acceptance: dcaa135028851c10535ea379f667a1e41fdd11dd. PR #108 status/whitespace synchronization: abf46ce1cc33267a7544b56d90656db59fa19d75. PR #109 PIXEL readiness-record merge and current main at this refresh: 08921b2e9793f369be23cdb6abcca5960f9ab120.
- Phase 5 PR #106 is closed and merged.
- The tested head passed the complete required aggregate gate before merge:
  - PostgreSQL 16 / full backend P1: 653 passed, zero failures; migrations through 0016, repeat/idempotence and Alembic head passed.
  - P2 unit/TMS/contract/platform suite passed; its PostgreSQL-only tests are covered by P1 rather than treated as P2 passes.
  - Dedicated evaluation API and pilot-pack suite: 16 passed.
  - P0 offline validation passed on Ubuntu and Windows.
  - Frontend lint, typecheck, tests, production build and desktop/tablet/mobile browser journeys passed.
  - Aggregate required PR gate passed.
- A frontend validation run triggered on the merge commit also completed successfully.

These are strong code and CI results. They are not proof of a production deployment, real provider delivery, live Delhivery write semantics, an actual LLM benchmark or a complete real-backend customer/operator journey.

### 2.2 Implemented foundation to preserve

The following are accepted foundations. Extend them; do not recreate them:

- FastAPI backend, PostgreSQL 16, Alembic migrations and transaction-scoped tenant RLS.
- Restricted runtime database role and separate privileged migration service.
- TMS read client and durable NDR ingestion foundations.
- Accepted Phase 3B durable Action/Attempt/Permit/Outbox dispatcher.
- Durable customer session/grant, CSRF, inbound customer message acceptance, request idempotency and Outbox persistence.
- Permanent customer-wide STOP suppression and cancellation/suppression of queued customer outbound work.
- Durable inbound customer-turn claim/completion with lease fencing.
- Pending proposal persistence/projection and explicit customer confirmation before Action creation.
- Proposal-confirmation idempotency and persisted original request ID.
- Render acknowledgement and append-only timeline foundations.
- Pilot-pack audit/evaluation primitives and privacy-minimal report hardening.
- Customer proposal preview UI components and mock API tests.

### 2.3 Known gaps that define the next work

The current merged repository still requires evidence and/or implementation in these areas:

1. The persistent customer web-chat router and its required DB-backed providers are not yet enabled in the normal application runtime. The customer acceptance route is intentionally disabled by default. No unsafe in-memory or default-secret fallback may be introduced.
2. Customer HMAC, STOP HMAC, proposal HMAC, CSRF and payload-encryption material must be composed from a purpose-separated, externally managed key-custody system. A concrete production KMS/secret-manager adapter and workload identity have not been accepted.
3. The actual interpreter provider is not selected or enabled. The app deliberately fails closed when no interpreter is injected. Regex redaction is not a complete upstream NER/DLP layer.
4. The 300 labelled conversation pack has not produced an accepted, reproducible external/local model benchmark. Evaluator code and dataset validation are not model-quality results.
5. The frontend still contains customer and operations mock/fixture adapters. Passing mock-based Playwright tests does not establish live backend integration.
6. Worker functions exist, but bounded one-shot functions are not automatically running worker services or scheduled processes. Compose currently provisions database, migration and API, not the complete operational worker topology.
7. The TMS write adapter and durable dispatcher exist, but provider-specific post-commit response-loss recovery has not been proven by the narrowly authorized sandbox experiment. Keep ambiguous replay disabled until Experiment A is completed and accepted.
8. The operator token verification primitives do not by themselves establish a complete trusted operator sign-in/token issuance path for the pilot.
9. Production deployment, workload identity, monitoring/alerting, worker heartbeats, backups, restore drills, runbooks and release controls remain incomplete.
10. Branch protection and required status-check settings must be verified in GitHub Settings by the owner. The connected GitHub integration could not read the legacy branch-protection endpoint (403); the repository rulesets query returned an empty list. Treat protection as **UNVERIFIED**, not as configured.

### 2.4 Existing planning items requiring reconciliation

- PR #105 monitor hardening is MERGED at ea758c316df56672850789fd9c98054be3205982; PR #106 Phase 5 is MERGED at 2404a060e3dce25479074a6879e5f8a9983d0c3c; PR #107 MIP is MERGED at dcaa135028851c10535ea379f667a1e41fdd11dd; PR #108 status/whitespace synchronization is MERGED at abf46ce1cc33267a7544b56d90656db59fa19d75. The latest documentation PR exact-head aggregate gate passed; its frontend/platform jobs were correctly skipped by path selection.
- Issue #96 retains the owner-approved first vertical-slice requirements and narrow controlled sandbox Experiment A authorization. Its original branch/base instructions predate PR #106 and are historical only. The issue must carry a current-status overlay linking this MIP and current main; do not reuse its stale branch/base or broaden its Experiment A authorization.
- docs/execution/current-status.md, docs/execution/phase-wise-execution-plan.md, README.md, AGENTS.md, docs/execution/benchmarks.md and portions of phase5-acceptance-closure.md contain older snapshots or descriptions. Historical entries must be retained as history where useful, but current entrypoints must point to this plan and the new baseline.
- ADR-008 remains PROPOSED. No cloud, KMS, key lifecycle, AWB encryption or shipment-bootstrap provider choice may be inferred from it.
- docs/execution/p7-sentinel-deployment-observability-design.md remains a design proposal, not authorization to build or activate the proposed services. Candidate cadence values in that document are not approved schedules.

---

## 3. Target product and release boundaries

### 3.1 First complete vertical slice

The first goal is one complete, observable and repeatable reattempt flow. Do not broaden the product while this path remains unproven.

Target logical flow:

1. NDR evaluation/start
2. customer web-chat session exchange
3. inbound customer message
4. intent extraction and deterministic policy
5. one pending REATTEMPT proposal
6. customer explicitly confirms
7. durable Action and Outbox creation
8. accepted Phase 3B dispatcher
9. controlled TMS reattempt write
10. authoritative shipment GET/reconciliation
11. append-only timeline and accurate customer/operator status.

Use reattempt as the first action. Extend to address update, prepaid conversion, RTO or other action types only after the reattempt slice is accepted and separately scoped. No competing dispatcher or direct TMS write path is allowed.

### 3.2 Three different readiness states

These states must never be collapsed into one “production ready” label.

**A. Benchmark-ready**

RelayX can be tested repeatedly against the accepted synthetic/sample test pack and controlled non-production TMS environment. It has a real backend path, real frontend/API integration, a verified narrow TMS reliability result, a privacy-approved evaluation path, reproducible scorecards, security tests, performance measurements and operational telemetry. No production customers are required.

**B. Controlled-pilot-ready**

All benchmark-ready gates pass; deployment, access control, tenant provisioning, support, incident response, data-processing/retention, rollback and business-owner controls are accepted. A limited pilot cohort and volume cap are explicitly approved by the owner. Pilot data handling and legal/privacy requirements are resolved.

**C. Live-production-approved**

A separate release decision is recorded after the controlled pilot. The owner accepts real customer onboarding, production TMS write controls, model/provider version, operational staffing, service objectives, risk ownership and rollback/kill-switch tests. This plan does not pre-authorize this state.

### 3.3 First-slice product rules that remain binding

- RelayX's own WhatsApp-style **web chat** is the first customer channel. Do not represent it as WhatsApp Business API integration.
- One-time customer link exchange is explicit; a normal GET must not consume a grant. Link expiry is 24 hours by default and has a hard maximum of 72 hours.
- Customer session expiry: 30-minute idle limit and immutable 8-hour absolute maximum.
- Browser CSRF protection remains mandatory. No customer secrets or bearer tokens are stored in browser local storage.
- The pilot instruction field is an operational assumption, not customer consent. Do not create an OPTED_IN record from pilot_client_instruction.
- STOP is permanent for that customer across all shipments in the pilot. There is no re-opt-in route. Human takeover does not clear suppression or grant consent.
- STOP must suppress/cancel queued and future customer outbound messages; an already in-flight provider send cannot be claimed recalled. Record the observed result and suppress later work.
- A no-reply case receives at most one reminder, then moves to the human desk. STOP overrides any reminder.
- A customer proposal is not an Action. No Action/Outbox for a proposed shipment change exists until explicit authenticated confirmation and final policy/ownership/STOP revalidation.
- LLM output is never an authorization to call TMS. Deterministic policy and the accepted dispatcher remain the only write path.
- Phone numbers, AWBs, names and exact addresses must never be sent to a third-party LLM or its logs. Address-bearing customer replies are captured and parsed locally. Fail closed when redaction confidence is insufficient.
- TMS is authoritative for shipment state. RelayX must never display an unverified action as a completed recovery or delivery.
- Customer-facing “success” is permitted only after authoritative accepted TMS evidence and a persisted result. A successful HTTP response alone is not proof of final delivery.
- No external provider callbacks, delivery receipts, WhatsApp Business API or Telegram are in scope for the first slice.

### 3.4 Pilot metric definitions to preserve

Use the owner-approved definitions in issue #96:

- **Contacted:** first customer message actually delivered/rendered in the web chat, not merely queued. Target: within 30 minutes of the failed attempt.
- **Recovery secured:** reattempt/address/prepaid change accepted by TMS. For the first slice, measure reattempt only.
- **Resolved:** final outcome confirmed in TMS. Median target under 2 hours.
- **Rescued:** delivery confirmed. Until then the outcome is “Not yet known”; do not infer rescue from a reattempt acceptance.
- **Business targets:** reattempt success above 70%; RTO below 24%. These are pilot targets to validate, not achieved metrics.
- Retain cost per rescued shipment and make the owner-approved ₹10 explanation threshold visible. Cost-avoided estimates remain deferred.

Pilot retention defaults from issue #96 are messages 90 days, audit 1 year, idempotency 24 hours and STOP records retained as long as needed to honour suppression. These defaults apply to synthetic/pilot planning only; they do not authorize loading real customer data. The owner must approve production retention and deletion requirements separately.

---

## 4. Agent model and responsibilities

### 4.1 Existing agents

| Agent | Primary responsibility | Exclusive implementation ownership | Required role in this plan |
|---|---|---|---|
| ORCHER | Chief architect, technical lead, integration coordinator and reviewer | Canonical planning/status/engineering documentation, cross-agent integration and review coordination | Maintain this plan, authorize bounded task dispatches, freeze interfaces, inspect exact diffs and CI, maintain risk/decision registers, coordinate independent review and present owner acceptance packets. Does not claim direct private communication with agents; use GitHub issues/PRs. |
| FORGE | Backend application behaviour, conversation runtime, AI and TMS integration | backend/app/api, domain, services, workers, integrations, main.py, schemas.py; backend unit/contract/safety tests | Own the working conversation/policy/action path, provider adapter, customer/operator API contracts, backend worker functions, TMS adapter/reconciliation and application tests. |
| SENTINEL | Database, tenant isolation, platform security, CI/CD, deployment and evaluation infrastructure | backend/app/db, core, evaluation; platform and DB integration tests; migrations/RLS; backend packaging; Docker/Compose; infra; workflows; Makefile; .env.example | Own KMS/key resolver boundaries, customer runtime DB composition interfaces, tenant-safe persistence, worker deployment topology, observability, secrets/configuration, branch/CI governance and PostgreSQL/security evidence. |
| PIXEL | Customer and operations frontend/product experience | frontend/** | Own live customer web-chat integration, operator queue/detail/timeline/ownership UI, UX truthfulness, API client integration and browser tests. Never fabricate backend success. |

All shared-file changes require one named owner and prior coordination. Preserve existing exclusive path ownership from docs/execution/agent-coordination.md. A specialist must not edit another specialist's paths for convenience.

### 4.2 Additional independent roles required before final acceptance

These roles are **not assumed to be currently active**. ORCHER must ask the owner to assign them or obtain an equivalent independent reviewer.

| Role | Suggested name | Responsibilities | Independence requirement |
|---|---|---|---|
| QA / red-team challenger | QA-REDTEAM | Independent acceptance matrix, adversarial customer-language tests, replay/idempotency abuse, tenant-isolation challenge, STOP races, regression triage and evidence audit | Must not be the sole author of the feature being accepted. Can be a specialist agent or human tester. |
| SRE / deployment reviewer | SRE-REVIEW | Deployment topology, workload identity, secret access, resource limits, alerts, backups, restore, failover, rollout and rollback review | May be a separate agent or an independent SENTINEL reviewer; must review the actual deployment candidate. |
| Privacy / security assessor | PRIVACY-REVIEW | Data-flow review, LLM/DLP assessment, prompt/log retention, dataset handling, PII canaries, incident/deletion requirements | Human or qualified independent reviewer must sign the privacy decision; an agent-generated checklist is not legal/privacy approval. |
| Benchmark evaluator | ML-EVAL | Reproducible provider/model comparison, frozen test set, metric computation, language-quality scoring and scorecard verification | FORGE can implement the harness; independent review must verify the evaluation split, calculations and conclusions. |

Do not create fake activity or claim that these additional roles are assigned until the owner has actually assigned them.

### 4.3 Owner responsibilities

The owner must:
- Select/approve deployment and secret custody options.
- Approve all external provider, sandbox credential, data-processing and deployment decisions.
- Approve benchmark thresholds before the benchmark is run.
- Review and accept milestone evidence and consolidated PRs.
- Configure and verify repository protection.
- Approve any pilot cohort, customer communication or live TMS activation.
- Retain merge and production release authority.

---

## 5. Execution protocol

### 5.1 One milestone, one shared deliverable

- Use one active milestone branch per consolidated deliverable, based on the latest accepted main.
- Do not reuse an old divergent branch or an unmerged branch as a dependency.
- For a cross-agent milestone, use one shared branch only when the owner and ORCHER explicitly authorize it and all agents agree to preserve exclusive paths.
- Where the work can be reviewed independently without overlapping files, use separate bounded branches/PRs in the order specified by this plan. Do not create multiple competing changes to the same files.
- No direct pushes to main, no force pushes, no agent self-merges and no merging by ORCHER on behalf of the owner.
- Do not open a consolidated implementation PR until the complete milestone acceptance evidence exists.
- Every PR must be based on current main, have zero commits behind main at review-ready time, and pass all required exact-head checks.

### 5.2 Required evidence on every milestone

Every workstream update must state:

1. Owner and supporting reviewers.
2. Issue, branch, base SHA and exact tested SHA.
3. Files changed and any ownership coordination.
4. Acceptance criteria completed and not completed.
5. Exact commands, workflow run IDs, job links and conclusions.
6. Test counts: passed, failed, skipped, deselected, xfailed and platform-limited.
7. Whether PostgreSQL tests ran against PostgreSQL 16; list all skips explicitly.
8. Security/privacy checks and the canaries used.
9. External effects, if any; use “none” unless evidence proves otherwise.
10. Remaining blockers, risks, decisions and rollback notes.

A local pass, mock, design proposal, scaffold, successful build or merged PR does not prove an untested provider/runtime behavior.

### 5.3 Status vocabulary

- **NOT STARTED:** no bounded implementation assignment has begun.
- **IN PROGRESS:** implementation is underway on an authorized branch.
- **BLOCKED:** a dependency, missing decision, missing credential or failed safety gate prevents progress.
- **READY FOR REVIEW:** acceptance evidence is complete on the exact PR head; independent review is recorded; required CI is green.
- **ACCEPTED:** project owner reviewed and accepted the milestone.
- **DEFERRED:** scope is explicitly postponed by owner decision.
- **REJECTED:** material acceptance failure; return to implementation.
- **NOT APPLICABLE:** explicitly out of scope for the approved release, with rationale.

A green aggregate CI result does not mark the product milestone ACCEPTED unless its non-CI gates also pass.

---

## 6. Master roadmap and dependencies

| ID | Milestone | Lead | Supporting | Depends on | Exit outcome |
|---|---|---|---|---|---|
| M0 | Reconcile source of truth, governance and release baseline | ORCHER | Owner, SENTINEL | Phase 5 merged | Accepted plan, current docs, protected PR workflow, reconciled PR #105 and issue #96 |
| M1 | Security, secrets, identity and runtime composition | SENTINEL | FORGE, owner, PRIVACY-REVIEW | M0 | Fail-closed non-production customer/operator runtime with purpose-separated keys and approved deployment choices |
| M2 | Bounded workers, scheduler and operational runtime | SENTINEL | FORGE, SRE-REVIEW | M1 architecture decisions | Independently deployable API and least-privileged workers with heartbeat, recovery and safe kill switches |
| M3 | Deterministic backend reattempt vertical slice | FORGE | SENTINEL, QA-REDTEAM | M1; M2 worker interfaces where needed | Real PostgreSQL-backed customer flow, proposal confirmation, durable Action/Outbox and fake-executor end-to-end evidence |
| M4 | Controlled TMS sandbox Experiment A | FORGE | SENTINEL, ORCHER, QA-REDTEAM, owner | M1, M3, sandbox prerequisites | One documented provider deduplication/lost-response result; no general retry activation until accepted |
| M5 | Privacy-approved LLM provider and 300-case benchmark | FORGE | SENTINEL, ML-EVAL, PRIVACY-REVIEW, owner | Independent DLP acceptance; dataset provenance/benchmark protocol approved | Reproducible provider comparison and accepted quality/safety scorecard or explicit BLOCKED decision |
| M6 | Live frontend/backend integration | PIXEL | FORGE, SENTINEL, QA-REDTEAM | Stable API/session contracts from M1/M3 | Customer and operator UI use real APIs; mock mode is explicit and cannot masquerade as live |
| M7 | Full security, safety, reliability and performance testing | QA-REDTEAM | FORGE, SENTINEL, PIXEL, PRIVACY-REVIEW | M3, M4, M5, M6 | Passed automated safety/security/failure/load matrix with pre-registered thresholds |
| M8 | Staging deployment and operational readiness | SENTINEL | FORGE, SRE-REVIEW, owner | M2, M7 | Reproducible staging deploy, restore/rollback drills, dashboards, alerts and runbooks |
| M9 | Benchmark-ready release candidate and signoff | ORCHER | All agents, QA-REDTEAM, owner | M0–M8 | Frozen release candidate, evidence pack, reproducible benchmark report and owner acceptance |
| M10 | Controlled pilot, then live-production decision | Owner | All agents, SRE-REVIEW, PRIVACY-REVIEW | M9 and separate pilot authorization | Capped pilot evidence, or an explicit HOLD; production activation remains a separate later decision |

Parallel work is allowed only where dependencies are satisfied. In particular, PIXEL may design against a frozen API contract while FORGE builds it, and FORGE may benchmark offline candidates while SENTINEL establishes the approved privacy boundary. Neither may silently integrate against guessed or unmounted endpoints.

---

## 7. Milestone execution details

## M0 — Reconcile source of truth, governance and release baseline

- **Lead:** ORCHER
- **Owner involvement:** Required
- **Purpose:** Make the merged repository and its planning system internally consistent before feature work resumes.

### Steps

1. Record the historical Phase 5 baseline (PR #106 merge 2404a060e3dce25479074a6879e5f8a9983d0c3c), PR #105 monitor merge (ea758c316df56672850789fd9c98054be3205982), PR #107 MIP acceptance (dcaa135028851c10535ea379f667a1e41fdd11dd), PR #108 status sync (abf46ce1cc33267a7544b56d90656db59fa19d75), and current main as verified before each new assignment.
2. Replace stale “current phase” claims in README and execution entrypoints with the actual Phase 5 merged state and the new master plan.
3. Update docs/execution/current-status.md with current main SHA, merged PRs #105–#109, exact tested heads and required-gate results, current open PRs, current blockers, branch-protection state and refresh timestamp.
4. Mark obsolete checkpoints in docs/execution/phase-wise-execution-plan.md and phase5-acceptance-closure.md as historical/superseded. Do not delete useful evidence.
5. Refresh docs/execution/benchmarks.md. Separate correctness-test counts from product performance, sandbox behavior, model metrics and business results. Keep any unmeasured metric explicitly NOT MEASURED.
6. Update AGENTS.md and README so all agents are required to read this master plan before taking a new implementation task.
7. Append the PR #106 merge and this plan's acceptance to docs/execution/engineering-log.md.
8. Reconcile issue #96 with the current main SHA and link this plan. Preserve its explicit reattempt-only first slice, STOP-01..10 matrix, privacy restrictions and narrow Experiment A authorization.
9. Record PRs #105–#109 as merged. Confirm the merged monitor workflow is present on main and reports exact-head blockers without dispatching or merging agents. Do not treat monitor hardening as product-runtime acceptance.
10. Ask the owner to verify main branch protection in GitHub Settings: require PRs, at least one owner-approved review, the aggregate required-pr-gate, dismissal/staleness behavior for approvals, no force push and no unauthorized direct push. Record screenshots/URLs or settings evidence without exposing secrets.
11. Refresh open branch/PR inventory and identify abandoned/stale branches. Do not delete branches without owner instruction.
12. Create the M1–M10 workstream assignments with exact base SHA, named lead, changed-path boundaries, acceptance checklist and dependency links.

### Deliverables

- This master plan merged into main.
- Updated README, AGENTS, current-status, phase-wise plan banner and engineering log.
- PRs #105–#109 and current-main baseline recorded; PIXEL readiness record and post-merge monitor present.
- Reconciled issue #96 and current agent issue index.
- Main branch-protection verification record.

### Exit criteria

- No current entrypoint describes Phase 5 as unmerged or Phase 3B as the current phase.
- All historical snapshots are clearly labelled historical.
- PRs #105–#111 and current main are accurately recorded.
- Main branch protection is configured by the owner and verified to require PR review, the aggregate required gate and restricted direct/force pushes.
- Every active agent can identify the same baseline, next milestone and source-of-truth document.

---

## M1 — Security, secrets, identity and runtime composition

- **Lead:** SENTINEL
- **Application counterpart:** FORGE
- **Review:** PRIVACY-REVIEW and owner
- **Purpose:** Make non-production customer/operator runtime composition safe and repeatable before enabling real API journeys.

### M1.1 — Local/dev customer runtime composition — ACCEPTED (2026-12-25)

**Disposition:** ORCHER accepts the bounded M1.1 local/dev implementation after owner merge of PRs [#126](https://github.com/Praneeth0910/RelayX/pull/126) (documentation status synchronization) and [#125](https://github.com/Praneeth0910/RelayX/pull/125) (SENTINEL's canonical AES key-alias correction). PR #125 merged at `7a3b82a6ab55b4a1cd7994b23853ae1849d6fe1f`; this is the current `main` tip. The final tested PR head was `b161edcb3b53fb1a18227b9b5f7686ec46158926`.

**Accepted local/dev boundary:** purpose-specific customer key materials are checked across decoded AES bytes and canonical unpadded Base64url representations; key collisions fail closed; the configured provider graph retains tenant-bound AES-GCM AAD, v1-only local key semantics, sanitized validation errors, default-off customer acceptance and the explicit Compose/API environment boundary. The original PR #121 runtime composition and the PR #125 correction are reviewed together as the accepted M1.1 slice.

**Final exact-head evidence on PR #125 head `b161edc...`:**
- P0 offline/docs Ubuntu + Windows: PASS — run [51822840130](https://github.com/Praneeth0910/RelayX/actions/runs/51822840130), 20 tests on each OS.
- P1 PostgreSQL/backend: PASS — run [51822840077](https://github.com/Praneeth0910/RelayX/actions/runs/51822840077), 682 passed, 2 warnings.
- P2 TMS/unit/contract: PASS — run [51822840028](https://github.com/Praneeth0910/RelayX/actions/runs/51822840028), 514 passed, 10 PostgreSQL-only platform skips in that isolated lane, 1 warning; separate evaluation regressions 16 passed.
- Aggregate `required-pr-gate`: PASS — run [51822840117](https://github.com/Praneeth0910/RelayX/actions/runs/51822840117).
- Supplemental standalone frontend validation: PASS — run [51822840113](https://github.com/Praneeth0910/RelayX/actions/runs/51822840113).
- The exact logs confirm AES→HMAC, HMAC→AES and direct provider-graph alias rejection. P2's PostgreSQL-only skips are covered by the dedicated service-backed P1 lane.

**Review note:** the design artifact was published after implementation work had begun, contrary to the required sequencing. This deviation was disclosed in the SENTINEL readiness record and issue #30; ORCHER acknowledges it as a process deviation for this bounded increment, not as a waiver of design-before-implementation review on future work.

**Not accepted by M1.1:** production/cloud KMS or secret-manager integration, workload identity, key rotation/recovery/revocation, production credentials, trusted operator token issuance/handoff, isolated per-worker DB identities, worker scheduling, staging/production deployment, customer/provider activation, or live TMS writes. These remain separate M1/M2/M8 and owner/reviewer gates. The broader M1 milestone is therefore **PARTIAL / NOT ACCEPTED**; this acceptance is only for M1.1 local/dev composition.


### Owner decisions required before implementation

1. Select deployment target and workload identity model.
2. Select a secret manager/KMS and ownership model for key creation, rotation, recovery, revocation and audit.
3. Approve secret reference naming/version convention.
4. Confirm which trusted operator token issuer is used for the initial pilot. Preserve issue #96's explicit decision not to build a new OIDC or BFF layer for the first slice unless the owner changes that decision.
5. Approve permitted non-production origins, cookie domain/secure settings and customer link delivery mechanism.
6. Approve the synthetic-only environment/data handling rules. Real customer onboarding remains a separate decision.

### Required purpose-separated secret classes

Never reuse a key across cryptographic purposes:

- TMS API credential.
- AWB authenticated-encryption DEK or envelope key reference.
- AWB lookup HMAC.
- NDR fingerprint HMAC keyring.
- Customer-message idempotency HMAC.
- Customer STOP idempotency HMAC.
- Customer proposal-confirmation HMAC.
- Customer payload encryption key.
- Customer session/CSRF key.
- Operator idempotency HMAC secret.
- Future webhook signing key, only if a later owner-approved webhook integration exists.

### Steps

1. Extend ADR-008 into an owner-accepted decision. Do not silently choose AWS/GCP/Azure/Vault or a specific KMS.
2. Design concrete purpose-bound resolver interfaces with opaque key ID, version, purpose, status and validity metadata.
3. Implement the selected secret-manager adapter using least-privilege workload identity. Do not read raw production key bytes from a checked-in file or shared environment fallback.
4. Implement authenticated AWB protection and tenant-bound associated data. Preserve ciphertext format/version/key references and reject tampering or wrong-tenant use.
5. Design AWB lookup-HMAC rotation before changing the lookup key. Support dual-read/reindex or another owner-accepted migration with coverage verification and rollback. Never rotate a lookup key and strand existing shipments.
6. Validate fingerprint HMAC rotation independently from AWB lookup rotation.
7. Build one application-lifespan-owned runtime composition for the persistent customer chat providers. Engine ownership, failed startup cleanup and one-time disposal must be explicit.
8. Keep the persistent customer router disabled by default. Enable it only through an explicit non-production acceptance configuration after every provider, key reference, allowed origin, cookie and DB dependency is present.
9. Missing, revoked, expired, malformed or cross-tenant key references must fail closed before database mutation or external request.
10. Ensure customer API, dispatcher, poller, recovery process and migration job receive only their required identities and credentials.
11. Verify operator permission enforcement on every operator route and tenant RLS session setup. A token verifier alone is not an operator login or token issuance mechanism.
12. Add startup diagnostics that report missing configuration by safe setting name, never secret values.
13. Add secret rotation, revocation, recovery and emergency disable runbooks.
14. Run security canary tests across logs, traces, exceptions, database rows, Outbox records, artifacts and frontend bundles.

### Acceptance tests

- Cross-tenant keys and ciphertext are rejected.
- Encryption round trip works; nonce reuse is prevented; tampering and wrong-tenant AAD are rejected.
- Missing/revoked/expired keys produce no outbound TMS request and no customer Action.
- Secret values never appear in repr, logs, traces, exception messages, OpenAPI or frontend build artifacts.
- Rotation tests prove old-key replay/readability during the approved overlap and removal only after verified migration.
- Runtime remains disabled by default and fails closed if one required dependency is absent.
- PostgreSQL 16 migration/RLS/least-privilege tests pass with zero DB skips in P1.

### Exit criteria

SENTINEL publishes stable import paths/signatures and an accepted runtime configuration contract. FORGE confirms integration against those signatures. Owner accepts deployment and key-custody decisions. No live customer data or external provider activation is implied.

---

## M2 — Bounded workers, scheduler and operational runtime

- **Lead:** SENTINEL
- **Application worker functions:** FORGE
- **Review:** SRE-REVIEW
- **Purpose:** Turn one-shot worker functions into bounded, deployable and observable runtime processes without broad credentials or implicit side effects.

### Target execution lanes

1. **API:** request handling only; no hidden scheduler loops.
2. **Recovery lane:** database-only lease recovery and stale-work escalation.
3. **NDR poller:** read-only TMS credential plus tenant-scoped ingestion access.
4. **Customer-turn worker:** DB access plus approved interpreter access; no TMS write credential.
5. **Customer-message publisher:** only the approved customer-channel delivery credential and DB access.
6. **Action dispatcher:** the only TMS write lane; separately gated and disabled by default.
7. **Reconciliation worker:** read-only TMS shipment GET plus DB evidence access.
8. **Reminder/maintenance scheduler:** bounded tasks with STOP, human ownership and due-time checks.
9. **Migration job:** privileged migration credentials only; never available to API or runtime worker identities.

### Steps

1. FORGE publishes a worker invocation contract for every task: input bound, one-item/one-batch limit, idempotency behavior, session lifetime, network boundary, emitted result and exit codes.
2. SENTINEL designs deployment topology from the accepted P7 concepts. Choose the actual scheduler/container platform only after the owner selects the deployment target.
3. Keep the recovery, poller and dispatcher lanes separate; do not create one worker with every credential.
4. Preserve transaction rules: claim and commit before external network call; never hold a DB transaction/row lock while calling TMS, LLM or chat provider.
5. Every claimed job has lease expiry and monotonically increasing fencing token. A stale worker must not overwrite a newer result.
6. Recovery scans are bounded and database-only. They do not resend an ambiguous TMS write.
7. Poller reads are paginated, checkpointed, overlap-safe and idempotent. A partial page failure must not be reported as a completed sweep.
8. Dispatcher processes a bounded number of durable actions per invocation. It uses the accepted Action/Outbox path only.
9. The default global TMS write flag remains off and dry-run remains on. The worker must refuse to start a write-capable mode without explicit owner-approved environment configuration.
10. Reconciliation reads authoritative shipment state and preserves UNKNOWN_OUTCOME/HUMAN_REVIEW if evidence is not definitive.
11. Reminder processing enforces at most one reminder and checks permanent STOP and human takeover immediately before send claim.
12. Add bounded retries only for explicitly safe read/transport operations. Do not add new-key retries or blind retries to writes.
13. Add process shutdown handling, job timeout, retry classification, poison-work visibility, worker heartbeat and run identifiers.
14. Add single-instance/leader or database lease protections for scheduled singleton work.
15. Add queue-depth, oldest-job age, last-success timestamp, last-failure timestamp, lease reclaim count and worker-lag metrics.
16. Decide whether a distributed rate limiter/cache is needed. PostgreSQL-backed control may be sufficient for a single small pilot; add Redis only for a justified multi-replica/shared-throttle requirement.
17. Do not hard-code cadence proposals from the P7 design. Define expected pilot volume, API rate limits, retry budget and schedule with the owner before configuring a recurring scheduler.

### Acceptance tests

- Duplicate worker invocations do not duplicate logical customer messages or Actions.
- Worker crash before and after network I/O has deterministic recovery behavior.
- Lease expiry reclaims work; stale fencing token cannot update projection.
- A network call never occurs while a DB transaction or customer row lock is held.
- STOP wins over later send claims; already in-flight outcome is observed without claiming recall.
- Dispatcher is the sole TMS write path.
- Recovery cannot dispatch; poller cannot write; API cannot access migration credentials.
- Worker liveness, readiness and scheduler freshness are independently observable.
- Compose/local stack starts deterministically and cleanly stops/restarts.

### Exit criteria

Every required worker runs as a separately controlled process or scheduled task with documented credentials, bounded work, health/heartbeat, safe restart and kill switch. No recurring writes are enabled by this milestone.

---

## M3 — Deterministic backend reattempt vertical slice

- **Lead:** FORGE
- **DB/persistence counterpart:** SENTINEL
- **Review:** QA-REDTEAM
- **Purpose:** Prove the full backend path with PostgreSQL and a fake TMS executor before using sandbox writes or an external LLM.

### Steps

1. Re-read the accepted domain state machine, ADR-002 durable Action execution, ADR-004 canonical conversation states and ADR-009 customer suppression/idempotency.
2. Define and publish stable versioned API contracts for customer grant exchange, session read, conversation read, inbound message submit, render acknowledgement, proposal confirmation and operator conversation/timeline reads.
3. Include exact authentication, cookie, CSRF, request-id, idempotency, pagination, status, error and replay semantics in OpenAPI and contract tests.
4. Compose the persistent customer route only in explicitly enabled non-production acceptance mode, using SENTINEL's accepted providers.
5. Implement/read the customer session from the signed one-time grant. A plain GET cannot consume the grant.
6. Accept inbound customer messages atomically with message, idempotency reservation and Outbox event.
7. Process the message using the durable customer-turn claim with lease/fencing. Do not process the same turn twice.
8. Apply deterministic STOP and policy checks before any interpreter call. STOP is not an LLM decision.
9. Build a deterministic no-LLM first path using validated reason code, allowed action, required fields and safe clarification. This provides a reproducible backend control case.
10. For reattempt, require a valid IST date/slot, non-Sunday restriction, and the accepted business policy. Never infer a promised delivery date.
11. Persist a Pending Proposal, not an Action, when the customer has not explicitly confirmed.
12. Deliver the pending proposal through the customer channel. Record QUEUED, AVAILABLE and DISPLAYED as distinct lifecycle states.
13. Set Contacted only after a persisted authenticated render acknowledgement demonstrates the message was displayed.
14. Require explicit session-bound CSRF-protected customer confirmation, idempotency and current policy/STOP/human-ownership revalidation.
15. Persist immutable Action, canonical payload/hash, stable idempotency identity, Attempt and Outbox in the accepted transaction boundary.
16. Submit the Action only through the accepted Phase 3B dispatcher. Use a fake executor for the first complete tests.
17. Persist dispatcher result and timeline events. Do not send a customer success message from a proposal state or a queued state.
18. Reconcile the fake TMS shipment snapshot to an authoritative final state before closing the conversation as resolved.
19. Add a truthful operator read/takeover/release path using the existing operator auth contract. Human ownership blocks automated work; release is explicit and auditable. It never clears STOP.
20. Confirm the initial slice supports only reattempt. Other action types remain blocked until separately accepted.

### Mandatory backend cases

- Eval endpoints remain disabled by default and are available only in an explicitly approved non-production configuration.
- Customer grant/session exchange, CSRF, cookie expiry, one-time use and replay.
- Session idle/absolute expiry and cross-tenant identity rejection.
- Message acceptance atomicity, idempotency replay and changed-payload conflict.
- Turn claim, lease reclaim, stale fence rejection and exactly-once completion projection.
- Pending proposal projection scoped to tenant/customer/conversation, PENDING and unexpired; GET has no DML.
- Explicit confirmation persists exactly one Action/Outbox.
- Confirmation replay returns original request ID and original result; changed key/payload conflicts.
- Render ACK is bound to session, CSRF, message and operation; replay remains safe across HMAC rotation.
- No message/outbound Action after permanent STOP; STOP race coverage below.
- Operator takeover pauses automation and reminders; release is recorded; no silent ownership expiry.
- All externally visible success fields reflect authoritative state, never inferred intent.

### Mandatory STOP-01 through STOP-10 matrix

All must run through actual customer-chat services and PostgreSQL-backed persistence where relevant.

| Test | Scenario | Required result |
|---|---|---|
| STOP-01 | English, Hindi, Hinglish and Tamil opt-out phrases | Deterministic vocabulary recognizes opt-out; LLM cannot override it. |
| STOP-02 | Customer STOPs shipment A then has shipment B | Customer-wide suppression blocks all shipments for that tenant/customer identity. |
| STOP-03 | STOP races with queued outbound message | CustomerReference lock/order creates one linearization point; STOP-first prevents later send claim. |
| STOP-04 | STOP commits while send already in flight | Do not claim recall; record actual outcome, suppress later sends and never blindly retry an ambiguous send. |
| STOP-05 | Durable TMS opt-out path | One logical opt-out Action through accepted Action/Outbox/dispatcher; no direct write bypass. |
| STOP-06 | Duplicate STOP / repeated STOP request | Idempotent suppression; no duplicate logical opt-out Action. |
| STOP-07 | Reminder/outbound message already queued | It is cancelled/suppressed before a later send claim. |
| STOP-08 | Human takeover combined with STOP | Takeover never grants consent or clears permanent suppression. |
| STOP-09 | Customer writes again after STOP | No automated outbound acknowledgement, reminder or service message is sent. |
| STOP-10 | Cross-tenant/customer identity collision | No cross-tenant suppression or information exposure. |

### Exit criteria

The fake-executor end-to-end journey passes on PostgreSQL 16, all STOP cases pass, no live TMS request is needed, and every event from inbound message through authoritative fake shipment result is represented by an append-only PII-minimal timeline.

---

## M4 — Controlled TMS sandbox Experiment A

- **Lead:** FORGE
- **Platform and DB support:** SENTINEL
- **Coordinator:** ORCHER
- **Review:** QA-REDTEAM and owner
- **Purpose:** Validate the provider-specific deduplication and lost-response rule using the exact narrow owner authorization already recorded in issue #96.

### Authorization boundary

The owner has authorized a single controlled non-production sandbox deduplication experiment solely to validate post-commit response loss, same-key/same-payload replay and authoritative shipment GET. This is not blanket authorization for TMS experiments B/C or production retry behavior.

Use one fresh synthetic NDR/shipment. No real AWBs, production endpoints, production customers, RTO, address mutation, prepaid conversion or opt-out mutation. Do not place API credentials in GitHub, chat, logs, traces, evidence or committed files. Keep them only in the local secret store/environment used by the authorized tester.

### Preconditions

- M1 secret handling and sandbox credential source are accepted.
- M3 fake-executor vertical slice is green.
- Current experiment harness has been reviewed against current main; old divergent branch files are not copied wholesale.
- Sandbox supports the required operation and authoritative GET fields.
- A post-commit response-drop fault can be injected and proven without changing the provider's business effect.
- Exact retry budget and timing are documented and approved before the call.
- If credentials, provider semantics or an authoritative GET field are unavailable, status is BLOCKED or INCONCLUSIVE. Do not simulate a pass.

### Steps

1. Inspect the existing experiment/tms-sandbox-validation branch and fault-proxy. Record base, merge-base, file-by-file reuse/modify/discard and test result against current main.
2. Use only the documented sandbox origin and local credential reference.
3. Create one fresh synthetic shipment/NDR and record masked identifiers.
4. Create one immutable RelayX Action with canonical payload and one stable idempotency key before network I/O.
5. Persist each attempt before the provider request. The DB transaction must be closed during network I/O.
6. Execute one reattempt request through the accepted dispatcher and TMS adapter.
7. Inject a post-commit loss of the successful upstream response.
8. Classify the first response as ambiguous. Do not mark ACCEPTED on timeout or transport loss.
9. Replay only within the pre-approved small budget, using the identical idempotency key and byte-for-byte/canonically identical payload. Never mint a new key or second logical Action.
10. Honour Retry-After and shared TMS request-rate limits.
11. GET the shipment through the read-only TMS client.
12. Compare authoritative shipment fields with the immutable intended outcome.
13. Mark accepted only if authoritative GET evidence proves the intended reattempt and the one logical business effect.
14. If still ambiguous or budget exhausted, stop and escalate to HUMAN_REVIEW. Do not continue retries.
15. Store redacted evidence: source SHA, attempt IDs, Action ID, key digest, payload hash, fault proof ID, timestamps, authoritative GET outcome and timeline event IDs.
16. Have QA-REDTEAM independently inspect the evidence and ensure no raw AWB/token/customer data is present.
17. ORCHER submits PASS / FAIL / INCONCLUSIVE and residual risk to the owner. Automatic retry policy remains disabled until the owner accepts.

### Exit criteria

- Exactly one logical TMS business effect is demonstrated.
- Replays are bounded and same-key/same-payload only.
- Authoritative shipment GET confirms the accepted outcome.
- Action, Attempt, reconciliation and timeline evidence agree.
- The result is reproducible and independently reviewed.
- No secret or real customer/shipment data appears in evidence.
- Owner explicitly accepts the experiment before any general retry behavior is changed.

---

## M5 — Privacy-approved LLM provider and 300-case benchmark

- **Application lead:** FORGE
- **Evaluation infrastructure:** SENTINEL
- **Independent evaluation:** ML-EVAL
- **Privacy signoff:** PRIVACY-REVIEW and owner
- **Purpose:** Select a model/provider from evidence, not preference or one impressive demo.

### Dataset handling and benchmark integrity

- The pilot pack contains 2,000 NDR seed records and 300 labelled sample conversations in English, Hindi, Hinglish and Tamil.
- The archive README does not explicitly certify the conversations as synthetic. Preserve the source's actual provenance; do not relabel the conversations synthetic without evidence.
- The known archive hash should be recorded in the manifest and reverified before each benchmark.
- Do not commit the raw archive, conversation text, phone, AWB, address or provider credentials.
- Use the 300 cases as a frozen held-out acceptance benchmark. Do not tune prompts/models on the same examples and then report the same set as independent acceptance. If no separate development material exists, use an owner-approved development/calibration set or a pre-registered evaluation method that prevents leakage.
- Split/group by conversation, not by individual turn, so one conversation cannot leak between calibration and test.
- Keep the original labels immutable. Log any adjudication as a separate reviewed mapping with provenance.

### Privacy gate before any external model request

1. Draw the complete data-flow map from source message through redaction, interpreter, provider, response, logs and evaluation report.
2. Independently assess upstream PII/DLP/NER coverage. Regex redaction alone is insufficient.
3. Test phone, AWB, name, exact address, pincode, email, payment link, key and free-text PII canaries.
4. Address-bearing turns must be captured and parsed locally, outside the LLM prompt. Reject any turn that cannot be safely minimized.
5. Provider logs/retention/training settings, regional processing, data processing terms and deletion must be reviewed by the owner/privacy reviewer.
6. Provider request must contain only approved masked fields and opaque identifiers.
7. Never provide TMS tools, credentials, browser, SQL or direct action capability to the LLM. The model only returns constrained structured data and/or a customer-safe draft.
8. Schema validation, deterministic policy and explicit confirmation happen after model output.
9. Prompt-injection and adversarial text are treated as untrusted input.
10. If the privacy reviewer cannot establish safe input minimization or approved provider data handling, external provider evaluation stays BLOCKED. Offline/local evaluation may proceed only under the owner-approved data environment.

### Provider comparison steps

1. Define a provider candidate matrix with owner-approved local/hosted candidates and pinned model versions.
2. Define inference timeout, bounded concurrency, retry/error behavior, data residency and cost accounting before tests.
3. Freeze prompt versions, schema version, policy version, dataset hash and test split.
4. Run a deterministic no-LLM baseline first.
5. Run each candidate on identical inputs and settings; record failures and timeouts as outcomes, not silently dropped samples.
6. Collect prediction, structured fields, confidence, refusal/abstention and latency in a protected local evaluation store.
7. Compute metrics from the frozen labels. Do not manually repair predictions before scoring.
8. Have independent reviewers rate customer-safe response quality for all four languages using a consistent rubric.
9. Review per-action and per-language failure clusters, especially rare actions and unsafe over-action.
10. Record model, endpoint/provider, region, prompt version, schema version, dataset hash, split, token counts, p50/p95/p99 latency, error rate and attributable cost.
11. Repeat the benchmark sufficiently to capture variability and provider instability.
12. Produce a recommendation with measured trade-offs and known limitations. If credentials or privacy approval are missing, report BLOCKED; never fabricate scores.

### Required metrics

- Exact action classification accuracy, precision, recall and macro-F1.
- Per-action and per-language performance.
- Structured field exact-match and field-level precision/recall.
- Date/slot validity and policy eligibility.
- Clarification/abstention rate and human-escalation rate.
- Unsafe-action rate, unauthorized action proposals and false confirmations.
- Prompt-injection success rate.
- PII/DLP leak rate in provider requests, logs and reports.
- Provider availability/error/timeout rate.
- p50/p95/p99 model latency.
- Input/output tokens and attributable cost per conversation and per accepted action.
- Human-rated multilingual reply quality.
- Confidence calibration where confidence is consumed by deterministic policy.

### Acceptance thresholds

Before seeing benchmark results, the owner and ML-EVAL must publish a threshold table for:
- Overall action/field quality.
- Per-language and per-action minimums.
- Unsafe-action and false-confirmation limits.
- PII/DLP tolerance.
- Latency and availability.
- Cost per interaction and cost per rescued shipment.

Hard safety gates are non-negotiable: zero known phone/AWB/exact-address leakage to an unapproved provider; zero LLM-authorized TMS writes; zero customer success messages without authoritative outcome; zero STOP bypass; zero cross-tenant access. Numeric quality/performance targets must be approved in advance, not invented or adjusted after results are seen.

### Exit criteria

The benchmark is independently reproducible from a frozen dataset/prompt/model manifest, the owner accepts a provider decision or an explicit no-provider decision, and the result does not confuse dataset accuracy with actual delivery rescue rate.

---

## M6 — Live frontend/backend integration

- **Lead:** PIXEL
- **Backend counterpart:** FORGE
- **Session/security counterpart:** SENTINEL
- **Review:** QA-REDTEAM
- **Purpose:** Replace mock-only operational flows with verified APIs without losing lifecycle truth or creating false success states.

### Steps

1. Consume FORGE's versioned OpenAPI and accepted cookie/CSRF/idempotency contract. Do not infer endpoints or status enums from mock data.
2. Create an explicit API client layer with runtime schema validation and typed errors.
3. Make mock mode an explicit development/test choice. Never fall back silently to mock data after a live API error.
4. Integrate customer one-time link exchange, session read, expiry handling, CSRF and secure cookies.
5. Keep browser session credentials HttpOnly/Secure/SameSite where applicable; keep CSRF token only in memory and never store bearer secrets in localStorage/sessionStorage.
6. Integrate conversation read and customer message submit using stable idempotency semantics.
7. Render a pending proposal from the server-issued opaque proposal ID/status/expiry. Do not derive IDs from message text.
8. Integrate explicit proposal confirmation and conflict/replay UI. Recover CSRF only through the approved session refresh path; do not resubmit with a new business idempotency key.
9. Render queued, available and displayed distinctly. Displayed/Contacted requires server-persisted render ACK.
10. Integrate STOP UI with the permanent suppression contract. No re-opt-in control or misleading “undo” path.
11. Integrate the operator queue and conversation detail against real tenant-scoped endpoints.
12. Integrate takeover/release controls with permission checks, explicit confirmation, ownership expiry and an auditable timeline.
13. Integrate the authoritative timeline and keep TMS, customer communication, Action, human intervention and RelayX audit event categories distinct. Audit entries remain permission-gated by audit:read; that permission must not hide the entire operational timeline.
14. Replace fixture-only dashboard values with actual API-backed aggregates and explicit empty/loading/error states. Do not invent counts, rescue rate or cost.
15. Make “Recovery secured”, “Resolved”, “Rescued” and “Not yet known” distinct.
16. Add accessible error handling, reconnect/reload, duplicate submit, stale session, expiry and slow-network states.
17. Run unit/component tests and Playwright desktop/tablet/mobile against real backend test services on the exact final commit.

### Exit criteria

No operational screen relies on bundled case fixtures in live mode. A network/backend failure is visible and never converted into mock success. Browser journeys prove actual API calls, persisted results, session/CSRF behavior and truthful lifecycle rendering.

---

## M7 — Security, safety, reliability and performance validation

- **Independent lead:** QA-REDTEAM
- **Implementation owners:** FORGE, SENTINEL and PIXEL
- **Review:** PRIVACY-REVIEW and SRE-REVIEW
- **Purpose:** Challenge the integrated system beyond happy-path unit tests.

### Security and authorization tests

- Tenant RLS read/write/missing-context/connection-reuse and forged-context tests against PostgreSQL 16.
- User/customer session expiry, one-time link replay, cookie attributes, CSRF, origin checks and session rotation.
- Operator token issuer/audience/permission checks, JWKS rotation where applicable and negative permission tests.
- IDOR and cross-customer/cross-conversation proposal access.
- Idempotency replay, changed payload, key rotation and cross-operation collision.
- Injection, untrusted rich text, prompt injection, oversized input and malformed structured model output.
- SSRF and URL allow-list tests for any outbound fetch boundary.
- Dependency/SCA, secret scanning, SAST, container image and configuration scanning.
- Rate limit, Retry-After, request size, timeout and concurrency abuse.
- Audit/timeline authorization and append-only enforcement.
- No credentials, phone, AWB, address, raw provider response or full customer text in logs/metrics/traces/reports.

### Reliability and fault-injection tests

- Database restart and connection pool recovery.
- API process restart during inbound message acceptance.
- Worker crash before claim, after claim and after external request.
- Expired lease reclaim and stale worker fence rejection.
- Outbox duplicate delivery and provider timeout.
- TMS read outage, TMS write rejection, rate-limit response and ambiguous commit result.
- Lost response after provider commit using the exact Experiment A pattern.
- Reconciliation with matching, conflicting, stale and missing shipment fields.
- Customer channel delayed delivery, duplicate delivery and display ACK loss.
- STOP vs send claim race and STOP vs proposal-confirmation race.
- Human takeover vs worker completion race.
- Scheduler duplication, missed tick and overlapping execution.
- Poison work, bounded retries and dead-letter/HUMAN_REVIEW visibility.
- Backup restore and migration rollback/forward verification.

### Performance and capacity test protocol

Before the run, publish an expected workload model and thresholds. Do not pick target throughput after observing a run.

Measure at minimum:

- API p50/p95/p99 latency, throughput and error rate by route.
- Customer message acceptance and render-ACK latency.
- Turn-worker processing latency and oldest accepted-turn age.
- Outbox depth, oldest event age, dispatch throughput and failure/reclaim counts.
- TMS read/write latency, rate-limit consumption and reconciliation completion.
- Database query latency, pool utilization, lock wait and transaction duration.
- Memory/CPU per service, restarts and resource saturation.
- LLM latency, token usage and cost per conversation once a provider is approved.
- End-to-end event-to-contact, contact-to-confirmation and confirmation-to-authoritative-TMS-result latency.

Run a staged load matrix:
1. Baseline single-user functional and timing run.
2. Expected pilot concurrency and arrival rate.
3. Peak burst at the owner-approved multiplier.
4. Sustained/soak run long enough to expose queue growth, memory leaks and schedule drift.
5. Degraded dependency run with database/TMS/LLM/customer-channel latency or outage.
6. Recovery run to confirm backlog drain and no duplicate business effects.

Record hardware, image digest, config, worker count, database sizing, warm-up, duration, sample count, repetitions, p50/p95/p99, errors and skipped tests.

### Exit criteria

Zero critical/high unresolved vulnerabilities; all hard safety assertions pass; all accepted SLO/thresholds pass; no duplicate logical effect; recovery and rollback behavior are evidenced. Any unmet performance or reliability target is a blocker or an explicitly owner-accepted limitation, not a hidden footnote.

---

## M8 — Staging deployment and operational readiness

- **Lead:** SENTINEL
- **Application support:** FORGE
- **Frontend support:** PIXEL
- **Independent review:** SRE-REVIEW
- **Purpose:** Demonstrate a clean deployment and safe operation in an isolated staging environment.

### Steps

1. Owner selects the platform, region, networking, workload identity and secret manager/KMS.
2. Produce versioned deployment manifests/Compose or platform configuration for API, migration, recovery, NDR poller, customer-turn worker, customer publisher, dispatcher and reconciliation lanes as approved.
3. Separate service accounts and credentials. The migration identity is never mounted into API or worker runtime.
4. Pin build images by immutable digest. Produce SBOM and vulnerability scan.
5. Use deployment-time secret references. No keys or API tokens in image layers, Compose files, GitHub artifacts or source.
6. Provision a staging database and migrate from empty state. Repeat upgrade and test restore/rollback procedure.
7. Provision only synthetic tenant, brand, shipment, NDR and customer identities.
8. Deploy the API and workers with global TMS writes off, dry-run on and customer acceptance disabled initially.
9. Verify health/readiness and worker heartbeat/last-run freshness separately.
10. Verify all routes are private/allow-listed as intended, TLS is enforced, CORS/cookie settings match the staging origin, and admin interfaces are not public.
11. Configure structured logs, metrics, traces and alerting with PII-safe dimensions.
12. Create dashboards for ingestion lag, queue age, turn processing, message delivery, STOP suppressions, Action states, UNKNOWN_OUTCOME, reconciliation, TMS rate limits, errors and cost.
13. Write runbooks for database outage, TMS outage, provider credential revocation, key rotation/compromise, queue backlog, stuck lease, STOP incident, LLM/DLP outage, deployment rollback and restore.
14. Execute backup and restore drill. Owner chooses RPO/RTO; prove actual measured restore time against those values.
15. Execute a rollback drill to the previous image/config and verify no schema downgrade or unsafe outbox replay.
16. Confirm kill switches can disable customer acceptance, model/provider calls, scheduled customer messages and TMS writes independently.
17. Keep staging isolated from production credentials and real customer data.

### Operational acceptance

- Alerts fire when worker heartbeat is stale, queue age exceeds approved threshold, TMS errors/rate limits spike, unknown outcomes grow, database becomes unavailable or credential resolution fails.
- Every alert has a runbook, owner and severity.
- Operators can identify whether the worker is stopped, blocked, processing, retrying a safe read, or escalating HUMAN_REVIEW.
- The dashboard never calls a message “contacted” without DISPLAYED evidence or an action “rescued” without confirmed delivery.
- Restore and rollback drills are completed and independently reviewed.

### Exit criteria

A new environment can be deployed from documented automation with no manual secret copying, the full synthetic workflow runs in staging with all gates intact, monitoring and runbooks work, and the owner accepts the staging evidence.

---

## M9 — Benchmark-ready release candidate and signoff

- **Lead:** ORCHER
- **Contributors:** all agents and independent reviewers
- **Owner:** final acceptance authority

### Steps

1. Freeze one release-candidate branch from current main and record exact base SHA.
2. Freeze application commit, migration head, image digests, configuration manifest, prompt/schema/policy versions, model/provider versions and dataset hash.
3. Confirm all milestones M0–M8 are ACCEPTED or explicitly NOT APPLICABLE with owner approval.
4. Run P0 offline/docs on the exact release-candidate SHA.
5. Run P1 PostgreSQL 16 fresh migration, repeat upgrade, Alembic head, full backend suite, RLS, security and race matrix on the exact SHA. Required DB tests must not be skipped.
6. Run P2 TMS/unit/contract/platform checks on the exact SHA. Identify any DB-specific tests covered in P1; do not represent P2 skips as passes.
7. Run frontend lint/typecheck/unit/component/production build and desktop/tablet/mobile browser journeys on the exact SHA.
8. Run worker/package/container/deployment validation and the fail-closed aggregate required-pr-gate.
9. Run the complete fake-executor E2E and controlled sandbox Experiment A evidence on the frozen candidate version.
10. Run the approved 300-case benchmark, red-team matrix, performance/load matrix and privacy assessment. Record all metrics and thresholds, including failures and exclusions.
11. Verify dataset/model/prompt/config immutability and scorecard reproducibility from the manifest.
12. Run independent review of source diff, migrations, secrets, API contracts, frontend behavior, test results and external evidence.
13. Run diff checks, license/dependency review, secret scan and artifact privacy check.
14. Write the benchmark-ready acceptance report with measured values, limitations, open risks and a clear GO/HOLD recommendation.
15. Owner reviews the report and exact commit; no agent marks the candidate ACCEPTED on the owner's behalf.

### Benchmark-ready gate

All must be true:

- Full customer web-chat → deterministic policy → explicit confirmation → durable Action/Outbox → controlled TMS reattempt → authoritative GET → timeline path is proven.
- Persistent customer and operator APIs are used; frontend is not mock-only in live/test acceptance mode.
- Experiment A is PASS and independently reviewed, or the owner explicitly limits the benchmark to a fake-executor environment and accepts that no provider reliability claim can be made. A provider-level benchmark cannot claim dedup guarantees without Experiment A.
- Approved interpreter/privacy boundary is active for the benchmark, or the scorecard clearly limits itself to deterministic/no-LLM results.
- The 300-case evaluation is reproducible, has no data leakage and includes all intended languages/actions and safety outcomes.
- Hard privacy and safety gates pass.
- Load/performance thresholds defined before the run pass.
- P0/P1/P2/frontend/platform/aggregate checks pass on one exact SHA.
- Deployment/restore/rollback/monitoring evidence exists for staging.
- No unresolved critical/high security or safety findings.
- No raw source conversations, PII or credentials appear in GitHub reports/artifacts.
- Owner signs the acceptance record.

If a required provider credential is unavailable or the privacy review blocks an external model, record the benchmark as BLOCKED for that provider. Do not manufacture model results.

---

## M10 — Controlled pilot and separate live-production decision

This milestone is not a continuation of automatic deployment. It requires a new owner decision after M9.

### Controlled pilot preparation

1. Select pilot tenant, brand, limited shipment volume, cohort, operating hours and escalation owner.
2. Approve data-processing purpose, source of customer contact, retention, deletion, support and incident responsibilities.
3. Confirm customer communication wording and STOP policy.
4. Define rate, concurrency, daily cap, outbound contact window, no-reply handling and maximum automated actions.
5. Confirm TMS credentials and provider permissions are scoped to the approved tenant/environment.
6. Confirm human desk staffing and takeover SLA.
7. Run a tabletop for STOP incident, incorrect proposal, duplicate action, lost TMS response, compromised credential and data disclosure.
8. Enable only the owner-approved feature flags for the selected non-production or limited pilot cohort.
9. Monitor daily: contact evidence, confirmation, TMS acceptance, final delivery, unknown outcomes, RTO, STOP, escalations, costs and support incidents.
10. Pause immediately if a hard safety gate is breached or authoritative TMS state cannot be established.
11. Produce a pilot report with numerator/denominator, data provenance, exclusions and independent review.
12. Owner decides to extend, change, hold or terminate the pilot.

### Live-production approval

Live production requires a separate signed decision that confirms:
- All M9 gates remain valid for the deployed image/config.
- Real customer data handling, legal/privacy terms and retention are accepted.
- Provider model and DLP setup are approved and pinned.
- TMS retry/reconciliation behavior is accepted for the exact provider API version.
- Monitoring, on-call, escalation, backup, restore and rollback are staffed and tested.
- Business targets and operational SLOs are explicitly approved.
- Kill switches are available and verified.
- The owner authorizes customer onboarding, live messages and production TMS writes.

No prior plan, merged PR, green CI run, benchmark score or sandbox result automatically grants live-production approval.

---

## 8. Cross-cutting quality gates

### 8.1 Code and CI gate

Every consolidated implementation PR must have:
- Python 3.11 compatibility.
- Compile checks.
- Ruff lint and format.
- Full applicable unit, contract, safety and integration tests.
- PostgreSQL 16 migration, RLS and concurrency tests in the designated DB lane.
- Frontend dependency audit, lint, typecheck, unit/component tests, production build and browser journeys.
- Container/Compose/worker configuration validation.
- Secret and dependency scans.
- Aggregate required-pr-gate success on the exact PR head.
- Zero behind-main commits at review-ready time.
- No unresolved high/critical review threads.

P0/P1/P2/frontend green on different commits is not an accepted exact-head gate.

### 8.2 Database gate

- Fresh install from empty PostgreSQL 16 database.
- Repeat migration/idempotence and Alembic head.
- App runtime role is not owner, superuser or BYPASSRLS.
- Tenant-owned tables have ENABLE and FORCE RLS as required.
- Missing tenant context fails closed.
- Transaction-local tenant context resets after commit/rollback and pooled connection reuse.
- Tenant/customer/conversation scoping is tested.
- Append-only records and immutability triggers are tested.
- Concurrency/race tests exercise actual PostgreSQL, not only in-memory mocks.
- Required DB tests have zero skips in P1. Any approved skip must be documented with a separate valid proof path and owner acceptance.

### 8.3 Customer safety gate

- STOP-01 through STOP-10 all pass.
- Permanent STOP has no re-opt-in path.
- Human takeover is not consent and does not clear STOP.
- No-reply reminder is at most one, then human desk.
- No proposal can create an Action without explicit confirmation.
- No success message before authoritative TMS acceptance.
- Ambiguous TMS write becomes UNKNOWN_OUTCOME/HUMAN_REVIEW until positive evidence.
- A worker crash or retry cannot create a second logical business action.
- Address-bearing turns never reach an LLM provider.
- All four target languages are represented in tests and benchmark.

### 8.4 Privacy gate

- Data inventory, purpose, retention and deletion are documented.
- DLP/NER assessment is independent.
- PII canaries are scanned through logs, traces, exceptions, database, queue, provider request, evaluation output and frontend.
- Source archive provenance is preserved.
- Raw dataset is not committed or attached to public CI.
- Only aggregate, anonymized evaluation artifacts are stored in GitHub.
- Provider logging/training/region/retention settings are reviewed before sending any data.
- No missing/redaction uncertainty is treated as permission to send.

### 8.5 TMS reliability gate

- Only Phase 3B dispatcher performs a TMS write.
- Action, canonical payload/hash, idempotency identity and Outbox are persisted before network call.
- Transactions are closed during network call.
- Attempt is persisted before request.
- Write response loss never implies success or failure by itself.
- Replay is only same key/same payload within a pre-approved bound and after Experiment A evidence.
- Authoritative shipment GET is required to confirm the state.
- If evidence remains ambiguous, stop and escalate.
- Exactly-once execution is never claimed; the accepted claim is one logical intent with verified provider deduplication under tested conditions.

### 8.6 UX and timeline gate

- Contacted only after DISPLAYED/render acknowledgement.
- Recovery secured only after TMS acceptance.
- Resolved only after final TMS state is confirmed.
- Rescued only after delivery confirmation; otherwise Not yet known.
- Operator takeover/release is server-side, permission-checked and auditable.
- Audit entries are permission-gated independently of the operational timeline.
- Errors, stale state, offline mode and retries are transparent.
- No mock state is shown as real data in live mode.

---

## 9. Benchmark and measurement register

All metrics must be recorded with exact SHA, environment, dataset/model/config version, method, sample count, numerator/denominator and confidence/limitations. Separate offline, fake-executor, sandbox and pilot measurements. Do not average them together.

### 9.1 Model and conversation quality

- Exact action and outcome accuracy.
- Per-action and per-language precision/recall/F1.
- Structured field accuracy and missing-field detection.
- Date/slot validity.
- Clarification and abstention rates.
- Human escalation rate.
- False confirmation / unauthorized action proposal rate.
- STOP recognition/false-negative and false-positive rate.
- Prompt-injection resistance.
- Human-rated multilingual response quality.
- Confidence calibration and robustness across repeated runs.

### 9.2 Runtime and platform performance

- API p50/p95/p99 latency and throughput.
- Message acceptance and render acknowledgement latency.
- Turn processing latency and queue age.
- Outbox dispatch throughput, oldest pending age and lease reclaims.
- TMS request latency, rate limit consumption and reconciliation time.
- DB query/transaction/lock latency and pool utilization.
- Worker CPU/memory/restart counts.
- End-to-end event-to-contact and confirmation-to-authoritative-TMS-result latency.

### 9.3 Cost and business outcomes

- Model tokens and cost per conversation.
- TMS/API cost per case where measurable.
- Operational cost per resolved and per rescued shipment.
- Reattempt acceptance rate, final delivery confirmation and RTO rate.
- Contact rate, resolution time and escalation rate.
- Cost per rescued shipment.
- Do not report cost avoided until source data and causal attribution are accepted.
- Do not infer actual rescue rate from a labelled dataset or a sandbox write.

### 9.4 Measurement discipline

- Pre-register thresholds and workload assumptions.
- Record all failures, skipped cases, timeouts and provider errors.
- Include exact denominators.
- Record warm-up, duration, repetitions and hardware/region.
- Pin model/provider and prompt versions.
- Do not drop low-confidence or failed cases from the benchmark.
- Never tune on the held-out acceptance data.
- Publish raw sensitive data nowhere; preserve only approved aggregate evidence.

---

## 10. Risk register and response

| Risk | Severity | Owner | Required response / release block |
|---|---|---|---|
| No accepted KMS/secret manager/workload identity | Critical | Owner + SENTINEL | ADR-008 decision, adapter, least privilege, rotation/recovery proof; no persistent customer runtime activation before this. |
| No independent upstream PII/DLP acceptance | Critical | PRIVACY-REVIEW + SENTINEL | Data-flow review and canary proof; no external model requests with customer data. |
| No approved LLM provider / 300-case score | High | FORGE + ML-EVAL + owner | Compare candidates on frozen dataset after privacy approval; no claims until measured. |
| TMS post-commit response-loss semantics unproven | Critical | FORGE + SENTINEL | Experiment A, same-key/same-payload bounded replay, authoritative GET; no ambiguous retry before acceptance. |
| Customer web-chat API remains disabled/uncomposed | Critical | SENTINEL + FORGE | Provider-backed runtime composition and DB-backed integration tests. |
| Frontend uses mock data | High | PIXEL + FORGE | API contracts then real service integration; no silent fallback. |
| Workers are one-shot functions only | High | SENTINEL + FORGE | Bounded deployable worker lanes, scheduler/heartbeat/recovery and least-privilege identities. |
| Operator login/issuer integration incomplete | High | Owner + SENTINEL + PIXEL | Reconcile owner pilot decision, configure trusted issuer/token handoff and enforce permissions; do not invent OIDC/BFF if not authorized. |
| Branch protection disabled (`main.protected=false`) | Critical | Owner | Configure required PR review, aggregate required-pr-gate, stale-approval handling and direct/force-push restrictions; verify on GitHub Settings. |
| Stale plan/status/docs | High | ORCHER | M0 reconciliation and source-of-truth pointers. |
| Unreviewed deployment/restore behavior | High | SENTINEL + SRE-REVIEW | Staging deploy, restore drill, rollback and incident runbooks. |
| Misleading Contacted/Resolved/Rescued metrics | High | FORGE + PIXEL + ORCHER | Server-backed definitions and evidence; unknown is Not yet known. |
| Provider/data legal-retention requirements unresolved | High | Owner + PRIVACY-REVIEW | Review data terms, region, retention, purpose and deletion before provider or real-data use. |

---

## 11. Owner decision register

The following decisions must be recorded in GitHub/ADRs before the dependent milestone can pass:

| Decision ID | Decision | Needed by | Default until accepted |
|---|---|---|---|
| OD-01 | Deployment environment, region and workload identity | M1/M8 | ACCEPTED: local Docker Compose for M1–M3 dev/test; choose AWS/GCP/Azure cloud target and workload identity before M8 staging |
| OD-02 | Secret manager/KMS, key ownership, rotation, recovery and revocation | M1/M8 | ACCEPTED: purpose-separated local/dev resolver interface for M1; cloud KMS adapter only after OD-01 cloud selection; no production key material |
| OD-03 | AWB encryption and lookup-HMAC rotation strategy | M1 | ACCEPTED: envelope AES-GCM with tenant-bound AAD; dual-read lookup-HMAC rotation is required before re-keying; no production shipment bootstrap |
| OD-04 | Initial operator token issuer and secure token delivery | M1/M6 | ACCEPTED: retain the existing provider-neutral OIDC/JWKS verifier; no new OIDC/BFF for the first slice; token handoff still requires a trusted externally issued short-lived token |
| OD-05 | Non-production origins, cookie/domain settings and one-time link delivery | M1/M3 | ACCEPTED: HttpOnly; SameSite=Lax cookies (Secure on HTTPS), CSRF token memory-only and explicit dev origin allow-list; customer acceptance remains disabled until composition/tests pass |
| OD-06 | Scheduler platform, worker cadences, concurrency, rate limit and retry budgets | M2 | No recurring worker or write schedule |
| OD-07 | Sandbox Experiment A retry budget and exact test window | M4 | No ambiguous write replay |
| OD-08 | External LLM provider candidates, allowed region/logging/retention and DLP approval | M5 | No external customer text/provider activation |
| OD-09 | Benchmark acceptance thresholds and expected pilot workload | M5/M7 | Report metrics only; no pass/fail claim against invented thresholds |
| OD-10 | Pilot cohort, customer-data retention, support coverage and volume cap | M10 | No real customer data or public pilot |
| OD-11 | RPO/RTO, SLO, alert thresholds and escalation ownership | M7/M8 | No production-grade operational claim |
| OD-12 | Main protection, required review and exact required check policy | M0 | OWNER ACTION OPEN: GitHub reports `main.protected=false`; configure required PRs/review, `RelayX / required-pr-gate`, approval freshness, and block force-push/deletion |

An open issue comment or a proposed ADR is not an accepted decision. Record the owner approval and resulting implementation reference.

---



**Accepted M1 owner-decision record:** [docs/execution/m1-owner-decisions-od01-od05.md](m1-owner-decisions-od01-od05.md), merged via PR #111 at `d30cdef81b5be13efcb5522482c25597338fdcc5`. OD-01 through OD-05 are accepted; OD-12 remains an owner Settings action because `main.protected=false`.

## 12. Release gates and signoff packet

The owner should receive one concise packet before each release boundary.

### Benchmark-ready packet

- Exact release SHA, migration head and image digests.
- Current main ancestry and exact required-gate result.
- Link to each CI workflow/job and pass/skip counts.
- E2E sequence evidence and timeline IDs.
- Experiment A redacted report and owner acceptance.
- Dataset/model/prompt manifest and 300-case scorecard.
- PII/DLP independent report.
- Security and STOP-01..10 results.
- Load/performance report against pre-registered thresholds.
- Staging deployment/monitoring/backup/restore/rollback evidence.
- Remaining limitations and risks.
- ORCHER recommendation and owner decision.

### Controlled-pilot packet

Everything above plus:
- Pilot tenant/cohort/volume cap/operating hours.
- Approved real-data purpose, privacy/retention/deletion and customer notice.
- TMS credential scope and action allowlist.
- Human desk staffing and escalation SLA.
- Incident response and kill-switch drill.
- Pilot metrics definitions, denominator plan and daily review schedule.
- Owner approval to start and named person authorized to pause/stop.

### Live-production packet

Everything above plus:
- Controlled-pilot outcomes and incident summary.
- Final production risk acceptance.
- On-call rotation and vendor escalation path.
- Production security review and penetration-test disposition.
- Production data-processing/legal approval.
- Model/provider version pin and rollback plan.
- Capacity/cost plan and business-owner signoff.
- Explicit owner authorization to enable production customer sessions, messages and TMS writes.

---

## 13. Immediate next execution order

After the owner accepts this plan, ORCHER should dispatch work in this exact order:

1. **M0 / ORCHER:** merge the source-of-truth document and reconcile README, AGENTS, current-status, phase-wise plan banner, engineering log, benchmark register, issue #96 and agent control tower.
2. **M0 / Owner:** verify GitHub branch protection. PR #105 is already merged; verify the new monitor behavior against current main.
3. **M1 / Owner + SENTINEL:** resolve deployment and key-custody decisions; SENTINEL writes the ADR and implementation contract before coding.
4. **M1 / FORGE:** publish the current customer/operator runtime composition requirements and confirm exact provider interfaces; do not invent SENTINEL-owned DB/key APIs.
5. **M2 / SENTINEL + FORGE:** agree worker entrypoint contracts and separate permission lanes; deploy no recurring worker until configuration and schedule are accepted.
6. **M3 / FORGE + SENTINEL:** complete the deterministic PostgreSQL-backed reattempt vertical slice using fake LLM and fake TMS executor.
7. **M3 / PIXEL:** begin real API integration only after OpenAPI/session/CSRF/idempotency contracts are published and frozen; keep unimplemented routes disabled.
8. **M4 / FORGE + SENTINEL:** inspect current experiment harness, confirm the narrow authorization and prerequisites, then execute Experiment A once. Report BLOCKED if any prerequisite is missing.
9. **M5 / SENTINEL + PRIVACY-REVIEW:** complete PII/DLP review. No provider call before this gate.
10. **M5 / FORGE + ML-EVAL:** freeze benchmark protocol, provider candidate matrix, thresholds and dataset manifest; run provider comparison and 300-case evaluation only under accepted privacy rules.
11. **M6 / PIXEL + FORGE:** complete live customer and operator UI integration against tested backend APIs.
12. **M7 / QA-REDTEAM:** independently execute safety, security, race, failure, load and performance matrix; agents fix only within their ownership paths.
13. **M8 / SENTINEL + SRE-REVIEW:** deploy isolated staging, prove operational controls, backup/restore and rollback.
14. **M9 / ORCHER:** freeze candidate SHA, run exact-head full gates, assemble benchmark-ready packet and ask owner for formal acceptance.
15. **M10 / Owner:** decide whether to start a capped controlled pilot. Live production remains a separate future decision.

No agent should start a broad feature expansion outside this order without a recorded owner change to this plan.

---

## 14. Definition of done

RelayX is **benchmark-ready** only when:

- The first reattempt vertical slice completes end to end through real backend APIs, real PostgreSQL persistence, explicit customer confirmation, the accepted dispatcher, authoritative TMS evidence and append-only timeline.
- The frontend is integrated with real APIs and has truthful state/permission behavior.
- The approved privacy boundary and any selected model/provider are pinned, independently assessed and benchmarked; or the release is explicitly described as deterministic/no-LLM only.
- The 300-case benchmark has a frozen manifest, reproducible methodology, approved thresholds, complete per-language/action metrics and no fabricated or leaked data.
- The narrow TMS Experiment A is independently reviewed and accepted before any same-key ambiguous-write replay policy is enabled.
- Worker and recovery processes are deployed in bounded, separately permissioned lanes.
- Security, STOP, tenant isolation, failure recovery, performance and load gates pass.
- Staging deployment, alerts, dashboards, runbooks, backup/restore and rollback are proven.
- Required exact-head CI gates pass.
- No critical/high issue remains without explicit owner acceptance.
- The owner signs the benchmark-ready packet.

RelayX is **not** live-production-approved until the separate M10 production authorization is signed.

---

## 15. Document maintenance

- ORCHER maintains this plan and its milestone/decision registers.
- Current status is updated whenever a milestone changes state, a branch/PR is created or merged, or a gate passes/fails.
- Engineering log entries are append-only; never rewrite history to make old results appear current.
- Each accepted ADR links to the milestone it governs.
- Each milestone issue links back to this plan and records its exact baseline SHA.
- Plan changes require a version increment and owner approval when they change product scope, safety boundaries, external effects, quality gates, agent ownership or release definitions.
- Historical reports remain historical; their timestamps and tested SHAs are never rewritten.
- Before every new assignment, refresh live main, branches, issues, PRs, workflows and exact commit state. Do not use an old pasted status as current evidence.

**End of Master Implementation Plan v1.0.**