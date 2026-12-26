# SENTINEL — 24-Hour RelayX Completion Playbook

**Role:** Database/persistence, tenant isolation, runtime security, secrets/configuration, CI/platform, deployment/observability and evaluation infrastructure.  
**Canonical coordination:** RelayX Control Tower issue **TBD-24H** (the new issue created for this sprint; all progress, questions, blockers and cross-agent coordination go there).  
**Sprint window:** 2026-12-26 14:12 IST → 2026-12-27 14:12 IST.  
**Execution baseline:** `main` at `e57e9c5fc3501bef3dbed6b07056176d18f69815` (includes PR #140's least-privilege monitor permission correction). Refresh main before every new branch.

> **Non-negotiable:** the deadline is not a waiver of tenant isolation, STOP invariants, key separation, privacy, PostgreSQL evidence, rollback or owner approval. Distinguish local/dev acceptance from production security. No secret-manager/cloud choice may be invented.

---

## 1. Mission and ownership

Make RelayX's runtime, DB and platform boundaries dependable enough for FORGE's M3 fake-executor journey and PIXEL's later M6 real-API integration. Your path ownership is:

- `backend/app/db/**`, `backend/app/core/**`, Alembic migrations and DB/RLS/role integration tests.
- Evaluation infrastructure where assigned in the MIP.
- Docker/Compose, backend packaging, environment configuration, platform/infra, Makefile, observability and `.github/workflows/**`.
- CI scripts, security tests and operational documentation in SENTINEL's owned locations.

Do not edit FORGE service/API/worker paths or PIXEL's `frontend/**`. Do not edit the temporary monitor acceptance fixture PR #139. Coordinate any shared path through ORCHER in the central issue.

---

## 2. Shared milestone protocol

FORGE, SENTINEL and PIXEL execute concurrently within one milestone, but **the next milestone does not start until all three have posted their evidence and ORCHER records GATE PASS** in the central issue. Every communication, checkpoint, review request and blocker goes to the new Control Tower issue; PR comments are for code-specific review only.

Use:

`[SENTINEL][M#][IN PROGRESS|BLOCKED|READY FOR GATE|ACCEPTED]`

Every closeout must include branch/base/exact SHA, paths, tests/run links and counts, PostgreSQL 16 confirmation and skips, effective permissions, secret handling, side effects, owner decisions, rollback and unresolved risks.

---

## 3. Immediate existing work — monitor permission repair

PR #140 was merged into current main at `e57e9c5fc3501bef3dbed6b07056176d18f69815`. The workflow now requests only:
- `actions: read`
- `checks: read`
- `contents: read`
- `pull-requests: write`

The unused `issues: write` grant was removed; the Phase 0 test asserts this exact permission map. The exact-head PR/Phase 0 runs were green before merge (Node helper/permission suite 9/9 on Ubuntu and Windows; P1 742 passed/0 skipped; P2 550 passed/10 optional PG-only skips; frontend 103 unit + 54 browser tests; aggregate gate passed).

**Manual runtime permission proof is still outstanding.** PR #139 was found **closed and unmerged** during the 2026-12-26 14:27 IST live-state check; it had zero comments. Its prior head was `d15cfff84e64aa4007ab7b089bdb9306e8ceba81`. The post-PR-140 manual dispatch run search on merged main `e57e9c5fc3501bef3dbed6b07056176d18f69815` returned no workflow-dispatch runs, so do **not** claim that the post-merge permission/alert/dedup test passed. Branch deletion was not verified. Do not reopen #139 or create another fixture without owner/ORCHER authorization. The permission-scope code repair is merged; runtime verification remains BLOCKED / NOT RUN.

Operator-only acceptance sequence:
1. Dispatch `ORCHER five-minute phase PR monitor` from `main` once.
2. Verify the effective run token reports `PullRequests: write` and only that one write permission.
3. Verify exactly one comment appears on #139 with `ORCHER-5M:<head>:<fingerprint>`.
4. Dispatch again with #139 unchanged; verify marker-based dedup and no second comment.
5. Only after ORCHER verifies both runs, close #139 and delete its temporary branch. Never merge #139.

The connected GitHub tool interface cannot trigger `workflow_dispatch`; do not pretend to have run it. Ask the owner/operator through the central issue to perform the two clicks and paste both run URLs. Keep this acceptance as a small isolated task; do not let it displace M1/M2/M3 product work.

---

## 4. Milestones and responsibilities

### M0 — Baseline and ownership audit (T+0 to T+30m)

1. Verify `main` SHA. Read the accepted MIP, current status, ADR-002/004/009, migrations, RLS roles, customer runtime composition and M2 design/worker contracts.
2. Reconcile current PR #134 merge evidence, M2 documentation PR #135/#137 and current active PRs. Treat historical issue comments as snapshots.
3. Inventory DB/RLS/secret/session requirements for M3 with exact source/test references.
4. Record the current Actions permissions fix and the manual #139 acceptance dependency.
5. Publish the dependency/owner-decision matrix in the central issue.

**Exit:** all three agents confirm the same base; ORCHER records GATE PASS.

### M1 — Security, secret boundaries and runtime composition (T+30m to T+3h)

Separate what is accepted from what remains proposed:

**Already accepted:** M1.1 local/dev customer runtime provider composition/key-alias correction. This does not accept cloud KMS, workload identity, key rotation/recovery/revocation, production credentials, per-worker DB identities or production deployment.

Tasks:
1. Confirm purpose-separated keys for AWB encryption, lookup HMAC, NDR fingerprint, message idempotency, STOP idempotency, proposal confirmation, customer payload encryption, customer session/CSRF and operator idempotency.
2. Preserve tenant-bound AES-GCM associated data and key version/reference semantics. Cross-purpose key alias collision must fail closed.
3. Ensure missing, expired, revoked, malformed or cross-tenant keys fail before DB mutation or outbound requests.
4. Confirm the persistent customer-chat router is disabled by default and only starts in explicit non-production acceptance mode with all DB/key/origin/cookie dependencies present.
5. Confirm operator tenant context is derived from verified principal, never URL/body/query.
6. Report owner decisions still needed: target cloud/region, workload identity, KMS/secret manager, key creation/rotation/recovery/revocation custody, allowed origins/cookie domain and trusted token delivery. Do not select a vendor.
7. Preserve production feature flags default-off and dry-run controls.

**Exit:** accepted provider contract and security tests prove safe local/dev composition. Any cloud/key-custody gap is explicitly BLOCKED and not quietly replaced by a checked-in secret or environment fallback.

### M2 — Bounded worker runtime (T+2h to T+8h)

Build only safe local/non-production one-shot runtime composition that can be tested without external effects. Align with FORGE's callable contracts.

1. Verify all current one-shot callable inputs, outputs, side effects, failure classification and idempotency.
2. Implement a bounded process wrapper only where callable contract is stable: one item/limited batch per invocation, explicit exit codes, signal-aware shutdown, timeout, structured correlation IDs and safe error output.
3. Add liveness/readiness and heartbeat/last-run evidence for the local/dev process. Distinguish process health from successful work freshness.
4. Keep recovery, NDR poller, customer-turn processor, publisher, dispatcher, reconciliation and migration capabilities separate. Each must have only the credential/DB role required by its lane.
5. Recovery is DB-only. Do not wire `reconcile_customer_actions_once()` into a recovery-only lane without splitting/narrowing its behavior: it can project already-persisted response evidence to ACCEPTED/REJECTED.
6. Do not configure recurring scheduler cadence until owner approves volume, rate limit, operational hours, retry budget and deployment boundary.
7. Dispatcher remains the only TMS write lane, default-off and dry-run by default. No live TMS writes in this sprint without the already-scoped owner-approved Experiment A prerequisites.
8. Poller remains read-only; API never gets migration credentials; migration job remains privileged and isolated.
9. Add duplicate invocation, crash/restart, lease expiry/fencing, stale-worker, poison-work and shutdown tests.

**Exit:** a tested bounded one-shot local/dev wrapper exists for agreed callable(s), or a precise BLOCKED report identifies why. Do not call M2 accepted until all MIP worker lanes, isolation, heartbeat and restart/kill-switch requirements are met. No recurring scheduler activation.

### M3 — PostgreSQL 16 and STOP acceptance (T+2h to T+10h, parallel with FORGE)

Own DB/persistence integration and race proof for the M3 path:
1. Verify persistent customer runtime providers, grants, sessions, inbound message/idempotency/outbox, durable turns, proposals, confirmations, Actions, attempts, dispatch Outbox, timeline and operator ownership persistence.
2. Enforce CustomerReference → Shipment → Conversation → Action lock order consistently. No external network calls inside a DB transaction/row lock.
3. Preserve independent dispatcher claim-time permanent customer suppression guard and cancellation of PENDING/RETRY_SCHEDULED Action + Outbox before Attempt/Permit or executor entry.
4. Keep already DISPATCHING/permitted work untouched; never claim an already-in-flight provider send can be recalled.
5. Complete PostgreSQL-backed STOP-01..STOP-10 acceptance through the real customer-chat persistence path, coordinated with FORGE's service tests.
6. Assert no Attempt/Permit/executor on blocked claims; Action and matching dispatch Outbox are settled consistently; audit records the actual prior state.
7. Verify tenant RLS, missing/forged tenant context, connection reuse, transaction rollback, replay, same-key/same-payload, changed-payload conflicts and cross-tenant collision.
8. Make event timeline append-only and PII-minimal; no raw text/address/phone/AWB in event payload, logs or evidence.
9. Required P1 must run against PostgreSQL 16 with `RELAYX_REQUIRE_POSTGRES_TESTS=1` and **zero required DB skips**.

**Exit:** publish the exact STOP matrix, PG16 test counts, migration/head/RLS evidence and the persistence/test IDs consumed by FORGE's end-to-end fake-executor trace. ORCHER must verify this alongside FORGE and PIXEL evidence.

### M4 — Experiment A platform/evidence support (T+10h to T+15h; only after M3 PASS)

Support FORGE's single authorized non-production synthetic reattempt experiment. Review sandbox secret storage, request evidence redaction, fault proxy, durable correlation and authoritative GET evidence. No credentials in chat/issues/artifacts. No production AWBs, B/C tests, address/prepaid/RTO/STOP mutations or general retry. If prerequisites absent, record BLOCKED. Do not run the provider call yourself unless separately authorized as the operator.

### M5 — ADDR-01 DLP/privacy gate and benchmark infrastructure (T+10h to T+16h)

1. Prove the backend strips address-bearing customer turns upstream of interpreter/provider calls. Regex redaction is not full NER/DLP.
2. Implement/verify deterministic local address-bearing classifier/capture/bypass only within SENTINEL-owned paths and with FORGE coordination for service integration.
3. Add PostgreSQL acceptance proving address-bearing turn causes zero interpreter calls and zero `complete_json` persistence; store only the approved redacted projection and required safe metadata.
4. Use canaries for name, phone, AWB, exact address, pincode, email, payment link, secret and free-text PII.
5. Ensure raw customer text and model input/output do not leak into logs/traces/audit/benchmark artifacts.
6. Validate dataset hash/provenance and evaluation harness storage. Do not state that 300-case benchmark passed until FORGE runs it under approved privacy/provider conditions.
7. External provider, training/logging/retention/region and deletion require independent privacy and owner approval.

**Exit:** DLP acceptance evidence and an independently reviewed privacy/data-flow packet, or explicit BLOCKED owner decision. No external model activation without acceptance.

### M6 — Session/security counterpart for PIXEL (after M3/M4/M5 gate)

Provide exact cookie/session/CSRF/tenant operator auth behavior; review UI access semantics, ownership expiry and permission boundaries. Do not invent a browser login, IdP, BFF or new operator token issuance path. Ensure session credentials never enter localStorage/sessionStorage. Keep evaluation routes default-off.

### M7 — Security/reliability/platform hardening (T+18h to T+22h)

Coordinate adversarial test execution:
- tenant/RLS IDOR, principal/permission negative tests;
- key alias collision, wrong-key/tenant, malformed key reference and secret scanning;
- STOP/send/takeover/confirmation races, worker crash/fencing, duplicate scheduling and outbox replay;
- DB restart, TMS read/write rejection, rate-limit, timeout and post-commit response-loss behavior;
- audit/timeline append-only and PII canaries;
- compose startup/shutdown, readiness/heartbeat, health and kill switches.

Fix only SENTINEL-owned defects. QA-REDTEAM independent review is mandatory; if no independent reviewer is actually assigned, mark the milestone HOLD.

### M8 — Staging/operations (T+20h to T+23h; only if owner decisions exist)

The owner must select target platform, region, workload identity and secret manager. If unavailable, do not invent them. For the permitted local/dev target, demonstrate reproducible Compose, migration from empty DB, restart, backups/restores if supported, PII-safe logs, independent feature kill switches and operator runbooks. Do not claim cloud staging or production acceptance from local Compose.

### M9/M10 — Release and pilot boundary

Supply exact image/config manifest, commit, migration head, environment feature flags, SBOM/security scans, dashboards, alerts, backup/restore/rollback and operational runbooks. M9 is benchmark-ready only after M0–M8 accepted. M10 requires a separate owner decision; no customer onboarding or live traffic is implied.

---

## 5. Exact sprint schedule and checkpoints

- **T+0–30m:** baseline, active PR inventory, #139 monitor acceptance dependency.
- **T+30m–3h:** M1 local/dev/security dependency audit and M2 one-shot process scope; align FORGE/PIXEL contracts.
- **T+2–10h:** parallel M3 database, STOP, RLS, E2E persistence support.
- **T+10–15h:** M4 evidence support if M3 and credentials/preconditions pass.
- **T+10–16h:** M5 DLP/privacy/benchmark infrastructure in parallel; external calls remain gated.
- **T+16–20h:** M6 session/security support only after previous gates.
- **T+20–23h:** M7 security/reliability and M8 eligible local/staging proof.
- **T+23–24h:** exact-head P0/P1/P2/platform/aggregate rerun and evidence handoff.

Post Control Tower checkpoints at T+2h, T+8h, T+16h and final T+24h. If you hit a blocker, post the exact missing contract/decision/credential/test and a safe fallback; do not wait silently or cross ownership.

## 6. Completion report

By deadline, post:
- exact main, PR and tested SHAs; changed paths;
- M1/M2/M3/M5/M7/M8 acceptance state and precise M4/M5 prerequisites;
- PG16 migrations/RLS/grants/test counts and all skip reasons;
- worker entrypoints, invocation bounds, exit codes, health/heartbeat evidence and credentials per lane;
- DLP canary and zero-interpreter/zero-`complete_json` results;
- platform/Compose/deployment/backup/restore/rollback evidence;
- manual monitor acceptance result or outstanding owner action;
- exact external effects: no customer/provider/TMS/deployment effects unless separately authorized and evidenced.

Never label design, proposal or one-shot function as a running worker/scheduler. Never claim M1/M2/M3/M5/M7/M8/M9 ACCEPTED without every corresponding MIP criterion.
