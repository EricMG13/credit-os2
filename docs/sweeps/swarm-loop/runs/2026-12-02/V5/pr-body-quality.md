## Summary

Swarm loop sweep, section V5-financial, kind **quality**. Base `930f567`. Stop state: **Blocked (round cap)**: round 4 still produced new valid rows, so the validated High and Medium rows were fixed and the kind stopped.

- 22 valid rows (no High). 12 Medium rows fixed, all **test-only**: new `tests/test_sweep_v5_*.py` files that kill mutants which survived the existing tests in missing-versus-zero, cash bridge, balance movement, reconciliation, period windows, facility FX, readiness windows, statement history selection, liquidity, restructuring, opex composition and downstream readiness rules.
- No product code changed. No figure, period, unit or route changed.
- Open: 2 owner decisions (V5-Q04 extraction drop rule, V5-Q05 CP-1 ties in deploy_vii), 3 cross-section rows (V5-Q03, V5-Q06, V5-Q07), 5 Low/Info rows left open under the round-cap rule (V5-Q01, Q02, Q08, Q15, Q16).

Records: `docs/sweeps/swarm-loop/runs/2026-12-02/V5/` (`register.md`, `rounds.md`, `report.md`, `features.csv`, `tests.csv`, `probes/`).

## Checklist (unchecked; PR-specific)

- [ ] `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" tests/test_sweep_v5_*.py` passes on the combined candidate against current `main`
- [ ] Own section tests and importer tests (`tests/test_financial_workflow.py`, `tests/test_pdf_headers_and_compose.py`) pass on the candidate
- [ ] Each `probes/regress-V5-Qnn.probe` exits 0 (V5-Q10 exits 1 by design: mutant 4 is equivalent)
- [ ] `uv run python tools/quality_gate.py --checks code --base <merge base>` exit 0
- [ ] No new test imports a private name that another open PR renames (tests use `_numeric`, `_select`, `_dimensions`, `_check_quarter_sequence`, `_assess_consumers`, `_requests`, `_term`/`_check`/`_compare`/`_opening`)
- [ ] `git diff BASE...HEAD -- docs/reuse .importlinter tests/known-failures.txt pyproject.toml uv.lock web/package-lock.json` is empty
- [ ] Ledger lines from `report.md` written into `VERIFICATION.md` at merge (coordinator)
- [ ] Owner decisions V5-Q04 and V5-Q05 recorded

## Gates

| Command | Exit |
|---|---|
| own tests + new sweep tests (435 passed) | 0 |
| importer tests (27 passed, 8 deselected) | 0 |
| `tools/quality_gate.py --checks code --base 930f567` (0 findings, 12 files) | 0 |
| PR size 744 lines (cap 800, RUN excluded) | 0 |

Not verified: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update` and the pre-merge review (`mx-architect`) were not run in this cloud section session; the slow suite and the browser were not run; the full fast suite in six shards runs once on the final tree (see `report.md`).

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01U8sRnBox8F5PmUyGSYSzGY
