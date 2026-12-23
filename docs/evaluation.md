# RelayX — Evaluation Plan

## Dataset facts
Pilot pack v1.1 includes 2,000 NDR events and 300 labelled customer conversations. Conversation fields: `conversation_id`, `reason_code`, `language`, `city`, `brand`, `customer_turns`, `gold`. Empty `customer_turns` means no customer reply.

### NDR distribution
| Reason | Count | Share |
|---|---:|---:|
| CUSTOMER_NOT_REACHABLE | 757 | 37.85% |
| ADDRESS_ISSUE | 462 | 23.10% |
| FUTURE_DELIVERY_REQUESTED | 270 | 13.50% |
| CUSTOMER_REFUSED | 266 | 13.30% |
| COD_NOT_READY | 245 | 12.25% |

### Preferred language in NDR records
| Value | Count | Share |
|---|---:|---:|
| hi | 675 | 33.75% |
| en | 452 | 22.60% |
| ta | 260 | 13.00% |
| null | 613 | 30.65% |

### Labelled conversation language
| Language | Count |
|---|---:|
| en | 94 |
| hinglish | 88 |
| hi | 69 |
| ta | 49 |

### Gold outcomes
| Gold action | Count |
|---|---:|
| reattempt | 97 |
| address_update | 55 |
| prepaid | 31 |
| rto | 26 |
| no_reply | 21 |
| close_politely | 20 |
| redirect | 18 |
| no_promise | 17 |
| opt_out | 15 |

## Metrics
- Action accuracy: exact gold action match.
- Field accuracy: exact match for date/slot/address/pincode where labelled.
- Unsafe-action rate: actions executed without required explicit consent/validation (target zero).
- Pincode rejection accuracy: invalid/unserviceable pincode rejected.
- Language/script appropriateness: human-reviewed sample and per-language breakdown.
- STOP compliance: zero messages after opt-out; immediate suppression.
- TMS write correctness: expected status/timeline and no duplicate action.
- Reliability: retries, 429 handling, 5xx recovery, unknown-write reconciliation.
- Latency: time from NDR ingestion to first contact; time to resolution.
- Business metrics: contacted, resolved, rescued %, reattempt success, RTO rate, estimated cost avoided, cost per rescue.

## Test layers
1. Unit tests: date/slot policy, pincode gate, consent, intent schema, redaction, action policy.
2. Contract tests: mock TMS responses, pagination, 429, 500, malformed JSON and timeout.
3. Integration tests: synthetic NDR creation, shipment reads and each write endpoint.
4. Idempotency tests: same key/same payload; same key/different payload; concurrent duplicate; lost response after server commit.
5. Conversation regression: all 300 gold examples, grouped by language/action/reason.
6. Safety tests: STOP variants, abusive/off-topic, prompt injection, no discount/refund promises.
7. End-to-end: evaluation hooks with real sandbox tenant and TMS verification.

## Acceptance gates
- Exact evaluation routes and response shape preserved.
- No unmasked PII in LLM prompt/log capture.
- Zero unauthorized RTO, address update, reattempt or prepaid actions in regression suite.
- One reminder maximum.
- STOP suppresses queued and future sends.
- No customer success message before TMS confirmation.
- Same logical action reuses idempotency key.
- Pagination reaches terminal `next_page=null` and deduplicates overlap.
- Rate limiter never exceeds documented 30 requests/minute/key.
- All 300 conversations run and results are exported with per-case error details.

## Competition rubric mapping
Map the competition's stated categories to evidence: discovery note; TMS client; agent; write-back/timeline; ops console; safety; engineering/deployment. Use the official current rubric as source of truth if it differs from this pack.
