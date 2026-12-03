## P03-owners-cp2: refactoring kind (swarm loop, 2026-12-02/03)

Behaviour-preserving tidy-ups in `src/deploy_workflow/owners/` (cp2a, cp2d, cp2e, cpl10, period_basis, valuation_basis). No output, amount, scale, unit, currency, period or refusal text changes. Stop state **Blocked (decision)**: 12 of 14 valid rows fixed (1,188 of the 1,200-line cap set by the owner on 2026-12-03); the other 3 rows wait on owner decisions. No confirm round (the ruling allows no new find round), so the kind is not Clean.

- P03-R-001 clip two CP-2D issue lines at 600 characters like every other issue line.
- P03-R-006 five "USD" defaults use `DEFAULT_CURRENCY`.
- P03-R-009 23 parameter defaults no caller relied on removed (callers pass them explicitly).
- P03-R-018 CP-2D horizon refusal text built from `HORIZON_BOUNDS`.
- P03-R-003 one `settled_module` builder behind the four public `*_module` wrappers.
- P03-R-004 one `settle_one_step` guard for CP-2A, CP-2D and CP-L10 submits (guard order and texts kept).
- P03-R-005 one "Context refused: " literal (`cp0_attachments.CONTEXT_REFUSED`).
- P03-R-012 three over-long code lines rewrapped (values identical).
- P03-R-011 valuation_basis: a redundant `_median_selection` parameter dropped and four strings split.
- P03-R-017 the MILLIONS scale read from `deploy_vii.financial_contracts.STATEMENT_UNIT_FACTORS` (value, type, exponent and hash identical).
- P03-R-016 one calendar-month `add_months` in `period_basis` (`cp2d.add_months` and `valuation_basis.window_start` keep their names and results).
- P03-R-019 eight write-only dataclass fields removed (`PeriodBasis.q4_start` kept). Its review caught a High defect the change introduced (CP-L10 topic rows raised `TypeError`); fix round `68e12305b` repaired it and CP-L10 output now matches base.

jscpd on the owned files: 10 clones / 116 duplicated lines to 4 / 40. Ruff gate: 42 to 27 (31 without the four `# noqa: PLR0913` that carry reasons).
Records: `docs/sweeps/swarm-loop/runs/2026-12-02/P03/` (register.md, rounds.md, report.md, refactoring-baseline.md, probes/).

### `noqa` justifications (docs/QUALITY-GATE.md)
Each sits on a pre-existing over-long signature that an edit pulled into the gate's changed-function scope: `cp2d._schedule` (horizon, dates, gap and currency all passed), `valuation_basis.select_basis` (public signature; cp1c calls it), `cp2a._Composer.number` (one fact: coordinate, value, unit, formula, class, derives), `cp2d._num` (shrank from 8 to 7 parameters).

### Checklist
- [ ] Owner decisions: P03-R-002 (CP-2E `_parsed` wording), P03-R-008 (cpdr dead dossier cluster, Stage c), P03-R-015 (three "Period basis refused" prefixes).
- [ ] Accept or replace the four `# noqa: PLR0913` above; note one lowers deferred P03-R-014's count without a code change.
- [ ] Route P03-R-010 (private cross-module imports) to the deploy_vii / financial_workflow sections; P03-R-013 and P03-R-014 stay deferred.
- [ ] Fix the stale `cp2a._submit_step` reference in the `cp2g.py:3091` docstring (not owned here); consider an explicit `add_months` re-export in cp2d for typed callers; note cp3c's own `_add_months` (not owned).
- [ ] Add an offline test that runs CP-L10 `change_screen` end to end (the P03-R-019 defect escaped because none exists).
- [ ] Confirm on the combined candidate against current `main` that the section tests and gates still pass.

### Gates (branch tip `68e12305b`)
Section tests exit 0 (1287 passed, 1 skipped); `tests/test_sweep_p03_*.py` exit 0 (88 passed); `quality_gate.py --checks code --base 930f567` exit 0; `--checks imports --base 930f567` exit 0; size 1,188 of 1,200; protected-files diff empty. Final-tree security gate, repository rules and six-shard fast suite: see report.md.

Not verified: confidence-review, rewrite-tournament, /sweep and the pre-merge review (`mx-architect`) were not run (cloud section controller; the coordinator runs them); no offline test drives the CP-2A/2D/L10 submit through a real `Execution` or CP-L10 `change_screen` end to end (the reviewers did both in scratch); composed outputs of cp2a, cp2d and cp2e after P03-R-019 rest on mypy and existing tests; browser and Impeccable checks not applicable (no display change).
