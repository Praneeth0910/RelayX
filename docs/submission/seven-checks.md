# RelayX — Seven-Check Submission Register

**Review date:** 27 December 2026  
**Current main reviewed:** `9eb980dc3d8979d40b53e71a1a40506c5fd26f59`  
**Purpose:** report evidence honestly; a checkbox is not marked complete because code or documentation merely exists.

| # | Submission check | Current verdict | Evidence / remaining action |
|---|---|---|---|
| 1 | Repository is public and was created after the brief unlocked | **PARTIAL** | GitHub confirms public visibility and creation at 2026-12-23 18:15:24 UTC (23:45:24 IST). The authoritative brief-unlock timestamp is not in the retrieved brief/source set, so ordering cannot be certified. |
| 2 | No secrets in repository or its history | **BLOCKED** | A historical commit exposed two Neon database credentials and a tenant JWT signing fallback. Owner-side rotation/revocation and proof old values reject remain unverified. Secret Scanning state is unavailable through the connected integration; historical branch/PR ancestry has not been fully cloned and inspected. |
| 3 | Browser regression suite passes across desktop/tablet/mobile | **REMEDIATION IN PR** | Post-merge run #52147094179 failed 18 journeys (60 passed). Remediation updates queue copy, Clients navigation and operator metrics interception. New exact-head Playwright evidence is required before completion. |
| 4 | Live link works in an incognito window | **BLOCKED** | No Cloudflare Workers/OpenNext/Containers deployment manifest, Cloudflare account binding, verified public preview URL or incognito smoke evidence is available. Do not use a Vercel preview as proof of the requested Cloudflare release. |
| 5 | README has setup, .env.example, test logins, feature status and AI usage log | **DOCUMENTATION REMEDIATED IN PR** | README now links to `.env.example`, includes bounded local demo steps and temporary test-token issuance, current feature states and the AI usage log. Validate the links and commands on the exact PR head. No static/shared test password is published. |
| 6 | ARCHITECTURE has diagram, data model and trade-offs | **DOCUMENTATION REMEDIATED IN PR** | Architecture now separates current local demo from the undeployed Cloudflare target, includes a domain entity/relationship summary and decision trade-offs. Validate the document links and diagram rendering on the exact PR head. |
| 7 | Required endpoint and tool names match the original brief exactly | **SOURCE CROSSWALK COMPLETE; BRIEF MATCH UNVERIFIED** | `docs/submission/endpoint-tool-name-crosswalk.md` records exact current RelayX HTTP paths, TMS paths and Python adapter method names. The original unlocked competition brief was not found, so line-by-line brief equivalence cannot be certified. |

## Release decisions that must stay separate

- A public repository is not a live app.
- A local synthetic demo is not a deployed judge preview.
- A green lint/build or merged visual change is not a full browser/product acceptance.
- Provider adapter code is not a successful Gemini/Groq request.
- A proposal/customer confirmation is not a TMS acknowledgement or a rescued shipment.
- A code/documentation cleanup cannot revoke a credential that was exposed in Git history.

## Owner / external evidence required

1. **Credential incident:** rotate/revoke the two Neon identities and tenant JWT signing key at their issuers/approved secret store; prove old database credentials and old JWTs are rejected; complete the independent full-history/refs audit. Do not rotate the operator idempotency HMAC solely on the previously inspected empty Compose fallback.
2. **Governance:** configure and independently verify OD-12 main branch protection and the required PR gate.
3. **Cloudflare:** authorize target account/zone/region, workload identity and secret-manager/key custody (OD-13/OD-14); then implement and test the Next.js Worker/OpenNext plus FastAPI Container routing and PostgreSQL migration path.
4. **Brief compliance:** supply the unlocked brief or authoritative URL and unlock timestamp to finish checks 1 and 7.
