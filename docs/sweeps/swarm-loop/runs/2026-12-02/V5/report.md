# V5-financial swarm loop sweep: report

Section `V5-financial`. Base `930f567249b07567f03f48ef0c69762736ffe98c`. Branch `claude/swarm-v5`.
Recorded start: 2026-12-02T20:36:33Z (8-hour wall clock ends 2026-12-03T04:36:33Z).
Environment: cloud container, Linux, Python 3.13.15, uv 0.12.5, runs as root.

## Baseline (untouched base)

| Command | Exit | Result |
|---|---|---|
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" <12 own tests>` | 0 | 376 passed (11 s) |
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" tests/test_financial_workflow.py tests/test_pdf_headers_and_compose.py` | 0 | 27 passed, 8 deselected (43 s) |
| `uv run python tools/quality_gate.py --checks code --base 930f567249b07567f03f48ef0c69762736ffe98c` | 0 | 0 findings, 0 changed files |
| `uv run python tools/quality_gate.py --checks imports` | 0 | 0 findings |

No baseline red; nothing registered at base.

## Kinds

### Quality: Blocked (round cap)

KIND_START `930f567` (no product change before the first fix). Answer key `features.csv` (45 features: 38 mapped, 6 untested, 1 excluded) and `tests.csv` (396 rows) committed in `0fc6c07b8` before any finder ran. Unmapped entry points: 0 (`financial_periods._id` is a written exclusion, V5-F19).

Rounds: 4 (round cap). Round 4 still produced new valid rows, so per the brief the validated High and Medium rows were fixed and regressed and the kind stops Blocked (round cap); no confirm round was run.

Counts (validator verdicts, not finder claims):
- valid: 22 rows (V5-Q01..Q22); new per round 5 / 9 / 1 / 7
- invalid: 2 (round 4: an optimization lead, a probe that did not finish); duplicate: 1 (round 3 balance-sheet tie -> V5-Q05)
- cross-section: 3 (V5-Q03 report_view import cycle; V5-Q06, V5-Q07 period_order TypeScript twin)
- needs-decision: 2 (V5-Q04, V5-Q05)
- fixed: 12 of 12 Medium rows (V5-Q09..Q14, V5-Q17..Q22), all test-only (no product code changed)
- open Low/Info (not fixed under the round-cap rule): V5-Q01, V5-Q02, V5-Q08, V5-Q15 (Low), V5-Q16 (Info)
- High: 0

Gates after the fixes (tree `63069a65b`):
| Command | Exit | Result |
|---|---|---|
| own tests + `tests/test_sweep_v5_*.py` (same markers) | 0 | 435 passed |
| importer tests | 0 | 27 passed, 8 deselected |
| `uv run python tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings in 12 changed files |
| PR size (`git diff --numstat KIND_START...HEAD`, RUN excluded) | 0 | 744 lines (cap 800) |
| each `probes/regress-V5-Qnn.probe` | 0 | every listed mutant KILLED (V5-Q10: 7/8, mutant 4 equivalent, exit 1 by design) |

Decisions for the owner:
- V5-Q04: widen the documented `statement_extract` `omitted` candidate rule so rows ending `1,234*`, `1,234-`, `1,234 €` or `( 567 )` are listed instead of vanishing?
- V5-Q05: does the CP-1 acceptance tie (ruling 2026-11-13, CFS opening + change = closing and balance-sheet assets = liabilities + equity, implemented in `deploy_workflow/owners/cpos_cp1_check.py`) also bind `deploy_vii` validation and readiness?

Cross-section findings (fix outside OWNED, not fixed here):
- V5-Q03: `deploy_vii.distressed_figures` cannot be imported first (cycle with `report_view._register_group_d`, `src/deploy_vii/report_view.py:3317-3328`).
- V5-Q06, V5-Q07: period labels `FY2025/26E` and `Dec 31 24` do not parse; the fix must land in `period_order.py` and its twin `web/src/utils/periodOrder.ts` plus `tests/fixtures/period-order-cases.json` together.

Evidence gaps: the slow test suite and the browser were not run; mutation probes run the own test set plus named existing files (not the whole suite); V5-Q10 mutant 4 equivalence is by construction under the current `statement_dimensions`.

Ledger lines:
V5-Q09 agent=mx-feature fix-rounds=1 gates-first-pass=y
V5-Q10 agent=mx-feature fix-rounds=1 gates-first-pass=y
V5-Q11 agent=mx-feature fix-rounds=1 gates-first-pass=y
V5-Q12 agent=mx-feature fix-rounds=1 gates-first-pass=y
V5-Q13 agent=mx-feature fix-rounds=1 gates-first-pass=y
V5-Q14 agent=mx-feature fix-rounds=1 gates-first-pass=y
V5-Q17 agent=mx-feature fix-rounds=1 gates-first-pass=y
V5-Q18 agent=mx-feature fix-rounds=1 gates-first-pass=y
V5-Q19 agent=mx-feature,mx-scaffold fix-rounds=2 gates-first-pass=y
V5-Q20 agent=mx-feature fix-rounds=1 gates-first-pass=y
V5-Q21 agent=mx-feature fix-rounds=1 gates-first-pass=y
V5-Q22 agent=mx-feature fix-rounds=2 gates-first-pass=y

Plain summary: the quality pass found no wrong figure in the owned financial modules. It found 22 issues: two ties that may need to bind (owner decision), a silent extraction drop (owner decision), parsing and import gaps that belong to other sections, small Low defects (negative zero, duplicate labels, CRLF verify, a PERIOD_END flow account, an unnamed id), and many places where the tests would not notice a broken money or period rule. All 12 Medium test gaps now have tests that kill the mutants that showed them.
