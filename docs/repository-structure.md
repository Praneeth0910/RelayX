# RelayX — Proposed Repository Structure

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
│   └── repository-structure.md
├── backend/
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py
│   │   ├── api/
│   │   │   ├── routes/
│   │   │   │   ├── customer_chat.py
│   │   │   │   ├── webhooks.py
│   │   │   │   ├── operations.py
│   │   │   │   └── evaluation.py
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
│   │   │   ├── tms/
│   │   │   │   ├── client.py
│   │   │   │   ├── schemas.py
│   │   │   │   ├── retry.py
│   │   │   │   ├── pagination.py
│   │   │   │   └── reconciliation.py
│   │   │   └── llm/
│   │   │       ├── client.py
│   │   │       ├── prompts/
│   │   │       └── redaction.py
│   │   ├── workers/
│   │   │   ├── poll_ndr.py
│   │   │   ├── process_outbox.py
│   │   │   ├── reminders.py
│   │   │   └── reconcile_actions.py
│   │   └── db/
│   │       ├── session.py
│   │       ├── models.py
│   │       └── migrations/
│   └── tests/
│       ├── unit/
│       ├── contract/
│       ├── integration/
│       ├── evaluation/
│       └── safety/
├── frontend/
│   ├── package.json
│   ├── app/
│   │   ├── (customer)/chat/
│   │   └── (ops)/
│   │       ├── dashboard/
│   │       ├── queue/
│   │       ├── conversations/[id]/
│   │       └── settings/brands/
│   ├── components/
│   ├── lib/
│   └── tests/
├── eval/
│   ├── datasets/                 # sanitized/derived fixtures only
│   ├── run_eval.py
│   ├── metrics.py
│   └── reports/
├── infra/
│   ├── docker/
│   ├── deployment/
│   └── monitoring/
└── scripts/
    ├── create_sandbox_tenant.ps1
    ├── inspect_tms.ps1
    └── seed_demo_data.py
```

## Module boundaries
- `integrations/tms` owns all TMS HTTP calls. No route or LLM code calls TMS directly.
- `services/actions` owns action lifecycle and outbox creation.
- `domain/policies` owns deterministic eligibility and validation.
- `services/conversations` owns dialogue state, not shipment truth.
- `workers` own scheduled/polling/background execution.
- `api/evaluation.py` implements exact competition hooks and is disabled unless explicitly enabled.
- Frontend never receives TMS API key or LLM provider secret.

## Naming and repository hygiene
- Public repo name: `RelayX` or `relayx-ndr-rescue` (confirm availability before creation).
- Keep `README.md` and `ARCHITECTURE.md` at repository root.
- Keep commits meaningful across the five-day build; do not fabricate history.
- Exclude raw customer datasets from public GitHub. Use sanitized fixtures or generated synthetic data and document how evaluators can provide the official pack.
