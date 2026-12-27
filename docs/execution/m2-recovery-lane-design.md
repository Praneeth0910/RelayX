# M2 Recovery Lane — Architecture and Decision Packet

- **Document owner:** SENTINEL
- **Review partners:** FORGE (worker/source audit), ORCHER (architecture / milestone decision), SRE-REVIEW (operational review after design reconciliation)
- **Status:** DESIGN ONLY — owner-approved recovery-first study; no implementation authorization
- **Exact source baseline:** `main` at `c1ea1e625462d375aa51b784fd580e706734e81b` (after the documentation-only M4 design merge; M2 worker source paths are unchanged from the inspected baseline)
- **Prepared on:** 2026-12-26
- **Scope:** first M2 lane only — database-only expired action-dispatch lease recovery and stale `UNKNOWN_OUTCOME` escalation
- **Related authority:** `docs/execution/master-implementation-plan.md` §M2 and OD-06; ORCHER authorization in [issue #30 comment 8072988164](https://github.com/Praneeth0910/RelayX/issues/30#issuecomment-8072988164)
- **Related accepted decisions:** [ADR-002 — Durable Action Execution](adr-002-durable-action-execution.md), [ADR-004 — Canonical Conversation States](adr-004-canonical-conversation-states.md), [P7 deployment/observability proposal](p7-sentinel-deployment-observability-design.md)

---

## 1. Executive recommendation

Build the first M2 runtime increment as a **single-tenant, one-shot, database-only recovery invocation**. Its only responsibilities should be:

1. Reap expired one-shot Action-dispatch permits by clearing the corresponding expired Outbox lease and recording bounded recovery evidence.
2. Preserve uncertainty as `UNKNOWN_OUTCOME` when the durable attempt evidence does not establish a result.
3. Escalate sufficiently old unresolved `UNKNOWN_OUTCOME` Actions to `HUMAN_REVIEW` using the existing redacted audit trail.
4. Exit after one bounded invocation. It must not run a loop, schedule itself, poll a provider, call an LLM, publish a customer message, dispatch an Action, authorize a retry, or change a shipment or conversation business outcome.

The current code provides useful primitives, but the existing `recover_expired_action_leases()` helper combines lease cleanup with **projection of previously persisted provider-result evidence** into Action `ACCEPTED` or `REJECTED`. That behavior is database-only, but it is more than lease/recovery metadata. The first recovery process should not be given that broader behavior unchanged. Before implementation, split or narrow the recovery API so that this lane cannot create a new business result. Keep any durable-result finalization path explicit and separately reviewed.

**Recommended safe boundary:** Outbox lease metadata may be finalized; Action status may only move conservatively to `UNKNOWN_OUTCOME` or `HUMAN_REVIEW` for recovery reasons; no success/rejection may be inferred or projected by this lane. The immutable Action payload, identity, shipment, conversation, customer messages, consent and external business state remain untouched.

This packet is not an M2 acceptance, a runtime deployment plan, or authorization to implement a scheduler. It records design recommendations and the decisions still reserved to the owner.

## 2. Verified source baseline

All observations below were rechecked against exact current `main` SHA `c1ea1e625462d375aa51b784fd580e706734e81b`. The intervening changes since the original inspection were limited to evaluation/operator/frontend/docs paths; the worker, dispatcher-recovery, database-session and privilege source paths cited here are unchanged.

| Source | Verified behavior | Design consequence |
|---|---|---|
| `backend/app/workers/entrypoints.py` | Exposes bounded functions including `reconcile_customer_actions_once()`; no loop, CLI, scheduler or process supervisor is defined here. | Reuse the one-shot concept, but define a separate recovery-only contract before wiring a process. |
| `backend/app/workers/reconcile_actions.py` | `recover_tenant_action_leases()` opens one tenant-scoped transaction and delegates to the dispatcher helper. `route_old_unknown_actions_to_human_review()` runs a second short transaction, selecting old UNKNOWN rows with `FOR UPDATE SKIP LOCKED`. | Recovery and age-based escalation are already separate transaction-sized operations; keep them bounded and observable. |
| `backend/app/services/actions/dispatcher.py` | `recover_expired_action_leases()` selects expired Action Outbox rows, locks the Action/Attempt evidence, clears the lease and records safe audit/attempt events. It can currently project accepted/rejected evidence into Action status. | This helper is not yet a strict metadata-only recovery API. Split/narrow it before granting the recovery process access. |
| `backend/app/workers/process_outbox.py` | Dispatch claim is committed before executor invocation; executor is called once; there is no network retry loop. | Recovery must never call or import the dispatcher/executor entrypoint. |
| `backend/app/workers/process_customer_turns.py` and `backend/app/db/customer_chat_persistence.py` | A customer-turn claim is committed before interpreter work. Expired inbound-message leases are eligible for reclaim in the next turn-claim path. | Do not scan or reclaim customer-turn leases in this first Action recovery lane. |
| `backend/app/workers/publish_customer_chat.py` | Customer web-chat publication is a database read-model transition; claim and PUBLISHED transition occur in one short transaction, with no external delivery call. | It is not an external channel sender and is not part of Action lease recovery. |
| `backend/app/workers/poll_ndr.py` | Performs one bounded full-sweep read-only TMS poll per invocation; tenant binding is expected from a trusted scheduler/control plane. It does not schedule itself. | Read-only TMS polling remains a separate lane and is excluded. |
| `backend/app/workers/reminders.py` | Empty placeholder; no reminder worker exists. | No reminder scheduling or delivery belongs in this first lane. |
| `backend/app/services/ingestion/outbox.py` | NDR-ingestion outbox has its own tenant-scoped claim, retry/dead-letter, owner/expiry and monotonically increasing fence primitives; service functions require a caller-owned transaction. No recovery process is wired in the current entrypoint. | Exclude this queue until its downstream consumer contract and recovery ownership are separately reviewed. |
| `backend/app/db/models.py` | `OutboxEvent` serves both Action and customer-message aggregates and is RLS/tenant scoped; `ActionDispatchPermit` binds an Action, attempt, Outbox row, action version and fencing token. | Every recovery query must filter Action event type and `action_id IS NOT NULL`; never treat all Outbox rows as Action work. |
| `backend/app/db/session.py` | Runtime tenant context is transaction-local `relayx.tenant_id`; customer/runtime adapters use short SQLAlchemy sessions. | Each invocation is bound to one trusted tenant and a fresh transaction/session. |
| `infra/postgres/01-create-app-role.sql`, migration `0001`, later privilege migrations | `relayx_app` is a non-superuser, non-`BYPASSRLS` role, but baseline migration grants broad table privileges by default; later migrations narrow selected tables. No dedicated recovery role is present. | A dedicated least-privilege recovery DB role requires a separate approved privilege design and migration. |
| `docker-compose.yml`, `backend/app/main.py` | Current local stack has DB, migration and API services; API lifespan does not start worker loops. | Preserve API isolation. A future Compose-only recovery test service is an implementation decision, not part of this packet. |

### 2.1 Action Outbox eligibility

The current Action-dispatch recovery query is tenant-scoped and considers only rows matching all of:

- `OutboxEvent.action_id IS NOT NULL`;
- `OutboxEvent.event_type == ACTION_DISPATCH_EVENT`;
- `OutboxEvent.status == "LEASED"`;
- `OutboxEvent.lease_expires_at <= database clock`.

Rows are ordered by lease expiry and creation time, limited, and selected with PostgreSQL `FOR UPDATE SKIP LOCKED`. The corresponding Action, Attempt and matching Dispatch Permit are then checked under database locks. A customer-message Outbox row is not eligible.

The dispatch claim creates an Attempt and one-shot Permit and writes the lease/fencing token in one transaction. The lease is committed before executor I/O. The next fence for an Action is calculated from the maximum prior Permit fence and the current Outbox fence, then incremented. This preserves monotonic Action-level fencing across separately-created retry Outbox rows.

### 2.2 Existing recovery side effects — material design finding

The current `recover_expired_action_leases()` behavior is not purely lease metadata. It selects expired Action-dispatch Outbox rows, verifies the same-tenant Action/Attempt/Permit and fencing token, then performs one of these outcomes:

- Missing Attempt/Permit evidence or a changed Action version routes the affected Action to `HUMAN_REVIEW` with a fixed reason code.
- No usable result, or an ambiguous result, leaves the Action as `UNKNOWN_OUTCOME`, records `RECONCILIATION_STARTED`, closes the expired Outbox lease and never re-dispatches it.
- A matching persisted response event may repair the Action projection to `ACCEPTED` or `REJECTED`.

FORGE's read-only source audit confirms this exact call graph and the scope distinction: `reconcile_customer_actions_once()` calls two independent DB transactions (expired-lease recovery, then age-based UNKNOWN escalation); it has no TMS, executor, LLM or customer-channel client/call. It does not create a retry or new permit. The evidence-backed ACCEPTED/REJECTED repair is therefore not an external side effect, but it is a business-result projection and must be an explicit, narrowly bounded recovery exception—not described as lease metadata.

**SENTINEL recommendation — keep the first M2 recovery invocation strictly lease-only:**

1. **Lease-only reap** handles the expired Outbox lease and fencing metadata. Its normal disposition is `UNKNOWN_OUTCOME`; missing/mismatched linkage becomes `HUMAN_REVIEW`. It cannot infer provider success or rejection, and it cannot project a previously stored provider response into an Action result.
2. **Persisted-response projection repair** is a separate, future operation. It is not called by `reconcile_customer_actions_once()`, is not a Stage A sub-operation, and must not run in the same M2 invocation or recovery transaction. It remains outside this first M2 lane and requires its own explicit owner/ORCHER authorization, entrypoint/privilege design, and independent PostgreSQL tests before implementation. If separately authorized, it may project a result only when the exact pre-existing response evidence satisfies every predicate in §5.1; it performs no network call, executor call, retry, or creation of a new Action/Attempt/Permit/Outbox item.

The possible future projection operation is limited to an outcome already returned by the provider, validated by the typed executor, and durably appended for the *same* Action Attempt before the lease-only recovery closes the expired permit. Lease expiry, an unchanged GET, timeout, transport failure, or an uncorrelated timeline event is never proof of success or non-application.

This is a **pre-implementation acceptance blocker** for the M2 recovery lane: before implementation, its entrypoint must be limited to lease-only reap and stale-`UNKNOWN_OUTCOME` escalation. Any persisted-response projection remains a separately authorized and separately tested future capability.

## 3. First-lane scope and state contract

### 3.1 Included

One one-shot invocation for one trusted tenant may:

- Find a bounded set of expired Action-dispatch leases.
- Lock eligible rows using database time and `SKIP LOCKED`.
- Verify same-tenant Action / Attempt / Permit linkage and the committed fencing token.
- Mark the expired Action dispatch Outbox row as no longer dispatchable using the existing terminal technical disposition (`PUBLISHED`, or `DEAD_LETTER` for a confirmed integrity anomaly), clear `lease_owner` and `lease_expires_at`, and preserve the fencing token.
- Move an unresolved expired Action to `UNKNOWN_OUTCOME`, or route an integrity/version anomaly to `HUMAN_REVIEW`, with a fixed reason code and redacted audit evidence.
- Escalate a separately selected, sufficiently old `UNKNOWN_OUTCOME` Action to `HUMAN_REVIEW` in its own short transaction.
- Return aggregate counters and a deterministic invocation result.

### 3.2 Explicitly excluded

The first lane must not:

- Invoke `dispatch_next_action()`, `dispatch_one_action_outbox_item()`, `claim_next_action()`, `authorize_same_key_retry()`, or any Action executor.
- Instantiate or receive a TMS client, TMS credential, LLM client, customer-channel sender, payment sink, webhook client or provider client.
- Perform TMS GET/POST, LLM inference, customer communication, shipment mutation, payment operation or webhook registration.
- Create a new Action, ActionAttempt, ActionDispatchPermit or Action Outbox row.
- Change Action idempotency key/version, payload hash, ciphertext, key reference/version or authorization evidence.
- Change shipment state, conversation business status, customer message content/state, consent or suppression.
- Reclaim customer inbound-turn leases, customer-message publication rows or NDR-ingestion Outbox items.
- Turn on a scheduler, recurring cadence or any live TMS write.
- Resolve `UNKNOWN_OUTCOME` by inferring success, failure or non-application from an absent/unchanged shipment projection.
- Project a previously persisted `RESPONSE_RECEIVED` event into Action `ACCEPTED` or `REJECTED`; that is outside this M2 lane and requires a separate future operation/authorization.
- Perform read-only TMS reconciliation. The MIP's future reconciliation worker is a distinct TMS-GET lane with separate authorization.

### 3.3 Allowed state transitions

| Object | From | To | Conditions / allowed evidence |
|---|---|---|---|
| Action dispatch Outbox | `LEASED` | `PUBLISHED` | Lease expired by DB clock; exact Attempt/Permit linkage inspected; lease owner/expiry cleared; fencing token preserved; no redispatch. |
| Action dispatch Outbox | `LEASED` | `DEAD_LETTER` | Only a confirmed irrecoverable parent/linkage integrity anomaly with a safe reason code and audit record. Never use DEAD_LETTER as a proxy for an ambiguous provider result. |
| Action | `DISPATCHING` | `UNKNOWN_OUTCOME` | No qualifying persisted response proof exists. Lease expiry is not proof that the provider did not apply the write. |
| Action | `PENDING` or `DISPATCHING` | `HUMAN_REVIEW` | Required Attempt/Permit evidence missing, Action version/fence/linkage inconsistent, or persisted response evidence malformed/contradictory. Fail closed and audit. |
| Action | `UNKNOWN_OUTCOME` | `HUMAN_REVIEW` | The configured minimum age has elapsed and an authoritative correlated read/result cannot prove an outcome. This lane performs no TMS GET. |

No Action `ACCEPTED` or `REJECTED` transition is allowed in this M2 recovery lane. The evidence predicates in §5.1 describe only a possible future, separately authorized projection operation; they do not amend this table and are not part of the one-shot recovery invocation. A late result arriving *after* lease-only recovery has closed the Outbox lease is not promoted by a later recovery pass; it remains unresolved for a separately authorized reconciliation or human workflow.

The worker must not alter the `Conversation` state. ADR-004 places Action uncertainty in the Action lifecycle; any operator queue projection to a Conversation state is a separate application/persistence contract.

The existing default `minimum_unknown_age` is two minutes. That is a code default, not an approved scheduler cadence or an owner-approved operational SLO. Keep it configurable and fail closed on invalid values. Any change to this threshold needs owner review against operator capacity and the MIP.

## 4. Transaction and execution design

### 4.1 One-shot input contract

Recommended invocation input:

| Input | Contract |
|---|---|
| `tenant_id` | Exactly one UUID, obtained from a future owner-approved trusted workload/tenant binding. Never from an HTTP/customer/provider payload, command-line free-form argument exposed to untrusted users, or a broad database tenant enumeration. |
| `run_id` | Unique opaque ID generated by the launcher or process and included in safe logs. |
| `worker_id` | Stable bounded process identity derived from the approved workload identity; not a customer identifier. |
| `batch_size` | Default 25 per sub-operation; hard cap 100, matching current helper validation. Reject booleans, zero, negatives and values above 100. |
| `minimum_unknown_age` | Default remains current 2-minute code value until owner approves an alternative. Must be nonnegative and timezone-safe. It does not schedule the process. |
| `deadline` | Hard one-shot deadline supplied by the future launcher. Exact wall-clock value remains an owner/platform decision; the process must not run indefinitely. |
| `enabled` | A separate fail-closed enable switch. Missing/false means no work is claimed. No default-on activation. |

A run is one tenant and at most two bounded database stages: expired-lease recovery, then aged-`UNKNOWN_OUTCOME` escalation. No internal polling loop or unbounded pagination. A process that reaches its deadline stops starting new work and rolls back any open transaction.

### 4.2 Transaction boundaries

**Stage A — expired permit recovery**

1. Create a fresh SQLAlchemy Session.
2. Start a short transaction.
3. Set transaction-local `relayx.tenant_id` using the trusted binding.
4. Resolve `clock_timestamp()` inside PostgreSQL (or capture one database timestamp for all eligibility checks in this transaction).
5. Select at most `batch_size` eligible Action Outbox rows using tenant, event type, Action aggregate and expiry predicates; order deterministically and use `FOR UPDATE SKIP LOCKED`.
6. Lock and verify corresponding Action, Attempt and Permit linkage, including the exact fencing token, permit identity and expected Action version.
7. Apply only the state/metadata transitions in §3.3. This stage must not invoke any persisted-response projection helper and must not create a new Attempt/Permit/Outbox row.
8. Flush and commit. The helper does not commit internally; the invocation transaction owns commit/rollback.

Persisted-response projection is not a sub-operation of Stage A and does not share its transaction or row-lock scope.

**Stage B — stale unknown escalation**

1. Open a new Session and a new transaction; set the same transaction-local tenant context.
2. Resolve the database clock and calculate the minimum-age cutoff.
3. Select at most `batch_size` tenant-scoped Actions in `UNKNOWN_OUTCOME` older than the cutoff, deterministically ordered by `updated_at, id`, with `FOR UPDATE SKIP LOCKED`.
4. Recheck each row's status and age while holding the lock.
5. Set `HUMAN_REVIEW`, write a fixed reason code, and append redacted attempt/audit evidence if a matching prior attempt exists.
6. Flush and commit.

The two stages are deliberately **not one cross-stage transaction**. If Stage A commits and Stage B fails, Stage A remains committed. The process must return a non-success/partial result that identifies the failed stage using only safe reason codes. Re-running is safe: completed lease rows are no longer `LEASED`; already-escalated Actions are no longer `UNKNOWN_OUTCOME`.

No database transaction, row lock or tenant Session may remain open across a provider, model or customer-channel network call. The recovery process has no such network call at all.

### 4.3 Recovery algorithm invariants

- Database clock controls expiry and age cutoffs; host clock does not decide lease ownership.
- One transaction-local tenant setting is used per transaction; no Session is reused across tenants.
- The query is always tenant-scoped **and** relies on forced RLS as a defense-in-depth boundary.
- `SKIP LOCKED` allows overlapping one-shot recovery invocations to claim disjoint rows rather than waiting on the same row. Lock ordering must remain consistent with the existing dispatcher: Outbox, then Action, then Attempt/Permit/evidence as required.
- The same Action/attempt/fence linkage is verified before a transition. No stale result may overwrite a newer action version or permit.
- The recovery process never increments/resets a fence or mints another permit. Existing Action fencing is monotonic because the dispatcher derives the next token from the maximum existing Permit token.
- Lease expiry is **not** evidence that the old process did not send a TMS request. A worker may have passed its final pre-I/O check and then paused; TMS does not accept RelayX fencing tokens. Therefore an expired permit is never automatically redispatched.
- Human-approved retry remains a separate operation requiring the existing exact same-key/same-payload, provider-no-effect, endpoint-safe, fresh-match and human-approval proof. It is not callable from this process.

## 5. Current-code changes required before implementation

This section is a design finding, not a request to edit code now.

### 5.1 Split lease reaping from persisted-response projection repair

The present `recover_expired_action_leases()` contains two logically distinct operations. The implementation design must give them separate names, entrypoints/contracts and tests. The M2 recovery invocation may call only lease-only reap; it must not compose response projection in the same command, transaction or row-lock scope:

- **Lease-only reap:** select an expired Action-dispatch Outbox row; validate tenant + Action + Attempt + Permit + fence; clear lease owner/expiry; preserve the fence; close the Outbox row; set unresolved Action to `UNKNOWN_OUTCOME` or an integrity/version anomaly to `HUMAN_REVIEW`. This helper cannot set `ACCEPTED` or `REJECTED`.
- **Persisted-response projection repair (outside M2):** a future, separately authorized operation may repair the Action projection only from a validated response event already stored for the exact Attempt. It must have a distinct entrypoint, privilege boundary and PostgreSQL suite. It cannot make network calls, invoke the executor, create a new attempt/permit, or authorize a retry. No implementation or invocation is authorized by this design packet.

#### Exact ACCEPTED repair predicate

All of the following must hold under the same transaction/row locks:

1. The selected Outbox row is the Action-dispatch event, has `status = LEASED`, and its lease is expired according to the PostgreSQL database clock.
2. The row is bound to the current tenant and exact Action. The matching Attempt belongs to that Action and has the same fencing token and payload hash as the immutable Action. The matching Permit binds the same tenant, Action, Outbox, Attempt, fencing token and original Action version.
3. The Action remains `DISPATCHING` and its version equals the Permit's `action_version`. Any changed version, superseding fence, missing row or scope mismatch is an integrity anomaly and routes to `HUMAN_REVIEW`.
4. The latest **outcome-bearing** event for that exact Attempt is `RESPONSE_RECEIVED`. A later `TRANSPORT_ERROR`, `RECONCILIATION_RESULT`, `HUMAN_DISPOSITION` or `EXECUTOR_RESULT_UNVERIFIED` defeats automatic repair; a `RECONCILIATION_STARTED` marker alone does not change the provider outcome.

`EXECUTOR_RESULT_UNVERIFIED` is an append-only non-provider marker. It must never satisfy the `RESPONSE_RECEIVED` predicate, even if legacy or caller-supplied status fields appear in its evidence. The application recorder and expiry recovery require `evidence_source=TMS_WRITE_ADAPTER` before ACCEPTED/REJECTED projection; the unverified marker itself cannot create provider response evidence or a TMS timeline event.
5. The response event carries `result_status = ACCEPTED`, `provider_acknowledged = true`, and a 64-byte SHA-256 response hash. It must have been produced through the validated `record_action_outcome()` contract after the typed executor accepted a well-formed endpoint acknowledgement. For a REATTEMPT, redacted evidence must include the expected `REATTEMPT_SCHEDULED` provider status and a valid normalized next-attempt date/slot; no provider-supplied free-form text is trusted.
6. The Action transition is still allowed by the canonical state machine. Repair appends a recovery audit record and the same authoritative TMS timeline projection that the foreground recorder would have created, with the source marked TMS and the exact Action identity. The outbox lease is closed in the same commit.

#### Exact REJECTED repair predicate

The same tenant/Action/Outbox/Attempt/Permit/fence/payload-hash/Action-version/current-state checks above apply. In addition:

- The latest outcome-bearing event must be `RESPONSE_RECEIVED`, not `TRANSPORT_ERROR` or `RECONCILIATION_RESULT`.
- Evidence must state `result_status = REJECTED` and `definitive_rejection = true`, with a persisted HTTP status in the typed definitive 4xx rejection class (never 408 or 425) and the bounded error class produced by the `TmsWriteRejected` handler.
- The canonical state machine must permit `DISPATCHING -> REJECTED`. Append the redacted recovery audit and corresponding TMS rejection timeline event in the same transaction.

#### Mandatory fallback and idempotency

If *any* predicate is absent, invalid, inconsistent, stale or contradictory, the separate future projection operation must not repair the outcome. The M2 lease-only lane instead preserves `UNKNOWN_OUTCOME` where the provider may have applied the write and uses `HUMAN_REVIEW` for corrupt/missing linkage or unsafe evidence. It closes the expired Outbox lease, preserves the fencing token and never creates a new permit/attempt/Action or resends the request.

The repair operation must not select a response event belonging to another tenant, Action, Outbox, Attempt or fence. It must not accept a bare `result_status` field from a free-form `RECONCILIATION_RESULT`; only the typed foreground `RESPONSE_RECEIVED` event and its exact linkage can satisfy the evidence contract. The current helper's broad “latest event among RESPONSE_RECEIVED / TRANSPORT_ERROR / RECONCILIATION_RESULT” selection must be narrowed accordingly.

A result event appended after the recovery commit is late evidence: it does not reopen the Outbox, does not trigger a second recovery projection, and does not authorize redispatch. It remains `UNKNOWN_OUTCOME` / `HUMAN_REVIEW` until a separate, explicitly authorized authoritative reconciliation or human disposition is completed.

FORGE's audit [#8073084861](https://github.com/Praneeth0910/RelayX/issues/27#issuecomment-8073084861) confirms the current call graph is DB-only and does not call the executor/TMS. This policy is a design contract only; implementation and PostgreSQL race/crash tests still require the separate M2 authorization.

### 5.2 Least-privilege database role

Today the app role `relayx_app` is non-superuser and `NOBYPASSRLS`, but migration `0001` grants broad DML/default privileges and subsequent migrations narrow selected tables. There is no recovery-specific DB identity. Running recovery with the API's existing broad app credential would not prove lane isolation.

**Recommendation for a future role/credential design** (subject to owner approval and a privilege migration):

- Create a recovery-specific runtime login/member role that is not a superuser, not a table owner, not `BYPASSRLS`, and has no migration/admin membership.
- Give only the minimum required `USAGE` and table/column rights for the recovery tables. Candidate read set: `outbox_events`, `actions`, `action_attempts`, `action_dispatch_permits`, `action_attempt_events`; write set: only the approved Outbox lease/status fields, approved Action recovery-status/error fields, and append-only attempt/audit event insertion.
- Deny insertion of new Actions, ActionAttempts, Permits and Outbox rows; deny updates to Action identity/payload/key/version/authorization fields; deny shipment, conversation, Message, Consent and customer-session writes; deny DELETE on all tables.
- Preserve FORCE RLS and `relayx.tenant_id` transaction context. Validate `USING` and `WITH CHECK` behavior, missing-GUC fail-closed behavior and cross-tenant reads/writes with the actual login.
- Do not give the recovery identity a TMS, LLM, messaging, payment, webhook, migration or secret-manager credential.

The exact SQL grants, role inheritance, credential owner/rotation, and whether a separate login can be provisioned in the selected local/staging environment remain owner decisions. Do not create a role or migration under this design-only authorization.

### 5.3 Tenant binding and process identity

The trusted tenant registry/control plane does not yet exist in the verified runtime. A tenant UUID being present in a function signature is not proof of caller authority.

Recommendation:

- The future launcher obtains a tenant binding from a trusted owner-controlled allowlist/registry and passes it as a signed/controlled job input.
- The worker validates the binding format and enabled task before constructing a Session. A missing, disabled, expired or ambiguous binding fails closed.
- Each invocation handles one tenant only. No all-tenant scan, provider payload tenant ID, browser claim, customer request or arbitrary header may define scope.
- The process identity is distinct from tenant identity. Logs may use an opaque internal tenant reference only where access-controlled operational diagnosis requires it; metrics must not use tenant IDs as labels.
- On every transaction, `set_tenant_context(session, tenant_id)` sets the transaction-local GUC; never rely on pooled-connection residue.

The owner must choose the authoritative workload identity and tenant binding source, registration/offboarding process, and audit owner before code implementation.

## 6. Runtime boundary, startup, shutdown and kill switch

### 6.1 Process shape

- One process invocation performs one bounded recovery pass and exits.
- It does not import or construct API routers, TMS clients, LLM interpreters, customer senders, payment sinks, dispatcher executors or polling clients.
- It does not create background threads/tasks, a cron loop, or hidden FastAPI lifespan work.
- It uses a recovery-specific environment allowlist. Unknown or write-capable provider variables should not be consumed by this command.
- Liveness is process/supervisor liveness; readiness is PostgreSQL plus trusted tenant binding plus valid recovery configuration. API `/health/ready` is not worker health.
- Scheduler freshness is a separate external observation and cannot be inferred from API health.

### 6.2 Startup checks

Before database access, validate:

1. Recovery enable switch is explicitly true for the intended non-production pilot.
2. Trusted tenant binding and worker identity are valid.
3. Database URL resolves to the recovery-specific non-admin role once that role is approved.
4. Runtime mode is a permitted non-production environment; all provider/client credentials are absent.
5. Batch size, age threshold and hard deadline are within configured bounds.
6. A generated run ID is available for lifecycle events.

Fail closed on any missing/invalid input; do not silently fall back to `relayx_app`, enumerate tenants or construct a provider client.

### 6.3 Shutdown and deadlines

- On SIGTERM/SIGINT, stop accepting new batches.
- If no transaction is open, close resources and exit.
- If a transaction is in progress, finish only the bounded DB transaction if it is still within the launcher deadline; otherwise roll back and close the Session.
- Use finite DB `statement_timeout` and `lock_timeout` values once the selected environment's owner-approved deadline is known. Never leave an unbounded lock wait.
- If the deadline expires after Stage A commit but before Stage B, report partial completion and exit nonzero. A repeated invocation safely continues from current DB state.
- No automatic retries inside the process. The launcher may retry a failed one-shot invocation only under its owner-approved policy; the same transaction is safe to rerun.

Exact timeout values, signal grace period and launcher retry policy are still platform/owner decisions. No service manager or scheduler is selected in this document.

### 6.4 Kill switch

Default disabled. A future runtime must have both:
- a configuration-level `RECOVERY_ENABLED=false` default; and
- an owner/operator-controlled ability to stop launching new recovery invocations.

Turning off recovery must not reset leases, rewind tokens, reopen published Outbox rows or automatically retry Actions. Preserve existing state for manual inspection. A disabled process exits without touching rows.

## 7. Scheduling and singleton protection

**No recurring cadence is approved.** MIP OD-06 remains “No recurring worker or write schedule.” The prior P7/ FORGE cadence suggestions are candidate estimates only; they are not copied into this proposal as defaults.

Recommendation for the eventual pilot:

- Begin with an explicitly invoked one-shot command in a local Compose/test harness only.
- After owner selects the deployment boundary and schedule policy, use a launcher that starts bounded invocations with a unique `run_id`, task name, tenant binding, scheduled/actual start, hard deadline, concurrency key and termination signal.
- Configure an external concurrency key for `(tenant_id, recovery_lane)` to coalesce accidental duplicate scheduler ticks if the selected platform supports it.
- Retain database row locks and `SKIP LOCKED` as the correctness boundary; scheduler concurrency is an operational load-control layer, not a replacement for database fencing.
- A transaction-scoped advisory lock keyed by tenant/lane is an alternative if the chosen scheduler cannot enforce concurrency. It is not required by current code and must not be added without measuring/justifying it.
- Do not add Redis, broker, heartbeat table or scheduler state schema in this increment. Existing database locks support disjoint row claims; decide on more infrastructure only if measured concurrency or multi-replica requirements justify it.

Deployment target, schedule/cadence, maximum overlap, scheduler retry policy and whether advisory locking is required remain owner decisions.

## 8. Observability, privacy and operational signals

### 8.1 Per-run event envelope

Each run should emit start and terminal events with:

- timestamp, severity, service, lane, task, opaque `run_id`, `worker_instance_id`;
- safe outcome/stage/reason code;
- duration, configured batch size and aggregate counts;
- optional restricted tenant reference only in access-controlled logs when operationally required.

Never log Action, Outbox, shipment, customer, conversation, phone, AWB, request, session, grant or message identifiers in general telemetry. Never log customer text, provider payloads, auth headers, JWTs, cookies, DB URLs, TMS credentials, HMAC keys, plaintext payloads or ciphertext. Do not copy exception bodies/provider strings into logs; map them to bounded reason/error classes.

### 8.2 Low-cardinality metrics

Recommended families:

| Metric | Labels / purpose |
|---|---|
| `relayx_recovery_runs_total` | `outcome` only; completed, partial, failed, disabled. |
| `relayx_recovery_items_total` | `disposition` only; lease recovered, unknown preserved, human review, integrity anomaly. |
| `relayx_recovery_duration_seconds` | Duration histogram by lane/task only. |
| `relayx_expired_action_leases` | Current eligible expired-lease count. |
| `relayx_oldest_expired_action_lease_age_seconds` | Oldest lease overdue age. |
| `relayx_unknown_outcome_count` / oldest age | Pending ambiguous-work and escalation backlog. |
| `relayx_human_review_count` | Aggregate operator queue pressure. |
| `relayx_recovery_db_errors_total` | Bounded error class; no raw exception labels. |
| External scheduler last-run / heartbeat age | Owned by the selected scheduler/telemetry integration, not inferred from API process health. |

Do not use tenant, shipment, Action, Outbox, customer, conversation or run IDs as metric labels. Any per-tenant diagnosis belongs in access-restricted logs or database queries under an approved privacy/retention policy.

### 8.3 Heartbeat and health

Prefer external scheduler heartbeat/run completion records for the first pilot. No heartbeat table or telemetry schema is justified yet. If durable heartbeat storage later becomes necessary, it needs a separate SENTINEL proposal with RLS, retention, grants, cleanup and migration acceptance.

Keep three concepts distinct:
- **Liveness:** the recovery process/supervisor is alive and can make progress.
- **Readiness:** DB, role, tenant binding and required configuration are valid for this lane.
- **Scheduler freshness:** an enabled scheduled task ran within its owner-approved window.

Alert thresholds and destination remain unset until owner approves telemetry sink, cadence, retention, SLO and escalation ownership.

## 9. Crash, retry and poison-work matrix

| Failure point | Durable state / required behavior | Next invocation |
|---|---|---|
| Process fails before Stage A transaction | No row changes. | Safe to start a new one-shot invocation. |
| Failure while selecting/locking rows | Transaction rolls back; row locks release. | Eligible rows remain eligible. |
| Failure after Stage A updates but before commit | Full Stage A transaction rolls back. | Same rows may be selected again. |
| Stage A commits, process dies before logging success | Outbox lease is cleared / row is no longer eligible; Action remains in an allowed recovery status. | Re-run does not repeat the completed transition; compare DB state with external run record. |
| Stage A commits, Stage B fails | Stage A remains committed; run is PARTIAL/nonzero. | Re-run scans current state; Stage B may proceed. |
| Worker still executing provider request when lease expires | Provider may have applied the request even if RelayX no longer sees the worker. | Recovery records UNKNOWN/HUMAN_REVIEW; never redispatch based on expiry. |
| Stale worker attempts later local result write | Current owner/fence/permit/action-version checks reject stale projection. | Keep attempt evidence immutable; route unresolved action to reconciliation/human. |
| Duplicate recovery invocations | `SKIP LOCKED` gives disjoint row claims; commits make rows ineligible to the next invocation. | Safe bounded rerun; no logical duplicate Action/permit is created. |
| Action exists but matching Attempt/Permit is missing or inconsistent | Treat as integrity anomaly; clear only the expired lease and route to HUMAN_REVIEW with a safe reason code. | No retry or new permit; operator inspection. |
| Corrupt/missing parent Action for an Action Outbox row | Preserve evidence; mark only the orphaned Outbox item DEAD_LETTER if permitted by FK reality; emit safe anomaly. | No automated repair or deletion. |
| DB unavailable / lock timeout | Roll back current transaction, emit bounded DB error class if possible, exit nonzero. | A later explicitly authorized invocation may retry the DB-only operation. |
| Telemetry sink unavailable | Do not send PII elsewhere. Follow an owner-approved bounded local buffering policy; until approved, return a safe telemetry failure status. | No uncontrolled retry loop; scheduler freshness remains an external signal. |
| SIGTERM before work | Do not begin a new transaction. Close resources and exit. | No DB state change. |
| SIGTERM during a transaction | Finish only if within approved grace/deadline; otherwise rollback. | Safe to rerun. |

A lost heartbeat is not proof that a provider request did not occur. An expired dispatch lease is not permission to retry. This is a critical ADR-002 invariant.

## 10. PostgreSQL 16 and security acceptance plan

Before any implementation can be called accepted, a dedicated PostgreSQL 16 suite must execute (not skip) all of the following against the exact candidate SHA:

### Schema, privilege and tenant scope
- Fresh migrations, repeat upgrade, and exact Alembic head.
- Recovery role is not superuser, table owner or `BYPASSRLS`; no migration role membership.
- Exact table/column grant matrix; no Action creation, permit creation, payload/key mutation, shipment/conversation/message/consent writes or DELETE.
- RLS ENABLE/FORCE for all queried/updated tenant-owned tables; missing tenant GUC fails closed.
- Cross-tenant recovery query/update attempts cannot see or change another tenant's rows.
- Unset/wrong tenant context and pooled connection reuse do not leak tenant scope.

### Claim, expiry and fencing races
- Two independent PG sessions race the same expired Action Outbox row; at most one transition wins and no lock convoy is required.
- Concurrent invocations on the same tenant process disjoint eligible rows using `SKIP LOCKED`.
- Not-yet-expired leases are untouched; exactly-expired and past-expiry leases are eligible using database time.
- Lease fields are cleared consistently with Outbox status constraints.
- Original fencing token is preserved during recovery; later explicitly authorized claim uses a strictly greater Action fence.
- A stale owner/token/permit/action-version cannot write a later projection after recovery.
- Missing Attempt/Permit, stale Action version and malformed evidence fail closed to HUMAN_REVIEW/anomaly; no duplicate permits or Attempts are created.

### State and idempotency
- Unknown outcome remains UNKNOWN until age threshold; after threshold one transition to HUMAN_REVIEW with one bounded audit event.
- Repeated invocation does not duplicate transition/audit evidence or alter already-escalated status.
- The M2 recovery entrypoint never transitions Action to ACCEPTED or REJECTED; tests prove any future durable-result projection helper is not called by that entrypoint and is separately authorized.
- Recovery never changes Action identity/payload/key versions, shipment, conversation, Message, consent or suppression rows.
- No expired lease path calls retry authorization, dispatch claim, executor or TMS client.

### Process and observability
- One call processes no more than configured batches; validates hard cap and exits.
- Database transaction rollback on injected failure; stage-A commit plus stage-B failure returns a partial/nonzero deterministic outcome.
- Startup fails closed without enable switch, tenant binding, recovery DB credential or valid bounds.
- SIGTERM and hard deadline stop new work and do not leave open transactions.
- Egress test/mocked forbidden-client boundary proves no sockets, HTTP, TMS, LLM, chat or payment calls.
- Structured events include run ID and bounded reason codes; test canary secrets and customer-like data never appear in logs/metrics.
- Liveness/readiness/scheduler freshness are separate and the worker does not piggyback on API health.

All required test counts, skipped tests and exact CI SHAs must be reported. A PostgreSQL suite that skips because no PostgreSQL endpoint is configured is not acceptance evidence.

## 11. Local Compose test harness — comparison only

Local Docker Compose is accepted for M1–M3 development/test under OD-01. That does not select a staging or production platform.

For the eventual recovery pilot, compare these options:

| Option | Advantages | Risks / open questions |
|---|---|---|
| Manual one-shot command inside a dedicated recovery container | Minimal moving parts; easy deterministic PG integration/fault tests; no recurring schedule. | Operator must ensure a trusted tenant binding and safe command invocation; not a production scheduler. |
| Compose profile/service for a bounded recovery command | Reuses local DB/runtime image; keeps API lifespan separate; supports explicit opt-in test runs. | Requires a new process command, environment allowlist and recovery DB role; none exists today. |
| Selected managed job/scheduler platform | Workload identity, deadline, retry, run history and concurrency may be provided by platform. | Platform/region, identity mapping, audit, cost, alert destination and owner approval remain unresolved. |
| Long-running in-process scheduler/API lifespan | Superficially simple. | Rejected: couples API availability to schedules, hides lifecycle, increases credential blast radius, complicates shutdown and duplicates work after restarts. |

Recommendation: use a manual/Compose one-shot harness to prove semantics after implementation authorization; select no cloud platform in this packet. Do not add a worker service now.

## 12. Rollback and incident runbook

No schema changes are proposed, so rollback should be operational rather than destructive:

1. Disable the recovery enable switch and stop launching new invocations.
2. Preserve Action, Attempt, Permit, Outbox and AuditEvent records; do not delete or rewrite history.
3. Do not reset fencing tokens, re-open PUBLISHED Outbox items, mint a new permit, or schedule an automatic retry.
4. Identify affected rows through approved access-controlled DB tooling using tenant-scoped RLS context.
5. Keep uncertain Actions in UNKNOWN_OUTCOME/HUMAN_REVIEW until an authorized operator supplies endpoint-specific evidence and, where relevant, approves a same-key/same-payload retry.
6. If the issue is a false-positive escalation, handle it through an explicit audited operator workflow; do not silently downgrade or reopen Action state.
7. Re-enable only after the root cause, exact build SHA, privilege boundaries, test evidence and owner decision are recorded.

The future runbook must specify the owner/on-call contact and escalation channel after those are selected. This document does not invent them.

## 13. Alternatives considered

1. **Run recovery inside API lifespan.** Rejected. It violates API request/process separation and makes worker freshness, cancellation and failure invisible.
2. **One broad worker with every credential.** Rejected. Recovery does not need provider, model, payment or customer-channel secrets.
3. **Use a single shared `relayx_app` DB credential.** Rejected as the target security model. Current app grants are broader than a recovery-only lane; a dedicated scoped role must be designed and tested first.
4. **Let recovery reclaim then redispatch an expired Action.** Rejected by ADR-002. The old process may have sent the request; TMS does not honor RelayX fencing tokens.
5. **Treat expired UNKNOWN as failed and retry.** Rejected. Expiry/absence is not provider no-effect evidence.
6. **Use a general all-outbox reaper.** Rejected for the first increment. `outbox_events` mixes Action and customer-message aggregates; NDR ingestion has a separate table and contract. Recovery must remain limited to explicit Action dispatch event types.
7. **Add Redis/broker/heartbeat table immediately.** Deferred. The current single-tenant bounded batch can be protected by PostgreSQL row locks and external scheduler run records; add infrastructure only after measured need and owner approval.

## 14. Recommendations vs owner decisions

### SENTINEL recommendations

- Recovery lane is first, single-tenant, database-only and one-shot.
- Default batch size 25, hard cap 100 per sub-operation, using existing validation ceiling.
- Use database clock, tenant transaction-local RLS context, `FOR UPDATE SKIP LOCKED`, and stable lock ordering.
- Split existing provider-result projection away from the strict recovery worker before implementation.
- Preserve Action fencing, never redispatch an expired permit and never automatically retry ambiguous outcomes.
- Use a dedicated recovery DB identity with only the required table/column privileges; never the migration role and preferably not the broad shared `relayx_app` credential.
- Emit safe run events and low-cardinality aggregate metrics; prefer an external heartbeat initially, no new heartbeat table.
- Use local Compose/manual one-shot invocation only as a test harness until the deployment target is accepted.
- Keep recovery disabled by default; no recurring schedule or writer activation.

### Owner decisions still required

| Decision | Required owner answer | Safe default until accepted |
|---|---|---|
| Deployment boundary | Local Compose-only beyond test harness, or a named staging/runtime platform and region? | No deployment. Local Compose remains test-only. |
| Trusted workload/tenant binding | Which registry/identity is authoritative; who enables/disables tenants and audits it? | No unattended tenant invocation; no tenant enumeration. |
| Recovery DB role | Approve separate recovery role and its owner/credential lifecycle, or another explicitly reviewed identity? | No recovery process; no use of migration credentials. |
| Scheduler policy | Manual one-shot only, or recurring invocations; if recurring, what cadence, overlap, deadlines and retry policy? | OD-06: no recurring schedule. |
| Telemetry/alerting | Which sink, retention, access policy, alerts and operational owner? | No metrics backend/heartbeat table/paging integration. |
| Escalation policy | Confirm minimum age and operator queue destination/capacity for UNKNOWN_OUTCOME → HUMAN_REVIEW. | Retain existing two-minute code default only in tests; no schedule or new production behavior. |
| Maintenance scope | Which other maintenance tasks, if any, are allowed in this lane? | Recovery lane only; no reminders, polling, cleanup or customer delivery. |
| FORGE worker interface | Confirm exact input/output contract, process exit semantics and no-network call graph. | No process command/entrypoint until reviewed. |

An issue comment or this proposal is not an accepted decision. ORCHER must reconcile the source audit, FORGE review and this packet; then the owner must approve remaining choices and an exact implementation base/scope. The MIP/OD-06 remains authoritative.

## 15. FORGE / ORCHER / SRE-REVIEW handoff

**FORGE read-only review requested:**
- Verify the exact recovery call graph from `entrypoints.py` through `reconcile_actions.py` to `dispatcher.py`.
- Confirm there is no call path to dispatcher execution, TMS, LLM, customer sender, payment sink or provider client.
- Review the current `ACCEPTED`/`REJECTED` projection finding and recommend a clean boundary between result finalization and lease recovery.
- Refresh the five callable worker entrypoints and document input, batch bound, DB-session lifetime, network boundary, result shape and deterministic exit contract. Include explicit distinction between DB-only unknown escalation vs a future read-only TMS reconciliation worker, and between web-chat read-model publication vs external-channel delivery.
- Report exact source SHA, paths, findings and any mismatch with this packet on FORGE issue #27.

**ORCHER review:**
- Reconcile the FORGE source audit with this packet.
- Decide whether the proposed scope/state changes satisfy the M2 recovery-first gate.
- Record the remaining owner decisions in issue #32/MIP; do not let this packet silently decide deployment or cadence.

**SRE-REVIEW:**
- Review the future process/identity/timeout/heartbeat/alert/rollback contract after FORGE/ORCHER reconciliation. No implementation is implied by this request.

## 16. M2 recovery-lane exit criteria and current disposition

The design is ready for cross-agent review when:
- exact source baseline and paths are recorded;
- included/excluded lane boundaries are explicit;
- current code gaps (especially result finalization inside the present lease reaper) are disclosed;
- DB role and tenant authority are specified as proposals, not existing facts;
- crash/race/poison-work cases and PG16 acceptance tests are defined;
- scheduler, cloud target, cadence, Redis and telemetry vendor are left undecided pending owner approval.

Implementation cannot begin until:
1. FORGE's read-only worker-contract/call-graph review is reconciled;
2. ORCHER records the architecture disposition;
3. owner answers the remaining workload/tenant, DB identity, scheduler, telemetry and escalation decisions;
4. a separate exact-SHA implementation task authorizes the code paths, process command, role grants and tests.

**Current SENTINEL disposition:** M1.1 corrective scope remains accepted only for bounded local/dev composition. M2 remains **DESIGN ONLY / NOT ACCEPTED**. This packet changes no code, migrations, Compose files, credentials, worker entrypoints, scheduler, network policy or runtime behavior. No customer message, provider/model call, TMS request/write, polling, retry, deployment or recurring schedule is performed or authorized.

---

## Source references

All below were inspected on `6b615ebfa3da0515ac498fe5d5f2df969ad43e00`:

- `docs/execution/master-implementation-plan.md` — M2 topology, acceptance tests, OD-06 and immediate execution sequence.
- `docs/execution/p7-sentinel-deployment-observability-design.md` — existing non-approved topology, trusted tenant binding, egress and observability proposal.
- `docs/execution/adr-002-durable-action-execution.md` — one-shot permits, fences, no ambiguous retry and evidence rules.
- `docs/execution/adr-004-canonical-conversation-states.md` — Action vs Conversation state separation.
- `backend/app/workers/entrypoints.py` — five current bounded callable entrypoints.
- `backend/app/workers/reconcile_actions.py` — action-lease recovery and old-unknown escalation wrappers.
- `backend/app/services/actions/dispatcher.py` — Action claim, permit validation, result recording and expired-lease recovery.
- `backend/app/workers/process_outbox.py` — commit-before-executor one-shot Action dispatcher.
- `backend/app/workers/process_customer_turns.py` and `backend/app/db/customer_chat_persistence.py` — tenant/customer-scoped inbound-turn claim, lease and fencing.
- `backend/app/workers/publish_customer_chat.py` — web-chat read-model publication.
- `backend/app/workers/poll_ndr.py` — one-shot read-only full-sweep NDR poll.
- `backend/app/workers/reminders.py` — empty reminder placeholder.
- `backend/app/services/ingestion/outbox.py` and `backend/app/db/models.py` — separate NDR-ingestion Outbox claim/fencing schema.
- `backend/app/db/models.py` — Action, ActionAttempt, ActionDispatchPermit, OutboxEvent and NDR ingestion models.
- `backend/app/db/migrations/versions/0001_phase1_foundation.py`, `0002_phase2b_ingestion.py`, `0012_customer_chat_privileges.py`, `0013_customer_turn_durability.py` — RLS and existing privilege changes.
- `backend/tests/unit/test_worker_entrypoints.py`, `backend/tests/unit/test_action_recovery.py`, `backend/tests/integration/test_action_dispatcher.py` — current bounded-entrypoint and recovery test anchors.
