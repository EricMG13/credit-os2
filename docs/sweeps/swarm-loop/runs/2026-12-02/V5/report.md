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

### Refactoring: Blocked (PR size)

KIND_START `b4c4d1b33` (the quality kind's final tree). Four FIND rounds, then a confirm round after the fixes. The loop broke cleanly: round 4 (complexity, boundaries) returned 0 new and every lens had run. The kind stops Blocked (PR size) because six valid rows could not be fixed inside the 800-line cap (decisions D-R1 to D-R3 below). After the owner raised the per-kind cap to 1,200 lines (coordinator message, 2026-12-03; decision D-C1), the parked V5-R09 was fixed (`2af0a97b5`, 334 lines) and V5-R16 was tried again and parked (D-R4). Five valid Low/Info rows stay open, so the kind still stops Blocked (PR size). No commit went over the cap; nothing was reverted for size. No new find round was run.

Counts (validator verdicts):
- valid: 13 rows (V5-R01..R05, R07..R10, R14..R17); new per round 6 / 8 / 3 / 0, confirm 0 inside owned
- fixed: 8 (V5-R01, R02, R03, R04, R05, R07, R08, and V5-R09 after the cap was raised), plus V5-Q01 closed by V5-R04 (its root cause)
- open, not fixed for the PR-size cap: 5 (V5-R10, R14, R15, R16, R17; all Low or Info)
- needs-decision: 3 (V5-R06, R11, R12); cross-section: 2 (V5-R13, R18); invalid: 2 (round 3 report-header and period-prologue clones); duplicate: 2 (round 2 B5 -> V5-Q03; the confirm round's two finders hit one root cause)
- High: 0; Medium: 0 (one Medium from a fix review, V5-R02's leftover `source_citations` lookup, was fixed in round 2)

Before and after (owned files):
| Measurement | Before (KIND_START) | After (HEAD) |
|---|---|---|
| jscpd clones / duplicated lines | 8 / 78 | 4 / 35 |
| ruff-gate errors (`tools/ruff-gate.toml`) | 68 | 51 |
| C901/PLR0912/PLR0915 functions | 5 | 2 (canonical_audit, validate_downstream_review: V5-R10, R06) |
| `copy_abs().copy_negate()` copies | 9 | 1 (the helper) |
| "Unknown financial book" guard copies / bare `next()` book lookups | 5 / 11 | 1 / 0 |
| audit-basis prefix literal copies | 3 | 1 |
| dead currency clause | 2 | 0 |

Behaviour: V5-R09 (after the cap was raised) was compared parent vs commit by mx-precise (16 `canonical_gaps` calls on the workflow fixture and 24 direct variants) and mx-adversary (160 direct and 100 public adversarial cases: zero, `-0`, `0.00`, `None`, every status, reasons, notes, conflicting/shadowed/normalised sets, exception paths); all byte-identical, including `artifact_sha256`. Every earlier pure refactoring row was compared HEAD-parent vs commit on real fixtures and generated inputs (book_issues 7,784 books; identity checks 3,083 books and graphs; reconcile dumps byte-identical; 10 book-taking entry points byte-identical). Two intended behaviour changes, each a defect fix with a test that failed first: a known zero outflow is now an unsigned zero (V5-R04/Q01; JSON `"0"` not `"-0"`; 15 hash-derived `computation_id`s change for zero-outflow computations), and an unknown book id raises `ValueError("Unknown financial book: <id>")` instead of `StopIteration` on the `regs=`/`historical=` paths and `source_citations` (V5-R02).

Gates after the fixes (tree `2af0a97b5`, after V5-R09; the earlier tree `0c9e65ce8` gave 454 passed and 773 lines):
| Command | Exit | Result |
|---|---|---|
| own tests + `tests/test_sweep_v5_*.py` | 0 | 461 passed |
| importer tests | 0 | 27 passed, 8 deselected |
| `uv run python tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings in 36 changed files |
| `uv run python tools/quality_gate.py --checks imports` | 0 | 0 findings (at `0c9e65ce8`; V5-R09 adds only in-package imports) |
| PR size (`git diff --numstat b4c4d1b33...2af0a97b5`, RUN excluded) | 0 | 1,107 lines (cap 1,200 from 2026-12-03; 773 under the earlier 800 cap) |
| protected paths diff (`docs/reuse .importlinter tests/known-failures.txt pyproject.toml uv.lock web/package-lock.json`) | 0 | empty |

Decisions (controller, reversible; recorded, not waited on):
- D-R1: V5-R09 (`_calculation_gaps` split) parked: two attempts cost 596 and 330 lines. Patch kept outside the repo.
- D-R2: V5-R16 (unit-scale vocabulary) parked: 42 lines against 37 left, and the `model_interface` site sits in `_Tables.row`, whose existing PLR0913 enters gate scope when touched.
- D-R3: V5-R10, R14, R15, R17 not fixed: the 800-line cap was reached. V5-R14 (contracts/validation import cycle) was also judged poor value (~190 lines for an Info item with no failure).
- D-C1 (owner cap 1,200 lines, 2026-12-03): no High or Medium row was held back; V5-R09 resumed from its parked patch and fixed (334 lines, reviews PASS). 93 lines remain.
- D-R4: V5-R16 resumed and parked again. Its scale site is inside `_Tables.row`; removing `row()`'s sixth parameter (output-identical on four hashed outputs) moves the PLR0913 to `canonical_tables._row`, whose 14 call sites would take ~30 more lines on top of 89 (93 left). The optimization kind clears `row()`'s PLR0913 under its own budget (V5-O03), which makes V5-R16 small for a later PR.
- V5-R10, R15, R17 (Low) were not attempted in the remaining 93 lines: each needs its own review (money rows an mx-adversary pass) and the 8-hour window was kept for the optimization kind and the final-tree runs.
- V5-R02 round 2: the round-1 brief carved `source_citations` out (V5-R06); the controller ruled its unknown-book error belongs to V5-R02 and does not decide V5-R06.

Decisions for the owner:
- V5-R06: 14 public recompute validators (`validate_*`) have no caller, although `financial_reconciliation.py:886` says "Recompute before consuming a supplied artifact". Wire them into the consumers of supplied artifacts (feature work), or retire them and amend answer-key rows V5-F09/F28/F29/F31/F32/F37/F38/F39/F43? `source_citations` (V5-F36) is in the same position.
- V5-R11, V5-R12: adopt a rule against cross-module private imports (for example enable PLC2701)? Without it, the 15 importers of `financial_periods._id` and 24 owned-to-owned private imports stay as they are.

Cross-section findings:
- V5-R13: owned modules import `deploy_vii.model.periods` private internals; public names must be added in `model/periods.py`.
- V5-R18: `deploy_workflow/statement_compose._as_read` (line 698) still open-codes the outflow flip; it should call `deploy_vii.statement_validation.outflow_amount` (no visible text changes today).
- V5-Q03 gained evidence: `liquidity_series` also imports `report_view`; that edge is lazy on the `report_view` side.

Regression of the quality rows on the refactored tree: every `probes/regress-V5-Qnn.probe` exits 0 except V5-Q10, whose probe now stops at mutant 4 because V5-R05 deleted that mutant's (dead, equivalent) target; `probes/regress-V5-Q10-after-R05.probe`, a copy without mutant 4, exits 0 with 7/7 killed. Open-by-decision probes still exit 1 as expected (`r1dead-uncalled-validators`, `r1ledger-dead-validators` for V5-R06; `r5*-as-read-zero` for V5-R18).

Evidence gaps: no fixture carries `audit_basis_explanations`, so V5-R03 was characterised with `annual_warning` patched to return a real explanation; the probes for V5-R07 and V5-R08 match a fixed line number, so the whole-file ruff-gate run is the real AFTER; the slow suite and the browser were not run; CP-8 comparison of a retained run made before V5-R04 (old `"-0"` text and computation ids) was not exercised.

Ledger lines:
V5-R09 agent=mx-feature fix-rounds=1 gates-first-pass=y
V5-R01 agent=mx-feature fix-rounds=1 gates-first-pass=n
V5-R02 agent=mx-feature fix-rounds=2 gates-first-pass=n
V5-R03 agent=mx-feature fix-rounds=1 gates-first-pass=y
V5-R04 agent=mx-feature fix-rounds=1 gates-first-pass=y
V5-Q01 agent=mx-feature fix-rounds=1 gates-first-pass=y
V5-R05 agent=mx-feature fix-rounds=1 gates-first-pass=y
V5-R07 agent=mx-feature fix-rounds=1 gates-first-pass=y
V5-R08 agent=mx-feature fix-rounds=1 gates-first-pass=y

Plain summary: the refactoring pass removed most duplicated money logic in the owned financial modules. One outflow-sign helper replaces nine copies and fixes the stray "-0". One book-lookup helper replaces eleven copies and turns a crash into a clear error. One audit-basis warning helper replaces two copies. Three of the most complex functions (book and identity validation, and the calculation-gap builder) are split into ordered parts with identical output. A dead currency check is gone. Five further Low/Info clean-ups are valid but did not fit in the change limit, even after it was raised to 1,200 lines, and three need an owner decision.

### Optimization: Clean

KIND_START `738566800` (the refactoring kind's final tree, product code identical to `2af0a97b5`). The first optimization start `b9a357c45` was moved here because, under the raised cap, V5-R09 landed after it (decision D-O1); the round-1 probes are deterministic and were rerun on the moved start. Rounds: round 1 (all four lenses: work counts, test critical path, offline latency, memory; one measuring finder at a time), confirm 1 on the fixed tree (work counts, memory), confirm 2 on the final tree (test critical path, offline latency). Three rounds of the four allowed. Confirm 2 returned 0 new with every lens run, so the loop broke; every valid row is fixed or closed below the contract threshold, so the kind stops Clean.

Counts (validator verdicts):
- valid: 5 rows (V5-O01..O05); new per round 4 / 1 / 0
- fixed: 4 (V5-O01, O03, O04, O05); closed below the contract threshold: 1 (V5-O02, Info: a merged tree walk saves 5.5% of call events, under 15%)
- invalid, duplicate, cross-section, needs-decision: 0
- High: 0; Medium: 4 (all fixed). One fix review reopened a row on a Medium (V5-O04: its guard test failed after other tests in the same process); fixed in round 2.

Acceptance per CONTRACT §5 (deterministic dimension unless stated):
| Row | Measure | Before | After | Change | Score (I x C / R) |
|---|---|---|---|---|---|
| V5-O01 | `book_issues` runs for one review, small fixture / promoted_case validations of 1 distinct content | 4 / 200 | 1 / 1 | -75% / -99.5% | 5 x 3 / 4 = 3.75 |
| V5-O05 | `FinancialReview` parses, promoted_case (quality_ready_case) | 363 (156) | 95 (44) | -73.8% (-71.8%) | 5 x 2 / 4 = 2.5 |
| V5-O03 | duplicate-row guard list visits, 1,000 rows (trace events in `model_interface`) | 499,500 (2,487,500) | 0 (960,000) | quadratic -> linear | 5 x 2 / 3 = 3.33 |
| V5-O04 | stray live `Fact` objects at `Module` construction | 38,469 | 38 | -99.9% | 5 x 2 / 3 = 3.33 |
| V5-O04 | `canonical_tables` tracemalloc peak, median of 5 (IQR) | 308,121,689 B (217 B) | 190,311,727 B (538 B) | -38.2%, >> 2 x IQR | timed |
| all | `records()` generator calls, promoted_case | 2,205,700 | 1,484,922 | -32.7% (rest mostly in non-owned narrative and context_binding) | context |
| fixes together | `canonical_tables` wall clock on the captured args, median of 5 (IQR), KIND_START vs final | 4.020 s (0.15) | 2.880 s (0.12) | -28.4%, > 2 x IQR: meets the 10% latency bar | timed (context for the rows above) |
| fixes together | slowest section test (`test_financial_workflow::test_a_missing_basis_date_reads_null...`), median of 5 (IQR) | 32.25 s (0.67) | 28.20 s (0.73) | -12.6%: below the 15% test-path bar, not claimed | timed |
| lead, not registered | `Fact.model_copy` in `canonical_tables` (40.7k calls) | upper bound with copies free: about 6% | | below the 10% bar; no output-preserving change clears it | |

Output identity: every fix was compared parent vs commit by its reviewer on real fixtures with their own scripts (model_interface, canonical_tables, narrative projection, statement_history, historical_report, reconcile_periods, model_report and nine more entry points; quality_ready_case, promoted_case, sparse absent / not_applicable / partial / missing_q2 modes); every hash identical. Public signatures unchanged; two private signatures changed to clear an existing PLR0913 without noqa: `model_interface._Tables.row` (the `references` parameter folded into a private `_Optional(citations, fields)` evidence argument) and `canonical_tables._row` (`table, identity` -> one `key` tuple); `narrative_projection.py` (not owned) still calls `row()` with five positional arguments.

Shared state added (bounded, reviewed by mx-adversary): two `functools.lru_cache(maxsize=4)` caches in `financial_validation.py`, keyed on the exact JSON text the code already produced: `_validated` (the review checks) and `_parsed_review` (one shared parse of a frozen review). Exceptions are not cached; serialisation still runs per call. Adversary runs: 8 threads x 100 iterations with 6 distinct reviews over 4 slots, 0 errors; 25 nested contract types frozen with no mutable containers.

Gates after the fixes (tree `4bca74479`, product final):
| Command | Exit | Result |
|---|---|---|
| own tests + `tests/test_sweep_v5_*.py` | 0 | 472 passed |
| importer tests | 0 | 27 passed, 8 deselected |
| `uv run python tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings in 41 changed files |
| `--checks imports` / `--checks security` | 0 / 0 | 0 findings |
| `tests/test_repo_rules.py` | 0 | 33 passed |
| PR size (`git diff --numstat 738566800...HEAD`, RUN excluded) | 0 | 366 lines (cap 1,200) |
| protected paths diff | 0 | empty |

Decisions (controller, reversible): D-C1 and D-O1 above (cap raise; KIND_START moved after V5-R09); V5-O02 closed below threshold; V5-O05 accepted from the confirm round (the brief's loop counts a confirm-round finding as new work, so it was validated, fixed and reviewed like a round-1 row).

Evidence gaps: memory and latency were measured on one captured offline fixture (`quality_ready_case`); no real-size issuer pack is kept in the repo, so the retained size of the two caches at production size is estimated (about 5.35 x the review JSON per parsed entry, up to 4 entries) not measured; free-threaded Python was not run; wall-clock figures are context, not acceptance.

Ledger lines:
V5-O01 agent=mx-feature fix-rounds=1 gates-first-pass=y
V5-O03 agent=mx-feature fix-rounds=1 gates-first-pass=y
V5-O04 agent=mx-feature fix-rounds=2 gates-first-pass=y
V5-O05 agent=mx-feature fix-rounds=1 gates-first-pass=y

Plain summary: the optimization pass removed repeated work in the owned financial modules without changing any output. The financial review is now checked once per distinct content instead of up to 200 times, and parsed once instead of 363 times in the promoted case. The duplicate-row check in the model interface no longer slows down quadratically with table size. `canonical_tables` stops keeping 38,000 superseded facts alive, which cuts its peak memory by about 38%. Together they make `canonical_tables` about 28% faster on the captured fixture; the slowest section test is about 13% faster, short of the 15% bar for test-path claims.

## Final tree (run once, tree `4bca74479`)

| Command | Exit | Result |
|---|---|---|
| fast suite, 6 shards (`PYTEST_SHARD_INDEX=0..5 PYTEST_SHARD_TOTAL=6`, `-m "not live and not browser and not slow"`, `tests proof/test_launcher.py`, known failures deselected) | 0,1,1,0,1,1 | 16,061 passed, 14 skipped, 4 failed. All 4 failures also fail at BASE `930f567` in this container (root user: permission errors not raised; no IPv6): `test_update_library.py::test_update_library_preserves_prior_refusal_when_staging_cleanup_fails`, `test_update_library.py::test_remove_folder_handles_symlinks_files_and_propagates_errors`, `test_http_base.py::test_ipv6_uncompressed_bind_accepts_canonical_host_header`, `test_http_base.py::test_ipv6_server_serves_requests_and_keeps_class_address_family_af_inet`. Not new; not in `tests/known-failures.txt` (environment-specific). |
| section tests (own + sweep / importers) | 0 / 0 | 472 passed / 27 passed, 8 deselected |
| `tools/quality_gate.py --checks code`, `imports`, `security` (base `930f567`) | 0, 0, 0 | 0 findings |
| `tests/test_repo_rules.py` | 0 | 33 passed |
| `bash tools/gitleaks_tracked.sh` | not run | the `gitleaks` CLI is not installed in this container (`tests/test_gitleaks_tracked.py` skipped for the same reason) |
| protected paths diff (`docs/reuse .importlinter tests/known-failures.txt pyproject.toml uv.lock web/package-lock.json`) | 0 | empty |
| every probe in `probes/` (66) | see note | fixed-row probes exit 0; open-by-decision, cross-section, owner-decision and original mutation probes exit 1 as before; `regress-V5-Q10.probe` exits 1 by design (`regress-V5-Q10-after-R05` exits 0, 7/7 killed); `q4mut-audit-quality-gaps.probe` hit its 900 s timeout, as in quality round 4, where it was ruled invalid for not finishing (no row); `r2complexity-canonical-audit.probe` now exits 0 only because it is line-pinned and the function moved (whole-file ruff still shows C901 26 at `canonical_audit.py:551`: V5-R10 stays open); `r3ledger-report-header-stamp.probe` (an invalid round-3 finding) exits 0 |

Not verified (whole section): confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update`, the pre-merge review (`mx-architect`), `/code-review` and `/security-review` on a PR were not run (no PR is opened by this cloud section session; those skills run at the coordinator); the slow, live and browser suites were not run; gitleaks was not run (CLI absent); memory and latency were measured on one captured offline fixture only; no real-size issuer data was used; the 4 fast-suite failures were shown to fail at BASE in this container but not run on a non-root, IPv6-capable host.
