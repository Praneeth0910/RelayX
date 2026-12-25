# Provider Receipts v1 — Synthetic Offline Fixtures

All fixtures in this directory are **100% synthetic and offline-only**. They contain no real provider credentials, webhook URLs, or customer PII.

| Fixture | Scenario | Expected HTTP | Expected Normalized Status |
|---|---|---|---|
| `01-provider-accepted.json` | Normal `accepted` callback | `200` | `PROVIDER_ACCEPTED` |
| `02-delivered-authoritative.json` | Authoritative `delivered` callback | `200` | `DELIVERED` |
| `03-out-of-order-accepted-after-delivered.json` | Weaker `accepted` arriving after `DELIVERED` | `200` | `DELIVERED` (preserved, `IGNORED_OUT_OF_ORDER`) |
| `04-duplicate-callback.json` | Duplicate `provider_event_id` | `200` | `DELIVERED` (idempotent, no mutation) |
| `05-forged-signature-rejected.json` | Invalid HMAC signature | `401` | Unchanged (rejected) |
| `06-stale-timestamp-replay-rejected.json` | Timestamp older than 300s | `401` | Unchanged (rejected) |
| `07-unknown-event-reconciliation-required.json` | Unmapped provider status | `202` | `RECONCILIATION_REQUIRED` |
| `08-missing-correlation-quarantined.json` | Unknown `provider_message_id` | `202` | No message mutated (`UNCORRELATED_RECEIPT`) |
| `09-conflict-failed-after-delivered.json` | Conflicting `FAILED` after `DELIVERED` | `200` | `DELIVERED` (preserved) + `RECONCILIATION_REQUIRED` |
| `10-conflict-delivered-after-failed.json` | Conflicting `DELIVERED` after `FAILED` | `200` | `FAILED` (preserved) + `RECONCILIATION_REQUIRED` |
| `11-provider-account-scoped-event-id.json` | Same `provider_event_id` across two `provider_account_id`s | `200` | `DELIVERED` (no false dedupe) |
| `12-future-timestamp-within-skew-accepted.json` | Future timestamp within +60s skew | `200` | `DELIVERED` (accepted) |
| `13-future-timestamp-excessive-rejected.json` | Future timestamp exceeding +60s skew | `401` | Unchanged (rejected) |
| `14-missing-provider-ids-rejected.json` | Missing `provider_event_id` / `provider_message_id` | `400` | Unchanged (rejected) |
| `15-durable-quarantine-before-202.json` | Durable quarantine write before `202` (or `503` on failure) | `202` | No message mutated (`UNCORRELATED_RECEIPT_DURABLY_QUARANTINED`) |
