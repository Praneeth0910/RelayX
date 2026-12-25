# Phase 4 — Conversation Engine

**Status:** **PARTIALLY ACCEPTED / IN PROGRESS.** The pure conversation core (PR #44), operator brand APIs (PR #48), human-ownership service/Action guards (PR #49), SENTINEL P0 operator idempotency (PR #61), FORGE P5 same-shipment contention proof (PR #60), stable required PR gate (PR #62), P7 design-only deployment/observability proposal (PR #63), canonical status documentation (PR #64/#67), operator takeover/release routes (PR #65), operator conversation detail GET (PR #68) and PostgreSQL tenant read-isolation matrix (PR #69) are owner-merged. Current main is `9323e712cbe960bd631155e2c3c9d1bec51741d4`.

PR #68 merged at `e62ee5da05f0d99d1306447449fe4a185736ef2f`. Its exact tested PR head `2e6d8925ea81cdb71e2c56d8c956ebde93a9f095` passed Phase 1/PostgreSQL #51730709540 (417 passed, 1 warning), Phase 2 #51730709553 (336 passed, 10 PostgreSQL-only skips, 1 warning), and stable required gate #51730709616. Six §5.3 detail API PostgreSQL tests and two audit-redaction privacy regression tests passed.

PR #69 merged at `9323e712cbe960bd631155e2c3c9d1bec51741d4`. Its exact tested PR head `7185127b03dff674ae599f4e854186bc80000254` passed Phase 1/PostgreSQL #51730891932 (414 passed, 1 warning), Phase 2 #51730891893 (336 passed, 10 PostgreSQL-only skips, 1 warning), and stable required gate #51730891911. All three new PostgreSQL read-isolation tests passed across the eight-table conversation graph.

The PR #68 security correction also removes raw operator subjects from redacted takeover/release audit JSON by recording owner-presence booleans while preserving restricted actor attribution in its existing field. Phase 4 as a whole is **NOT COMPLETE**: customer grant/session routes, message idempotency/delivery, consent/suppression, provider integration/receipts, unified timeline and metrics remain separately gated.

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
- **Operator routes:** PR #48 implements the read-only tenant-scoped `brand:read`-protected operator brand GET routes. PR #49 implements row-locked human-ownership takeover/release primitives and Action/dispatcher guards. SENTINEL P0 operator idempotency is accepted via PR #61. FORGE's `POST /api/v1/ops/conversations/{conversation_id}/takeover` and `POST /api/v1/ops/conversations/{conversation_id}/release` are implemented and accepted on main via PR #65 at merge commit `8fda9219353a9b9fe55be324d8eed6a3d935da1d`. Exact PR head `226d29d0a7e23421436614125496e40a0c90c20c` passed Phase 0 Ubuntu/Windows, Phase 1/PostgreSQL (411 passed, 1 warning), Phase 2 (336 passed, 10 PostgreSQL-only skips, 1 warning) and stable `RelayX / required-pr-gate`. Replay uses P0's operation-scoped uniqueness and allowlisted projection; same raw key across distinct operations is independently valid, and same-scope changed payload returns `409 IDEMPOTENCY_KEY_REUSED`. Operator IdP/login/token issuance and browser BFF/session delivery remain unprovided.

- **Operator conversation detail:** accepted on main via PR #68: `GET /api/v1/ops/conversations/{conversation_id}`, protected by verified `conversation:read`. Explicit tenant predicates + transaction-local RLS, same 404 for missing/cross-tenant IDs, stable bounded keyset transcript pages, and allowlisted Conversation/Shipment/NDR/Outcome/Action/Intervention projection. Message text is returned only when `pii_scrubbed=true`; ciphertext, provider message IDs, raw operator subject, AWB ciphertext/HMAC, arbitrary outcome JSON and action payload/key material are not selected. AWB display and provider processing/delivery state are explicitly unavailable where no approved resolver/evidence exists. The exact PR head `2e6d8925ea81cdb71e2c56d8c956ebde93a9f095` passed 417 PostgreSQL backend tests, 336 Phase 2 tests / 10 PostgreSQL-only skips, and the stable required gate.
- **Audit privacy correction:** also accepted via PR #68 under owner authorization. Takeover `after_redacted` and release `before_redacted` now store `human_owner_present: true`, not raw operator subject. Restricted `AuditEvent.actor_id` attribution remains in its existing field; it is not duplicated in redacted JSON. Both transitions have regression coverage asserting subject absence.
- **Conversation graph tenant read isolation:** accepted via SENTINEL PR #69, test-only. PostgreSQL tests use two separate sessions to verify tenant-local reads for Conversation, Message, Shipment, NdrEvent, ConversationOutcome, HumanIntervention, Action and ConsentRecord; absent context returns no rows; transaction-local context resets after commit and rollback. Exact PR head `7185127b03dff674ae599f4e854186bc80000254` passed 414 PostgreSQL tests, 336 Phase 2 tests / 10 PostgreSQL-only skips, and the stable required gate.
- **Message persistence/idempotency:** SENTINEL confirms Message + message-linked Outbox can be atomically inserted, but strict client idempotency/payload-conflict semantics are not implemented. Do not invent a new idempotency or delivery model from FORGE paths.
- **Provider delivery state:** not implemented. Outbox `PUBLISHED` is not proof of provider acceptance or delivery.
- **Consent resolver/suppression worker:** not implemented. Do not claim atomic pending-message suppression or effective consent semantics that do not exist.
- **Human ownership:** accepted and merged via PR #49 at `c82b36dbdf98a58f1397789f03dd75751f8e813f` (source `171d4cbb5854b46306c7cf2a09dcb45a221cf4a9`). It provides transaction-local tenant/RLS-bound takeover/release services, Conversation-first row locks, intervention/audit atomicity and Action creation/claim guards. This is row-lock serialization, not optimistic CAS; `updated_at` remains informational. HTTP integration is accepted on main via PR #65; PR #68 additionally removes raw owner subject from redacted audit JSON while preserving restricted actor attribution.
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

1. **PIXEL M2 synthetic workspace:** build only the owner-authorized disconnected operations conversation workspace in `frontend/**`, with a persistent DEMO / SYNTHETIC DATA disclosure, safe display values, accessible pending/empty/error/pagination states and no API/auth/live data/takeover controls. This is a product demo increment, not Phase 6 acceptance.
2. **Customer grant and operator browser-session contract:** customer grant issuer/scope/lifetime/revocation and operator browser BFF/session transport are still undefined. Resolve the owner decisions and security boundary before adding customer conversation routes or browser auth integration.
3. **Messaging and consent persistence:** SENTINEL/owner must accept strict client idempotency, canonical payload conflict, provider delivery-state semantics, effective consent and pending-message suppression before operator message submission is implemented.
4. **Provider receipts, timeline and metrics:** define authoritative provider receipt identity/state, timeline event precedence and metric cohort/denominator semantics before implementing projections or reporting outcomes.
5. Keep Phase 4 marked **IN PROGRESS / PARTIALLY ACCEPTED** until the remaining integration gates are implemented, exact-head validated and owner-accepted. No live provider or customer side effects are authorized by this report.
