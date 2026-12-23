# Visual diagrams

See [diagrams.md](diagrams.md) for the system context, ingestion workflow, TMS write-back sequence, and deployment view.

# RelayX — System Architecture
**Architecture style:** modular monolith + independently scalable workers  
**Status:** proposed baseline; adapt only when sandbox evidence requires it.

## Design principles
1. TMS is authoritative for shipment state; RelayX is authoritative for its conversations, workflow and action ledger.
2. LLM is an interpreter, not an unrestricted actor.
3. Every external side effect is represented by a durable action with an idempotency key.
4. Webhooks are hints, not the only source of truth; polling reconciles missed events.
5. Customer consent and shipment lifecycle are separate state dimensions.
6. No customer PII is sent to third-party model prompts or unmasked application logs.
7. Human takeover is a first-class workflow state.

## Logical components
- **API/Web channel:** customer chat endpoints, evaluation hooks, operator APIs and SSE stream.
- **Webhook receiver:** validates incoming event shape, stores/deduplicates event and acknowledges quickly.
- **Polling worker:** pages through open NDRs; maintains checkpoint and overlap window; reconciles with webhook feed.
- **Event normalizer:** maps TMS payloads to canonical internal NDR model.
- **Workflow orchestrator:** creates/advances per-shipment conversations, schedules reminder and escalation.
- **Conversation intelligence:** language identification, intent/entity extraction, response drafting and structured output.
- **Policy engine:** validates allowed action, dates, slots, pincode serviceability, opt-out, confidence and brand rules.
- **TMS adapter:** auth, shared rate limiter, retries, pagination and typed endpoint methods.
- **Action worker/outbox:** executes durable write intents with stable idempotency keys.
- **Reconciliation worker:** verifies uncertain writes using shipment state/timeline.
- **PostgreSQL:** durable domain state, actions, messages, audit and outbox.
- **Redis:** distributed rate-limit coordination, short-lived locks/cache and job broker.
- **Ops console:** live queue, filters, conversation viewer, takeover, audit timeline and metrics.

## Deployment shape
For the competition: one FastAPI backend, one Next.js frontend, PostgreSQL, Redis and one or more worker processes from the same backend image. This is intentionally a modular monolith, not a premature microservice fleet. Scale API and workers independently.

## Event flow
1. Webhook and polling both deliver NDR candidates.
2. Ingestion deduplicates using stable TMS identifiers (prefer `ndr_id`; fallback composite key only if needed).
3. Persist raw event in a restricted store and normalized event in domain tables; redact PII before model use.
4. Orchestrator creates one active conversation per configured shipment/NDR policy.
5. Customer message enters language/intent extraction.
6. Structured outcome is validated by Pydantic schema and deterministic policy.
7. Action is written to PostgreSQL and outbox in one transaction.
8. Worker calls TMS with stable `Idempotency-Key`.
9. On success, fetch shipment to verify state/timeline where appropriate.
10. On timeout/5xx, retry same key; reconcile before any retry if outcome is uncertain.
11. Confirm to customer only after TMS confirms the business state.
12. Emit audit event and update ops metrics.

## Reliability
- Global per-API-key token bucket or sliding-window limiter; initial safe target 24 requests/minute, hard ceiling 30.
- Honor `Retry-After` on 429.
- Bounded exponential backoff with full jitter for retryable 5xx/network errors.
- Do not retry validation 4xx (except 429).
- Persist pagination page/checkpoint; resume safely and deduplicate.
- Outbox ensures DB state and pending side effect are committed atomically.
- Same logical action always reuses same idempotency key and identical payload.
- If a write response is lost, inspect TMS shipment/timeline before deciding next step.
- If remote outcome cannot be proven, mark `UNKNOWN_REQUIRES_RECONCILIATION` and send to human queue; do not invent success or issue a new action key.
- Circuit-break repeated TMS failures and slow polling rather than stampeding.

## AI boundary
Model receives only minimum necessary, masked context: reason code, courier remark after scrubbing, brand policy, language and relevant non-identifying conversation text. Do not send phone, AWB, exact address, customer name, payment link or full raw shipment JSON. Model returns constrained JSON: intent, entities, language/script, confidence, missing fields, proposed action and customer-safe reply. Policy engine authorizes/rejects; model cannot call TMS directly.

## Evaluation endpoints
Keep exactly:
- `POST /api/eval/conversations` body `{"awb","tms_api_key"}` -> `{"conversation_id","messages":[{"text"}]}`
- `POST /api/eval/conversations/{id}/messages` body `{"text"}` -> `{"messages":[{"text"}]}`
Gate behind an environment flag (e.g. `ENABLE_EVAL_ENDPOINTS=true`) and do not alter paths or response contracts. Evaluation endpoint key is used server-side only and must never be logged or returned.

## Scaling path
If load requires it: move Redis job broker to a durable broker (RabbitMQ/SQS/Kafka depending operational needs), split webhook/polling/agent/action workers, add read replicas and partition audit/event tables. Do not add this complexity in the five-day pilot unless measured.
