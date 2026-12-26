# Temporary ORCHER monitor acceptance fixture

**Status: TEMPORARY — DO NOT MERGE.**

This documentation-only branch exists solely to validate the post-PR-#140 ORCHER monitor's alert and marker-dedup behavior.

- Fixture branch: `phase/monitor-acceptance-20261227-01`
- Intended base: `main`
- Fixture reason: this branch intentionally starts at the immediately preceding main commit, so the monitor should report that it is behind current `main`.
- No application code, workflow, secret, credential, customer data, provider call, TMS write, deployment, worker or scheduler is involved.
- Required manual test: dispatch the ORCHER five-minute phase PR monitor twice from current `main` without changing this PR between runs.
- Expected result: the first run posts exactly one blocker comment containing the `ORCHER-5M:<head>:<fingerprint>` marker; the second run detects the unchanged marker and posts no duplicate comment.

After both runs are inspected and the exact run URLs plus PR comment count are recorded in Control Tower issue #142, close this fixture PR without merging and delete the temporary branch.

This fixture has no product value and must never be merged.
