## Summary

P10-credit-os swarm loop sweep, kind 2 (refactoring), on top of the quality kind. Four find rounds over the six refactoring lenses; stop state **Blocked (round cap)**: round 4 still found new valid Low/Info rows, so only the validated Medium row was fixed.

- R-05 (Medium, money): the cash flow debt register no longer reads a malformed carrying figure (`1,0`, `1,2345`, `1.5,000`, `1,000.5,000`) as a different amount into the secured total; the total becomes the existing explicit gap. Stated-but-malformed figures still raise the "cannot be classified" and "repeats a row label" gaps; the read is anchored at the first stated figure and cannot backtrack (quadratic cost removed).

Register: `docs/sweeps/swarm-loop/runs/2026-12-02/P10/register.md` rows R-01..R-29 (19 owned valid, 1 fixed, 18 open Low/Info with before-measurements; 6 owner decisions; 3 cross-section). Report: `report.md` "Kind 2".

## Checklist (derived from the diff)

- [ ] `src/deploy_workflow/credit_os/cashflow.py` `CARRYING` / `CARRYING_STATED` / `stated_carrying` / `carrying_amount`: secured total for well-formed figures unchanged (`1,000`, `1000`, `250`, `1,000.5`, `1,000, maturing 2029`, `1,000.`, `0`, `0.00`)
- [ ] malformed figure in a secured row gives the existing gap (senior secured multiple `n.a.`), never a summed amount
- [ ] unclassified-row and repeated-label gaps still fire for a malformed stated figure
- [ ] `store.CARRYING` re-export now strict (no consumer found); `holds_carrying_value` unchanged
- [ ] Model sheet twin `model_handoff_delivery.py:415` (cross-section R-11) still reads the loose value: owner of that file to decide
- [ ] real-browser check of the Modules/Forecast senior secured multiple on a register with a malformed figure
- [ ] `tests/test_sweep_p10_carrying.py` (28 tests, hand-written expectations)

## Gates (on fc1a4ddcf)

| Command | Exit |
|---|---|
| own section tests + `tests/test_sweep_p10_*.py` (384 passed) | 0 |
| importer batch 1 (930 passed, 2 skipped) | 0 |
| importer batch 2 (322 passed; 2 root-only baseline reds B-1/B-2) | 1 |
| `uv run python tools/quality_gate.py --checks code --base 930f567` | 0 |
| `uv run python tools/quality_gate.py --checks imports` | 0 |
| probe `r1-defects-carrying-malformed` | 0 |

Diff 136 lines (cap 800).

Not verified: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update` and the pre-merge `mx-architect` review were not run in this cloud section session (coordinator steps); no real-browser or Impeccable check; slow suite and genuine CP-1 fixture (>300 s) not run; 18 structural rows remain open (round cap).

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01U8sRnCBsFQTvTiKBm89WGU
