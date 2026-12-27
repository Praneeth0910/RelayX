# ADR-002 — Durable Action Execution

- **Status:** Accepted — owner approved 2026-12-24; provider-risk experiments A/B/C deferred
- **Date:** 2026-12-24
- **Related:** [Phase 0 baseline report](phase-0-baseline-report.md), [database schema draft](../database-schema.md), [TMS integration specification](../tms-integration-spec.md)

## Context

RelayX must execute customer-approved TMS actions despite worker crashes, concurrent dispatch, timeouts, lost responses, rate limits, and incomplete provider guarantees. Current specifications agree on durable intent, idempotency keys, an outbox, and reconciliation, but conflict on write `5xx` handling and whether unchanged observed state makes a retry safe. The provider's idempotency scope, retention, payload-conflict behavior, concurrency semantics, and reconciliation coverage remain unverified.

This accepted decision makes only conservative, provider-independent commitments. It does not claim exactly-once execution or certify automatic TMS retries. No live TMS behavior was tested for this ADR.

## Accepted decisions

1. **Persist intent before side effects.** In one database transaction, persist the validated logical action, its immutable identity and canonical payload reference, and its outbox dispatch intent. Do not hold a database transaction open across a network request.
2. **Make action identity immutable.** A logical action has one stable idempotency key and canonical payload hash. Store the exact canonical payload in a restricted/encrypted location sufficient to reproduce an identical request. A changed payload is a new action only after the previous action is terminal or explicitly reconciled.
3. **Record each attempt before network I/O.** Atomically claim the dispatch work and durably record an attempt as `STARTED` before sending. Record later results as append-only attempt events; do not overwrite prior attempt evidence.
4. **Fence worker ownership.** A claim carries an owner, lease expiry, and monotonically increasing fencing token. The dispatch permit, `STARTED` attempt, action version, and outbox lease are committed atomically before network I/O. Every later local update compares the owner, token, and expected action version. A stale worker cannot obtain a new permit or update the action projection. Since the TMS does not accept RelayX fencing tokens, a worker that already holds a committed permit may still send late; expiry therefore never authorizes another dispatch.
5. **Fail closed on ambiguous outcomes.** Timeouts, connection resets, malformed responses, and write `5xx` responses enter `UNKNOWN_OUTCOME` and reconciliation. Treat `429` or another response as safely retryable only when an endpoint-specific provider contract establishes that the request was not applied. Respect `Retry-After` when a retry is known to be safe.
6. **Require endpoint-specific positive reconciliation evidence.** A stale or unchanged shipment projection is not proof that a write did not commit. The evidence rules below are the minimum for converting an ambiguous attempt to accepted. If the TMS does not expose the required correlation or authoritative value, retain `UNKNOWN_OUTCOME` and require human review. Never mint a new key to retry an ambiguous logical action.
7. **Gate automatic retries on provider guarantees.** Reuse the exact key and canonical payload for any authorized retry. Enable automatic retries only for endpoint-specific cases where the provider's idempotency and reconciliation semantics are established. Otherwise require human review. Do not describe this as exactly-once execution.
8. **Enforce action-specific single-flight in durable state.** The conflict matrix below governs outstanding intents for the same tenant and shipment. Conflicting actions cannot pass dispatch authorization until the earlier action has a known terminal result. Independent intents may coexist in the queue. Because same-shipment concurrent-write behavior is unverified, only one TMS write may be in flight per shipment until provider concurrency semantics are established.
9. **Model dispatch intent for actions and messages explicitly.** The outbox may dispatch TMS actions and outbound messages, so its schema must define aggregate ownership and deduplication for both instead of implying every outbox row belongs to exactly one action.
10. **Separate communication consent from operational authorization.** Consent gates outbound customer messages only. STOP immediately suppresses queued and future outbound messages/reminders and creates the TMS opt-out action; it does not cancel a separately confirmed, already-persisted operational action or an action already dispatched. New operational actions still require their own explicit authorization and policy checks. Human takeover pauses automated communication and new bot-originated actions; neither takeover nor STOP is evidence that an external TMS request can be canceled.

## Action conflict matrix

The matrix applies to active intents/effects for one tenant/shipment. `S` means the pair must serialize; `C` means both intents may remain pending independently; `D` means duplicate opt-out intents are deduplicated into one logical action. Same-type delivery actions with changed payloads serialize. A conflict remains held through `UNKNOWN_OUTCOME` and human review until the earlier external effect is authoritatively complete/replaced/cancelled or an explicitly recorded human disposition authorizes proceeding.

| Existing action / Proposed action | Reattempt | Address correction | Prepaid | RTO | Opt-out |
|---|---:|---:|---:|---:|---:|
| Reattempt | S | S | C | S | C |
| Address correction | S | S | C | S | C |
| Prepaid | C | C | S | S | C |
| RTO | S | S | S | S | C |
| Opt-out | C | C | C | C | D |

RTO serializes with every delivery/payment action because it is terminal for delivery. Reattempt and address correction serialize because either can change delivery execution context. Prepaid can coexist as an independent intent with reattempt or address correction, but not with RTO while payment is pending or ambiguous. An accepted `PREPAID_PENDING` response does not settle payment; that conflict remains held until authoritative payment disposition or an explicit human decision. Opt-out is a separate consent operation and never cancels an operational action. `C` does not authorize concurrent network writes: the one-in-flight-per-shipment rule remains until provider concurrency behavior is verified.

## Endpoint-specific positive reconciliation evidence

A well-formed 2xx response that identifies the requested shipment and returns the endpoint's accepted result is positive evidence for that endpoint's action. After a lost or malformed response, reconciliation may accept only the evidence below. A merely unchanged or stale projection is never evidence of non-application.

| Write operation | Positive evidence after an ambiguous response | What the available TMS data cannot prove; required disposition |
|---|---|---|
| Reattempt | Authoritative shipment state shows the requested `next_attempt.date` and `slot`, and a fresh correlated `REATTEMPT_SCHEDULED` event identifies this request or is provably newer than the recorded pre-dispatch baseline. | If the timeline lacks a request/event correlation and the current value could predate this attempt, outcome stays unknown; human review. A scheduled reattempt does not prove delivery completion. |
| Address correction | Authoritative shipment state contains an exact normalized match for every requested address field, with a fresh correlated update event or a versioned post-image newer than the recorded baseline. | The observed address response has no established event/version correlation contract. A matching but unversioned projection, partial address, or stale GET is insufficient; human review. |
| Prepaid conversion | Correlated payment-mode action acknowledgement/event establishes `PREPAID_PENDING`; persist a payment reference or a protected reference/hash for correlation. | `PREPAID_PENDING` and a payment link prove neither link creation after a lost response without correlation nor payment completion. No authoritative payment-status endpoint is established; payment completion requires separate verified evidence and otherwise human review. |
| RTO | Fresh authoritative `RTO_CONFIRMED` state plus a correlated `RTO_CONFIRMED` timeline event newer than the baseline. | A terminal-looking status without a fresh correlated event may predate this attempt. If event identity/order cannot be established, human review; do not retry an ambiguous RTO. |
| Opt-out | Authoritative `opted_out=true` plus a fresh correlated `CUSTOMER_OPTED_OUT` event for the requested shipment scope. Local append-only consent state independently proves RelayX suppression. | Shipment data cannot prove customer-wide/brand-wide scope or delivery-provider suppression scope. Keep local suppression active; missing or uncorrelated TMS evidence requires human review. |

If the provider does not expose the correlation, freshness, or scope needed by a row, the operation cannot be automatically reconciled from the current contract. Record the evidence gap and route it to a human; do not infer success or safe retry from absence.

## Proposed transaction/state boundaries

- **Action creation:** validate the confirmed outcome; persist action, immutable payload reference/hash, and outbox intent atomically.
- **Lease and dispatch authorization:** in one short transaction using database time, select only a ready row with no prior committed permit or unfinished attempt using `FOR UPDATE SKIP LOCKED`; compare the observed action/outbox versions and conflict key; increment the fencing token; set owner/expiry; write the one-shot dispatch permit and append `ATTEMPT_STARTED`; commit before network I/O. A rolled-back claim creates neither lease nor permit. The committed permit is consumed once and is not recreated merely because the lease expires.
- **External call:** send only the stored canonical payload and stable key through the TMS adapter.
- **Result:** in one transaction, append the response/transport event only if its attempt ID and recorded dispatch fence match, then conditionally update the action/outbox projection where tenant, expected action/outbox versions, lease owner, fence, and `lease_expires_at > clock_timestamp()` all match. If the compare-and-swap affects zero rows, commit the append-only evidence and a reconciliation event, but leave the projection unchanged; the current owner/reconciler decides the next state. A stale result can never overwrite newer state.
- **Reconciliation:** query authoritative provider state and correlated timeline evidence. Append the reconciliation result. Retry only when the endpoint-specific safe-retry condition is established; otherwise route to human review.
- **Recovery:** in this transaction design, every committed dispatch lease includes a permit and `STARTED` attempt. An expired lease with an unfinished attempt is `UNKNOWN_OUTCOME`; never issue a second permit automatically. Local fencing cannot revoke a request already authorized by the TMS adapter, and the provider does not accept RelayX's fence token. Reconciliation must precede any human-approved retry, which reuses the same key and payload only if provider semantics make that safe.

## Result provenance boundary for injected executors

A callable supplied for a test, evaluation, simulation, or fault-injection run is not a provider. Its return value must never be promoted to TMS-authoritative evidence solely because it contains an `ACCEPTED` status, a positive acknowledgement boolean, a response hash, an HTTP status, or provider-shaped fields.

The implementation guard is:

- An outcome is eligible for the trusted TMS-adapter path only when dispatch used the concrete `TmsActionExecutor`, that execution opened the concrete `TmsWriteClient`, and that client was constructed without an injected HTTP transport. The resulting capability is context-local, one-shot, and bound to the exact tenant/action/attempt/fencing token and exact result object; the recorder consumes it once. Concurrent calls cannot share provenance, and a marker cannot be replayed for a copied result or a different lease. Definitive `TmsWriteRejected` and ambiguous `TmsWriteOutcomeUnknown` exceptions are translated inside the concrete executor so only that exact trusted invocation can carry their typed outcome.
- Every other executor result is recorded as `EXECUTOR_RESULT_UNVERIFIED` with a redacted reason marker. For an unverified `ACCEPTED` or `REJECTED` claim, the persisted Action becomes `HUMAN_REVIEW`; response hashes, provider status, HTTP status and provider response projections are discarded. The timeline source remains `RELAYX`, never `TMS`, and no `REATTEMPT_ACCEPTED` event or recovery metric may be inferred.
- Lease-expiry recovery may inspect an unverified result event to avoid losing the fact that an executor returned, but it may finalize `ACCEPTED` or `REJECTED` only when the append-only result carries the recorder-minted `evidence_source=TMS_WRITE_ADAPTER` marker and the endpoint-specific positive/definitive result fields. A caller-supplied acknowledgement boolean or a legacy response event without that marker is insufficient.
- The dedicated attempt-event type is constrained by the model and PostgreSQL CHECK constraint and is introduced through the forward-only migration. Downgrade is refused while rows of this type remain, rather than deleting or rewriting attempt evidence.

This is an application composition/provenance boundary, **not cryptographic authentication of the provider**. It does not establish signed response receipts, signing-key rotation, authenticated webhook correlation, replay resistance, or independent proof from Delhivery. Those remain explicit provider-assurance requirements. A synthetic executor or mock transport can validate control flow, but it cannot pass M3 provider-write acceptance or M5 privacy approval.

## Schema changes required after owner acceptance

The current [physical schema draft](../database-schema.md) is not ready to implement without these changes:

- Represent a durable `STARTED` attempt and append-only attempt lifecycle events.
- Add outbox lease owner, lease expiry, and fencing/version fields with claim/recovery transaction semantics.
- Persist a one-shot dispatch permit and action version; make stale projection updates fail compare-and-swap checks.
- Store an immutable canonical payload reference in a restricted/encrypted store; the hash alone cannot reproduce a retry.
- Define action/outbox/message cardinality, state vocabularies, and database-enforced conflict keys from the action matrix.
- Persist operational authorization separately from communication consent, including the confirmation evidence and policy decision that authorized the action.
- Use the canonical conversation status vocabulary and active-index membership proposed in [ADR-004](adr-004-canonical-conversation-states.md); Action states such as `UNKNOWN_OUTCOME` remain separate.
- Define message-only STOP suppression, human-takeover behavior, the independent TMS opt-out action, and what cannot be canceled after external dispatch.

Do not create migrations until these schema decisions are accepted and the related status vocabularies and constraints have been reconciled.

## Provider-specific decisions intentionally left open

These are not established by this offline review and must not be assumed:

- Idempotency-key scope, TTL/retention, same-key/different-payload behavior, and concurrent duplicate semantics.
- Whether a particular `429`, `4xx`, or `5xx` guarantees no business effect.
- Whether shipment GET and timeline expose sufficient, fresh, correlated evidence for each action type.
- Whether every action endpoint supports idempotent retry with the same key and payload.
- Webhook authentication, event identity, and delivery/retry semantics.

Live validation requires separate, explicit owner authorization for each experiment and any associated synthetic shipment creation. Until then, these remain `UNVERIFIED`; offline mocks do not change that status.

## Alternatives considered

- **Blind retry after a timeout or `5xx`: rejected.** The provider may have committed the action before the response was lost.
- **Treat unchanged shipment state as proof of non-commit: rejected.** The projection may be stale or may omit the relevant action evidence.
- **Claim exactly-once execution: rejected.** RelayX cannot guarantee the behavior of an external provider with unverified idempotency semantics.
- **Finalize the physical schema immediately: deferred.** The current draft lacks required attempt, lease, payload, and consistency details; final schema edits follow owner acceptance of this ADR.

## Acceptance gate

This ADR was approved by the project owner on 2026-12-24. Experiments A/B/C are explicitly deferred for the initial build, and their provider-specific guarantees remain UNVERIFIED. This approval accepts the residual risk only for proceeding with a conservative implementation; it does not certify provider idempotency, same-key payload-conflict behavior, concurrent duplicate semantics, retryable status codes, or reconciliation correlation.


## Decision and implementation status — 2026-12-24

- ADR-002 is **Accepted** by the project owner for the conservative local backend foundation.
- Experiments P0-TMS-A/B/C are deferred for the initial build; provider idempotency, changed-payload conflict, concurrency and reconciliation correlation remain **UNVERIFIED**.
- The accepted implementation constraints are mandatory: one TMS write in flight per shipment; immutable action identity and exact protected payload; durable STARTED attempt plus one-shot permit before I/O; ambiguous outcomes enter UNKNOWN_OUTCOME and reconciliation/HUMAN_REVIEW; no blind retry and no new idempotency key for an ambiguous logical action.
- Phase 1 may create the Action, ActionAttempt, ActionAttemptEvent, ActionDispatchPermit and Outbox schema. It must not execute TMS writes or claim the provider guarantees are validated.
- See [ADR-004](adr-004-canonical-conversation-states.md) for the accepted conversation lifecycle contract and [ADR-005](adr-005-backend-foundation-technology.md) for Phase 1 technology/tenant boundaries.
- No migration or runtime behavior is considered verified until PostgreSQL CI passes on the exact reviewed branch head.

## Phase 3B implementation record — 2026-12-24

Implementation is being accumulated on `phase/3b-durable-action-dispatcher` from main `f7a7bca355b0a6d0f783d6a831e7892cf575d654`.

**Accepted implementation details:**
- `Action.version` is the optimistic concurrency token for the Action projection.
- Each dispatch permit references one outbox row and the exact Action version; the database enforces same-tenant, same-action linkage and one permit per outbox row.
- Claiming uses a Shipment row lock to serialize same-shipment decisions, stable Action row ordering, and `FOR UPDATE SKIP LOCKED` for independent outbox workers.
- Claim, STARTED attempt, fence and permit are persisted in one short transaction; commit precedes network I/O.
- Result events are append-only. A stale worker can append evidence but cannot update the current action/outbox projection.
- Expired permits never become dispatchable again. If no positive result evidence exists, the Action becomes `UNKNOWN_OUTCOME` and is routed to human review when correlated provider reads are unavailable.
- Same-key retry requires a latest human disposition with fresh, exact endpoint-specific no-effect and retry-safety evidence. The action key and canonical payload remain unchanged.
- The separate write adapter remains disabled by default and no live provider write is part of validation.

**Implementation status:** code and tests are authored on the Phase 3B branch; exact-head test/CI verification remains pending. This record does not claim provider-side exactly-once behavior or complete automated reconciliation.
### Phase 3B implementation refinements

- Same-tenant idempotency-key creation is serialized with a transaction-scoped PostgreSQL advisory lock, including the no-existing-row case. The unique database constraint remains authoritative.
- The dispatcher and lease reaper share the lock order OutboxEvent → Action → ActionAttempt. Result evidence is appended only after action/attempt/permit/outbox identities have been checked under those locks.
- A pending Action with an unexpected prior STARTED attempt becomes UNKNOWN_OUTCOME; a retry lacking persisted fresh endpoint proof and human approval becomes HUMAN_REVIEW; both paths are audited.
- Missing attempt/permit evidence on an expired lease is audited and routed to human review rather than creating another permit.

### Phase 3B live-write authorization gates

- Intent creation checks that the shipment's tenant-scoped Brand row allowlists the proposed ActionType.
- Claim and pre-send validation independently re-read the Brand allowlist and require Tenant.config.tms_writes_enabled to be literal true.
- A permissive caller snapshot is not sufficient: process/global enablement, tenant database toggle, tenant snapshot, brand allowlist, action allowlist, and dry-run state must all authorize the write.
- The database tenant flag defaults to disabled because a missing key or non-boolean value is not true.