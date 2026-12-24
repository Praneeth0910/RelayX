# Phase 1.2 Review — Reconnaissance & Experiment Plan Doc Accuracy

**Review Scope:** Cross-check `experiments/RECONNAISSANCE.md` and `experiments/EXPERIMENT_PLAN.md` (at Stage A commit `b1fc89e`) against repository architecture/spec documentation (`docs/domain-model.md`, `docs/architecture.md`, `docs/tms-integration-spec.md`, `docs/evidence-and-assumptions.md`, `docs/deployment-and-observability.md`, `docs/safety-and-policy.md`).

---

## 1. Verified Accurate Findings in `RECONNAISSANCE.md`

- **Repository & 0-byte scaffold inventory (§1.2):** Confirmed `docs/database-schema.md` does not exist and conceptual schema definitions live in `docs/domain-model.md`.
- **8 ADR-002 Discrepancies (§3):** All 8 discrepancies between `docs/*` and ADR-002 invariants are directly verified in the docs:
  1. Missing `docs/database-schema.md` and 0-byte `backend/app/db/models.py`, `migrations/`, `enums.py`, `integrations/tms/`.
  2. `ActionAttempt` lacks an initial pre-call `STARTED` state (`docs/domain-model.md` §1–2, `docs/architecture.md` §3 step 16).
  3. `OutboxEvent` lacks `lease_owner`, `lease_expires_at`/`locked_at`, fencing tokens, and explicit lease status enum (`docs/domain-model.md` §1–2).
  4. `Action` omits canonical serialized payload storage while `OutboxEvent.payload_reference` is undefined; `ACTION.status` enum appears in `docs/tms-integration-spec.md` §5 and `docs/workflow-state-machine.md` §3 rather than `docs/domain-model.md` §2.
  5. `docs/tms-integration-spec.md` §5 Mermaid state diagram routes `TMS 429 / transient 5xx` directly to `RETRY_SCHEDULED`, contradicting the adjacent Retry & Idempotency table requiring `UNKNOWN_OUTCOME` reconciliation via `GET /v1/shipments/{awb}` on write `5xx`/timeout.
  6. `ACTION ||--o| OUTBOX_EVENT` (`action_id FK`) conflicts with `docs/architecture.md` §3 steps 10–11, 17–18 using `OutboxEvent` for customer `Message` dispatches without an `Action`.
  7. `docs/domain-model.md` §3.6 single-flight invariant lacks a DB partial unique index or locking specification.
  8. `docs/architecture.md` §5 relies on `Idempotency-Key` semantics classified as Tier 4 Unproven in `docs/evidence-and-assumptions.md` §5.
- **Environment baseline (§4):** Confirmed `TMS_API_KEY`/`TMS_BASE_URL`/`.env` absent; Windows PowerShell 5.1; Python 3.12.7 lacking `tzdata` and `pip`; Python 3.11.9 with `tzdata`, `pytest`, `pydantic`, `requests`, `httpx`.

---

## 2. Phase 1.2 Inaccuracies Identified on `b1fc89e` & Remediated

| Document & Section | Inaccuracy in `b1fc89e` | Surgical Fix Applied |
|---|---|---|
| `RECONNAISSANCE.md` §1.1 | Stated `experiment/tms-sandbox-validation` was `(unpushed, unmerged)` and omitted remote `origin/main` divergence. | Recorded push of `b1fc89e` to `origin/experiment/tms-sandbox-validation` at `2026-12-24 12:13:17 +0530` (1m43s after commit), local `main` at `32d1dba`, and remote `origin/main` / `HEAD` at `9a46d6b`. |
| `RECONNAISSANCE.md` §2 heading, §2.1, §2.2 | Heading `Confirmed TMS Sandbox Contracts` risked conflating docs with live Stage A execution; cited non-existent `docs/tms-integration-spec.md §0`; mixed Tier 1 documented contracts, Tier 3 prior observations, and Tier 4 unproven items. | Renamed §2 to `Documented & Prior-Observed TMS Sandbox Contracts (Not Verified Live in Stage A)`; fixed `§0` to `header block`; strictly separated Tier 1 specs, Tier 3 prior observations (`docs/evidence-and-assumptions.md` §4), and Tier 4 unproven behaviors (`POST /v1/sandbox/ndr` response schema, `GET /v1/ndr?awb={awb}` shape, idempotency conflict/concurrency/TTL). |
| `EXPERIMENT_PLAN.md` §1 Stage B | Omitted the intended synthetic NDR provisioning payload (`reason_code` and `language`). | Specified provisioning payload `{"reason_code": "FUTURE_DELIVERY_REQUESTED", "language": "en", "customer_name": "RelayX Synthetic <label>"}`. |
| `EXPERIMENT_PLAN.md` §2.5 | Described `timeline[].at` and `timeline[].event` as un-scrubbed and `timeline[].detail` separately. | Aligned to `SAFE_TIMELINE_FIELDS = {"at", "event", "detail"}` with `scrub_text` applied across all allowlisted string fields (`at`, `event`, `detail`, `next_attempt`, etc.) and error text. |
| `EXPERIMENT_PLAN.md` §4.3 | Listed `slot = "morning"` for Experiment C instead of the implemented `exp_c.py` default. | Aligned to `slot = "afternoon"` default in `exp_c.py` (configurable via `--slot`). |
