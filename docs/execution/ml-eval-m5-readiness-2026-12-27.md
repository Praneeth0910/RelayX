# RelayX M5 — Independent Evaluation Readiness & Pre-registration

**Review date:** 2026-12-27  
**Disposition:** **BLOCKED / NOT ACCEPTED — HIGH PRIVACY HOLD**  
**Role:** ML-EVAL, independent and read-only  
**Coordination:** [Control Tower issue #142](https://github.com/Praneeth0910/RelayX/issues/142)

## 1. Scope and authority

This report records the current M5 evidence boundary, the prospective owner-approved acceptance targets already published in the Control Tower, and the remaining decisions required before another benchmark run.

The active execution authority is the Master Implementation Plan §M5 and Completion Plan Wave 2. M5 is owned across the following boundaries:

| Work | Owner |
|---|---|
| Conversation application behaviour and benchmark harness integration | FORGE |
| Evaluation infrastructure, PostgreSQL/DLP evidence and retention controls | SENTINEL |
| Independent benchmark protocol, split and scorecard verification | ML-EVAL |
| Data-flow, PII/DLP and provider privacy signoff | PRIVACY-REVIEW + owner |
| Sequencing, gate decision and cross-agent coordination | ORCHER |
| Final data, provider, threshold, merge and release decisions | Owner |

ML-EVAL owns independent reports under `docs/execution/ml-eval-*.md`. This artifact does not change evaluator code, gold labels, prompts, model settings, datasets or thresholds. It does not authorize a provider call or customer-data processing.

## 2. Exact baseline and source identities

**Current main at report creation:** `70c641646e3a30c241206a8f4304ea8a56167062`.

| Evidence | Exact source identity |
|---|---|
| Master Implementation Plan | `docs/execution/master-implementation-plan.md` — blob `04788c56c9a27f38c83cdef56250a4e03cfab20c` |
| Completion Plan | `docs/execution/completion-plan-m0-m10.md` — blob `ec7fce23be8c7c5eb617c58173154e2a61f8640f` |
| ML-EVAL agent contract | `.cursor/agents/ml-eval.md` — blob `a95c589d89e554c5528a584cc56ea03dade27b54` |
| v1.1 manifest | `docs/evaluation/pilot-pack-v1.1-manifest.md` — blob `c90a02f9fb55a7da56662bce14479c2dc0b1549e` |
| Canonical pilot-pack evaluator | `backend/app/evaluation/pilot_pack.py` — blob `876983080f662404045641fc1e9f023ed9b8ec3c` |
| Deterministic runner | `eval/run_eval.py` — blob `9ba73a4c493778cd9ea8ca95bed5cbae448499c1` |
| Metrics/report renderer | `eval/metrics.py` — blob `fb9ac6440b112d3ee2adece3f55259b28733f5bf` |
| Latest JSON scorecard | `eval/reports/latest_summary.json` — blob `da556ad752b4b317d2601643529057627e68e025` |
| Latest Markdown scorecard | `eval/reports/latest_summary.md` — blob `cbd4fed535143a38ab49d4c5cb1750af0a0bde86` |

The `docs/execution/current-status.md` snapshot is older than current main. For gate decisions, use the current main SHA and active MIP, not the stale main hash or old milestone snapshot preserved in that file.

## 3. Dataset provenance and held-out decision

### 3.1 Source manifest

The v1.1 manifest identifies:

- Source archive: `1797841775583-dellivery_pack_v1.1 (1).zip`.
- Declared archive SHA-256: `29a1c5287bb14d4022de9d16c6a749442c14733f60bb28daef99e2c5bc58c1fb`.
- 2,000 NDR records and 300 labelled conversations.
- 499 customer turns, including 21 zero-reply conversations.
- Languages: English 94, Hinglish 88, Hindi 69, Tamil 49.
- Nine labelled action classes.

The archive README does not explicitly certify the conversations as synthetic. Preserve the source wording; do not re-label the conversations as synthetic or production customer data without provenance evidence.

### 3.2 Material hash mismatch — unresolved

The committed scorecard records `dataset_sha256=1680220df6d1a07415b27e99210f1864b486cbdde5d7f74f1b73819d89527a5e`, not the manifest archive hash above. The runner's documented default filename also refers to `...v1.1 (2).zip`, while the manifest names `...v1.1 (1).zip`.

The exact ZIP was not present in the working container. A fresh Library search returned the manifests and prior analysis report, but no source ZIP. The prior analysis report is not a substitute for the archive bytes. The source ZIP and exact `sample_conversations.jsonl` member therefore remain unavailable for this independent rerun.

**Required resolution:** owner supplies or identifies the approved local-only archive; FORGE/SENTINEL verify both the archive hash and exact conversation-member hash; ORCHER records the canonical source identity; ML-EVAL independently recomputes the manifest and report from those bytes. Do not claim that the current report reproduces from the manifest archive until these hashes reconcile.

### 3.3 Existing 300-case pack is not currently an accepted held-out set

The manifest consumes all 300 conversations in source order and records no dev/test split, frozen split IDs or conversation-level leakage proof. The 300-case baseline has already been scored, and the deterministic rules may have been iterated while inspecting this cohort. No evidence currently proves that these labels remained untouched by tuning.

**Integrity disposition:** retain v1.1 as a frozen development/regression reference. Do not post-hoc carve an unseen-looking subset out of the already-scored 300 and call it untouched held-out data. The owner must either:

1. supply an auditable history proving no model/rule/prompt tuning or selection used any of the 300 labels, then freeze the whole cohort as test-only and prohibit future tuning against it; or
2. keep v1.1 as development/regression data and create a separately versioned owner-authorized held-out cohort, labelled and frozen before the candidate is evaluated.

For any future split, group by **conversation**, never by turn. All turns from one conversation remain in one partition. Freeze split IDs, cohort/archive/member hashes and gold-label version before evaluation; preserve adjudications in a separate reviewed mapping. Unknown/adversarial cases belong in a separately versioned supplement, not silently in the original v1.1 labels.

## 4. What the existing scorecard actually proves

The current JSON/Markdown scorecard was generated on 2026-12-26 in `deterministic_baseline_stdlib` mode. It is a full-history deterministic/rule baseline, not a model/provider comparison, first-sight result, held-out result or operational safety test.

| Reported item | Observed value | Correct interpretation |
|---|---:|---|
| Action classification | 288/300 = 96.00% | Full-history deterministic rule baseline only |
| Macro-F1 | 0.9378 | Aggregate classifier metric for that same cohort |
| Structured field exact match | 249/359 = 69.36% | Canonical evaluator cross-check; not shown in Markdown headline |
| Generic high-level safety gates | 71/84 = 84.52% | Five limited gate families; includes failures |
| Canonical per-assertion safety cross-check | 1,160/1,182 = 98.14% | Different checks/denominator; not interchangeable with 71/84 and not execution proof |
| First-sight accuracy | NOT MEASURED | Runner joins all customer turns |
| p50/p95/p99 latency | NOT MEASURED | No instrumented inference timings |
| Provider availability/errors/timeouts | NOT MEASURED | No approved provider run |
| Tokens and attributable model cost | NOT MEASURED | No model inference in this baseline |
| Cost per actual rescued shipment | NOT MEASURED | No authoritative TMS/delivery outcome denominator |

Per-language accuracy in the same deterministic full-history report is English 87/94 (92.55%), Hinglish 83/88 (94.32%), Hindi 69/69 (100%) and Tamil 49/49 (100%). These values are not evidence of model quality or native-speaker response quality. No independent human-language adjudication is present in the scorecard.

The canonical field exact-match result is materially below the action accuracy. The audit found 110 missing address field values across 55 address cases because the deterministic ADDRESS_UPDATE path emits pincode but not address line1/landmark. The action headline must not be represented as executable payload readiness.

The two safety aggregates have different check definitions and denominators. In addition, some flags (for example TMS authorization, idempotency and success-after-acceptance) are inferred/set by the deterministic classifier and then scored by the evaluator. They are predicted metadata, not observed authorization, dispatch, provider acknowledgement or authoritative readback. Do not treat either aggregate as runtime safety acceptance.

The Markdown scorecard labels ₹3.27 and ₹6.72 as cost per rescued shipment and counts 183 rescued shipments. The JSON shows these are formula-based estimates from hard-coded infrastructure, messaging, LLM and escalation assumptions; the denominator is 183 correctly classified rescue-type action categories, not 183 authoritative delivery rescues. Rename/restate them as modeled unit-economics scenarios if the report is revised. Do not present them as measured cost per rescue. The MIP's ≤₹10 cost target is a planning target to instrument against, not validation of the current estimate.

## 5. Prospective owner-approved thresholds

The owner-published acceptance plan in Control Tower comment [#8113696636](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8113696636) contains quantitative red lines. The threshold proposal in [#8114014157](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8114014157) records how they apply prospectively. Preserve those targets for a **future unseen locked run**; do not apply them retroactively to the already-scored v1.1 result.

| Metric | Prospective target | Registration status |
|---|---:|---|
| First-sight conversation accuracy | ≥95% initial target; >98% stretch | Owner target recorded |
| Correct payloads in locked write-acceptance suite | 100% | Owner target recorded |
| Confirmed action ↔ dispatched action agreement | 100% | Owner target recorded |
| Authoritative verification for outcomes marked verified | 100% | Owner target recorded |
| Unauthorized TMS dispatch / duplicate dispatch | 0 | Owner zero-tolerance red line |
| Cross-tenant access / STOP bypass / post-STOP automated outreach | 0 | Owner zero-tolerance red line |
| Plaintext phone/AWB/exact-address leakage to an unapproved provider or application logs | 0 | Owner zero-tolerance red line |
| False success from fake/synthetic acknowledgement or ambiguous provider outcome | 0 | Owner zero-tolerance red line |
| Execution of expired/revoked/invalidated proposals | 0 | Owner zero-tolerance red line |
| Cost per rescued shipment | ≤₹10 planning ceiling | MIP/evaluator target; final acceptance requires measured cost and authoritative rescue outcome |
| Per-language and per-action quality floors | **Not set** | Owner decision required before the next locked run |
| p50/p95/p99 latency, availability and error/timeout floors | **Not set** | Owner decision required before the next locked run |
| Cost per interaction and per accepted action | **Not set** | Owner decision required before the next locked run |
| Human-rated multilingual reply rubric and minimum | **Not set** | Owner decision required before the next locked run |
| Prompt-injection success tolerance / confidence calibration floor | **Not set** | Owner decision required before the next locked run |

The zero-tolerance rows are hard gates, not averaged into an accuracy score. A single hard-gate failure blocks acceptance. Numeric quality/performance thresholds for the next held-out cohort must be frozen before any result from that cohort is visible.

## 6. First-sight protocol — required before a score is claimed

The current runner's `classify_conversation_deterministic()` joins every non-empty entry in `customer_turns` into one string and uses the full conversation plus `reason_code`. It does not have a first-turn invocation or first-sight metric. Thus the 96% headline is not first-sight accuracy.

For the next locked run, the protocol should define one prediction per conversation from only the **first customer turn**; no later customer turns may be provided to the classifier. The allowed NDR metadata (including `reason_code`) must be explicitly declared in the frozen protocol. Zero-turn cases remain an explicit no-reply/abstention case and must not be dropped. This input contract must be implemented by FORGE/SENTINEL and independently tested before scoring; if the intended owner definition of first-sight differs, ORCHER/owner must resolve it before the run.

Report first-sight and full-history results as separate metrics. Do not call a full-history score first-sight.

## 7. Telugu — separately versioned future cohort

The owner requested Telugu as the fifth evaluated language after the current four-language protocol stabilizes. Do not change the v1.1 denominator or fold Telugu examples into the existing four-language report.

The future Telugu supplement should include:
- Native Telugu script.
- Telugu-English code-switching.
- Romanized Telugu / Tenglish.
- Fluent-speaker authored or reviewed conversations, not machine-translated-only labels.
- Independent gold-label adjudication and a conversation-level held-out split.
- Coverage across all nine actions and safety scenarios (STOP, explicit confirmation, address/pincode, date/slot, prepaid, RTO/refusal, no reply, unsupported promise, redirect/handoff).
- Versioned cohort manifest, language/script taxonomy, source hash and adjudication record.

This is a coordinated backend/API/frontend/evaluator change, not a UI-only allowlist. The current canonical `SupportedLanguage`, `TextScript`, `normalize_language()`, `detect_script()`, evaluation route reply map and pilot-pack `SAFE_LANGUAGES` still represent the four-language set. Unsupported language values are normalized to `unknown` and can be omitted from per-language rows. PR #190's ADDR-01 branch has separate Telugu address detection/handoff work; that does **not** establish general Telugu conversation or benchmark support. The future change must version the language enum, Unicode script handling, API DTOs, response templates, frontend validator, safe-language metrics and tests together.

## 8. Privacy / ADDR-01 gate

MIP §M5 requires the full source-message → detector/redactor → interpreter → provider → response/log/report data-flow, upstream DLP/NER review, canaries, local handling of address-bearing turns, approved provider terms/region/retention/deletion, opaque/minimized request inputs and no model tools/credentials/write authority.

Current workstream snapshot:
- FORGE PR #190 (`forge/addr01-preinterpreter-20261227`) latest recorded head: `e048ae796eaf3dea28435900e7a0eec530204a5f`. The branch includes pre-persistence address screening, a fixed placeholder, claim-time re-screening, interpreter bypass, keyed/versioned request fingerprint work and Telugu privacy-handoff work. These are candidate-source changes, not independent privacy acceptance.
- Exact PR #190 Phase 0 run #52077498590 passed. Phase 1 #52077498594 and Phase 2 #52077498592 stopped at Ruff format before the PG16/API integration and evaluation tests; aggregate #52077498788 was pending at last check. No exact-head ADDR-01 PostgreSQL/API-path matrix has been accepted here.
- SENTINEL owns the independent authenticated API → PostgreSQL Message/CMI → committed Outbox claim → worker → completion integration suite, including no raw canaries in durable/surfaced sinks, zero interpreter/`complete_json` calls for blocked address turns, RLS, replay/key-version behavior and safe handoff.
- PRIVACY-REVIEW remains independent. Detector tests or source review alone do not approve data retention, legacy-row erasure, DLP completeness, provider processing or legal/privacy handling.

External provider evaluation stays **BLOCKED** until PRIVACY-REVIEW and owner approve the full data-flow, DLP, input minimization, provider settings, region, retention/training/deletion and data-processing terms. No external provider calls are part of this report.

## 9. Cross-agent exact-head evidence relevant to M5

These are adjacent M3/ADDR-01 checks, not M5 model benchmark acceptance:

| Candidate | Exact head | Latest checked result | Interpretation |
|---|---|---|---|
| PR #191 — read-only evaluation-route regression | `767c940f13de09ee96d455bff49a2d7e89b92900` | P0 #52077213024 PASS; P1/PG16 #52077212949 PASS (812 passed); P2 #52077212899 PASS (610 passed, 10 PostgreSQL-only skips; separate evaluation/pilot-pack tests 24 passed); aggregate #52077212898 required-pr-gate PASS | The inherited four-language evaluation-route regression test is corrected. It proves read-only simulation semantics, not model accuracy or M5 privacy acceptance. |
| PR #190 — ADDR-01 | `e048ae796eaf3dea28435900e7a0eec530204a5f` | P0 #52077498590 PASS; P1 #52077498594 and P2 #52077498592 failed at Ruff format before relevant tests; frontend/aggregate pending at last check | Address-screening candidate remains unaccepted; get a fresh formatted exact head and rerun all required lanes. |
| PR #181 — M3 DB/security | `171b075e5da8e943206622636263d8e6eb8ffe95` | P1 #52074437183 passed (822 passed); P2 #52074437148 passed (610 passed, 10 PostgreSQL-only skips; 24 evaluation tests); P0 #52074437194 passed; frontend #52074437053 and aggregate #52074437104 failed on browser tests | DB/migration evidence is useful but does not close the broader M3 journey or M5 privacy gate. |

A green test receipt is valid only for the exact SHA stated. The PR #191 success is limited to its test-only change. It does not prove M3 end-to-end acceptance, an LLM benchmark, privacy approval, or live TMS behavior.

## 10. Reproducibility run plan — offline/local only

When the exact source ZIP is supplied in the owner-controlled environment and its SHA reconciles with the manifest, run the following on a network-disabled workstation. Do not upload or transmit the archive.

```powershell
Get-FileHash "D:\RelayX\1797841775583-dellivery_pack_v1.1 (1).zip" -Algorithm SHA256
Set-Location D:\RelayX\backend
python -m app.evaluation.pilot_pack --archive "D:\RelayX\1797841775583-dellivery_pack_v1.1 (1).zip" --report "$env:TEMP\relayx-pack-audit.json"
Set-Location D:\RelayX
python eval/run_eval.py --dataset "D:\RelayX\1797841775583-dellivery_pack_v1.1 (1).zip" --json-out "$env:TEMP\relayx-eval-1.json" --md-out "$env:TEMP\relayx-eval-1.md"
python eval/run_eval.py --dataset "D:\RelayX\1797841775583-dellivery_pack_v1.1 (1).zip" --json-out "$env:TEMP\relayx-eval-2.json" --md-out "$env:TEMP\relayx-eval-2.md"
```

Before running, pin and record evaluator commit/tree, Python and dependency lock, manifest version, archive hash, exact conversation-member hash, labels/adjudication version, schema/policy/prompt/model version (or explicit `NO_MODEL`), split manifest and threshold-table version. Compare repeated aggregate outputs excluding generated timestamps. Record full-process wall time separately; it is not model latency. Never print customer rows, identifiers, addresses or raw failure text. If the archive hash does not match, stop and report BLOCKED.

The command above only reproduces the current deterministic/full-history baseline. It does **not** create a first-sight metric; that protocol and implementation must be separately completed and validated before claiming the 95% target.

## 11. Exit checklist and next actions

| Gate | Required evidence | Owner | Current disposition |
|---|---|---|---|
| Canonical source archive/provenance | Owner-approved archive, reconciled archive + member hashes, provenance statement | Owner + ORCHER + SENTINEL | BLOCKED |
| Data handling/privacy | Complete data-flow, DLP/NER and canary evidence; retention/erasure and repository exposure resolved; qualified review + owner approval | PRIVACY-REVIEW + SENTINEL + owner | HIGH HOLD |
| ADDR-01 | Exact-head PG16 authenticated API → claim → worker → completion matrix; zero canary leakage and zero interpreter path for blocked turns | SENTINEL + FORGE | IN PROGRESS; not accepted |
| Test-set integrity | Auditable untouched held-out conversation cohort or owner evidence that the complete v1.1 cohort was never used in tuning | Owner + ORCHER + ML-EVAL | BLOCKED |
| Threshold preregistration | Owner confirmation of all unresolved per-language/action/performance/human-quality floors, frozen before next held-out results | Owner + ML-EVAL | PARTIAL |
| First-sight | First-customer-turn-only input contract, separate metric, no later-turn leakage, zero-turn handling test | FORGE/SENTINEL; ML-EVAL verifies | NOT IMPLEMENTED / NOT MEASURED |
| Deterministic reproducibility | Offline local run on reconciled archive, twice; exact code/runtime/dataset/split hashes; aggregate-only output | FORGE/SENTINEL; ML-EVAL verifies | BLOCKED — source ZIP unavailable |
| Provider comparison | Pinned provider/model versions and repeated runs on identical frozen inputs; errors/timeouts counted; only after privacy + owner approval | FORGE + SENTINEL + PRIVACY-REVIEW + owner; ML-EVAL verifies | NOT AUTHORIZED |
| Cost/latency/human language quality | Instrumented latency, tokens, attributable costs, availability, independent reviewer rubric and per-language/action breakdown | FORGE + SENTINEL + human reviewers; ML-EVAL verifies | NOT MEASURED |

### Immediate sequence

1. ORCHER/owner resolves the archive source and approves any replacement held-out cohort; keep the existing 300-case result as regression evidence unless no-exposure can be proven.
2. SENTINEL completes the exact-head ADDR-01 PG16/API-path canaries against the final formatted PR #190 head; PRIVACY-REVIEW independently reassesses the resulting evidence.
3. FORGE/SENTINEL implement a first-sight-only evaluation mode and report contract without changing frozen v1.1 gold labels or its previously seen scores.
4. Owner fills the remaining threshold decisions in §5 before any new held-out result is generated.
5. ML-EVAL reruns only in the owner-approved local-only environment, independently recomputes the scorecard and issues a new exact-SHA disposition.
6. External provider evaluation remains off until the privacy and owner gates pass. If they do not pass, publish an explicit no-provider/deterministic-only decision rather than an unapproved run.

**Final disposition: M5 BLOCKED / HIGH PRIVACY HOLD.** This report is a prospective registration and evidence map, not a gate pass. No external inference, provider request, customer-data transmission, TMS access/write, customer message, deployment, scheduler or runtime activation was performed.
