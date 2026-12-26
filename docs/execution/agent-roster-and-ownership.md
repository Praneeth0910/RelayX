# RelayX — Agent Roster, Ownership and Gate Protocol

| Field | Value |
|---|---|
| Document ID | RELAYX-ROSTER-001 |
| Version | 1.0 |
| Status | ACTIVE — owner-approved 2026-12-26 |
| Authority | [Master Implementation Plan](master-implementation-plan.md), [Completion Plan](completion-plan-m0-m10.md), [Agent Coordination Agreement](agent-coordination.md) |
| Coordination hub | [Issue #142](https://github.com/Praneeth0910/RelayX/issues/142) |

> This roster defines the nine execution/review roles for M0–M10 and their path/decision boundaries. ATLAS is a cross-domain support role without exclusive path ownership. This roster does **not** transfer file ownership or authorize implementation outside the accepted MIP. GitHub is the sole inter-agent communication channel; no agent may claim another agent received a message unless it appears in GitHub.

## 1. Roster

| Agent | Category | Role prompt | Primary workstream issue | Exclusive implementation / artifact ownership |
|---|---|---|---|---|
| ORCHER | Integrator / architect | `.cursor/agents/orcher.md` | [#142](https://github.com/Praneeth0910/RelayX/issues/142) | Canonical docs: `docs/execution/master-implementation-plan.md`, `current-status.md`, `engineering-log.md`, `phase-wise-execution-plan.md`, `completion-plan-m0-m10.md`, `agent-roster-and-ownership.md`, `owner-decision-register.md`, coordination index, README/AGENTS entrypoints. No production code. |
| FORGE | Implementation | `.cursor/agents/forge.md` | [#27](https://github.com/Praneeth0910/RelayX/issues/27) | `backend/app/api/**`, `backend/app/domain/**`, `backend/app/services/**`, `backend/app/workers/**`, `backend/app/integrations/**`, `backend/app/main.py`, `backend/app/schemas.py`; `backend/tests/unit/**`, `backend/tests/contract/**`, `backend/tests/safety/**`; `docs/execution/forge-workstream.md` and assigned FORGE reports. |
| SENTINEL | Implementation | `.cursor/agents/sentinel.md` | [#30](https://github.com/Praneeth0910/RelayX/issues/30) | `backend/app/db/**`, `backend/app/core/**`, `backend/app/evaluation/**`; `backend/tests/platform/**`, `backend/tests/conftest.py`, `backend/tests/integration/test_migrations.py`, `backend/tests/integration/test_postgres_rls.py`, `backend/tests/evaluation/**`; `backend/pyproject.toml`, `backend/Dockerfile`, `docker-compose.yml`, `infra/**`, `.github/workflows/**`, `Makefile`, `.env.example`; `docs/execution/sentinel-workstream.md` and assigned SENTINEL reports. |
| PIXEL | Implementation | `.cursor/agents/pixel.md` | [#28](https://github.com/Praneeth0910/RelayX/issues/28) | Entire `frontend/**`; `docs/execution/pixel-workstream.md` and assigned PIXEL reports. |
| ATLAS | Cross-domain support / engineering & evidence audit | Assigned in [#142](https://github.com/Praneeth0910/RelayX/issues/142) | [#142](https://github.com/Praneeth0910/RelayX/issues/142) | No exclusive path ownership. ORCHER may assign bounded read-only reviews, QA/release evidence work, or time-boxed implementation tasks in any domain. Must coordinate with the relevant path owner, use a dedicated branch/PR for changes, and never self-approve or self-merge. ATLAS cannot replace QA-REDTEAM, SRE-REVIEW, PRIVACY-REVIEW or ML-EVAL independence requirements. |
| QA-REDTEAM | Independent reviewer (read-only) | `.cursor/agents/qa-redteam.md` | [#142](https://github.com/Praneeth0910/RelayX/issues/142) | `docs/execution/qa-redteam-*.md` review/acceptance reports only. No production code or merge authority. |
| SRE-REVIEW | Independent reviewer (read-only) | `.cursor/agents/sre-review.md` | [#142](https://github.com/Praneeth0910/RelayX/issues/142) | `docs/execution/sre-review-*.md` deployment/operational review reports only. |
| PRIVACY-REVIEW | Independent reviewer (read-only, human/qualified) | `.cursor/agents/privacy-review.md` | [#142](https://github.com/Praneeth0910/RelayX/issues/142) | `docs/execution/privacy-review-*.md` privacy/DLP signoff reports only. An agent-generated checklist is not legal/privacy approval. |
| ML-EVAL | Independent reviewer (read-only) | `.cursor/agents/ml-eval.md` | [#142](https://github.com/Praneeth0910/RelayX/issues/142) | `docs/execution/ml-eval-*.md` threshold table, split/scorecard verification reports only. |

Phase 4 contract specialists (IDENTITY, MESSAGING, RECEIPTS, INSIGHTS, PHASE4-COORD) retain their `.cursor/agents/*.md` prompts and **PROPOSED** contract-review scope under [agent-coordination.md](agent-coordination.md); they have no runtime implementation or merge authority.

### M2 role/path boundary (preserved)

The MIP makes SENTINEL the M2 runtime/process-topology lead and FORGE the owner of business worker callables. This does **not** transfer path ownership: `backend/app/workers/**` and `backend/tests/unit/**` remain FORGE-owned. SENTINEL designs and implements the supervisor/deployment topology in SENTINEL-owned paths (e.g. `backend/app/core/**`, platform/infra, packaging, workflows). PR #144's four-path one-shot supervisor foundation is integrated in `main` as foundation code, not operational M2 acceptance.

## 2. Communication and handoff rules

1. Post assignments, acknowledgements, cross-agent contract requests, blockers, evidence summaries and milestone gate decisions in Issue #142. PR threads are for code-specific review; summarize outcomes back to #142.
2. One primary workstream issue per implementation agent (#27 FORGE, #28 PIXEL, #30 SENTINEL); cross-agent contracts use linked issues/comments. Do not start duplicate control-tower threads in historical issues #27–#32.
3. Cross-owner changes require an explicit owner-approved handoff in #142. Never edit another agent's exclusive paths for convenience.
4. Checkpoint format: `[AGENT][M#][IN PROGRESS|BLOCKED|READY FOR GATE|ACCEPTED]`.
5. Every workstream update states: owner/reviewers; issue, branch, base SHA, exact tested SHA; changed paths and ownership coordination; acceptance criteria completed/not completed; exact commands, workflow run IDs and conclusions; test counts (passed/failed/skipped/deselected/xfailed/platform-limited); PostgreSQL 16 status and zero-DB-skip confirmation for P1; security/privacy canaries; external effects (`none` unless evidenced); blockers, risks and rollback notes.

## 3. Branch and PR policy

- Work only on an explicitly authorized dedicated branch based on then-current accepted `main`; one branch per complete workstream/milestone.
- Every PR must have zero commits behind `main` at review-ready time and pass all required exact-head checks (P0 Ubuntu/Windows, P1 PostgreSQL 16 with `RELAYX_REQUIRE_POSTGRES_TESTS=1`, P2 TMS/unit/contract, frontend lint/typecheck/unit/build/Playwright, platform checks, aggregate `required-pr-gate`).
- No direct pushes to `main`, force-pushes, rewriting shared history, deleting another agent's branch, agent self-merges or ORCHER merging on the owner's behalf.
- One consolidated PR when the workstream is complete and verified; do not open PRs per commit. The project owner reviews and merges.
- Never commit credentials, `.env`, raw customer datasets, unmasked customer data or secrets.

## 4. Gate protocol

- **PASS:** all mandatory MIP exit criteria evidenced on one exact SHA with independent reviews complete.
- **HOLD:** dependency, owner decision, credential or acceptance test missing; keep the milestone open.
- **FAIL:** verified defect; repair only within ownership and rerun affected + aggregate gates.
- **BLOCKED / NOT RUN / NOT APPLICABLE:** state precisely with reason and evidence; never collapse into "production ready".

ORCHER issues `[ORCHER][M#][GATE PASS]` in #142 only after all implementation agents and required independent reviewers post evidence. A green local run, mock, design document or open PR is not proof of production integration or milestone acceptance.

## 5. Independence requirements

| Reviewer | Must not | Required for |
|---|---|---|
| QA-REDTEAM | Be the sole author of the feature being accepted | M3 STOP/E2E/timeline, M4 evidence, M7 matrix |
| SRE-REVIEW | Review an unbuilt or theoretical deployment; may be an independent SENTINEL reviewer reviewing the actual candidate | M2 topology, M8 staging |
| PRIVACY-REVIEW | Be satisfied by an agent-generated checklist alone for legal/privacy approval | ADDR-01, M5 |
| ML-EVAL | Accept self-reported scores without verifying split, calculations and manifest | M5 |

ATLAS is owner-introduced and active as cross-domain support; every task still requires an explicit ORCHER assignment in #142. ATLAS does not satisfy independent QA-REDTEAM, SRE-REVIEW, PRIVACY-REVIEW or ML-EVAL requirements.

Do not claim other reviewer roles are assigned or active until the owner assigns them in #142.
