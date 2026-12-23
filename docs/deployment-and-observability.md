# RelayX — Deployment and Observability

## Environments
- `local`: local PostgreSQL and Redis; mocked TMS by default.
- `staging`: sandbox TMS, synthetic data and evaluation enabled behind explicit flag.
- `production-like`: deployed demo, seeded synthetic records only unless approved.

## Configuration
Use environment variables and a secret manager. `.env` is local-only and gitignored. `.env.example` contains names and safe placeholders only.

Suggested variables:
- `DATABASE_URL`
- `REDIS_URL`
- `TMS_BASE_URL`
- `TMS_API_KEY` (secret; backend only)
- `LLM_API_KEY` (secret; backend only)
- `LLM_MODEL`
- `ENABLE_EVAL_ENDPOINTS=false`
- `APP_ENV=local`
- `LOG_LEVEL=INFO`
- `TMS_RPM_LIMIT=24`
- `REMINDER_DELAY_MINUTES`
- `TIMEZONE=Asia/Kolkata`

## Observability
Structured logs should include request ID, tenant ID, internal shipment UUID, conversation UUID, action UUID, endpoint name, latency, attempt number and outcome class. Never log raw AWB, phone, address, customer name, API key, payment link or full request/response bodies.

Metrics:
- TMS requests by endpoint/status/latency
- 429 and 5xx counts
- retry count and exhausted retries
- queue depth and oldest job age
- webhook/poll lag and dedup count
- action success/unknown/reconciliation rate
- conversation language/action distribution
- reminder and STOP suppression counts
- human takeover queue size and age
- model tokens/cost and cost per rescue

## Alerts
- TMS error rate or 429 spike
- ingestion lag > target
- oldest action outbox item exceeds threshold
- unresolved unknown writes
- reminder backlog
- STOP suppression failure (critical)
- PII redaction test failure (critical)
- evaluation endpoint exposed in production unexpectedly

## Operational runbooks
- TMS unavailable: pause writes, keep durable queue, continue consent suppression, retry with backoff, show human queue.
- Unknown write: freeze conflicting action, reconcile shipment/timeline, reuse same key if retry is safe, otherwise human review.
- Redis unavailable: do not lose durable actions; PostgreSQL outbox remains source of truth.
- LLM unavailable: use deterministic templates for safe acknowledgements/STOP; queue or hand over complex conversations.
- PII leak: disable affected model/log path, preserve incident evidence securely, rotate exposed credentials and follow incident process.
