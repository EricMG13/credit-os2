# Stage 0: Prepare & Baseline

## Inputs

| Layer | File | Section | Why |
|---|---|---|---|
| L0 | `AGENTS.md`, `GEMINI.md` / `CLAUDE.md` | All | Governing workflow, routing, caps, and offline rules |
| L1 | `docs/sweeps/final-audit-sweep/README.md` | Scope & Exclusions, Mode | Launch routing and scratch/run paths |
| L2 | `docs/sweeps/final-audit-sweep/CONTRACT.md` | §0–§3, §6 | `OD-1..OD-6`, exact gates, protected assets |
| L3 | `.github/workflows/checks.yml`, `docs/QUALITY-GATE.md` | `fast-tests`, `web`, `secrets` | Exact CI-aligned baseline commands |
| L3 | `docs/sweeps/2026-11-25-instruction-length/REPORT.md` | Baseline | Prior instruction/doc metrics (do not redo blindly) |

## Process

1. **Refresh `BASE` & GitNexus:** Fetch `origin/main`, record live `BASE=$(git rev-parse origin/main)`, cut clean sweep worktree(s) from `BASE`, add `.gitnexus/` to local `$(git rev-parse --git-path info/exclude)` (never edit tracked `.gitignore`), and run `gitnexus analyze --index-only <abs-worktree-path>`.
2. **Approval card:** Issue `tools/dev_ledger.py card` (and `approve` if required by active client policy) against the shared primary-checkout `.superpowers/dev.sqlite`; bind Claude activity (`tools/dev_claude_activity.py bind`) when running on Claude.
3. **Live `OD-4` & protected-asset check:** Verify live usage/routing of legacy `apps/issuer-library/` and static `web/index.html` and sha256 stability of `docs/reuse/selected-methods/` before marking any path dead.
4. **Mechanical baseline:**
   - Install web deps once cleanly: `npm --prefix web ci`.
   - Python: `uv run python tools/quality_gate.py --base origin/main`, `uv run ruff check --config tools/ruff-gate.toml` complexity/suppression baseline, `node web/node_modules/jscpd/run-jscpd.js --threshold 3 --format python src react_frontend apps proof tools`, `uv run pytest tests/test_repo_rules.py -q`, and `.github/workflows/checks.yml` `fast-tests` selection (`-p no:cacheprovider -m "not live and not browser"` + `--deselect` from `tests/known-failures.txt`).
   - Web & secrets: `npm --prefix web run lint`, `format:check`, `typecheck`, `unused` (knip), `npx --yes fallow@3.8.1 dead-code --root web`, `npm --prefix web run duplication`, `test`, `build`, `test:scripts`, `audit`, `CI=true npm --prefix web run test:file:gates`, clean-tree `npm --prefix web run proof:connected`, and `bash tools/gitleaks_tracked.sh`.
5. Register any red baseline checks as `open` rows rather than loosening gates.

## Outputs

- `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/knowledge.md` (live `BASE`, `OD-4` status, baseline gate exits, bundle/complexity/duplication snapshot)
- `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/progress.md` (stage checklist initialized)
- `.superpowers/sdd/final-audit-sweep-<YYYY-MM-DD>/raw/baseline.log` (raw tool outputs, gitignored)
