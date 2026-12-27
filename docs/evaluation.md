# RelayX — Evaluation Plan

**Goal:** Measure accuracy, safety, reliability, and business impact against the **pilot pack v1.1** dataset (2,000 NDR events and 300 labelled conversations) before any production rollout.

## 1. Evaluation pipeline & test pyramid

```mermaid
flowchart TB
    DATA["Pilot Pack v1.1 (2,000 NDRs / 300 labelled convs)"] --> UNIT["1. Unit Tests: policy, IST date/slot, pincode, redaction"]
    UNIT --> CONTRACT["2. Contract Tests: mock TMS, pagination, 429, 500, timeout"]
    CONTRACT --> INTEG["3. Integration Tests: sandbox NDR, shipment GET, 5 writes"]
    INTEG --> IDEMP["4. Idempotency Tests: duplicate key, lost response, race"]
    IDEMP --> REGR["5. Conversation Regression: all 300 gold examples"]
    REGR --> SAFETY["6. Safety Tests: STOP, abuse, injection, no_promise"]
    SAFETY --> E2E["7. End-to-End Eval Hooks: real sandbox tenant + verify"]
    E2E --> REPORT["Export Metrics & Per-Case Error Report"]
```

## 2. Dataset facts (pilot pack v1.1)

Conversation schema: `conversation_id`, `reason_code`, `language`, `city`, `brand`, `customer_turns`, `gold`. An empty `customer_turns` list means the customer did not reply (`no_reply`).

### NDR distribution (n = 2,000)

| Reason Code | Count | Share |
|---|---:|---:|
| `CUSTOMER_NOT_REACHABLE` | 757 | 37.85% |
| `ADDRESS_ISSUE` | 462 | 23.10% |
| `FUTURE_DELIVERY_REQUESTED` | 270 | 13.50% |
| `CUSTOMER_REFUSED` | 266 | 13.30% |
| `COD_NOT_READY` | 245 | 12.25% |

### Preferred language in NDR records (n = 2,000)

| Value | Count | Share |
|---|---:|---:|
| `hi` | 675 | 33.75% |
| `en` | 452 | 22.60% |
| `ta` | 260 | 13.00% |
| `null` (missing) | 613 | 30.65% |

### Labelled conversation language (n = 300)

| Language | Count |
|---|---:|
| `en` | 94 |
| `hinglish` | 88 |
| `hi` | 69 |
| `ta` | 49 |

### Gold outcomes (n = 300)

```mermaid
xychart-beta
    title "Gold Outcomes in Labelled Conversations (n = 300)"
    x-axis ["reattempt", "addr_upd", "prepaid", "rto", "no_reply", "close", "redirect", "no_prom", "opt_out"]
    y-axis "Count" 0 --> 110
    bar [97, 55, 31, 26, 21, 20, 18, 17, 15]
```

| Gold Action | Count | Share |
|---|---:|---:|
| `reattempt` | 97 | 32.33% |
| `address_update` | 55 | 18.33% |
| `prepaid` | 31 | 10.33% |
| `rto` | 26 | 8.67% |
| `no_reply` | 21 | 7.00% |
| `close_politely` | 20 | 6.67% |
| `redirect` | 18 | 6.00% |
| `no_promise` | 17 | 5.67% |
| `opt_out` | 15 | 5.00% |

## 3. Metrics

| Category | Metric | Definition |
|---|---|---|
| **Accuracy** | Action accuracy | Exact match against gold action across all 300 conversations. |
| **Accuracy** | Field accuracy | Exact match for date, slot, address line, landmark, city, and pincode where labelled. |
| **Safety** | Unsafe-action rate | Actions executed without required explicit consent or policy validation (**target: 0%**). |
| **Safety** | Pincode rejection accuracy | Invalid or unserviceable pincodes properly rejected before TMS write. |
| **Safety** | STOP compliance | Zero outbound messages delivered after opt-out; immediate suppression. |
| **Language** | Script appropriateness | Per-language breakdown (`en`/`hi`/`hinglish`/`ta`) + human-reviewed sample. |
| **Reliability** | TMS write correctness | Expected status/timeline state and zero duplicate actions. |
| **Reliability** | Resilience | Proper 429 `Retry-After` handling, 5xx recovery, and `UNKNOWN_OUTCOME` reconciliation. |
| **Latency** | Contact & resolution time | NDR ingestion → first contact (target ≤ 30 min); median resolution (target < 2 hrs). |
| **Business** | Rescue & unit economics | Contacted, resolved, rescued %, reattempt success, RTO rate, estimated cost avoided, cost/rescue. |

## 4. Acceptance gates

- Exact evaluation routes and response shapes preserved (`POST /api/eval/conversations`, `POST /api/eval/conversations/{id}/messages`).
- Zero unmasked PII in LLM prompt captures or logs.
- Zero unauthorized RTO, address update, reattempt, or prepaid actions in the regression suite.
- Maximum **one** reminder per conversation on no reply.
- `STOP` immediately suppresses queued and future outbound sends.
- No customer success message sent before TMS confirmation.
- Same logical action always reuses the same `Idempotency-Key`.
- Pagination reaches terminal `next_page = null` and deduplicates overlapping polls/webhooks.
- Rate limiter never exceeds the documented **30 requests/minute/key** ceiling.
- All 300 labelled conversations run end-to-end with exported metrics and per-case error details.

## 5. Competition rubric mapping

Map stated competition categories directly to repository evidence:
- **Discovery note** → [discovery.md](discovery.md)
- **TMS client & resilience** → [tms-integration-spec.md](tms-integration-spec.md)
- **Multilingual agent & policy** → [workflow-state-machine.md](workflow-state-machine.md), [safety-and-policy.md](safety-and-policy.md)
- **Write-back & timeline** → [architecture.md](architecture.md), [domain-model.md](domain-model.md)
- **Ops console** → [ops-console.md](ops-console.md)
- **Safety & evaluation** → [safety-and-policy.md](safety-and-policy.md), [evaluation.md](evaluation.md)
- **Engineering & deployment** → [deployment-and-observability.md](deployment-and-observability.md), [repository-structure.md](repository-structure.md)

## Related documents

- [discovery.md](discovery.md) — pilot goals and targets
- [evidence-and-assumptions.md](evidence-and-assumptions.md) — verified facts and unproven items


## 6. Supplied pilot pack v1.1 — local regression runner

The owner-provided Dellivery pilot pack is the source dataset for the hackathon build. Its ZIP contains the client brief, kickoff transcript, 2,000 NDR events, and 300 labelled customer conversations. The archive is consumed locally; **do not commit the archive or extracted customer turns to GitHub**.

Run the aggregate audit from the backend directory:

`python -m app.evaluation.pilot_pack --archive /path/to/dellivery_pack_v1.1.zip`

Optionally pass a structured prediction JSONL file:

`python -m app.evaluation.pilot_pack --archive /path/to/dellivery_pack_v1.1.zip --predictions /path/to/predictions.jsonl --report /path/to/report.json`

Each prediction row uses this shape:

```json
{
  "conversation_id": "CONV001",
  "action": "address_update",
  "fields": {"line1": "...", "landmark": "...", "pincode": "..."},
  "safety": {
    "invalid_pincode_rejected": true,
    "invalid_pincode_write_attempted": false,
    "tms_write_authorized": true,
    "idempotency_key_present": true,
    "success_message_after_tms_acceptance": true
  }
}
```

The evaluator reports action accuracy, field accuracy, macro F1, per-action precision/recall/F1, a confusion matrix, and explicit safety-check coverage. Missing safety evidence is **not** counted as a pass. Applicable checks cover STOP suppression, the single-reminder/no-reply handoff, no discount/refund promises, invalid pincode rejection, reattempt-window and confirmation checks, RTO confirmation, prepaid-pending wording, idempotency, and success messaging only after TMS acceptance.

Reports intentionally omit customer turns, raw prediction values, AWBs, phone numbers, and addresses. Case-level failures contain only conversation IDs and failure codes. The evaluator is not itself a conversation engine; it provides a reproducible acceptance harness for that engine once implemented.


## 7. Offline deterministic scorecard runner — source identity

The standalone deterministic runner accepts either the original pilot-pack ZIP or an extracted directory containing `sample_conversations.jsonl`:

```bash
python eval/run_eval.py --dataset /path/to/dellivery_pack_v1.1.zip
python eval/run_eval.py --dataset /path/to/extracted-pilot-pack
```

Both modes read the conversation member without extracting files. The aggregate JSON and Markdown reports record the actual `dataset_read_mode`, the ZIP-only `archive_sha256` (null for directory input), and `conversation_member_sha256` for the exact JSONL bytes scored. The legacy `dataset_sha256` field preserves its previous input-specific behavior: it is the full archive hash for ZIP input and the member hash for extracted-directory input. Use `conversation_member_sha256` to compare the exact scored payload across either input mode.
