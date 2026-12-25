# RelayX — Current Project Status

**Last refreshed:** 2026-12-25 UTC
**Repository:** https://github.com/Praneeth0910/RelayX
**Current main:** d30cdef81b5be13efcb5522482c25597338fdcc5
**Accepted milestones:** Phase 5 final acceptance (PR #106), Master Implementation Plan (PR #107), ORCHER monitor hardening (PR #105), status/whitespace sync (PR #108), PIXEL readiness record (PR #109), M1 owner decisions (PR #111)
**Planning authority:** [Master Implementation Plan](master-implementation-plan.md)

> This is the current status ledger. Historical checkpoints below are retained for traceability only. Refresh live refs and exact-head workflows before every new assignment or release claim.

## Current accepted baseline

- Phase 5 PR #106 tested head: e411ec124c8c7cbb5c20541e66373f9e59b63498; merge commit: 2404a060e3dce25479074a6879e5f8a9983d0c3c.
- ORCHER monitor-hardening PR #105 merge commit: ea758c316df56672850789fd9c98054be3205982.
- Master Implementation Plan PR #107 acceptance merge commit: dcaa135028851c10535ea379f667a1e41fdd11dd.
- MIP activation/status sync PR #108 merge commit: abf46ce1cc33267a7544b56d90656db59fa19d75.
- PIXEL readiness-record PR #109 merge commit: 08921b2e9793f369be23cdb6abcca5960f9ab120.
- ORCHER M0 reconciliation PR #110 merge commit: 5c3d88b4072d0717564caa46a4b545fb845d69d9.
- M1 owner decisions PR #111 merge commit and current main: d30cdef81b5be13efcb5522482c25597338fdcc5.
- The MIP at `docs/execution/master-implementation-plan.md` is the accepted source of truth for milestones M0–M10, ownership, dependencies and release gates.

## PR #108 exact-head validation

Tested PR head: `64650b95aa47b2b1d21e0a3cbee82849a9b7be0a`.

| Gate | Result | Evidence |
|---|---|---|
| P1 PostgreSQL 16/backend foundation | PASS | [Run 51808023899](https://github.com/Praneeth0910/RelayX/actions/runs/51808023899) |
| P2 TMS read-client/contract | PASS | [Run 51808023928](https://github.com/Praneeth0910/RelayX/actions/runs/51808023928) |
| P0 offline Ubuntu + Windows | PASS | [Run 51808023897](https://github.com/Praneeth0910/RelayX/actions/runs/51808023897) |
| Aggregate required PR gate | PASS | [Run 51808023916](https://github.com/Praneeth0910/RelayX/actions/runs/51808023916) |
| Frontend + platform/Compose suites | SKIPPED BY PATH SELECTION | Documentation-only change; Phase 5 frontend/platform gates were independently green on PR #106's exact tested head. |

The aggregate PR #108 gate completed successfully. This is documentation validation, not an application benchmark or production acceptance.

## PIXEL readiness refresh — PR #109

- PR #109 merged at `08921b2e9793f369be23cdb6abcca5960f9ab120`.
- [PIXEL workstream record](pixel-workstream.md) confirms M1 frontend foundation and M2 synthetic operations preview are merged, while live customer/operator integration remains blocked by M1 runtime/security and M3 API prerequisites.
- Current user-visible frontend remains disconnected: customer `/chat` mounts the mock page; dashboard/queue/detail/timeline are still fixture-backed. Operator API client covers brand read, conversation detail, timeline, takeover and release, but requires an externally issued short-lived token provider. No live queue-list or dashboard-aggregate endpoint was found.
- Frontend baseline remains PR #106 exact-tested tree: 103 unit/component tests, 54 desktop/tablet/mobile Playwright journeys, build/lint/typecheck and zero-vulnerability npm audit passed. PR #109 changes documentation only.

## M0 governance blocker

**BLOCKED — OWNER ACTION REQUIRED**

The live GitHub branch object for `main` at this refresh reports `protected=false`. No branch protection is currently enabled. This is not just an integration visibility limitation.

Owner must configure and verify:
- Require pull requests before merge.
- Require at least one owner-approved review.
- Require the aggregate `required-pr-gate` status check from the exact head.
- Dismiss stale approvals or require approval of the latest push.
- Restrict direct pushes and force pushes to `main`.
- Decide whether administrators can bypass these protections; safest default is no bypass for routine work.

Until this is configured, treat repository governance as a release blocker. Agents must still follow PR discipline voluntarily; no one should push directly to main.

## M1 owner decisions accepted — PR #111

The owner-approved decision record is [m1-owner-decisions-od01-od05.md](m1-owner-decisions-od01-od05.md), merged at `d30cdef81b5be13efcb5522482c25597338fdcc5`.

- **OD-01:** Local Docker Compose is the M1–M3 dev/test platform. Select cloud provider/workload identity before M8 staging.
- **OD-02:** Use purpose-separated local/dev resolver interfaces for M1. Cloud KMS adapter is deferred until cloud target selection; no production key material.
- **OD-03:** AWB envelope AES-GCM with tenant-bound AAD. Dual-read lookup-HMAC rotation is required before any re-key.
- **OD-04:** Retain provider-neutral OIDC/JWKS verifier. No new OIDC/BFF for the first slice; operator access still needs a trusted externally issued short-lived token.
- **OD-05:** HttpOnly; SameSite=Lax cookies (Secure on HTTPS), CSRF token memory-only and explicit development origin allow-list.
- **OD-12:** Still **BLOCKED — OWNER ACTION**. GitHub reports `main.protected=false`; repository Settings must require PR review, `RelayX / required-pr-gate`, approval freshness and no force-push/deletion.

These decisions authorize M1 local/dev contract and implementation work only. They do not enable customer acceptance, production secrets, real customer data, live TMS writes or deployment.

## Product readiness — do not conflate with CI

Phase 5 code/CI is accepted and the MIP is active. RelayX is **not yet benchmark-ready or production-ready**. Remaining work is organized in M0–M10:

1. Complete M0 governance/source-of-truth reconciliation, including owner branch protection.
2. M1: purpose-separated secret custody/KMS, trusted workload identity and customer/operator runtime composition.
3. M2: bounded deployed worker lanes, scheduling, heartbeats, recovery and least-privilege credentials.
4. M3: real PostgreSQL-backed customer reattempt journey through explicit confirmation, Action/Outbox, dispatcher, authoritative TMS GET and timeline.
5. M4: owner-authorized narrow sandbox Experiment A; no general ambiguous-write replay until accepted.
6. M5: independent upstream PII/DLP assessment, approved model/provider decision and reproducible 300-case benchmark.
7. M6: real customer and operator frontend API integration; mock adapters are not live product.
8. M7: security, STOP, concurrency, failure, load and performance validation.
9. M8: staging deployment, monitoring, alerting, backup/restore, rollback and runbooks.
10. M9/M10: benchmark-ready signoff, then separately approved controlled pilot and live-production decision.

Production customer traffic, real customer messages, external LLM provider activation, live TMS writes and production deployment remain disabled pending explicit owner decisions.

## Current agent handoff

- **ORCHER:** M0 reconciliation and M1 integration coordination.
- **SENTINEL:** M1.1 bounded readiness/architecture packet, exact base `08921b2e9793f369be23cdb6abcca5960f9ab120`; no concrete provider code until owner decisions.
- **FORGE:** M1.2 consumer contract and M3 gap map, same exact base; no edits to SENTINEL-owned paths.
- **PIXEL:** M6 implementation remains on hold pending accepted M1 runtime/session and M3 API contracts.
- **SENTINEL:** M1 security/key-custody decision packet and runtime contract; no concrete provider implementation until owner selection.
- **FORGE:** M1 consumer requirements and M3 backend gap/contract inventory; no editing SENTINEL-owned paths.
- **PIXEL:** remain blocked from M6 live integration until M1 runtime/session and M3 API contracts are frozen. Mock/fixture behavior remains explicit.
- **Independent roles QA-REDTEAM, SRE-REVIEW, PRIVACY-REVIEW and ML-EVAL:** not yet assigned; owner to identify qualified reviewers.

## Execution rules

- Follow [Master Implementation Plan](master-implementation-plan.md) for sequence, ownership, dependencies and acceptance gates.
- Use exact current main as the base for new work; record exact base and tested SHAs.
- Keep the accepted Phase 3B Action/Outbox dispatcher as the only TMS write path.
- Preserve STOP-01..STOP-10, no re-opt-in, no false success and no address/phone/AWB sent to an LLM.
- One consolidated PR per authorized milestone; no agent self-merges; owner reviews and merges.
- Distinguish PASS, FAIL, SKIPPED, NOT RUN, BLOCKED and NOT APPLICABLE.

## Historical checkpoints

## Historical checkpoints

## Historical checkpoint — earlier Phase 5 baseline (superseded) — 2026-12-25

> Historical evidence only. The opening checkpoint above is authoritative; this older snapshot is retained to preserve the chronology of Phase 5 work.

> This checkpoint is authoritative and supersedes the older Phase 5 snapshots retained below. Refresh the branch ref before every further assignment or release claim.

## Exact repository baseline

- Shared integration branch: `phase/5-e2e-vertical-slice`
- Verified tip at this checkpoint: `35c68d42c2e79785b1b0a2450cb75a89a0f507e0`
- Current `main`: `8ab74649b34c27448a071781882f9f34257149c3`
- Branch comparison: **126 commits ahead / 4 behind**; merge base `053504d590b8c13a1ae88c7d87a166ba0bd345e2`.
- Phase 5: **HOLD / NOT ACCEPTED**. No consolidated Phase 5 PR exists. No merge or production activation is authorized.

## Exact-head CI evidence

Both backend workflows ran against exactly `35c68d42c2e79785b1b0a2450cb75a89a0f507e0`:

- P1 PostgreSQL [run 51761657264](https://github.com/Praneeth0910/RelayX/actions/runs/51761657264): compile PASS; Ruff lint FAIL with `I001` in `backend/tests/unit/test_evaluation_routes.py:3`; Ruff format, PostgreSQL migration, idempotence, head verification and pytest were skipped.
- P2 TMS [run 51761657254](https://github.com/Praneeth0910/RelayX/actions/runs/51761657254): compile PASS; same Ruff lint failure; Ruff format and TMS tests were skipped.
- No P0 or Frontend Validation run is recorded on this exact SHA. The last green runs are P0 [51759676327](https://github.com/Praneeth0910/RelayX/actions/runs/51759676327) and Frontend [51759676329](https://github.com/Praneeth0910/RelayX/actions/runs/51759676329), both on `d153def4f52df8742da04345a0eb973d43024003`.
- Comparing `d153def4...` to `35c68d4...` shows 13 commits ahead, 0 behind, with no frontend paths changed. This preserves the prior frontend baseline but is not final exact-SHA acceptance.
- The latest failed lint is in FORGE-owned `backend/tests/unit/test_evaluation_routes.py`; the most recent import-order attempt still places FastAPI's TestClient import before `httpx`. FORGE must use configured Ruff autofix, inspect its diff, run full lint + format and then rerun P1/P2. No tests or migration result can be inferred from the skipped stages.

## Workstream and runtime state

- **FORGE:** the earlier customer-chat fake, UTC expiry, TestClient tuple handling and RedactedText provenance test corrections are in the shared tree. Current P1/P2 are blocked at Ruff before tests. FORGE owns application/API/service/evaluation/dispatch paths and backend unit/contract/safety tests.
- **SENTINEL:** migration/model groundwork exists, including customer-chat grant/session/suppression/idempotency schema and display lifecycle fields. Concrete PostgreSQL-backed `CustomerSessionProvider` and `CustomerChatPersistence`, transaction-owned Message+Idempotency+Outbox acceptance, permanent CustomerReference-scoped STOP/send locking and both PostgreSQL race outcomes remain unproven/not present in the latest reported runtime tree. SENTINEL owns DB/platform/migration and PostgreSQL integration tests.
- **PIXEL:** frontend is unchanged from the last green responsive baseline and remains LOCAL MOCK/synthetic. Keep it disconnected until FORGE/SENTINEL verify and mount the provider-backed customer API; then rerun all frontend checks on the final integrated SHA.
- Customer web-chat router remains intentionally unmounted/fail-closed until the concrete providers are configured and tested. No in-memory production fallback is allowed.

## Execution order and acceptance gates

1. FORGE: run `ruff check --fix --config backend/pyproject.toml backend/tests/unit/test_evaluation_routes.py`; inspect the exact diff; pass full Ruff lint and format; rerun focused and full tests plus exact-head P1/P2.
2. SENTINEL in parallel on DB-owned paths: implement concrete forced-RLS grant/session/CSRF and customer-chat persistence providers; prove atomic acceptance/idempotency/outbox; permanent cross-shipment STOP and queued cancellation; shared CustomerReference-first STOP/send claim lock; both commit orderings; authenticated persisted render ACK; append-only PII-minimal timeline.
3. FORGE integrates against SENTINEL's published method signatures and transaction boundary; mount the router only after provider-backed wiring and PostgreSQL integration pass.
4. PIXEL integrates only against verified API contracts; retain truthful lifecycle semantics and run responsive browser validation on the same final SHA.
5. Require P0, P1/PostgreSQL, P2/TMS, frontend and aggregate required gate to pass on one exact SHA. PostgreSQL test lane must execute with zero DB-service skips.
6. Experiment A (lost response after TMS commit, same-key replay and authoritative GET), 300-conversation evaluation and PII/address-redaction assessment remain explicit gates. Do not enable ambiguous retries, production writes or real customer messaging without owner acceptance.
7. Keep one shared branch, exclusive path ownership, no agent PRs, no self-merges, no direct `main` changes. One consolidated PR follows independent architecture/security/DB review; owner retains final approval and merge authority.

Branch protection remains a governance blocker: branch API reports `protected=false`, repository rulesets query returned empty, and the connected integration cannot read the traditional protection endpoint (403). Owner must configure and verify required PR review, required aggregate status check and restrictions on direct pushes in GitHub Settings.

---

# RelayX — Current Engineering Status

**Last updated:** 2026-12-25 (Phase 5 integration checkpoint after PR #101 merge)
**Repository:** [Praneeth0910/RelayX](https://github.com/Praneeth0910/RelayX)
**Accepted main:** `8ab74649b34c27448a071781882f9f34257149c3` (PR #101 merged; #100 is included in ancestry).
**Active integration branch:** `phase/5-e2e-vertical-slice` — latest compare: **110 commits ahead / 4 behind** `main`; merge base remains `053504d590b8c13a1ae88c7d87a166ba0bd345e2`. Known recent workstream commits include FORGE `62091617...` / `fb3d063...` and PIXEL `ed45ba8...`; obtain the exact live tip from the next commit/CI checkpoint rather than infer it.

This document's latest checkpoint supersedes older status snapshots below. Historical phase reports are retained as historical evidence, not as a description of current branch state.

## Latest checkpoint — Phase 5 vertical slice / ADR-009 (2026-12-25)

- **Phase status:** IN PROGRESS / NOT ACCEPTED. The owner approved ADR-009 and the Phase 5 implementation plan in issue #96. All Phase 5 implementation stays on the single shared branch. No agent-specific implementation PRs, no self-merges, and one consolidated PR only after the complete acceptance matrix and exact-head checks pass.
- **Current branch contents:** the shared tree includes the owner-authorized initial 0007 customer-chat persistence schema/models; customer-chat API/service work; session/CSRF and render-ack frontend work; evaluation-route work; and FORGE's versioned customer-message HMAC key-digest contract. The presence of scaffolding or schema does not establish a working runtime path.
- **ADR-009 — ACCEPTED:** permanent append-only customer-wide STOP suppression keyed by `(tenant_id, customer_reference_id)`; STOP/send share the `CustomerReference → Message/OutboxEvent` lock order; message acceptance is atomically persisted with 24-hour idempotency and Outbox; immutable original acceptance replay; render acknowledgement is separate from queue acceptance; customer sessions have 30-minute idle / 8-hour absolute expiry; and the existing `ShipmentTimelineEvent` is reused.
- **FORGE (#27):** the guarded evaluation route uses a request-scoped TMS reader and closes it without retaining the supplied key; proposals require explicit confirmation and reattempt Actions use the Phase 3B Action/Outbox dispatcher. Commits `62091617...` and `fb3d063...` align `AVAILABLE`/`DISPLAYED` and stable render-ACK idempotency. **Critical gap:** STOP currently changes only the in-memory evaluation session; the trusted context lacks `customer_reference_id`, and there is no durable cross-shipment suppression/queued cancellation/OPT_OUT Action path. Latest P1/P2 `51759078765` / `51759078772` fail Ruff lint UP037 in `customer_chat.py:104` before format or tests; exact fix is remove quotes from `CustomerMessageView` return annotation. Earlier fb3d P1/P2 reported two formatter diffs; current format has not been revalidated after later source changes.
- **SENTINEL (#30):** migration 0007 and model fields exist; DB-owned files were reported formatter-clean at the fb3d checkpoint. No concrete DB-backed `CustomerChatPersistence` or `CustomerSessionProvider` was found. Grant bootstrap, session/CSRF, RLS-safe transaction ownership, CustomerReference-first lock/claim/cancel, durable suppression and PostgreSQL STOP-01..10/race tests remain unimplemented or unverified. Migration 0007 is not PostgreSQL-validated.
- **PIXEL (#28):** the customer page remains explicitly LOCAL MOCK with synthetic data and no live customer/TMS calls. Session/CSRF stays in memory, message/ACK idempotency survives recovery, ACK follows actual render, and the UI distinguishes `QUEUED`, `AVAILABLE` and `DISPLAYED`. Commit `ed45ba8...` adds the AVAILABLE pending-render label plus four state-projection tests. Frontend Validation #63 (`51759045133`) passed install/audit, lint, TypeScript, unit/component tests, production build and desktop/tablet/mobile Playwright.
- **Backend validation:** P1 (`51759078765`) and P2 (`51759078772`) on `62091617...` fail at Ruff lint UP037 in `backend/app/schemas/customer_chat.py:104:45`; format, Alembic, PostgreSQL and TMS tests are skipped. Earlier P1/P2 on `fb3d063...` passed lint but failed Ruff format in `evaluation.py` and `test_evaluation_routes.py`; later commits touched these files, so format status needs a fresh run after the UP037 fix. No latest-head PostgreSQL migration/runtime pass is established.
- **PR #101:** merged into `main` at `8ab74649...`. The setting `enable_eval_endpoints` remains `False` by default, but when enabled the merged handler retains the request TMS key in process-local session state and directly POSTs reattempt/opt-out from the evaluation route. It does not enforce the Phase 5 explicit-confirmation/Action-Outbox/permanent-STOP/reconciliation design. Do not enable this path for the customer pilot or merge these four main-only commits wholesale into Phase 5. Reconcile selectively; no provider choice is approved by the added HTTP LLM client.
- **Offline validation:** P0 #176 (`51758842241`) passed on both Ubuntu and Windows. The earlier trailing-space / model EOF whitespace issues were cleared before this run.
- **TMS/LLM safety:** no production TMS effects or real customer messages are authorized. Keep ambiguous TMS retry disabled until the specifically authorized Experiment A proves same-key/same-payload sandbox deduplication after a post-commit response drop, followed by authoritative shipment GET, and the owner accepts the evidence. The 300-case LLM benchmark and PII-redaction evidence are still required before a provider is selected.

## At a glance — current phase disposition

| Workstream | Status | Current evidence |
|---|---|---|
| Phase 0 — offline baseline | ACCEPTED / MERGED | Existing Ubuntu/Windows offline checks accepted. |
| Phase 1 — backend foundation | ACCEPTED / MERGED | PostgreSQL schema, tenant RLS and runtime-role baseline accepted. |
| Phase 2 — TMS read client / ingestion | ACCEPTED / MERGED | Read-only client and ingestion foundations accepted; provider-facing activation remains gated. |
| Phase 3 — durable TMS writer / dispatcher | ACCEPTED / MERGED | Phase 3B Action/Outbox dispatcher is the only approved TMS write path. |
| Phase 4 — conversation/operator contracts | CORE ACCEPTED; DESIGN INPUTS OWNER-APPROVED | Runtime capabilities proceed only through the gated Phase 5 slice. |
| Phase 5 — end-to-end customer-chat vertical slice | **IN PROGRESS — SINGLE SHARED BRANCH; NO FINAL PR** | 110 ahead / 4 behind current main. Frontend #63 is green; P1/P2 stop at Ruff UP037. DB providers, persistent STOP and PostgreSQL acceptance remain incomplete. |
| Phase 6 — operations console | INCOMPLETE | M1 and synthetic M2 workspace accepted; live API/session integration and full acceptance remain outstanding. |
| Phase 7 — evaluation/security/hardening | INCOMPLETE | 300-case evaluation, adversarial/privacy/load thresholds and security acceptance remain outstanding. |
| Phase 8 — deployment/competition readiness | INCOMPLETE | Design only; no worker/scheduler/production activation. |
| TMS Experiment A | AUTHORIZED, NOT RUN / BLOCKED ON LOCAL PREREQUISITES | One synthetic sandbox shipment only; B/C are not authorized. No retry implementation before owner acceptance. |

## Current governance and safety gates

- Issue #96 and ADR-009 are the source of truth for Phase 5. No new architecture or scope is inferred from an open PR.
- All Phase 5 implementation and integration commits remain on `phase/5-e2e-vertical-slice`; do not merge stale specialist branches or open per-agent PRs. The owner retains final PR review and merge authority.
- Every TMS write must persist the immutable Action + Outbox intent and use the accepted Phase 3B dispatcher. No direct TMS write from customer-chat, orchestration or evaluation route code.
- Customer confirmation is required before a reattempt Action is created. A generic customer message is not confirmation.
- STOP is permanent for the verified customer across shipments; no re-opt-in, operator release or post-STOP outbound acknowledgement. A send already claimed/in flight cannot be described as recallable.
- Evaluation routes remain separate and disabled by default. An evaluation credential is ephemeral and must not be retained, logged, traced, echoed or sent to an LLM.
- The customer UI stays synthetic/mock-only until real session, CSRF and persistence adapters pass exact-head checks.
- No customer data/production AWBs, production TMS effects, external WhatsApp/Telegram provider callbacks or deployment activation are in scope.
- Keep the provider unselected until the 300-case benchmark and redaction controls provide evidence. Address-bearing turns must be captured locally and excluded from model prompts/logs; fail closed on redaction uncertainty.
- No TMS ambiguous-write replay until the authorized Experiment A evidence is reviewed and accepted by the owner.

## Phase 5 workstream coordination

| Workstream | Current evidence | Immediate next action |
|---|---|---|
| FORGE (#27) | Guarded eval route, explicit confirmation, Action/Outbox reattempt path, AVAILABLE schema and stable render-ACK namespace are present. Ruff UP037 at `customer_chat.py:104` blocks fresh backend checks; evaluation STOP is still in-memory. | Fix UP037 and re-run P1/P2; reconcile main's direct-write evaluation code without importing it; add durable customer-reference STOP + cancellation + OPT_OUT Action path and tests. |
| PIXEL (#28) | Frontend Validation #63 (`51759045133`) is green, including desktop/tablet/mobile Playwright; public lifecycle now maps AVAILABLE to pending render. | Keep current synthetic LOCAL MOCK; no live endpoint wiring until SENTINEL's provider/persistence and PostgreSQL gates pass. |
| SENTINEL (#30) | Migration 0007/models exist and DB files were formatter-clean at fb3d checkpoint; no concrete runtime provider/persistence adapter or PostgreSQL STOP/RLS/race proof is present. | Implement trusted grant/session/CSRF, transaction-backed CustomerChatPersistence, customer-first send/STOP lock/claim/cancel, persistent suppression and PostgreSQL test matrix. |
| Integration lead / Agent Tower (#32) | Current integration findings and next actions posted to canonical issues #27/#28/#30/#96/#32. | Reconcile the four main-only PR #101 commits manually, then trigger P0/P1/P2/frontend/platform on one final exact head; record all skipped tests. |

## Phase 5 execution order

1. **Frontend baseline:** Frontend #63 is green across desktop/tablet/mobile. Keep LOCAL MOCK and regression coverage; no live integration yet.
2. **Restore backend CI gates:** FORGE fixes UP037 in `customer_chat.py`, reruns Ruff lint+format, and re-runs P1/P2. Do not proceed to migration claims until the exact-head jobs reach Alembic/PostgreSQL.
3. **SENTINEL persistence:** finish trusted session/grant/CSRF providers and transaction-backed Message+Idempotency+Outbox, STOP and render-ACK persistence; validate migration 0007 and STOP-01..10 against PostgreSQL/RLS.
4. **FORGE service integration:** retain explicit confirmation and dispatcher-only Action/Outbox; add durable CustomerReference-scoped STOP. Current evaluation STOP is process-local and must fail closed until the permanent suppression/queued-cancel/OPT_OUT Action transaction is wired.
5. **Exact-head validation:** run P0, P1/PostgreSQL, P2/TMS, Frontend and platform/required-gate checks on one final shared SHA; record every skipped/not-run test explicitly.
6. **Sandbox evidence:** run only authorized Experiment A when local credentials/endpoints are available; if unavailable, report BLOCKED and do not simulate a pass or activate retries.
7. **Closeout:** independently review code, security, migration and evidence; open one consolidated Phase 5 PR only when all acceptance criteria pass. Owner reviews and merges.

## Phase 1 delivered

- Python 3.11 / FastAPI / Pydantic backend foundation and validated configuration.
- Fixed-algorithm HS256 JWT verification; no token-issuance endpoint or caller-selected tenant header.
- Request ID middleware and structured, redaction-aware logging.
- PostgreSQL SQLAlchemy domain schema, transaction-scoped tenant context and RLS ENABLE + FORCE.
- Restricted runtime role and separate privileged migration role.
- Frozen initial Alembic schema snapshot, durable Action/Attempt/AttemptEvent/DispatchPermit/Outbox tables, append-only history and immutable Action identity.
- Liveness/readiness and tenant self-inspection endpoints.
- Docker Compose, environment template, Makefile and Phase 1 CI.
- 36 unit/PostgreSQL integration tests, including migration immutability, RLS, tenant-context reset, readiness, JWT tenant precedence and log redaction.

Phase 1 did **not** implement TMS HTTP integration, webhook or polling ingestion, TMS writes, conversation orchestration, LLM, UI, evaluation hooks or production deployment.

## Phase 2A — read-only TMS foundation

**Branch:** phase/2-tms-read-client
**Base:** fccdc98d0d8a370cee8e87b2483ae19d807e5da1

Implemented on the branch:
- TMS HTTPX client with HTTPS-only origin, redirects disabled and explicit tenant API credential.
- GET-only methods for NDR page, shipment summary and pincode lookup.
- Minimal allow-listed response DTOs; customer/address/courier remark/item/free-form timeline fields are dropped.
- Typed, sanitized transport/protocol/auth/rate-limit/server errors.
- Bounded GET retries with full jitter; 429 honors Retry-After and surfaces delays beyond the local wait budget.
- 24 requests per rolling 60 seconds per API-key fingerprint. Current limiter is process-local; it is not cross-process/distributed.
- next_page traversal with cycle, backward cursor and max-page guards.
- MockTransport contract/fault tests using synthetic data.

No live TMS request, key, synthetic shipment, webhook registration, database ingestion or write is used.

## Provider-facing gates before enabling webhook and polling adapters

1. Webhook authentication/signature mechanism, tenant binding, event ID and replay semantics are not established.
2. Tenant.tms_secret_ref exists, but a trusted secret resolver/KMS interface is not implemented.
3. NdrEvent.external_ndr_id is nullable; the stable/fallback fingerprint needs verified provider identity and timestamp semantics before it is used for durable deduplication.
4. Raw TMS NDR fields include customer/address/courier remark data. Redaction and field-level retention/encryption must be designed before persistence.
5. The current rate limiter is process-local. A shared coordinator is required before multiple processes/replicas poll with the same TMS key.
6. No live sandbox credentials or authorization for synthetic shipment provisioning or write experiments are part of this phase.

## Current Phase 2A verification

- **Tested code head:** 5a7b0571079ac27492baf9caaa2a900a1a375bc5.
- **CI:** [51571877302](https://github.com/Praneeth0910/RelayX/actions/runs/51571877302) — 59 passed, 1 warning; compile/Ruff/diff-check all PASS.
- **CI:** [51571877302](https://github.com/Praneeth0910/RelayX/actions/runs/51571877302) — SUCCESS.
- Compile, Ruff lint, Ruff format and full-history diff-check: PASS.
- Contract + backend unit tests: 59 passed, 1 warning, 0 failures/errors in 0.76s.
- Security contracts: HTTPS-only origin, no URL credentials/path/query/fragment, redirects disabled, explicit Bearer header, bounded 2 MiB response body, PII-dropping DTOs, sanitized errors, HTTPX AWB/key log suppression.
- Runtime guarantees not established: provider schema completeness, real TMS rate behavior, multi-process rate coordination, webhook authentication and stable event identity. No live TMS call was made.

**Phase 2A disposition: ACCEPTED / MERGED by owner PR #6.** PR #7 merged the Phase 2B design preflight. The owner subsequently approved ADR-007 and authorized the internal Phase 2B persistence core. Provider-facing ingress remains gated by the unresolved items below.

## Phase 2B implementation and source-adapter gates

- Accepted contract: [ADR-007](adr-007-ndr-ingestion-contract.md); preflight evidence: [Phase 2B report](phase-2b-preflight-report.md); implementation details: [Phase 2B core report](phase-2b-core-report.md).
- PR #7 is merged into main. Owner approval authorizes the internal persistence slice only.
- PR #8 merged the fingerprint-key version, append-only receipt ledger, dedicated NDR ingestion outbox, RLS policies, least-privilege grants, identity helpers and transaction-owned persistence service. The existing action/message outbox is unchanged.
- PR #8 backend runs `51578989197` and `51578989081` failed Ruff lint before tests/migrations; PR #9 runs `51580307073` and `51580307036` passed lint but failed Ruff format before tests/migrations. PR #10 exact-head runs are queued; acceptance remains pending.
- Webhook authentication/tenant binding/replay; provider ndr_id stability; trusted secret resolution; raw-payload/PII retention; polling snapshot/completeness; and cross-process rate limiting remain gates before provider-facing adapters can be enabled.
- No webhook route, poller, live TMS call, API credential, customer message or TMS write is introduced by this implementation slice.

## Phase 3+ dependencies

- Do not implement TMS write dispatch in Phase 2A. Phase 3 is the first write-capable phase and must implement ADR-002's durable attempt, one-shot permit, fencing, fail-closed ambiguous outcome and reconciliation semantics.
- Do not start conversation/LLM behavior before Phase 3 is accepted.
- Do not start Phase 4 or production/pilot deployment from the current partial adapter.


## Phase 2B merge audit and present gate — 2026-12-24

PR #5, #6, #7, #8 and #9 are all merged. Current main is `ef784a2977d4c4f2067729e6038fe17db2b43ee0`. PR #8 added the internal durable ingestion core. PR #8's backend checks failed at Ruff lint; PR #9's backend checks failed at Ruff formatting. Neither PR ran the new persistence tests or fresh Phase 2B migration end-to-end.

PR #10 contains the last formatting correction at `b7a3c536ec7de3febae10c37b498023dc7bfafc4`. Its fresh Phase 1/PostgreSQL run `51580744544` and Phase 2 run `51580744554` were queued at this update. Do not label the Phase 2B core accepted until both workflows finish green on the exact reviewed head. The repository has no required-branch-check protection currently.

Current candidate ingress is POLL-only. Webhook and polling source adapters, secret resolution, trusted tenant endpoint binding, stable provider event identity, polling completeness, shared rate limiting, customer messaging and TMS write paths remain gated.


## Phase 2B persistence core accepted — 2026-12-24

PR #10 was merged by the owner at 12:10:25 UTC. Current main is `f3ee0d4db03171a6b8e996939e0ae45e50a465e1`. The exact tested PR head `bfe56029e5e6fbb376f434784ea4a2bf9a4f9038` passed PostgreSQL/backend 78 tests, Phase 2 69 tests, and Phase 0 Ubuntu/Windows workflows. PostgreSQL migration from fresh state, repeat-upgrade, Alembic head, RLS, compile, Ruff and patch checks all passed.

The next slice is in progress on `phase/2b-outbox-lease-lifecycle`: internal NDR outbox claim/lease/fencing/completion/retry/dead-letter operations with PostgreSQL locking and recovery tests. No consumer or external side effect is enabled.


## Phase 2B outbox lifecycle merge exception — 2026-12-24

PR #11 merged at 12:20:23 UTC with head `21709a663c31ea80c5f259eceb9875ae3adb3991`; main merge commit is `11ae270bb7af1fe2e546041cb2571289684b260e`. Its Phase 2 and Phase 1/PostgreSQL runs failed at Ruff format after compile/lint passed, so the lease-specific and database tests were skipped. Phase 0 run 51583634306 passed.

PR #12 is open/draft with the exact formatting correction `47b330753e50b8ad49e2542bd2851a45a89a5877`. Fresh Phase 1/PostgreSQL run 51583965224 and Phase 2 run 51583965230 were queued on that head. The lease lifecycle is **not technically accepted**. It must pass new exact-head CI before owner merge.

Main branch protection and required checks remain disabled; this explains why PR #11 could merge with a red backend workflow. No branch setting was modified.


## Outbox lease/recovery merge and validation gate — 2026-12-24

PR #11 merged at 12:20:23 UTC with head `21709a663c31ea80c5f259eceb9875ae3adb3991`, merge commit `11ae270bb7af1fe2e546041cb2571289684b260e`. Both backend workflows compiled and passed Ruff lint but failed Ruff format, so unit/contract tests and PostgreSQL migration/lease integration tests were skipped. Phase 0 run 51583634306 passed.

PR #12 merged at 12:22:18 UTC with head `47b330753e50b8ad49e2542bd2851a45a89a5877`, merge commit `a83f9ce64e3510085d04a1bc927ee4a1e4a5b815`. Its backend workflows again failed Ruff format, now narrowed to one extra blank line before `_seed_outbox_item`; tests and migration steps were skipped.

PR #13 is the current draft validation follow-up. Its head at PR creation was `79c4ea474cdd22ba424f067e14ad786a9bedcd5a`; it contains the final blank-line correction plus documentation reconciliation. The current docs commit will advance that head again, and fresh CI must be recorded against the final resulting head. Do not accept the lease lifecycle until PostgreSQL lease/recovery tests, Phase 2 and Phase 0 Ubuntu/Windows all pass.


## Outbox lease/recovery validation — exact-head CI passed — 2026-12-24

PR #13 exact head `89aacbaf7d5cd7b71219a1ff2c1d10a487091ff7` passed the full check matrix:
- Phase 1/PostgreSQL run [51584572129](https://github.com/Praneeth0910/RelayX/actions/runs/51584572129): compile, Ruff lint/format, fresh PostgreSQL 16 migration, repeat-upgrade, Alembic head, RLS and patch check all passed; **82 tests passed**, one warning.
- Phase 2 run [51584572121](https://github.com/Praneeth0910/RelayX/actions/runs/51584572121): compile, Ruff lint/format, patch check; **69 tests passed**, one warning.
- Phase 0 run [51584572131](https://github.com/Praneeth0910/RelayX/actions/runs/51584572131): Ubuntu and Windows offline suites passed.

The outbox lease/recovery implementation is ready for owner review. PR #13 remains open; it has not been merged. Do not enable a consumer or external side effect until the owner accepts this PR and the later consumer's idempotency/fencing contract is separately reviewed.


## Provider-contract evidence gate — 2026-12-24

The internal Phase 2B persistence and outbox lease/recovery increments are accepted, merged and CI-validated. Public Delhivery B2C documentation has been reviewed, but it does not establish all account-specific contracts required to enable the source adapters. See [Phase 2B provider-contract evidence report](phase-2b-provider-contract-evidence.md).

A material interface mismatch needs owner confirmation: the repository's local TMS spec describes a CloudFront base URL, Bearer authentication and page-number NDR read feed; the public Delhivery B2C NDR page describes an asynchronous action API returning a UPL ID, while the public webhook page describes AWB-level shipment scan push. The CloudFront service may be an intentional proxy or sandbox wrapper; this must be confirmed rather than guessed.

**Current disposition:** no webhook receiver, poller or secret resolver is enabled. Provider authentication, tenant binding, delivery/replay semantics, stable event identity, NDR read-source/feed and polling completeness remain BLOCKED pending account-specific documentation from the Delhivery POC. No live calls, credentials, webhook registration, customer messages or TMS writes were used.


## Supplied Dellivery pilot pack v1.1 — evaluation work started

The supplied ZIP is now the working source for the hackathon contract and data. It contains 2,000 NDR records and 300 labelled customer conversations. The local auditor validates unique NDR IDs/AWBs and conversation IDs, required fields, all nine gold outcome classes, and the 11 cases with an intentionally invalid pincode that must be rejected before the corrected address is written.

The raw ZIP and extracted customer turns are not committed. The evaluator emits aggregate distributions and case IDs/failure codes only. Provider-specific behaviour is grounded in the supplied brief, kickoff transcript and existing repository sandbox observations; unresolved webhook semantics are not a reason to block polling-based development because the kickoff explicitly warns that webhook deliveries can be dropped.


## NDR polling runner — hackathon pack implementation — 24 Dec 2026

PR [#17 — full-sweep NDR polling runner](https://github.com/Praneeth0910/RelayX/pull/17) adds a read-only orchestration layer over the supplied page-number feed. It defaults to 50 records per page, follows next_page, validates the supplied NDR ID and timezone-aware attempt timestamp before handing a row to the tenant-scoped ingestion callback, and returns aggregate counters only.

Every run starts at page one. This is intentional because the kickoff says webhook deliveries may be dropped and the supplied interface does not define a stable snapshot cursor. Repeated observations must be deduplicated by the already-merged ingestion service. This full-sweep strategy is a recovery mechanism, not a claim of lossless completeness when the underlying page set changes during a scan.

The callback owns shipment matching, tenant RLS transaction, fingerprint/key resolution, record_ndr_event, and commit. A callback or pagination failure aborts the run; a partially completed run must be retried as a full sweep. No raw provider record is logged or persisted by the poll runner. No scheduler, live credential resolver, webhook receiver, customer messaging or TMS write is enabled by this increment.


## Tenant-scoped NDR ingestion callback — implementation increment — 24 Dec 2026

PR #19 adds the local bridge from the page-number poll runner into the accepted Phase 2B persistence core:
- Tenant-domain-separated HMAC-SHA256 for AWB lookup, using a trusted injected SecretStr key; no plaintext AWB is stored by this adapter.
- Shipment resolution is restricted to tenant_id + awb_lookup_hmac under transaction-local PostgreSQL RLS.
- A canonical fallback fingerprint is built from the opaque AWB lookup token, reason code, attempt number and timezone-aware attempted_at. The current provider ndr_id is intentionally not stored as external_ndr_id until its cross-source stability is verified.
- Each callback runs one DB transaction, sets the supplied trusted tenant context, writes through record_ndr_event, and returns only ACCEPTED/DUPLICATE/CONFLICT/UNMATCHED after commit.
- Key material is provided through a TenantNdrKeyResolver interface; no plaintext/global environment fallback or fake secret-manager implementation is added.

The poll runner now admits records when fallback identity fields (attempt number + timezone-aware attempted_at) are present. It does not require ndr_id, because ADR-007's HMAC fallback is the current identity path while cross-source ndr_id stability remains unverified.

This does not implement secret-manager/KMS integration, shipment provisioning/reindexing, a scheduler, shared per-key rate limiting, durable poll cursor, or production activation. The full-sweep page-number strategy remains a bounded reconciliation approach, not a lossless completeness guarantee. No live TMS calls, customer messages or writes are performed.


## Per-tenant poll composition — implementation increment — 24 Dec 2026

PR #21 adds poll_tenant_ndr_feed, a one-invocation composition entry point that accepts a pre-authenticated read-only TMS page reader, a trusted tenant UUID, a session factory and the injected tenant NDR key resolver. It constructs the transaction-owning ingestion callback and passes it into the existing full-sweep poll runner.

This closes the code-wiring gap between read pagination and durable per-record ingestion for tenants whose Shipment rows are already provisioned with the matching AWB HMAC. It deliberately does not:
- resolve Tenant.tms_secret_ref or instantiate a client from credentials;
- provision shipments or encrypt/store raw AWBs;
- schedule repeated polls, provide a shared rate limiter or single-poller lease;
- claim lossless pagination while the source pages are mutating;
- start an outbox consumer, conversation, customer message or TMS write.

The new PostgreSQL integration case injects a fake page reader and fake key resolver, then proves that two repeated page observations produce one NDR event, two source receipts and one ingestion outbox item. This is an integration test of the database pipeline, not a live Delhivery call.

## ADR-008 — tenant key custody and shipment bootstrap — 24 Dec 2026

PR #22 records the open security/deployment decisions required before concrete secret resolution or shipment provisioning. It separates the TMS API token, AWB encryption DEK, AWB lookup HMAC key, NDR fingerprint keyring and future webhook signing key. No concrete cloud secret manager or KMS provider is selected.

The current callback remains usable only for Shipment rows already provisioned with a matching tenant AWB HMAC. `Shipment.awb_ciphertext` has no approved encryption writer yet; the AWB lookup HMAC has no key-version column, so the current lookup key must remain stable until a reindex strategy is reviewed.

Production poll activation remains gated on selected secret-manager/KMS integration, secure shipment bootstrap, bounded feed reconciliation, shared per-key throttling and a single-active-poller lease.

---

## 2026-12-24 implementation update — code-first lifecycle slice

- Baseline before implementation: `main` at `d0e17e22134a5a4d9bd7c529288cc2a9c7f08e8c`; PR #22 merged, no open PRs observed.
- Added canonical Python lifecycle enums and pure conversation/action transition guards.
- Added recovery classification with explicit provider-evidence requirements. Unknown results enter `UNKNOWN_OUTCOME`; transport failures, malformed 2xx responses, 5xx, redirects and non-proven 4xx/429 outcomes are treated conservatively.
- Added fail-closed write controls: dry-run, global enablement, tenant enablement and action-type allowlist.
- Runtime defaults: `TMS_WRITES_ENABLED=false`, `TMS_DRY_RUN=true`.
- The existing read-only `TmsClient` remains unchanged; no outbound write network call is enabled by this slice.
- This is a pure domain/policy slice, not yet a database-backed dispatcher. Action persistence, one-shot permits, leases/fencing, endpoint write adapters, reconciliation worker wiring and full PII integration remain subsequent work.
- Tests were added for status vocabulary alignment, state transitions, safe retry evidence, response classification, reconciliation and write-control defaults. Exact CI results will be attached to the PR after workflows complete.

---

## 2026-12-24 implementation update — PR #23 merged; Phase 3A underway

- PR #23 merged into `main` at `945c937d4e673a9a131de94cd785de7d076b98e7`.
- Merged implementation includes canonical domain enums, conversation/action transition guards, recovery classification, fail-closed write controls, and tests.
- Current feature branch: `feat/guarded-tms-write-adapter`.
- Phase 3A adds a separate HTTP write adapter for the five documented local TMS endpoints. It performs one attempt per call, shares the process-local per-key budget with the read client, validates action-specific acknowledgements, and sends ambiguous outcomes to reconciliation.
- Runtime defaults remain `TMS_WRITES_ENABLED=false` and `TMS_DRY_RUN=true`; tenant permission and action-type allowlisting are also mandatory. No live request is issued by tests.
- The adapter is not a dispatcher. Durable claim/permit/lease/fencing transactions, outbox worker, authorization/consent integration, and reconciliation worker remain pending.
- CI/test results for the exact PR #24 head will be recorded after GitHub checks run.
## PR #24 validation note

PR #24 merged at `7918814a03f1ceded9660d3c2532b9e2d7167904` from tested head `91b6732cfb911fb4d1335b7813bc3c99d233f16f`.

- Offline proxy tests: Ubuntu **PASS**, Windows **PASS**.
- Backend foundation / PostgreSQL job: **FAILED at Ruff lint** before tests.
- Read-only TMS contract/fault job: **FAILED at Ruff lint** before tests.
- The reported causes were import sorting (`I001`) and `UP035` in the recovery registry; no behavioral test failure was reported because the affected jobs did not reach their test steps.
- PR #25 carries import-only corrections. Full backend/contract test status remains unverified until those checks run against the corrected head.
## PR #26 follow-up — final third-party import grouping

PR #25's second CI run narrowed the remaining backend Ruff failures to two `I001` findings: `pydantic` was still placed after RelayX first-party imports in the TMS writer and its contract test. PR #26 moves those imports into the third-party block. The correction changes no behavior. Exact-head CI for PR #26 is the acceptance gate.
## Phase 3B implementation checkpoint — 2026-12-24

- **Base:** `main` at `f7a7bca355b0a6d0f783d6a831e7892cf575d654`.
- **Single phase branch:** `phase/3b-durable-action-dispatcher`.
- **Schema:** new Alembic revision `0003_action_dispatch_runtime` adds optimistic `actions.version`, binds a dispatch permit to its exact outbox row and action version, and adds unique/composite constraints for one permit per outbox item and same-action linkage.
- **Runtime:** action intent/outbox atomic enqueue, idempotency-key deduplication, accepted ADR-002 conflict matrix, shipment-level serialization, `FOR UPDATE SKIP LOCKED` claim, STARTED attempt + one-shot permit, commit-before-network worker, fenced outcome persistence, expired-permit recovery, and explicit human-authorized same-key retry.
- **Safety:** the existing TMS read client remains GET-only; the separate writer still requires runtime/global, tenant and action allowlist gates. No live network write is enabled or exercised by integration tests.
- **Reconciliation limitation:** the current local read contract does not establish fresh correlated lookup evidence for every action. Expired ambiguous writes therefore become `UNKNOWN_OUTCOME` and are routed to `HUMAN_REVIEW`; no blind retry is implemented.
- **Validation:** PostgreSQL integration tests and model/migration contract tests have been added. They have not yet run on this branch; do not treat the phase as validated until exact-head CI is green.

## Phase 3A CI follow-up

On PR #26 head `ea9262f1fb0f8992aff68a80a768a44e14f93ea9`, Ubuntu and Windows offline proxy jobs passed. Backend/PostgreSQL and TMS contract jobs failed at two Ruff `I001` import-order findings in `write_client.py` and `test_tms_write_client.py`, before test execution. The import-order correction is included in the Phase 3B branch so the consolidated PR can restore the lint gate.
## Phase 3B test expansion — 2026-12-24

Additional tests cover the ADR-002 database conflict gate (an unresolved shipment action blocks a second dispatch), opt-out deduplication per shipment, immutable payload-hash verification before TMS calls, and the prepaid protected payment-link sink. The implementation also serializes same-key Action creation with a transaction-scoped advisory lock and applies consistent outbox/action/attempt row-lock ordering for result recording and lease reaping.

## Phase 3B policy gates — 2026-12-24

Live dispatch now requires agreement from every policy layer: process/global writes enabled, dry-run disabled, the tenant JSONB flag `tms_writes_enabled` literally set to true, the shipment brand's `allowed_actions` list containing the ActionType, and the trusted caller snapshot allowing that same type. The brand allowlist is checked at intent creation and re-read during dispatch/preflight. Empty/default tenant configuration fails closed.

Tests cover tenant and brand database controls overriding an otherwise permissive caller snapshot. The pre-closeout validation state above is superseded by the strict validation checkpoint below.

## Phase 3B accepted and merged — 2026-12-24

**Disposition: ACCEPTED / MERGED by the project owner.**

- PR [#37 — durable action dispatcher](https://github.com/Praneeth0910/RelayX/pull/37) merged at 2026-12-24 17:11:45 UTC.
- Merge commit and current main at this snapshot: `e4af83d8b3343eac1023dfe004fdf24b9340a129`.
- Exact tested PR head: `d83f8280ef546b4c452b348c9f3103291d6c16ed`.
- Phase 0 offline run [51631809020](https://github.com/Praneeth0910/RelayX/actions/runs/51631809020): Ubuntu and Windows passed; 20 loopback-guarded proxy tests per OS, zero failures/errors, and documentation validation passed.
- Phase 1/PostgreSQL run [51631808916](https://github.com/Praneeth0910/RelayX/actions/runs/51631808916): strict compile/Ruff lint/Ruff format, fresh PostgreSQL 16 migration, repeat upgrade, Alembic head, backend/PostgreSQL tests (**220 passed, 1 warning**) and patch check passed.
- Phase 2/TMS run [51631809017](https://github.com/Praneeth0910/RelayX/actions/runs/51631809017): strict compile/Ruff lint/Ruff format, TMS unit/contract tests (**182 passed, 1 warning**) and patch check passed.
- The warnings are the existing Starlette TestClient/httpx deprecation warning.
- No live TMS requests, real shipment writes, webhook registrations, customer messages or provider credentials were used. Runtime write defaults remain disabled and dry-run remains enabled.

The earlier candidate-validation checkpoint below this point has been superseded by the accepted PR merge above. Phase 4 is now authorized to proceed through FORGE using the merged dispatcher; SENTINEL's bounded operator-token verifier and PIXEL M1 remain separate workstreams with their own acceptance gates.
