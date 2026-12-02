# P04-owners-cp2gh-cp8 — section report

- Section: `P04-owners-cp2gh-cp8`
- Base: `930f567249b07567f03f48ef0c69762736ffe98c`
- Branch: `claude/swarm-p04` (cloud accepted the brief's name)
- Recorded start (UTC): 2026-12-02T20:13:08Z
- Owned: `src/deploy_workflow/owners/cp2g.py`, `cp2h.py`, `cp8.py`
- Own tests: `tests/test_cpos_forecast_debt_repayment_limit.py`
- Importer tests: `tests/test_cpos_facilities.py`, `tests/test_cpos_periods.py`, `tests/test_negative_cash_not_calculable.py`, `tests/test_owner_display_precision.py`

## Environment notes

- The container's uv was 0.11.32; the repo pins uv 0.12.5. Installed uv 0.12.5 with pip into the container (tool only; no project dependency, pin or lock change). `uv sync --locked --group dev --extra work-pc` then succeeded; `npm --prefix web ci` succeeded.

## Baseline (untouched base, tree 930f567)

| Command | Exit | Result |
|---|---|---|
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" tests/test_cpos_forecast_debt_repayment_limit.py tests/test_cpos_facilities.py tests/test_cpos_periods.py tests/test_negative_cash_not_calculable.py tests/test_owner_display_precision.py` | 0 | 297 passed in 10.34 s |
| `uv run python tools/quality_gate.py --checks code --base 930f567249b07567f03f48ef0c69762736ffe98c` | 0 | 0 findings, 0 changed files |
| `uv run python tools/quality_gate.py --checks imports` | 0 | 0 findings |

Baseline reds: none.

## Kinds

(filled per kind below)

### Quality — Blocked (round cap)

Kind start `faca283e7` (answer key frozen there); kind end `f666d6d44`. Rounds: 4 of 4 (Q-R1 to Q-R4, `rounds.md`). Round 4 still returned 4 new valid findings, so the find loop stopped at the round cap; the validated High and Medium rows were fixed and regressed, and the kind is Blocked (round cap). Three Medium test-gap rows are Blocked (PR size) on top.

Counts (validator rulings, not "found"):
- valid: 23 (7 + 9 + 3 + 4 new per round); valid High/Medium: 12 (High: Q17, Q19, Q20, Q21, Q25, Q33; Medium: Q02, Q18, Q22, Q23, Q24, Q28).
- new: 23. fixed: 9 (Q02, Q17, Q18, Q19, Q20, Q21, Q25, Q28, Q33).
- Blocked (PR size): 3 (Q22, Q23, Q24). Their tests are written and kept, not run, as `deferred/*.py.txt`; the quality diff stands at 795 of 800 lines.
- open Low/Info (not fixed: the round cap fixes only High and Medium): 11 (Q01, Q06, Q07, Q08, Q11, Q14, Q16, Q26, Q30, Q31, Q32).
- decisions: 4 (Q03, Q15, Q27, Q29). Cross-section: 2 (Q04, Q05). Invalid: Q09, Q10, Q12, Q13 plus R01, R03, R04, R06, R15, U02, U03 and the multiple-rounding part of T04.

Fixes: two change product behaviour, the rest add tests that kill surviving mutants.
- Q25 (cp2g): T2H.5 accessible liquidity, T2H.6 net leverage and liquidity headroom are published as missing, "Not calculable: cash is negative before funding", in a forecast year whose closing cash is negative. This follows `docs/rulings/2026-11-13-negative-cash-not-calculable.md` items 1, 3 and 4. Break tests (item 3) keep their computed values.
- Q28 (cp2h): a trigger threshold has at most 6 integer digits. An oversized threshold is now a SourceIssue, not an uncaught decimal error.
- Q02 (cp8): the prohibited-conclusion guard also checks a copy of the text with whitespace collapsed and invisible characters removed. Wording and issue count are unchanged.

Gates on kind end, with exit codes:
- section tests plus the sweep and CP-module batches: 664 passed, exit 0;
- `quality_gate.py --checks code --base 930f567`: 0 findings in 12 files and 954 lines, exit 0;
- `--checks imports --base 930f567`: 0 findings, exit 0;
- size check: 795 of 800, exit 0.

Every Q-row probe was rerun:
- Q25 probes: exit 0.
- Q02 probe: exit 0.
- Q28 probe: exit 1, but only at the pinned SourceIssue path, which the validator ruled invalid.
- Mutation probes: rerun by each reviewer, all killed.

Reviews:
- Q25: mx-precise PASS. mx-adversary raised no High/Medium; Lows L1-L3 are left open (tests do not pin that other cells are unchanged, the downside rows, or the missing-cash cells).
- Q28: mx-precise PASS and mx-adversary PASS. Low left open: the test does not pin the 6/7-digit boundary. Info left open: metric-side quantize and the 28-digit `+0`.
- Q02: mx-precise PASS. mx-adversary reopened it on a Medium (non-Cf invisible characters), and the round-1 fix is in `1adda0dd9`. Scoped re-review: mx-precise PASS (85 invisible-character cases refused with one issue each; no new false positive; Lows open: "Cf" wording in docstring/comments and `_without_cf` name are stale, no Cc case in the test).
- Q20: mx-precise reopened it on a surviving migration-view mutant, and the round-1 fix is in `80739236b`. Scoped re-review: mx-precise PASS (11/11 mutants killed, including the surviving migration-view mutant).
- Q33: reopened, round-1 fix, re-review PASS (8/8 mutants killed).
- Q17: PASS (10/10 killed).
- Q18, Q19, Q21: PASS.

Decisions for the owner. Each is recorded, and the reversible default applied is "unchanged":
- Q03: are buyer, seller, sell-off and buyback prohibited conclusions in CP-8?
- Q15: should a displayed 2-dp tie for the tightest trigger year be broken by the exact value?
- Q27: is "(2.10x)" an accounting negative?
- Q29: should a tab-separated or single-space-separated last register row end the block or count as a breach?
- Q25 confirmation: CP-2H net-leverage triggers now read not calculable for negative-cash years (ruling item 4), while CP-2G break tests keep the computed value (item 3).

Cross-section:
- Q04 and Q05: whitespace and format-character bypass of the shared prohibited-phrase guard in `src/deploy_vii/business_context.py` and `prose.py`, which is outside P04. When that shared normaliser lands, cp8's local `_without_cf` should fold into it.

Evidence gaps:
- No browser or Impeccable check: P04 owns no rendered surface. The fix changes which T2H.5/T2H.6 cells are missing, and the issuer library draws them, but no browser run was made.
- No fidelity check was recorded in VERIFICATION.md (the coordinator writes it).

Ledger lines:
- Q25 agent=mx-feature fix-rounds=0 gates-first-pass=y
- Q17 agent=mx-feature fix-rounds=0 gates-first-pass=n
- Q18 agent=mx-feature fix-rounds=0 gates-first-pass=n
- Q19 agent=mx-feature fix-rounds=0 gates-first-pass=n
- Q21 agent=mx-feature fix-rounds=0 gates-first-pass=n
- Q33 agent=mx-feature fix-rounds=1 gates-first-pass=n
- Q20 agent=mx-feature fix-rounds=1 gates-first-pass=y
- Q02 agent=mx-feature fix-rounds=1 gates-first-pass=n
- Q28 agent=mx-feature fix-rounds=0 gates-first-pass=y
- Q22 agent=mx-feature fix-rounds=0 gates-first-pass=n/a (Blocked PR size)
- Q23 agent=mx-feature fix-rounds=0 gates-first-pass=n/a (Blocked PR size)
- Q24 agent=mx-feature fix-rounds=0 gates-first-pass=n/a (Blocked PR size)

Plain summary: the quality pass fixed 9 of the 12 validated High and Medium problems. The main product fix is that CP-2G no longer publishes net leverage and accessible liquidity for a year whose cash is negative. The CP-8 language guard can no longer be bypassed with spacing or invisible characters, and CP-2H refuses an oversized threshold cleanly. The other six fixes add tests for calculations that previously had none. Three more test gaps have their tests written but held back by the size cap. Eleven low-severity items and four owner decisions remain.


### Refactoring: Blocked (round cap)

The kind started at `f666d6d44` and ended with code `ff84b3a06` (records follow to `5302c7b26`). It ran 4 of 4 rounds, all logged in `rounds.md`:
- R-R1: Ledger reconciliation, Defects, Duplicated truth, Complexity.
- R-R2: Dead and unreachable code, Boundaries.
- R-RC (confirm): Defects, Duplicated truth, Complexity.
- R-R4 (final confirm): Dead and unreachable code, Boundaries.

All six lenses ran, and no lens repeated in consecutive rounds. R-R2 returned no new valid row, but each confirm round did (R-RC: F37; R-R4: F38). The kind therefore stops at the round cap. Refactoring raised no High or Medium row.

Before and after measurements (OWNED files):

| Tool | Before (f666d6d44) | After (ff84b3a06) |
|---|---|---|
| `node web/node_modules/jscpd/run-jscpd.js --threshold 3 --format python <owned>` | 11 clones, 114 lines (1.30%) | 10 clones, 106 lines (1.21%) |
| `uv run ruff check --config tools/ruff-gate.toml <owned>` | 46 (32 E501, 13 PLR0913, 1 PLR0911) | 44 (32 E501, 12 PLR0913, 0 PLR0911) |
| `uv run python tools/quality_gate.py --checks imports --base 930f567` | 0 | 0 |

Of the ruff-gate drop, only PLR0911 is fixed (F35). The PLR0913 on `_gap_row` already existed; it was suppressed with a documented `# noqa` when F34 touched the line. The signature is unchanged.

Counts (validator rulings):
- Valid: 4 rows (F34, F35, F37, F38), plus RR1, which was folded into Q02 as residue of its fix.
- New: 4 (R-R1 2, R-R2 0, R-RC 1, R-R4 1).
- Fixed: 3 (F34, F35, F37), plus the Q02 residue.
- Open: F38 (Low; found in round 4 of 4, and the cap fixes High and Medium only).
- Decision: F36.
- Cross-section: 4 (RX1, RX2, RB1, RB2).
- Invalid: 2 (RR4, R4b).

Fixes. All are behaviour-preserving, and each was pinned by a test that passed before the change and was then shown to kill named mutants:
- **Q02 residue** (`276217e3f`): the cp8 docstring and comments now say "invisible character", not "Cf"; one Cc test case added.
- **F34** (`cf92cb271`): one `_GAP_FIELDS` tuple feeds the extra_gaps validator, the T7.8 extra rows and `_gap_row`. Validation and rendering can no longer cover different fields.
- **F35** (`3773ac744`, `ff84b3a06`): `_observation` delegates its ordered refusals to `_observation_refusal`, with the same order and text.
- **F37** (`e86c3154c`): `THESIS_OPTIONAL` is derived from the Thesis model, so the absence-needs-search rule cannot silently fail open when a field is added.

Reviews:
- F34, F35 and the residue: mx-precise PASS. Its differential test found 0 mismatches over 1,600 inputs (1,000 `_observation`, 300 validator, 300 T7.8).
- mx-adversary (the CP-8 checker is a trust boundary) raised no High or Medium. Its differential runs found 0 differences: about 64,000 `validate_ledger`, 6,000 T7.8 seam and 600 end-to-end `decision_ledger`.
  - Lows left open: the observation tests do not pin the as_of-before-value order or the `_norm` quote.
  - Info left open: nothing pins `_GAP_FIELDS` against `ExtraGap.model_fields`.
- F37 and the F35 extra case: mx-precise PASS.
  - Low: the `is ThesisField` filter would drop a future field typed `ThesisField | None`. The old literal had the same gap for new fields.
  - Low: the rc-dup probe now passes trivially. The behavioural test is the real check.

Gates on the kind end, with exit codes:
- section, sweep and CP-module tests: 682 passed, exit 0;
- `quality_gate.py --checks code --base 930f567`: 0 findings across 15 files and 1,292 lines, exit 0;
- `--checks imports`: exit 0;
- kind size: 274 of 800, exit 0.

Probes:
- exit 0: r1-defects-without-cf-docstring, r1-dup-cp8-gap-fields, r1-complexity-cp8-observation-returns, rc-dup-thesis-optional (trivially, as noted above);
- exit 1, open, decision or cross-section: r1-dup-run-text-issues, r1-defects-negative-cash-duplicate, r2-bound-*, r2-dead-*, r4-dead-fy-alias;
- exit 1, invalid: r1-complexity-cp2g-t2h7-branches, r4-dead-validate-entrypoints.

Decision for the owner:
- **F36:** should the cp2g and cp2h compose-result dataclasses keep their write-only fields (the "Public API" shape the module docstrings attribute to the owner leases; `BreakRow` is named in answer-key row F13)? The reversible default applied is to keep them.

Cross-section items, each repaired outside P04:
- RX1, RB1: `_run_text_issues` and `_RUN_TEXT` are copied in cp2g, cp2h and cp4c. cpos_forecast, cpos_periods and cpos_facilities reach into 21 cp2g private symbols.
- RX2: cpos_forecast `NEGATIVE_CASH` copies cp2g `NC_NEGATIVE_CASH`. The repair is `NEGATIVE_CASH = cp2g.NC_NEGATIVE_CASH` in cpos_forecast.
- RB2: cp8 imports `_with_rules` and `_FORBIDDEN_TEXT` from deploy_vii. The public names belong in deploy_vii.

Ledger lines:
- Q02-residue agent=mx-feature fix-rounds=0 gates-first-pass=n
- F34 agent=mx-feature fix-rounds=0 gates-first-pass=n
- F35 agent=mx-feature fix-rounds=0 gates-first-pass=n
- F37 agent=mx-feature fix-rounds=0 gates-first-pass=n

Plain summary: the refactoring pass found that P04's three modules were already in reasonable structural shape. No earlier ledger item was still open on them. It fixed three small structural risks in CP-8, all without changing a figure or message:
- the gap fields were listed in three places;
- one check had too many exit points;
- the optional thesis fields were written out by hand.

Several issues reach into other sections' files and are handed to them. One question about keeping unused result fields goes to the owner.

Not verified: everything after the baseline (the sweep is in progress).
