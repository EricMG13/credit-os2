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
3. **Live `OD-4` & protected-asset check:** Verify live usage/routing of remaining `apps/issuer-library/` (`packaging/`, `update_library.py` shim, `fixtures/`, `engine/run_workflow.py`; workspace package dropped, `credit_os/*` in `src/deploy_workflow/credit_os/`) and static `web/index.html` (confirm static `#/signal` mount stays retired per `docs/rulings/2026-11-28-retire-static-signal-mount.md` and fixture at `web/test-fixtures/signal-scenes.json`), plus sha256 stability of `docs/reuse/selected-methods/` before marking any path dead.
4. **Mechanical baseline:**
   - Install web deps once cleanly: `npm --prefix web ci`.
   - Python: `uv run python tools/quality_gate.py --base origin/main`, `uv run ruff check --config tools/ruff-gate.toml` complexity/suppression baseline, `node web/node_modules/jscpd/run-jscpd.js --threshold 3 --format python src react_frontend apps proof tools`, and `.github/workflows/checks.yml`'s `fast-tests` command: `uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" $deselect tests proof/test_launcher.py` (with `$deselect` from `tests/known-failures.txt`; shard if nearing 300s).
   - Web & secrets: `npm --prefix web run lint`, `format:check`, `typecheck`, `unused` (knip), `npx --yes fallow@3.8.1 dead-code --root web`, `npm --prefix web run duplication`, `test`, `build`, `test:scripts`, `audit`, `CI=true npm --prefix web run test:file:gates`, clean-tree `npm --prefix web run proof:connected`, and `bash tools/gitleaks_tracked.sh`.
5. Register any red baseline checks as `open` rows rather than loosening gates.

## Outputs

- `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/knowledge.md` (live `BASE`, `OD-4` status, baseline gate exits, bundle/complexity/duplication snapshot)
- `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/progress.md` (stage checklist initialized)
- `.superpowers/sdd/final-audit-sweep-<YYYY-MM-DD>/raw/baseline.log` (raw tool outputs, gitignored)
