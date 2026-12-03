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

Stop state: **Blocked (PR size)**. Round 4 returned 0 new valid findings after every lens had run, so the find loop ended. FIX then reached 784 of the 800-line ceiling after 7 rows; the 5 remaining Info rows each need more than the 16 lines left, so they were not attempted. No commit was reverted (none crossed 800). The confirm round was not run because the kind is Blocked.

| Round | Lenses | Valid | New | Invalid | Duplicate | Cross-section |
|---|---|---|---|---|---|---|
| 1 | Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable | 6 | 6 | 1 | 2 | 0 |
| 2 | Complexity, Boundaries | 4 | 4 | 0 | 0 | 1 |
| 3 | Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable | 4 | 4 | 0 | 1 | 0 |
| 4 | Complexity, Boundaries | 0 | 0 | 3 | 1 | 0 |

Totals: valid 14, new 14, fixed 7. Rows 24 (P03-R-001..024).
- Fixed (one commit each, each starting with a failing `tests/test_sweep_p03_*.py`): P03-R-001 `27eef415d` (600-char clip on two CP-2D issue lines), P03-R-006 `a979a051c` (five "USD" defaults to `DEFAULT_CURRENCY`), P03-R-009 `7944a6a7e` (23 never-used parameter defaults removed), P03-R-018 `67fa86b3e` (CP-2D horizon text from `HORIZON_BOUNDS`), P03-R-003 `8d4c59cce` (one settled-module builder), P03-R-004 `8b6eaee36` (one submit guard for CP-2A/2D/L10), P03-R-005 `03b41872c` (one "Context refused: " literal).
- Open, not attempted (PR size): P03-R-011 (valuation_basis ruff findings, narrow), P03-R-012 (three E501 code lines), P03-R-016 (month arithmetic twice), P03-R-017 (`Decimal(1000000)` seven times), P03-R-019 (eight write-only fields).
- Deferred: P03-R-013 (cp2d `_runway`/`compose_bridge` complexity), P03-R-014 (10 PLR0913 on the retired chain); cross-section P03-R-010 (private cross-module imports, deploy_vii and financial_workflow).
- Decisions (owner): P03-R-002 (cp2e `_parsed` refusal wording has no oracle), P03-R-008 (cpdr dead dossier cluster: part of the Stage-c retired-chain decision), P03-R-015 (three "Period basis refused" prefixes; wording has no oracle).

After measurements (branch tip `03b41872c`): jscpd 4 clones / 40 duplicated lines (0.38%) / 300 tokens (baseline 10 / 116 / 730); ruff gate 39 (E501 25, PLR0913 13, PLR0911 1, PLR0915 0; baseline 42); imports gate exit 0. Size from KIND_START: 784 lines.

Gates (exit codes, branch tip `03b41872c`): section tests 0 (1287 passed, 1 skipped, 209 s); all `tests/test_sweep_p03_*.py` 0 (74 passed); `quality_gate.py --checks code --base 930f567` 0 (0 findings, 11 files); `--checks imports` 0; size check 0 (784); `git diff 930f567...HEAD -- docs/reuse .importlinter tests/known-failures.txt pyproject.toml uv.lock web/package-lock.json` empty. Regress: every fixed row's probe exits 0; open rows' probes exit 1 as expected; P03-R-007 (`r1dt-insufficient-category-literal`, invalid) exits 1 as recorded.
Reviews: mx-precise on every fix (spec and quality PASS, no High or Medium); mx-adversary on P03-R-004 (ordering; 21-scenario differential against the parent on a real `Execution`, byte-identical, no High or Medium). Lows recorded, not fixed: stale `cp2a._submit_step` name in a `cp2g.py:3091` docstring (not owned); `settle_one_step` repeats part of `cp1a.submit_one_step` (reuse would change a refusal text); two submit-guard tests check a state the real store cannot produce and one asserts its own fixture; `test_constant_text_unchanged` reads an attribute that exists only after the fix.

Ledger lines:
- P03-R-001 agent=mx-feature fix-rounds=0 gates-first-pass=y
- P03-R-006 agent=mx-feature fix-rounds=0 gates-first-pass=y
- P03-R-009 agent=mx-feature fix-rounds=0 gates-first-pass=n
- P03-R-018 agent=mx-feature fix-rounds=0 gates-first-pass=y
- P03-R-003 agent=mx-feature fix-rounds=0 gates-first-pass=y
- P03-R-004 agent=mx-feature fix-rounds=0 gates-first-pass=y
- P03-R-005 agent=mx-feature fix-rounds=0 gates-first-pass=n

Evidence gaps: no offline test drives the CP-2A, CP-2D or CP-L10 `submit` through a real `Execution` (the adversary's differential harness did, in scratch, with stand-in validators); the full fast suite runs once on the final tree (below); the R-005 refusal line was checked through the constant, not a refused-context run.
Plain summary: the refactoring loop found 14 valid issues, all Low or Info, and fixed 7 of them. That removed 6 of 10 code clones and 3 of 42 ruff-gate findings, and put several duplicated texts and defaults in one place, without changing any output. The other 5 tidy-ups did not fit inside the 800-line PR limit.

## Optimization kind

KIND_START `bb066dc49` (final refactored tree). Earlier baselines are void; every measurement below is taken on this tree, one finder measuring at a time with no concurrent suite.

Stop state: **Clean**. Round 1 ran all four lenses (one finder measuring at a time): 0 valid, 0 new, 1 invalid (P03-O-001, below floor). New was 0 and every lens had run, so the loop ended with nothing to fix. The confirm round (all four lenses on the paths round 1 did not measure) found no new candidate. No open High or Medium; no optimization was accepted, so no product change and no guard test in this kind.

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

## Final tree (branch tip `17e706eae`, base `930f567`)

| Check | Exit | Result |
|---|---|---|
| Section tests (4 files, `-m "not live and not browser and not slow"`) | 0 | 1287 passed, 1 skipped (`CPOS_RETAINED_DIRECT_RUN` not set), 166 s |
| `tests/test_sweep_p03_*.py` (7 files) | 0 | 74 passed |
| `quality_gate.py --checks code --base 930f567` | 0 | 0 findings, 11 changed files |
| `quality_gate.py --checks imports` | 0 | 0 findings |
| `quality_gate.py --checks security --base 930f567` | 0 | 0 findings |
| `tests/test_repo_rules.py` | 0 | 33 passed |
| Fast suite, 6 shards (`tests proof/test_launcher.py`, `tests/known-failures.txt` ids deselected) | 0,1,1,0,1,1 | 16,039 passed, 14 skipped, 4 failed; all 4 fail identically on base `930f567`, and again on rerun (sandbox: no IPv6, runs as root) |
| `bash tools/gitleaks_tracked.sh` | 127 | not available (gitleaks not installed in the cloud sandbox) |
| Protected-files diff (`docs/reuse .importlinter tests/known-failures.txt pyproject.toml uv.lock web/package-lock.json`) | 0 | empty |
| Size per kind | - | quality 0; refactoring 784 (ceiling 800); optimization 0 |
| RUN folder scan for home paths and secrets | 1 (no match) | none |

Environment failures, pre-existing on base, not caused by this branch: `tests/test_update_library.py::test_update_library_preserves_prior_refusal_when_staging_cleanup_fails`, `tests/test_update_library.py::test_remove_folder_handles_symlinks_files_and_propagates_errors`, `tests/test_http_base.py::test_ipv6_uncompressed_bind_accepts_canonical_host_header`, `tests/test_http_base.py::test_ipv6_server_serves_requests_and_keeps_class_address_family_af_inet`.

## Section summary

| Kind | Stop state | Valid | New | Fixed |
|---|---|---|---|---|
| quality | Blocked (round cap) | 14 | 14 | 0 |
| refactoring | Blocked (PR size) | 14 | 14 | 7 |
| optimization | Clean | 0 | 0 | 0 |

Product change: 7 behaviour-preserving refactoring commits in cp2a, cp2d, cp2e, cpl10 (each with a new `tests/test_sweep_p03_*.py` that failed first), 784 lines. No High or Medium finding in any kind. Decisions for the owner: P03-R-002, P03-R-008, P03-R-015, plus the pending Stage-c retired-chain decision that most open rows depend on. Cross-section: P03-Q-009 (research), P03-Q-019 (prompts), P03-R-010 (deploy_vii, financial_workflow). PR bodies: `pr-body-quality.md`, `pr-body-refactoring.md`, `pr-body-optimization.md`. No PR opened, nothing merged.

Plain summary: the owned CP-2 owner modules had no serious defects. Quality found 14 small issues, mostly missing tests on code only the retired chain uses, and the round cap left them unfixed. Refactoring removed duplicated code and defaults in 7 commits without changing any output, until the 800-line PR limit. Optimization found nothing worth changing, because the owned code costs almost nothing in any test or CP-OS path.

Not verified: confidence-review, rewrite-tournament, `/sweep` and the pre-merge review (`mx-architect`) were not run (cloud section controller; the coordinator runs them); GitHub reuse search not run (no new feature, tool or module was created); gitleaks (not installed); slow, live and browser tests; no offline test drives CP-2A/2D/L10 `submit` through a real `Execution`; `cpdr.check_records` and `valuation_basis` function-level cost; cloud loading of `.claude/commands/` (no `/advisor` run on this section's plan); the 1,000-loop bound was checked per probe by each finder and validator, not re-checked in one final pass.
