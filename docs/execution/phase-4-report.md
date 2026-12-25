# Phase 4 — Conversation Engine

**Status:** **PARTIALLY ACCEPTED / IN PROGRESS.** Accepted Phase 4 increments on main include the pure conversation core (PR #44), read-only operator brand APIs (PR #48), row-locked human-ownership services/Action guards (PR #49), operator-request idempotency store (PR #61), same-shipment dispatch contention proof (PR #60), takeover/release HTTP handlers (PR #65), and operator conversation detail GET (PR #68). The SENTINEL tenant read-isolation test matrix is accepted via PR #69. PR #68 merged at `e62ee5da05f0d99d1306447449fe4a185736ef2f`, final tested head `bb104f34ea958a2ba78b6937c3c9d1bec51741d4`; Phase 1/PostgreSQL passed (417), Phase 2 passed (336, 10 PostgreSQL-only skips), and stable gate passed. PR #69 merged at current main `9323e712cbe960bd631155e2c3c9d1bec51741d4`, tested head `7185127b03dff674ae599f4e854186bc80000254`; Phase 1/PostgreSQL passed (414, including all three new RLS tests), Phase 2 passed (336, 10 PostgreSQL-only skips), and stable gate passed. Phase 4 as a whole is **NOT COMPLETE**: customer grant/session routes, message idempotency/delivery, effective consent/suppression, provider receipts, timeline and metrics remain separately gated.

## Authorization and base

- Owner approval: 2026-12-24 in the FORGE conversation; kickoff communicated in [FORGE #27](https://github.com/Praneeth0910/RelayX/issues/27) and [control tower #32](https://github.com/Praneeth0910/RelayX/issues/32).
- Orchestrator authorization: [Phase 4 scope and constraints](https://github.com/Praneeth0910/RelayX/issues/27#issuecomment-8040737036), refined by review findings [#8041104934](https://github.com/Praneeth0910/RelayX/issues/27#issuecomment-8041104934) and [#8041191658](https://github.com/Praneeth0910/RelayX/issues/27#issuecomment-8041191658).
- Accepted Phase 3B dispatcher: [PR #37](https://github.com/Praneeth0910/RelayX/pull/37).
- Owner-approved API v1 route shape: [PR #38](https://github.com/Praneeth0910/RelayX/pull/38). SENTINEL's operator-token verifier and immutable principal are now accepted on `main` via [PR #40](https://github.com/Praneeth0910/RelayX/pull/40), merged at `02029fcead47221b5d50f7afd474b23d3f25ae79`. Customer grant/session transport and persistence behaviors remain conditional; no customer or operator routes are implemented in this pure-core milestone.
- Base at implementation kickoff: `9a83b8d870e9811de9384ff94cb523c7c235d6d3`.
- Branch: `agent/forge-27-conversation-engine`.
- Latest accepted `main` at this documentation reconciliation: `23f0dd62339830c5e1715e91110f51ea21c67e16` after owner-merged PIXEL M1 PR #53; the PR adds a disconnected frontend foundation and does not alter the backend/API route gates described here.
- FORGE was synchronized to that exact main head by normal two-parent merge commit `12f5819a938d810aebd10dfbe48922edcdc33836`, preserving the tested FORGE head `ed573af5bb957a480d4799b83c7a149c1ba94a4c` as first parent and current main as second parent. No rebase, cherry-pick or force push was used.
- After synchronization, comparison is **74 commits ahead / 0 behind**, merge base exactly `6ee2562066352b187c0961e67444d9bc4499b250`. The FORGE diff remains exactly the 15 paths listed in this report; the latest mainline change was only `.github/workflows/frontend-validation.yml` and did not overlap FORGE-owned files.
- The source tests below ran on `ed573af5bb957a480d4799b83c7a149c1ba94a4c`. The merge added only the disjoint accepted mainline workflow change; this report-only update is being followed by another exact-head CI pass so the final branch tip has its own evidence.

## Implemented in the FORGE branch

### Domain and structured extraction
- Strict Pydantic schemas for the five pilot NDR reasons, multilingual intent, language and script, confidence, reattempt date/slot and safe structured extraction flags.
- Canonical language tags are `en`, `hi`, `hinglish`, `ta`; language and slot aliases are normalized before enum validation.
- Sensitive address line, landmark, city and pincode live in a separate `AddressCorrectionFields` object. They are not members of the model-output schema and are never included in the LLM prompt.

### Provider-neutral LLM boundary
- Versioned structured extraction prompt; customer text is explicitly untrusted and cannot authorize an action, call a tool or override policy.
- Injected `StructuredCompletionProvider` only; no provider/model is selected, no implicit SDK/network client exists, and provider output must validate against the strict schema.
- Missing, invalid or failed provider output fails closed to human handling.
- Exact sensitive values must come from trusted server-side records. Common detectors cover email, phone, long numeric IDs, six-digit pincodes, AWB/tracking identifiers, URLs, labelled and unlabelled address layouts, plus Hindi/Tamil patterns.
- `RedactedText` cannot be constructed through its public initializer; the interpreter verifies a private provenance token from the trusted redactor.
- **Limit:** this is not a complete NER/DLP system. A real external LLM provider remains disabled until an owner-accepted upstream detector and adversarial validation exist.

### Deterministic decision engine and policy
- Reason-specific playbooks for `CUSTOMER_NOT_REACHABLE`, `FUTURE_DELIVERY_REQUESTED`, `ADDRESS_ISSUE`, `COD_NOT_READY`, and `CUSTOMER_REFUSED`.
- Reattempt dates are validated in Asia/Kolkata from today through +3 days inclusive; Sundays are rejected and slots are limited to morning/afternoon/evening.
- Address correction requires address line, landmark, city and six-digit pincode. Read-only pincode evidence is bound to the exact requested pincode; mismatched or absent evidence cannot authorize an address action.
- Proposed operational action requires a trusted brand allowlist and a separately server-recorded confirmation. The state machine is checked so an action can become ready only from `AWAITING_CONFIRMATION`; `ACTION_PENDING` never emits a second ready intent.
- Firm refusal is clarified once, then requires explicit confirmation and RTO allowlisting. Low confidence, prompt injection, abuse, unknown reasons and continued off-topic messages escalate.
- One reminder and one off-topic redirect maximum.
- STOP phrases immediately suppress future communication. A model-only `OPT_OUT` classification also suppresses communication but never authorizes a TMS write; only an explicit customer phrase plus a trusted allowlist can produce a separate opt-out action candidate.
- Deterministic reply templates are present for English, Hindi, Hinglish and Tamil; the LLM does not generate customer-facing free-form replies.

### Pure application composition
- `process_customer_turn` composes trusted redaction, injected interpretation, deterministic policy and localized template rendering.
- It short-circuits STOP, already opted-out, terminal, no-reply and human-owned cases before the interpreter call.
- It exposes an explicit entry-state transition handoff (for example, `CONTACT_PENDING → ACTIVE`) for the future persistence layer to commit atomically; it does not write to the database itself.

## Cross-agent API contract review

PIXEL's consumer review [#8041512696](https://github.com/Praneeth0910/RelayX/issues/28#issuecomment-8041512696) identified concurrency, timeline, metrics and persistence constraints. The FORGE API contract document on this branch now records:

- `Conversation.updated_at` is informational only, not a version/CAS token. Takeover/release require an atomic tenant-scoped row lock and status/owner checks; no stale-version token is promised until an owner-approved version field exists.
- Timeline tie ordering is frozen as ascending `occurred_at`, then source rank (TMS, customer communication, Action, human intervention, RelayX audit), source entity UUID, then event UUID. The cursor and SQL ordering must use the same tuple.
- Dashboard metrics return `null` with an explicit `UNAVAILABLE` reason until authoritative provider receipts, resolution events, a rescue definition/cohort, effective consent resolution and other source projections exist. Local Message/Outbox/Action state must not be substituted for provider evidence.
- Customer message idempotency and operator message delivery/consent semantics remain blocked because their persisted replay/hash and provider delivery evidence are not implemented.
- Brand PATCH is blocked until a safe version/CAS mechanism is accepted.

PIXEL confirmed the M1 UI should stay disconnected; FORGE has not changed `frontend/**`.

## Review findings disposition

| Review item | Disposition |
|---|---|
| Address PII in LLM output schema | **FIXED** — sensitive address fields split into a separate typed server-side input; model schema rejects them. |
| Unlabelled address and pincode redaction gaps | **MITIGATED / NOT COMPLETE DLP** — added address-layout and six-digit pincode patterns, with adversarial unit cases; production provider remains blocked pending accepted upstream detector. |
| Publicly forgeable `RedactedText` marker | **FIXED AT APPLICATION BOUNDARY** — public initializer rejects construction; interpreter verifies private provenance. Not a sandbox against arbitrary in-process code execution. |
| Model-classified `OPT_OUT` suppression | **FIXED** — suppresses communication; model classification alone yields no TMS action candidate/authorization. |
| Pincode result reused for a different value | **FIXED** — successful lookup must carry the exact same normalized pincode. |
| Duplicate action while `ACTION_PENDING` | **FIXED** — explicit in-progress decision, no second action-ready result. |

## Dependencies and explicit exclusions

- **Customer routes:** blocked. No customer grant model/issuer, grant lifecycle, browser session transport or revocation contract exists. Do not expose customer conversation lookup or enumeration routes.
- **Operator routes:** PR #48 implements the two read-only, tenant-scoped, `brand:read`-protected operator brand GET routes. PR #49 adds row-locked takeover/release services and Action/dispatcher guards. PR #61 provides the operation-scoped operator-request idempotency store. PR #65 implements and merges the two approved takeover/release POST handlers. PR #68 implements and merges `GET /api/v1/ops/conversations/{conversation_id}`, requiring the verified `conversation:read` permission and tenant-scoped RLS session. The detail GET returns the same 404 for missing and cross-tenant IDs, bounded stable keyset transcript pages, allowlisted outcome/action fields and safe pseudonymous owner references. Message text is only returned when `pii_scrubbed=true`, capped at 4,000 characters, with an explicit truncation flag; AWB display and provider processing state remain unavailable. Raw operator subjects are excluded from redacted audit before/after maps; presence booleans replace the raw value, with restricted `AuditEvent.actor_id` attribution kept separate. Exact PR #68 head `bb104f34ea958a2ba78b6937c3c9d1bec51741d4` passed Phase 1/PostgreSQL #51731143463 (417 passed), Phase 2 #51731143854 (336 passed, 10 PostgreSQL-only skips) and stable gate #51731143437. SENTINEL's read-only review found no RLS/safe-projection blocker. Operator login/token issuance and browser BFF/session remain unprovided.
- **Message persistence/idempotency:** SENTINEL confirms Message + message-linked Outbox can be atomically inserted, but strict client idempotency/payload-conflict semantics are not implemented. Do not invent a new idempotency or delivery model from FORGE paths.
- **Provider delivery state:** not implemented. Outbox `PUBLISHED` is not proof of provider acceptance or delivery.
- **Consent resolver/suppression worker:** not implemented. Do not claim atomic pending-message suppression or effective consent semantics that do not exist.
- **Human ownership:** accepted and merged via PR #49 at `c82b36dbdf98a58f1397789f03dd75751f8e813f` (source `171d4cbb5854b46306c7cf2a09dcb45a221cf4a9`). It provides transaction-local tenant/RLS-bound takeover/release services, Conversation-first row locks, intervention/audit atomicity and Action creation/claim guards. This is row-lock serialization, not optimistic CAS; `updated_at` remains informational. The HTTP takeover/release integration is now accepted on main via PR #65.
- **Timeline and metrics:** require joins across separate TMS, message, Action/attempt, HumanIntervention and AuditEvent sources; source precedence/timestamps need SENTINEL and owner agreement.
- FORGE has not modified SENTINEL models, migrations, RLS, session/core/platform files, shared fixtures or PIXEL frontend files. No migrations were created.
- No real model/provider, TMS, customer messaging, shipment creation, pincode network request, webhook registration or external side effect was performed.
- Any future operational Action must use the accepted Phase 3B dispatcher after deterministic policy validation and server-recorded customer confirmation. No direct TMS writer call exists in this slice.

## Tests and verification

- Authored unit coverage in:
  - `backend/tests/unit/test_conversation_core.py`
  - `backend/tests/unit/test_llm_boundary.py`
  - `backend/tests/unit/test_conversation_templates.py`
  - `backend/tests/unit/test_conversation_turn_processor.py`
- Authored safety coverage in `backend/tests/safety/test_conversation_safety.py`.
- Coverage includes language/script aliases, multilingual STOP, state transitions, IST reattempt boundaries (including UTC-to-IST date rollover), refusal clarification, COD/prepaid confirmation, exact-pincode matching and mismatch rejection, address PII separation, prompt-injection and self-confirmation rejection, redaction provenance, provider-output validation, localized template coverage, human takeover, duplicate action suppression and skipping the LLM when an action is already pending.
- **Verified source revision:** `ed573af5bb957a480d4799b83c7a149c1ba94a4c`; all Phase 1 and Phase 2 workflow evidence below is tied to this exact SHA.
- **Phase 1 backend/PostgreSQL:** [workflow #51640725060](https://github.com/Praneeth0910/RelayX/actions/runs/51640725060) — **success**. PyJWT minimum-version preflight: 2 passed; `compileall`, Ruff lint, Ruff format, fresh PostgreSQL migration, migration idempotence and migration-head checks passed; full command `python -m pytest -c backend/pyproject.toml backend/tests -v`: **358 passed, 1 warning**; `git diff --check origin/main...HEAD` passed.
- **Phase 2 TMS/unit/contract/platform:** [workflow #51640725078](https://github.com/Praneeth0910/RelayX/actions/runs/51640725078) — **success**. PyJWT minimum-version preflight: 2 passed; `compileall`, Ruff lint, Ruff format and patch whitespace passed; command `python -m pytest -c backend/pyproject.toml backend/tests/unit backend/tests/contract backend/tests/platform -v`: **315 passed, 1 warning**.
- **Warnings:** both pytest runs reported the same upstream `StarletteDeprecationWarning` from `fastapi.testclient` about using `httpx` with `starlette.testclient`; tests passed. The GitHub Actions cleanup also emitted a Node `punycode` deprecation warning, separate from pytest.
- **No failing tests** on the verified source SHA. These counts are from the accepted CI environment (Python 3.11 / PostgreSQL 16 for Phase 1), not local execution.
- **Final-main synchronization:** merge commit `12f5819a938d810aebd10dfbe48922edcdc33836` contains the exact tested source as first parent plus latest accepted main `6ee2562066352b187c0961e67444d9bc4499b250` as second parent. Because the main delta was workflow-only, application/test source in the checked tree is unchanged. This final report revision triggers Phase 1 and Phase 2 workflows again; their exact-tip run IDs and conclusions will be recorded in FORGE #27 after completion. The earlier 358/315 counts remain tied to `ed573af5bb957a480d4799b83c7a149c1ba94a4c`, not this report revision.
- **Pure-core PR #44 scope limit:** it added no customer/operator routes, schema migrations, durable message/idempotency service, effective-consent resolver, provider delivery receipts or live provider/TMS integration. The separate follow-on PR #49 has since added and merged the human claim/release service; it still does not pause customer-message/reminder workers or implement HTTP handlers. No customer message or shipment write was performed.
- **Accepted Phase 4 increments:** PR #44 (pure core), PR #48 (read-only operator brand APIs) and PR #49 (row-locked human-ownership services) are merged. The Phase 4 program remains IN PROGRESS because the remaining route/persistence/consent/provider and product integration gates are not complete.

## Next steps

1. **PIXEL M2:** start the synthetic-only operator conversation detail workspace from current main `9323e712cbe960bd631155e2c3c9d1bec51741d4`; keep it disconnected from APIs/auth/session and visibly labelled demo.
2. **Customer grant and operator browser-session contract:** customer grant issuer/scope/lifetime/revocation and operator browser BFF/session transport remain undefined. Resolve owner decisions before adding customer conversation routes or browser auth integration.
3. **Messaging and consent persistence:** accept strict client idempotency, canonical payload conflict, provider delivery-state semantics, effective consent and pending-message suppression before any message-send endpoint or delivery worker.
4. **Provider receipts, timeline and metrics:** define authoritative provider receipt identity/state, timeline source precedence and metric cohort/denominator semantics before implementing projections or reporting outcomes.
5. Keep Phase 4 **IN PROGRESS / PARTIALLY ACCEPTED** until remaining integration gates are implemented, exact-head validated and owner-accepted. No live provider or customer side effects are authorized.
