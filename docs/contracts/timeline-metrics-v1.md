# RelayX Timeline & Operational Metrics Contract v1 (`PROPOSED`)

- **Status:** `PROPOSED` (read-only research & contract design; pending owner sign-off)
- **Author:** INSIGHTS (Timeline & Operations Metrics Analyst)
- **Reviewers:** FORGE, PIXEL
- **Cross-Agent Dependencies:** RECEIPTS (provider delivery/acceptance evidence), MESSAGING (message lifecycle states), FORGE (API v1 projections)
- **Reference Baseline:** `origin/main` (`1ea887cbc254c6b67ef9d25868e6a16f1c6af244`), `docs/contracts/backend-api-v1-proposal.md`, `backend/app/db/models.py`

---

## A. Unified Timeline Specification

### A.1 Timeline Source-of-Truth Matrix

The unified conversation timeline (`GET /api/v1/ops/conversations/{conversation_id}/timeline`) projects events from five distinct, non-interchangeable sources. RelayX must **never** synthesize provider facts from internal audit or action records.

| `source` Discriminator | Source Rank | Authoritative Table(s) | Timestamp (`occurred_at`) | Observation Time | Deduplication / Immutability Key |
|---|---|---|---|---|---|
| `TMS` | `0` | `shipment_timeline_events` (`source='TMS'`) | `ShipmentTimelineEvent.occurred_at` (provider time) | `ShipmentTimelineEvent.created_at` (RelayX ingestion time) | `(tenant_id, shipment_id, external_event_hash)` where `external_event_hash IS NOT NULL` |
| `CUSTOMER_COMMUNICATION` | `1` | `messages` (+ future provider receipt tables) | `Message.created_at` (or provider receipt timestamp when available) | `Message.created_at` | `(tenant_id, channel, provider_message_id)` where `provider_message_id IS NOT NULL` |
| `ACTION` | `2` | `actions`, `action_attempts`, `action_attempt_events` | `Action.authorized_at` / `Action.confirmed_at` / `ActionAttempt.started_at` / `ActionAttemptEvent.created_at` | `created_at` on respective table | `Action.idempotency_key`; `(tenant_id, action_id, attempt_no)` |
| `HUMAN_INTERVENTION` | `3` | `human_interventions` | `HumanIntervention.created_at` / `HumanIntervention.resolved_at` | `HumanIntervention.created_at` | `HumanIntervention.id` (UUID PK) |
| `RELAYX_AUDIT` | `4` | `audit_events` | `AuditEvent.created_at` | `AuditEvent.created_at` | `AuditEvent.id` (UUID PK) |

### A.2 Timestamps & Timezone Handling

- All timestamps in PostgreSQL use `DateTime(timezone=True)` and are serialized in ISO-8601 UTC (`Z`).
- Provider events (`TMS`) carry `occurred_at` (provider-reported time) and `created_at` (RelayX observation time). Both must be preserved; RelayX must not overwrite `occurred_at` with `created_at` or vice versa.
- Dashboard/metric queries accept `from`, `to`, and `timezone` (e.g., `Asia/Kolkata`) and evaluate half-open intervals `[from, to)` converted to UTC.

### A.3 Deterministic Ordering & Tie-Breaking

Per `docs/contracts/backend-api-v1-proposal.md` §5.4, timeline entries are ordered deterministically by the 4-tuple:

1. `occurred_at` (ascending)
2. `source_rank` (ascending: `TMS=0`, `CUSTOMER_COMMUNICATION=1`, `ACTION=2`, `HUMAN_INTERVENTION=3`, `RELAYX_AUDIT=4`)
3. `source_entity_id` (UUID ascending — the PK of the underlying source row)
4. `event_id` (UUID ascending — unique event identifier)

```mermaid
flowchart LR
    A["1. occurred_at (ASC, UTC)"] --> B["2. source_rank (TMS=0, COMM=1, ACTION=2, HUMAN=3, AUDIT=4)"]
    B --> C["3. source_entity_id (UUID ASC)"]
    C --> D["4. event_id (UUID ASC)"]
```

This 4-tuple guarantees stable pagination across refreshes when multiple events share the same timestamp, without implying global causal ordering by the TMS.

### A.4 Pagination & Cursors

- Keyset pagination using `limit` (default `50`) and opaque `cursor` encoding the exact 4-tuple `(occurred_at, source_rank, source_entity_id, event_id)`.
- Offset-based pagination is prohibited for timelines to prevent drift when new events arrive.

### A.5 Immutability, Operator Visibility & PII Redaction

- **Immutability:** Timeline source records are append-only (`CreatedAt`). State transitions on `Action` or `Conversation` emit new events rather than mutating historical timeline entries.
- **Permissions:** Requires `conversation:read` + `audit:read` (per API v1 §5.4).
- **PII Redaction:** Only `*_redacted` columns (`Message.body_redacted`, `ShipmentTimelineEvent.detail_redacted`, `ActionAttemptEvent.evidence_redacted`, `HumanIntervention.resolution_note_redacted`, `AuditEvent.before_redacted`, `AuditEvent.after_redacted`) may be projected. `body_ciphertext` and `payload_ciphertext` must never be exposed.

### A.6 Current Emission Coverage (`origin/main`)

The unified timeline assumes append-only event records, but **not all `Conversation` and `Action` state transitions emit timeline events on `origin/main` today**:

- **`Action` transitions:** `AuditEvent` is currently emitted in `backend/app/services/reconcile_actions.py` (reconciliation outcomes). Other `Action` state transitions (`PENDING`, `DISPATCHING`, `RETRY_SCHEDULED`, `ACCEPTED`, `REJECTED`, `HUMAN_REVIEW`, `CANCELLED`) do **not** yet emit `AuditEvent` or `ShipmentTimelineEvent` on `main` and are **`PROPOSED` / `UNAVAILABLE`** as timeline events until wired.
- **`Conversation` transitions:** `Conversation` state transitions (`NDR_RECEIVED`, `CONTACT_PENDING`, `ACTIVE`, `REMINDER_SENT`, `NEEDS_CLARIFICATION`, `AWAITING_CONFIRMATION`, `ACTION_PENDING`, `HUMAN_QUEUE`, `HUMAN_ACTIVE`, `RESOLVED`, `CLOSED_REFUSED`, `OPTED_OUT`) do **not** yet emit `AuditEvent` or `ShipmentTimelineEvent` on `main` (**`PROPOSED` / `UNAVAILABLE`**).
- **`ShipmentTimelineEvent`:** No `ShipmentTimelineEvent` rows are currently emitted by `backend/app/services/`, `backend/app/workers/`, or `backend/app/api/` on `main` (**`UNAVAILABLE`**).

---

## B. Operational Metrics Catalogue

All rate metrics **must** return `numerator`, `denominator`, `value`, `unit`, `availability`, and `unavailable_reason` (when `UNAVAILABLE`). Every metric uses half-open window `[from, to)` in the requested `timezone`.

| Metric | Numerator | Denominator | Eligible Cohort | Measurement Window | Exclusions | Authoritative Source | `UNAVAILABLE` Behavior |
|---|---|---|---|---|---|---|---|
| **NDR Recovery Rate** (`rescue_rate`) | Rescued NDRs under owner-approved definition | Eligible NDRs in cohort | Non-cancelled NDRs ingested in `[from, to)` | `[from, to)` by `NdrEvent.created_at` | Duplicate/invalid NDRs; pending owner rescue definition | `ndr_events`, `conversations`, `actions`, `shipment_timeline_events` | `value: null`, `UNAVAILABLE`, `ELIGIBLE_NDR_COHORT_AND_RESCUE_DEFINITION_PENDING` |
| **Reattempt Success Rate** | Confirmed delivered shipments following `REATTEMPT` `ACCEPTED` | `REATTEMPT` actions with `status='ACCEPTED'` | Shipments with accepted `REATTEMPT` action | `[from, to)` by `Action.confirmed_at` | `UNKNOWN_OUTCOME`, `REJECTED`, `CANCELLED` | `actions` + `shipment_timeline_events` (`source='TMS'`) | `value: null`, `UNAVAILABLE`, `AUTHORITATIVE_DELIVERY_RECEIPT_NOT_IMPLEMENTED` |
| **RTO Rate** | Actions/shipments with authoritative RTO confirmation | Eligible NDRs in cohort | Non-cancelled NDRs in `[from, to)` | `[from, to)` by `NdrEvent.created_at` | Unconfirmed `RTO` requests (`PENDING`, `UNKNOWN_OUTCOME`) | `actions` + `shipment_timeline_events` (`source='TMS'`) | `value: null`, `UNAVAILABLE`, `AUTHORITATIVE_PROVIDER_RTO_RECEIPT_NOT_IMPLEMENTED` |
| **Conversation Resolution Rate** | Conversations with `status='RESOLVED'` and `closed_at IS NOT NULL` | Total conversations started in `[from, to)` | Conversations with `started_at` in `[from, to)` | `[from, to)` by `Conversation.started_at` | None (terminal `CLOSED_REFUSED` and `OPTED_OUT` remain in denominator) | `conversations` | `value: null`, `UNAVAILABLE`, `AUTHORITATIVE_RESOLUTION_PROJECTION_NOT_IMPLEMENTED` |
| **Customer Response Rate** | Conversations with ≥1 `INBOUND` `Message` | Conversations with ≥1 provider-accepted `OUTBOUND` `Message` | Contacted conversations in `[from, to)` | `[from, to)` by `Conversation.started_at` | Conversations never accepted by channel provider | `messages` + provider acceptance receipts | `value: null`, `UNAVAILABLE`, `PROVIDER_ACCEPTANCE_RECEIPT_NOT_IMPLEMENTED` |
| **Human Escalation Rate** | Conversations entering `HUMAN_QUEUE` or `HUMAN_ACTIVE` (or having ≥1 `HumanIntervention`) | Total conversations started in `[from, to)` | Conversations with `started_at` in `[from, to)` | `[from, to)` by `Conversation.started_at` | None | `conversations`, `human_interventions` | `value: null`, `UNAVAILABLE`, `METRIC_QUERY_NOT_IMPLEMENTED` |
| **Resolution Time (Median / P90 / Avg)** | `closed_at - NdrEvent.created_at` (seconds) | Count of `RESOLVED` conversations with valid timestamps | `RESOLVED` conversations in `[from, to)` | `[from, to)` by `Conversation.closed_at` | `CLOSED_REFUSED`, `OPTED_OUT`, active conversations | `conversations`, `ndr_events` | `value: null`, `UNAVAILABLE`, `AUTHORITATIVE_RESOLUTION_TIMESTAMPS_NOT_IMPLEMENTED` |
| **SLA Compliance** | Conversations resolved within owner-approved SLA threshold | Total eligible conversations in `[from, to)` | Conversations in `[from, to)` | `[from, to)` by `Conversation.started_at` | Pending owner SLA threshold | `conversations`, `ndr_events` | `value: null`, `UNAVAILABLE`, `OWNER_SLA_DEFINITION_PENDING` |
| **Message Delivery Rate** | `OUTBOUND` messages with provider `DELIVERED` receipt | `OUTBOUND` messages accepted by provider | `OUTBOUND` messages in `[from, to)` | `[from, to)` by `Message.created_at` | `INBOUND`, `SYSTEM`, suppressed messages | `messages` + provider delivery receipts | `value: null`, `UNAVAILABLE`, `PROVIDER_DELIVERY_RECEIPT_NOT_IMPLEMENTED` |
| **Operator Workload** | Active `HUMAN_ACTIVE` conversations or open `HumanIntervention`s per `human_owner_id` | N/A (count per operator) | Verified operators with `human_owner_id IS NOT NULL` | Point-in-time or `[from, to)` | Unassigned `HUMAN_QUEUE` cases | `conversations`, `human_interventions` | `value: null`, `UNAVAILABLE`, `METRIC_QUERY_NOT_IMPLEMENTED` |

---

## C. Data Integrity & Anti-Fabrication Rules

1. **No double-counting:** A conversation with multiple `ActionAttempt`s or multiple `HumanIntervention`s counts as **one** conversation in conversation-level rates.
2. **No mixed cohorts:** Numerator and denominator must be drawn from the exact same eligible cohort and `[from, to)` window.
3. **No misleading averages:** Duration metrics must report `median` and `p90` alongside any mean; `null` durations must be excluded, never coerced to `0`.
4. **Attempted ≠ Completed:** `ActionAttempt` rows or `Action.status IN ('PENDING','DISPATCHING','RETRY_SCHEDULED')` must never be counted as completed or accepted actions.
5. **Outbound ≠ Delivered / Contacted:** Creating a `Message` row or publishing an `OutboxEvent` (`PUBLISHED`) does **not** mean the message was accepted or delivered by the channel provider.
6. **Requested Reattempt ≠ Successful Delivery:** `Action.status='ACCEPTED'` for `REATTEMPT` means the TMS accepted the request; physical delivery requires authoritative `TMS` evidence in `ShipmentTimelineEvent`.
7. **Unknown ≠ Failure or Success:** `Action.status='UNKNOWN_OUTCOME'` must be excluded from both success and failure numerators and surfaced explicitly.
8. **Unavailable ≠ Zero:** Missing evidence or unimplemented projections must return `value: null` and `availability: "UNAVAILABLE"`, never `0`.

---

## D. Data Availability Matrix

| Capability / Metric | Current Status (`origin/main`) | Blocking Dependency |
|---|---|---|
| Timeline (`TMS`, `ACTION`, `HUMAN_INTERVENTION`, `RELAYX_AUDIT`) | **SCHEMA READY / API NOT IMPLEMENTED** | FORGE timeline projection endpoint |
| Timeline (`CUSTOMER_COMMUNICATION` delivery states) | **BLOCKED** | RECEIPTS / MESSAGING provider delivery-state persistence |
| `open_ndrs`, `human_escalation_rate`, `operator_workload` | **UNAVAILABLE** | Metric query implementation |
| `contacted`, `customer_response_rate`, `message_delivery_rate` | **UNAVAILABLE** | Provider acceptance & delivery receipts |
| `resolved`, `median_time_to_resolve_seconds`, `p90_time_to_resolve_seconds` | **UNAVAILABLE** | Authoritative resolution projection & timestamps |
| `rescued`, `rescue_rate`, `sla_compliance`, `estimated_rto_cost_avoided_inr` | **UNAVAILABLE** | Owner-approved rescue, SLA, and cost definitions |
| `rto_confirmed`, `reattempt_success_rate` | **UNAVAILABLE** | Authoritative provider RTO/delivery receipts |
| `opt_outs` | **UNAVAILABLE** | Effective consent resolver |

---

## E. Edge-Case & Denominator Test Matrix

| Edge Case | Expected Behavior |
|---|---|
| **Zero denominator** (`denominator = 0`) | `value: null`, `numerator: 0`, `denominator: 0`, `availability: "AVAILABLE"` (no division-by-zero) |
| **`UNKNOWN_OUTCOME` action** | Excluded from `ACCEPTED` and `REJECTED` numerators; surfaced in timeline as `ACTION_OUTCOME_UNKNOWN` |
| **Opted-out / refused conversation** | `CLOSED_REFUSED` / `OPTED_OUT` excluded from `RESOLVED` numerator; included in total started cohort |
| **Duplicate provider webhook / poll event** | Deduplicated by `(tenant_id, shipment_id, external_event_hash)` or `(tenant_id, channel, provider_message_id)` |
| **Clock skew** (`TMS.occurred_at` > `created_at`) | Preserve both timestamps; sort by `occurred_at`, never clamp or overwrite |

---

## F. Privacy, Access & Safe Aggregation

- **RBAC:** `dashboard:read` for aggregate metrics; `conversation:read` + `audit:read` for timeline.
- **Tenant Isolation:** All queries execute under PostgreSQL RLS (`tenant_id` from verified operator principal).
- **PII Minimization:** No phone numbers, addresses, or raw message ciphertexts in timeline or metric payloads.
- **Operator Workload:** `human_owner_id` is an internal operator identifier; aggregate workload views must not expose customer PII.

---

## G. Unresolved Owner Decisions

1. **Rescue Definition:** Exact criteria for `rescued` / `rescue_rate` (e.g., `REATTEMPT` + TMS `DELIVERED`, or `PREPAID` payment completion + `DELIVERED`).
2. **SLA Thresholds:** Target resolution/first-contact SLA durations for `sla_compliance`.
3. **Cost Assumptions:** Approved INR assumptions for `estimated_rto_cost_avoided_inr` (must remain labelled `is_estimate: true`).
4. **Audit Event Gating:** Whether `RELAYX_AUDIT` events are omitted when a caller has `conversation:read` without `audit:read`, or whether `audit:read` remains mandatory for the timeline endpoint.
