# Knowledge

- CI pins Fallow `3.51.0` (`.github/workflows/checks.yml`); the final-audit-sweep contract's `3.8.1` is stale and gives false positives.
- `tools/quality_gate.py` diffs against `git merge-base <base> HEAD`. When a PR's commits are already in `origin/main` at CI time, scope is empty and the job passes. A green "changed code" check is only meaningful if it reports a non-zero scope.
- Ruff `I001` is anchored at the first line of an import block, so a changed line inside an unchanged block's header escapes changed-line attribution.
- jscpd's JSON reporter gives basenames only; use `--reporters console --absolute` to map clones to paths.
- GitNexus index built for this worktree (77,844 nodes); `.gitnexus/` added to `info/exclude`.
- `web/node_modules` installed by `npm --prefix web ci` (locked) for the measurements.
