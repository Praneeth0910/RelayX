# Required pull-request gate

**Status:** IMPLEMENTED ON THE SENTINEL MILESTONE BRANCH; owner review/merge and repository-settings configuration remain pending.

## Stable required status

The workflow is named **RelayX** and its final job is named **required-pr-gate**. After the workflow is merged and a representative pull request confirms the check name, configure the branch ruleset to require:

`RelayX / required-pr-gate`

Do not require the path-filtered Phase 0, Phase 1, Phase 2 or frontend workflow contexts individually. Those workflows intentionally do not run for every path category and can leave a required context pending.

## Trigger and trust boundary

`.github/workflows/pr-required-gate.yml` runs for every pull request targeting `main`; the workflow itself has no path filter. It uses read-only repository permissions, checks out the PR head SHA, and compares it with the exact base SHA from the pull-request event. No repository secrets or privileged pull-request-target token are required.

The path classifier at `scripts/ci/pr_gate.py` maps changed files to required suites. Unknown paths and empty diffs fail closed. Changes to workflow files, the classifier or its tests force the full suite matrix. The mapping is unit-tested in `scripts/tests/test_pr_gate.py`.

## Path-to-suite mapping

| Changed paths | Required validation |
|---|---|
| `docs/**`, `scripts/**`, `experiments/fault-proxy/**`, known root documentation/configuration | P0 offline/docs validation |
| `backend/**` | P1 PostgreSQL/backend and P2 TMS/unit/contract/platform suites |
| `docs/execution/**` | P0, P1 and P2 |
| `docs/database-schema.md` | P0 and P1 |
| `docs/tms-integration-spec.md`, `docs/evidence-and-assumptions.md` | P0 and P2 |
| `frontend/**` | Full frontend validation |
| `docker-compose.yml`, `.dockerignore`, `.env.example`, `Makefile` | P1 PostgreSQL/backend and platform validation (Compose config for Docker/Compose inputs) |
| `infra/**` | P1 PostgreSQL/backend and platform validation |
| `.agents/**` | Platform validation |
| `backend/Dockerfile` | P1 PostgreSQL/backend, P2 backend contracts and platform validation |
| Any `.github/**` change | Full matrix: P0, P1, P2, frontend and platform |
| Gate classifier or its tests | Full matrix |
| Unmapped path | Fail closed; add a mapping and a unit test before merge |

The P1 and P2 suites overlap by design: P1 runs all `backend/tests`, while P2 runs the selected `backend/tests/unit`, `contract` and `platform` subsets. Their totals are not additive.

The path classifier is unit-tested for root documentation/configuration, backend, frontend, TMS/database/execution documentation, Compose/Docker, infra, agent-skill, workflow and gate-script paths. Empty diffs, absolute/Windows paths, dot segments, duplicate separators and unknown paths fail closed.

## Fail-closed aggregation

Every validation job depends on the path-detection job. The final `required-pr-gate` job runs with `always()` and calls the same pure `evaluate_gate` function exercised by unit tests. It fails when detection failed, any suite decision is missing/invalid, any suite marked required did not complete successfully, or a non-required suite has a result other than `skipped`/`success`. Missing, cancelled, timed-out, queued or in-progress evidence never passes.

A change to any `.github/**` workflow or the gate/path-map implementation forces all test suites, so a PR cannot use a new unmapped path or a modified path map to silently skip the checks. The platform job syntax-parses every workflow file and validates Docker Compose configuration when Docker/Compose/infra inputs change. The workflow's own change is validated by the full matrix.

## Owner setup after merge

1. Merge the single consolidated PR only after exact-head P0/P1/P2/frontend/platform validation is green.
2. In GitHub repository **Settings → Rules → Rulesets**, create or update a ruleset targeting the `main` branch.
3. Require pull requests before merging; enable the desired approval and conversation-resolution rules; block force-pushes and branch deletion.
4. Require the stable status check `RelayX / required-pr-gate`.
5. Consider requiring the branch to be up to date before merging. Do not add the path-filtered detailed workflow jobs as mandatory checks.
6. Verify on a docs-only, backend-only, frontend-only and workflow/infra PR that the stable check appears and succeeds only after the relevant suites have completed.

The GitHub integration used for implementation cannot change repository administration settings. The owner must enable the ruleset after merge.

## Current limitations

- The first implementation validates GitHub Actions YAML syntax and Docker Compose configuration when those areas change; it is not a full supply-chain/action pinning audit.
- The gate does not authorize any provider-side operation. All live TMS writes, customer messaging, payment actions, polling activation and scheduler deployment remain governed by their separate owner approvals.
- A successful required gate establishes that the relevant repository checks passed for that PR head; it does not replace owner review or phase acceptance.
