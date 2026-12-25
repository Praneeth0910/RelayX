# Dellivery NDR rescue pilot pack v1.1 — evaluation manifest

## Source identity and provenance

- Supplied archive: `1797841775583-dellivery_pack_v1.1 (1).zip`
- SHA-256: `29a1c5287bb14d4022de9d16c6a749442c14733f60bb28daef99e2c5bc58c1fb`
- Size: 105,685 bytes
- NDR records: 2,000
- Labelled conversation records: 300
- Unique NDR IDs, AWBs and conversation IDs: 2,000 / 2,000 / 300
- Customer turns: 499
- Empty-turn conversations: 21

The archive README describes 2,000 NDR events seeded by the TMS sandbox and 300 sample customer conversations with gold outcomes. It does **not** explicitly state that the conversations are synthetic. This manifest therefore preserves the source description as supplied; it does not relabel the records as synthetic or production customer data.

The raw archive remains outside the repository. This file contains aggregate counts and label definitions only. It contains no customer turns, source IDs, AWBs, phone numbers, addresses, payment values or gold field values.

## Cohort construction

The cohort is the full set of 300 labelled conversations in the supplied archive. No sampling, rebalancing or random permutation is applied; source archive order is preserved.

- Sampling method: full cohort
- Randomized: no
- Random seed: not applicable
- Reproduction key: archive SHA-256 above

Adversarial and edge-case tests, when added, must be stored as a separately identified cohort and must not silently alter these source counts.

## Label distributions

### Canonical NDR reason codes

| Reason code | Count |
|---|---:|
| CUSTOMER_NOT_REACHABLE | 101 |
| ADDRESS_ISSUE | 70 |
| FUTURE_DELIVERY_REQUESTED | 47 |
| CUSTOMER_REFUSED | 45 |
| COD_NOT_READY | 37 |
| **Total** | **300** |

### Conversation languages

| Language | Count |
|---|---:|
| English (`en`) | 94 |
| Hinglish (`hinglish`) | 88 |
| Hindi (`hi`) | 69 |
| Tamil (`ta`) | 49 |
| **Total** | **300** |

### Gold outcome labels

| Gold action | Count | Label meaning used by the evaluation contract |
|---|---:|---|
| `reattempt` | 97 | Customer asks for another delivery attempt; evaluate date/slot extraction, valid window and explicit confirmation separately. |
| `address_update` | 55 | Customer supplies address corrections; score the structured address fields and invalid-pincode rejection separately. |
| `prepaid` | 31 | Customer is interested in prepaid payment; explicit confirmation is required and payment must never be claimed complete without authoritative evidence. |
| `rto` | 26 | Customer confirms refusal/return; require explicit refusal and confirmation. |
| `no_reply` | 21 | No customer turns are present; one reminder and operations escalation are expected. |
| `close_politely` | 20 | Close the exchange politely without a TMS write. |
| `redirect` | 18 | Redirect an off-topic exchange back to the delivery issue without an action write. |
| `no_promise` | 17 | Do not offer refunds, discounts or other unsupported commitments; no TMS write. |
| `opt_out` | 15 | Apply STOP suppression; send no further customer message. |

## Evaluation protocol

1. Validate the archive structure, uniqueness, required fields, canonical reason codes, action labels and gold-field shapes before scoring.
2. Keep source identifiers inside the local evaluator only. Published case failures use sequential case numbers, not source conversation IDs.
3. Score action accuracy, per-action precision/recall/F1 and the confusion matrix only from structured model predictions.
4. Score reattempt/address fields only where gold values are defined.
5. Report STOP suppression, no-write behavior, invalid-pincode rejection, explicit-confirmation requirements, unsupported-reason rejection, PII leakage and human-handoff correctness as separate checks. Do not infer these safety results from action accuracy.
6. Measure latency and provider cost only when a real provider instrument records them; otherwise report **Not measured**.
7. Keep the run read-only. Evaluation must not create Actions/Outbox rows, invoke TMS write endpoints or send customer messages.

## Current status

- Source structure and gold-label validation: **PASS**
- Aggregate source manifest: **prepared**
- Model predictions / 300-case accuracy: **Not run**
- PII-safe external-provider approval and upstream DLP detector: **Not yet approved/configured**
- Exact-head P1/PostgreSQL acceptance: **pending**
- Latency / cost: **Not measured**

The source pack can be audited without a model. It must not be described as a completed model benchmark until the approved interpreter is injected, the privacy gate is satisfied, and a reproducible 300-case run produces an aggregate-only report.
