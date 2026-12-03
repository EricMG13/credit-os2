# P02-owners-cp1 swarm loop report

Section `P02-owners-cp1`. Base `930f567249b07567f03f48ef0c69762736ffe98c`. Branch `claude/swarm-p02`.
Start (recorded) 2026-12-02T20:36:57Z; wall-clock limit 2026-12-03T04:36:57Z.
Controller session: cloud. Kinds in order: quality, refactoring, optimization.

## Setup

- `pip install uv==0.12.5` then the 0.12.5 binary placed first on PATH (`uv --version` = 0.12.5).
- `git checkout -B claude/swarm-p02 930f567…` ; `git rev-parse HEAD` = base. Pushed.
- `uv sync --locked --group dev --extra work-pc` exit 0; `npm --prefix web ci` exit 0.

## Baseline on the untouched base

Marker set: `-m "not live and not browser and not slow"`, `timeout 300`, `-p no:cacheprovider`.

| Batch | Files | Result | Exit | Seconds |
|---|---|---|---|---|
| own | test_cpos_cp1_check, test_cpos_facilities, test_cpos_periods, test_cpos_scale | 705 passed | 0 | 14 |
| importers A | test_cp1_instruction_pr, test_cp1c_outlier, test_cpos_cp1_check_review, test_cpos_forecast_debt_repayment_limit, test_cpos_forecast_review | 146 passed | 0 | 13 |
| importers B | test_cpos_launch, test_delivery_reader_wording, test_downside_follows_forward_model, test_method_scripts, test_negative_cash_not_calculable | 1461 passed, 1 skipped (retained-run env var) | 0 | 257 |

Importers B is near the 300 s limit; later runs split it into `test_cpos_launch.py` alone and the other four.

| Gate | Exit |
|---|---|
| `uv run python tools/quality_gate.py --checks code --base 930f567…` (0 findings, 0 lines in scope) | 0 |
| `uv run python tools/quality_gate.py --checks imports` | 0 |

No red at baseline; nothing registered from the baseline.

## Extended regression net (adopted from the plan critique)

Direct importers of the section modules not in the brief's lists, run at every REGRESS and on the final tree
(they do not replace the section tests): test_method_scripts_checks.py test_method_scripts_cp1c.py test_method_scripts_ev_copy.py test_method_scripts_cp1d.py test_cpos_forecast_withholding_on_acceptance.py test_credit_snapshot.py
test_credit_snapshot_fidelity.py
test_credit_snapshot_formulas.py
test_credit_snapshot_reading.py
test_credit_snapshot_workbook.py
test_credit_snapshot_workbook_captions.py
test_credit_snapshot_workbook_cells.py
test_credit_snapshot_workbook_units.py test_method_scripts_rest.py test_cpos_launch_tables.py test_cpos_launch_review.py test_run_expectations_words.py.
Base: 697 passed, exit 0, 26 s.

## Kind 1: quality — Blocked (round cap)

KIND_START `f6783192e`. Answer key `features.csv` (49 features) and `tests.csv` (610 rows) committed at `0c5ac5a40` before any finder ran;
not edited since. Every entry point in the brief maps to a feature (unmapped entry points: 0; exclusions: 0).

Stop state: Blocked (round cap). Round 4 produced a new valid finding (Q-16a), so per contract the validated High and Medium were fixed and
regressed and the kind stopped without a confirm round.

Counts (validator verdicts): valid 9 (Q-01, Q-06..Q-11, Q-12, Q-16a), new 9, fixed 3 (Q-01, Q-12, Q-16a; all Medium). Open Low 7
(Q-06..Q-11 test gaps, Q-18). Needs-decision 3 (Q-05, Q-13, Q-14). Cross-section 3 (Q-03 cp2g.py, Q-16b deploy_vii/live/schema.py,
Q-17 research/peer_basis.py). Invalid / not-a-defect 3 (Q-02, Q-04, Q-15). High: 0.

Diff size from KIND_START (excluding RUN and lock files): 456 lines (cap 800).

Gates and tests at `5ea746b55` (REGRESS):
| Check | Result | Exit |
|---|---|---|
| section own + importers A + `tests/test_sweep_p02_*.py` | 967 passed | 0 |
| importers B (without launch) | 321 passed | 0 |
| extended net | 697 passed | 0 |
| `tests/test_cpos_launch.py` | 1140 passed, 1 skipped (retained-run env var) | 0 |
| `quality_gate.py --checks code --base 930f567…` | 0 findings, 10 files, 527 lines | 0 |
| `quality_gate.py --checks imports` | 0 findings | 0 |
| probes | 8 fixed-row probes exit 0; 16 others exit 1 (rows open / decision / deferred / not-a-defect) | — |

Cross-section findings (not fixed here):
- Q-03 `src/deploy_workflow/owners/cp2g.py:129-131` AMOUNT_PATTERN/LIQUIDITY_PATTERN cap amounts at 6 integer digits; large-unit currencies
  (JPY, IDR) refused by forecast operands and facility balances. Owned siblings `cpos_forecast.py:75`, `:573` follow once cp2g widens.
- Q-16b `src/deploy_vii/live/schema.py:830-846` `payload_document`/`json_object` accept a repeated JSON key (last wins) for every model
  submission (cp1b/cp1c/cp1d and others). Check retained payloads before landing.
- Q-17 `src/deploy_workflow/research/peer_basis.py:146` `scales()` raises KeyError on U+017F / dotted-I forms.

Decisions for the owner:
- Q-05: should CP-1 statement identities allow the sum of the inputs' half-units (as the method-script-checks ruling does for CP-2D/CP-3C)
  instead of one half-unit? Changes an acceptance figure's meaning.
- Q-13: cp1d bridge amounts are bounded by `financial_contracts.Number` (<1e18, 28 digits, 10 places) while the `parse_bridge` docstring
  and answer-key T245 say 38 digits. Keep the bound (then correct the docstring and dispose of T245) or widen Number (cross-section)?
- Q-14: cp1d T1D.4 tie-out difference sign: code shows recomputed minus stated (matches cp1c "issuer minus median"); answer-key T285
  expects stated minus recomputed.
Reversible choices applied: Q-12 fails closed — a peer or bridge Basis line may carry only empty, `ifrs`, `net`, `peers` or `unaudited`
besides the currency/millions pair; lines such as `; LTM`, `; IFRS 16`, `; consolidated`, `Basis: FY2025; USD; amounts in millions` (cp1c)
are now refused ("Peer table not found"). No fixture, producer or answer-key row uses them. Widening the list is an owner call.

Evidence gaps: answer-key rows needing an Execution store (F01-F02, F05-F07, F17-F21, F26-F27) were run only partly (round-4 op finder built
one store for cp1b); browser/Impeccable not applicable (no analyst-visible change: Q-12 changes which peer pages are refused, shown as the
existing "Peer table not found" gap); ts4 finder exceeded the 40-mutant cap (64; all killed; process breach only).

Ledger lines:
- Q-01 agent=mx-feature fix-rounds=1 gates-first-pass=y
- Q-12 agent=mx-feature fix-rounds=3 gates-first-pass=y
- Q-16a agent=mx-feature fix-rounds=2 gates-first-pass=y

Plain summary: four find rounds over the nine CP-1 owner files found nine valid defects. The three Medium ones are fixed, each test-first
and reviewed by mx-precise and mx-adversary: CP-1 statement sums now convert rows printed in thousands, peer and bridge Basis lines that state
another currency or scale are refused, and a forecast inputs block that repeats a key is refused on every path. Six Low test gaps and three
owner decisions remain.

## Kind 2: refactoring — baseline (before-measurements at c4af255b2)

KIND_START `c4af255b2`.
- `node web/node_modules/jscpd/run-jscpd.js --threshold 3 --format python <owned>`: 9 clones, 105 duplicated lines of 10,783 (0.97%):
  cp1b 475-485 / cp1c 3324-3333; cp1c↔cp1d at 2883/2180 (16), 2923/2315 (12), 3066/2465 (13), 3257/2577 (11), 3293/2614 (11),
  3304/2625 (11), 3319/2642 (14); cpos_forecast 1327-1332 / cpos_periods 1010-1015 (6).
- `uv run ruff check --config tools/ruff-gate.toml <owned>`: 42 findings (E501 28, PLR0913 11, PLR0911 3); exit 1 (existing code is outside
  the changed-lines gate scope).
- `uv run python tools/quality_gate.py --checks imports`: 0 findings, exit 0.

## Kind 2: refactoring — Clean

KIND_START `c4af255b2`; final refactoring tree `b162e0d8d`. Four find rounds (round 4 = CONFIRM): lenses Ledger reconciliation, Defects,
Duplicated truth, Dead and unreachable (r1); Complexity, Boundaries (r2); Defects, Duplicated truth, Dead and unreachable (r3); Complexity,
Boundaries, Ledger reconciliation (r4). Every lens ran; round 3 and the confirm round produced no new valid finding.

Counts: valid 5 (R-01, R-02, R-03, R-05, R-10), new 5, fixed 4 (R-01, R-03, R-05, R-10). Duplicates 2 (R-08 → R-02; R-17 → R-01, which
completed R-01's fix), needs-decision 4 (R-04, R-06, R-07, R-09), cross-section 4 (R-11, R-12, R-13, R-18; R-02 is valid but its only real
fix spans the cp2*/cp3*/cp6* owners), invalid 3 (R-14, R-15, R-16). Register rows 37 of 40.

Fixes (each test first; reviewed by mx-precise, PASS, no High/Medium; no mx-adversary: structural moves, no money arithmetic, ordering or
trust-boundary change):
- R-03 (Medium) b84c32e6f: `cpos_forecast.base_operands` and `cpos_periods.named_operands` are the one build of the forecast's base operands
  and named operand map, read by publication (`model_files` history) and acceptance (`reported_forecast_years`). Before 2 copies each, after 1.
- R-01 (Low) e79796b91 + b162e0d8d (R-17): cp1d imports cp1c's `BASIS_QUALIFIERS` and `BASIS_UNIT_CLAUSE`. Before 2 definitions each, after 1.
- R-05 (Low) e79796b91: dead `CellFact.cell_state` and `CellState` removed. Before 1 reference (the definition), after 0.
- R-10 (Low) e79796b91: three cp1d function-level imports hoisted (no cycle). Before 3, after 0.

Before/after (project tools, c4af255b2 → b162e0d8d):
| Measure | Before | After |
|---|---|---|
| jscpd `--threshold 3` on the 9 owned files | 9 clones, 105 duplicated lines (0.97%) | 8 clones, 100 lines (0.93%) |
| ruff-gate on the owned files | 42 (E501 28, PLR0913 11, PLR0911 3) | 42 (unchanged; none introduced) |
| `--checks imports` / `lint-imports` | 0 / 5 kept 0 broken | 0 / 5 kept 0 broken |
| Changed lines from KIND_START (size check, cap 800) | — | 183 |

REGRESS at b162e0d8d: section + sweep + credit snapshot tests 1052 passed; importers and extended net 941 passed; test_cpos_launch
1140 passed, 1 skipped; gate code 0 findings; lint-imports 5 kept, 0 broken; probes: fixed rows exit 0, all others exit 1.

Owner decisions (recorded, not changed):
- R-04: cp1d's bound-module reader returns a non-CP-1 module (cp1b refuses with `identity_mismatch`); moving the check changes the refusal
  point and exception type (bounded issue line today). Reachable only with a corrupt journal.
- R-06: `cpos_cp1_check.REGISTER_UNIT` is used only by a test oracle; removing it needs an existing-test edit.
- R-07: cp1c writes "Period basis: " where cp1d/cp2d/cp3c write "Period basis refused: "; model- and verifier-facing text compared on replay.
- R-09: cpos_forecast ↔ cpos_periods import cycle (function-level imports, private names); the split is ~170 lines.
Cross-section (deferred to owning sections): R-02/R-08 shared `_stale_issues`/`_model_text_issues`/`_bounded` for all owners; R-11
cpos_cp1_statements private names (cpos_launch_tables, tools/cp1_check_proof); R-12 research/peers.py `_amount`; R-13 earnings private
names; R-18 `deploy_vii.live.submission._with_rules` (6 owners; copies in cp2h, cp4c).

Ledger lines:
- R-03 agent=mx-feature fix-rounds=1 gates-first-pass=y
- R-01 agent=mx-scaffold fix-rounds=2 gates-first-pass=y
- R-05 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
- R-10 agent=mx-scaffold fix-rounds=1 gates-first-pass=y

Plain summary: four structural passes over the CP-1 owner files found five real structural defects. Four are fixed without changing
behaviour: the forecast's operand filter now has one source shared by acceptance and publication, cp1d reads cp1c's Basis vocabulary
instead of copying it, and a dead property and three needless function-level imports are gone. The fifth (shared validator helpers) and
four boundary items belong to other sections; four items need an owner decision.

## Kind 3: optimization — Clean

Run on the final refactored tree `45e8ede7f`, one finder measuring at a time (CONTRACT §5: K=5 isolated runs after 1 warm-up, median and
IQR; timed acceptance >= 10% median (15% test critical path) AND >= 2x the larger IQR; deterministic >= 15% on a hot path, 2 identical runs).

| Lens | Baseline | Result |
|---|---|---|
| Test critical path | own+importers 1172 tests 20.60 s; test_cpos_launch 1140 tests 258.9 s (single runs); owned code 0.39 s of 86.65 s profiled (0.45%) | no candidate (15% out of reach from owned files; hot spots are in model/redact.py, handoff_delivery.py, test helpers) |
| Offline latency, work counts | cp1_issues median 2.358 ms IQR 0.106; money_unit 0.112 ms IQR 0.001 | `_table` re-parsed 20x for 6 headings; trial memo 8.3% (< 10%, < 2x IQR): rejected |
| Memory (+ forecast latency) | model_files(history=True) 4.896 ms IQR 0.041, peak 162.8 KB; history 1.405 ms; reported_forecast_years 0.778 ms | memory: none (< 15% movable). O-01 found: 10 table parses of one CP-1 text per model_files call |
| CONFIRM (final tree) | see rounds.md | owned: none; O-02 cross-section (method_scripts_cp1c.py) |

O-01 (fixed, 20dcc67bc + c118cea22): `_check_base` and `model_files` parse CP-1's tables once (explicit argument, no module cache); public
`parse` keeps its signature, the shared tables go through private `_parse`. Before → after (om-ab, same fixture, two interleaved rounds):
model_files(history=False) 3.076 (IQR 0.084) / 3.089 (0.062) → 1.850 (0.074) / 2.266 (0.021) ms; history=True 4.605 (0.136) / 4.984
(0.124) → 3.455 (0.189) / 3.334 (0.303) ms; confirm-round re-measure 1.897 / 3.268 ms. Score impact 3 x confidence 3 / risk 2 = 4.5.
Guard: tests/test_sweep_p02_forecast_parse_once.py counts `_tables` and `reader_passages` calls (<= 1) and pins hand-derived published
values; no wall-clock assertion. Not on the test critical path (a few ms per call beside ~250 s launch tests).

Ledger line:
- O-01 agent=mx-feature fix-rounds=2 gates-first-pass=n (first gate run: 100 findings, all in RUN measurement helpers committed as .py;
  renamed to .probe-lib in e41e8dac2, and the probe's loader path followed; product lines were clean)

Plain summary: the CP-1 owner code is a tiny share of test and run time. One real saving was in reach: publishing the forecast model parsed
the same CP-1 tables once per base operand; it now parses them once, which roughly halves model_files time with identical output. The
adversarial review of that change also surfaced a pre-existing Low (Q-19), left open with its one-line fix recorded.

## Final tree (2d5436083 product tree; records after it touch RUN only)

| Check | Result |
|---|---|
| Section, sweep and extended tests | green after each fix (latest: 854 + 941 at c118cea22; launch 1140 passed, 1 skipped at 20dcc67bc) |
| `tools/quality_gate.py --checks code --base 930f567` | 0 findings (15 changed files, 1,110 lines in scope) |
| `--checks imports` / `lint-imports` | 0 findings / 5 kept, 0 broken |
| `--checks security` | 0 findings |
| `tests/test_repo_rules.py` | 33 passed |
| Six-shard fast suite (`tests proof/test_launcher.py`, known failures deselected) | 16,092 passed, 14 skipped, 4 failed: `test_update_library` x2 (root ignores permission errors) and `test_http_base` IPv6 x2 (no IPv6 in this container). All 4 also fail on base 930f567 in the same container (rerun): environmental, not P02 |
| `bash tools/gitleaks_tracked.sh` | not run: gitleaks CLI not installed in this container (`tests/test_gitleaks_tracked.py` skipped for the same reason) |
| Protected paths (`docs/reuse .importlinter tests/known-failures.txt pyproject.toml uv.lock web/package-lock.json`) | `git diff 930f567...HEAD` empty |
| Size (non-RUN, excluding locks) | quality 456 (from f6783192e), refactoring 183 (from c4af255b2), optimization 140 (from 45e8ede7f); whole branch 769 |

## Stop state

- quality: Blocked (round cap). Valid 9 (+ Q-19 found later by the O-01 adversarial review, valid Low, open), new 9, fixed 3.
- refactoring: Clean. Valid 5, new 5, fixed 4.
- optimization: Clean. Valid 1 in section (O-01), new 1, fixed 1; O-02 cross-section.

Ledger lines (all kinds):
- Q-01 agent=mx-feature fix-rounds=1 gates-first-pass=y
- Q-12 agent=mx-feature fix-rounds=3 gates-first-pass=y
- Q-16a agent=mx-feature fix-rounds=2 gates-first-pass=y
- R-03 agent=mx-feature fix-rounds=1 gates-first-pass=y
- R-01 agent=mx-scaffold fix-rounds=2 gates-first-pass=y
- R-05 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
- R-10 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
- O-01 agent=mx-feature fix-rounds=2 gates-first-pass=n

Disclosures: the register reached its 40-row cap at the last optimization row. The probe om-model-files-tables-reparse had only its fixture
loader path changed (e41e8dac2) when the measurement helpers were renamed from .py to .probe-lib to keep evidence out of the Python gate;
its assertion is unchanged. R-17 completed R-01 after the confirm round's FIND; no fifth round re-confirmed that 2-line change (round cap).

Not verified: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update`, the mx-architect pre-merge review,
`/code-review` and `/security-review` (skills not available in this cloud section session); gitleaks (CLI absent); the GitHub reuse search
(not applicable: no new feature, tool or module created); slow, live and browser tests; browser/Impeccable (no analyst-visible layout
change); retained live payloads and real-size issuer handoffs (timings and the Q-19 reachability for CP-1 handoffs accepted before
072f09a9e); answer-key rows needing an Execution store (F01-F02, F05-F07, F17-F21, F26-F27) run only partly; byte-for-byte model JSON on a
retained run before and after R-03 and O-01 (identity rests on moved-verbatim code, the adversarial differential and passing tests).

## Owner ruling 2026-12-03 (per-kind size cap 1,200)

Received after the stop. Nothing in P02 was held back by the size cap: no kind stopped Blocked (PR size), no validated High or Medium row
was left open for size, and no fix was reverted for size (sizes 456 / 183 / 140, all under the old 800). R-09 (Info, needs-decision) is held
for an owner decision on a ~170-line cycle split under the finder brief's per-row guidance, not by the per-kind cap. Stop states unchanged:
quality Blocked (round cap), refactoring Clean, optimization Clean. No new commits to product code.
