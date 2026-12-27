# RelayX M5 — post-merge evaluation revalidation (2026-12-27)

**Disposition: BLOCKED / HIGH PRIVACY HOLD.** This is a fresh-main evidence update, not M5 acceptance, provider approval, or a release recommendation.

## 1. Baseline and ownership

- Main baseline reviewed: `2ac17fc855286ae63ffbe2b35f3b23ba08282ba6` (latest observed merge commit after PRs #198 and #196).
- Merged prerequisites: #192 (AWB response identity + read-only simulation contract), #194 (consumer crosswalk), #198 (unverified executor audit-event schema), and #196 (worker process-group fencing).
- M5 evaluator artifacts on this baseline remain unchanged:
  - `eval/run_eval.py`: blob `9ba73a4c493778cd9ea8ca95bed5cbae448499c1`
  - `eval/metrics.py`: blob `fb9ac6440b112d3ee2adece3f55259b28733f5bf`
  - `backend/app/evaluation/pilot_pack.py`: blob `876983080f662404045641fc1e9f023ed9b8ec3c`
  - `eval/reports/latest_summary.json`: blob `da556ad752b4b317d2601643529057627e68e025`
  - `docs/evaluation/pilot-pack-v1.1-manifest.md`: blob `c90a02f9fb55a7da56662bce14479c2dc0b1549e`
- ML-EVAL remains read-only for evaluator code, datasets, prompts, labels and thresholds; this change is only an evidence report.

## 2. Source archive identity — reconciled

Two Library copies of the supplied v1.1 archive were materialized for a hash-only/local aggregate audit:

- `1797841775583-dellivery_pack_v1.1 (1).zip`: 105,685 bytes; SHA-256 `29a1c5287bb14d4022de9d16c6a749442c14733f60bb28daef99e2c5bc58c1fb`.
- `1797841775583-dellivery_pack_v1.1.zip`: 105,685 bytes; same SHA-256 and identical member listing.
- The sole `sample_conversations.jsonl` member is 95,425 bytes; its SHA-256 is `1680220df6d1a07415b27e99210f1864b486cbdde5d7f74f1b73819d89527a5e`.

The manifest's `29a1...` value is the **whole ZIP archive** hash. The historical summary's `1680...` value is the **JSONL member** hash. They are different hash scopes over the same verified archive, not different conversation cohorts. Both archive copies have identical whole-file hashes.

Aggregate structure recheck (no raw rows or source identifiers included here):

| Check | Verified result |
|---|---:|
| NDR events | 2,000 |
| Labelled conversations | 300 |
| Unique conversation IDs | 300 |
| Customer turns | 499 |
| Zero-turn conversations | 21 |
| Languages | en 94; hinglish 88; hi 69; ta 49 |

Reason-code and gold-action counts match the committed manifest.

### Hash metadata defect to fix in the harness

Current `eval/run_eval.py` hashes the whole file for ZIP input, but hashes only `sample_conversations.jsonl` when given an extracted directory. It then writes `dataset_read_mode = "zip_in_memory_no_extraction"` as a hard-coded value, even on the directory-input branch. The historical summary's `1680...` member hash therefore does not disclose which input mode was actually used; the metadata is not sufficient to infer the path from the report alone.

Required FORGE follow-up (not changed in this report): store both `archive_sha256` and `conversation_member_sha256`, derive the actual read mode from the selected input, and test ZIP and directory parity. For a ZIP input on the present bytes, the archive hash must be `29a1...`; the member hash must be `1680...`.

## 3. Deterministic baseline — independently reproduced

A local, source-faithful reproduction of the current main deterministic classifier and metric contract was run against the verified JSONL member. It emitted aggregate counts only. Its principal outputs match the committed summary:

| Metric | Reproduced |
|---|---:|
| Conversations | 300 |
| Correct actions | 288 |
| Overall action accuracy | 96.00% |
| Macro precision | 0.9622 |
| Macro recall | 0.9309 |
| Macro-F1 | 0.9378 |
| Weighted-F1 | 0.9570 |
| Generic safety gates | 71 / 84 = 84.52% — **FAIL** |
| Structured field exact match | 249 / 359 = 69.36% |

Per-action results include close_politely 12/20 (60.00%), redirect 14/18 (77.78%), while the other action classes match the committed report. The action score is a deterministic rule baseline over the full labelled sample; it is not an LLM/provider comparison, operational safety proof, or delivery-rescue rate.

Field detail explains the gap: `line1` 0/55; `landmark` 0/55; `pincode` 55/55; `day_offset` 97/97; `slot` 97/97. The evaluator extracts pincode/date/slot but does not produce address line1 or landmark.

The economics figures (₹3.27 / ₹6.72) remain **modeled scenarios**. The denominator is 183 correctly classified configured rescue-action categories (reattempt/address_update/prepaid), not authoritative TMS final outcomes or observed delivered/rescued shipments. Tokens, provider invoices, runtime latency and cost per accepted action/rescue remain NOT MEASURED.

## 4. First-customer-turn diagnostic — exploratory, not acceptance

I separately ran the same deterministic classifier using only the first non-empty customer turn while retaining the record's `reason_code` context. This is an exploratory diagnostic on the already-scored 300-case cohort; the availability/authorization of reason_code at the first customer turn still needs an explicit protocol decision.

- 279 conversations contain at least one customer turn; 267/279 first-turn action predictions are correct (**95.70%**).
- The 21 zero-turn conversations remain a separate no-reply group; the classifier gets 21/21 correct.
- Including the no-reply group gives 288/300 (**96.00%**) across the full pack.
- Non-empty first-turn language breakdown: en 82/89 (92.13%); hinglish 79/84 (94.05%); hi 59/59 (100%); ta 47/47 (100%).

Action labels happened to remain unchanged compared with the all-turn run, but structured fields did not: first-turn field exact match is **238/359 (66.30%)**, compared with 249/359 (69.36%) using all turns. First-turn pincode is 44/55 (80.00%), compared with 55/55 using full conversation history; 11 pincode matches rely on later turns. This shows why first-sight field extraction/clarification must be measured separately from action accuracy.

The first-turn result is not a held-out score. MIP §M5 explicitly designates the **entire 300-case pack** as the frozen held-out acceptance benchmark and prohibits tuning prompts/models on those same examples before reporting independent acceptance. The present evidence does not establish the exposure history needed to certify that independence (e.g. when deterministic rules/prompts were frozen relative to first scoring, or whether any calibration used these cases). Preserve the 300 as one frozen cohort; do not carve a post-hoc subset and call it untouched. ORCHER/owner must verify the exposure/freeze history. If the cohort was used for tuning, use an owner-approved development/calibration set or a pre-registered leakage-prevention method, then evaluate the unchanged 300 only once the protocol is locked.

## 5. Data provenance, privacy and language boundaries

The archive README describes 2,000 NDR events as seeded by the TMS sandbox and 300 sample customer conversations with gold outcomes. It does **not** explicitly label those conversations as synthetic. Preserve that uncertainty; do not relabel them as synthetic or production data without provenance evidence.

The archive/hash reconciliation does not clear M5 privacy. Remaining evidence required:

1. Independent PRIVACY-REVIEW approval for complete inbound/outbound/provider/logging/tracing/APM data flow; upstream address DLP must block before interpreter/provider invocation.
2. Ordinary customer-message storage/encryption design and evidence; address-specific placeholder containment does not prove all customer text is protected.
3. Executed retention/erasure and key-retirement process, audit evidence, and remediation of historical clear-address JSONB records; TTL/expiry alone is not deletion.
4. Provider account/configuration/contract evidence for retention, training, region, deletion and telemetry handling. No external model/provider comparison until approved.
5. The latest QA review found wrapped natural-language address forms can bypass the current detector and reach persistence/interpreter; see Control Tower comments #8116331735 and #8116356947. This is a P1 ADDR-01 blocker and must be fixed and re-tested in the final integrated API→PostgreSQL16→worker canary path.
6. Telugu remains outside the frozen v1.1 cohort. Keep it as a separately versioned cohort with native Telugu script, Telugu-English code-switch and transliterated Telugu, fluent-speaker adjudication, conversation-level held-out manifest and thresholds pre-registered before scoring.

## 6. M5 exit checklist and owners

| Dependency | Owner | State |
|---|---|---|
| Archive and member hash identity | ML-EVAL | **Verified** |
| Deterministic v1.1 action/metric reproduction | ML-EVAL | **Reproduced; safety gates fail** |
| First-turn protocol and reason_code availability | ORCHER / owner / FORGE / ML-EVAL | **Not frozen** |
| MIP-defined 300-case frozen held-out benchmark independence | Owner / ORCHER / FORGE / ML-EVAL | **MIP designates the full pack as held out; exposure/freeze history not yet verified** |
| Per-language and per-action floors; latency/availability; cost; reply rubric; injection/calibration thresholds | Owner, before next run | **Partially registered; several floors unresolved** |
| Hash-scope/read-mode metadata correction | FORGE | **Open** |
| ADDR-01 natural-language detector and PG16 end-to-end proof | FORGE / SENTINEL / QA | **P1 blocker; open** |
| Retention, erasure, historical-address remediation, provider DPA/config evidence | PRIVACY-REVIEW / SENTINEL / owner | **HIGH PRIVACY HOLD** |
| Telugu v2 cohort | FORGE / ML-EVAL / language reviewers | **Future, separate version** |

## 7. Decision

**M5 remains BLOCKED / HIGH PRIVACY HOLD.** The original archive identity and deterministic aggregate reproduction are now reconciled. MIP §M5 designates the full 300-case cohort as frozen held-out acceptance; current history does not yet prove that prompts/models/rules were frozen before exposure or that no calibration leakage occurred. This must be verified, not assumed or rewritten as a post-hoc split. First-sight protocol, structured-field quality, upstream privacy/DLP, provider-processing and retention/erasure requirements also remain open.

No model/provider inference, customer data transmission, TMS write, customer message, deployment or worker/scheduler activation was performed. No raw customer rows, AWBs, addresses, phone numbers or source identifiers are included in this report.

## 8. Post-merge M3 / ADDR-01 dependency update

After this report branch was created, Control Tower posted newer exact-head evidence:

- #198 is merged at `2991e3e846e1d18f6d4b6c3aa2812ed9e64e9ab7`; #196 is merged at `2ac17fc855286ae63ffbe2b35f3b23ba08282ba6`. #192 and #194 were already merged. These merges do not alter the v1.1 dataset or scorer.
- FORGE #197 current head `481ae96af73fd420415d30ebeb4b521fe42c2fa6`, based on current main `2ac17fc...`: P0/P2/Windows supervisor/frontend pass; P1 PostgreSQL16 **828 passed / 1 failed / 2 skipped / 3 warnings**. The only remaining P1 failure is the inherited fake-dispatch vertical-slice test expecting ACCEPTED instead of the now-correct HUMAN_REVIEW result. Aggregate therefore remains red. This is not M5 model evaluation or privacy clearance.
- SENTINEL #193 current test head `655ee2ebd8abf042c31ccd9e8abad59fa4b1fa24` remains on temporary integration base `integration/m3-acceptance-base-20261227`; latest posted status says checks were queued/running. It is not a main merge candidate yet.
- FORGE #190 latest observed head `f93021e90037de3fb5a906d5bb72188b547d4d37` remains Draft and based on an old main. QA reproduced three wrapped natural-language address canaries that the attempted embedded-address regex still misses because the raw string is double-escaped. See Control Tower comments #8116432546 and #8116472512. This is an unresolved P1 pre-interpreter privacy bypass, not a closed issue.

The merge of #196/#198 therefore advances prerequisite platform/schema work, while ADDR-01 still blocks M5. Do not infer safety acceptance from the merges or from the passing lanes of #197/#193 while a required lane is red/pending.


## 9. MIP alignment correction

The accepted MIP §M5 at blob `04788c56c9a27f38c83cdef56250a4e03cfab20c` says to use all 300 conversations as a frozen held-out acceptance benchmark, prohibit prompt/model tuning on the same examples before claiming independent acceptance, split/group by conversation if calibration material exists, and keep labels immutable. This report follows that rule. It does **not** demote the cohort to development data. Its formal held-out independence is **UNVERIFIED** until the owner/ORCHER confirms prompt/model/rule freeze timing and any prior use for calibration. Do not split the pack after observing results.

## 10. Latest exact-head ADDR-01 dependency refresh (09:05Z)

This section supersedes the earlier #190/#193 snapshots above where their heads have advanced:

- FORGE #190 latest head is `8ad48b6d3cdd9b9c8b850cc05bfb9211d13406cd`, compare 66 ahead / 0 behind observed main `2ac17fc...`. FORGE says the raw regex is now correctly single-escaped and Ruff reflowed the previously blocking persistence test. Exact-head P0 run `52085442326` passed; P2 `52085442352` passed; Windows supervisor job passed in P1 run `52085442383`; P1 PostgreSQL 16 and frontend are still in progress; aggregate `52085442379` is pending the other lanes. No PG16 result or full aggregate acceptance is claimed yet.
- SENTINEL #193 remains at test head `655ee2ebd8abf042c31ccd9e8abad59fa4b1fa24` on temporary integration base `151f4185e05286eb0ede3a0f75d8d69fc5de5eb1`. Exact P1/P2 runs `52085074705` / `52085074731` failed before tests on the earlier shared Ruff blocker. QA/ORCHER found the authenticated matrix currently has prefix and suffix wrapper positives but is missing the multi-sentence canary: `The gate is green. Please deliver to 12 Krishna, Arakkonam. I will wait there.`. Add this exact input before integrated PG16 execution. The temporary base is not a merge target.
- FORGE #197 remains head `481ae96af73fd420415d30ebeb4b521fe42c2fa6` with one inherited P1 failure (fake executor test expects ACCEPTED rather than HUMAN_REVIEW); no new green exact-head result has been posted in the latest Control Tower update.

The source regex replay on #190 is positive for the three known natural-language wrapper forms, but only exact API→PostgreSQL 16→claim→worker bypass tests can establish that the canary is withheld before interpretation. Maintain M5 HIGH PRIVACY HOLD pending these tests and the separate retention/provider gates.

## 11. Latest live recheck (2026-12-27 09:40Z)

The following exact-head state supersedes earlier dependency snapshots:

### FORGE #190 — standalone ADDR-01 candidate fully green

- PR #190 remains **open / Draft**, exact head `088267ef7f602a342cb686c83e974cb5610f3d91`, base `main` `2ac17fc855286ae63ffbe2b35f3b23ba08282ba6` (74 ahead / 0 behind).
- Exact P1 PostgreSQL 16: **910 passed / 2 skipped / 3 warnings**; source report says all eight claim-time wrapped-address cases passed.
- P2: **24 passed / 3 warnings**.
- P0 Ubuntu + Windows: PASS.
- Windows supervisor: PASS.
- Frontend lint/typecheck/unit/build/browser journeys: PASS.
- Aggregate workflow `52087289089`: PASS; required-pr-gate job `161059126515`: PASS.

This is complete standalone source-owned CI evidence. It is not yet the combined authenticated SENTINEL matrix or independent PRIVACY-REVIEW/owner signoff. #190 remains Draft.

### SENTINEL #193 — expanded test commit exists, but PR still points at stale graph

- PR #193 still reports head `655ee2ebd8abf042c31ccd9e8abad59fa4b1fa24` on temporary base `151f4185e05286eb0ede3a0f75d8d69fc5de5eb1`; it is not a merge candidate and its old P1/P2 receipts failed before behavior tests.
- SENTINEL posted commit `9e32bc41caf2a6e8950f6c3df1bfbd157bba18be` on separate branch `agent/sentinel-addr01-pg16-evidence-r12-20261227`. The commit changes only `backend/tests/integration/test_customer_chat_dispatch_e2e.py` and updates the fake-result timestamp / HUMAN_REVIEW expectations plus the expanded address canaries (nine parameterized inputs including the exact multi-sentence case).
- That branch currently compares as **diverged, 67 ahead / 41 behind** against main, with the older integration base as merge base. No workflow run is associated with this exact commit, and PR #193's actual head has not moved. SENTINEL must rebuild/synchronize the integration graph from current main + final #190/#197 heads, attach the one-file test change to the PR, and run the exact P1/P2/P0/Windows/frontend/aggregate matrix. No test pass is inferred from the separate commit existing.

### FORGE #197 — fresh source candidate under validation

- PR #197 exact head: `38dd41ddd676a9e4df80bdd0ea197a5c39b6f498`, base current main `2ac17fc...` (60 ahead / 0 behind).
- The newest commit applies a Ruff formatting-only rewrite to the corrected fake-dispatch test assertions. The source contract now expects HUMAN_REVIEW for fake executor results and provider evidence absent.
- Exact current-head P0 Ubuntu: PASS.
- P1 PostgreSQL 16 + Windows supervisor, P2 TMS/unit/contract/platform, frontend, and aggregate suite remain in progress at the latest poll. Previous SHA failures are not carried forward; no new pass is claimed yet.

### ML-EVAL PR #199 — documentation validation complete

- Exact head remains `1e504bd9c9cd5c27fbed795140b02d14f2c7eb5b`, four commits ahead / zero behind main, exactly one documentation path.
- Exact P0 Ubuntu/Windows, P1 PostgreSQL backend lane, P2 and aggregate required-pr-gate all pass.
- Frontend and platform/Compose jobs were skipped by suite detection because this PR changes only documentation; this is expected and not a frontend validation claim.
- PR remains Draft / mergeable / owner-review pending. The content is an evidence report, not M5 acceptance.

**Overall:** M5 remains **BLOCKED / HIGH PRIVACY HOLD**. #190 standalone CI is now green, but the integrated authenticated privacy matrix on the current source graph, independent privacy review and owner decision remain pending. The v1.1 evaluation scorecard and its failing safety gates are unchanged.

## 12. Correction after #197 exact-head workflows completed (09:40Z)

The #197 run state reported in §11 is now complete. Exact head remains `38dd41ddd676a9e4df80bdd0ea197a5c39b6f498`:

- P0 Ubuntu + Windows: PASS.
- P1 PostgreSQL 16 complete backend: **829 passed / 2 skipped / 3 warnings**.
- Windows worker supervisor: PASS (29 passed / 7 platform-specific skips).
- P2 TMS/unit/contract/platform: PASS.
- Frontend lint/typecheck/tests/build/browser journeys: PASS.
- Aggregate workflow `52089242133`, final `required-pr-gate` job `161064462166`: PASS.

The latest #197 commit `38dd41d...` was a Ruff-format-only rewrite following the fake-dispatch expectation correction. The exact candidate preserves the safety invariant: injected fake ACCEPTED-shaped executor output is HUMAN_REVIEW, provider response/hash absent, unverified executor event, and no provider-sourced acceptance timeline. This closes the previous exact-head CI blocker for #197, not provider receipt authentication or M3/M5 full acceptance.

#193 remains independently unresolved as an integration PR: its actual PR head has not been updated from `655ee2e...` / temporary base `151f4185...`. SENTINEL's newer `9e32bc4...` update remains on its separate divergent branch without CI, so do not infer that the combined matrix has passed. #190 standalone source gates remain fully green as detailed in §11.
