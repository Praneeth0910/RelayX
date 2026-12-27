# RelayX — Technical Submission Packet

**Prepared:** 27 December 2026 (IST)  
**Repository:** [Praneeth0910/RelayX](https://github.com/Praneeth0910/RelayX)  
**Evidence baseline:** `main` at [`7f17e58d2a0c84cfff80a989e880317315e1c467`](https://github.com/Praneeth0910/RelayX/commit/7f17e58d2a0c84cfff80a989e880317315e1c467)  
**Submission classification:** **Technical prototype / synthetic evaluation demonstration only**  
**Not a claim of:** benchmark-ready release, live TMS integration, controlled-pilot readiness, or production approval.

## 1. Executive summary

RelayX is a multilingual, reliability-first delivery-recovery platform concept for non-delivery report (NDR) workflows. Its design separates customer intent, deterministic policy and consent checks, durable action intent, dispatch controls, and authoritative shipment state held by the transport-management system (TMS).

The current repository contains substantial backend persistence and safety foundations, customer and operations web surfaces, a PostgreSQL-backed synthetic customer-chat journey, and a separate read-only evaluation simulation. The project is suitable for a technical review that accepts an honest prototype demonstration and reproducible automated evidence.

The current build is **not** a complete live delivery-recovery service. The UI's default mode is synthetic preview; the evaluation simulation deliberately does not send a carrier request or mutate shipment state; live customer/operator integration, provider privacy approval, sandbox reliability evidence, and release gates remain open.

## 2. What is implemented and evidenced

| Capability | Evidence in the current repository | Submission-safe description |
|---|---|---|
| Durable application foundation | FastAPI, PostgreSQL 16, Alembic migrations, tenant-scoped persistence and role separation | Implemented backend and database foundation |
| Customer web-chat vertical slice | `backend/tests/integration/test_customer_chat_dispatch_e2e.py::test_real_customer_chat_to_fake_dispatcher_vertical_slice` | Synthetic PostgreSQL-backed route-to-worker-to-confirmation test using an in-process fake executor |
| Evaluation HTTP-to-dispatch coverage | PR [#176](https://github.com/Praneeth0910/RelayX/pull/176), merged into the current mainline; test `test_http_to_postgres_confirmed_reattempt_uses_only_test_fake_executor` | Test-only fake-executor coverage of the evaluation HTTP, PostgreSQL, Action/Outbox, Attempt/Permit and internal-timeline path |
| Read-only evaluation simulation | PR [#177](https://github.com/Praneeth0910/RelayX/pull/177), merged; `backend/app/services/actions/evaluation_dispatcher.py` and `backend/app/api/routes/evaluation.py` | A pending REATTEMPT proposal can produce a `SIMULATED_ONLY` receipt after a PostgreSQL read-only eligibility check |
| Multilingual interaction | Automated fixtures include English, Hinglish, Hindi and Tamil examples | These languages are represented in selected tests; this is not a measured language-quality benchmark |
| STOP suppression foundations | Customer-wide suppression, queued-work cancellation and deterministic STOP routing exist | Safety implementation exists, but canonical STOP-01…STOP-10 acceptance remains partial |
| Web experience | Next.js customer and operations surfaces | Synthetic preview is demonstrable; conditional API paths are not accepted as a live integrated deployment |

### Important distinction: two different test paths

1. The customer-chat integration test and PR #176 exercise a durable Action/Outbox path with a **test-only fake executor**. The synthetic acknowledgement is not a real carrier acknowledgement.
2. PR #177 adds a separate read-only simulation. It returns `SIMULATED_ONLY`, leaves the proposal `PENDING`, and creates no Action, TMS dispatch Outbox, Attempt, Permit, provider event or timeline row.

Do not combine these into a claim that the evaluation simulation schedules a delivery. It does not.

## 3. Reviewer demonstration

### A. Visual preview

Requirements: Node.js 22.13+ within the Node 22 line and npm 11.21.3+ within the npm 11 line.

From the repository root:

```bash
cd frontend
npm ci
npm run dev
```

Open:

- [http://localhost:3000/chat](http://localhost:3000/chat) — customer conversation preview.
- [http://localhost:3000/dashboard](http://localhost:3000/dashboard) — operations workspace preview.

**Demo rule:** present these screens as synthetic preview, not live customer or shipment records. Do not paste real customer data, AWBs, phone numbers or addresses into the preview.

### B. Backend and database test environment

The backend developer guide specifies Python 3.11, Docker Engine with Compose v2, and PostgreSQL 16. From the repository root:

```powershell
Copy-Item .env.example .env
# Set separate random POSTGRES_PASSWORD, RELAYX_APP_PASSWORD
# and AUTH_JWT_SECRET values in the local ignored .env file.
python -m pip install -e "backend[dev]"
docker compose up -d db
docker compose run --rm migrate
python -m pytest -c backend/pyproject.toml backend/tests -v
```

The complete local Compose stack can be started with `docker compose up --build`; it provisions the database, migration job and API. It does not provision an always-running business worker or scheduler. Keep local credentials in the ignored `.env` file and never include it in a submission archive.

The two key end-to-end test identifiers are listed above. The canonical CI evidence below is tied to exact PR heads; rerun the tests on the exact candidate revision before presenting a new result.

### C. Evaluation simulation boundary

The evaluation router is disabled by default in Compose (`ENABLE_EVAL_ENDPOINTS=false`). The evaluation-start path uses a request-scoped TMS credential for a single NDR GET and closes the reader; do not enter a production or sandbox credential during a public demonstration. The read-only simulation itself does not call a TMS writer or dispatch function. For a safe reviewer demonstration, use the synthetic automated tests and their CI evidence rather than making a credentialed TMS request.

## 4. Exact-SHA validation evidence

### PR #177 — read-only simulation

- Tested head: `08a5c0102cff2349cc5c13fe8dadef2ed82de358`
- Merge commit: [`b1b63dd8d9307b713b104f49cd0cfc5f645fb69d`](https://github.com/Praneeth0910/RelayX/commit/b1b63dd8d9307b713b104f49cd0cfc5f645fb69d)
- Phase 0 offline: [run #52061698448](https://github.com/Praneeth0910/RelayX/actions/runs/52061698448) — success.
- Phase 1 / PostgreSQL 16 backend: [run #52061698436](https://github.com/Praneeth0910/RelayX/actions/runs/52061698436) — success, **808 passed**, 3 warnings; fresh migration, idempotence and migration-head checks passed; Windows supervisor job passed.
- Phase 2 unit/TMS/platform: [run #52061698482](https://github.com/Praneeth0910/RelayX/actions/runs/52061698482) — success, **610 passed, 10 skipped**. The skips are optional platform-idempotency tests whose separate platform fixture database was unavailable in that job.
- Evaluation brief/pilot-pack sub-suite: **24 passed**.
- Frontend validation: [run #52061698443](https://github.com/Praneeth0910/RelayX/actions/runs/52061698443) — success.
- Aggregate required PR gate: [run #52061698467](https://github.com/Praneeth0910/RelayX/actions/runs/52061698467) — success.

The frontend and platform path-filtered jobs may be skipped in a backend-only aggregate; separate component runs are identified above and must not be recast as part of the backend diff.

### PR #176 — evaluation HTTP-to-dispatch test

- Tested head: `a8abe2d460647afdfbc45ff67efc197b374cdf60`
- Current-main merge commit: [`a0215d6b7551ad5422ca5ea8702e2b28c7ca7686`](https://github.com/Praneeth0910/RelayX/commit/a0215d6b7551ad5422ca5ea8702e2b28c7ca7686)
- Phase 1 / PostgreSQL 16 backend: **809 passed**.
- Phase 2 unit/TMS/platform: **609 passed, 10 skipped**.
- Evaluation brief/pilot-pack suite: **24 passed**.
- Phase 0 offline, Windows supervisor, frontend validation and aggregate required PR gate: reported successful on that exact PR head.
- PR description: [#176](https://github.com/Praneeth0910/RelayX/pull/176).

### Current mainline qualification

The current main head is `7f17e58d2a0c84cfff80a989e880317315e1c467`, the documentation-only PR #175 merge commit. Its retrieved push-triggered run contains Frontend Validation [run #52062815146](https://github.com/Praneeth0910/RelayX/actions/runs/52062815146) — success. Therefore, the full aggregate evidence above is **PR exact-head evidence**, not a claim that every aggregate suite was rerun on the final merge commit.

PR #175 also merged a PIXEL-owned documentation refresh that records the address-correction privacy hold and clarifies that simulation must not be presented as provider acceptance. It did not enable address correction or live UI behavior.

## 5. What must not be claimed

| Do not claim | Why |
|---|---|
| “The simulation schedules a delivery” | Its receipt is `SIMULATED_ONLY`; it explicitly sends no carrier request and makes no shipment change |
| “A real carrier accepted the reattempt” | The end-to-end dispatcher tests use an in-process fake executor |
| “The shipment was delivered, resolved or rescued” | The tests do not provide authoritative post-ACK shipment readback or final delivery evidence |
| “STOP-01…STOP-10 are all accepted” | Current evidence is partial; several route-to-PostgreSQL, cross-tenant collision, outbound-publication race and authoritative opt-out acknowledgement cases remain |
| “Address correction is safe and ready” | Clear structured address data was previously identified in proposal JSONB; PR #177 blocks new evaluation-route capture/simulation, but does not implement protected storage and retention/erasure for existing data |
| “The LLM/provider benchmark passed” | No approved external-provider 300-case benchmark is evidenced |
| “The frontend is live-integrated” | The default UI mode is synthetic preview; live paths remain gated and their identity/session integration is not accepted |
| “Production / pilot ready” | M0–M9 exit requirements are not met and a separate owner release decision is required |

## 6. Open acceptance gates

| Gate | Current disposition | What remains |
|---|---|---|
| M0 — governance and baseline | **HOLD** | OD-17 monitor sub-gate was recorded PASS. OD-12 branch protection was last recorded blocked (`protected=false`, no rulesets); obtain current owner-side settings evidence and ORCHER gate decision. |
| M1/M2 — security and runtime | **PARTIAL** | Production key custody/workload identity and credential lifecycle verification remain open; no recurring worker/scheduler or full business-worker topology is accepted |
| M3 — deterministic journey | **HOLD / NOT ACCEPTED** | Canonical STOP-01…STOP-10 evidence, independent REDTEAM re-review, PII-minimal append-only lifecycle proof and authoritative post-ACK TMS readback/reconciliation |
| M4 — sandbox Experiment A | **NOT RUN** | Requires M3 acceptance, owner-approved sandbox access, preconditions and the narrow one-experiment budget |
| ADDR-01 / M5 — privacy and benchmark | **HOLD / NOT RUN** | Upstream address/PII DLP approval, data-flow/retention review and authorized benchmark provider; the 300-case benchmark is not a result yet |
| M6 — live frontend integration | **HOLD** | Verified customer/operator identity, API routing, idempotent mutation replay, truthful connection state and same-SHA real API browser tests |
| M7–M9 — hardening, staging, release candidate | **NOT STARTED / GATED** | Security/load thresholds, deployment target, KMS/region, restore/rollback drills, operational runbooks and full evidence packet |
| M10 — pilot | **NOT AUTHORIZED** | Separate owner approval is mandatory after the preceding release gates |

The engineering log also records a historical credential exposure review covering database migration, database runtime and tenant-JWT signing material. Issuer-side rotation/revocation and rejection of the old material were not yet verified in that record. Re-verify this before any credentialed external environment; no secret values are included here.

## 7. Five-minute presentation flow

1. **Problem and architecture (45 seconds):** explain the NDR coordination problem and why customer consent, deterministic policy, durable intent and TMS authority are separate boundaries.
2. **UI preview (60 seconds):** show `/chat` and `/dashboard`; label all data as synthetic.
3. **Backend evidence (90 seconds):** show the customer-chat E2E test and the evaluation HTTP-to-PostgreSQL-to-fake-executor test. Explain that the executor is fake and that no carrier call is made.
4. **Read-only simulation (60 seconds):** explain the `SIMULATED_ONLY` receipt, pending proposal preservation and read-only database transaction.
5. **Safety and roadmap (45 seconds):** disclose the STOP, DLP, reconciliation, staging and branch-governance holds. Finish with the exact main SHA and Actions evidence.

## 8. Final submission checklist

- [ ] Confirm the external submission rubric, required file format, page/word limit and deadline; this packet does not invent those requirements.
- [ ] Submit this as a **technical prototype**, not as an integrated carrier or production service.
- [ ] Use only synthetic screenshots, records and test fixtures.
- [ ] Do not attach `.env`, tokens, raw AWBs, phone numbers, customer addresses, logs containing PII or the raw pilot dataset.
- [ ] Check the repository's license before redistributing source; the current root README notes that the LICENSE file is not populated.
- [ ] Re-run exact-head CI after any source change and update the SHA and evidence table.
- [ ] Keep all live TMS writes, provider calls, customer traffic, worker/scheduler activation and deployment disabled until their separate gates and owner approvals pass.

---

**Submission recommendation:** the honest, defensible submission today is a technical prototype with a synthetic UI preview and PostgreSQL-backed automated evidence. It is not yet a benchmark-ready or operational delivery-recovery product.
