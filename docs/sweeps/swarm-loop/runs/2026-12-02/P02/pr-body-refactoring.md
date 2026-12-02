## Summary

Swarm-loop sweep, section P02-owners-cp1, kind refactoring (Clean). Behaviour-preserving structural fixes in the CP-1 owner modules, each
starting from a failing structural test and reviewed:

- **R-03** (Medium) `cpos_forecast.base_operands`, `cpos_periods.named_operands`: one build of the forecast's base operands and named
  operand map, shared by publication (`model_files` history) and acceptance (`reported_forecast_years`), so the two cannot drift.
- **R-01** (Low, completed by R-17) cp1d imports cp1c's `BASIS_QUALIFIERS` and `BASIS_UNIT_CLAUSE` instead of copying them.
- **R-05** (Low) dead `cp1d.CellFact.cell_state` and `CellState` removed.
- **R-10** (Low) three cp1d function-level imports moved to module level (no cycle; lint-imports 5 kept).

Before → after: jscpd 9 clones / 105 lines → 8 / 100; ruff-gate 42 → 42; import contracts 0 broken → 0 broken. 183 changed lines.

Records: `docs/sweeps/swarm-loop/runs/2026-12-02/P02/` (register R-01..R-18, rounds, report, probes).

## Checklist

- [ ] Section tests, extended net and `tests/test_cpos_launch.py` green on the combined candidate against current `main`
- [ ] Probes for R-01, R-03, R-05, R-10, R-17 exit 0; other probes unchanged
- [ ] `tools/quality_gate.py --checks code` 0 findings; `lint-imports` 5 kept, 0 broken on the candidate
- [ ] Owner decisions R-04, R-06, R-07, R-09 recorded (not changed here)
- [ ] Cross-section rows R-02/R-08, R-11, R-12, R-13, R-18 routed to their sections
- [ ] Ledger lines added to VERIFICATION.md at merge:
  - R-03 agent=mx-feature fix-rounds=1 gates-first-pass=y
  - R-01 agent=mx-scaffold fix-rounds=2 gates-first-pass=y
  - R-05 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
  - R-10 agent=mx-scaffold fix-rounds=1 gates-first-pass=y

Not verified: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update`, the mx-architect pre-merge review,
`/code-review` and `/security-review` (skills not available in this cloud section session); byte-for-byte model JSON on a retained run before
and after R-03 (identity rests on moved-verbatim code and the passing forecast/launch tests); no fifth find round re-confirmed the 2-line
R-17 completion (round cap); browser/Impeccable not applicable (no display change); slow and live tests.
