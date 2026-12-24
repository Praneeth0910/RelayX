# Phase 4 — Conversation Engine

**Status:** IN PROGRESS — first pure-core implementation slice on a FORGE-owned branch. No customer/operations API integration or provider calls are enabled yet.

## Authorization and base

- Owner approval: 2026-12-24 in the FORGE conversation; implementation kickoff recorded in [FORGE #27](https://github.com/Praneeth0910/RelayX/issues/27).
- Orchestrator authorization: [FORGE Phase 4 scope](https://github.com/Praneeth0910/RelayX/issues/27#issuecomment-8040737036).
- Accepted Phase 3B dispatcher: [PR #37](https://github.com/Praneeth0910/RelayX/pull/37).
- Accepted API v1 contract proposal: [PR #38](https://github.com/Praneeth0910/RelayX/pull/38).
- Base at implementation kickoff: `9a83b8d870e9811de9384ff94cb523c7c235d6d3`.
- Branch: `agent/forge-27-conversation-engine`.

## Scope

Implement the pure conversation application/domain layer: multilingual extraction schema, PII-minimizing provider-neutral LLM boundary, reason-specific deterministic dialogue policy, reattempt/address validation, confirmation gates, STOP suppression, one-reminder/human handoff, and synthetic unit/safety tests.

## Explicit exclusions / dependencies

- Customer bootstrap/read/message routes remain blocked until a narrowly scoped customer grant and anti-enumeration lifecycle are separately owner-approved.
- Operator routes remain blocked until SENTINEL's operator principal interface and test suite are accepted/merged.
- Message/outbox persistence semantics, consent transactions and human ownership details require SENTINEL's response in #30. No FORGE schema/migration/RLS/fixture changes.
- No LLM provider or model is selected. The interpreter accepts an injected structured-output provider; no implicit network client exists.
- The current redaction helper masks known server-side sensitive values and common PII patterns. It is not a complete NER/DLP system; any real external provider integration remains blocked until an approved upstream detector is integrated.
- No live TMS calls, customer messages, synthetic shipment creation, opt-out calls or external writes. Address pincode validation is injected from the read-only TMS boundary.
- Any operational Action must use the accepted Phase 3B dispatcher after deterministic policy validation and server-recorded customer confirmation.

## Initial implementation checkpoint

The initial code slice adds typed structured extraction, language/script normalization, reason-specific deterministic decisions, IST reattempt validation (today through +3 days, no Sundays), full address-field validation, fail-closed pincode serviceability, immediate communication suppression for STOP, one reminder maximum, refusal clarification, and provider-neutral structured output validation. Model output cannot self-assert confirmation, consent, operator ownership or a dispatcher permit.

## Verification

- Commands: pending exact-head CI after the code and tests are committed.
- Unit/safety tests: authored; execution pending.
- Full PostgreSQL/integration/evaluation gates: pending; no DB or evaluator path changed in this initial slice.
- No provider/TMS network calls were made.
