# Visual data model

See [diagrams.md](diagrams.md) for the conceptual ER diagram.

# RelayX — Domain Model
**Principle:** TMS shipment state and RelayX workflow/consent state are separate.

## Entities
### Tenant
`id`, `name`, `tms_key_reference` (secret-manager reference only), `created_at`, `config_json`.

### Brand
`id`, `tenant_id`, `name`, `tone`, `allowed_actions`, `supported_languages`, `reminder_policy`, `created_at`.

### Shipment
`id`, `tenant_id`, `awb` (encrypted or access-controlled; unique per tenant), `brand_id`, `tms_status`, `payment_mode`, `cod_amount`, `next_attempt_date`, `next_attempt_slot`, `opted_out`, `last_tms_sync_at`, `created_at`, `updated_at`.

### NdrEvent
`id`, `tenant_id`, `tms_ndr_id`, `shipment_id`, `reason_code`, `courier_remark_redacted`, `attempt_no`, `attempted_at`, `ingested_at`, `source` (webhook/poll), `payload_hash`. Unique `(tenant_id, tms_ndr_id)`; fallback dedup strategy documented if missing.

### Conversation
`id`, `tenant_id`, `shipment_id`, `ndr_event_id`, `status`, `language`, `script`, `current_intent`, `confidence`, `reminder_count`, `human_owner_id`, `started_at`, `last_message_at`, `closed_at`. Enforce one active conversation per configured shipment/NDR policy.

### Message
`id`, `conversation_id`, `direction`, `channel`, `body_encrypted_or_redacted`, `language`, `intent`, `created_at`, `provider_message_id`, `pii_scrubbed`.

### ConversationOutcome
`id`, `conversation_id`, `action_type`, `structured_payload_redacted`, `confidence`, `validation_status`, `created_at`.

### Action
`id` (UUID), `tenant_id`, `shipment_id`, `conversation_id`, `action_type`, `idempotency_key`, `payload_hash`, `status`, `attempt_count`, `last_error_class`, `tms_response_redacted`, `created_at`, `updated_at`, `confirmed_at`. Unique `(tenant_id, idempotency_key)`.

### OutboxEvent
`id`, `action_id`, `event_type`, `payload_reference`, `status`, `available_at`, `published_at`, `attempt_count`.

### ShipmentTimelineEvent
`id`, `shipment_id`, `source` (TMS/RelayX), `event_at`, `event_type`, `detail_redacted`, `external_event_hash`, `created_at`.

### ConsentRecord
`id`, `tenant_id`, `shipment_id`, `customer_reference_hash`, `channel`, `state`, `source_message_id`, `effective_at`. Opt-out must be checked at send time. Scope must follow confirmed TMS/legal semantics.

### HumanIntervention
`id`, `conversation_id`, `owner_id`, `reason`, `status`, `created_at`, `resolved_at`, `resolution_note_redacted`.

## Relationships
Tenant 1—N Brand, Shipment, NdrEvent, Conversation and Action. Shipment 1—N NdrEvent, Conversation and TimelineEvent. Conversation 1—N Message, Outcome and HumanIntervention. Action 1—N OutboxEvent.

## Invariants
1. One logical action has one stable idempotency key and immutable payload hash.
2. No action is executed if current consent is opted out.
3. RTO requires explicit customer intent plus policy approval (or authorized human confirmation).
4. A prepaid link is not a payment confirmation.
5. Customer confirmation is sent only after TMS outcome is confirmed.
6. A pending/unknown write blocks creation of a conflicting action until reconciled.
7. Shipment lifecycle and consent lifecycle are independent.
8. Store no raw API key in database; store secret reference.
9. Every state transition and human intervention is auditable.
10. Avoid storing full address/phone in model traces or general logs.
