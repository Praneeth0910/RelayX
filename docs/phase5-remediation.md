# Phase 5 remediation after PR #97

This follow-up addresses the remaining persistence defect identified after PR #97. It is based on the latest main, including the later PR #98 reconciliation, import-order fixes, EOF cleanup, session-bound API shape and STOP UI corrections.

## Included corrections

- Adds migration `0006_customer_grant_scope` to make customer grant/session RLS use the canonical `relayx.tenant_id` setting used by the existing database session layer.
- Adds a composite foreign key so a customer session can only reference a grant for the same tenant and conversation.
- Adds PostgreSQL integration coverage for tenant isolation, fail-closed behavior without tenant context, and cross-tenant grant rejection.
- Adds a session-read client method for CSRF token acquisition. The token stays in caller memory; message submission continues to require the existing owner-approved `Idempotency-Key` and `X-CSRF-Token` headers.

## Validation required before merge

Run Phase 0 offline/whitespace validation, Phase 1 fresh PostgreSQL migration and integration tests, Phase 2 TMS contract checks, and Frontend validation on the exact PR head. Keep this PR unmerged until all are green and the migration receives review.

## Explicit limitations

This PR does not enable a production customer-chat route. The existing `CustomerChatStore` remains test-only. Durable Message + Outbox processing, safe one-time-grant bootstrap lookup, browser-session idle/absolute expiry, permanent customer-wide STOP and STOP-vs-send linearization remain incomplete. No TMS retry behavior is introduced or enabled; sandbox dedup and lost-response proofs remain separate hard gates.
