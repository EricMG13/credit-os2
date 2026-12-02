## P03-owners-cp2: refactoring kind (swarm loop, 2026-12-02)

Behaviour-preserving tidy-ups in `src/deploy_workflow/owners/` (cp2a, cp2d, cp2e, cpl10). No output, amount, unit, currency, period or refusal text changes. Stop state **Blocked (PR size)**: 7 of 14 valid rows fixed at 784 of 800 lines; 5 Info rows did not fit.

- P03-R-001 clip two CP-2D issue lines at 600 characters like every other issue line.
- P03-R-006 five "USD" defaults use `DEFAULT_CURRENCY`.
- P03-R-009 23 parameter defaults no caller relied on removed (callers pass them explicitly).
- P03-R-018 CP-2D horizon refusal text built from `HORIZON_BOUNDS`.
- P03-R-003 one `settled_module` builder behind the four public `*_module` wrappers.
- P03-R-004 one `settle_one_step` guard for CP-2A, CP-2D and CP-L10 submits (guard order and texts kept).
- P03-R-005 one "Context refused: " literal (`cp0_attachments.CONTEXT_REFUSED`).

jscpd on the owned files: 10 clones / 116 duplicated lines to 4 / 40. Ruff gate: 42 to 39.
Records: `docs/sweeps/swarm-loop/runs/2026-12-02/P03/` (register.md, rounds.md, report.md, refactoring-baseline.md, probes/).

### Checklist
- [ ] Owner decisions: P03-R-002 (CP-2E `_parsed` wording), P03-R-008 (cpdr dead dossier cluster, Stage c), P03-R-015 (three "Period basis refused" prefixes).
- [ ] Decide whether P03-R-011, 012, 016, 017, 019 (Info, not attempted: PR size) go in a follow-up PR.
- [ ] Route P03-R-010 (private cross-module imports) to the deploy_vii / financial_workflow sections.
- [ ] Fix the stale `cp2a._submit_step` reference in the `cp2g.py:3091` docstring (not owned here).
- [ ] Confirm on the combined candidate against current `main` that the section tests and gates still pass.

### Gates (branch tip `03b41872c`)
Section tests exit 0 (1287 passed, 1 skipped); `tests/test_sweep_p03_*.py` exit 0 (74 passed); `quality_gate.py --checks code --base 930f567` exit 0; `--checks imports` exit 0; size 784 of 800; protected-files diff empty.

Not verified: confidence-review, rewrite-tournament, /sweep and the pre-merge review (`mx-architect`) were not run (cloud section controller; the coordinator runs them); no offline test drives the CP-2A/2D/L10 submit through a real `Execution`; browser and Impeccable checks not applicable (no display change).
