# RelayX — Current Engineering Status

**Last updated:** 2026-12-24
**Repository:** [Praneeth0910/RelayX](https://github.com/Praneeth0910/RelayX)

## Latest mainline change — 2026-12-24 23:23 IST

- SENTINEL PR [#40](https://github.com/Praneeth0910/RelayX/pull/40) was merged by the project owner at 2026-12-24 17:51:42 UTC. New accepted `main`: `02029fcead47221b5d50f7afd474b23d3f25ae79`.
- Exact PR-head acceptance on `5b8eaf7624f93b70974a1ab1a21cb62d5cc69bd3`: Phase 0 offline Ubuntu/Windows passed ([#51638014026](https://github.com/Praneeth0910/RelayX/actions/runs/51638014026)); Phase 1/PostgreSQL passed **275 tests, 1 warning** ([#51638013973](https://github.com/Praneeth0910/RelayX/actions/runs/51638013973)); Phase 2/TMS passed **237 tests, 1 warning** ([#51638013949](https://github.com/Praneeth0910/RelayX/actions/runs/51638013949)). PyJWT 2.14.0 redirect/key-rotation regression, compile, Ruff lint/format, migrations/integration/TMS tests and final patch checks passed.
- `.github/workflows/frontend-validation.yml` is now on `main`. The next handoff is for PIXEL to sync this new main, post its exact source SHA, and generate/commit the lockfile through the reviewed artifact workflow.
- FORGE and PIXEL branches still derive from the previous main. The current compare reports FORGE 62 ahead / 64 behind and PIXEL 13 ahead / 64 behind the new main. Each agent has been instructed to inspect PR #40's changed paths and merge current main normally into its own branch; no blind rebase or force-push.
- The SENTINEL milestone is now ACCEPTED / MERGED. Operator token verification is available as a bounded platform principal, but PR #40 does not provide IdP selection, login/token issuance, browser BFF/cookies or customer grants.
- Orchestrator documentation PR [#41](https://github.com/Praneeth0910/RelayX/pull/41) remains draft and owner-review-only. No code or merge authority was exercised by the orchestrator.

## At a glance — latest live checkpoint 2026-12-24 23:20 IST

| Workstream | Status | Latest evidence |
|---|---|---|
| Phase 0 — baseline and offline hardening | ACCEPTED / MERGED | PRs #2–#4; exact Phase 0 Ubuntu/Windows regression passed on Phase 3B head. |
| Phase 1 — backend foundation | ACCEPTED / MERGED | PR #5; later exact Phase 3B PostgreSQL suite passed (220 tests). |
| Phase 2A/2B — TMS read client and durable ingestion | ACCEPTED / MERGED | PRs #6, #7, #10, #13; read-only TMS and durable ingestion foundations merged. |
| Phase 3A — guarded TMS write adapter | IMPLEMENTED / MERGED | PRs #24 and #26; runtime writes remain fail-closed and disabled by default. |
| Phase 3B — durable action dispatcher | **ACCEPTED / MERGED** | PR #37; exact PR-head Phase 0/1/2 checks passed (220 Phase 1 tests; 182 Phase 2 tests). |
| API v1 shape proposal | OWNER-APPROVED / MERGED AS DOCUMENTATION | PR #38; route shapes/common semantics are approved as a starting contract, not runtime implementation. |
| FORGE Phase 4 — conversation engine | IN PROGRESS / NOT READY FOR REVIEW | Branch `agent/forge-27-conversation-engine`, head `3dcba3fe9505e487d3ee5f4f4b55f1b578ca0bce`, 62 ahead / 0 behind. Pure-core implementation and safety tests are authored; exact-head tests/CI remain NOT RUN. |
| PIXEL M1 — frontend foundation | IN PROGRESS / BLOCKED ON LOCKFILE + CI | Branch `agent/pixel-28-frontend-foundation`, head `c2815be64ad623a033a03e486bdbc488735df220`, 13 ahead / 0 behind. UI and API consumer review are documented; no package lock or exact-head frontend CI. |
| SENTINEL — operator auth, platform security and CI | IN PROGRESS / FINAL-HEAD CHECKS RUNNING | Branch `agent/sentinel-30-platform-security-ci`, head `5b8eaf7624f93b70974a1ab1a21cb62d5cc69bd3`, 63 ahead / 0 behind. Full Phase 1/2 passed on prior head `7ae9b8d...`; reruns on the latest docs-evidence head are running. |
| Phase 5 — end-to-end orchestration | NOT STARTED | Depends on accepted Phase 4 and the required auth/persistence/provider contracts. |
| Phase 6 — operations console | NOT STARTED AS A COMPLETE PRODUCT MILESTONE | PIXEL M1 is only a disconnected foundation; no live operator integration is claimed. |
| Phase 7 — evaluation, security and hardening | NOT STARTED AS A COMPLETE ACCEPTANCE MILESTONE | Existing evaluation scaffolding is not the completed 300-case acceptance run. |
| Phase 8 — deployment and competition readiness | NOT STARTED | Deployment, observability and reproducible end-to-end demo gates remain. |
| Live TMS experiments A/B/C | DEFERRED / UNVERIFIED | No live TMS operation was authorized or used in this sprint. |

## Current coordination and dependency gates

- **Current `main`:** `9a83b8d870e9811de9384ff94cb523c7c235d6d3`. PRs #37, #38 and #39 are merged. No open PRs were found at this checkpoint.
- **FORGE #27:** head `3dcba3fe9505e487d3ee5f4f4b55f1b578ca0bce` (62 ahead / 0 behind). The missing Pydantic `ValidationError` test import is now fixed. Phase 4 remains pure-core: strict schemas, injected LLM boundary, redaction provenance, deterministic multilingual policy, pincode binding, STOP/OPT_OUT suppression and localized templates. The Phase 4 report still says tests/CI are NOT RUN. No customer/operator routes, migrations or provider/TMS calls.
- **PIXEL #28:** head `c2815be64ad623a033a03e486bdbc488735df220` (13 ahead / 0 behind). M1 keeps customer and operations shells separate and disconnected. PIXEL's API consumer review is recorded in [#8041512696](https://github.com/Praneeth0910/RelayX/issues/28#issuecomment-8041512696). Nine unit/component cases and five browser cases are authored, not verified as passing. `frontend/package-lock.json` is absent; `.github/workflows/frontend-validation.yml` is not on `main`. The post-merge artifact handoff remains mandatory.
- **SENTINEL #30:** head `5b8eaf7624f93b70974a1ab1a21cb62d5cc69bd3` (63 ahead / 0 behind). After fixing the trailing whitespace in commit `7ae9b8dcc914d3b5dd39c2ce72619f023618ec25`, Phase 1 [run #51637681870](https://github.com/Praneeth0910/RelayX/actions/runs/51637681870) passed the full suite (**275 passed, 1 warning**) and Phase 2 [run #51637681880](https://github.com/Praneeth0910/RelayX/actions/runs/51637681880) passed (**237 passed, 1 warning**), including final patch checks. SENTINEL then added a docs-only evidence commit `5b8eaf7...`; exact-head reruns [#51637915436](https://github.com/Praneeth0910/RelayX/actions/runs/51637915436) and [#51637915343](https://github.com/Praneeth0910/RelayX/actions/runs/51637915343) are in progress. Do not mark the latest head accepted until both complete successfully.
- **Next dependency:** SENTINEL's consolidated PR must include the frontend validation workflow; after the project owner merges it, SENTINEL must dispatch the lockfile candidate from `main` for PIXEL's exact source head and post the artifact/run metadata directly in #28.
- **Auth/persistence gates:** customer grants/BFF and IdP selection remain outside approved scope. Operator routes must wait for reviewed/accepted operator-principal behavior. Message idempotency, provider delivery receipts, effective consent suppression, human claim/release CAS and a unified timeline service remain unimplemented or migration/service-gated.
- **Safety:** no live TMS writes, customer messages, real shipment changes, webhook registrations or provider side effects were performed. All future action execution remains through the accepted Phase 3B dispatcher with the established policy gates.
- **Owner-requested one-hour sprint:** started 2026-12-24 23:17 IST; checkpoint deadline 2026-12-25 00:17 IST. Its target is to close the current workstream acceptance gates, not to falsely mark the full nine-phase product complete.

## Repository and merge state

- **Current main at start of pilot-pack evaluation work:** `cc1a488025b6319ff76fc67db3806c88aec13d22` (PR #15 provider-contract evidence merge commit).
- **Phase 1:** PR [#5](https://github.com/Praneeth0910/RelayX/pull/5) merged on 2026-12-24.
- **Phase 1 merge commit:** fccdc98d0d8a370cee8e87b2483ae19d807e5da1.
- **Reviewed PR head:** 620bb51ae7fe32b3c31776e51931cda842404f42.
- **Phase 1 verification:** [Phase 1 push CI](https://github.com/Praneeth0910/RelayX/actions/runs/51567414062), [PR CI](https://github.com/Praneeth0910/RelayX/actions/runs/51567421063), [Phase 0 regression CI](https://github.com/Praneeth0910/RelayX/actions/runs/51567421044) — all succeeded.
- **Phase 2A PR:** [#6](https://github.com/Praneeth0910/RelayX/pull/6) merged on 2026-12-24. Merge commit `4910d726f3f2b7335f4f082a02c73d4001462c48` is the main ref and has PR head `67ad00db59b7b3a6971281017f6be0bd2504f1d9` as second parent.
- **Merge-triggered validation:** Phase 2 push [51574000688](https://github.com/Praneeth0910/RelayX/actions/runs/51574000688), Phase 2 PR [51574002529](https://github.com/Praneeth0910/RelayX/actions/runs/51574002529), Phase 1 PR [51574002511](https://github.com/Praneeth0910/RelayX/actions/runs/51574002511), and Phase 0 PR [51574002517](https://github.com/Praneeth0910/RelayX/actions/runs/51574002517) all succeeded. The Phase 2 contract job ran 59 tests with one warning and zero failures.
- **Phase 2B design PR:** [#7](https://github.com/Praneeth0910/RelayX/pull/7) merged on 2026-12-24 at 11:31:41 UTC; merge commit `12f176949e3420c8e4b6f3b78cfbd3e129a3c0b7`.
- **Current implementation branch:** `phase/2b-durable-ingestion-core`, based on that merge commit; code commit before the documentation refresh was `c36b9960e9ae07baae026ccdbb54bcf9b8720b2a`.
- **Phase 2B core PR:** [#8](https://github.com/Praneeth0910/RelayX/pull/8) merged at 11:51:40 UTC; merge commit `5e559456e6ec00a554a82a7d8517841ad55bc949`; merged head `bb05b0d61a0be5163f836f424cc78b637d140b00`.
- **Validation PR:** [#9](https://github.com/Praneeth0910/RelayX/pull/9) merged at 12:00:26 UTC with head `2a575daaacaf8be7468302d7d121f8ffc12d1a79`; lint passed but formatting failed.
- **Final format follow-up:** [PR #10](https://github.com/Praneeth0910/RelayX/pull/10), open/draft, exact head `b7a3c536ec7de3febae10c37b498023dc7bfafc4`; fresh Phase 1/PostgreSQL and Phase 2 runs `51580744544` and `51580744554` are queued.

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
