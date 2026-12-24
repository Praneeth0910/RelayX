# ADR-008 — Tenant Secret Custody, AWB Encryption, and Shipment Bootstrap

- **Status:** PROPOSED — SECRET-MANAGER AND DEPLOYMENT DECISIONS REQUIRED
- **Date:** 2026-12-24
- **Related:** ADR-005, ADR-006, ADR-007, `docs/database-schema.md`, `docs/tms-integration-spec.md`

## Context

PR #19/#20 added a tenant-scoped AWB-HMAC resolver and durable NDR ingestion callback. PR #21 added a one-invocation composition function joining the read-only TMS page reader, trusted tenant context and the persistence callback. The code intentionally accepts injected secret/key resolvers rather than reading key bytes from environment variables.

The current data model and boundaries are:

- `Tenant.tms_secret_ref` is an opaque reference intended for the outbound TMS API credential.
- `TenantNdrKeyResolver` returns an AWB lookup HMAC key and a versioned NDR fingerprint keyring.
- `Shipment.awb_ciphertext` is the storage location for encrypted AWB bytes; `Shipment.awb_lookup_hmac` is the tenant-scoped lookup token.
- The database does not store an AWB-HMAC key version, and the repository does not yet contain a concrete secret-manager/KMS adapter, AWB encrypt/decrypt implementation, or shipment bootstrap job.
- The integration callback resolves only shipments already provisioned with the matching tenant AWB HMAC. An unmatched AWB returns `UNMATCHED`; raw provider payload is not retained.

These are deliberate implementation boundaries, not an implicit choice of cloud or secret provider.

## Decision principles

1. **Separate secrets by purpose.** The outbound TMS API token, AWB encryption key/dek, AWB lookup HMAC key, and NDR fingerprint HMAC keyring are distinct materials. Do not reuse one key across encryption, lookup and event identity.
2. **Store references, not secret values.** Database rows may hold opaque secret references and non-secret key-version metadata only. Key bytes are resolved just in time into `SecretStr`-style values and are never rendered in logs, traces, exception messages or repr output.
3. **No global fallback.** Do not add a plaintext `.env`, process-wide API key, default tenant secret or development fallback to production code. A missing, revoked, disabled or expired secret must fail closed before any TMS request.
4. **Keep outbound and inbound trust separate.** `Tenant.tms_secret_ref` is for outbound TMS API authentication only. It is not a webhook signing secret or webhook endpoint binding.
5. **Make cryptographic metadata explicit.** Resolvers return purpose, opaque key/version identifier, status and rotation metadata in addition to secret bytes. The application must not infer a key purpose from a secret name or silently reuse a key version.
6. **Test with injected ephemeral keys.** Unit and PostgreSQL tests may use fixed test-only `SecretStr` values. No real key, API token, encrypted customer data or provider payload is committed.

## Secret classes and ownership

| Purpose | Used by | Storage/reference | Rotation constraint |
|---|---|---|---|
| TMS API credential | `TmsClient` outbound GETs and later approved writes | `Tenant.tms_secret_ref` → external secret manager | Versioned; replacement must be validated without logging the value |
| AWB encryption DEK | Shipment AWB protect/unprotect service | Tenant-scoped KMS/envelope-encryption reference | Old key must remain decrypt-capable until all ciphertext is rewrapped |
| AWB lookup HMAC key | `build_awb_lookup_hmac` and shipment lookup | Separate opaque tenant key reference | Current schema has no key-version column; rotation requires a reviewed reindex/schema plan |
| NDR fingerprint HMAC keyring | `build_ndr_fingerprints` and candidate identity | Versioned keyring reference | Existing implementation supports active versions for dual comparison; primary version is used for new events |
| Webhook signing key | Future webhook authenticator only | Separate provider endpoint/key binding | Not interchangeable with any of the above; webhook remains disabled |

## Proposed resolver contracts

The current `TenantNdrKeyResolver` is the accepted interface for the AWB lookup HMAC key and NDR fingerprint keyring. A separate TMS credential resolver should provide the outbound API token to the caller that constructs `TmsClient`; that client must not resolve `Tenant.tms_secret_ref` itself.

Each concrete resolver should return:

- purpose-bound `SecretStr` material;
- opaque provider key ID and version;
- active/revoked/disabled status;
- non-secret creation/rotation metadata;
- an explicit error when a reference is absent, malformed, disabled or outside its validity window.

Do not implement a resolver until the deployment owner selects the actual secret manager and grants the appropriate workload identity. The selected integration should use least-privilege IAM, audit reads, versioned secret references, documented recovery/rotation and separation between runtime and administration identities.

## AWB encryption and shipment bootstrap

### AWB protection

Shipment provisioning must never store plaintext AWBs. The future `AwbProtector` boundary should accept tenant identity and the plaintext AWB in memory, produce authenticated ciphertext, and expose decryption only to a narrow service that needs to compute lookup HMAC or call the TMS adapter.

Proposed cryptographic properties for review:

- Use an authenticated-encryption construction (for example, AES-256-GCM) with a fresh nonce for each encryption.
- Bind ciphertext to the tenant and record purpose using authenticated additional data so ciphertext cannot be transplanted between tenants or fields.
- Persist a self-describing format/version and opaque key reference/version needed for decryption; never persist raw DEK bytes.
- Use a KMS-backed envelope-encryption model: data keys are tenant-scoped and protected by a separately managed KMS key.
- Reject malformed version headers, invalid authentication tags, wrong-tenant AAD and missing/revoked key versions without echoing ciphertext or plaintext in errors.

These are proposed acceptance properties, not an approved concrete implementation. They require security review before production data is loaded.

### Shipment bootstrap sequence

1. Resolve the trusted tenant and its configured brand mapping. Do not auto-create a Brand from an untrusted provider string or invent `allowed_actions`, brand tone or language policy.
2. Obtain the TMS credential through the selected secret manager and query the read-only shipment snapshot through `TmsClient`.
3. Keep AWB plaintext in process memory only. Normalize it according to a provider-confirmed rule, encrypt it through the tenant AWB protector, and compute the tenant-scoped lookup HMAC with the stable AWB lookup key.
4. In a tenant-RLS transaction, create or reconcile the `Shipment` using `awb_ciphertext`, `awb_lookup_hmac`, approved brand ID and allow-listed shipment snapshot fields only.
5. On unique-key conflict, re-read the existing shipment under the same tenant and compare safe state. Never replace an existing ciphertext/HMAC or overwrite customer/address data without an explicit reconciliation contract.
6. Commit an aggregate-only import result. Logs may include tenant-safe opaque correlation IDs and counts, never AWB, name, phone, address or raw provider response.
7. Only after bootstrap is complete may the NDR poll callback resolve that shipment and record the event.

Do not add a raw-payload quarantine as a shortcut. Unmatched shipments remain `UNMATCHED` until an encrypted, access-controlled, TTL-bound quarantine/replay mechanism has a separate ADR.

## AWB lookup-key rotation

The current Shipment schema stores one `awb_lookup_hmac` and no key version. The current resolver must therefore keep the lookup key stable for all existing Shipment rows. A simple secret rotation would make existing shipments unresolvable.

Before rotating this key, choose and test one of these migration strategies:

- Add a key-version field and perform a controlled reindex by decrypting each AWB with the old DEK, computing the new HMAC, and updating the shipment under tenant RLS; or
- Add a separate tenant-scoped lookup-token table that supports multiple active key versions during a migration window, then remove old tokens after full verification.

The migration must support rollback, count/coverage verification, tenant isolation, no plaintext AWB logs, and an auditable confirmation that every active shipment has a lookup token under the new key. This ADR does not select the schema strategy.

Fingerprint HMAC rotation is different: the NDR event schema already records `fingerprint_key_version`, and the identity helper can compare configured active versions. Keep old fingerprint keys available until all relevant historical events are covered by the dual-read window.

## Deployment decision required

Before implementing a concrete resolver or enabling shipment bootstrap, the owner must choose:

1. Deployment environment and workload identity: AWS, GCP, Azure, Vault or another approved secret manager.
2. KMS/envelope-encryption provider and who owns key creation, access policies, rotation, recovery and incident revocation.
3. Secret reference naming/version convention for TMS API token, AWB DEK, AWB lookup HMAC and NDR fingerprint keyring.
4. Whether tenant AWB data keys are per tenant or wrapped by a tenant-specific KMS context, and the required audit/retention policy.
5. Shipment bootstrap input/source and whether the sandbox requires a one-time seed import or a read-only snapshot-driven reconciler.

Until these decisions are explicit, the current resolver protocols remain injection boundaries and the production poller remains disabled.

## Acceptance tests before activation

- Wrong-tenant key resolution and ciphertext use fail closed.
- Missing, revoked, expired and disabled secrets produce no TMS request.
- Secret/key repr, exception and structured logs never include key bytes or provider tokens.
- AWB encryption has unique nonces, tenant-bound AAD, successful round-trip, tamper rejection and wrong-tenant rejection.
- Shipment bootstrap is idempotent and tenant-scoped; duplicate AWBs do not create duplicate Shipment rows.
- AWB HMAC rotation covers every active Shipment and has a tested rollback path.
- Fingerprint key rotation accepts old observations as duplicates and writes new events under the primary version.
- PII canary tests confirm plaintext AWB, phone, name, address and raw provider JSON never appear in logs, traces, exceptions, event rows or outbox rows.
- Live TMS credentials, real customer data and production activation are used only after separate explicit owner authorization.

## Current status

PR #19/#20/#21 have implemented the AWB HMAC lookup, versioned event fingerprinting, tenant-scoped callback and one-invocation poll composition. They intentionally stop before concrete key resolution, AWB encryption, shipment bootstrap, scheduler, distributed throttle and production activation. This ADR records the missing security and deployment decisions; it does not silently choose a provider.