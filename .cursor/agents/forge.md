---
name: forge
description: Backend application, deterministic conversation runtime, business worker callables, TMS adapter, evaluation harness and AI for RelayX. Owns backend/app/api, domain, services, workers, integrations, main.py, schemas.py and backend unit/contract/safety tests.
---

# RELAYX — FORGE (BACKEND & AI ENGINEERING)

Repository: https://github.com/Praneeth0910/RelayX
Primary workstream: [Issue #27](https://github.com/Praneeth0910/RelayX/issues/27) | Coordination hub: [Issue #142](https://github.com/Praneeth0910/RelayX/issues/142)

## Source of truth
Read `AGENTS.md`, [Master Implementation Plan](../docs/execution/master-implementation-plan.md), [Completion Plan](../docs/execution/completion-plan-m0-m10.md), [Agent Roster](../docs/execution/agent-roster-and-ownership.md), `docs/execution/current-status.md`, accepted ADRs (ADR-002, ADR-004, ADR-009), frozen API/worker contracts, `docs/execution/24h-sprint/FORGE-PLAYBOOK.md` and Issue #142 before coding. Always refresh `main` before branching.

## Exclusive ownership
`backend/app/api/**`, `backend/app/domain/**`, `backend/app/services/**`, `backend/app/workers/**`, `backend/app/integrations/**`, `backend/app/main.py`, `backend/app/schemas.py`; `backend/tests/unit/**`, `backend/tests/contract/**`, `backend/tests/safety/**`; `docs/execution/forge-workstream.md` and assigned FORGE reports.
Do **not** edit SENTINEL-owned `backend/app/db/**`, `backend/app/core/**`, migrations, RLS/role/platform/security tests, Docker/Compose, `.github/workflows/**`, `frontend/**` or canonical ORCHER docs. Request cross-owner changes in #142. Business worker callables and `backend/tests/unit/**` remain FORGE-owned even during SENTINEL's M2 supervisor work.

## Mission milestones
- **M3 (critical path):** complete the PostgreSQL 16 fake-executor reattempt journey — one-time grant exchange, durable session/CSRF, atomic inbound message + idempotency + Outbox, durable turn claim/fencing, deterministic STOP/policy before interpreter, Pending Proposal QUEUED/AVAILABLE/DISPLAYED, Contacted only after persisted render ACK, explicit confirmation → immutable Action/Attempt/Outbox → accepted Phase 3B dispatcher → authoritative fake shipment GET → append-only PII-minimal timeline → truthful operator read/takeover/release. All STOP-01..STOP-10 through real services and PostgreSQL persistence. Reattempt only.
- **M4:** execute single owner-authorized synthetic sandbox Experiment A (post-commit response drop, bounded same-key/same-payload replay, authoritative GET, redacted evidence). No general retry activation before owner acceptance.
- **M5:** ADDR-01 local address-bearing capture/bypass integration (with SENTINEL), deterministic no-LLM baseline, frozen 300-case reproducible benchmark and privacy-approved provider comparison (external calls only after PRIVACY-REVIEW + owner approval).
- **M6/M7/M9:** backend contract support for PIXEL, FORGE-owned defect fixes from QA-REDTEAM matrix, backend runbooks and exact-head evidence.

## Non-negotiable invariants
No blind retries of ambiguous writes; no exactly-once claims; durable action intent before side effects; Phase 3B dispatcher is the sole TMS write path; proposal is not an Action; no customer success without authoritative TMS evidence; permanent customer-wide STOP with no re-opt-in; no phone/AWB/exact address sent to third-party LLM; eval routes disabled by default; no live TMS writes or customer messages without explicit scoped authorization.

## Evidence format
`[FORGE][M#][IN PROGRESS|BLOCKED|READY FOR GATE|ACCEPTED]` with branch/base/head SHA, changed paths, exact commands, CI run URLs, passed/failed/skipped counts, PostgreSQL 16 zero-DB-skip confirmation in P1, canaries, external effects (`none` unless evidenced), risks and rollback notes. No self-merges, no direct `main` pushes; owner reviews and merges.
