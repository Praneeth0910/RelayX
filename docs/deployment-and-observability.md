# RelayX — Deployment and Observability

## 1. Deployment view (initial competition setup)

```mermaid
flowchart TB
    subgraph internet["External Environment (Internet)"]
        C["Customer Browser"]
        A["Ops Agent Browser"]
        T["Delhivery TMS Sandbox"]
    end

    subgraph app_env["RelayX Application Environment"]
        FE["Next.js Frontend"]
        BE["FastAPI Backend"]
        WK["Worker Process (poll / outbox / reminders / reconcile)"]
        PG[("PostgreSQL (durable state & outbox)")]
        RD[("Redis (rate limit & coordination)")]
        MON["Metrics / Logs / Traces"]
    end

    C --> FE
    A --> FE
    FE -->|"HTTPS API / SSE"| BE
    T -->|"Webhook"| BE
    BE --> PG
    BE --> RD
    BE -.->|"Enqueue / signal"| WK
    WK --> PG
    WK --> RD
    WK -->|"TMS API (<=24 rpm target)"| T
    BE --> MON
    WK --> MON
```

For the first implementation, the worker runs as a separate process built from the same backend image in the same deployment environment. Keep its interface separable so it can move to a managed queue/worker service later.

## 2. Environments

| Environment | Database & Cache | TMS Target | Eval Endpoints |
|---|---|---|---|
| `local` | Local PostgreSQL & Redis | Mocked TMS by default | Optional (`false` by default) |
| `staging` | Isolated staging instances | Delhivery sandbox (synthetic data) | Flag-gated (`ENABLE_EVAL_ENDPOINTS=true`) |
| `production-like` | Managed / isolated demo env | Seeded synthetic records only unless approved | **Disabled** (`false`) |

## 3. Configuration & secrets

Use environment variables backed by a secret manager. `.env` is local-only and gitignored; `.env.example` contains variable names and safe placeholders only.

| Variable | Purpose | Sensitivity |
|---|---|---|
| `DATABASE_URL` | PostgreSQL connection string | Secret |
| `REDIS_URL` | Redis connection string | Secret |
| `TMS_BASE_URL` | Delhivery TMS base URL | Public config |
| `TMS_API_KEY` | Bearer token for TMS (**backend only**) | Secret |
| `LLM_API_KEY` | LLM provider API key (**backend only**) | Secret |
| `LLM_MODEL` | Configured model identifier | Config |
| `ENABLE_EVAL_ENDPOINTS` | Gates `/api/eval/*` routes (`false` by default) | Config |
| `APP_ENV` | `local` \| `staging` \| `production-like` | Config |
| `LOG_LEVEL` | Logging verbosity (default `INFO`) | Config |
| `TMS_RPM_LIMIT` | Shared safe rate limit (default `24`; hard max `30`) | Config |
| `REMINDER_DELAY_MINUTES` | Delay before single no-reply reminder | Config |
| `TIMEZONE` | Business date validation TZ (`Asia/Kolkata`) | Config |

## 4. Observability

### Structured logging

Every structured log record should include: `request_id`, `tenant_id`, internal `shipment_id`, `conversation_id`, `action_id`, `endpoint_name`, `latency_ms`, `attempt_no`, and `outcome_class`.

**Never log:** raw AWB, phone number, exact address, customer name, API keys, payment links, or full request/response bodies.

### Core metrics

- **TMS client:** requests by endpoint/status/latency, `429` and `5xx` counts, retry counts, exhausted retries.
- **Ingestion:** webhook vs. poll lag, duplicate event suppression count, pagination checkpoint age.
- **Outbox & actions:** queue depth, oldest job age, action success / `UNKNOWN_OUTCOME` / reconciliation rates.
- **Conversations & safety:** language/action distribution, reminder count, STOP suppression count, takeover queue size and age.
- **Cost:** LLM tokens/cost per conversation and **cost per rescued shipment**.

### Alerts

| Alert | Severity |
|---|---|
| `STOP` suppression failure | **Critical** |
| PII redaction test failure | **Critical** |
| Evaluation endpoints exposed in production-like env | **Critical** |
| TMS error rate or `429` spike | High |
| Unresolved `UNKNOWN_OUTCOME` writes exceeding SLA | High |
| Ingestion lag or oldest outbox job age exceeds threshold | Medium |
| Reminder backlog growing | Medium |

## 5. Operational runbooks

```mermaid
flowchart TD
    INC{"Incident type"}
    INC -->|"TMS unavailable"| R1["Pause writes; keep durable outbox & STOP active; retry w/ backoff"]
    INC -->|"Unknown write outcome"| R2["Freeze conflicting action; GET shipment + timeline; same key or HUMAN_REVIEW"]
    INC -->|"Redis unavailable"| R3["Fall back to PostgreSQL outbox polling; no durable jobs lost"]
    INC -->|"LLM unavailable"| R4["Use deterministic templates for ack/STOP; queue complex chats"]
    INC -->|"PII leak suspected"| R5["Disable affected log/model path; preserve evidence; rotate keys"]
```

- **TMS unavailable:** Pause outbound writes, keep durable outbox intact, keep local consent suppression active, retry with bounded backoff, and surface affected cases in the human queue.
- **Unknown write:** Freeze conflicting actions on the shipment, reconcile via `GET /v1/shipments/{awb}` and timeline, reuse the exact same `Idempotency-Key` if safe to retry, or route to `HUMAN_REVIEW`.
- **Redis unavailable:** Never lose durable actions—PostgreSQL outbox remains the source of truth.
- **LLM unavailable:** Use deterministic templates for safe acknowledgements and `STOP`; pause or hand over complex dialogues to the desk.
- **PII leak:** Disable the affected model/log path immediately, preserve incident evidence securely, rotate exposed credentials, and follow the incident response process.

## Related documents

- [architecture.md](architecture.md) — system boundaries and scaling path
- [tms-integration-spec.md](tms-integration-spec.md) — retry and reconciliation rules
- [safety-and-policy.md](safety-and-policy.md) — PII and credential hygiene
