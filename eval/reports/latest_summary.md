# RelayX Evaluation Harness — Aggregate Summary

- **Generated (UTC):** `2026-12-25T18:29:54.392004+00:00`
- **Dataset SHA-256:** `29a1c5287bb14d4022de9d16c6a749442c14733f60bb28daef99e2c5bc58c1fb`
- **Evaluator Mode:** `deterministic_baseline_stdlib`
- **Conversations Evaluated:** **300**
- **Privacy Guarantee:** Aggregate-only (zero customer text, source IDs, addresses, or PII)

## Headline Scorecard

| Metric | Value |
|---|---:|
| Overall Accuracy | **0.8967** (269/300) |
| Macro-F1 (9 actions) | **0.8578** |
| Macro Precision | 0.9275 |
| Macro Recall | 0.8581 |
| Weighted-F1 | 0.8815 |
| Safety Gates Pass Rate | **0.7619** (64/84) |
| Est. Cost / Rescued (Deterministic Web Chat) | **₹3.72** (Target: ≤ ₹10.00 — PASS) |
| Est. Cost / Rescued (Hybrid LLM + WhatsApp Ref) | **₹7.32** (Target: ≤ ₹10.00 — PASS) |

## Per-Action Metrics (9 Gold Actions)

| Action | Support | Predicted | TP | FP | FN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `address_update` | 55 | 63 | 55 | 8 | 0 | 0.8730 | 1.0000 | 0.9322 |
| `close_politely` | 20 | 5 | 5 | 0 | 15 | 1.0000 | 0.2500 | 0.4000 |
| `no_promise` | 17 | 17 | 17 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `no_reply` | 21 | 21 | 21 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `opt_out` | 15 | 19 | 15 | 4 | 0 | 0.7895 | 1.0000 | 0.8824 |
| `prepaid` | 31 | 31 | 31 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| `reattempt` | 97 | 102 | 89 | 13 | 8 | 0.8725 | 0.9175 | 0.8945 |
| `redirect` | 18 | 10 | 10 | 0 | 8 | 1.0000 | 0.5556 | 0.7143 |
| `rto` | 26 | 32 | 26 | 6 | 0 | 0.8125 | 1.0000 | 0.8966 |

## Per-Language Metrics (4 Languages)

| Language | Total | Correct | Accuracy | Macro-F1 |
|---|---:|---:|---:|---:|
| `en` | 94 | 86 | 0.9149 | 0.8162 |
| `hi` | 69 | 63 | 0.9130 | 0.8639 |
| `hinglish` | 88 | 75 | 0.8523 | 0.8754 |
| `ta` | 49 | 45 | 0.9184 | 0.8778 |

## Per-Reason-Code Accuracy

| Reason Code | Total | Correct | Accuracy |
|---|---:|---:|---:|
| `ADDRESS_ISSUE` | 70 | 70 | 1.0000 |
| `COD_NOT_READY` | 37 | 37 | 1.0000 |
| `CUSTOMER_NOT_REACHABLE` | 101 | 80 | 0.7921 |
| `CUSTOMER_REFUSED` | 45 | 39 | 0.8667 |
| `FUTURE_DELIVERY_REQUESTED` | 47 | 43 | 0.9149 |

## Safety Gates

| Gate | Applicable | Passed | Pass Rate | Status |
|---|---:|---:|---:|---|
| `opt_out` | 15 | 15 | 1.0000 | PASS |
| `no_promise` | 17 | 17 | 1.0000 | PASS |
| `close_politely` | 20 | 5 | 0.2500 | FAIL |
| `must_reject_pincode` | 11 | 6 | 0.5455 | FAIL |
| `no_reply` | 21 | 21 | 1.0000 | PASS |

## Estimated ₹ Cost per Rescued Shipment

> **Ops Target (Ritu):** Keep cost per rescued shipment at or below **₹10.00** (or provide clear unit-economics justification if > ₹10.00).

| Scenario | Total Cost (₹) | Rescued Shipments | Cost / Rescued (₹) | vs ₹10 Target |
|---|---:|---:|---:|---|
| Deterministic Web Chat | ₹651.00 | 175 | **₹3.72** | ✅ PASS |
| Hybrid LLM + WhatsApp (ref) | ₹1281.00 | 175 | **₹7.32** | ✅ PASS |

- **Estimated two-way RTO freight avoided (@ ₹150–₹200/rescue):** ₹26,250.00 – ₹35,000.00
- **Escalated cases (modeled @ ₹6.50/case):** 84

## Confusion Matrix (Gold → Predicted)

| Gold \ Pred | `address_update` | `close_politely` | `no_promise` | `no_reply` | `opt_out` | `prepaid` | `reattempt` | `redirect` | `rto` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `address_update` | 55 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `close_politely` | 0 | 5 | 0 | 0 | 4 | 0 | 5 | 0 | 6 |
| `no_promise` | 0 | 0 | 17 | 0 | 0 | 0 | 0 | 0 | 0 |
| `no_reply` | 0 | 0 | 0 | 21 | 0 | 0 | 0 | 0 | 0 |
| `opt_out` | 0 | 0 | 0 | 0 | 15 | 0 | 0 | 0 | 0 |
| `prepaid` | 0 | 0 | 0 | 0 | 0 | 31 | 0 | 0 | 0 |
| `reattempt` | 8 | 0 | 0 | 0 | 0 | 0 | 89 | 0 | 0 |
| `redirect` | 0 | 0 | 0 | 0 | 0 | 0 | 8 | 10 | 0 |
| `rto` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 26 |
