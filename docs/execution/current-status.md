# RelayX — Current Engineering Status

**Last updated:** 2026-12-24
**Repository:** [Praneeth0910/RelayX](https://github.com/Praneeth0910/RelayX)

## At a glance

| Workstream | Status | Evidence |
|---|---|---|
| Product discovery and architecture | Documented | Existing `docs/*.md` |
| ADR-001 domain model | Accepted design decision | One active conversation per NDR event |
| Phase-wise execution process | Merged | PR #1 |
| Phase 0 baseline / ADR-002 proposal | Merged to main | PR #2; merge SHA `d9a4c38652d4b804f89a67f8e8c801ede96d362f` |
| Phase 0 follow-up security hardening | In progress | Branch `phase/0-security-hardening` |
| Backend implementation | Not started | Source files remain scaffolds |
| Database migrations | Not started | Schema is a design draft |
| Frontend implementation | Not started | Frontend files remain scaffolds |
| Evaluation harness / 300-case corpus | Not started | Dataset described in docs, not present as runnable repo data |
| Live TMS validation A/B/C | Blocked | No live experiment authorization/credential evidence in this workstream |

## Current branch and review

- **Main:** `d9a4c38652d4b804f89a67f8e8c801ede96d362f`
- **Working branch:** `phase/0-security-hardening`
- **Latest code follow-ups:** `62c0106` (audit sentinel fix), `22ec065` (explicit sendmsg capability reporting); latest docs/CI commit is recorded by the branch head.
- **Run 51545888619:** FAILED because of the stale child-output sentinel; tests were not reached.
- **Run 51546327232:** 20/20 tests passed on Ubuntu and 20/20 on Windows; workflow failed only at diff-check for unnecessary whitespace in this status file. Fixed in `56f5764`.
- **Final rerun:** pending on the latest branch head; phase acceptance waits for complete green workflow.
- **PR:** to be opened after CI and documentation are complete.

## What Phase 0 established

- Baseline audit found 56 tracked backend/frontend/evaluation/root script source/config/test files were zero-byte placeholders at the time of inspection.
- Experiment harness reconciliation separated the offline proxy subset from live TMS utilities.
- ADR-002 proposed durable action intent, stable idempotency identity, pre-I/O attempt recording, one-shot dispatch permits, worker fencing, action conflict serialization, endpoint-specific reconciliation and STOP/operational-action separation.
- Prior agent-reported offline validation: 44 tests / 64 subtests, lint of 26 Python + 8 PowerShell files, targeted 135-file secret scan with zero non-placeholder matches. These are not current-branch CI results.

## Current Phase 0 follow-up

- Reject and redact fragment-bearing request targets.
- Guard `socket.sendmsg` where the platform supports it.
- Add reproducible parent/child probes and cross-platform CI.
- Maintain engineering log, ADR-003, experiment registry and benchmark register.
- Obtain independent review and resolve the remaining state-vocabulary/schema decision.

## Phase gate

Phase 0 is **not yet accepted**. Do not start Phase 1 until:
1. CI passes on supported platforms.
2. Fragment and `sendmsg` findings are independently reviewed.
3. The conversation-state vocabulary/schema gap is resolved in docs.
4. The owner accepts or revises ADR-002 and explicitly accepts any deferred provider risks.

No live TMS experiment, migration, backend application feature or Phase 1 task is claimed as complete.


## Canonical conversation status contract

Proposed ADR-004 defines nine active states (`NDR_RECEIVED`, `CONTACT_PENDING`, `ACTIVE`, `REMINDER_SENT`, `NEEDS_CLARIFICATION`, `AWAITING_CONFIRMATION`, `ACTION_PENDING`, `HUMAN_QUEUE`, `HUMAN_ACTIVE`) and three terminal states (`RESOLVED`, `CLOSED_REFUSED`, `OPTED_OUT`). Action uncertainty (`UNKNOWN_OUTCOME`, `RECONCILING`) remains separate. Automated consistency checks are in `scripts/validate_docs.py` and `scripts/tests/test_validate_docs.py`; the CI runs have passed on Ubuntu and Windows (see engineering log and benchmark register).
