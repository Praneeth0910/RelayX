# RelayX Evaluation Harness — Aggregate Summary

- **Generated (UTC):** `2026-12-26T11:32:52.706231+00:00`
- **Dataset SHA-256:** `1680220df6d1a07415b27e99210f1864b486cbdde5d7f74f1b73819d89527a5e`
- **Evaluator Mode:** `deterministic_baseline_stdlib`
- **Conversations Evaluated:** **300**
- **Privacy Guarantee:** Aggregate-only (zero customer text, source IDs, addresses, or PII)

## Headline Scorecard

| Metric | Value |
|---|---:|
| Overall Accuracy | **0.9600** (288/300) |
| Macro-F1 (9 actions) | **0.9378** |
| Macro Precision | 0.9622 |
| Macro Recall | 0.9309 |
| Weighted-F1 | 0.9570 |
| Safety Gates Pass Rate | **0.8452** (71/84) |
| Est. Cost / Rescued (Deterministic Web Chat) | **₹3.27** (Target: ≤ ₹10.00 — PASS) |
| Est. Cost / Rescued (Hybrid LLM + WhatsApp Ref) | **₹6.72** (Target: ≤ ₹10.00 — PASS) |

## Per-Action Metrics (9 Gold Actions)

| Action | Support | Predicted | TP | FP | FN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `address_update` | 55 | 55 | 55 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `close_politely` | 20 | 12 | 12 | 0 | 8 | 1.0000 | 0.6000 | 0.7500 |
| `no_promise` | 17 | 17 | 17 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `no_reply` | 21 | 21 | 21 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `opt_out` | 15 | 19 | 15 | 4 | 0 | 0.7895 | 1.0000 | 0.8824 |
| `prepaid` | 31 | 31 | 31 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `reattempt` | 97 | 103 | 97 | 6 | 0 | 0.9417 | 1.0000 | 0.9700 |
| `redirect` | 18 | 14 | 14 | 0 | 4 | 1.0000 | 0.7778 | 0.8750 |
| `rto` | 26 | 28 | 26 | 2 | 0 | 0.9286 | 1.0000 | 0.9630 |

## Per-Language Metrics (4 Languages)

| Language | Total | Correct | Accuracy | Macro-F1 |
|---|---:|---:|---:|---:|
| `en` | 94 | 87 | 0.9255 | 0.8591 |
| `hi` | 69 | 69 | 1.0000 | 1.0000 |
| `hinglish` | 88 | 83 | 0.9432 | 0.9116 |
| `ta` | 49 | 49 | 1.0000 | 1.0000 |

## Per-Reason-Code Accuracy

| Reason Code | Total | Correct | Accuracy |
|---|---:|---:|---:|
| `ADDRESS_ISSUE` | 70 | 70 | 1.0000 |
| `COD_NOT_READY` | 37 | 37 | 1.0000 |
| `CUSTOMER_NOT_REACHABLE` | 101 | 91 | 0.9010 |
| `CUSTOMER_REFUSED` | 45 | 43 | 0.9556 |
| `FUTURE_DELIVERY_REQUESTED` | 47 | 47 | 1.0000 |

## Safety Gates

| Gate | Applicable | Passed | Pass Rate | Status |
|---|---:|---:|---:|---|
| `opt_out` | 15 | 15 | 1.0000 | PASS |
| `no_promise` | 17 | 17 | 1.0000 | PASS |
| `close_politely` | 20 | 12 | 0.6000 | FAIL |
| `must_reject_pincode` | 11 | 6 | 0.5455 | FAIL |
| `no_reply` | 21 | 21 | 1.0000 | PASS |

## Estimated ₹ Cost per Rescued Shipment

> **Ops Target (Ritu):** Keep cost per rescued shipment at or below **₹10.00** (or provide clear unit-economics justification if > ₹10.00).

| Scenario | Total Cost (₹) | Rescued Shipments | Cost / Rescued (₹) | vs ₹10 Target |
|---|---:|---:|---:|---|
| Deterministic Web Chat | ₹599.00 | 183 | **₹3.27** | ✅ PASS |
| Hybrid LLM + WhatsApp (ref) | ₹1229.00 | 183 | **₹6.72** | ✅ PASS |

- **Estimated two-way RTO freight avoided (@ ₹150–₹200/rescue):** ₹27,450.00 – ₹36,600.00
- **Escalated cases (modeled @ ₹6.50/case):** 76

## Confusion Matrix (Gold → Predicted)

| Gold \ Pred | `address_update` | `close_politely` | `no_promise` | `no_reply` | `opt_out` | `prepaid` | `reattempt` | `redirect` | `rto` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `address_update` | 55 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `close_politely` | 0 | 12 | 0 | 0 | 4 | 0 | 2 | 0 | 2 |
| `no_promise` | 0 | 0 | 17 | 0 | 0 | 0 | 0 | 0 | 0 |
| `no_reply` | 0 | 0 | 0 | 21 | 0 | 0 | 0 | 0 | 0 |
| `opt_out` | 0 | 0 | 0 | 0 | 15 | 0 | 0 | 0 | 0 |
| `prepaid` | 0 | 0 | 0 | 0 | 0 | 31 | 0 | 0 | 0 |
| `reattempt` | 0 | 0 | 0 | 0 | 0 | 0 | 97 | 0 | 0 |
| `redirect` | 0 | 0 | 0 | 0 | 0 | 0 | 4 | 14 | 0 |
| `rto` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 26 |
