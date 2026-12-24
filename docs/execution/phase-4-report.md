# Phase 4 — Conversation Engine

**Status:** IN PROGRESS — internal pure-core and injected-provider application slice implemented; repository tests/CI have not yet been executed on this branch. Protected route, database and real provider integration remain blocked by explicit dependencies.

## Authorization and base

- Owner approval: 2026-12-24 in the FORGE conversation; kickoff communicated in [FORGE #27](https://github.com/Praneeth0910/RelayX/issues/27) and [control tower #32](https://github.com/Praneeth0910/RelayX/issues/32).
- Orchestrator authorization: [Phase 4 scope and constraints](https://github.com/Praneeth0910/RelayX/issues/27#issuecomment-8040737036), refined by review findings [#8041104934](https://github.com/Praneeth0910/RelayX/issues/27#issuecomment-8041104934) and [#8041191658](https://github.com/Praneeth0910/RelayX/issues/27#issuecomment-8041191658).
- Accepted Phase 3B dispatcher: [PR #37](https://github.com/Praneeth0910/RelayX/pull/37).
- Owner-approved API v1 route shape: [PR #38](https://github.com/Praneeth0910/RelayX/pull/38). SENTINEL's operator-token verifier and immutable principal are now accepted on `main` via [PR #40](https://github.com/Praneeth0910/RelayX/pull/40), merged at `02029fcead47221b5d50f7afd474b23d3f25ae79`. Customer grant/session transport and persistence behaviors remain conditional; no customer or operator routes are implemented in this pure-core milestone.
- Base at implementation kickoff: `9a83b8d870e9811de9384ff94cb523c7c235d6d3`.
- Branch: `agent/forge-27-conversation-engine`.
- FORGE source head before this documentation reconciliation: `50227f83496b0686d30f2e776b5eb91120870c10`.
- At that head, comparison against current `main` (`02029fcead47221b5d50f7afd474b23d3f25ae79`) was 63 commits ahead / 64 behind, with merge base `9a83b8d870e9811de9384ff94cb523c7c235d6d3`. The divergence is due to SENTINEL PR #40 landing on `main`; the 15 FORGE-changed paths do not overlap the 12 paths changed by PR #40.
- The branch has not yet been synchronized with the new main head. No rebase/merge was attempted because this execution environment lacks a repository checkout and the GitHub Git Trees API needed to construct a safe merge tree. The resulting documentation commit SHA is published in FORGE issue #27; no application source changed in this reconciliation.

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
- **Operator routes:** no route implementation is included in this pure-core milestone. The operator verifier, `OperatorPrincipal`, closed permission vocabulary and tenant-scoped session primitive are now merged on `main` via PR #40. Route wiring remains deferred to a separately authorized application increment; operator login/IdP/BFF session delivery is not provided by PR #40.
- **Message persistence/idempotency:** SENTINEL confirms Message + message-linked Outbox can be atomically inserted, but strict client idempotency/payload-conflict semantics are not implemented. Do not invent a new idempotency or delivery model from FORGE paths.
- **Provider delivery state:** not implemented. Outbox `PUBLISHED` is not proof of provider acceptance or delivery.
- **Consent resolver/suppression worker:** not implemented. Do not claim atomic pending-message suppression or effective consent semantics that do not exist.
- **Human claim/release CAS:** schema fields exist, but row-lock service semantics are not implemented/accepted. Do not expose takeover/release routes.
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
- **Source revision for this verification checkpoint:** `50227f83496b0686d30f2e776b5eb91120870c10`; at this source head, comparison with current main `02029fcead47221b5d50f7afd474b23d3f25ae79` was 63 ahead / 64 behind (merge base `9a83b8d870e9811de9384ff94cb523c7c235d6d3`).
- **Local runner preflight:** Python 3.13.5, pytest 9.0.2 and Pydantic 2.13.5 are present, but this execution environment has no RelayX checkout. `git ls-remote https://github.com/Praneeth0910/RelayX.git refs/heads/agent/forge-27-conversation-engine` failed with `Could not resolve host: github.com`; repository sources therefore could not be staged for local execution.
- **Exact unit + safety suite:** NOT RUN — no test count or pass is claimed. Pytest being installed is not test evidence.
- **Ruff check/format:** NOT RUN — Ruff is not installed in the runner and package retrieval is unavailable while DNS is failing.
- **compileall:** NOT RUN — no local checkout/source tree is available to compile.
- **PostgreSQL/integration:** NOT RUN — outside this pure-core checkpoint and no local repository/DB runner is available.
- **GitHub Actions:** the exact source SHA has no push workflow runs and no combined commit statuses. PR #40 has now added the `agent/**` triggers to Phase 1/2 workflows on `main`, but those workflow updates are not yet present on the diverged FORGE branch. This is **NO CI EVIDENCE**, not a pass.
- **Engineering decision:** do not add a temporary FORGE-owned CI workflow or change shared CI/platform files to bypass the missing runner. Synchronize with accepted `main` before using the owner-approved agent CI, then rerun the exact-head checks.
- No Phase 4 PR has been opened. One consolidated PR will be opened only after the full authorized acceptance matrix and exact-head checks pass.

## Next steps

1. Complete local/static review and reconcile any test/format feedback.
2. Keep the branch synchronization with PR #40's accepted mainline changes explicit; the current API/LLM pure-core source has not yet been tested on the new mainline.
3. Keep customer routes blocked on the missing grant/session/revocation contract. Keep operator routes out of this pure-core milestone even though the verifier/principal primitive is now accepted on main.
4. Implement only persistence behavior supported by the actual SENTINEL service contracts; request owner approval before any schema/idempotency/delivery-state migration.
5. Complete full Phase 4 unit/safety/contract/evaluation verification, then open one consolidated PR for owner review.
