# Ruling: fast tests run outside CI and must pass before merge

**Status:** ruled by the owner 2026-12-15: "must pass local or cloud fast tests and remove fast test from CI".
**By:** owner.

- `checks.yml` no longer runs the fast tests (the shard, narrow and "fast tests and page logic" jobs are removed). The web test shards and every other check stay.
- Before a code PR merges, `tools/fast_tests.sh` passes on its head commit, run in a cloud worker (GitHub Codespace); never on the owner's Mac ([ruling](2026-12-15-nothing-heavy-runs-locally.md)). The PR body records the command, the commit and exit 0. A new commit needs a new run. Docs and config-only PRs are exempt.
- GitHub cannot verify this. The PR manager checks the record before merge.
