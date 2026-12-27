# RelayX — Seven-Check Submission Register

**Review date:** 27 December 2026
**Current main reviewed:** `ae5c7b83934c45cf146a0e569c913b423abfabd2` (PR #214 merge)
**Verified source/test head:** `423e62dc69b036ddb79963b8b9d8d022904770e6`
**Purpose:** report the result of each requirement against evidence; do not mark external actions complete because code or documentation exists.

| # | Submission check | Current verdict | Evidence / remaining action |
|---|---|---|---|
| 1 | Repository is public and was created after the brief unlocked | **PARTIAL** | GitHub confirms public visibility and creation at 2026-12-23 18:15:24 UTC. The authoritative brief-unlock timestamp has not been located in the retrieved files or email searches, so the ordering is not certified. |
| 2 | No secrets in repository or its history | **BLOCKED** | Neon sent credential-exposure alerts on 2026-12-26 for earlier `docker-compose.neon.yml` commits `3f180c884316cfebf7e577c821259113bfeef3fd` and `95502fb28ed5e1887d7a3d9ac4dfed4d4188e80d`. GitGuardian sent a PostgreSQL-URI alert on 2026-12-27 09:43 UTC, pointing to commit `25bf8d455af20a2ee50d65188344dd58766071e9`. The current default-branch Compose file uses environment-variable placeholders; current code search found no `npg_` prefix or raw `postgresql://` pattern. This does not erase the exposed values from history. Neon password rotation/revocation, tenant JWT-signing-key rotation, and proof that old credentials/tokens are rejected remain unverified. GitHub Secret Scanning alert state could not be read through the connected GitHub integration. |
| 3 | Browser regression suite passes across desktop/tablet/mobile | **PASS** | PR #211 is merged. Exact-head Frontend Validation run [#52154049107](https://github.com/Praneeth0910/RelayX/actions/runs/52154049107) passed lint, TypeScript, unit/component tests, production build and all desktop/tablet/mobile Playwright journeys on `423e62dc69b036ddb79963b8b9d8d022904770e6`. This includes the corrected 320px customer-chat layout and operator 200/401/403 journeys. |
| 4 | Live link works in an incognito window | **BLOCKED** | No verified Cloudflare deployment, Worker/OpenNext or FastAPI Container configuration, account/secret bindings, public preview URL or incognito smoke-test evidence is available. No Cloudflare deployment was performed. |
| 5 | README has setup, .env.example, test logins, feature status and AI usage log | **PASS — DOCUMENTS VALIDATED** | README links to `.env.example`, documents the bounded local synthetic demo and temporary operator-token issuance, current feature status and [AI usage log](../AI-usage-log.md). Phase 0 documentation validators passed on both OSes on the product-validation head. PR #214's evidence-refresh head passed the content validators but its Ubuntu `git diff --check` caught trailing whitespace; this follow-up removes that whitespace. The documented clean local demo has not been independently run from a fresh machine in this review; the operator token is generated locally and is not a shared static credential. |
| 6 | ARCHITECTURE has diagram, data model and trade-offs | **PASS — DOCUMENT VALIDATED** | [ARCHITECTURE.md](../../ARCHITECTURE.md) separates the implemented local synthetic demo from the undeployed Cloudflare target, includes the current domain entities/relationships and records the main trade-offs. Phase 0 documentation validation passed on Ubuntu and Windows. |
| 7 | Required endpoint and tool names match the original brief exactly | **PARTIAL** | [Endpoint/tool-name crosswalk](endpoint-tool-name-crosswalk.md) preserves exact source-backed RelayX HTTP paths, Delhivery TMS paths and Python adapter method names on current main. The original unlocked competition brief and its timestamp have not been found, so line-by-line equality to that brief cannot be certified. Do not rename APIs to guess at missing requirements. |

## Exact-head validation

| Workflow | Run | Head | Result |
|---|---:|---|---|
| Frontend validation | [52154049107](https://github.com/Praneeth0910/RelayX/actions/runs/52154049107) | `423e62d` | **SUCCESS** |
| Phase 0 offline validation | [52154049151](https://github.com/Praneeth0910/RelayX/actions/runs/52154049151) | `423e62d` | **SUCCESS** |
| RelayX required PR gate | [52154049182](https://github.com/Praneeth0910/RelayX/actions/runs/52154049182) | `423e62d` | **SUCCESS** |

PR [#211](https://github.com/Praneeth0910/RelayX/pull/211) merged to main as `c42724b3ca7e084ff8ef6024a5ec9bd18c90d2cf`. PR [#213](https://github.com/Praneeth0910/RelayX/pull/213) then merged the PostgreSQL migration function-grant correction, and PR [#214](https://github.com/Praneeth0910/RelayX/pull/214) merged this evidence refresh at `ae5c7b83934c45cf146a0e569c913b423abfabd2`.

## Release decisions that must stay separate

- A public repository is not a live app.
- A local synthetic demo is not a deployed judge preview.
- Passing browser CI is not proof of a live external API, customer messaging or TMS write.
- Provider adapter code is not a successful Gemini/Groq request.
- A customer proposal confirmation is not a TMS acknowledgement or a rescued shipment.
- Removing a secret from the current tree cannot revoke it from Git history or its provider.

## Owner / external evidence required

1. **Credential incident:** in the Neon Console, reset passwords for the affected Neon project/database roles; rotate the tenant JWT signing key at its issuer; update the approved secret store/runtime; verify old database credentials fail and old JWTs are rejected. Do not paste credential values into chat, GitHub issues, or this register. Complete an independent full-history/refs scan. The Neon alert email identifies the affected project/endpoint; use the alert in the connected inbox and the [Neon Console](https://console.neon.tech).
2. **Governance:** configure and independently verify OD-12 main branch protection and the required PR gate. The successful PR gate run is not proof that branch protection is enabled.
3. **Cloudflare:** authorize the target account/zone/region, workload identity and secret-manager/key custody (OD-13/OD-14); implement and deploy the Next.js Worker/OpenNext plus FastAPI Container routing and PostgreSQL migration path; publish the preview URL and run an incognito smoke test.
4. **Brief compliance:** locate or provide the original unlocked brief and unlock timestamp to finish checks 1 and 7.
