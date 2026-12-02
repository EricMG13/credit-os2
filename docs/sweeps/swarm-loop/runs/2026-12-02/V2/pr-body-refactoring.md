## V2-live swarm sweep: refactoring

Section V2-live (`src/deploy_vii/{bindings,live,model}/*.py`, `execution.py`), base 930f567, kind start 4ba33b962.

**Stop state: Blocked (round cap).** Four rounds, every lens run; round 4 still produced new Info rows and the 40-row cap was reached. Only validated High/Medium owned rows were fixed.

### Changes
- `fix(V2): V2-R27` (e0d8a0aad): one spelling, `NO_ROW` in `model/_cells.py`, of the NOT_SOURCED/NOT_APPLICABLE "no row" pair used by `history.py` and `statements.py`. Behaviour identical; missing versus zero unchanged. New test `tests/test_sweep_v2_no_row_reasons.py`.

### Register (40 rows)
High 0, Medium 2 (R27 fixed, R22 cross-section deferred), Low 27, Info 9, invalid 2. Open 20, owner decisions 10, cross-section 4, duplicates 3.

### Owner decisions
R03, R05, R32, R33, R35 (remove dead public names in live/schema, live/tools, live/submission, model/debt); R10, R11, R31 (live/settings contract); R28 (unread BLOCKS tuples); R34 (pro forma column, with Q24).

### Cross-section
R13, R14, R15; R22 ("DEBT ADJUSTMENT" literal in financial_contracts, financial_reconciliation, financial_series, period_reconciliation).

### Checks (tree e0d8a0aad)
- Section tests: 351 passed (known failure deselected), exit 0.
- `quality_gate.py --checks code --base 930f567`: 0; `--checks imports`: 0.
- jscpd: 4 clones, 0.34% before and after. ruff-gate: 18 findings before and after.
- Size: 57 changed lines since kind start.

### Pre-merge checklist
- [ ] Section tests on the merged candidate against current main
- [ ] `tools/quality_gate.py --checks code` on the candidate
- [ ] Probe `r3-defects-no-row-reasons` exits 0 on the candidate

Not verified: no confirm round (round cap); confidence-review, rewrite-tournament, /sweep and the pre-merge mx-architect review are not run by a section controller; browser and slow tests not run for this kind (no display change).
