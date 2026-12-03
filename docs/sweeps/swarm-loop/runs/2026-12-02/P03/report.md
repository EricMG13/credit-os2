# P03-owners-cp2 swarm loop report

Section `P03-owners-cp2`. Base `930f567249b07567f03f48ef0c69762736ffe98c`. Branch `claude/swarm-p03`.
Start (UTC): 2026-12-02T20:36:57Z. Wall-clock limit: 2026-12-03T04:36:57Z.
Controller runs as a section controller (plans and dispatches; writes no product code).

## Baseline (untouched base)

Environment: cloud container, root user; `uv 0.12.5`; `uv sync --locked --group dev --extra work-pc`; `npm --prefix web ci`.

| Command | Exit | Result |
|---|---|---|
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" tests/test_cp4c_page_unit.py tests/test_owner_display_precision.py tests/test_cpos_launch.py tests/test_downside_follows_forward_model.py` | 0 | 1287 passed, 1 skipped (`test_cpos_launch.py:4462`, historical verification needs `CPOS_RETAINED_DIRECT_RUN`), 226 s |
| `uv run python tools/quality_gate.py --checks code --base 930f567249b07567f03f48ef0c69762736ffe98c` | 0 | 0 findings, 0 changed files |

Baseline reds: none. The one skip is an environment-gated historical check, not a red.
Note: the section suite takes about 226 s of its 300 s budget on this container.

## Quality kind

KIND_START `c29e98143` (after baseline). Answer key: `features.csv` (33 rows + appended corrections F22-C1, F25-C1, F22-C2), `tests.csv` (297 rows), commit `5bdbd9483`. Every entry point in the brief maps to a feature (F01-F32) or the written exclusion E01.

Stop state: **Blocked (round cap)**. Round 4 still returned 8 new valid findings. The contract at the cap fixes validated High and Medium only; no row was High or Medium, so no product code changed in this kind.

| Round | Lenses | Valid | New | Invalid | Cross-section |
|---|---|---|---|---|---|
| 1 | Execute, Inventory, Journeys, Hostile input | 2 | 2 | 5 | 0 |
| 2 | Data and ordering, Operations, Test strength | 2 | 2 | 4 | 1 |
| 3 | Execute, Inventory, Journeys, Hostile input | 2 | 2 | 2 | 1 |
| 4 | Data and ordering, Operations, Test strength | 8 | 8 | 2 | 0 |

Totals: valid 14, new 14, fixed 0. Rows 31 (P03-Q-001..031). Open after the kind: 14, all Low or Info, all on the retired OwnerWorkflow path except the page_unit and blank rows (whose checking functions are also reached only by the retired chain per the round-2 validator's call-graph walk): P03-Q-005, 006, 014, 015, 017, 020, 022, 024, 025, 026, 027, 028, 029, 031.
Cross-section (not fixed here): P03-Q-009 research (`research/brief.py:84` non-atomic `write_locked_brief`); P03-Q-019 prompts (`prompts/fence.py:72` `_DETECTION_FOLDS` misses « and ⪡).
Decisions: none raised as needs-decision. Context for the owner: every quality row on cp2a, cp2d, cp2e, cpl10, cpdr, cp0_attachments and valuation_basis sits on the retired chain whose removal is the pending Stage-c decision (`docs/rulings/2026-11-15-journal-chain-retired.md`).
Answer-key corrections appended (F22 and F25 left as written): F22-C1 (FX shock not netted by the hedge ratio), F25-C1 (F25 topics stale for the Python owner), F22-C2 (oracle for the FX share term).
Gates: no product change in this kind, so no fix gates ran; baseline gates above stand.
Evidence gaps: no finder built a real `Execution` store for cp2a/cp2d/cp2e/cpl10/cpdr submits (probes patch internals); G3/G4 flips judged by reading; the cpdr.py:501 resume sibling of P03-Q-022 read only.
Ledger lines: none (no fix).
Plain summary: four rounds and seven lenses found 14 valid issues, all Low or Info. The Low rows are missing tests on CP-2A/2D/2E/L10 arithmetic, a pending-step resume guard missing in CP-2E, a cubic regex in page_unit and non-ASCII digits in a CP-2A pattern; Info rows are number-format and name-check inconsistencies. The loop hit the round cap, so under the contract none were fixed.

## Refactoring kind

KIND_START `8d6044fdc`. Before measurements: `refactoring-baseline.md` (jscpd 10 clones / 116 duplicated lines (1.11%) / 730 tokens; ruff gate 42 findings: E501 26, PLR0913 14, PLR0911 1, PLR0915 1; imports gate exit 0).

Stop state: **Blocked (decision)** (restated 2026-12-03). Round 4 returned 0 new valid findings after every lens had run, so the find loop ended. FIX first stopped at 784 of the then 800-line ceiling after 7 rows (Blocked (PR size)). Under the owner's ruling of 2026-12-03 (per-kind cap 1,200 lines, relayed by the sweep coordinator) the 5 held-back rows were fixed, ending at 1,188 lines. Every valid row is now fixed except the three owner decisions (P03-R-002, P03-R-008, P03-R-015), so the kind is Blocked on those decisions. No confirm round was run: the kind had stopped and the ruling allows no new find round, so it cannot be Clean.

| Round | Lenses | Valid | New | Invalid | Duplicate | Cross-section |
|---|---|---|---|---|---|---|
| 1 | Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable | 6 | 6 | 1 | 2 | 0 |
| 2 | Complexity, Boundaries | 4 | 4 | 0 | 0 | 1 |
| 3 | Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable | 4 | 4 | 0 | 1 | 0 |
| 4 | Complexity, Boundaries | 0 | 0 | 3 | 1 | 0 |

Totals: valid 14, new 14, fixed 12 (the 7 first-pass fixes plus the 5 held-back rows). Rows 24 (P03-R-001..024).
- Fixed (one commit each, each starting with a failing `tests/test_sweep_p03_*.py`): P03-R-001 `27eef415d` (600-char clip on two CP-2D issue lines), P03-R-006 `a979a051c` (five "USD" defaults to `DEFAULT_CURRENCY`), P03-R-009 `7944a6a7e` (23 never-used parameter defaults removed), P03-R-018 `67fa86b3e` (CP-2D horizon text from `HORIZON_BOUNDS`), P03-R-003 `8d4c59cce` (one settled-module builder), P03-R-004 `8b6eaee36` (one submit guard for CP-2A/2D/L10), P03-R-005 `03b41872c` (one "Context refused: " literal).
- Fixed after the cap ruling (one commit each, each starting with a failing test): P03-R-012 `e6ddebabc` (three over-long code lines rewrapped, values AST-identical), P03-R-011 `e612902e3` (valuation_basis: `_median_selection` redundant parameter dropped, four strings split; 11 -> 6 findings in the two files without suppressions), P03-R-017 `b931ea9f0` (the MILLIONS scale read from `deploy_vii.financial_contracts.STATEMENT_UNIT_FACTORS`), P03-R-016 `73e1a7718` (one calendar-month `add_months` in period_basis; `cp2d.add_months` and `valuation_basis.window_start` kept), P03-R-019 `35c6ef5f2` + fix round `68e12305b` (eight write-only fields removed; `PeriodBasis.q4_start` kept). The P03-R-019 review found a High defect the row had introduced: `cpl10.py:743` still passed the removed `copied_from_cp1` field, so CP-L10 `change_screen` would raise `TypeError` on every TL10.2 topic row. Fix round 1 stopped the write; the reviewer then confirmed CP-L10 output identical to base and `mypy src` errors identical to base.
- Deferred: P03-R-013 (cp2d `_runway`/`compose_bridge` complexity), P03-R-014 (10 PLR0913 on the retired chain); cross-section P03-R-010 (private cross-module imports, deploy_vii and financial_workflow).
- Decisions (owner): P03-R-002 (cp2e `_parsed` refusal wording has no oracle), P03-R-008 (cpdr dead dossier cluster: part of the Stage-c retired-chain decision), P03-R-015 (three "Period basis refused" prefixes; wording has no oracle).

After measurements: at `03b41872c` (first pass) jscpd 4 clones / 40 duplicated lines (0.38%) / 300 tokens (baseline 10 / 116 / 730), ruff gate 39; at `35c6ef5f2` (after the held-back rows) jscpd 4 clones / 40 lines (0.38%), ruff gate 27 (E501 18, PLR0913 8, PLR0911 1; baseline 42). Four `# noqa: PLR0913` with stated reasons sit on pre-existing over-long signatures that edits pulled into the gate's scope (`cp2d._schedule`, `valuation_basis.select_basis`, `cp2a._Composer.number`, `cp2d._num`), so without suppressions the count is 31. Imports gate exit 0. Size from KIND_START: 1,188 lines (cap 1,200).

Gates (exit codes): at `03b41872c` section tests 0 (1287 passed, 1 skipped), `tests/test_sweep_p03_*.py` 0 (74 passed), code gate 0, imports gate 0, size 784; at `68e12305b` section tests 0 (1287 passed, 1 skipped), `tests/test_sweep_p03_*.py` 0 (88 passed), `quality_gate.py --checks code --base 930f567` 0 (0 findings, 19 files), `--checks imports --base 930f567` 0, size 1,188 (exit 0 under 1,200); protected-files diff empty. Regress: every fixed row's probe exits 0 except where the agreed target is non-zero (P03-R-011 5 left, P03-R-012 docstring/comment lines left, P03-R-019 `q4_start` kept); P03-R-007 (invalid) exits 1 as recorded.
Reviews: mx-precise on every fix (spec and quality PASS, no High or Medium); mx-adversary on P03-R-004 (ordering; 21-scenario differential against the parent on a real `Execution`, byte-identical, no High or Medium). Lows recorded, not fixed: stale `cp2a._submit_step` name in a `cp2g.py:3091` docstring (not owned); `settle_one_step` repeats part of `cp1a.submit_one_step` (reuse would change a refusal text); two submit-guard tests check a state the real store cannot produce and one asserts its own fixture; `test_constant_text_unchanged` reads an attribute that exists only after the fix. Held-back rows: mx-precise on all five (four PASS; P03-R-019 High, reopened, fixed in one round, re-review PASS); mx-adversary on P03-R-017 (money: scale value, type, exponent, hash, serialised facts and 305 differential cases identical; no High or Medium). Further Lows, not fixed: the `noqa` on `cp2a._Composer.number` lowers deferred P03-R-014's probe count with no code change; `cp2d.add_months` is now an implicit re-export (strict mypy rejects importing it from cp2d; no caller does); some new tests assert Python behaviour or markers no longer in the source, and the R-016 grid samples every sixth case; no offline test runs CP-L10 `change_screen` end to end (the defect's escape route).

Ledger lines:
- P03-R-001 agent=mx-feature fix-rounds=0 gates-first-pass=y
- P03-R-006 agent=mx-feature fix-rounds=0 gates-first-pass=y
- P03-R-009 agent=mx-feature fix-rounds=0 gates-first-pass=n
- P03-R-018 agent=mx-feature fix-rounds=0 gates-first-pass=y
- P03-R-003 agent=mx-feature fix-rounds=0 gates-first-pass=y
- P03-R-004 agent=mx-feature fix-rounds=0 gates-first-pass=y
- P03-R-005 agent=mx-feature fix-rounds=0 gates-first-pass=n
- P03-R-012 agent=mx-feature fix-rounds=0 gates-first-pass=y
- P03-R-011 agent=mx-feature fix-rounds=0 gates-first-pass=n
- P03-R-017 agent=mx-feature fix-rounds=0 gates-first-pass=n
- P03-R-016 agent=mx-feature fix-rounds=0 gates-first-pass=n
- P03-R-019 agent=mx-feature fix-rounds=1 gates-first-pass=n

Evidence gaps: no offline test drives the CP-2A, CP-2D or CP-L10 `submit` through a real `Execution` (the adversary's differential harness did, in scratch, with stand-in validators); the full fast suite runs once on the final tree (below); the R-005 refusal line was checked through the constant, not a refused-context run.
Plain summary: the refactoring loop found 14 valid issues, all Low or Info, and fixed all 12 that need no owner decision, without changing any output. Duplicated code fell from 10 clones to 4 and ruff-gate findings from 42 to 27. One fix (P03-R-019) at first broke CP-L10's topic rows; the review caught it and one fix round repaired it. Three rows wait on the owner's wording and retired-chain decisions.

## Optimization kind

KIND_START `bb066dc49` (final refactored tree). Earlier baselines are void; every measurement below is taken on this tree, one finder measuring at a time with no concurrent suite.

Stop state: **Clean**. Round 1 ran all four lenses (one finder measuring at a time): 0 valid, 0 new, 1 invalid (P03-O-001, below floor). New was 0 and every lens had run, so the loop ended with nothing to fix. The confirm round (all four lenses on the paths round 1 did not measure) found no new candidate. No open High or Medium; no optimization was accepted, so no product change and no guard test in this kind. Note (2026-12-03): the held-back refactoring rows landed after this kind's measurements, on the refactoring kind's budget; the optimization measurements were taken on `bb066dc49` and were not repeated on the later tree (no new find round under the ruling). The later changes are behaviour-preserving tidy-ups with no new loop or call on a hot path.

| Round | Lenses | Valid | New | Invalid |
|---|---|---|---|---|
| 1 | Test critical path, Offline latency, Memory, Deterministic work counts | 0 | 0 | 1 |
| confirm | same four, unmeasured paths | 0 | 0 | 0 |

Totals: valid 0, new 0, fixed 0. Rows 1 (P03-O-001, invalid: `cp2e._materialise` makes 137 `replace` calls for 71 cells; a trial patch gives 66 with identical tables over 6 fixture variants, but cp2e is reached only by the retired OwnerWorkflow chain and `compute` is about 0.5% of its importer tests; score 1 x 3 / 2 = 1.5 < 2.0).
Measurements (single cProfile per selection unless stated; no candidate reached the K=5 timed protocol):
- Test critical path: the 25 slowest section tests are all `tests/test_cpos_launch.py` (1.7-3.4 s); owned self time in the slowest is about 0.25%; across 10 further importer test files and 5 `test_cpos_launch.py` selections it is at most 0.03%.
- Offline latency: owned functions take about 20 ms over 147 tests; `page_unit.page_unit_issue` (the one per-item owned call on a CP-OS path, `cp4c.py:958`) is linear, about 0.22 us per byte (0.03 ms at 141 B, 15.5 ms at 70 KB).
- Memory: no module-level cache or growing list in the 11 owned files; retained heap after 800 repeated rounds of `cp2e.compute` and `page_unit_issue` about 5.6 KB; peaks 4.7 KB and 70 KB, freed on return.
- Work counts: only P03-O-001 above.
Evidence gaps: `cpdr.check_records` (memoised in `host.py`) and `valuation_basis` function-level cost were not measured (no offline test calls them); live provider runs not measured; 1136 of 1141 `test_cpos_launch.py` tests not profiled individually.
Ledger lines: none (no fix).
Plain summary: the owned modules spend almost no time or memory in any test or CP-OS path, so there was nothing worth optimising. The one measurable saving is in code only the retired chain reaches.

## Final tree (re-run 2026-12-03 on `68e12305b`; `7cfdced81` adds evidence files only)

The first final-tree run on `17e706eae` (before the cap ruling) gave the same results as below for every check it shares (section tests 1287 passed 1 skipped; 16,039 passed, 14 skipped, the same 4 base failures in the shards).

| Check | Exit | Result |
|---|---|---|
| Section tests (4 files, `-m "not live and not browser and not slow"`), at `68e12305b` | 0 | 1287 passed, 1 skipped (`CPOS_RETAINED_DIRECT_RUN` not set) |
| `tests/test_sweep_p03_*.py` (12 files), at `68e12305b` | 0 | 88 passed |
| `quality_gate.py --checks code --base 930f567` | 0 | 0 findings, 19 files |
| `quality_gate.py --checks imports --base 930f567` | 0 | 0 findings |
| `quality_gate.py --checks security --base 930f567` | 0 | 0 findings |
| `tests/test_repo_rules.py` | 0 | 33 passed |
| Fast suite, 6 shards (`tests proof/test_launcher.py`, `tests/known-failures.txt` ids deselected) | 0,1,1,0,1,1 | 16,053 passed, 14 skipped, 4 failed; all 4 fail identically on base `930f567` and again on rerun (sandbox: no IPv6, runs as root) |
| `bash tools/gitleaks_tracked.sh` | 127 | not available (gitleaks not installed in the cloud sandbox) |
| Protected-files diff (`docs/reuse .importlinter tests/known-failures.txt pyproject.toml uv.lock web/package-lock.json`) | 0 | empty |
| Size per kind | - | quality 0; refactoring 1,188 (cap 1,200); optimization 0 of its own |
| RUN folder scan for home paths and secrets | 1 (no match) | none |

Environment failures, pre-existing on base, not caused by this branch: `tests/test_update_library.py::test_update_library_preserves_prior_refusal_when_staging_cleanup_fails`, `tests/test_update_library.py::test_remove_folder_handles_symlinks_files_and_propagates_errors`, `tests/test_http_base.py::test_ipv6_uncompressed_bind_accepts_canonical_host_header`, `tests/test_http_base.py::test_ipv6_server_serves_requests_and_keeps_class_address_family_af_inet`.

## Section summary

| Kind | Stop state | Valid | New | Fixed |
|---|---|---|---|---|
| quality | Blocked (round cap) | 14 | 14 | 0 |
| refactoring | Blocked (decision) | 14 | 14 | 12 |
| optimization | Clean | 0 | 0 | 0 |

Product change: 13 behaviour-preserving refactoring commits (12 rows plus one fix round) in cp2a, cp2d, cp2e, cpl10, period_basis and valuation_basis, each starting from a new `tests/test_sweep_p03_*.py` that failed first; 1,188 lines under the owner's 1,200-line cap (2026-12-03). One High was found and fixed inside the sweep (P03-R-019 broke CP-L10 topic rows; fix round `68e12305b`); no High or Medium finding is open in any kind. Decisions for the owner: P03-R-002, P03-R-008, P03-R-015, plus the pending Stage-c retired-chain decision that most open quality rows depend on. Cross-section: P03-Q-009 (research), P03-Q-019 (prompts), P03-R-010 (deploy_vii, financial_workflow). PR bodies: `pr-body-quality.md`, `pr-body-refactoring.md`, `pr-body-optimization.md`. No PR opened, nothing merged.

Plain summary: the owned CP-2 owner modules had no serious defects. Quality found 14 small issues, mostly missing tests on code only the retired chain uses, and the round cap left them unfixed. Refactoring removed duplicated code, defaults and unused fields in 12 rows without changing any output; one of those changes briefly broke CP-L10 and was repaired after review. Optimization found nothing worth changing, because the owned code costs almost nothing in any test or CP-OS path.

Not verified: no offline test runs CP-L10 `change_screen` end to end (a reviewer did in scratch); the optimization measurements predate the held-back refactoring rows; confidence-review, rewrite-tournament, `/sweep` and the pre-merge review (`mx-architect`) were not run (cloud section controller; the coordinator runs them); GitHub reuse search not run (no new feature, tool or module was created); gitleaks (not installed); slow, live and browser tests; no offline test drives CP-2A/2D/L10 `submit` through a real `Execution`; `cpdr.check_records` and `valuation_basis` function-level cost; cloud loading of `.claude/commands/` (no `/advisor` run on this section's plan); the 1,000-loop bound was checked per probe by each finder and validator, not re-checked in one final pass.
