# Stage 5: Pre-merge Verification & Send-off

## Inputs

| Layer | File | Section | Why |
|---|---|---|---|
| L0 | `AGENTS.md`, `GEMINI.md` / `CLAUDE.md` | Finish order, browser gate | Mandatory review order, `VERIFICATION.md < 1,000` |
| L2 | `docs/sweeps/final-audit-sweep/CONTRACT.md` | §0 (`OD-6`), §3, §5, §6 | Exact CI/local gates, `gitleaks`, PR split cap |
| L4 | `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/{register.md,measurements.md}` | All rows | Final evidence to seal and report |

## Process

Execute in strict order:
1. **Code quality & simplification passes:** Run `ponytail-review`, `confidence-review`, and `rewrite-tournament` (post-edit on nontrivial changed functions), landing any confirmed fixes via `mx-feature` before sealing measurements.
2. **Final matched re-measurement:** Re-measure all affected dimensions on the sealed candidate tree (`measurements.md`) using the exact Stage 3 locked harness (`K = 5`+1 or `K = 3` cold; `noise = 0` deterministic).
3. **Full CI + local gates + display proof + secrets:**
   - Clean `git status --short` (`.gitnexus/` excluded via `$(git rev-parse --git-path info/exclude)`), `uv run python tools/quality_gate.py --base origin/main`, `npm --prefix web ci`, `checks.yml` `fast-tests` (`uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" $deselect tests proof/test_launcher.py` with `$deselect` from `tests/known-failures.txt`; shard if nearing 300s), and all `web` gates (`lint`, `format:check`, `typecheck`, `unused`, `fallow@3.8.1`, `duplication`, `test`, `build`, `test:scripts`, `audit`, `CI=true test:file:gates`, clean-tree `proof:connected`).
   - **Display-affecting diffs (`checks.yml` `connected` paths):** Launch real connected app in Chrome on the candidate build, assert against independent examples, and apply `impeccable` to rendered state (or record contract-only proof of no visible impact).
   - **Conditional dashboard proof:** If `tools/dev_dashboard*`, `tools/dev_ledger.py`, or `web/scripts/dev-dashboard-proof.mjs` changed, run `mkdir -p proof-artifacts/dev-dashboard && CREDIT_OS2_DASHBOARD_PROOF=proof-artifacts/dev-dashboard node web/scripts/dev-dashboard-proof.mjs`.
   - **Secrets:** `bash tools/gitleaks_tracked.sh` and `BASE=main bash tools/gitleaks_pr_history.sh`.
4. **Independent whole-branch reviews:** Run `gitnexus-pr-review` (`detect_changes`) and fresh `mx-architect` (`adversarial-reviewer`, `CRITICAL -> High`, `WARNING -> Medium`, `NOTE -> Low`; `H=0, M=0` required). On Claude, `/ship` runs `/code-review`.
5. **Finalize records & PR(s):** Trim oldest `VERIFICATION.md` entries first so it stays `< 1,000` lines, write `report.md` (with `goal.txt` Final Evidence Table + `Not verified:`), and open unmerged PR(s) into `main` (`<= 800` changed lines each excluding lockfiles; split Refactoring PR and Optimization PR if needed). Never auto-merge.

## Outputs

- `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/measurements.md` (final matched before/after)
- `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/report.md` (Final Evidence Table + `Not verified:`)
- `VERIFICATION.md` (trimmed `< 1,000` lines, candidate SHA + base recorded)
