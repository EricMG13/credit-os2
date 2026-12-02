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
