
# SENTINEL P7 — Deployment and Observability Boundary Design

**Status:** DESIGN PROPOSAL ONLY — not implementation authorization  
**Owner:** SENTINEL (platform/deployment/secret boundary/observability)  
**Related work:** FORGE P7 worker runtime contract, [Issue #27 comment #8045105069](https://github.com/Praneeth0910/RelayX/issues/27#issuecomment-8045105069)  
**Design base:** `main` at `2146d0711aea6832bef9630c25623799692b8974`  
**Scope:** deployment, credential isolation, scheduling boundary, operational telemetry and failure response. No code, schema, Compose, scheduler or live-provider changes are included.

## 1. Executive decision

RelayX should not be deployed as one broad worker process with access to every dependency and credential. The target runtime separates three execution lanes:

1. **Recovery:** database-only lease recovery and old unknown-outcome escalation.
2. **NDR poller:** read-only TMS access plus tenant-scoped database ingestion.
3. **Dispatcher:** separately gated TMS write access, one durable action per iteration, disabled by default.

The API remains a separate service. The migration job remains a separate one-shot service with migration-only database credentials. Scheduling and secret resolution are external platform responsibilities, not application-request responsibilities.

This proposal intentionally does not select a cloud provider, scheduler, secret manager, tenant registry implementation or production cadence. Those choices require explicit owner decisions. The FORGE proposal's 15-second recovery, 30-second unknown-outcome, 60-minute NDR sweep and 5-second dispatch intervals are candidate values only; none is approved by this document.

**Current disposition:** no worker service, scheduler, recurring poll, live write process or production credential is authorized by this design.

## 2. Verified current baseline

The following reflects the repository at the design base SHA:

| Area | Current verified state | Consequence |
|---|---|---|
| Compose | `db`, `migrate`, `api` only | No worker, scheduler, Redis, metrics collector or dashboard service is deployed by Compose. |
| Database identity | Migration service receives the privileged migration URL; API uses `relayx_app` | Preserve this separation. Never pass migration credentials to runtime workers. |
| Worker functions | One-shot functions exist under `backend/app/workers/**` | These functions are not daemons and do not create their own schedules. |
| NDR poll | A full page-one sweep uses a read-client protocol and tenant ingestion callback; pagination/callback failures propagate | A completed sweep must not be inferred from partial pages. The next full sweep is expected to redeliver overlapping records and relies on ingestion idempotency. |
| Outbox dispatcher | `dispatch_next_action` claims and commits before executor entry, invokes the executor once and records the outcome separately | A scheduler tick is not permission to retry or resend an ambiguous write. |
| API health | `/health/live` checks process liveness; `/health/ready` checks PostgreSQL with `SELECT 1` | These endpoints do not report worker health or scheduler freshness. |
| API logging | JSON formatter emits request correlation and selected HTTP fields; common secret patterns are redacted | There is no worker run ID, heartbeat or operational metrics pipeline defined by the current formatter. |
| Configuration | TMS writes default disabled and dry-run defaults true; optional operator OIDC configuration is separate | Preserve these gates. The presence of a scheduler must never turn writes on. |
| Infrastructure folders | `infra/deployment/` and `infra/monitoring/` are placeholders | No deployment manifests or monitoring collector configuration are currently present. |

The existing `docs/deployment-and-observability.md` is a conceptual target diagram, not an inventory of running services. It depicts Redis and workers, but the current Compose file does not deploy either. Any later implementation must reconcile that distinction instead of treating the conceptual diagram as deployed infrastructure.

## 3. Target deployment topology

```mermaid
flowchart TB
    subgraph control["Control plane — owner-approved configuration"]
        REG["Trusted tenant/job registry"]
        SCHED["External scheduler / job launcher"]
        VAULT["Secret manager / workload identity"]
    end

    subgraph relayx["RelayX runtime boundary"]
        API["API service"]
        REC["Recovery job — DB only"]
        POLL["NDR poller — read-only TMS"]
        DISP["Dispatcher — separately gated TMS writer"]
        DB[("PostgreSQL — RLS / durable state")]
        OBS["External logs, metrics, alerts"]
    end

    REG --> SCHED
    SCHED --> REC
    SCHED --> POLL
    SCHED --> DISP
    VAULT --> API
    VAULT --> POLL
    VAULT --> DISP
    API --> DB
    REC --> DB
    POLL --> DB
    DISP --> DB
    POLL -->|"GET only"| TMS["TMS read API"]
    DISP -->|"write only after separate approval"| TMSW["TMS write API"]
    API --> OBS
    REC --> OBS
    POLL --> OBS
    DISP --> OBS
```

### Service identity boundaries

| Runtime | Database access | External credentials | Must not receive |
|---|---|---|---|
| API | Runtime application role; transaction-local tenant RLS context | API's configured auth/identity credentials only | Migration/admin database URL; TMS writer credential unless an endpoint-specific API dependency is explicitly approved |
| Migration job | Migration/admin URL for one-shot schema upgrade | None | Long-lived scheduler identity or TMS credentials |
| Recovery | Tenant-scoped database work only | None | TMS read/write, LLM, customer-channel or payment credentials |
| NDR poller | Tenant-scoped ingestion writes and required reads | Read-only TMS credential for an explicitly enabled tenant | TMS write, payment-link sink, operator HMAC secret unless independently required |
| Dispatcher | Tenant-scoped durable claim/permit/result operations | Separate TMS writer credential only after explicit activation | Broad poller registry access, unrelated tenant credentials, payment sink unless the specific action is approved and protected |

The initial deployment may reuse one immutable backend image with different explicit commands, but each lane must run as a separate process/container with a lane-specific environment allowlist and workload identity. Reusing an image must not mean reusing one credential superset.

## 4. Trusted tenant binding and scheduling

### 4.1 Tenant authority

Every scheduled unit of work must receive a tenant binding from an owner-approved control-plane registry or queue. It must not derive tenant identity from:

- Customer request parameters, browser claims not verified by the API, or user-supplied headers.
- TMS/NDR payloads, webhook contents or provider pagination results.
- A broad query that enumerates all tenant records in the database.
- Environment variables shared by every tenant in a long-lived worker.

The registry is not present in the current deployment. Before any recurring job is implemented, the owner must select its source of truth and approve the onboarding/offboarding process, enabled task set, secret references and audit trail. An absent, disabled or ambiguous tenant binding must fail closed.

Each job creates a fresh SQLAlchemy Session, begins a transaction and binds `tenant_id` through the existing tenant-context/RLS mechanism. A Session must never be reused across tenants. A pooled connection must not be trusted to retain tenant context between transactions.

### 4.2 Scheduling contract

The scheduler should launch bounded one-shot invocations rather than expose a broad, always-running application process with all lane capabilities. It must provide:

- A unique run ID, task/lane name, tenant binding reference and scheduled/actual start time.
- A task-specific concurrency key, preferably `(tenant, task)`, so a long NDR sweep cannot overlap another sweep for the same tenant.
- A maximum runtime and explicit timeout policy for each task.
- Retry policy by execution class, not a global retry-all setting.
- A cancellation/termination signal and a record of the final run outcome.
- A scheduler identity that cannot change application data or grant a tenant access to another tenant.

The existing dispatch lease, fencing and one-shot permit remain the authority for action execution. Scheduler concurrency controls are an additional guard, not a replacement for database invariants. Polling requires a separate per-tenant non-overlap guarantee because the provider does not expose a stable snapshot cursor. Recovery can be rerun after a failed short transaction. An incomplete poll must be marked failed/incomplete; it must not advance a durable success marker or be reported as a successful full sweep.

No specific scheduler technology is selected. A later platform ADR should compare managed scheduled jobs, a queue-backed scheduler and a long-running scheduler process against operational support, concurrency guarantees, identity isolation, auditability and deployment cost.

### 4.3 Candidate cadence — not approved

FORGE has proposed an initial pilot cadence in its P7 design note. Treat these values as input for owner review, not defaults to commit to code:

| Lane/task | Candidate proposal | Existing function bound / behavior | Approval still required |
|---|---:|---|---|
| Lease recovery | 15 seconds | Batch size 50; current dispatch lease TTL 30 seconds | Scheduler cost, overlap policy and owner acceptance |
| Unknown-outcome escalation | 30 seconds | Existing minimum age 2 minutes; use a bounded batch no larger than the function's supported maximum | Escalation service level and operator capacity |
| NDR full sweep | 60 minutes | `per_page=50`, `max_pages=1000`; restart at page 1 | Tenant allowlist, provider rate budget, measured page counts and sandbox approval |
| Outbox dispatch | 5 seconds | One `dispatch_next_action` invocation per iteration; no internal resend loop | Separate writer deployment, credentials, tenant policy and explicit live-write approval |

The current TMS read client is configured with a 24 requests/minute default and a hard maximum of 30. At the default rate, a 1000-page sweep could require about 42 minutes before database work. The 60-minute proposal is therefore only a starting hypothesis; real cadence must use measured sweep duration and the provider-approved budget. A page ceiling, cycle, malformed response, callback failure or database error must fail the sweep rather than silently truncate it.

## 5. Secret and network boundaries

### 5.1 Secret delivery

Production secrets should be injected through the selected platform's workload identity and secret manager, not copied into source control, image layers, workflow files, labels or a shared `.env` file. Local `.env` remains a developer-only facility.

Minimum separation:

- `POSTGRES_PASSWORD` and migration database URL: bootstrap/migration identity only.
- Runtime database URL: API or worker runtime role only; no superuser or `BYPASSRLS`.
- `AUTH_JWT_SECRET`, OIDC issuer/JWKS configuration and `OPERATOR_IDEMPOTENCY_HMAC_SECRET`: API only, subject to their separate contracts.
- TMS read credential: poller only.
- TMS write credential: dispatcher only and absent by default.
- Payment-link sink credentials: absent from the general API/worker environments unless a separate prepaid sink is approved and wired.
- LLM/customer-channel credentials: not required by recovery, poller or dispatcher lanes unless a separately reviewed task has a precise need.

Secret references should be versioned and access logged by the secret manager. Rotation must be designed around the P0 idempotency HMAC constraint: its current single active HMAC key cannot be rotated while unexpired reservations remain. Follow the documented drain/wait/purge/verify procedure; do not roll the HMAC secret as an ordinary periodic secret rotation.

### 5.2 Egress policy

| Lane | Allowed egress | Denied egress |
|---|---|---|
| Recovery | PostgreSQL and approved telemetry sink | All TMS, LLM, customer messaging, browser and payment endpoints |
| NDR poller | PostgreSQL, approved read-only TMS host, telemetry sink and secret manager | TMS write endpoints, LLM, messaging and payment endpoints |
| Dispatcher | PostgreSQL, specific approved TMS write host and telemetry sink | Arbitrary internet, LLM and customer messaging unless a separate route is reviewed |
| API | PostgreSQL and explicitly configured API dependencies | Direct unreviewed provider access paths |

Network policy is defense in depth; application write gates, permissions, tenant policy, action allowlists and dispatch permits remain mandatory. A DNS allowlist or a workload label alone is not authorization to write.

## 6. Observability contract

### 6.1 Per-run event envelope

Every worker invocation should emit structured lifecycle events with a generated `run_id` and a small, stable field set:

- `timestamp`, `level`, `service`, `lane`, `task`, `run_id`, `worker_instance_id`.
- `tenant_id` only as an opaque internal identifier in access-restricted logs where operationally necessary; never as an externally visible metric label.
- `outcome`, `reason_code`, `duration_ms`, `batch_size`, and safe aggregate counters.
- `request_id`/correlation ID where a run was initiated from a request; otherwise do not invent a customer request identity.

Use a strict event schema. Do not serialize arbitrary objects, exception bodies or provider responses into the event. Preserve the current redaction behavior and extend it only through tests proving that credentials remain masked.

**Never log:** raw AWB, phone number, exact address, customer name, customer text, raw webhook/NDR/TMS bodies, authorization headers, JWTs, API keys, HMAC secrets, payment links, decrypted payloads or ciphertext. Use safe error classes and bounded reason codes rather than provider-supplied free text.

### 6.2 Aggregate metrics

Use low-cardinality labels only: `lane`, `task`, `outcome`, `endpoint_class` and bounded `error_class`. Do not label metrics with tenant, shipment, conversation, action, request, run or customer IDs.

| Metric family | Purpose |
|---|---|
| Run count by lane/task/outcome | Detect repeated failures and unexpected stops |
| Run duration and last-success age | Detect stuck or slow invocations |
| Pages scanned and records disposition counts | Detect poll volume changes, duplicate/conflict/unmatched patterns and partial work |
| Recovery count and oldest expired lease age | Detect lease recovery backlog |
| Queue depth and oldest outbox age | Detect action backlog |
| `UNKNOWN_OUTCOME` count/age and `HUMAN_REVIEW` count/age | Detect unresolved external ambiguity and operator workload |
| TMS requests, latency, 429/5xx and timeout counts | Detect provider degradation and rate saturation |
| Graceful shutdown and forced termination counts | Detect deploy/host instability |

Do not add a heartbeat table or metrics schema in this design increment. External scheduler heartbeats and metrics are the first option. If durable database heartbeats later prove necessary, that is a separate SENTINEL schema/security change with RLS, retention, least-privilege and migration review.

### 6.3 Health and readiness

Keep liveness and readiness separate:

- **Liveness:** process/supervisor is alive and can make progress. It must not fail merely because TMS is temporarily unavailable.
- **Readiness:** lane-specific local dependencies and configuration are valid. Recovery needs database readiness; poller additionally needs its authorized read-only credential and trusted tenant binding; dispatcher additionally needs its separate writer authorization and all current write gates.
- **Scheduler freshness:** monitored externally from heartbeat/run events. An HTTP health endpoint in the API does not prove that scheduled jobs are firing.
- **Partial work:** a poll that processed some records but failed before the end is not a successful sweep. Report it as incomplete with safe counters and error class.

No worker health endpoint exists today; do not point an orchestrator at the API's `/health/ready` endpoint as a substitute for lane-specific worker health.

### 6.4 Alerts and response

Alert thresholds must be selected after the owner approves cadence and service objectives. Initial conditions to alert on:

- Two expected heartbeats or scheduled invocations missed for an enabled task.
- Repeated poll failure, pagination ceiling/cycle, or an incomplete sweep.
- Lease recovery backlog or oldest outbox age beyond its approved service objective.
- Growth in old `UNKNOWN_OUTCOME` or `HUMAN_REVIEW` records.
- TMS 429/5xx/timeout saturation or read/write rate budget exhaustion.
- Worker crash loops, forced termination or failure to shut down cleanly.
- Any recovery process attempting non-database egress or any poller attempting write-adapter access.
- Any dispatcher activity while its explicit writer activation is disabled.

Alerts should route to an owner-designated operational channel only after one is selected. No paging destination or service-level objective is assumed here.

## 7. Failure, shutdown and recovery

| Scenario | Required behavior |
|---|---|
| Recovery transaction fails | Roll back the short transaction; rerun the DB-only function at a later authorized tick. Do not call a provider. |
| Poller fails on a page/callback/DB write | Mark the run failed/incomplete. Close its session and client. A later full sweep begins at page 1 and relies on ingestion idempotency; do not claim a stable snapshot. |
| Poller overlap requested | Scheduler concurrency key skips/coalesces the tick for the same tenant/task. Never run two full sweeps concurrently for the same tenant without a separately tested design. |
| Dispatcher claim blocked | Record a safe no-claim outcome and exit; do not bypass lease/permit/conflict checks. |
| Dispatcher returns definite rejection | Persist the typed rejection; do not retry automatically. |
| Dispatcher times out or has an ambiguous transport outcome | Preserve `UNKNOWN_OUTCOME`/reconciliation semantics. Never resend because a timer elapsed or a lease expired. |
| SIGTERM before new work | Stop accepting new ticks/claims, finish or roll back the current bounded database transaction, close sessions and exit. |
| SIGTERM during provider request | Allow the bounded request timeout if possible and persist the observed result. If killed after provider entry but before recording, leave an ambiguous outcome for recovery/human review; never fabricate success or automatically retry. |
| Secret resolver/tenant registry unavailable | Fail the invocation closed before accessing tenant data or contacting a provider. |
| Telemetry sink unavailable | Do not emit PII to an alternate channel. Apply bounded local buffering if approved; fail closed for unsafe dispatch if auditability cannot be maintained under the future owner-approved policy. |

A failed scheduler tick is not evidence that an external request did not happen. A lost heartbeat is not proof that a process stopped before provider entry.

## 8. Staged enablement gates

| Stage | Permitted scope | Required acceptance before proceeding |
|---|---|---|
| 0 — design | This design, threat model, operational decisions | Owner and orchestrator review; resolve open decisions below |
| 1 — DB-only recovery pilot | Explicit tenant-bound one-shot recovery and unknown-outcome escalation only | Trusted tenant binding; workload identity; RLS/session tests; bounded scheduling; external heartbeat/metrics; staging fault/shutdown tests; separate owner implementation authorization |
| 2 — read-only NDR poll pilot | One explicitly allowlisted staging tenant, read-only credential, full-sweep GET and idempotent ingestion | Provider sandbox permission; measured rate budget; non-overlap; secret isolation; PII-safe telemetry; full failure/restart tests; owner authorization |
| 3 — TMS write dispatcher | A separate writer workload with write credential | Distinct owner go/no-go, explicit tenant/brand/action allowlists, global write switch, dry-run disabled only by approval, idempotency/reconciliation evidence, one-shot permit tests, incident/rollback drill |
| 4 — broader rollout | More tenants or production-like use | Observed pilot evidence, capacity/rate review, owner sign-off, security review and a separate rollout decision |

Passing a code review, adding a scheduled job or deploying a process never changes the default write flags. Stages 1, 2 and 3 are independent approvals; authorization for recovery does not authorize polling, and authorization for polling does not authorize writes.

## 9. Owner decisions required

1. **Tenant registry:** which owner-controlled registry/queue is authoritative, who can enable/disable a tenant, and how task-specific consent/approval is audited?
2. **Scheduler platform:** which deployment platform and scheduler should launch bounded invocations, and what concurrency/timeout guarantees does it provide?
3. **First pilot lane:** is the first pilot limited to DB-only recovery, or should it include read-only NDR polling after separate provider approval?
4. **Cadence and SLOs:** confirm or amend FORGE's proposed intervals, acceptable poll age, backlog objectives and alert thresholds.
5. **Secret manager/workload identity:** which provider should store migration, DB, API, operator and TMS credentials, and how are read-only vs write credentials separated?
6. **Database roles:** should recovery, poller and dispatcher use separately scoped database roles in addition to tenant RLS? Any role/migration change requires separate SENTINEL implementation review.
7. **Telemetry:** approved log/metrics/traces sink, retention, access policy, incident destination and whether aggregate-only metrics are sufficient for the first pilot.
8. **Dispatcher authorization:** who approves writer activation, per-tenant allowlists, rollback, and the evidence required before any live TMS write?
9. **Prepaid sink:** whether/where a protected payment-link sink will exist before any prepaid-capable worker is deployed.

## 10. SENTINEL / FORGE responsibility boundary

- **FORGE:** worker function semantics, one-shot entry points, task-specific transaction behavior, graceful shutdown hooks inside worker code, worker-level tests and application metric/event emission.
- **SENTINEL:** deployment manifests/Compose/infra, workload identity and secret injection boundary, network egress policy, environment/role separation, external scheduling integration and platform-level health/metrics/alerts.
- **Owner:** tenant registry, provider credentials, scheduler/platform choice, cadence, pilot tenant approvals, live-write authorization and repository ruleset enforcement.
- **PIXEL:** no worker or credential responsibility; browser/customer session work remains separately gated.

No team should silently expand into another team's paths. Any future migration, new worker command, Compose service, scheduler integration, monitoring stack or secret-manager adapter must have a separate explicit implementation assignment and a single consolidated PR.

## 11. Explicit non-goals and current blockers

This document does **not**:
- Add worker commands, loops, cron entries, scheduled jobs, queue consumers or Compose services.
- Add Redis, a broker, a heartbeat table, new DB roles, migrations or a tenant registry.
- Add or configure secret-manager credentials, TMS credentials, payment sinks or LLM credentials.
- Turn on `TMS_WRITES_ENABLED`, disable `TMS_DRY_RUN`, run a poll or call a provider.
- Claim Phase 7 or Phase 8 complete.

Live repository metadata at the design base reported `main.protected=false` and no rulesets. The owner must first require the merged stable status `RelayX / required-pr-gate` on `main`. This design is documentation-only and does not alter that owner-admin requirement.

**Acceptance for this design:** owner/orchestrator review of this boundary, resolution or explicit deferral of the owner decisions in `9, and a separate implementation authorization before any platform/runtime/database change.
