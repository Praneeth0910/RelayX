> **HISTORICAL PHASE 5 EXECUTION RECORD — NOT THE ACTIVE ROADMAP (refreshed 2026-12-26):** PR #106 remains merged at `2404a060e3dce25479074a6879e5f8a9983d0c3c`; this file preserves the Phase 5 closeout history only. Active milestone order, roles, dependencies and acceptance gates are defined by [Master Implementation Plan v1.0](master-implementation-plan.md). Current `main` is `37a74624f6c5708e27a4bd0846ce11cde559a880` after owner merge of PR #151; PR #148 and #149 are also merged. Active coordination is [Issue #142](https://github.com/Praneeth0910/RelayX). Do not reuse old main SHAs/branches or treat Phase 5, PR #144, #149, #148 or #151 merges as full M3 acceptance. Full M3 remains HOLD until the PG16 fake-executor customer journey, authoritative fake-shipment/timeline evidence, STOP-01..STOP-10 and independent QA-REDTEAM review pass. No production/customer/TMS/provider activation is implied.

# ORCHER — RelayX Phase 5 acceptance-closure execution record

**Last refreshed:** 2026-12-25 UTC
**Coordinator:** ORCHER
**Owner:** Praneeth0910
**Repository:** [Praneeth0910/RelayX](https://github.com/Praneeth0910/RelayX)

## Authoritative baseline

- PR #102 is merged.
- Merge commit / current main baseline when this workstream opened: `656a4c16430f243046aa61d2680d41c356286975`.
- Shared acceptance branch: `phase/5-acceptance-closure`.
- The branch was created from that exact main SHA. This record is the first documentation-only commit on the branch; all specialists must fetch the latest branch tip before committing.
- Production customer traffic, production customer sessions, production TMS writes and provider selection remain disabled.
- Experiment A remains blocked until the existing sandbox prerequisites and explicit retry-after-ambiguous authorization are available.
- GitHub main branch protection was previously observed disabled. Recheck before release; owner must configure reviews, required checks and direct-push restrictions.

## Verified post-merge status

### Implemented components (source exists; runtime acceptance is not implied)

- PostgreSQL customer sessions/grants, CSRF and customer chat persistence.
- Atomic customer message/idempotency/outbox acceptance and permanent customer-wide STOP/suppression.
- Durable inbound turn claim/completion with lease fencing.
- Persisted pending proposal and separate explicit customer proposal confirmation.
- Existing Phase 3B Action/Outbox dispatcher and one-shot outbox processor.
- Customer web-chat route module, render acknowledgement and persisted timeline components.
- Local fault proxy with post-response drop mode and redacted proof storage.

### Known blockers from specialist read-only audits

- Persistent `customer_web_chat.router` and its DB-backed providers are not composed into the application runtime. The legacy in-memory fixture router is test-only; no unsafe fallback is permitted.
- No complete bounded worker runtime/entrypoint orchestration is composed for inbound customer turns, Action Outbox, web-chat publishing and reconciliation.
- There is no accepted authoritative correlation/freshness contract that proves an ambiguous TMS action took effect. `UNKNOWN_OUTCOME` must remain `HUMAN_REVIEW`; no ambiguous retry.
- No synthetic customer journey has been proven through persisted inbound message → worker → proposal → explicit confirmation → Action/Outbox → fake/controlled dispatcher → authoritative evidence → append-only timeline.
- PostgreSQL 16 fresh/repeat migration, RLS and race/security tests have not yet been independently rerun against the merge SHA.
- Experiment A is not run; harness unit tests are not provider idempotency evidence.
- Frontend remains intentionally LOCAL MOCK/disconnected. Canonical timeline source wire values are `TMS | CUSTOMER_COMMUNICATION | ACTION | HUMAN_INTERVENTION | RELAYX_AUDIT`; `RELAYX_AUDIT` is permission-gated by `audit:read`.
- Production secret-manager/KMS/workload identity has no owner-selected implementation.
- The 300-case runtime evaluation and independent PII/redaction assessment are outstanding.

## Execution method

- One active step at a time, using the single shared acceptance branch for this milestone.
- Specialists own their paths: FORGE (API/domain/services/workers/integrations/backend tests), SENTINEL (DB/schema/persistence/session/key/config/infra/PostgreSQL tests), PIXEL (frontend only), ORCHER (integration decisions, cross-agent coordination, status/roadmap).
- Before shared interface edits, the owning specialist posts exact import paths/signatures and waits for acknowledgement.
- Each commit must be on the shared branch, preserve the latest branch head and be accompanied by changed paths and targeted test evidence.
- Do not open interim or per-agent PRs. Open one consolidated PR for the completed step only after independent review and exact-head validation.
- The PR must have zero failing required checks, no unresolved high/critical findings, no merge conflict and zero commits behind main at opening. If these conditions cannot be met, do not open it.
- Owner reviews and merges. No agent self-merges; no direct pushes to main.
- Never claim tests passed unless run on the stated SHA. Clearly identify skips and non-executed tests.
- No real customer PII/secrets in commits, logs, prompts or evidence. No production traffic or live TMS writes without separate owner authorization and release gates.

## Step 1 — Fail-closed runtime composition and deterministic customer-chat vertical slice

**Status:** IN PROGRESS — contract handoff accepted; implementation assignments issued.

### FORGE
- Compose `PostgresCustomerSessionProvider`, `PostgresCustomerChatPersistence` and `CustomerChatService` using SENTINEL's accepted interfaces.
- Mount the persistent route only under explicit non-production acceptance configuration, default off; no legacy in-memory/default-secret fallback.
- Add separately invocable bounded one-shot entrypoints for turn processing, Action Outbox, customer web-chat publication and reconciliation. No implicit unbounded scheduler/startup side effect.
- Prove end-to-end with PostgreSQL and injected fake TMS executor through existing Action/Outbox only.
- Keep ambiguous writes in HUMAN_REVIEW pending an accepted provider correlation/freshness contract.

### SENTINEL
- Implement and publish exact engine/lifespan, provider, purpose-separated key-resolver/encryptor and non-production config/startup-validation interfaces.
- Engine is app-lifespan-owned and disposed exactly once, including failed startup; DB adapters own short-lived Sessions.
- No default/dev secret fallback. Production KMS/workload identity remains blocked pending owner provider selection.
- Run PostgreSQL 16 fresh migration, repeat upgrade, Alembic head, ENABLE/FORCE RLS, least-privilege and required STOP/send, turn-fence and confirmation-race tests against the final shared branch SHA.

### PIXEL
- No Step 1 frontend source change. Keep LOCAL MOCK/disconnected and synthetic data.
- Publish Step 2 component/client/test plan against the accepted API and cookie/CSRF transport.
- Preserve lifecycle truth: QUEUED = durable acceptance, AVAILABLE = pending render, DISPLAYED = persisted authenticated render ACK. Contacted only after DISPLAYED. Unknown operational outcomes remain Not yet known.

### Step 1 exit gate
- Persistent customer route is unreachable by default and available only in explicit non-production acceptance mode with every dependency present.
- Missing provider/config fails closed; no secret fallback or partial runtime.
- No DB transaction spans interpreter or network work.
- Fenced/idempotent worker entrypoints and PostgreSQL+fake-executor end-to-end tests pass.
- No direct TMS write outside the accepted Action/Outbox dispatcher; no live writer.
- Required P0/P1 PostgreSQL/P2/frontend/platform/aggregate checks all pass on the same exact branch head; mandatory PostgreSQL tests are not skipped.
- FORGE and SENTINEL reviews are recorded; PIXEL reports no contract regression.
- Branch is current with main and clean/mergeable before one consolidated PR is opened.

## Step 2 — Frontend runtime integration (after Step 1 acceptance)

- Publish/freeze OpenAPI DTOs, error envelope, pagination, canonical timeline enum, permissions and cookie/CSRF/session transport.
- Add schema-validated clients and explicit live/mock adapter selection; mock remains test/dev only and never a silent fallback after a live-mode failure.
- Integrate customer session exchange, memory-only CSRF, idempotent message send, polling, render ACK, STOP and explicit proposal confirmation.
- Integrate only backend-backed operations views. Do not fabricate queue/dashboard metrics or enable brand mutation where no endpoint exists.
- Run unit/component tests and desktop/tablet/mobile Playwright on exact shared branch SHA.

## Step 3 — TMS Experiment A (after safe runtime and explicit prerequisite check)

- Use the existing fault proxy only with fresh sandbox credentials kept locally, a newly created synthetic NDR/shipment and the documented non-production endpoint.
- Execute one reattempt business intent through the existing durable Action/Outbox path, inject post-commit response loss, bounded replay with the identical key and identical payload, then verify through the accepted authoritative operation correlation/read contract.
- Capture redacted proof: source SHA, Action/Attempt identifiers, key digest, payload hash, fault proof ID, authoritative verification and timeline IDs.
- If credentials, permissions, endpoint behavior or authoritative correlation semantics are absent, status remains BLOCKED/INCONCLUSIVE. Never simulate a pass or mutate a real shipment.

## Step 4 — Runtime evaluation and privacy assurance

- Run all 300 labelled pilot conversations through the actual runtime worker and deterministic policy.
- Report action/field accuracy, over-action/unsafe-action rates, STOP coverage, per-language results, latency and attributable cost.
- Compare candidate providers only after PII redaction review; addresses and phone numbers never reach third-party prompts/logs.
- Provider selection remains blocked without fair, reproducible evidence.

## Step 5 — Release readiness

- Owner chooses secret manager/KMS and workload identity; implement key custody, rotation and tenant-bound encryption/key versioning.
- Complete independent PII/redaction, abuse, load, fault and recovery review.
- Configure and verify required PR approvals, aggregate CI status checks, stale-branch handling and no direct pushes to main.
- Deployment, telemetry, alerting and runbooks remain non-production until owner accepts the release gate.

## Later roadmap

- **Phase 6 — Operations console:** authoritative queue, detail, timeline, filters, takeover/release and metrics with truthful event-backed definitions.
- **Phase 7 — Evaluation, security and hardening:** broader adversarial, privacy, abuse/opt-out, load and reliability gates.
- **Phase 8 — Deployment and competition readiness:** reproducible deployment, observability, verified demo flow and final acceptance checklist.

Later phases may be prepared in documentation, but implementation does not start until dependencies and the prior phase gate are accepted.

## Current coordination references

- [Phase 5 central coordination issue #96](https://github.com/Praneeth0910/RelayX/issues/96)
- [FORGE issue #27](https://github.com/Praneeth0910/RelayX/issues/27)
- [SENTINEL issue #30](https://github.com/Praneeth0910/RelayX/issues/30)
- [PIXEL issue #28](https://github.com/Praneeth0910/RelayX/issues/28)
