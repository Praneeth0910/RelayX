# RelayX — Domain Model

**Core principle:** TMS shipment state, RelayX workflow state, and customer consent state are **three separate dimensions**. Every tenant-scoped table carries `tenant_id` for strict multi-tenant isolation.

For the consolidated diagram gallery, see [diagrams.md](diagrams.md).

## 1. Conceptual ER diagram

```mermaid
erDiagram
    TENANT ||--o{ BRAND : owns
    TENANT ||--o{ SHIPMENT : isolates
    TENANT ||--o{ CONVERSATION : isolates
    TENANT ||--o{ ACTION : isolates
    TENANT ||--o{ CONSENT_RECORD : scopes
    BRAND ||--o{ SHIPMENT : configures
    SHIPMENT ||--o{ NDR_EVENT : has
    SHIPMENT ||--o{ CONVERSATION : may_have
    CONVERSATION ||--o{ MESSAGE : contains
    CONVERSATION ||--o{ CONVERSATION_OUTCOME : produces
    CONVERSATION ||--o{ HUMAN_INTERVENTION : may_escalate_to
    SHIPMENT ||--o{ SHIPMENT_TIMELINE_EVENT : records
    SHIPMENT ||--o{ ACTION : receives
    ACTION ||--o{ ACTION_ATTEMPT : records
    ACTION ||--o| OUTBOX_EVENT : dispatches_through
    SHIPMENT ||--o{ CONSENT_RECORD : subject_of

    TENANT {
      uuid id PK
      string name UK
    }
    BRAND {
      uuid id PK
      uuid tenant_id FK
      string name "UK(tenant_id, name)"
      json config
    }
    SHIPMENT {
      uuid id PK
      uuid tenant_id FK "IDX(tenant_id, status)"
      uuid brand_id FK
      string awb "UK(tenant_id, awb)"
      string status
      string payment_mode
    }
    NDR_EVENT {
      uuid id PK
      uuid tenant_id FK
      uuid shipment_id FK "IDX(shipment_id, occurred_at)"
      string external_event_id "UK(tenant_id, external_event_id)"
      string reason_code
      datetime occurred_at
    }
    CONVERSATION {
      uuid id PK
      uuid tenant_id FK "IDX(tenant_id, state)"
      uuid shipment_id FK "UK(tenant_id, shipment_id)"
      string state
      string language
      boolean human_owned
    }
    MESSAGE {
      uuid id PK
      uuid tenant_id FK
      uuid conversation_id FK "IDX(conversation_id, created_at)"
      string direction
      text masked_body
      datetime created_at
    }
    ACTION {
      uuid id PK
      uuid tenant_id FK "IDX(tenant_id, status)"
      uuid shipment_id FK
      string action_type
      string idempotency_key "UK(tenant_id, idempotency_key)"
      string status
    }
    ACTION_ATTEMPT {
      uuid id PK
      uuid tenant_id FK
      uuid action_id FK "IDX(action_id, attempt_no)"
      int attempt_no
      string outcome "ACCEPTED|REJECTED|RETRY|UNKNOWN"
      int http_status
      string error_code
      datetime attempted_at
    }
    OUTBOX_EVENT {
      uuid id PK
      uuid tenant_id FK "IDX(status, next_attempt_at)"
      uuid action_id FK
      string status
      int attempts
      datetime next_attempt_at
    }
    SHIPMENT_TIMELINE_EVENT {
      uuid id PK
      uuid tenant_id FK
      uuid shipment_id FK "IDX(shipment_id, occurred_at)"
      string event_type
      datetime occurred_at
    }
    CONVERSATION_OUTCOME {
      uuid id PK
      uuid tenant_id FK
      uuid conversation_id FK "UK(conversation_id)"
      string outcome_type
    }
    CONSENT_RECORD {
      uuid id PK
      uuid tenant_id FK "IDX(tenant_id, scope, customer_key)"
      uuid shipment_id FK "nullable when scope=CUSTOMER"
      string scope "CUSTOMER|SHIPMENT"
      string customer_key
      string consent_state "OPTED_IN|OPTED_OUT"
    }
    HUMAN_INTERVENTION {
      uuid id PK
      uuid tenant_id FK
      uuid conversation_id FK "IDX(conversation_id, status)"
      string status
      string assigned_to
    }
```

## 2. Entity dictionary

| Entity | Key Fields | Constraints & Notes |
|---|---|---|
| **Tenant** | `id`, `name`, `tms_key_reference`, `config_json`, `created_at` | `UK(name)`. Never store raw TMS API key in DB—store secret-manager reference only. |
| **Brand** | `id`, `tenant_id`, `name`, `tone`, `allowed_actions`, `supported_languages`, `reminder_policy`, `created_at` | `UK(tenant_id, name)`. Controls tone, allowed actions, and escalation rules per brand. |
| **Shipment** | `id`, `tenant_id`, `brand_id`, `awb`, `tms_status`, `payment_mode`, `cod_amount`, `next_attempt_date`, `next_attempt_slot`, `opted_out`, `last_tms_sync_at` | `UK(tenant_id, awb)`, `IDX(tenant_id, status)`. AWB encrypted or access-controlled. |
| **NdrEvent** | `id`, `tenant_id`, `shipment_id`, `external_event_id` (`tms_ndr_id`), `reason_code`, `courier_remark_redacted`, `attempt_no`, `attempted_at`, `source` (`webhook`/`poll`), `payload_hash` | `UK(tenant_id, external_event_id)`, `IDX(shipment_id, occurred_at)`. Deduplicates webhook + polling overlap. |
| **Conversation** | `id`, `tenant_id`, `shipment_id`, `ndr_event_id`, `state`, `language`, `script`, `current_intent`, `confidence`, `reminder_count`, `human_owned`, `human_owner_id`, `started_at`, `last_message_at`, `closed_at` | `UK(tenant_id, shipment_id)` (or one active per configured policy), `IDX(tenant_id, state)`. |
| **Message** | `id`, `tenant_id`, `conversation_id`, `direction`, `channel`, `masked_body`, `language`, `intent`, `provider_message_id`, `pii_scrubbed`, `created_at` | `IDX(conversation_id, created_at)`. Raw PII is scrubbed before logs/LLM traces. |
| **ConversationOutcome** | `id`, `tenant_id`, `conversation_id`, `action_type`, `structured_payload_redacted`, `confidence`, `validation_status`, `created_at` | `UK(conversation_id)`. Captures policy-validated intent extracted from dialogue. |
| **Action** | `id`, `tenant_id`, `shipment_id`, `conversation_id`, `action_type`, `idempotency_key`, `payload_hash`, `status`, `attempt_count`, `last_error_class`, `tms_response_redacted`, `confirmed_at` | `UK(tenant_id, idempotency_key)`, `IDX(tenant_id, status)`. Immutable `payload_hash` for safe retries. |
| **ActionAttempt** | `id`, `tenant_id`, `action_id`, `attempt_no`, `outcome` (`ACCEPTED`\|`REJECTED`\|`RETRY`\|`UNKNOWN`), `http_status`, `error_code`, `attempted_at` | `IDX(action_id, attempt_no)`. Full audit trail of every outbound TMS call. |
| **OutboxEvent** | `id`, `tenant_id`, `action_id`, `event_type`, `payload_reference`, `status`, `attempts`, `next_attempt_at`, `published_at` | `IDX(status, next_attempt_at)`. Committed in the same DB transaction as `Action` or outbound `Message`. |
| **ShipmentTimelineEvent** | `id`, `tenant_id`, `shipment_id`, `source` (`TMS`/`RelayX`), `event_type`, `detail_redacted`, `external_event_hash`, `occurred_at` | `IDX(shipment_id, occurred_at)`. Dual-source timeline visually separated in Ops Console. |
| **ConsentRecord** | `id`, `tenant_id`, `shipment_id` (nullable), `scope` (`CUSTOMER`\|`SHIPMENT`), `customer_key`, `consent_state` (`OPTED_IN`\|`OPTED_OUT`), `source_message_id`, `effective_at` | `IDX(tenant_id, scope, customer_key)`. Must be checked immediately before every outbound send. |
| **HumanIntervention** | `id`, `tenant_id`, `conversation_id`, `owner_id`, `reason`, `status`, `resolution_note_redacted`, `created_at`, `resolved_at` | `IDX(conversation_id, status)`. Full audit log for takeovers and releases. |

## 3. Domain invariants

1. **Stable idempotency:** One logical action has one stable `idempotency_key` and immutable `payload_hash`.
2. **Consent gate:** No outbound message or non-opt-out action is executed if current consent is `OPTED_OUT`.
3. **Explicit RTO:** RTO requires explicit customer intent plus policy approval (or authorized human confirmation).
4. **Pending payment is not paid:** A `PREPAID_PENDING` payment link is never recorded or communicated as payment completion.
5. **Confirm after TMS:** Customer confirmation is sent only after the TMS outcome is accepted and recorded.
6. **Single flight on uncertain writes:** A `PENDING` or `UNKNOWN_OUTCOME` write blocks creation of a conflicting action until reconciled.
7. **State independence:** Shipment lifecycle (`NDR`, `REATTEMPT_SCHEDULED`, `RTO_CONFIRMED`) and consent lifecycle (`OPTED_IN`/`OPTED_OUT`) are independent.
8. **No raw secrets in DB:** Store secret-manager references, never raw API keys.
9. **Full auditability:** Every state transition, action attempt, and human intervention is recorded.
10. **PII hygiene:** Avoid storing unmasked phone numbers or full addresses in model traces or general application logs.

## Related documents

- [workflow-state-machine.md](workflow-state-machine.md) — valid state transitions and playbooks
- [safety-and-policy.md](safety-and-policy.md) — consent scope rules and PII minimization
- [tms-integration-spec.md](tms-integration-spec.md) — how `ACTION` and `ACTION_ATTEMPT` map to TMS writes
