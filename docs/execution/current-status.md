# RelayX — Current Engineering Status

**Last updated:** 2026-12-25 (live checkpoint after Phase 5 formatting handoff)
**Repository:** [Praneeth0910/RelayX](https://github.com/Praneeth0910/RelayX)
**Accepted main:** `053504d590b8c13a1ae88c7d87a166ba0bd345e2` (PR #100 merged).
**Active integration branch:** `phase/5-e2e-vertical-slice` — latest repository comparison: 101 commits ahead / 0 behind accepted main. Last exact frontend validation checkpoint: `62e1bdb2a85d89d13c2cac28e1edf107809ca0fb`; documentation checkpoint `34f30ead7a7dd91520d8b8b87b6b35c9d6aa5b89` triggered fresh CI.

This document's latest checkpoint supersedes older status snapshots below. Historical phase reports are retained as historical evidence, not as a description of current branch state.

## Latest checkpoint — Phase 5 vertical slice / ADR-009 (2026-12-25 14:16 IST)

- **Phase status:** IN PROGRESS / NOT ACCEPTED. The owner approved ADR-009 and the Phase 5 implementation plan in issue #96. All Phase 5 implementation stays on the single shared branch. No agent-specific implementation PRs, no self-merges, and one consolidated PR only after the complete acceptance matrix and exact-head checks pass.
- **Current branch contents:** the shared tree includes the owner-authorized initial 0007 customer-chat persistence schema/models; customer-chat API/service work; session/CSRF and render-ack frontend work; evaluation-route work; and FORGE's versioned customer-message HMAC key-digest contract. The presence of scaffolding or schema does not establish a working runtime path.
- **ADR-009 — ACCEPTED:** permanent append-only customer-wide STOP suppression keyed by `(tenant_id, customer_reference_id)`; STOP/send share the `CustomerReference → Message/OutboxEvent` lock order; message acceptance is atomically persisted with 24-hour idempotency and Outbox; immutable original acceptance replay; render acknowledgement is separate from queue acceptance; customer sessions have 30-minute idle / 8-hour absolute expiry; and the existing `ShipmentTimelineEvent` is reused.
- **FORGE (#27):** the customer-chat service/router and typed contracts are present, with the route deliberately unmounted/fail-closed pending SENTINEL's trusted provider and persistence implementations. Commit `d22040700801c2dd789efc26f69af76623edc272` adds a domain-separated, versioned HMAC idempotency-key digester. Remaining work includes transaction-backed service integration, explicit confirmation before Action creation, dispatcher-only TMS writes, durable STOP/Outbox semantics, timeline producers and exact API/error examples.
- **SENTINEL (#30):** migration 0007 and the initial suppression/idempotency/session fields exist, including owner-authored migration corrections. The runtime grant/session/CSRF provider, digest-only forced-RLS bootstrap, transaction-backed customer-chat persistence, customer-first lock/claim/cancel methods and PostgreSQL STOP-01..10/RLS/race tests remain unverified or incomplete. Do not describe 0007 as PostgreSQL-validated until the migration and tests run successfully on the exact shared head.
- **PIXEL (#28):** current frontend workstream owns `frontend/**`; the customer page remains explicitly LOCAL MOCK with synthetic data and no live customer/TMS calls. The API client keeps CSRF/session data in memory, preserves stable message idempotency through CSRF/session recovery, and sends render ACK only after an outbound bubble is rendered. Frontend Validation run `51758264724` (#56) passed install/audit, ESLint, TypeScript, unit/component tests, production build and desktop/tablet/mobile Playwright on source head `62e1bdb2...`. A second run `51758446956` (#58) passed the same complete frontend matrix on documentation checkpoint `34f30ead...`; no frontend change occurred in the subsequent formatter commits reported below. Earlier failure #51757401293 is superseded by these green runs.
- **Backend validation:** P1 run `51758447006` and P2 run `51758446974` on documentation checkpoint `34f30ead...` failed at Ruff format before Alembic, PostgreSQL or TMS/unit tests. The 12-file format finding was reduced by reported commits `9e3e5dea...`, `3cbf0577...` (eight FORGE paths) and `795e2bc5...` (two DB-owned paths). The two remaining unformatted evaluation-owned files are `backend/app/api/routes/evaluation.py` and `backend/tests/unit/test_evaluation_routes.py`; FORGE/evaluation owner must format these, then rerun P1/P2 on the resulting exact branch head. No PostgreSQL migration/runtime pass is established.
- **PR #101:** separate branch `fix/eval-contract-and-llm`, head `0d0c21e61d464c22d010b26e368da5fd11c61ba9`, targets `main` and remains open. P1 and P2 fail at Ruff format; the required gate fails and skips Frontend/P0/platform. The diff also has blocking design issues: direct TMS writes from eval routes, no explicit customer confirmation, process-local STOP, request TMS-key retention, no authoritative shipment-GET reconciliation, incomplete payload-conflict idempotency, and no evidence-backed LLM provider selection. Findings are recorded in the PR conversation. Do not merge this as a separate Phase 5 delivery or copy its direct-write path into the shared branch.
- **Offline validation:** run `51758446953` executed all 20 offline proxy tests successfully on Ubuntu and Windows, but both jobs failed the final `git diff --check`: this status file had trailing spaces on lines 3–5 (corrected in this checkpoint), and `backend/app/db/models.py:1071` has one new blank line at EOF (still requires the DB owner to remove). Rerun P0 after the DB EOF correction.
- **TMS/LLM safety:** no production TMS effects or real customer messages are authorized. Keep ambiguous TMS retry disabled until the specifically authorized Experiment A proves same-key/same-payload sandbox deduplication after a post-commit response drop, followed by authoritative shipment GET, and the owner accepts the evidence. The 300-case LLM benchmark and PII-redaction evidence are still required before a provider is selected.

## At a glance — current phase disposition

| Workstream | Status | Current evidence |
|---|---|---|
| Phase 0 — offline baseline | ACCEPTED / MERGED | Existing Ubuntu/Windows offline checks accepted. |
| Phase 1 — backend foundation | ACCEPTED / MERGED | PostgreSQL schema, tenant RLS and runtime-role baseline accepted. |
| Phase 2 — TMS read client / ingestion | ACCEPTED / MERGED | Read-only client and ingestion foundations accepted; provider-facing activation remains gated. |
| Phase 3 — durable TMS writer / dispatcher | ACCEPTED / MERGED | Phase 3B Action/Outbox dispatcher is the only approved TMS write path. |
| Phase 4 — conversation/operator contracts | CORE ACCEPTED; DESIGN INPUTS OWNER-APPROVED | Runtime capabilities proceed only through the gated Phase 5 slice. |
| Phase 5 — end-to-end customer-chat vertical slice | **IN PROGRESS — SINGLE SHARED BRANCH; NO FINAL PR** | Branch is 101 ahead / 0 behind at latest comparison. Frontend complete matrix green on #56 and #58; P1/P2 remain blocked on two evaluation-file Ruff formatting, PostgreSQL runtime tests/providers and STOP/RLS/race coverage. |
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
| FORGE (#27) | Customer-chat service/router and HMAC digest seam are authored; eight backend-owned files were formatted in commits `9e3e5dea...` and `3cbf0577...`. | Format the remaining evaluation-owned `evaluation.py` and `test_evaluation_routes.py`; settle `CLAIMED` vs UI `AVAILABLE`; complete explicit confirmation, dispatcher-only Actions, timeline contract and provider integration. |
| PIXEL (#28) | Full Frontend Validation is green on #56 (`51758264724`) and #58 (`51758446956`), including desktop/tablet/mobile Playwright. | Preserve mock-only disclosure; integrate only after trusted backend providers/persistence pass. Render ACK stays post-render and idempotent. |
| SENTINEL (#30) | Initial migration 0007/schema exists; DB-owned Ruff formatting was committed as `795e2bc5...`. Runtime providers and PostgreSQL acceptance evidence remain incomplete. | Remove the `models.py:1071` extra EOF blank line; implement trusted digest-only grant/session/CSRF providers, transaction-backed persistence, customer lock/claim/cancel and PostgreSQL STOP/RLS/race tests. |
| Integration lead / Agent Tower (#32) | Latest owner-side requests and evidence are recorded in #27/#28/#30/#96; no specialist-authored implementation acknowledgement was visible at this checkpoint. | Obtain each specialist's concrete acknowledgement and exact shared-branch commit/test evidence; independently review integration and trigger the final exact-head matrix. |

## Phase 5 execution order

1. **Frontend baseline:** complete matrix is green on #56/#58. Keep regression coverage and local mock-only behavior; no further copy change is needed unless a new failure appears.
2. **Restore base CI gates:** FORGE formats the two evaluation-owned files; SENTINEL removes the DB model EOF blank line; rerun P0/P1/P2 and verify the new exact head reaches Alembic and PostgreSQL tests.
3. **SENTINEL persistence:** finish trusted session/grant/CSRF providers and transaction-backed Message+Idempotency+Outbox, STOP and render-ACK persistence; validate migration 0007 and STOP-01..10 against PostgreSQL/RLS.
4. **FORGE service integration:** wire published persistence contracts, explicit customer confirmation, deterministic multilingual STOP, dispatcher-only Action/Outbox, and append-only timeline. Clarify `CLAIMED` vs `AVAILABLE`; keep routes fail-closed until trusted providers exist.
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
