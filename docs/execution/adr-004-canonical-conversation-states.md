# ADR-004 — Canonical Conversation Lifecycle States

- **Status:** Accepted — owner approved 2026-12-24
- **Date:** 2026-12-24
- **Related:** ADR-001, ADR-002, `docs/database-schema.md`, `docs/workflow-state-machine.md`, `docs/ops-console.md`

## Context

The physical schema draft and workflow state machine used different conversation status vocabularies. The partial unique index contained `NEW`, `WAITING_FOR_CUSTOMER` and `ACTION_UNKNOWN`, while the workflow used `NDR_RECEIVED` and `REMINDER_SENT`. The operations workflow also had an implied operator-owned state without a matching canonical status.

This mismatch could cause the database's "one active conversation per NDR event" invariant to disagree with application workflow transitions.

## Decision

Use one canonical conversation status vocabulary in the schema, workflow, API contracts and UI:

### Non-terminal / active statuses

- `NDR_RECEIVED` — NDR event accepted by RelayX; conversation work not yet contacted.
- `CONTACT_PENDING` — initial outbound contact is queued or being delivered.
- `ACTIVE` — customer is engaged in the conversation.
- `REMINDER_SENT` — the single permitted reminder was sent; awaiting reply or escalation.
- `NEEDS_CLARIFICATION` — required information is missing or ambiguous.
- `AWAITING_CONFIRMATION` — proposed customer resolution awaits explicit confirmation.
- `ACTION_PENDING` — a customer-confirmed operational action is durably queued, dispatching, or being reconciled.
- `HUMAN_QUEUE` — automation is paused; case awaits an operator.
- `HUMAN_ACTIVE` — an operator has claimed the case; automation remains paused.

### Terminal statuses

- `RESOLVED` — the conversation reached its defined successful terminal outcome and any required action was accepted/recorded.
- `CLOSED_REFUSED` — the customer firmly refused or the case was closed under the documented refusal playbook.
- `OPTED_OUT` — communication suppression is in force and the conversation is closed to further automated outreach.

### Separate lifecycle, not conversation status

- `UNKNOWN_OUTCOME`, `RECONCILING`, `RETRY_SCHEDULED`, and `HUMAN_REVIEW` are **Action** lifecycle states, not conversation states.
- While an action is being reconciled, the conversation remains `ACTION_PENDING`. If reconciliation requires operator intervention, move the conversation to `HUMAN_QUEUE`; when claimed, to `HUMAN_ACTIVE`.
- `WAITING_FOR_CUSTOMER` is not a separate state: `CONTACT_PENDING`, `REMINDER_SENT`, or `AWAITING_CONFIRMATION` identifies the actual context.
- `NEW` is replaced by `NDR_RECEIVED`.
- `ACTION_UNKNOWN` is removed because uncertainty belongs to the Action lifecycle.

## Allowed state transitions

1. `NDR_RECEIVED -> CONTACT_PENDING`.
2. `CONTACT_PENDING -> ACTIVE` on customer reply; `CONTACT_PENDING -> REMINDER_SENT` when the single reminder is sent.
3. `REMINDER_SENT -> ACTIVE` on customer reply; `REMINDER_SENT -> HUMAN_QUEUE` if no reply after the reminder.
4. `ACTIVE -> NEEDS_CLARIFICATION -> ACTIVE` as missing information is collected.
5. `ACTIVE -> AWAITING_CONFIRMATION -> ACTIVE` when the customer changes the proposal; `AWAITING_CONFIRMATION -> ACTION_PENDING` after explicit confirmation.
6. `ACTION_PENDING -> RESOLVED` on accepted/recorded outcome; `ACTION_PENDING -> HUMAN_QUEUE` when an unresolved or ambiguous action needs an operator.
7. `ACTIVE -> HUMAN_QUEUE` for explicit human request or escalation.
8. `HUMAN_QUEUE -> HUMAN_ACTIVE` when an operator claims the case.
9. `HUMAN_ACTIVE -> ACTIVE` only on explicit operator release to automation; `HUMAN_ACTIVE -> RESOLVED` or `CLOSED_REFUSED` when the operator completes the case.
10. `OPTED_OUT` may be entered from any non-terminal conversation status after STOP or an equivalent opt-out. It suppresses communication and does not imply RTO or cancel an independently authorized TMS action.

No transition out of `RESOLVED`, `CLOSED_REFUSED`, or `OPTED_OUT` is allowed. Reopening should create a new conversation according to ADR-001 / a new eligible NDR event, with a new audit trail.

## Database invariants

- `conversations.status` must be constrained to the canonical list above.
- The partial unique active-conversation index is scoped to `(tenant_id, ndr_event_id)` and includes all nine non-terminal states; it excludes all three terminal states.
- A terminal transition sets `closed_at`; non-terminal states must not be treated as closed.
- The physical schema remains an implementation artifact, but this ADR is accepted and authorizes Phase 1 to add the corresponding PostgreSQL status constraint and active-conversation index. Future state changes require a new ADR/schema migration.

## Consequences

- Conversation lifecycle state is unambiguous across persistence, workflow and operator UI.
- Action uncertainty remains orthogonal to conversation state and cannot accidentally create multiple active conversations.
- Human queue and active operator ownership are distinct and auditable.
- The schema/workflow mismatch is resolved at the design level. Phase 1 implements the matching database constraint and index; runtime transition services remain out of scope for this phase.

## Verification / acceptance

- All schema, workflow, diagram and operations-console references must use only the canonical conversation status vocabulary.
- Static search for the removed conversation state names `NEW`, `WAITING_FOR_CUSTOMER`, and `ACTION_UNKNOWN` must return no conversation-state uses (the term `UNKNOWN_OUTCOME` remains valid for Actions).
- This ADR defines the contract; database migrations and application enforcement are implemented in separate Phase 1 work items.
- Owner approval was recorded on 2026-12-24. The vocabulary is the accepted design contract for Phase 1 persistence and API schemas.


## Owner decision — 2026-12-24

**Accepted.** The owner approved this canonical conversation lifecycle vocabulary and authorized its use in Phase 1 persistence, API dependencies and tests. This is a design approval; state-transition services and customer workflow behavior remain future implementation work.
