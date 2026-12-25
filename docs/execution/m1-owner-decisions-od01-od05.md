# M1 Owner Decisions Record (OD-01 through OD-05, OD-12)

| Field | Value |
|---|---|
| Milestone | M1 — Security, secrets, identity and runtime composition (`RELAYX-MIP-001`) |
| Status | **ACCEPTED** (Owner approved 2026-12-25) |
| Approver | Project Owner (Praneeth Gupta) |
| Baseline | `main` at PR #111 merge (`d30cdef81b5be13efcb5522482c25597338fdcc5`) |

## Recorded Decisions

| ID | Decision | Approved Choice |
|---|---|---|
| **OD-01** | Deployment target, region & workload identity | Local Docker Compose for M1–M3 dev/test; select cloud target (AWS/GCP/Azure) before M8 staging. |
| **OD-02** | Secret manager / KMS & key custody | Purpose-separated local/dev resolver interface for M1; cloud KMS adapter after OD-01 cloud selection. |
| **OD-03** | AWB encryption & lookup-HMAC rotation | Envelope AES-GCM with tenant-bound AAD; dual-read lookup-HMAC rotation required before any re-keying. |
| **OD-04** | Initial operator token issuer | Keep existing provider-neutral OIDC/JWKS verifier; no new OIDC/BFF layer for the first slice. |
| **OD-05** | Non-production origins, cookies & link delivery | `HttpOnly; SameSite=Lax` cookies (`Secure` on HTTPS), CSRF token in memory only, explicit dev origin allow-list. |
| **OD-12** | Branch protection on `main` | Owner action in GitHub Settings: require PRs, `RelayX / required-pr-gate`, block force-pushes & deletion. |

## Next Action

- **SENTINEL / FORGE:** Proceed with M1 design contract & implementation against these accepted defaults (fail-closed, disabled by default, no production credentials or real customer data).
- **Owner:** Complete GitHub Settings branch protection verification for **OD-12**.
