# RelayX — TMS Sandbox Validation Experiments

This isolated directory contains the Phase 0 reconnaissance, custom from-scratch fault-injection HTTP proxy, shared validation harness, and ADR-002 sandbox verification artifacts for Delhivery TMS (`https://d2fx6o52qv8n2b.cloudfront.net`).

All work here is strictly contained under `experiments/`. Production source skeletons (`backend/`, `frontend/`, `eval/`, `infra/`, `scripts/`) and existing architecture docs (`docs/*`, including `docs/evidence-and-assumptions.md`) are **not** modified.

---

## Directory Layout

```text
experiments/
├── .gitignore                  # Ignores .env, local/, evidence/raw/, raw_*.json, caches, logs
├── .env.example                # Safe placeholder configuration (never commit .env)
├── README.md                   # This guide
├── RECONNAISSANCE.md           # Phase 0 repo inventory, TMS contracts, 8 ADR-002 discrepancies, env baseline
├── EXPERIMENT_PLAN.md          # Two-stage boundary, proxy security/proof design, Exp A/B/C decision rules
├── ADR-002-RECOMMENDATION.md   # (Stage B) 15-section ADR-002 analysis & recommendation
├── RESULTS.md                  # (Stage B) Observed UTC/IST results & reproduction commands
├── EVIDENCE_AND_ASSUMPTIONS_UPDATE.md  # (Stage B) Experiment-scoped evidence status update
├── fault-proxy/                # From-scratch stdlib localhost fault-injection HTTP proxy + unit tests
├── scripts/                    # Shared rate limiter, IST date validator, TMS client, Exp A/B/C runners, PS wrappers
└── evidence/
    ├── experiment-a/           # Redacted JSON evidence for Experiment A
    ├── experiment-b/           # Redacted JSON evidence for Experiment B
    ├── experiment-c/           # Redacted JSON evidence for Experiment C
    └── raw/                    # (Git-ignored) Local unredacted payloads & proxy debug logs
```

---

## Two-Stage Pre-Write Boundary

1. **Stage A (Reconnaissance, Harness Setup & Offline Verification):**
   - Produces `RECONNAISSANCE.md`, `EXPERIMENT_PLAN.md`, `fault-proxy/`, and `scripts/` with full local static checks and mocked HTTP tests.
   - Makes **zero** live requests to Delhivery TMS and creates **zero** synthetic shipments.
   - Stops cleanly after Stage A verification until explicit human confirmation is received and `TMS_API_KEY` is configured locally.
2. **Stage B (Post-Confirmation Only — Live Sandbox Writes & ADR-002 Synthesis):**
   - Executed **only** after explicit human approval and local `TMS_API_KEY` setup (e.g., via `experiments/.env` or shell `$env:TMS_API_KEY`, never committed or pasted in chat).
   - Creates 3 synthetic shipments (`A`, `B`, `C`), runs Experiments A, B, and C, records redacted JSON evidence, and produces `RESULTS.md`, `EVIDENCE_AND_ASSUMPTIONS_UPDATE.md`, and `ADR-002-RECOMMENDATION.md`.

---

## Stage A Verification Commands (Safe / Offline Only)

Run the full Windows PowerShell 5.1 verification suite (syntax check, Python AST linter, fault-proxy unit tests, and harness unit/mock tests):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File d:\RelayX\experiments\scripts\verify-harness.ps1
```

Or run individual offline checks directly:

```powershell
python d:\RelayX\experiments\scripts\lint_harness.py
python -m unittest discover -s d:\RelayX\experiments\fault-proxy\tests -p "test_*.py" -v
python -m unittest discover -s d:\RelayX\experiments\scripts\tests -p "test_*.py" -v
```

If using Python 3.11's `pytest`:

```powershell
C:\Users\prane\AppData\Local\Programs\Python\Python311\Scripts\pytest.exe d:\RelayX\experiments\fault-proxy\tests d:\RelayX\experiments\scripts\tests -v
```

---

## Stage B Commands (POST-CONFIRMATION ONLY — Live Sandbox Writes)

> **DO NOT RUN IN STAGE A.** The commands below send live authenticated requests to `https://d2fx6o52qv8n2b.cloudfront.net` and require:
> 1. Explicit human confirmation to proceed past the Stage A stop gate.
> 2. Local `TMS_API_KEY` configured in `$env:TMS_API_KEY` or git-ignored `experiments/.env` (copied from `experiments/.env.example`).

```powershell
# 1. Provision 3 synthetic NDR shipments (A, B, C) and capture pre-write baselines
powershell -NoProfile -ExecutionPolicy Bypass -File d:\RelayX\experiments\scripts\prepare-shipments.ps1 -ConfirmLiveWrites

# 2. Experiment A — Lost Response After TMS Commit (starts local proxy in drop_after_response mode;
#    add -AuthorizeRetry ONLY if live-write authorization covers Step 5 identical-key retry)
powershell -NoProfile -ExecutionPolicy Bypass -File d:\RelayX\experiments\scripts\run-experiment-a.ps1 -ConfirmLiveWrites -AuthorizeRetry

# 3. Experiment B — Idempotency-Key Payload Conflict (morning vs. evening with same key)
powershell -NoProfile -ExecutionPolicy Bypass -File d:\RelayX\experiments\scripts\run-experiment-b.ps1 -ConfirmLiveWrites

# 4. Experiment C — Concurrent Duplicate Dispatch (barrier-synchronized dual clients)
powershell -NoProfile -ExecutionPolicy Bypass -File d:\RelayX\experiments\scripts\run-experiment-c.ps1 -ConfirmLiveWrites

# 5. Strictly read-only inspection/cleanup check (never cancels, RTOs, or mutates shipments)
powershell -NoProfile -ExecutionPolicy Bypass -File d:\RelayX\experiments\scripts\inspect-shipments.ps1
```
