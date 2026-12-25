# Customer Access & Operator Browser Session Architecture Contract (v1)

- **Document ID:** `docs/contracts/customer-access-v1.md`
- **Status:** **PROPOSED** (Contract-first specification; requires owner acceptance and SENTINEL/PIXEL/FORGE review before implementation)
- **Author:** IDENTITY (Customer Grants & Browser-Session Security Architect)
- **Base Commit:** `1ea887cbc254c6b67ef9d25868e6a16f1c6af244`
- **Related Contracts & Primitives:**
  - `docs/contracts/backend-api-v1-proposal.md` (Customer & Operator API v1 shapes)
  - `backend/app/core/operator_auth.py` (Accepted provider-neutral OIDC/JWKS `OperatorPrincipal` verifier)
  - `backend/app/db/session.py` & `backend/app/db/models.py` (Transaction-local RLS tenant isolation)
  - `docs/execution/current-status.md`

---

## 1. Executive Summary & Architectural Principles

RelayX serves two fundamentally distinct external surfaces:
1. **Customer Conversation Surface:** Unauthenticated-to-IdP end-customers accessing a single NDR recovery conversation via a scoped, short-lived, revocable **Customer Conversation Grant**.
2. **Operator Console Surface:** Authenticated tenant operators accessing multi-conversation queues, brand settings, and takeover/release controls via a **Backend-for-Frontend (BFF) Browser Session** backed by the accepted `OperatorPrincipal` OIDC/JWKS verifier.

### Core Security Invariants
- **Fail Closed:** Missing, expired, revoked, malformed, or cross-tenant credentials must fail closed (`401` / `403` / `404` as appropriate) with no partial data leakage.
- **No Client-Supplied Authority:** `tenant_id`, `conversation_id`, `operator_id`, and `permissions` are **never** trusted from client headers, query parameters, or request bodies. They are derived exclusively from verified server-side grants or BFF sessions.
- **Strict Surface Separation:** Customer grants cannot access `/api/v1/ops/**` routes; operator sessions cannot be used to impersonate customer grant endpoints without explicit separation.
- **No Credentials in URLs:** Grant tokens must never be persisted in server access logs, browser history, or `Referer` headers via long-lived query parameters.

---

## 2. System Architecture Diagram

```mermaid
flowchart LR
    subgraph Browser["Browser / Client Surfaces"]
        C_UI["Customer Web Surface"]
        O_UI["Operator Console (PIXEL)"]
    end

    subgraph Edge["BFF / API Gateway Boundary"]
        BFF["Operator BFF Auth & Session Layer (PROPOSED)"]
        API["FastAPI Application (FORGE)"]
    end

    subgraph Core["Security & Persistence (SENTINEL)"]
        OIDC["Accepted OIDC/JWKS Verifier (operator_auth.py)"]
        G_STORE["Customer Grant Store (PostgreSQL + RLS)"]
        S_STORE["Operator Session Store (PostgreSQL / Redis)"]
        RLS["PostgreSQL RLS (app.current_tenant_id)"]
    end

    C_UI -->|"Authorization: Bearer <grant> (or BFF-exchanged cookie)"| API
    API -->|"Verify SHA-256(grant) + scope + TTL"| G_STORE
    G_STORE -->|"Bind tenant_id + conversation_id"| RLS

    O_UI -->|"HttpOnly, Secure, SameSite=Lax Cookie + X-CSRF-Token"| BFF
    BFF -->|"Validate Session + CSRF"| S_STORE
    BFF -->|"Verify IdP Token (RS256/ES256)"| OIDC
    BFF -->|"Forward OperatorPrincipal"| API
    API -->|"Set transaction-local tenant_id"| RLS
```

---

## 3. Part A — Customer Grant Architecture (**PROPOSED**)

### 3.1 Grant Issuance & Authorization
- **Issuance Trigger (**PROPOSED**):** Grants are issued server-side only when an authorized backend workflow (e.g., outbound NDR notification dispatch) or an authenticated operator action explicitly initiates a customer recovery link for a specific `conversation_id`.
- **No Self-Service Enumeration:** There is no public endpoint to request or look up a grant by phone number, AWB, or `conversation_id` without a valid channel-verified challenge.

### 3.2 Tenant & Conversation Binding
- Every grant record is **immutably bound** at issuance to:
  - `tenant_id: UUID`
  - `conversation_id: UUID`
- Upon verification, the API dependency sets the PostgreSQL transaction-local RLS context (`app.current_tenant_id = grant.tenant_id`) before querying `Conversation` or `Message` rows.
- The caller **never** passes `tenant_id` or `conversation_id` as an authority selector on `/api/v1/customer/*` routes.

### 3.3 Scope & Permission Restrictions
- **Closed Customer Scope Vocabulary (**PROPOSED**):**
  - `customer:conversation:read` — Read the single bound conversation state and allowlisted messages.
  - `customer:message:send` — Submit a customer reply to the single bound conversation.
- **Explicit Denials:** Customer grants **must never** grant `operator:*`, `brand:*`, `audit:read`, `conversation:takeover`, `conversation:release`, or direct TMS action execution.

### 3.4 Grant Expiry, TTL & Rotation
- **Default TTL (**PROPOSED**):** Short-lived (e.g., `24 hours` for initial recovery link; configurable per-tenant within a hard platform ceiling of `72 hours`).
- **Idle / Absolute Expiry:** Grants carry an absolute `expires_at` timestamp. Expired grants fail closed with `401 Unauthorized`.

### 3.5 Revocation & Invalidation
- Grants must support immediate server-side revocation (`revoked_at` timestamp + `revocation_reason`) in the following cases:
  1. Conversation reaches a terminal state (`RESOLVED`, `CLOSED`, `CANCELLED`, `OPTED_OUT`).
  2. Operator manually revokes or supersedes the grant.
  3. Security incident / suspected token compromise.
- **One-Time Link Exchange (**PROPOSED**):** If a delivery link is sent via SMS/WhatsApp, the URL token should be exchanged on first load (`POST /api/v1/customer/session/exchange`) for a short-lived `HttpOnly` customer session cookie (or short-lived memory-only bearer token), immediately marking the delivery link token as `EXCHANGED` so it cannot be replayed from browser history or link previews.

### 3.6 Replay Protection, Token Entropy & Secure Storage
- **Entropy:** Raw grant tokens must be generated using a CSPRNG (`secrets.token_urlsafe(32)` — 256 bits of entropy).
- **Storage:** The database **never** stores the raw grant token. Only `SHA-256(raw_token)` (or HMAC-SHA256 with a server-side pepper) is persisted in `customer_grants.token_hash` with a unique index.
- **Constant-Time Comparison:** Lookup by hash + constant-time verification prevents timing side-channels.

### 3.7 Grant Lifecycle State Diagram

```mermaid
stateDiagram-v2
    [*] --> ISSUED: Server issues grant (tenant_id, conversation_id, TTL)
    ISSUED --> ACTIVE: First valid use / link exchange
    ISSUED --> REVOKED: Admin/System revocation before use
    ISSUED --> EXPIRED: now() > expires_at
    ACTIVE --> REVOKED: Terminal conversation state / Opt-out / Manual revoke
    ACTIVE --> EXPIRED: now() > expires_at
    REVOKED --> [*]
    EXPIRED --> [*]
```

---

## 4. Part B — Operator Browser Session Architecture (**PROPOSED**)

### 4.1 Backend-for-Frontend (BFF) Pattern
- **No Raw JWTs in Browser Storage:** The browser (`PIXEL` frontend) must **never** store OIDC access tokens or refresh tokens in `localStorage`, `sessionStorage`, or JS-readable cookies.
- **BFF Boundary:** The BFF terminates the OIDC/PKCE flow (or receives the IdP callback), verifies the token using the **accepted** `verify_operator_token` primitive (`backend/app/core/operator_auth.py`), creates a server-side session record, and issues an opaque session cookie to the browser.

### 4.2 Secure Cookie Design (**PROPOSED**)
| Attribute | Value | Rationale |
|---|---|---|
| Cookie Name | `__Host-relayx_op_session` | `__Host-` prefix enforces `Secure`, `Path=/`, and no `Domain` attribute (prevents subdomain cookie injection). |
| `HttpOnly` | `true` | Prevents XSS from reading the session identifier. |
| `Secure` | `true` | Transmitted over HTTPS only (except explicit local dev override). |
| `SameSite` | `Lax` (or `Strict` if no cross-site OIDC redirect) | Mitigates CSRF on state-changing requests while allowing top-level navigation. |
| `Path` | `/` | Required by `__Host-` prefix. |

### 4.3 CSRF Protection (**PROPOSED**)
- All state-changing operator requests (`POST`, `PUT`, `PATCH`, `DELETE`) must validate a CSRF token:
  - **Double-Submit / Synchronizer Token Pattern:** BFF issues a non-`HttpOnly` CSRF token (or returns it via `GET /api/v1/ops/auth/session`) bound to the server-side session ID.
  - The frontend (`PIXEL`) must send `X-CSRF-Token: <token>` on every mutating request.
  - Missing or mismatched `X-CSRF-Token` fails closed with `403 Forbidden`.

### 4.4 Session Lifecycle: Creation, Refresh, Rotation & Fixation Protection
- **Session Fixation Protection:** Upon login/callback, the BFF **always** generates a fresh 256-bit `session_id` and invalidates any pre-existing anonymous or stale session cookie.
- **Idle & Absolute Timeouts (**PROPOSED**):**
  - Idle timeout: `30 minutes` (sliding window).
  - Absolute max lifetime: `8 hours` (requires re-authentication).
- **Session Rotation:** On privilege elevation or periodic refresh, rotate `session_id` and update `expires_at` atomically.
- **Logout & Revocation:** `POST /api/v1/ops/auth/logout` deletes/revokes the server-side session record immediately and clears `__Host-relayx_op_session` (`Max-Age=0`).

### 4.5 Browser / API Trust Boundaries
- The BFF resolves `session_id` -> `OperatorPrincipal(tenant_id, subject, permissions, expires_at, issuer)`.
- Downstream FastAPI routes (`FORGE`) continue to consume `OperatorPrincipal` via dependency injection; they do not parse raw cookies directly.

---

## 5. Part C — Security Architecture & Threat Model (**PROPOSED**)

| Threat | Attack Vector | Mitigation / Control |
|---|---|---|
| **Token Theft (Customer Grant)** | Interception of SMS/WhatsApp link or browser history | Short TTL, one-time link exchange (`POST /exchange`), `Referrer-Policy: no-referrer`, never log raw tokens. |
| **Replay Attacks** | Reusing a captured link or mutating request | One-time link exchange invalidates URL token; mutating endpoints require `Idempotency-Key` scoped to `(tenant_id, conversation_id)`. |
| **Cross-Tenant Access** | Caller supplies another tenant's `conversation_id` or `tenant_id` | Server-side derivation only; PostgreSQL RLS (`app.current_tenant_id`) enforced on every query; tenant-safe `404`. |
| **Session Hijacking (Operator)** | Stealing operator session cookie | `__Host-` prefix, `HttpOnly`, `Secure`, `SameSite=Lax`, short idle timeout, server-side revocation. |
| **CSRF** | Malicious third-party site triggers `POST /takeover` | `SameSite=Lax` + mandatory `X-CSRF-Token` synchronizer check on all non-GET/HEAD/OPTIONS routes. |
| **XSS Implications** | Injected script attempts to exfiltrate tokens | No tokens in `localStorage`/`sessionStorage`; `HttpOnly` cookies; strict CSP; customer text treated as untrusted plain text. |
| **Grant Enumeration** | Brute-forcing grant IDs or conversation UUIDs | 256-bit CSPRNG tokens (`secrets.token_urlsafe(32)`), rate limiting, uniform `401`/`404` responses. |
| **Privilege Escalation** | Customer grant used on `/api/v1/ops/*` | Distinct principal types (`CustomerGrantPrincipal` vs `OperatorPrincipal`); closed permission allowlists; fail closed. |
| **Expired / Revoked Grants** | Using a grant after `RESOLVED` or `OPTED_OUT` | Server-side DB check on `revoked_at IS NULL AND expires_at > now()` on every request. |
| **Concurrent Session Invalidation** | Compromised operator account remains active | Server-side session store supports `revoke_all_for_subject(tenant_id, subject)`. |

---

## 6. Part D — API & Database Boundaries (Ownership Mapping)

### 6.1 Ownership Matrix
| Domain | Owner | Responsibilities |
|---|---|---|
| **Routes & Authorization** | **FORGE** | `/api/v1/customer/*` and `/api/v1/ops/*` route handlers, consuming `CustomerGrantPrincipal` / `OperatorPrincipal` dependencies. |
| **Database, Session & Platform Security** | **SENTINEL** | `customer_grants` & `operator_sessions` migrations/RLS, token hashing, BFF session store, CSRF middleware, rate limiting, `backend/tests/platform/**`. |
| **Browser Integration & UX** | **PIXEL** | Cookie-based `fetch(..., { credentials: 'include' })`, `X-CSRF-Token` header attachment, login/logout UX, expired-grant error states. |

### 6.2 Proposed API Contract Additions (**PROPOSED**)
1. `POST /api/v1/customer/session/exchange` — Exchanges a one-time delivery link token for a scoped customer session/grant.
2. `GET /api/v1/customer/conversation` — Reads the single bound conversation (already proposed in `backend-api-v1-proposal.md`).
3. `POST /api/v1/customer/messages` — Sends a customer message to the bound conversation (requires `Idempotency-Key`).
4. `GET /api/v1/ops/auth/session` — Returns current operator session metadata + CSRF token (no raw JWTs).
5. `POST /api/v1/ops/auth/logout` — Revokes current operator session and clears cookie.

---

## 7. Security Acceptance Checklist (**PROPOSED**)

- [ ] Raw customer grant tokens and operator session IDs are generated with >= 256 bits of CSPRNG entropy.
- [ ] Database stores only `SHA-256` / HMAC hashes of grant tokens, never plaintext.
- [ ] PostgreSQL RLS (`app.current_tenant_id`) is active and tested for both customer grants and operator sessions.
- [ ] `__Host-relayx_op_session` cookie sets `HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/`.
- [ ] All mutating operator endpoints reject missing/invalid `X-CSRF-Token` with `403`.
- [ ] Customer grants fail closed (`401`/`403`) on any `/api/v1/ops/*` route.
- [ ] Expired and revoked grants fail closed immediately on every request.
- [ ] Logs and audit events redact all tokens, cookies, and raw customer PII.

---

## 8. Adversarial Test Matrix (**PROPOSED**)

| Test ID | Scenario | Expected Result |
|---|---|---|
| `ADV-01` | Customer grant from Tenant A used to access Tenant B conversation | `401` / `404` (RLS blocks; zero data leaked) |
| `ADV-02` | Customer grant used on `GET /api/v1/ops/conversations` | `401` / `403` (Principal type mismatch) |
| `ADV-03` | Expired customer grant (`expires_at < now()`) | `401 Unauthorized` |
| `ADV-04` | Revoked customer grant (`revoked_at IS NOT NULL`) | `401 Unauthorized` |
| `ADV-05` | Replay of one-time delivery link token after exchange | `401 Unauthorized` |
| `ADV-06` | Operator `POST` without `X-CSRF-Token` header | `403 Forbidden` |
| `ADV-07` | Operator session cookie used after `POST /ops/auth/logout` | `401 Unauthorized` |
| `ADV-08` | Client-supplied `X-Tenant-Id` header attempting to override grant/session | Ignored; server-derived `tenant_id` enforced |

---

## 9. Explicit List of Unresolved Owner Decisions

1. **Customer Grant Delivery & Exchange:** Approve one-time link exchange (`POST /api/v1/customer/session/exchange`) vs. direct short-lived bearer token.
2. **Customer Grant TTL:** Approve default `24h` TTL and `72h` maximum ceiling.
3. **Operator IdP & OIDC Flow:** Select the production OIDC provider and approve BFF Authorization Code + PKCE flow.
4. **Operator Session Store:** Approve PostgreSQL-backed session table vs. Redis for `operator_sessions`.
5. **Operator Session Timeouts:** Approve `30m` idle / `8h` absolute session lifetime.
