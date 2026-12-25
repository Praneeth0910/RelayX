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
