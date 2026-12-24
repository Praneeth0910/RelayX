# RelayX — Discovery Note

**Source:** Delhivery client brief and kickoff transcript, pilot pack v1.1  
**Status:** Pre-build baseline

## 1. Users and stakeholders

| Stakeholder | Role / Responsibility | Primary Need |
|---|---|---|
| **Recipient (Customer)** | End customer of a COD or prepaid shipment in NDR | Quick, clear resolution in their preferred language with no spam or broken promises. |
| **NDR Desk Agents** | 40-person team in Gurugram currently calling from spreadsheets | Live conversation visibility, clear escalation context, and one-click takeover. |
| **NDR Desk Lead (Fatima)** | Leads daily desk operations and exception queues | Polite closure for abusive customers and a manageable no-reply queue. |
| **Head of Last-Mile Ops (Ritu)** | Owns RTO reduction, reattempt success, resolution time, and cost | Measurable rescue rate, RTO drop, and clear unit economics (story if > ₹10/rescue). |
| **TMS Engineering (Karan)** | Owns NDR feed, shipment state, and write APIs | Respect 30 rpm limit, idempotent writes, webhook fallback polling, clean error handling. |
| **Brand Teams** | 10 pilot brands whose customers receive outreach | Policy-compliant tone; zero unauthorized discounts, refunds, or free-delivery promises. |
| **Legal / Compliance** | Data privacy and messaging compliance | Zero customer phones/addresses in third-party AI logs; immediate STOP suppression. |

## 2. Current process vs. target RelayX workflow

Today, the 40-person NDR desk calls customers manually from spreadsheets and reaches only **~35%** of them—often after the courier has already initiated return-to-origin (RTO). First-attempt COD failure is **~18%**, pilot-brand RTO is **31%**, and each RTO costs brands **₹150–₹200** in two-way freight.

```mermaid
flowchart LR
    subgraph today["Current Manual Process"]
        T1["COD attempt fails (18%)"] --> T2["Exported to spreadsheet"]
        T2 --> T3["40-person desk calls manually"]
        T3 --> T4["~35% reached"]
        T4 --> T5["Late / missed follow-up"]
        T5 --> T6["31% RTO (INR 150-200 freight)"]
    end

    subgraph target["Target RelayX Pilot Workflow"]
        R1["NDR via webhook + polling fallback"] --> R2["Contact within 30 min (en/hi/hinglish/ta)"]
        R2 --> R3["Reason-specific dialogue & extraction"]
        R3 --> R4["Deterministic policy & TMS constraints"]
        R4 --> R5["Idempotent TMS write + verify"]
        R5 --> R6["Ops timeline & human takeover"]
        R3 -.->|"No reply (max 1 reminder)"| R6
    end
```

### Step-by-step target pilot workflow

1. **Ingest**: Receive NDR events via webhook **and** reconcile via polling because webhooks can drop events.
2. **Reach quickly**: Contact the customer within **30 minutes** in an appropriate language (`en`, `hi`, `hinglish`, or `ta`).
3. **Diagnose**: Combine TMS `reason_code`, scrubbed `courier_remark`, and customer turns.
4. **Capture structured outcome**: Reattempt slot, corrected address (house/street line, landmark, city, serviceable pincode), prepaid conversion, explicit refusal/RTO, or STOP opt-out.
5. **Validate**: Run deterministic policy checks (IST date/slot rules, pincode serviceability, consent, brand rules).
6. **Execute & verify**: Write the confirmed action to Delhivery TMS with a stable `Idempotency-Key`, then verify state/timeline.
7. **Supervise**: Display conversation, extracted fields, policy decisions, and dual-source timeline in the Ops Console; allow human takeover at any time.
8. **Follow up safely**: If no reply, send **at most one reminder**, then escalate to the human desk.

## 3. Pilot dataset snapshot (v1.1)

The pilot pack contains **2,000 NDR events** across **10 brands** and **300 labelled conversations**.

```mermaid
xychart-beta
    title "Pilot NDR Events by Reason Code (n = 2,000)"
    x-axis ["Not Reachable", "Address Issue", "Future Delivery", "Refused", "COD Not Ready"]
    y-axis "Count" 0 --> 800
    bar [757, 462, 270, 266, 245]
```

| Dimension | Breakdown | Operational Implication |
|---|---|---|
| **Reason codes (2,000 NDRs)** | `CUSTOMER_NOT_REACHABLE` 757 (37.85%), `ADDRESS_ISSUE` 462 (23.10%), `FUTURE_DELIVERY_REQUESTED` 270 (13.50%), `CUSTOMER_REFUSED` 266 (13.30%), `COD_NOT_READY` 245 (12.25%) | Over 60% of volume is reachability or address issues—prioritize crisp slot & address capture. |
| **Preferred language in NDRs** | `hi` 675 (33.75%), `en` 452 (22.60%), `ta` 260 (13.00%), `null` 613 (30.65%) | Nearly one-third lack a stored language preference; detect dynamically from first customer turn. |
| **Labelled conversations (300)** | `en` 94, `hinglish` 88, `hi` 69, `ta` 49 | Hinglish (Roman Hindi) is a first-class input/output case even though TMS stores `hi`/`en`/`ta`/`null`. |

## 4. Success metrics

| Horizon | Metric | Baseline | Target |
|---|---|---:|---:|
| **4-week client goal** | Pilot-brand RTO rate | 31% | **< 24%** |
| **4-week client goal** | Reattempt success rate | — | **> 70%** |
| **4-week client goal** | Median time to resolve | — | **< 2 hours** |
| **Pilot operational** | Time to first contact | Manual spreadsheet | **≤ 30 minutes** |
| **Pilot operational** | Max reminders on no reply | Unstructured | **1 maximum** |
| **Pilot operational** | Cost per rescued shipment | — | Measurable; explain if **> ₹10** |
| **Pilot operational** | Language coverage | — | English, Hindi, Hinglish, Tamil |
| **Pilot operational** | Desk visibility | Spreadsheet | Live console + human takeover |

## 5. Scope

- **In scope (5-day build)**: NDR ingestion (webhook + polling); multilingual web chat; reason-specific dialogue; structured outcomes; IST date/slot policy; pincode validation; address correction; prepaid link handoff; RTO only after explicit confirmation; STOP opt-out; max one reminder; human takeover; TMS write-back with idempotency; shipment & RelayX audit timeline; ops metrics; evaluation harness on all 300 labelled conversations.
- **Out of scope (5-day build)**: Production WhatsApp Business onboarding (unless credentials are supplied); real payment processing/verification; refund or discount logic; autonomous RTO without explicit customer confirmation; route optimization; driver mobile app; predictive ML unless baseline is solid and time remains; voice calls unless mandatory scope is complete.

## 6. Key risks & mitigations

| Risk | Mitigation |
|---|---|
| Flaky TMS (5xx) & 30 req/min limit per key | Shared limiter targeting 24 rpm, `Retry-After` honoring, bounded backoff + jitter. |
| Dropped webhooks | Scheduled polling worker with overlap window and shared deduplication path. |
| Lost response after a successful TMS write | Stable `Idempotency-Key`, transactional outbox, and `UNKNOWN_OUTCOME → RECONCILING` check via `GET /v1/shipments/{awb}`. |
| Missing preferred language (613/2,000) | Language detection on first reply; preserve script; ask if uncertain. |
| Pincode serviceability ≠ full address accuracy | Clearly distinguish pincode validity/serviceability from geocoded address verification. |
| Ambiguous “I never ordered this” claims | Never argue; clarify once; RTO only if customer insists on refusal. |
| Abuse / off-topic messages | Calm boundary; polite close or desk handoff; never mirror abuse. |
| PII entering third-party LLM logs | Mandatory redaction before prompts and logs; opaque internal IDs only. |
| Reminder vs. STOP race condition | Re-check consent state immediately before every outbound send. |
| Payment link confused with payment completion | Explicitly treat `PREPAID_PENDING` as pending until authoritative confirmation exists. |

## 7. Open discovery questions to confirm with client

1. What is the exact NDR-to-shipment relationship, and can multiple open NDRs exist per AWB?
2. What are the exact reporting definitions for *contacted*, *resolved*, *rescued*, and *reattempt success*?
3. What are approved contact windows and timezone rules for outbound messaging?
4. Does human takeover always pause both automated replies and scheduled reminders?
5. Is an address update allowed after a reattempt has already been scheduled?
6. How is prepaid payment completion verified? (Current API docs show `PREPAID_PENDING` and a link, not a verification endpoint.)
7. What exact reason codes and statuses are valid across all TMS responses?
8. Is opt-out **shipment-scoped** or **customer/phone-scoped** across all shipments and brands?
9. What are retention and deletion requirements for message content and audit records?
10. What is the expected escalation SLA after no reply or low confidence?

## Related documents

- [architecture.md](architecture.md) — system boundaries and component design
- [evaluation.md](evaluation.md) — full dataset distribution and acceptance gates
- [evidence-and-assumptions.md](evidence-and-assumptions.md) — verified facts vs. unproven items
- [diagrams.md](diagrams.md) — consolidated visual reference
