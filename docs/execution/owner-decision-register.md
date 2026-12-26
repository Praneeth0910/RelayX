# RelayX — Owner Decision Register (OD-01..OD-12 and completion gates)

| Field | Value |
|---|---|
| Document ID | RELAYX-ODR-001 |
| Version | 1.0 |
| Status | ACTIVE — owner-approved 2026-12-26 decisions posture |
| Authority | [Master Implementation Plan](master-implementation-plan.md), [Owner Decisions Record](m1-owner-decisions-od01-od05.md), [Completion Plan](completion-plan-m0-m10.md) |
| Coordination hub | [Issue #142](https://github.com/Praneeth0910/RelayX/issues/142) |

> The project owner is the final authority for scope, ADR acceptance, provider selection, credentials, risky experiments, release and merge. No agent may silently choose a cloud vendor, KMS, operational cadence, privacy approval or production activation. "Available / to be provided by owner" means these decisions are planned as executable gates, not pre-authorized side effects.

## 1. Accepted M1 owner decisions (preserved from `m1-owner-decisions-od01-od05.md`)

| ID | Decision | Approved choice | Status |
|---|---|---|---|
| OD-01 | Deployment target, region & workload identity | Local Docker Compose for M1–M3 dev/test; select cloud target before M8 staging | Accepted for dev/test; cloud selection pending owner confirmation for M8 |
| OD-02 | Secret manager / KMS & key custody | Purpose-separated local/dev resolver interface for M1; cloud KMS adapter after OD-01 selection | Accepted for M1.1; cloud adapter pending |
| OD-03 | AWB encryption & lookup-HMAC rotation | Envelope AES-GCM with tenant-bound AAD; dual-read lookup-HMAC rotation before re-keying | Accepted |
| OD-04 | Initial operator token issuer | Provider-neutral OIDC/JWKS verifier; no new OIDC/BFF layer for first slice | Accepted; pilot token delivery still to be confirmed |
| OD-05 | Non-production origins, cookies & link delivery | `HttpOnly; SameSite=Lax` (`Secure` on HTTPS), CSRF in memory only, explicit dev origin allow-list | Accepted for dev/test; staging/production origin/cookie settings pending |
| OD-12 | Branch protection on `main` | Require PRs, `RelayX / required-pr-gate`, block force-push and deletion | **BLOCKED** — `main.protected=false`, rulesets empty; owner action in GitHub Settings |

## 2. Completion-wave owner decisions and gates

| ID | Decision / gate | Blocks | Owner posture | Evidence required to close |
|---|---|---|---|---|
| OD-12 | Enable and verify `main` branch protection and required status checks | M0, M9 | Available / to be provided | GitHub Settings verification (require PRs, owner-approved review, `required-pr-gate`, no force-push/direct push), recorded without secrets |
| OD-13 | Cloud target, region, networking and workload identity for staging | M1 cloud adapter, M2 deployment topology, M8 | Available / to be provided | Signed owner decision + deployment manifests reviewed by SRE-REVIEW |
| OD-14 | Cloud KMS/secret-manager selection and key custody (creation, rotation, recovery, revocation, audit) | M1, M4 credential source, M8 | Available / to be provided | Accepted ADR-008 update + adapter tests + rotation/revocation/emergency-disable runbooks |
| OD-15 | Trusted operator token issuance/delivery for pilot and permitted origins/cookie domain | M1, M6, M10 | Available / to be provided | Frozen OD-04/OD-05 extension + tenant-derived principal verification |
| OD-16 | Assign independent roles QA-REDTEAM, SRE-REVIEW, PRIVACY-REVIEW, ML-EVAL | M3, M4, M5, M7, M8, M9 | Available / to be provided | Owner assignment recorded in Issue #142 per MIP §4.2 |
| OD-17 | Post-PR-#140 monitor `workflow_dispatch` first-alert and unchanged-second-run dedup acceptance | M0 | Owner/operator action | Two dispatch run URLs on merged `main`, least-privilege token proof (`PullRequests: write` only), exactly one alert comment then dedup |
| OD-18 | ADDR-01 upstream DLP/address-capture privacy signoff | M5 external provider, M6 live transcript, M9 | PRIVACY-REVIEW + owner | Zero-interpreter / zero-`complete_json` PG16 evidence, PII canary results, signed data-flow decision |
| OD-19 | M5 pre-registered numeric benchmark thresholds and frozen split/provider candidate matrix | M5 | ML-EVAL + owner | Threshold table published **before** results; dataset hash `29a1c5287bb14d4022de9d16c6a749442c14733f60bb28daef99e2c5bc58c1fb`; conversation-level split |
| OD-20 | External LLM provider/data handling approval (retention, logging, training, region, deletion) | M5 provider calls | PRIVACY-REVIEW + owner | Signed privacy decision + approved provider manifest; otherwise deterministic/no-LLM scope only |
| OD-21 | Experiment A sandbox credential reference, exact replay budget and post-commit fault proof | M4 | Available / to be provided | Local secret store reference (never in Git/chat), documented tiny same-key/same-payload budget, QA-REDTEAM redacted evidence review, owner PASS acceptance before any general retry change |
| OD-22 | M2 recurring worker cadence, expected pilot volume, API rate limits, retry budget and deployment boundary | M2 operational runtime, M8 | Owner decision before schedule | Approved cadence/config; no cadence copied from P7 design proposal |
| OD-23 | M7 pre-registered workload model, SLO/performance thresholds and accepted limitations | M7, M9 | Owner + QA-REDTEAM | Threshold table published before staged load matrix |
| OD-24 | Benchmark-ready release candidate signature (GO/HOLD) | M9 → M10 | Owner | M0–M8 accepted or owner-approved N/A, exact-SHA full gate matrix, independent reviews, signed acceptance record |
| OD-25 | Controlled pilot authorization (tenant, cohort, volume cap, hours, retention/deletion, support and incident ownership) | M10 pilot | Separate owner decision after M9 | Signed pilot authorization in Issue #142 |
| OD-26 | Live-production approval | Post-pilot | Separate later owner decision | Pilot evidence, production TMS write controls, provider version, staffing, SLOs, risk ownership and rollback/kill-switch tests |

## 3. Hard non-waivable boundaries

- No production customer data ingestion, real customer messages or production customer sessions.
- No production TMS writes, webhook registration or uncontrolled shipment mutation; general ambiguous-write retry stays disabled until OD-21 Experiment A owner acceptance.
- No external LLM/provider selection or activation before OD-18/OD-19/OD-20; never run the 300-case pack through an unapproved external provider.
- No scheduler or worker recurring activation merely because code exists (OD-22).
- No production deployment, public pilot or default-off safety switch change (OD-24/OD-25/OD-26).
- No WhatsApp Business API, Telegram, provider receipts/callbacks or new channels in the first vertical slice.
- No agent self-merges, direct pushes to `main`, or repository protection changes by automation.
