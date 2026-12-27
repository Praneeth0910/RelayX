# RelayX — Seven-Check Submission Register

**Review date:** 28 December 2026 (IST)  
**Reviewed main:** `c42724b3ca7e084ff8ef6024a5ec9bd18c90d2cf`  
**Review rule:** status is evidence-based. A deployment being READY is not the same as public incognito access; a route being mounted is not the same as a complete evaluation write-back.

| # | Submission requirement | Current verdict | Evidence and remaining action |
|---|---|---|---|
| 1 | Public repository created after the competition brief unlocked | **PARTIAL — timing evidence incomplete** | GitHub confirms the repository is public. Repository creation is 23 December 2026 at 23:45 IST. The connected source materials refer to a 21 December 2026 unlock window, but the authoritative event announcement/unlock timestamp is not preserved in the reviewed source set. Obtain the official timestamp before certifying the ordering. |
| 2 | No secrets in repository or Git history | **BLOCKED — owner rotation and independent audit required** | The incident register records three exposed credential categories: Neon migration/admin DB credential, Neon application DB credential and tenant JWT signing fallback. Current-main exact-value code search returned no matches, but that does not revoke historical values. Issuer-side rotation/revocation and old-value rejection tests remain unverified. GitHub Secret Scanning/push-protection state is unknown to the connected integration. Independent full-clone/hidden-ref audit remains outstanding. |
| 3 | Desktop/tablet/mobile browser regressions pass | **PASS — current main exact-head CI** | Frontend Validation run [#52154489032](https://github.com/Praneeth0910/RelayX/actions/runs/52154489032) completed successfully on current main `c42724b3ca7e084ff8ef6024a5ec9bd18c90d2cf`. Lint, typecheck, unit/component tests, production build and desktop/tablet/mobile Playwright all passed. The earlier 18-failure run was on the parent commit and is superseded by this exact-main run. |
| 4 | Public live link works in an incognito browser | **PARTIAL — deployments READY; access smoke not verified** | Vercel frontend project `relay-x-vpap` and FastAPI project `relay-x` both report production deployment READY on current main. Frontend domain: https://relay-x-vpap.vercel.app; backend domain: https://relay-x-two.vercel.app. The backend project has SSO protection enabled for non-custom domains, and no independent incognito/unauthenticated browser smoke result is recorded. This is Vercel, not the previously proposed Cloudflare Workers/Containers target. Verify public access and end-to-end same-origin API routing before marking complete. |
| 5 | README setup, environment, test access, feature status and AI-use disclosure | **PARTIAL — core docs present; runtime disclosure needs reconciliation** | README, `.env.example`, local synthetic demo runbook and `docs/AI-usage-log.md` are present. The current AI log incorrectly says PR #209 is unmerged; it is now merged. Update the status to say Gemini/Groq adapters are on main but external inference remains disabled/gated and no live provider probe is evidenced. Test access is generated through a short-lived local operator-token CLI, not a shared static password. Re-run the documented local setup/commands when a clean environment is available. |
| 6 | ARCHITECTURE has diagram, data model and trade-offs | **PASS — source-backed document present** | `ARCHITECTURE.md` contains the current local-demo component diagram, explicit undeployed-target separation, domain entity/relationship summary and design trade-offs. Physical detail remains linked to `docs/domain-model.md` and `docs/database-schema.md`. |
| 7 | Exact required endpoint/tool names match the original evaluation brief | **PARTIAL — endpoint names aligned; end-to-end grader contract not met** | The source materials specify `POST /api/eval/conversations` with `awb` and `tms_api_key`, and `POST /api/eval/conversations/{id}/messages` with `text`. The router uses prefix `/api/eval`; `main.py` mounts it only when `ENABLE_EVAL_ENDPOINTS` is true, and the contract tests verify the route/flag. However the route currently runs read-only/simulation-only behaviour and does not complete the required TMS write-back. Keep this check partial; do not describe the evaluation contract as fully satisfied. See the source crosswalk. |

## Release / truthfulness boundaries

- Current-main browser CI is green; it does not prove the full business workflow is complete.
- Vercel production deployments are READY; that does not prove incognito/public reachability or satisfy a Cloudflare-specific requirement.
- A clean current source tree does not revoke credentials exposed in earlier Git history.
- Gemini/Groq adapter code in main is not proof of an approved or successful live provider call.
- Evaluation endpoint compatibility is not equivalent to required write-back completion.
- Customer confirmation, a simulated receipt or a fake executor acknowledgement is not authoritative TMS shipment evidence.

## Owner-controlled actions still open

1. Rotate/revoke both Neon credentials and the tenant JWT signing fallback at their issuers/secret store; test rejection of the old values; complete the independent all-refs/full-clone audit and verify GitHub Secret Scanning/push-protection.
2. Confirm the official competition brief unlock timestamp and compare the complete endpoint/tool list line by line.
3. Verify incognito access for the public frontend and its backend/API route; resolve backend SSO protection if it blocks judges. Decide whether Vercel is accepted or deploy the agreed Cloudflare Workers/OpenNext + FastAPI Containers target.
4. Reconcile README and AI usage disclosure with merged PR #209 and actual external-provider gates.
5. Obtain owner/ORCHER authorization and the accepted milestone/security gates before implementing evaluator TMS write-back. Do not bypass the durable Action/Outbox dispatcher or enable TMS writes as a documentation shortcut.

**Overall: not ready to submit as fully compliant.** Checks 3 and 6 are evidenced as passed; checks 1, 2, 4, 5 and 7 still have explicit evidence or owner actions outstanding.
