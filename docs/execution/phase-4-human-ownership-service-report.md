# Phase 4 increment — row-locked operator human ownership service

**Status:** **ACCEPTED / MERGED** via [PR #49](https://github.com/Praneeth0910/RelayX/pull/49), merged 2026-12-24 at `c82b36dbdf98a58f1397789f03dd75751f8e813f`. The accepted service and Action/dispatcher guards are on `main`; HTTP takeover/release handlers remain blocked pending SENTINEL's separately authorized operator-request idempotency store.

## Authorization and baseline

- Phase 4 implementation authorization and constraints are in [FORGE #27](https://github.com/Praneeth0910/RelayX/issues/27), including the SENTINEL row-lock contract in [comment #8041652232](https://github.com/Praneeth0910/RelayX/issues/27#issuecomment-8041652232).
- Operator principal, permission vocabulary and RLS-scoped operator session are accepted on `main` via PR #40. The read-only, tenant-scoped brand APIs are accepted via PR #48. This report documents the follow-on human-ownership increment accepted via PR #49.
- Original implementation base: `b4516d72b9bf045691817868388fb3f99f062927`.
- Original implementation branch: `agent/forge-27-human-ownership-service`.
- Exact tested source head: `171d4cbb5854b46306c7cf2a09dcb45a221cf4a9`.
- Merge commit: `c82b36dbdf98a58f1397789f03dd75751f8e813f`.
- No schema, Alembic migration, SENTINEL-owned file, PIXEL frontend file or infrastructure path is changed.

## Implemented in accepted PR #49

- `backend/app/services/conversations/human_ownership.py` provides transaction-local `takeover_conversation` and `release_conversation` services. Both require a verified immutable `OperatorPrincipal`, the matching takeover/release permission, an active transaction and an RLS tenant value equal to the principal tenant.
- Lock order is Conversation first, followed by active `HumanIntervention` rows in stable `created_at, id` order, then relevant Action rows in stable order. No `updated_at` optimistic version or CAS semantics are claimed.
- Takeover requires `HUMAN_QUEUE`, no current owner, no active intervention and no already-`DISPATCHING` Action. It changes the Conversation to `HUMAN_ACTIVE`, sets the operator subject as owner, creates one `ACTIVE` HumanIntervention and appends a redacted AuditEvent.
- Release requires `HUMAN_ACTIVE`, the same verified operator as current owner and exactly one matching active intervention. It refuses release while an Action is `DISPATCHING`, `UNKNOWN_OUTCOME`, `RECONCILING` or `HUMAN_REVIEW`; otherwise it moves the Conversation to `ACTIVE`, clears the owner, marks the intervention `RELEASED`, sets its resolution timestamp and appends AuditEvent.
- The services flush changes but never commit or create a transaction; the caller's existing transaction commits or rolls back Conversation, HumanIntervention and AuditEvent together.
- `backend/app/services/actions/dispatcher.py` now locks Conversation before Action rows during claim. It defers a pending outbox item while the Conversation is in `HUMAN_QUEUE`/`HUMAN_ACTIVE` or has a human owner, and `enqueue_action_intent` refuses a new action under the same conditions. The service and dispatcher share the Conversation-before-Action order; takeover rejects while an Action is already dispatching.

## Deliberate exclusions and blockers

- No POST takeover/release HTTP route is added. Both API contract endpoints require `Idempotency-Key`, but there is no persisted operator-request idempotency key plus canonical request hash/replay/conflict mechanism. Exact replay must return the original result and same-key/different-payload must return 409 before a route can be exposed.
- No message/reminder delivery worker exists in this increment; this change only gates Action creation and Action dispatch. It does not claim that customer messaging is paused.
- No optimistic CAS, Conversation version field, migration or unique partial index for active HumanIntervention is introduced. The service enforces the single-active-intervention invariant while holding the Conversation row lock; every future claim/release entry point must use this service/lock order.
- No queue/detail/timeline/dashboard routes, customer grants/BFF, effective-consent resolver, delivery receipts, provider integrations, TMS calls, shipment writes or customer messages are included.
- No external side effect is performed.

## Tests authored

- Unit: tenant/transaction validation, permission enforcement, Conversation `FOR UPDATE` scope/order, closed reason vocabulary, state/owner conflicts, audit/intervention writes, caller-owned transaction behavior and release blockers.
- PostgreSQL integration: successful atomic takeover and release, competing concurrent claimers, in-flight Action blocks takeover, unresolved Action blocks release, pending Action dispatch pauses under human ownership, new Action creation is rejected for a human-controlled Conversation, cross-tenant invisibility and caller rollback.
- **Accepted PR-event validation on the exact source head `171d4cbb5854b46306c7cf2a09dcb45a221cf4a9`:**
  - Phase 0 offline Linux + Windows: [run #51647532006](https://github.com/Praneeth0910/RelayX/actions/runs/51647532006) — success.
  - Phase 1 PostgreSQL 16: [run #51647531983](https://github.com/Praneeth0910/RelayX/actions/runs/51647531983) — success, **387 passed, 1 warning**.
  - Phase 2 TMS/unit/contract/platform: [run #51647531995](https://github.com/Praneeth0910/RelayX/actions/runs/51647531995) — success, **331 passed, 1 warning**.
  - Both warnings were the existing Starlette/httpx TestClient deprecation notice. Ruff lint/format, fresh/repeated migrations, Alembic head and patch checks passed.

## Review checklist

- [x] Dedicated FORGE branch based on latest main.
- [x] Uses accepted OperatorPrincipal and transaction-local tenant context.
- [x] Row-lock order follows SENTINEL's documented transaction contract.
- [x] Conversation / intervention / audit are caller-transaction atomic.
- [x] Action creation and dispatcher claim respect HUMAN_QUEUE / HUMAN_ACTIVE.
- [x] No migration or owner-external file changes.
- [x] API contract explicitly keeps POST routes blocked until persisted idempotency semantics exist.
- [x] Exact-head Phase 0 / Phase 1 / Phase 2 CI green on the accepted source head.
- [x] Owner review and merge (PR #49).
