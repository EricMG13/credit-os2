# P04 sweep: quality (cp2g, cp2h, cp8)

## Summary

This is the quality pass of the P04 swarm sweep over the CP-2G forward credit model, CP-2H rating triggers and CP-8 decision ledger, from base `930f567`.

Result: all 12 validated High and Medium findings are fixed. The kind is **Blocked (round cap)**: round 4 still produced new valid findings. Three Medium test gaps (Q22, Q23, Q24), first held back by the 800-line cap, are fixed after the owner raised the per-kind cap to 1,200 (2026-12-03). The quality kind now has 903 changed lines.

Product behaviour changes:
- **Q25 (cp2g)**: in a forecast year with negative closing cash, T2H.5 accessible liquidity and T2H.6 net leverage and liquidity headroom are now missing, with the reason "Not calculable: cash is negative before funding". This follows `docs/rulings/2026-11-13-negative-cash-not-calculable.md`. Break tests are unchanged (item 3).
- **Q28 (cp2h)**: a rating-trigger threshold with more than 6 integer digits is a SourceIssue instead of an uncaught decimal error.
- **Q02 (cp8)**: the prohibited-conclusion guard is no longer bypassed by double spaces, newlines, NBSP, soft hyphens, zero-width or other invisible characters. Issue wording and count are unchanged.

Tests only: Q17 (cp8 derive, loan mid, variance and checker rules), Q18 (cp8 breach equality), Q19 (cp2g outflow sign), Q20 (cp2h headroom sign, reached equality and T2R tables), Q21 (unknown year before a hit), Q33 (cp2g T2H.8 and T2H.2 cells), Q22 (cp2g break-test boundaries at the level), Q23 (cp2g repayment equal to the opening debt is allowed; a fraction above is not), Q24 (cp2g stale check for an input present only in current).

Owner decisions are recorded in `docs/sweeps/swarm-loop/runs/2026-12-02/P04/register.md`: Q03, Q15, Q27, Q29, plus the Q25 confirmation. The cross-section items Q04 and Q05 cover the shared prohibited-phrase normaliser in `src/deploy_vii`.

## Checklist (unchecked; from the diff)

- [ ] T2H.5 and T2H.6 cells for a negative-cash forecast year show the missing reason, not a figure, in every consumer (issuer library Forecast page, CP-2H triggers, downside).
- [ ] `cpos_forecast.NEGATIVE_CASH` and `cp2g.NC_NEGATIVE_CASH` remain equal (pinned by `tests/test_sweep_p04_cp2g_negative_cash.py`).
- [ ] CP-2H net-leverage triggers for a negative-cash year read not calculable, and the owner confirms that is intended (Q25 note).
- [ ] An oversized CP-2H threshold yields a SourceIssue (`tests/test_sweep_p04_cp2h_threshold_bound.py`).
- [ ] The CP-8 guard refuses spacing and invisible-character variants without new false positives on ordinary text (`tests/test_sweep_p04_cp8_prohibited.py`).
- [ ] The twelve new `tests/test_sweep_p04_*.py` files from this kind pass in the fast suite shards.
- [ ] Each of Q22–Q24 kills its probe's mutant: `_hit` direction flips, `> debt + 1`, and `dict.fromkeys((*was,))`.
- [ ] No change to public entry points: `cp2g.stale_issues`, `DRIVER_LABEL`, `DRIVER_UNIT`, `select_cp1`, `cp2h.COMBINED_SCALE`, `cp8.DecisionLedgerSubmission`.

## Gates

| Gate | Exit | Result |
|---|---|---|
| Section and CP-module tests | 0 | 664 passed |
| `tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings (12 files, 954 lines) |
| `tools/quality_gate.py --checks imports --base 930f567` | 0 | 0 findings |
| Kind size (excluding the RUN folder) | 0 | 795 / 800 at kind end; 903 / 1,200 after Q22–Q24 (see D-SIZE in report.md) |
| After Q22–Q24: section tests, CP batch, code, imports and security gates, repo rules | 0 | 428 + 286 passed; 0 findings; 33 passed |

The final-tree checks (repo rules, six fast shards, security gate, protected-file diff) are in `report.md`.

Not verified: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update`, the pre-merge review (mx-architect), `/security-review` (the CP-8 guard is a trust-boundary change) and `/code-review` were not run by this section controller; a browser and Impeccable check of the Forecast page for a negative-cash year was not run; the VERIFICATION.md fidelity entry was not written (the coordinator writes it).
