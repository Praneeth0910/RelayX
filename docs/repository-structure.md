# RelayX — Repository Structure & Module Boundaries

## 1. Allowed module dependency diagram

Keep dependencies flowing cleanly inward so external integrations, LLM calls, and HTTP routing stay cleanly separated from deterministic domain rules:

```mermaid
flowchart LR
    FE["frontend/ (Next.js)"] -->|"HTTPS / SSE"| API["backend/app/api/routes/"]
    API --> CONV["services/conversations/"]
    API --> ACT["services/actions/"]
    API --> EVAL["api/routes/evaluation.py (flag-gated)"]

    WORK["workers/ (poll / outbox / reminders / reconcile)"] --> ING["services/ingestion/"]
    WORK --> ACT
    WORK --> TMS["integrations/tms/ (sole TMS gateway)"]

    CONV --> LANG["services/language/ & integrations/llm/"]
    CONV --> OUT["services/outcomes/"]
    CONV --> POL["domain/policies/ (deterministic)"]
    ACT --> POL
    ACT --> DB["db/ (PostgreSQL + Outbox)"]
    ING --> DB
    CONV --> DB

    POL --> MODELS["domain/models/ & enums.py"]
    TMS --> CORE["core/ (config, security, logging, rate_limit)"]
```

**Hard rules enforced by code review:**
- No API route or LLM service calls Delhivery TMS directly—only `integrations/tms/`.
- Frontend never receives `TMS_API_KEY` or `LLM_API_KEY`.
- `domain/policies/` has zero network or LLM dependencies (pure deterministic logic).

## 2. Directory tree

```text
relayx/
├── README.md
├── ARCHITECTURE.md
├── CONTRIBUTING.md
├── LICENSE
├── .gitignore
├── .env.example
├── docker-compose.yml
├── Makefile
├── docs/
│   ├── discovery.md
│   ├── architecture.md
│   ├── tms-integration-spec.md
│   ├── domain-model.md
│   ├── workflow-state-machine.md
│   ├── safety-and-policy.md
│   ├── evaluation.md
│   ├── ops-console.md
│   ├── deployment-and-observability.md
│   ├── evidence-and-assumptions.md
│   ├── repository-structure.md
│   └── diagrams.md
├── backend/
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py
│   │   ├── api/routes/
│   │   │   ├── customer_chat.py
│   │   │   ├── webhooks.py
│   │   │   ├── operations.py
│   │   │   └── evaluation.py
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   ├── security.py
│   │   │   ├── logging.py
│   │   │   └── rate_limit.py
│   │   ├── domain/
│   │   │   ├── models/
│   │   │   ├── schemas/
│   │   │   ├── enums.py
│   │   │   └── policies/
│   │   ├── services/
│   │   │   ├── ingestion/
│   │   │   ├── conversations/
│   │   │   ├── language/
│   │   │   ├── outcomes/
│   │   │   ├── actions/
│   │   │   └── analytics/
│   │   ├── integrations/
│   │   │   ├── tms/ (client.py, schemas.py, retry.py, pagination.py, reconciliation.py)
│   │   │   └── llm/ (client.py, prompts/, redaction.py)
│   │   ├── workers/ (poll_ndr.py, process_outbox.py, reminders.py, reconcile_actions.py)
│   │   └── db/ (session.py, models.py, migrations/)
│   └── tests/ (unit/, contract/, integration/, evaluation/, safety/, platform/)
├── frontend/
│   ├── package.json
│   ├── app/
│   │   ├── (customer)/chat/
│   │   └── (ops)/ (dashboard/, queue/, conversations/[id]/, settings/brands/)
│   ├── components/
│   ├── lib/
│   └── tests/
├── eval/ (datasets/, run_eval.py, metrics.py, reports/)
├── infra/ (docker/, deployment/, monitoring/)
└── scripts/ (create_sandbox_tenant.ps1, inspect_tms.ps1, seed_demo_data.py)
```

## 3. Module ownership

| Path | Ownership |
|---|---|
| `backend/app/integrations/tms/` | Owns all TMS HTTP calls, auth, retries, pagination, and reconciliation. |
| `backend/app/integrations/llm/` | Owns prompt templates, redaction, and structured LLM calls. |
| `backend/app/domain/policies/` | Owns deterministic eligibility, IST date/slot, pincode, and consent validation. |
| `backend/app/services/actions/` | Owns `Action` lifecycle, `Idempotency-Key` generation, and `OutboxEvent` creation. |
| `backend/app/services/conversations/` | Owns dialogue state, never authoritative shipment truth. |
| `backend/app/workers/` | Owns scheduled polling, outbox dispatch, single reminder, and reconciliation jobs. |
| `backend/app/api/routes/evaluation.py` | Implements exact competition hooks; disabled unless `ENABLE_EVAL_ENDPOINTS=true`. |
| `backend/tests/platform/` | SENTINEL-owned platform security tests, including operator token verification and transaction-scoped principal/session behaviour. |
| `frontend/` | Customer chat & Ops Console; never receives backend API secrets. |

## 4. Naming & repository hygiene

- Keep `README.md` and `ARCHITECTURE.md` at the repository root.
- Keep commits small and meaningful across the build.
- Exclude raw customer datasets from public GitHub; store only sanitized fixtures or synthetic data in `eval/datasets/`.
- Keep `docs/diagrams.md` and individual docs synchronized whenever state machines, contracts, or schemas change.

## Related documents

- [architecture.md](architecture.md) — system context and component design
- [diagrams.md](diagrams.md) — master gallery of all visual models
