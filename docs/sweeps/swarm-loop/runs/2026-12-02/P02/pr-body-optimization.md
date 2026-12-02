## Summary

Swarm-loop sweep, section P02-owners-cp1, kind optimization (Clean), measured on the final refactored tree.

- **O-01** `cpos_forecast._check_base` / `model_files`: CP-1's tables are parsed once per `model_files` call instead of once per base
  operand (explicit argument, no module-level cache; public `parse` signature unchanged, shared tables via private `_parse`).
  model_files(history=False) 3.08 → 1.85-2.27 ms, history=True 4.61-4.98 → 3.33-3.46 ms (K=5 after warm-up, >= 10% and >= 2x IQR);
  `_tables` calls per call 10 → 1. Output byte-identical (adversarial differential on 52 hand + 1,500 fuzz cases; history bytes equal).

No other candidate cleared the floor: owned code is 0.45% of profiled launch-test time; cp1_issues table memo 8.3% (rejected); memory
peaks not movable by 15%. Cross-section candidate O-02 (method_scripts_cp1c.py) routed to its owner.

Records: `docs/sweeps/swarm-loop/runs/2026-12-02/P02/` (register O-01, O-02, Q-19; rounds; report; probes).

## Checklist

- [ ] Section tests, extended net and `tests/test_cpos_launch.py` green on the combined candidate against current `main`
- [ ] Probe om-model-files-tables-reparse exits 0; guard test tests/test_sweep_p02_forecast_parse_once.py green
- [ ] `tools/quality_gate.py --checks code` 0 findings; `lint-imports` 5 kept, 0 broken
- [ ] Owner notes Q-19 (pre-existing, Low, open; one-line fix recorded) and routes O-02
- [ ] Ledger line added to VERIFICATION.md at merge:
  - O-01 agent=mx-feature fix-rounds=2 gates-first-pass=n

Not verified: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update`, the mx-architect pre-merge review,
`/code-review` and `/security-review` (skills not available in this cloud section session); timings on real-size issuer handoffs (fixture is
the test one); the O-02 trial gain (validator did not time it); launch-path wall-clock effect of O-01 (not measured; expected negligible).
