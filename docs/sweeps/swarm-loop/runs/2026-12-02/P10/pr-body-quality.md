## Summary

Swarm loop sweep, section P10-credit-os, kind **quality** (base `930f567249b07567f03f48ef0c69762736ffe98c`). Ten Medium defects in `src/deploy_workflow/credit_os/`, `earnings.py` and `financial_workflow.py`, each fixed by root cause with a failing test first. The kind stopped **Blocked (round cap)**: round 4 still found new Low findings, so only High and Medium rows were fixed (there were no High rows). Full evidence: `docs/sweeps/swarm-loop/runs/2026-12-02/P10/` (`register.md`, `rounds.md`, `report.md`, answer key `features.csv`/`tests.csv`, probes).

Fixes (`fix(P10): <row> ...` commits):
- Q-01 transport refuses a JSON number that overflows to infinity (`1e999`) before any tool runs; no call recorded, invoke counter unchanged.
- Q-05 `PLAIN_AMOUNT` uses the launcher's thousands grouping, so `1,0` is no longer read as 10.
- Q-06 Evidence reads script-check records through the bounded, non-blocking reader (a FIFO no longer hangs the library build).
- Q-07 Evidence refuses a linked `live/` or `requests/<module>/` folder that leaves the run, and names it.
- Q-08 Evidence names a deeply nested run JSON file instead of raising `RecursionError` out of the store build.
- Q-10 Setup refuses a model directory that contains the run store (it would otherwise make every CP-MODEL publication fail at the end).
- Q-22 Tests pin the earnings delta arithmetic (delta, percentage points, zero and missing prior). Test-only.
- Q-24 Tests pin the `Not supplied: <reason>` requirement in chart cells. Test-only.
- Q-25 Every Period chart table (liquidity, debt maturities, leverage, interest cover) checks its value cells and one unit across stated rows; a mixed-currency table is refused, not drawn under the first row's unit.
- Q-30 Cash flow source cells read minus-signed negatives (`-1,234`, `−1,234`), as CP-1 is instructed to write them; previously drawn n.a.

Size: 528 changed lines outside the run records (14 files; 10 new test files).

## Checklist (unchecked; for the pre-merge reviewer)

- [ ] `financial_workflow._request_of`: `parse_float` refuses inf/-inf; finite floats, big ints and existing NaN refusal unchanged (`tests/test_sweep_p10_transport.py`, `tests/test_financial_workflow.py`).
- [ ] `FinancialWorkflow.create`: refuses a model dir that is an ancestor of the store before anything is created; sibling layouts still accepted (`tests/test_sweep_p10_model_dir.py`).
- [ ] `credit_os/evidence.py`: `run_json`/`run_calls` catch `RecursionError`/`MemoryError` and name the file; `attempt_records` reads via `regular_chunks(follow=False)`; `leaves_run` refuses linked `live/` and `requests/<module>/`; issue text holds no absolute path.
- [ ] `handoff_fields.PLAIN_AMOUNT` change reviewed against every importer (`store.py` re-export, `react_frontend/coverage_typed.py:141`, `react_frontend/screens.py:99`); 80 tracked handoffs with chart tables read identically before/after.
- [ ] `handoff_fields._period_cells_ok`: non-fixed Period tables refuse text cells and mixed units; all-gap table behaviour unchanged (Q-26 open).
- [ ] `cashflow.TABLE_NUMBER`/`source_cell`: minus and U+2212 negatives read exactly; bracketed still read; `(-5)`, `--5`, half brackets stay n.a.; `-0` reads 0.
- [ ] Modules page charts (Q-25) and Forecast grid history columns (Q-30) checked in a real browser on this candidate, with Impeccable.
- [ ] Owner decisions recorded in `report.md` (Q-12, Q-15, Q-20, Q-33, negative-base growth, per-heading chart units) are acknowledged or ruled.
- [ ] Cross-section items handed to their sections: web Net debt tile (leverage unit), web `coverageMath.ts` loose pattern, web Forecast/Overview `display` drawn verbatim (Q-27, Q-28), `workflow.py` transport twin.

## Gates (on `f31605974`)

| Command | Exit | Result |
|---|---|---|
| own tests + `tests/test_sweep_p10_*.py` (`-m "not live and not browser and not slow"`) | 0 | 356 passed, 8 deselected |
| importer batch 1 | 0 | 930 passed, 2 skipped |
| importer batch 2 | 1 | 322 passed; 2 failed = baseline B-1/B-2 (root-only permission tests in `test_update_library.py`) |
| `uv run python tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings, 676 lines in scope |
| `uv run python tools/quality_gate.py --checks imports` | 0 | 0 findings |

Each fix had an `mx-precise` review; the transport, evidence, amount, chart-unit and cash-flow fixes also had `mx-adversary`. None raised a High or Medium finding on the fix.

Not verified: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update` and the `mx-architect` pre-merge review (run later by the coordinator); `/code-review` and `/security-review` on the PR; the real-browser and Impeccable check of the Modules charts and Forecast grid; the six-shard fast suite and slow tests (final-tree run comes after the last kind); rows needing the genuine CP-1 fixture (over 300 s); Windows junction behaviour; a case-insensitive filesystem for Q-10.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01U8sRnCBsFQTvTiKBm89WGU
