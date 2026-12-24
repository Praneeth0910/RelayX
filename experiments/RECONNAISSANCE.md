# Phase 0 Reconnaissance — RelayX Repository & TMS Sandbox Baseline

**Status:** Stage A Reconnaissance Complete (Zero live network requests made; zero synthetic shipments created)  
**Target Branch:** `experiment/tms-sandbox-validation` (branched from clean `main` at `32d1dba`)  
**Scope:** Strictly read-only inspection of `d:\RelayX` documentation, git history, scaffold state, and local Windows runtime environment prior to ADR-002 approval or application implementation.

---

## 1. Repository & Git Inventory

### 1.1 Git State & Commit History
- **Pre-branch working tree state:** Clean (`git status --short --branch` showed `## main...origin/main` with zero modified or untracked files).
- **Experiment branch & remote divergence (post-Stage-A commit state):**
  - `experiment/tms-sandbox-validation` was branched locally from `main` at `32d1dba` (`32d1dbaafdf0750a22d712c5eb4cbfb56d7ca138`) on `2026-12-24 11:53:20 +0530`.
  - Stage A commit `b1fc89e` (`b1fc89ee9066ad6478f2f9b77f00b0047a621df1`) was committed at `2026-12-24 12:11:34 +0530` (originally written while unpushed) and subsequently pushed to `origin/experiment/tms-sandbox-validation` at `2026-12-24 12:13:17 +0530` (1m43s later).
  - Local `main` and local tracking ref `refs/remotes/origin/main` remain at `32d1dba`, whereas live `origin` (`git ls-remote origin`) shows `HEAD` and `refs/heads/main` moved ahead to `9a46d6bfa51f4739c46046bf160ddec5843615a4`. `experiment/tms-sandbox-validation` remains unmerged into `main`.
- **Recent commits on `main`:**
  1. `32d1dba` (2026-12-24 11:27:01 +0530) — `docs: add comprehensive architecture documentation and repository structure specifications` (13 files changed: `README.md`, `ARCHITECTURE.md`, and 11 files in `docs/`).
  2. `5bdd8b0` (2026-12-24 01:55:11 +0530) — `docs: add architecture and workflow diagrams for RelayX` (`docs/diagrams.md`).
  3. `17877db` (2026-12-23 23:45:28 +0530) — `first commit` (79 files: initial docs + 0-byte application scaffold).

### 1.2 Documented Files vs. 0-Byte Scaffolds
All design specifications live in root Markdown files and `docs/*.md`, while all application source, infrastructure, evaluation, and top-level helper scripts are currently **0-byte empty placeholders**:

- **Non-empty root & configuration files:**
  - `.env.example` (349 B), `.gitignore` (182 B), `CONTRIBUTING.md` (413 B), `ARCHITECTURE.md` (4,669 B), `README.md` (4,797 B).
- **Non-empty `docs/` specifications (12 files):**
  - `docs/architecture.md` (9,516 B)
  - `docs/deployment-and-observability.md` (5,605 B)
  - `docs/diagrams.md` (14,148 B)
  - `docs/discovery.md` (8,925 B)
  - `docs/domain-model.md` (8,530 B)
  - `docs/evaluation.md` (5,493 B)
  - `docs/evidence-and-assumptions.md` (4,517 B)
  - `docs/ops-console.md` (4,372 B)
  - `docs/repository-structure.md` (5,302 B)
  - `docs/safety-and-policy.md` (4,853 B)
  - `docs/tms-integration-spec.md` (7,973 B)
  - `docs/workflow-state-machine.md` (7,694 B)
- **Absence of `docs/database-schema.md`:**
  - `docs/database-schema.md` does **not** exist in the repository. All conceptual entity definitions, keys, and indexes reside solely in `docs/domain-model.md`.
- **0-byte scaffold files (application implementation not started):**
  - Root: `docker-compose.yml`, `LICENSE`, `Makefile`.
  - `backend/`: `pyproject.toml`, `app/main.py`, `app/api/routes/{customer_chat,evaluation,operations,webhooks}.py`, `app/core/{config,logging,rate_limit,security}.py`, `app/db/{models,session}.py`, `app/domain/enums.py`, `app/integrations/llm/{client,redaction}.py`, `app/integrations/tms/{client,pagination,reconciliation,retry,schemas}.py`, `app/workers/{poll_ndr,process_outbox,reconcile_actions,reminders}.py`, plus `.gitkeep` placeholders under `app/db/migrations/`, `app/domain/{models,policies,schemas}/`, `app/integrations/llm/prompts/`, `app/services/*`, and `tests/*`.
  - `frontend/`: `package.json`, `.gitkeep` placeholders under `app/(customer)/chat/`, `app/(ops)/*`, `components/`, `lib/`, `tests/`.
  - `eval/`: `metrics.py`, `run_eval.py`, `.gitkeep` placeholders under `datasets/`, `reports/`.
  - `infra/`: `.gitkeep` placeholders under `deployment/`, `docker/`, `monitoring/`.
  - `scripts/`: `create_sandbox_tenant.ps1`, `inspect_tms.ps1`, `seed_demo_data.py`.

---

## 2. Documented & Prior-Observed TMS Sandbox Contracts (Not Verified Live in Stage A)

All contracts below are drawn from repository documentation (`docs/tms-integration-spec.md`, `docs/evidence-and-assumptions.md`, `docs/safety-and-policy.md`, `docs/deployment-and-observability.md`, and `.env.example`). **Zero live TMS requests were executed during Stage A**; these items must not be treated as experimentally verified in Stage A and are separated below by evidence tier:
- **Tier 1 (Documented Pilot/Spec Contract):** Base URL, `Authorization: Bearer <key>`, 30 req/min limit, IST date/slot rules (`docs/tms-integration-spec.md` header block & §6, `docs/safety-and-policy.md` §3, `docs/deployment-and-observability.md` §3).
- **Tier 3 (Prior Interactive Sandbox Observations):** Response fields and single-attempt `REATTEMPT_SCHEDULED` behavior previously observed in `docs/evidence-and-assumptions.md` §4 and `docs/tms-integration-spec.md` §4.
- **Tier 4 (Unproven / Pending Stage B Verification):** `POST /v1/sandbox/ndr` full response schema beyond identifiers, `GET /v1/ndr?awb={awb}` shape, lost-response-after-commit reconciliation, idempotency payload-conflict handling, and concurrent duplicate execution (`docs/evidence-and-assumptions.md` §5, `docs/tms-integration-spec.md` §7).

### 2.1 Base URL, Authentication & Rate Limits (Tier 1 Documented Spec)
- **Base URL:** `https://d2fx6o52qv8n2b.cloudfront.net` (`TMS_BASE_URL` in `.env.example` and `docs/tms-integration-spec.md` header block).
- **Authentication Header:** **`Authorization: Bearer <key>`** (documented in `docs/tms-integration-spec.md` header block and `docs/deployment-and-observability.md` §3 — **NOT** `X-API-Key`).
- **Rate Limits:** **30 requests/minute per API key** (`429 Too Many Requests` returns a `Retry-After` header). Transient `5xx` (e.g., `500`) errors are documented as prior sandbox observations (`docs/evidence-and-assumptions.md` §4). Safe harness/application target is **`24` req/min** (`TMS_RPM_LIMIT=24` in `.env.example`).

### 2.2 Target Endpoints for Sandbox Validation (Tier 1 / Tier 3 / Tier 4 Separation)
| Method | Endpoint | Documented Contract (Tier 1) & Prior Observations (Tier 3) | Tier 4 Unproven / Pending Stage B Verification |
|---|---|---|---|
| `POST` | `/v1/sandbox/ndr` | Tier 1 payload: `{"reason_code": "...", "language": "...", "customer_name": "..."}`. Provisioning default for Stage B: `reason_code="FUTURE_DELIVERY_REQUESTED"`, `language="en"`. | Exact response schema beyond NDR/AWB identifiers remains unproven (Tier 4) and must be verified live in Stage B. |
| `GET` | `/v1/ndr` | Tier 1/3 feed (`?status=open&page=1&per_page=50`) or single-AWB lookup (`?awb={awb}`). Prior-observed envelope: `data`, `next_page`, `page`, `per_page`, `total`; record fields: `ndr_id`, `awb`, `brand`, `reason_code`, `courier_remark`, `attempt_no`, `attempted_at`, `payment_mode`, `cod_amount`, `customer`, `address`, `items`. | Open question from `docs/tms-integration-spec.md` §7 (Tier 4): whether `GET /v1/ndr?awb={awb}` returns a list or single object, plus nullable/optional field edge cases. |
| `GET` | `/v1/shipments/{awb}` | Tier 3 prior-observed shipment state & timeline fields: `awb`, `brand`, `address`, `cod_amount`, `next_attempt`, `opted_out`, `payment_mode`, `status`, `timeline` (items with `at`, `event`, `detail`). | Whether `GET /v1/shipments/{awb}` exposes sufficient evidence to disambiguate every write/fault mode in Stage B. |
| `POST` | `/v1/shipments/{awb}/reattempt` | Tier 1 payload: `{"date": "YYYY-MM-DD", "slot": "morning\|afternoon\|evening", "note": "..."}` with `Idempotency-Key` header. Tier 3 prior observation: `status=REATTEMPT_SCHEDULED`, `next_attempt.date`, `next_attempt.slot`; appends `REATTEMPT_SCHEDULED` to `timeline`. | Tier 4 unproven: lost-response-after-commit recovery, same-key payload-conflict behavior, concurrent duplicate dispatch semantics, and key TTL/scope. |

### 2.3 IST Date & Slot Rules (`docs/tms-integration-spec.md` §6, `docs/safety-and-policy.md` §3)
- **Timezone:** Server-side `Asia/Kolkata` (IST, UTC+05:30).
- **Date window:** **Today through +3 days inclusive** in `Asia/Kolkata`.
- **Day-of-week rule:** **Sundays are disallowed** (`weekday == 6` in Python `datetime`).
- **Allowed slots:** Strictly `"morning"`, `"afternoon"`, or `"evening"`.

### 2.4 Commit-Verification Fields (`GET /v1/shipments/{awb}`)
- **`status`:** Expected transition `NDR` -> `REATTEMPT_SCHEDULED`.
- **`next_attempt`:** Object containing `date` (`YYYY-MM-DD`) and `slot` (`morning|afternoon|evening`).
- **Complete `timeline` entries:** Array of `{at, event, detail}`. Pre-write baselines and post-write reconciliations must capture **complete relevant timeline entries** (not merely counts) to distinguish single-execution vs. duplicate or replayed `REATTEMPT_SCHEDULED` events.

---

## 3. Documented Discrepancies Between `docs/*` and ADR-002 Invariants

Comparing existing repository specifications (`docs/domain-model.md`, `docs/architecture.md`, `docs/tms-integration-spec.md`, `docs/workflow-state-machine.md`, `docs/evidence-and-assumptions.md`) against the required ADR-002 reliability invariants surfaces **8 concrete discrepancies**:

1. **Missing `docs/database-schema.md` & 0-Byte Codebase:**
   - `docs/database-schema.md` does not exist, and `backend/app/db/models.py`, `backend/app/db/migrations/`, `backend/app/domain/enums.py`, and `backend/app/integrations/tms/` are all 0 bytes. Relational constraints, column types, and indexes are specified only conceptually in `docs/domain-model.md`.
2. **Missing `ActionAttempt` Initial `STARTED` State (`docs/domain-model.md` §1–2 vs. ADR-002):**
   - `ACTION_ATTEMPT.outcome` only defines `ACCEPTED|REJECTED|RETRY|UNKNOWN`, and `docs/architecture.md` §3 (step 16) records the attempt **after** the TMS write returns/times out. ADR-002 requires `ActionAttempt` to be persisted initially with a `STARTED` state **before** the outbound HTTP call leaves the worker, preventing silent audit gaps on worker crash mid-flight.
3. **Missing `OutboxEvent` Lease & Crash-Recovery Semantics (`docs/domain-model.md` §1–2):**
   - `OUTBOX_EVENT` only defines `(id, tenant_id, action_id, event_type, payload_reference, status, attempts, next_attempt_at, published_at)`. It lacks `lease_owner`, `lease_expires_at` / `locked_at`, fencing/epoch tokens, and an explicit status enum (`PENDING|CLAIMED|COMPLETED|DEAD_LETTER`), leaving stale-lease recovery and concurrent claim prevention unspecified.
4. **Missing Canonical Request Payload Storage & Incomplete `ACTION.status` Enum (`docs/domain-model.md` §2):**
   - `ACTION` stores `payload_hash` and `tms_response_redacted` but omits the canonical serialized request payload needed for deterministic, byte-identical retries, while `OUTBOX_EVENT` references an undefined `payload_reference`. Additionally, `ACTION.status` enum values (`PENDING`, `DISPATCHING`, `ACCEPTED`, `REJECTED`, `RETRY_SCHEDULED`, `UNKNOWN_OUTCOME`, `RECONCILING`, `HUMAN_REVIEW`) are omitted from `docs/domain-model.md` and appear only in `docs/tms-integration-spec.md` §5 and `docs/workflow-state-machine.md` §3.
5. **Internal Contradiction on Write `5xx` Handling (`docs/tms-integration-spec.md` §5):**
   - The Mermaid state diagram in `docs/tms-integration-spec.md` §5 (and `docs/workflow-state-machine.md` §3 / `docs/diagrams.md`) transitions `DISPATCHING --> RETRY_SCHEDULED` directly on `TMS 429 / transient 5xx`. In contrast, the adjacent "Retry & idempotency rules" table in `docs/tms-integration-spec.md` §5 explicitly requires treating **write `5xx` / timeout** as `UNKNOWN_OUTCOME` and inspecting `GET /v1/shipments/{awb}` and `timeline` before retrying.
6. **`ACTION` vs. `Message` Outbox Cardinality Mismatch (`docs/domain-model.md` §1–2 vs. `docs/architecture.md` §3):**
   - The ER diagram in `docs/domain-model.md` §1 models `ACTION ||--o| OUTBOX_EVENT` (`action_id FK`, 1-to-0..1), yet `docs/domain-model.md` §2 and `docs/architecture.md` §3 (steps 10–11, 17–18) also use `OUTBOX_EVENT` to dispatch outbound customer `Message` records that have no `Action`.
7. **Unbacked Single-Flight & Concurrency Enforcement (`docs/domain-model.md` §3.6):**
   - Invariant #6 prohibits creating a conflicting action while one is `PENDING` or `UNKNOWN_OUTCOME`, but `docs/domain-model.md` defines no database-level partial unique index (e.g., unique active action per `(tenant_id, shipment_id)` where status is non-terminal) or lock mechanism to enforce single-flight under concurrent requests.
8. **Unverified External Idempotency Assumptions (`docs/evidence-and-assumptions.md` §5–6 vs. `docs/architecture.md` §5):**
   - `docs/architecture.md` §5 and `docs/tms-integration-spec.md` §5 rely on `Idempotency-Key` deduplication for safe retries and duplicate prevention, whereas `docs/evidence-and-assumptions.md` §5 explicitly classifies lost-response-after-commit on writes, payload-conflict behavior, concurrent duplicate behavior, and key TTL/scope as **Tier 4: Unproven**.

---

## 4. Environment & Tooling Baseline (Verified Locally)

- **Operating System & Shell:** Windows; **Windows PowerShell `5.1.26100.10248`** (`powershell.exe`). `pwsh` (PowerShell 7+) and `PSScriptAnalyzer` are not installed. All `.ps1` scripts must strictly use Windows PowerShell 5.1 syntax.
- **Secret Status (Boolean Check Only):**
  - `TMS_API_KEY` set in shell: **`False`**
  - `TMS_BASE_URL` set in shell: **`False`**
  - Local `d:\RelayX\.env` exists: **`False`**
- **Python Runtimes:**
  - `python` on `PATH` (`D:\python.exe`): **Python 3.12.7** — lacks `pip` and lacks `tzdata` (`zoneinfo.ZoneInfo("Asia/Kolkata")` raises `ZoneInfoNotFoundError`).
  - `py -3.11` (`C:\Users\prane\AppData\Local\Programs\Python\Python311\python.exe`): **Python 3.11.9** — includes `tzdata 2026.6`, `pytest 9.2.0`, `pydantic`, `requests`, `httpx`.
  - Default `py`: Python 3.14; also available: `uv 0.11.16`, `node v26.3.0`, `git`.
  - Standalone Python linters (`ruff`, `flake8`, `mypy`): **Not installed**.
- **Harness Implementation Implication:**
  - Both `experiments/fault-proxy/` and `experiments/scripts/lib/` are built **from scratch using Python 3.11+ standard library only** (zero third-party proxy/HTTP frameworks) with an explicit `Asia/Kolkata` `ZoneInfo` fallback to `datetime.timezone(timedelta(hours=5, minutes=30), name="Asia/Kolkata")`, ensuring deterministic behavior across both Python 3.12.7 and Python 3.11.9.
  - Local static linting is provided offline via `experiments/scripts/lint_harness.py` (`py_compile`, Python `ast` checks, and Windows PowerShell `System.Management.Automation.Language.Parser::ParseFile`).
