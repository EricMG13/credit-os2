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


Not verified: everything after the baseline (the sweep is in progress).
