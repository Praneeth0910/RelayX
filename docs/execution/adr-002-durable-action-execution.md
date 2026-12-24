# ADR-002 — Durable Action Execution

- **Status:** Proposed; owner review and acceptance required
- **Date:** 2026-12-24
- **Related:** [Phase 0 baseline report](phase-0-baseline-report.md), [database schema draft](../database-schema.md), [TMS integration specification](../tms-integration-spec.md)

## Context

RelayX must execute customer-approved TMS actions despite worker crashes, concurrent dispatch, timeouts, lost responses, rate limits, and incomplete provider guarantees. Current specifications agree on durable intent, idempotency keys, an outbox, and reconciliation, but conflict on write `5xx` handling and whether unchanged observed state makes a retry safe. The provider's idempotency scope, retention, payload-conflict behavior, concurrency semantics, and reconciliation coverage remain unverified.

This proposal makes only conservative, provider-independent decisions. It does not claim exactly-once execution or certify automatic TMS retries. No live TMS behavior was tested for this ADR.

## Proposed decisions

1. **Persist intent before side effects.** In one database transaction, persist the validated logical action, its immutable identity and canonical payload reference, and its outbox dispatch intent. Do not hold a database transaction open across a network request.
2. **Make action identity immutable.** A logical action has one stable idempotency key and canonical payload hash. Store the exact canonical payload in a restricted/encrypted location sufficient to reproduce an identical request. A changed payload is a new action only after the previous action is terminal or explicitly reconciled.
3. **Record each attempt before network I/O.** Atomically claim the dispatch work and durably record an attempt as `STARTED` before sending. Record later results as append-only attempt events; do not overwrite prior attempt evidence.
4. **Fence worker ownership.** Claims carry an owner, expiry, and monotonically increasing fencing/version token. A stale worker cannot finalize state after losing its lease. Lease expiry alone does not prove that the external request did not complete.
5. **Fail closed on ambiguous outcomes.** Timeouts, connection resets, malformed responses, and write `5xx` responses enter `UNKNOWN_OUTCOME` and reconciliation. Treat `429` or another response as safely retryable only when an endpoint-specific provider contract establishes that the request was not applied. Respect `Retry-After` when a retry is known to be safe.
6. **Require positive reconciliation evidence.** A stale or unchanged shipment projection is not proof that a write did not commit. Accept a write only on authoritative, correlated evidence; if the GET/timeline cannot distinguish the outcome, retain `UNKNOWN_OUTCOME` and route to human review. Never mint a new key to retry an ambiguous logical action.
7. **Gate automatic retries on provider guarantees.** Reuse the exact key and canonical payload for any authorized retry. Enable automatic retries only for endpoint-specific cases where the provider's idempotency and reconciliation semantics are established. Otherwise require human review. Do not describe this as exactly-once execution.
8. **Enforce single-flight in durable state.** Serialize conflicting actions for the same tenant/shipment using a database-enforced invariant or transactionally acquired lock, held until the earlier action is terminal or reconciled.
9. **Model dispatch intent for actions and messages explicitly.** The outbox may dispatch TMS actions and outbound messages, so its schema must define aggregate ownership and deduplication for both instead of implying every outbox row belongs to exactly one action.
10. **Treat consent and takeover as dispatch gates.** Recheck consent and backend human-ownership state at the dispatch boundary and atomically prevent new queued work from being claimed after suppression/takeover. Once an external send has been dispatched, do not promise it can be canceled unless the provider confirms cancellation.

## Proposed transaction/state boundaries

- **Action creation:** validate the confirmed outcome; persist action, immutable payload reference/hash, and outbox intent atomically.
- **Dispatch claim:** claim one eligible outbox row, establish lease/fencing data, and append `ATTEMPT_STARTED` atomically; commit before network I/O.
- **External call:** send only the stored canonical payload and stable key through the TMS adapter.
- **Result:** append the response/transport result and update the action projection in one transaction. If the worker lost its fence or the outcome is ambiguous, do not overwrite newer state; schedule reconciliation.
- **Reconciliation:** query authoritative provider state and correlated timeline evidence. Append the reconciliation result. Retry only when the endpoint-specific safe-retry condition is established; otherwise route to human review.
- **Recovery:** an expired lease with an unfinished attempt is an unknown external outcome, not proof of failure. Reconcile before another dispatch.

## Schema changes required after owner acceptance

The current [physical schema draft](../database-schema.md) is not ready to implement without these changes:

- Represent a durable `STARTED` attempt and append-only attempt lifecycle events.
- Add outbox lease owner, lease expiry, and fencing/version fields with claim/recovery transaction semantics.
- Store an immutable canonical payload reference in a restricted/encrypted store; the hash alone cannot reproduce a retry.
- Define action/outbox/message cardinality, state vocabularies, and a database-enforced single-flight invariant.
- Align active conversation status values with the canonical workflow state machine.
- Define the consent/takeover dispatch boundary and clarify what cannot be canceled after external dispatch.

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

This ADR is a proposal, not an accepted decision. The owner must accept or revise it, explicitly accept any residual provider risks, and approve the schema direction before Phase 1 proceeds. Phase 0 remains blocked until that review is recorded.
