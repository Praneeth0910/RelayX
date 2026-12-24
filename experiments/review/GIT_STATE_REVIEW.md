# Phase 1.1 Review — Git State & Branch Provenance (`b1fc89e`)

**Review Scope:** Read-only verification of repository git refs, reflog, remote tracking state, and Stage A diff scope on `experiment/tms-sandbox-validation`.  
**Verification Commands Used (Read-Only):** `git status --short --branch`, `git branch -a`, `git show-ref`, `git reflog --all -n 15 --date=iso`, `git ls-remote origin`, `git rev-parse HEAD`, `git rev-parse main`, `git diff --stat main..experiment/tms-sandbox-validation`, `git log -n 5 --format="%H %ci %s"`.

---

## 1. Verified Local & Remote Ref Inventory

| Ref / Target | Verified Commit Hash | Notes |
|---|---|---|
| `HEAD` (`refs/heads/experiment/tms-sandbox-validation`) | `b1fc89ee9066ad6478f2f9b77f00b0047a621df1` | Stage A commit (`experiments: add Phase 0 reconnaissance, fault-injection proxy, and validation harness (Stage A)`), committed `2026-12-24 12:11:34 +0530` |
| `refs/remotes/origin/experiment/tms-sandbox-validation` | `b1fc89ee9066ad6478f2f9b77f00b0047a621df1` | Matches `origin` remote ref (`git ls-remote origin`) |
| Local `refs/heads/main` | `32d1dbaafdf0750a22d712c5eb4cbfb56d7ca138` | `docs: add comprehensive architecture documentation and repository structure specifications` (`2026-12-24 11:27:01 +0530`) |
| Local stale `refs/remotes/origin/main` | `32d1dbaafdf0750a22d712c5eb4cbfb56d7ca138` | Not yet fetched since `origin/main` advanced |
| Live `origin` `HEAD` (`git ls-remote origin`) | `9a46d6bfa51f4739c46046bf160ddec5843615a4` | Remote `HEAD` moved ahead of local `main` |
| Live `origin` `refs/heads/main` (`git ls-remote origin`) | `9a46d6bfa51f4739c46046bf160ddec5843615a4` | Remote `main` moved ahead of local `main` (`32d1dba`) |

---

## 2. Verified Reflog Timeline & Remote Discrepancies

1. **Post-Commit Push Discrepancy (1m 43s Delta):**
   - `b1fc89ee9066ad6478f2f9b77f00b0047a621df1` was committed on `refs/heads/experiment/tms-sandbox-validation` at **`2026-12-24 12:11:34 +0530`**.
   - At commit time, `RECONNAISSANCE.md` §1.1 described the branch as `(unpushed, unmerged)`.
   - `git reflog --all -n 15 --date=iso` and `.git/refs/remotes/origin/experiment/tms-sandbox-validation` mtime confirm that `b1fc89e` was pushed to `origin/experiment/tms-sandbox-validation` at **`2026-12-24 12:13:17 +0530`** — **1 minute and 43 seconds** after the commit. Both local `experiment/tms-sandbox-validation` and `origin/experiment/tms-sandbox-validation` point to `b1fc89ee9066ad6478f2f9b77f00b0047a621df1`.
2. **Remote `origin/main` Divergence:**
   - `experiment/tms-sandbox-validation` was branched from local `main` at `32d1dbaafdf0750a22d712c5eb4cbfb56d7ca138` on `2026-12-24 11:53:20 +0530`.
   - Live `git ls-remote origin` confirms `origin`'s `HEAD` and `refs/heads/main` subsequently moved to **`9a46d6bfa51f4739c46046bf160ddec5843615a4`**, while local `main` and the unfetched local tracking ref `refs/remotes/origin/main` remain at `32d1dbaafdf0750a22d712c5eb4cbfb56d7ca138`.
   - `RECONNAISSANCE.md` §1.1 has been updated to record both facts accurately without rewriting git history.

---

## 3. Stage A Diff Scope (`main..experiment/tms-sandbox-validation`)

`git diff --stat main..experiment/tms-sandbox-validation` on `b1fc89e` reports **41 files changed, 7,069 insertions(+)**, strictly confined to `experiments/`:
- `experiments/.env.example`, `experiments/.gitignore`, `experiments/README.md`, `experiments/RECONNAISSANCE.md`, `experiments/EXPERIMENT_PLAN.md`
- `experiments/evidence/experiment-{a,b,c}/.gitkeep`
- `experiments/fault-proxy/` (8 implementation/config/test files)
- `experiments/scripts/` (26 library, test, linter, and PowerShell 5.1 wrapper files)

Zero files were added or modified in `docs/*`, `backend/`, `frontend/`, `eval/`, `infra/`, or root `scripts/`.
