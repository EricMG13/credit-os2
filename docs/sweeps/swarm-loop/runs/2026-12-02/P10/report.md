# P10-credit-os swarm loop sweep report

Section: `P10-credit-os`. Base: `930f567249b07567f03f48ef0c69762736ffe98c`. Branch: `claude/swarm-p10` (accepted by the cloud as named).
Start (recorded): 2026-12-02T20:12:57Z. Controller ran on Opus.

## Setup

- `uv` in the container was 0.11.32; the repo pins `==0.12.5`. Installed uv 0.12.5 into the container tool path (no repo change).
- `uv sync --locked --group dev --extra work-pc`: exit 0. `npm --prefix web ci`: exit 0.

## Baseline (untouched base)

| Command | Exit | Result |
|---|---|---|
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" <7 own tests>` | 0 | 298 passed, 8 deselected (59 s) |
| `timeout 300 uv run pytest ... <importer batch 1: model/test_loop .. test_library_nonfinite_run_files>` | 0 | 930 passed, 2 skipped (33 s; skips: permissions not enforced for root) |
| `timeout 300 uv run pytest ... <importer batch 2: test_library_publication_round_three .. test_update_library>` | 1 | 2 failed, 322 passed (9 s) |
| `uv run python tools/quality_gate.py --checks code --base 930f567249b07567f03f48ef0c69762736ffe98c` | 0 | 0 findings, 0 changed files |

Baseline reds (registered as B-1, B-2, status platform-only): both in `tests/test_update_library.py`, an importer test outside OWNED; they rely on file-permission errors, which the cloud container (uid 0) does not raise.

## Kind 1: quality — Blocked (round cap)

KIND_START `053e02e29` (answer key commit). Answer key: `features.csv` 39 features (37 mapped, 2 written exclusions), `tests.csv` 333 rows (238 not-run, 95 N/A with reasons). Every listed entry point maps to a feature or an exclusion (unmapped entry points: 0).

Stop state: **Blocked (round cap)**. Round 4 still returned new valid findings (Q-31, Q-34, Q-35 valid Low; Q-33 needs-decision), so per the contract the validated High and Medium rows were fixed and regressed and no confirm round was run. There were no High findings.

Counts (validator rulings, 4 rounds): valid 27 (owned 25, cross-section 2), needs-decision 4, invalid 5, duplicate 1 (D8 -> Q-04). New per round: 12, 9, 6, 4. Fixed: 10 (all 10 owned Medium rows). Open: 15 Low/Info owned rows plus 2 cross-section rows; 4 decision rows.
Agents (exact): 1 mx-advisor (plan critique), 1 mx-feature answer-key builder, 14 mx-feature finders, 4 mx-precise validators, 5 mx-feature fixers, 5 mx-precise fix reviews, 4 mx-adversary fix reviews: 34 agent runs.

Fixed rows (commit; first-pass gates):
- Q-01 `e809c7501` transport refuses a JSON number that overflows to infinity before any tool runs.
- Q-05 `6c0d4f3c3` `PLAIN_AMOUNT` uses the launcher's thousands grouping (malformed `1,0` no longer read as 10).
- Q-06 `19ec2d4c5` evidence reads check records through the bounded, non-blocking reader (no FIFO hang).
- Q-07 `a7867e835` evidence refuses a linked `live/` or `requests/<module>/` folder and names it.
- Q-08 `bae92f607` evidence names a deeply nested run JSON file instead of raising (library build continues).
- Q-10 `ce8fe99cb` setup refuses a model directory that contains the run store.
- Q-22 `0eba45b8f` tests pin earnings delta arithmetic (test-only).
- Q-24 `096d5416d` tests pin the `Not supplied: <reason>` requirement (test-only).
- Q-25 `f31605974` every Period chart table checks value cells and one unit across stated rows (residual: per-heading unit rule is an owner decision).
- Q-30 `82b8e0dde` cash flow source cells read minus-signed negatives (CP-1 is instructed to write them; retained CP-1 fixtures use them).

Ledger lines:
```
Q-01 agent=mx-feature fix-rounds=1 gates-first-pass=n
Q-05 agent=mx-feature fix-rounds=1 gates-first-pass=y
Q-06 agent=mx-feature fix-rounds=1 gates-first-pass=y
Q-07 agent=mx-feature fix-rounds=1 gates-first-pass=y
Q-08 agent=mx-feature fix-rounds=1 gates-first-pass=n
Q-10 agent=mx-feature fix-rounds=1 gates-first-pass=y
Q-22 agent=mx-feature fix-rounds=1 gates-first-pass=n
Q-24 agent=mx-feature fix-rounds=1 gates-first-pass=n
Q-25 agent=mx-feature fix-rounds=1 gates-first-pass=y
Q-30 agent=mx-feature fix-rounds=1 gates-first-pass=n
```
(First-pass failures were all ruff format / E501 / UP031 in the new code, fixed before commit.)

Reviews: each fix had one mx-precise review; Q-01, Q-05, Q-06, Q-07, Q-10, Q-25, Q-30 also had mx-adversary (money units, exact amounts, spend counters, trust boundaries). No High or Medium finding was raised on any fix, so no fix round reopened. Lows noted by reviewers (not fixed, kind at round cap): Q-07 check-then-open race between `leaves_run` and the open (a full fix is `openat`/`O_NOFOLLOW` per component in `source.regular_chunks`); a `requests/` link that stays inside the run drops that module's script checks silently; unreadable check records collide on one key so only the first is named; the `requests`-outside guard is not pinned by a test; Q-30 test compares `exact` numerically rather than as the written string; Q-24 test uses header `EBITDA` instead of `Adjusted EBITDA`; Q-25 builds its values list twice and its docstring describes only fixed tables; `_finite_json_float` duplicates `source._finite_float`; `test_an_all_gap_period_table_is_drawn_as_before` (Q-25 test) asserts an all-gap table is drawn, which a Q-26 fix would have to change; several malformed `PLAIN_AMOUNT` mutants (`1234,567`, `1,2345`, `1,234.`, `,123`) survive the new tests; docs/rulings/2026-11-13-cp1-deploy-v-method-and-acceptance-check.md:30-33 ('the money charts ... are in the money unit') may already settle the Q-25 per-heading residual for liquidity and debt maturities.

Review-noted candidates outside the find loop (unvalidated, pre-existing at base, not in the register): `evidence.run_calls` writes one issue per malformed `calls.jsonl` line with no cap (4 MiB of bad lines gave about 2.1 million issues and +251 MiB peak memory; reviewer suggests Medium); `cashflow.source_cell` drops the stated reason of a `Not supplied: <reason>` CP-1 cell ("source cell is not a number").

Regress on `f31605974` (all fixes in):
| Command | Exit | Result |
|---|---|---|
| own tests + `tests/test_sweep_p10_*.py` | 0 | 356 passed, 8 deselected |
| importer batch 1 | 0 | 930 passed, 2 skipped |
| importer batch 2 | 1 | 2 failed (B-1, B-2 platform-only), 322 passed |
| `quality_gate.py --checks code --base 930f567` | 0 | 0 findings, 14 files, 676 lines in scope |
| `quality_gate.py --checks imports` | 0 | 0 findings |
| all 42 probes | - | 15 exit 0 (every fixed row's probe and the pass-records); 27 exit 1, each mapped to an open Low/Info, decision, not-a-defect or cross-section row, or a stated residual (Q-24 probe's static regex cannot match; Q-25 per-heading unit; Q-26 all-gap table) |

Size: 528 changed lines (limit 800) outside RUN and lock files.

Cross-section findings (not fixed here): web Net debt tile (`web/src/pages/connected/report/leads/foundation/foundationData.ts:847-899`, `netDebtGeometry.ts:250-255`) reads `Chart data: leverage` straight from the handoff and appends `x` to every value, so a leverage table the store now refuses (Q-25) is still shown, under the wrong unit (mx-adversary M-1, reproduced in a scratch vitest, Medium, web section); web `coverageMath.ts:20-21` describes its pattern as the service's `PLAIN_AMOUNT` but keeps the old loose pattern on paths without the service's `at` check (model.ts:105,186,651,662; cohort.ts:194,211); leading-zero groups (`0,500`) are read as 500 by the store and launcher but 0.5 by the web `visualData.amount` (needs a cross-section decision). Q-27 and Q-28 (web/src: Forecast header/breaks and Overview stress row draw Python `display` verbatim instead of `displayNumber(exact)`, so redo-review A-1/A-2 are not applied there). Twins of Q-01..Q-04 in `src/deploy_workflow/workflow.py` `serve_json_lines` (non-finite numbers, character-counted line limit, unlogged catch-all).

Decisions for the owner:
- Q-12: hide a recorded rerun/supersedes link whose target is another issuer's run?
- Q-15: conflicting Document dates for one file: keep first-wins (as documented) or show no date plus an issue?
- Q-20: should local audit receipts be free of absolute local paths (name an OSError by kind)?
- Q-33: amend `tests/test_credit_os_store.py:2056-2060` so a history-limit breach is reported as kind `limit` (answer key F-32), or keep `file`?
- Q-22 note: negative-base growth in the earnings delta: answer key F-17 says `delta / |prior|`, code returns missing with `NEGATIVE_DENOMINATOR`; no ruling found.
- Q-25 residual: should each Period chart heading carry a fixed unit (leverage and interest cover in `x`, liquidity and debt maturities in the money unit, as the launcher does)?

Evidence gaps: no browser or Impeccable check was run in this cloud session; Q-25 (Modules charts), Q-30 (Forecast grid history) and Q-10/Q-01 (none visible) — the visible ones need the real-browser check before completion. Rows needing the genuine CP-1 fixture (over 300 s: read/submit caps at 17/16, receipt tamper cases, `_verify_*`) stayed blocked. Slow tests were not run.

## Kind 2: refactoring — Blocked (round cap)

KIND_START `d48149c20` (quality report commit; tree identical to the quality kind's final tree). Lenses: Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable, Complexity, Boundaries; all six ran (rounds 1 and 3: the first four; rounds 2 and 4: Complexity and Boundaries, so no lens repeated in consecutive rounds).

Stop state: **Blocked (round cap)**. Round 4 still returned new valid rows (R-26 Low, R-27 Info), so per the contract only the validated High and Medium rows were fixed and regressed and no confirm round was run. There were no High rows; the one owned Medium row (R-05, a money defect) is fixed. No refactoring row is final with a before/after pair except R-05 (behaviour row).

Counts (validator rulings, 4 rounds): valid 22 (owned 19, cross-section 3: R-11, R-28, R-29), needs-decision 6 (R-06, R-07, R-09, R-10, R-12, R-25), invalid 1 (R-22), duplicate 2 (two finder rows for R-01; r3 ledger F2 = r3 dup F1+F2). New per round: 10 (+1 cross-section), 6, 7, 2 (+2 cross-section). Fixed: 1 (R-05). Open: 18 owned Low/Info valid rows (R-01, R-02, R-03, R-04, R-08, R-13, R-14, R-15, R-16, R-17, R-18, R-19, R-20, R-21, R-23, R-24, R-26, R-27), each with its before-measurement in the register.
Agents (exact): 12 mx-feature finders, 4 mx-precise validators, 2 mx-feature fixers (R-05 rounds 1 and 2), 2 mx-precise fix reviews, 2 mx-adversary fix reviews: 22 agent runs.

Before-measurements (kind start, OWNED): `uv run ruff check --config tools/ruff-gate.toml <OWNED>` 32 errors (one validator measured 31); `node web/node_modules/jscpd/run-jscpd.js --threshold 3 --format python <OWNED>` 1 clone (14 lines); jscpd `--min-lines 5 --min-tokens 40` 7 clones / 54 lines; `quality_gate.py --checks imports` 0 findings. After (fc1a4ddcf): ruff-gate 32, jscpd 1 clone, imports 0 — unchanged, as no structural row was fixed.

Fixed row:
- R-05 `b1822fc25` + `fc1a4ddcf` cash flow debt register: a malformed carrying figure (`1,0`, `1,2345`, `1,,000`, `12,34,567`, `1.5,000`, `1,000.5,000`) is no longer read as a different amount into the secured total; the secured total becomes the existing explicit gap (senior secured multiple drawn `n.a.`). A malformed but stated figure still raises the "cannot be classified" and "repeats a row label" gaps (loose detector `CARRYING_STATED` kept for detection, strict `CARRYING` read anchored at the first stated figure, atomic so it cannot backtrack). Round 1 was reopened by both reviewers (Medium: lost gaps for unclassified/repeated rows, backtracking to a shorter number, fall-through to a later prior-year figure; Low: quadratic cost, 1,000 long rows 14.8 s); round 2 fixed all of them (0.2 s) and both re-reviews passed with no High/Medium.

Ledger lines:
```
R-05 agent=mx-feature fix-rounds=2 gates-first-pass=y
```

Regress on `fc1a4ddcf`:
| Command | Exit | Result |
|---|---|---|
| own tests + `tests/test_sweep_p10_*.py` | 0 | 384 passed, 8 deselected (fixer and both reviewers) |
| importer batch 1 | 0 | 930 passed, 2 skipped |
| importer batch 2 | 1 | 2 failed (B-1, B-2 platform-only), 322 passed |
| `quality_gate.py --checks code --base 930f567` | 0 | 0 findings, 15 files, 866 lines in scope |
| `quality_gate.py --checks imports` | 0 | 0 findings |
| all 71 probes | - | 16 exit 0 (the 15 quality pass-records and R-05); 55 exit 1, each mapped to an open, decision, not-a-defect or cross-section row; identical to the run on `b1822fc25` |

Size: 136 changed lines (limit 800) outside RUN and lock files.

Cross-section findings: R-11 `model_handoff_delivery.py:415` twin `CARRYING` (Medium): the library and the Model sheet now agree on well-formed figures and on the unclassified/repeated gaps but disagree on a malformed figure in a secured row (library gap, Model sheet sums the loose value); R-28 19 private names imported across modules from P10 modules by `owner_workflow.py:87`, `owners/cp1a.py:23`, `owners/cpdr.py:48`, `owners/cp1b.py:40-41`; R-29 `owner_workflow.py:2480-2505` near-verbatim twin of `publish_model`'s failed-publication handling.

Decisions for the owner:
- R-06: should library tables draw an escaped pipe `\|` in a handoff table cell as `|` (as the launcher and cash flow do) or as the written `\|`?
- R-07: retire the curated `catalog.json` pin keys (period/scope/call/basis/visual; answer key F-37 lists them) or keep them as re-pinning configuration?
- R-09: retire `earnings.build_earnings_delta` (no caller; F-18) or keep it; its docstring cites a missing `tests/test_earnings.py` either way.
- R-10: retire `_column_periods`/`_matching` (test-only callers; F-14) and retarget those tests?
- R-12: split the sealed-receipt verifier `_verify` (C901 58, 159 statements; 39 `identity_mismatch` refusals none of which a fast test pins) in a dedicated PR with a faster fixture and per-branch tamper tests, or defer?
- R-25: keep `store.py` as the compatibility surface for the 187 re-exported names nothing uses, or narrow `__all__` to the 39 used names in its own PR?

Review-noted candidates outside the find loop (unvalidated, not in the register): a `carrying` cell whose first figure is not directly after the word (`carrying value 1,000 (FY2023 carrying 900)`, `carrying $1,000 …`, `Carrying 1,000 …`) sums the later prior-year figure — identical at base and in the Model sheet twin (mx-adversary Low, period preservation); `secured_debt` sums under default `Decimal` precision while the Model sheet uses its `CONTEXT` (unrealistic magnitudes); a Windows junction in `evidence.py:297/300` parent checks (is_symlink only).

Evidence gaps: R-05 is visible (Modules/Forecast senior secured multiple) and has no real-browser check in this cloud session; slow tests and the genuine CP-1 fixture (>300 s) were not run; R-12 and R-13 pinning claims rest on validator mutation runs on scratch copies.

## Kind 3: optimization — Clean

KIND_START `a9b7bcfaf` (refactoring report commit; product source = `fc1a4ddcf`, the final refactored tree). Baseline measured on that tree (earlier baselines void). Lenses: test critical path, offline latency, memory, deterministic work counts; one finder measured at a time, nothing else running.

Process choice applied (reversible): with four lenses and K=4, round 1 runs every lens, and the contract's "never repeat a lens in consecutive rounds" leaves no lens for a round 2; so the find loop ended after round 1, its validated row was fixed and regressed, and the contract's confirm round (one more FIND+VALIDATE over all four lenses, on the fixed tree) decided the stop state.

Stop state: **Clean**. The confirm round on the final tree (`efe49bf47`) found no new valid finding; no High or Medium row is open; the one accepted row (O-02) met the acceptance rules (deterministic retained-heap delta >= 15%, Confidence 3, score 4.0 >= 2.0) and leaves a deterministic guard test.

Counts: round 1 returned 2 candidates (valid 1: O-02; invalid 1: O-01); confirm round returned 1 (invalid: O-03). Fixed: 1 (O-02). Open: 0.
Agents (exact): 9 mx-feature finder runs (4 in round 1, 5 in the confirm round of which 1 was lost to a container restart and rerun), 2 mx-precise validators, 1 mx-feature fixer, 1 mx-precise fix review: 13 agent runs.

Baseline and measurements:
- Test critical path (`pytest --durations=25`, section batches): own 298 passed in 47.5-50.4 s, critical test `test_a_missing_basis_date_reads_null_never_python_none_in_the_calculation_register` 21.5-24 s; owned code 0.45-1% of its time (cost in `deploy_vii` and pydantic, not owned). No candidate.
- Offline latency (`workspace_store` on `tests/library_fixtures.make_run` runs): about 1 ms per run, spread; O-01 (5 `workflow.json` reads per run) rejected: timed gain 0.5%/5.7% inside noise, not a hot path, per-call cache is a cache seam (Risk 4), score 0.75.
- Memory: O-02 accepted (below). Confirm round: no further avoidable copy; cash flow cell dicts unmeasured on real grids (shared dicts would alias, cells are mutated at `cashflow.py:1776-1778`).
- Deterministic work counts: text_block fence rescan < 1% of parse work; parses cached by digest; O-03 `_column_failure` rescan rejected (test workload, not a hot path; score 0.67).

Fixed row:
- O-02 `efe49bf47` `source.source_table_cells` interns each cell string, so repeated values share one object (tracked fixtures `tests/fixtures/live_2026_11_15/*.md`: 8,477 str objects -> 2,357 for 2,357 distinct values across 8,634 cells). Retained heap of `source.structured` over those fixtures, fresh processes, two identical runs: steady-state parse 1,339,160 -> 894,367 B (-33.2%), peak -25.9%; first parse in a fresh process counting the one-time intern-table growth 1,339,192 -> 1,101,935 B (-17.7%, peak -13.8%); pickled per file (what the derived cache keeps) 396,254 -> 304,712 B (-23.1%). Parsed output JSON hash identical over all 36 tracked fixture handoffs. Parse time: no regression beyond 2 x max(IQR) over 3 sets of K=5 (+4.8% inside noise in one set). Interned strings are released when unreferenced on the pinned Python (>=3.13,<3.14). Guard: `tests/test_sweep_p10_cell_strings.py` (distinct object ids == distinct values; totals from an independent split), no wall-clock assertion.

Ledger lines:
```
O-02 agent=mx-feature fix-rounds=1 gates-first-pass=y
```

Regress on `efe49bf47`:
| Command | Exit | Result |
|---|---|---|
| own tests + `tests/test_sweep_p10_*.py` | 0 | 386 passed, 8 deselected |
| importer batch 1 | 0 | 930 passed, 2 skipped |
| importer batch 2 | 1 | 2 failed (B-1, B-2 platform-only), 322 passed |
| `quality_gate.py --checks code --base 930f567` | 0 | 0 findings, 17 files, 930 lines in scope |
| all probes (73 at that point) | - | 17 exit 0 (16 earlier + O-02); 56 exit 1, each mapped to an open, decision, not-a-defect or cross-section row |

Size: 61 changed lines (limit 800) outside RUN and lock files.

Evidence gaps: no measurement on a real issuer library or a long-lived server process (tracked fixtures only); Chrome DevTools MCP harness not available in this session; production workloads named in CONTRACT section 5 outside OWNED were not in scope.

## Final tree (`ca72937bd`; product source `efe49bf47`)

| Command | Exit | Result |
|---|---|---|
| own tests + `tests/test_sweep_p10_*.py` | 0 | 386 passed, 8 deselected |
| importer batch 1 | 0 | 930 passed, 2 skipped |
| importer batch 2 | 1 | 2 failed (B-1, B-2 platform-only), 322 passed |
| `uv run python tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings, 17 files, 930 lines in scope |
| `uv run python tools/quality_gate.py --checks imports --base 930f567` | 0 | 0 findings |
| `uv run python tools/quality_gate.py --checks security --base 930f567` | 0 | 0 findings |
| `uv run pytest -q -p no:cacheprovider tests/test_repo_rules.py` | 0 | 33 passed |
| fast suite shard 0/6 (`-m "not live and not browser and not slow"`, `tests proof/test_launcher.py`, known-failures deselected) | 0 | 2621 passed, 1 skipped |
| shard 1/6 | 1 | 1 failed (B-2), 2692 passed, 4 skipped |
| shard 2/6 | 1 | 1 failed (B-3), 2710 passed, 3 skipped |
| shard 3/6 | 0 | 2622 passed, 2 skipped |
| shard 4/6 | 1 | 1 failed (B-1), 2631 passed, 4 skipped |
| shard 5/6 | 1 | 1 failed (B-4), 2777 passed |
| `bash tools/gitleaks_tracked.sh` | 127 | not available: `gitleaks` is not installed in this container |
| `git diff 930f567...HEAD -- docs/reuse .importlinter tests/known-failures.txt pyproject.toml uv.lock web/package-lock.json` | - | empty (0 lines) |

The four fast-suite failures are all platform-only and fail identically at base: B-1 and B-2 (`tests/test_update_library.py`, the container runs as uid 0, so chmod does not stop removal) and B-3 and B-4 (`tests/test_http_base.py` IPv6 tests, `OSError: [Errno 97] Address family not supported by protocol`; reproduced on a base `930f567` worktree). None is in `tests/known-failures.txt`, so the weekly suite on GitHub Actions is the authority for them.

## Summary

| Kind | Stop state | Valid (owned) | New per round | Fixed | Open owned | Decisions | Cross-section | PR size | Agent runs |
|---|---|---|---|---|---|---|---|---|---|
| quality | Blocked (round cap) | 25 | 12, 9, 6, 4 | 10 (all Medium) | 15 Low/Info | 4 | 2 | 528 | 34 |
| refactoring | Blocked (round cap) | 19 | 10, 6, 7, 2 | 1 (the Medium) | 18 Low/Info | 6 | 3 | 136 | 22 |
| optimization | Clean | 1 | 1, confirm 0 | 1 | 0 | 0 | 0 | 61 | 13 |

Total agent runs: 69 (plus this controller). No High finding in any kind. Every fixed row has a failing-first test in `tests/test_sweep_p10_*.py` (or, for optimization, a deterministic guard) and passed its reviews; R-05 needed two fix rounds, every other fix one.

Ledger lines (all kinds):
```
Q-01 agent=mx-feature fix-rounds=1 gates-first-pass=n
Q-05 agent=mx-feature fix-rounds=1 gates-first-pass=y
Q-06 agent=mx-feature fix-rounds=1 gates-first-pass=y
Q-07 agent=mx-feature fix-rounds=1 gates-first-pass=y
Q-08 agent=mx-feature fix-rounds=1 gates-first-pass=n
Q-10 agent=mx-feature fix-rounds=1 gates-first-pass=y
Q-22 agent=mx-feature fix-rounds=1 gates-first-pass=n
Q-24 agent=mx-feature fix-rounds=1 gates-first-pass=n
Q-25 agent=mx-feature fix-rounds=1 gates-first-pass=y
Q-30 agent=mx-feature fix-rounds=1 gates-first-pass=n
R-05 agent=mx-feature fix-rounds=2 gates-first-pass=y
O-02 agent=mx-feature fix-rounds=1 gates-first-pass=y
```

PRs: the coordinator builds one PR per kind from the `fix(P10): <row id> <title>` commits on `claude/swarm-p10`. Quality: Q-30 `82b8e0dde`, Q-22 `0eba45b8f`, Q-08 `bae92f607`, Q-06 `19ec2d4c5`, Q-07 `a7867e835`, Q-01 `e809c7501`, Q-10 `ce8fe99cb`, Q-24 `096d5416d`, Q-05 `6c0d4f3c3`, Q-25 `f31605974` (body `pr-body-quality.md`). Refactoring: R-05 `b1822fc25`, `fc1a4ddcf` (body `pr-body-refactoring.md`). Optimization: O-02 `efe49bf47` (body `pr-body-optimization.md`). The kinds touch disjoint lines except that R-05 sits in `cashflow.py` next to Q-30's `TABLE_NUMBER` (line 169 vs 171), so the refactoring PR must land after, or on top of, the quality PR.

Plain summary: the section's library store, cash flow reader, evidence readers, transport and earnings delta now refuse or name malformed inputs they used to misread (overflowing JSON numbers, malformed thousands and carrying figures, minus-signed negatives, deep JSON, FIFO and linked run folders, a model directory inside the run store), with tests pinning each case and the earnings delta arithmetic. Repeated table cell text is shared, cutting the parsed-handoff memory by about a fifth to a third. Eighteen refactoring rows and fifteen quality rows (all Low/Info) stay open because both kinds hit the four-round cap, and ten owner decisions and five cross-section findings are listed in the kind sections above.

Not verified: no real-browser or Impeccable check of the visible changes (Q-25 Modules charts, Q-30 Forecast history cells, R-05 senior secured multiple) — completion of those analyst-visible changes stays pending a browser run; slow, live and browser test markers were not run, nor the genuine CP-1 fixture (over 300 s per run), so the `_verify*` receipt refusals rest on fast tests and validator mutation runs; gitleaks was not available; confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update`, the pre-merge `mx-architect` review and `/code-review` and `/security-review` on the PRs are coordinator steps not run in this section session; the GitHub reuse search does not apply (bug fixes only); memory and latency were measured on tracked fixtures only, not a real issuer library or a long-lived server; Windows junction behaviour was not testable on Linux.

## Owner ruling 2026-12-03 (size cap 1,200 lines per kind)

Received after the final tree. Nothing in P10 was held back by size: no kind stopped Blocked (PR size), no fix was reverted for size, and no validated High or Medium row is open (kind sizes 528, 136 and 61 lines against the old 800 cap). The open Low/Info rows in quality and refactoring were held back by the round cap, not by size, so the ruling changes no row and no stop state; no fix was made under it.
