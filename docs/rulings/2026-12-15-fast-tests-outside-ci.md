# Ruling: fast tests run outside CI and must pass before merge

**Status:** ruled by the owner 2026-12-15: "must pass local or cloud fast tests and remove fast test from CI".
**By:** owner.
**Amended 2026-12-15 (owner):** "always run CI test in the cloud"; chose "Run in GitHub Actions" (GitHub allows only two Codespaces at once).

- `checks.yml` no longer runs the fast tests (the shard, narrow and "fast tests and page logic" jobs are removed). The web test shards and every other check stay.
- SUPERSEDED 2026-12-15 by [no fast-test gate](2026-12-15-no-fast-test-gate.md): Before a code PR merges, the fast tests pass on its head SHA in the cloud, never on the owner's Mac ([ruling](2026-12-15-nothing-heavy-runs-locally.md)). Default: the on-demand `fast-tests.yml` workflow (`gh workflow run fast-tests.yml -f sha=<head sha>`, workflow_dispatch only, no secrets, runs everything in 10 shards). Alternative: a cloud worker (Codespace or cloud sub-session) running `tools/fast_tests.sh`. The PR body records the run link (or command), the SHA and the pass. A new commit needs a new run. Docs and config-only PRs are exempt.

- SUPERSEDED 2026-12-15 by [no fast-test gate](2026-12-15-no-fast-test-gate.md): GitHub cannot verify this. The PR manager checks the record before merge.

**SUPERSEDED 2026-12-15 by [no fast-test gate](2026-12-15-no-fast-test-gate.md) — Confirming a run (2026-12-15):** `gh run view <id> -R EricMG13/credit-os2 --json displayTitle,conclusion,headBranch,event,workflowName` must show title `fast tests <full head SHA>`, conclusion `success`, headBranch `main`, event `workflow_dispatch` and workflow `fast tests`. The shard job runs `bash tools/fast_tests.sh`, so a PR that changes the script is tested with its own command.
