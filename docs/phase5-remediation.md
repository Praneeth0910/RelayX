# Phase 5 remediation after PR #97

This change is a corrective follow-up to PR #97, which was merged before its required checks completed.

## Included corrections

- Adds migration `0006_customer_grant_scope` to make customer grant/session RLS use the canonical `relayx.tenant_id` setting used by the existing database session layer.
- Adds a composite foreign key so a customer session cannot reference a grant belonging to another tenant or conversation.
- Aligns the typed frontend customer API client with the session-bound singular backend route shape. It no longer accepts a browser-supplied conversation identifier.
- Requires an `Idempotency-Key` and `X-CSRF-Token` on customer message submissions. The CSRF token is passed by the caller and is not persisted by the client.
- Repairs the exact Ruff import/modernization findings and trailing-blank-line failures that stopped Phase 1/2/0 validation.

## Validation intent

The Phase 1 PostgreSQL job must run the new RLS and composite-FK regression test after Ruff passes. Phase 2 must proceed beyond lint and execute its unit/TMS contract suite. Phase 0 whitespace checks and frontend lint/typecheck/unit/browser checks must be evaluated on the exact PR head.

## Explicit limitations

This PR does not enable a production customer-chat route. The existing `CustomerChatStore` remains test-only. It does not claim the durable Message + Outbox path, customer-wide permanent STOP linearization, browser-session idle/absolute expiry, the safe one-time-grant bootstrap lookup, or sandbox idempotency proof are complete. TMS retry remains disabled and gated on separate sandbox evidence and owner review.
