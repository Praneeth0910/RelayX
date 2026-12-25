# RelayX — Current Engineering Status

**Last updated:** 2026-12-25
**Repository:** [Praneeth0910/RelayX](https://github.com/Praneeth0910/RelayX)
**Current main:** `053504d590b8c13a1ae88c7d87a166ba0bd345e2` (PR #100 migration-test correction merged by the owner).
**Active integration branch:** `phase/5-e2e-vertical-slice` — latest verified head `6bcbd7ab83da1a9e0b0b792a1a0977964b974f98`, 36 commits ahead / 0 behind current main.

This status document contains historical phase notes below. The latest checkpoint and governance sections supersede older snapshots wherever they conflict.

## Latest checkpoint — Phase 5 evaluation/dispatcher + accepted ADR-009 (2026-12-25)

- **Current main:** `053504d590b8c13a1ae88c7d87a166ba0bd345e2`; PR #100 (migration-head assertion correction) was merged by the owner.
- **Shared Phase 5 branch:** `phase/5-e2e-vertical-slice`, verified head `6bcbd7ab83da1a9e0b0b792a1a0977964b974f98`, 36 commits ahead / 0 behind main. Keep all work on this shared branch; no separate implementation PRs.
- **ADR-009 — customer chat suppression/idempotency/delivery safety:** ACCEPTED by the owner and recorded at [ADR-009](adr-009-phase5-customer-chat-suppression-and-idempotency.md). STOP uses a permanent customer-wide suppression record plus stable idempotency; STOP/send share a PostgreSQL lock order; message acceptance is atomic Message+idempotency+Outbox; web-chat display acknowledgement is distinct from queue/TMS state; sessions use 30m idle / 8h absolute expiry; existing timeline is reused. The ADR commit is documentation-only; it does not validate runtime implementation.
- **FORGE evaluation API:** exact competition contract implemented: start `{awb,tms_api_key}` → `{conversation_id,messages:[{text}]}`; turn `{text}` → `{messages:[{text}]}`. Feature flag remains disabled by default. TMS key is request-scoped, SecretStr, not persisted in evaluation sessions, not sent to the interpreter or Action adapter; AWB is redacted before interpreter input.
- **FORGE durable action boundary:** `DurableEvaluationActionDispatcher` now persists a validated proposal transition through tenant RLS, requires `AWAITING_CONFIRMATION`, moves the Conversation to `ACTION_PENDING` atomically with Action+Outbox, and calls the accepted targeted `dispatch_next_action` worker / `TmsActionExecutor`. It returns success only after a stored ACCEPTED Action with matching provider status/date/slot/hash.
- **Action targeting:** `claim_next_action` and `dispatch_next_action` accept an optional exact `outbox_id`; normal worker behavior is unchanged when omitted. Evaluation dispatch therefore cannot accidentally claim another pending tenant Action.
- **Authored tests (not run on this head):** exact evaluation contract, feature flag, no key retention, AWB redaction, proposal persistence failure → 503/no prompt, silent STOP, fake TMS one-write-after-confirmation, PostgreSQL Action/Outbox worker integration, pre-confirmation dispatch rejection, same-key replay and changed-payload conflict.
- **Credential custody blocker:** the adapter is dependency-injected but is not wired by default into `create_app`. ADR-008 is still PROPOSED; a real tenant KMS payload encrypt/decrypt adapter, AWB resolver and tenant-secret-backed TMS writer factory have not been selected/configured. Missing adapters fail closed. No request-provided TMS key is used for writes.
- **SENTINEL blocker:** no new implementation acknowledgement has been posted after FORGE's Phase 5 request in issue #30 comment #8060375135. The shared branch still lacks the complete safe RLS grant bootstrap, 30m idle / 8h absolute session lifecycle, CSRF, durable customer-wide permanent STOP and send-claim serialization, 24h message idempotency and atomic Message+Outbox acceptance. Keep customer chat labelled mock-only.
- **PIXEL:** timeline component now supports an injected typed loader while preview/mock remains the default and retains its synthetic disclosure. Customer chat remains a local preview, not connected to production session/CSRF APIs.
- **Validation:** no push-triggered or PR workflow run/combined status is available for this exact shared head. P1/P2 passing on PR #100 applies only to the narrow migration-head correction; it does not validate this 36-commit Phase 5 branch. Do not claim new tests green.
- **TMS/LLM safety:** no live TMS write, retry, customer message or external LLM invocation was made. Experiment A remains blocked without the required local sandbox credential/evidence; do not implement retry logic before owner acceptance. The 300-case benchmark and privacy/DLP approval remain open.

## Historical checkpoint — Phase 5 fix-forward after PR #97/#98 merges (2026-12-25)

- **Owner approvals:** IDENTITY #72, MESSAGING #73, RECEIPTS #74 and INSIGHTS #75 are explicitly approved design inputs. Their technical compatibility/security findings remain implementation constraints.
- **PR #97:** merged to main at `8bf08eff9a3baa65fbcbf7384346f240b855fe79` before required CI was green.
- **PR #98:** fix-forward PR merged at `be3473b2b903134fc7d61724cafeaf4edce95d74` (tested PR head `97ed5ad1a42b08638b0d7b8420e720f936c95930`) while its P1, P2 and frontend checks were still failing. Neither merge proves Phase 5 acceptance.
- **Exact PR #98 validation:** P0 required-suite detection passed; P1 and P2 failed Ruff `I001` at `backend/app/api/routes/customer_chat.py:3`; frontend failed `react-hooks/set-state-in-effect` at `frontend/components/timeline/case-timeline.tsx:72`. Backend migration/tests, TMS tests, frontend typecheck/unit/build/Playwright were skipped after lint failures.
- **Post-merge main validation:** frontend push workflow `51749416595` repeated the same React-hooks lint error on current main; no successful frontend matrix is recorded.
- **FORGE:** timeline event producers/read route and evaluation/customer-chat scaffolds are present. The customer-chat route is still an in-memory test scaffold, not durable Message+Outbox integration. The evaluation route must be corrected to the supplied competition API contract and must treat `tms_api_key` as ephemeral server-side credential material.
- **PIXEL:** the customer chat and operator timeline remain synthetic/mock preview. API-client/session/CSRF follow-ups are present, but the timeline loading effect still fails ESLint. No real backend customer-chat integration or delivery evidence is proven.
- **SENTINEL:** grant/session migration `0005_customer_grant_sessions.py` is present but reviewed as blocked: wrong RLS GUC (`app.current_tenant_id` rather than `relayx.tenant_id`), missing safe RLS grant bootstrap/composite tenant FK, incomplete idle/absolute expiry, no durable message idempotency and no irreversible STOP/send-claim persistence. PostgreSQL migration tests have not run on this slice because Ruff halted CI.
- **Branch state:** `phase/5-e2e-vertical-slice` was fast-forwarded normally to current main `be3473b2...`; no force update. No open PR is currently the acceptance vehicle. Continue fixes on this shared branch and do not open another PR until the full slice is ready for exact-head validation.
- **TMS retry gate:** no retry loop, retry policy or write-client recovery until Experiment A proves deduplication with exactly one synthetic shipment, upstream success-before-drop, identical key/payload replay and authoritative GET; owner must review/accept evidence. Connected runtime still lacks a TMS sandbox key.
- **STOP/scope gates:** STOP-01..STOP-10 remain blocking. Permanent customer-wide STOP, no re-opt-in and zero post-STOP outbound acknowledgement/reminder/message are mandatory. Synthetic data only; external provider callbacks/receipts, Telegram, external WhatsApp and production TMS/customer effects remain out of scope.

## At a glance — accepted-main checkpoint

| Workstream | Status | Latest verified evidence |
|---|---|---|
| Phase 0 — baseline and offline hardening | ACCEPTED / MERGED | PRs #2–#4; Ubuntu/Windows offline regression checks passed. |
| Phase 1 — backend foundation | ACCEPTED / MERGED | PR #5 and subsequent PostgreSQL suites; migrations, RLS and runtime-role separation established. |
| Phase 2A/2B — TMS read client and durable ingestion | ACCEPTED / MERGED | PRs #6–#13; internal persistence and lease/recovery foundations accepted. Provider-facing polling/webhooks remain gated. |
| Phase 3A/3B — guarded writer and durable dispatcher | ACCEPTED / MERGED | PRs #24/#26 and #37; writes remain disabled by default and ambiguous outcomes fail closed. |
| API v1 contract | OWNER-APPROVED / MERGED AS DOCUMENTATION | PR #38 and Phase 4 reconciliation; each runtime route retains an individual implementation/acceptance gate. |
| SENTINEL — operator auth and operator-request idempotency | ACCEPTED / MERGED | PRs #40 and #61; provider-neutral access-token verifier is disabled until configured; operator idempotency uses a separate HMAC secret. |
| SENTINEL — stable required PR gate (P1) | ACCEPTED / MERGED; OWNER ENFORCEMENT PENDING | PR #62; exact-head stable `RelayX / required-pr-gate` passed. Main ruleset still needs owner configuration. |
| FORGE — Phase 4 pure conversation core | ACCEPTED / MERGED | PR #44; exact-head Phase 0/1/2 passed. |
| FORGE — read-only operator brand APIs | ACCEPTED / MERGED | PR #48; tenant-scoped `brand:read` list/detail endpoints. |
| FORGE — human ownership service and Action guards | ACCEPTED / MERGED | PR #49; row-locked tenant-scoped takeover/release primitives. |
| FORGE — same-shipment dispatch contention proof | ACCEPTED / MERGED | PR #60; independent PostgreSQL workers prove one in-flight claim/permit per shipment. |
| FORGE — operator takeover/release HTTP routes | ACCEPTED / MERGED | PR #65 merged at `8fda9219353a9b9fe55be324d8eed6a3d935da1d`, tested head `226d29d0a7e23421436614125496e40a0c90c20c`. Exact PR Phase 0 #51725583505 (Ubuntu/Windows), Phase 1 #51725583549 (411 passed, 1 warning), Phase 2 #51725583485 (336 passed, 10 PostgreSQL-only skips, 1 warning) and stable required gate #51725583481 all passed. |
| FORGE — operator conversation detail GET | ACCEPTED / MERGED | PR #68 merged at `e62ee5da05f0d99d1306447449fe4a185736ef2f`, final tested head `bb104f34ea958a2ba78b6937c3c9d1bec51741d4`. Exact PR Phase 1/PostgreSQL #51731143463 passed (417 passed, 1 warning), Phase 2 #51731143854 passed (336 passed, 10 PostgreSQL-only skips, 1 warning), and stable required gate #51731143437 passed. Includes bounded, redacted transcript pagination, tenant-safe 404 and audit-subject-redaction regression. |
| SENTINEL — conversation graph RLS read-isolation matrix | ACCEPTED / MERGED | PR #69 merged at current main `9323e712cbe960bd631155e2c3c9d1bec51741d4`, tested head `7185127b03dff674ae599f4e854186bc80000254`. Exact PR Phase 1/PostgreSQL #51730891932 passed (414 passed, 1 warning; all 3 new RLS tests passed), Phase 2 #51730891893 passed (336 passed, 10 PostgreSQL-only skips, 1 warning), and stable required gate #51730891911 passed. Test-only; no migration or RLS policy change. |
| SENTINEL — P7 deployment/observability boundaries | DOCUMENTATION ACCEPTED / MERGED; IMPLEMENTATION NOT STARTED | PR #63 merged at `ca23580a8255a4241c248e6b6fe4cafe5cffd9aa`. Design only; no scheduler, worker, Compose service or provider activation. |
| PIXEL M1 — frontend foundation | ACCEPTED / MERGED | PR #53; post-merge npm ci, audit, lint, typecheck, 9 unit tests, production build and 18 Playwright tests passed. Disconnected foundation only. |
| PIXEL M2 — synthetic operator conversation workspace | ACCEPTED / MERGED; BROWSER QA GREEN | PR #89 implementation, PR #90 and #91 Playwright corrections; exact-head Frontend Validation #51741649354 and stable aggregate gate #51741649327 passed. Synthetic/disconnected only; no live API/session integration. |
| IDENTITY — customer access/session contract | OWNER-APPROVED DESIGN INPUT | PR #72; owner-approved design. Phase 5 uses the narrower one-time link/session decision in #96; runtime grant/session work remains in progress. |
| MESSAGING — message delivery/idempotency/consent contract | OWNER-APPROVED DESIGN INPUT | PR #73; owner-approved design. Phase 5 applies 24h message idempotency, customer-wide permanent STOP and the own-web-chat scope; persistence/runtime is pending. |
| RECEIPTS — provider receipt contract | OWNER-APPROVED DESIGN INPUT; DEFERRED IN PHASE 5 | PR #74; approved design. External provider callbacks, receipt ledger and webhook integrations remain out of Phase 5 scope. |
| INSIGHTS — timeline/metrics contract | OWNER-APPROVED DESIGN INPUT | PR #75; approved design. Phase 5 implements only the event persistence/read path and metric definitions needed for the vertical slice; SENTINEL/FORGE work is pending. |
| Phase 4 — conversation and operator integration | CORE ACCEPTED; CONTRACT SET OWNER-APPROVED | Core/operator APIs #68–#69 accepted. The four design inputs #72–#75 are owner-approved; runtime capabilities are implemented only through the separately gated Phase 5 slice. |
| Phase 5 — end-to-end orchestration | IN PROGRESS — SINGLE SHARED BRANCH; NO FINAL PR | Main `053504d5...`; shared branch `phase/5-e2e-vertical-slice` is 32 ahead / 0 behind as of `7f7dba4e...`. Exact evaluation API and durable reattempt adapter/tests are authored but not run on this head. Customer session/CSRF/Message+Outbox/STOP persistence remains incomplete; real KMS/tenant-secret wiring remains blocked by ADR-008. |
| Phase 6 — operations console | INCOMPLETE | PIXEL M1 and synthetic-only M2 workspace are merged; M2's exact-head frontend validation and desktop/tablet/mobile Playwright passed. Live API/session integration, broader console scope and Phase 6 acceptance remain outstanding. |
| Phase 7 — evaluation, security and hardening | INCOMPLETE | Pilot-pack runtime evaluation, adversarial/privacy/load thresholds and security acceptance remain outstanding. |
| Phase 8 — deployment and competition readiness | INCOMPLETE | PR #63 is design-only. No deployed worker/scheduler/observability stack or polling activation exists. |
| Live TMS experiments | EXPERIMENT A ONLY; NOT RUN / BLOCKED ON LOCAL PREREQUISITES | Exactly one synthetic shipment is authorized for the dedup proof; B/C are not authorized. No TMS retry code before owner acceptance of Experiment A evidence. |

## Current governance and safety gates

- Phase 4 proposals #72–#75 are owner-approved design inputs; their source-backed compatibility and security findings remain implementation constraints.
- PR #97 and PR #98 have both been merged to main before required CI passed. Treat them as early merges, not acceptance. Do not open another PR until the exact final slice is validated.
- The shared branch `phase/5-e2e-vertical-slice` is based on current main `053504d590b8c13a1ae88c7d87a166ba0bd345e2` and is 32 commits ahead / 0 behind at head `7f7dba4eca2c97114d85ca7703737b84c633f930`. All continued Phase 5 changes stay on this branch; no agent-specific PRs or self-merge.
- PR #98 P1/P2 failed at Ruff `I001` in `backend/app/api/routes/customer_chat.py:3`; frontend failed at `react-hooks/set-state-in-effect` in `frontend/components/timeline/case-timeline.tsx:72`. The jobs skipped migrations, backend tests, frontend typecheck, unit tests, build and Playwright.
- The competition evaluation API contract is fixed by the supplied master prompt: start request `{awb,tms_api_key}` → `{conversation_id,messages:[{text}]}`; turn request `{text}` → `{messages:[{text}]}`. Keep eval endpoints disabled by default; key is ephemeral and must never be stored/logged/traced/echoed or sent to an LLM.
- SENTINEL must fix migration 0005 to canonical `relayx.tenant_id`, provide RLS-safe token-digest grant lookup and tenant-composite FK, enforce 30m idle/8h absolute session lifetime, and add durable customer-wide irreversible STOP + 24h idempotency/send-claim serialization with PostgreSQL tests.
- FORGE must replace the in-memory customer-chat scaffold with real persisted grant/session, Message+Outbox and STOP policy only after SENTINEL's interfaces are available. STOP acknowledgement remains internal-only; STOP-09 requires no outbound message.
- PIXEL must resolve frontend lint before typecheck/unit/build/Playwright can run; retain the synthetic preview disclosure until actual backend integration and evidence exist.
- STOP-01 through STOP-10 remain mandatory. STOP is permanent across shipments; no re-opt-in and no acknowledgement/reminder/message after STOP. A send already in flight cannot be recalled.
- TMS Experiment A is the only authorized sandbox write experiment. Exactly one synthetic shipment; prove upstream success before proxy drop, replay identical key/payload within the approved bound, then verify through authoritative GET. If local credentials/endpoints are absent, mark BLOCKED. No retry code before owner acceptance.
- No production TMS effects, real customer data/messages, provider receipt callbacks/ledger, Telegram or external WhatsApp integration in this slice.
- Last observed repository metadata showed `main.protected=false`; owner must configure and verify required checks/ruleset. Do not assume merge protection is active.

## Phase 5 workstream coordination

| Workstream | Current evidence | Immediate next action |
|---|---|---|
| FORGE #27 | Eval route, timeline read/write and an in-memory customer-chat scaffold are present. Eval route has a critical required-payload mismatch. Ruff still fails on customer_chat.py import grouping. | Fix Ruff; add exact competition-contract tests; inject ephemeral server-side TMS client; maintain key redaction; replace in-memory chat with persisted Message+Outbox/STOP path after SENTINEL contract. |
| PIXEL #28 | Customer chat and timeline UI remain mock/synthetic. Session client has CSRF/idempotency headers. ESLint fails on synchronous loading/error state updates inside timeline useEffect. | Fix state lifecycle without disabling lint; rerun typecheck, unit tests, production build and Playwright; integrate only against finalized backend contract. |
| SENTINEL #30 | Migration 0005 and grant/session models exist but RLS GUC/bootstrap/composite FK/session expiry/permanent STOP/idempotency remain unresolved and untested on PostgreSQL. | Fix migration/persistence design, publish exact ORM/helper interfaces, and prove RLS, grant exchange, session expiry, STOP/send race and idempotency in PostgreSQL. Reuse ShipmentTimelineEvent. |
| Orchestrator / Agent Tower #32 | Early merges #97/#98 and exact CI blockers recorded; branch fast-forwarded normally to main. | Enforce shared-branch workflow; monitor owner/workstream responses and fix commits; trigger final exact-head validation after fixes; prepare one consolidated PR only when complete. |

## Phase 5 execution order

1. **Restore CI first:** fix the remaining Ruff import ordering and React-hooks setState lint error. Re-run lint on the latest shared head.
2. **Correct the evaluation contract:** add exact request/response contract tests; provide the injected TMS/read-client boundary; keep the supplied key ephemeral and redacted; do not introduce a parallel dispatcher or bypass explicit confirmation.
3. **Complete persistence:** SENTINEL fixes RLS GUC/bootstrap/composite FK/session lifetime, permanent STOP and durable message idempotency; run fresh/repeated PostgreSQL migration, tenant isolation and STOP/send race tests.
4. **Replace chat scaffold:** FORGE implements DB-backed grant/session and atomic Message+Outbox flow, CSRF verification and STOP suppression; preserve one-shot/HUMAN_REVIEW ambiguous TMS behavior.
5. **Integrate frontend:** PIXEL consumes the finalized API and timeline response schema; prove unit/build/Playwright and retain explicit unknown/no-evidence behavior.
6. **Sandbox dedup proof:** reconcile stale harness and run only Experiment A with one synthetic shipment; if credentials/endpoints are unavailable, report BLOCKED. Retry implementation remains prohibited.
7. **Closeout:** run STOP-01..10, migrations/RLS, backend/TMS, frontend, privacy and required-gate suites on one exact shared head. Only then mark ready and open one consolidated PR; owner reviews and merges.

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
