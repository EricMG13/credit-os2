# P09-delivery report

Section `P09-delivery`, base `930f567249b07567f03f48ef0c69762736ffe98c`, branch `claude/swarm-p09`.
Recorded start 2026-12-02T20:36:44Z. Toolchain: uv 0.12.5 (image shim 0.11.32 replaced), `uv sync --locked --group dev --extra work-pc`, `npm --prefix web ci`. Container runs as uid 0.

## Baseline (untouched base)

Test batches (markers `not live and not browser and not slow`, `timeout 300`, `-p no:cacheprovider`):

| batch | files | result | exit | seconds |
|---|---|---|---|---|
| A own | 16 own test files | 2 failed, 1607 passed, 2 skipped | 1 | 55 |
| B importers 1-11 | test_calc_checks .. test_credit_snapshot_fidelity | 1762 passed, 1 skipped, 559 deselected | 0 | 258 |
| C importers 12-21 | test_custom_estimate .. test_web_lookup_tools | 562 passed | 0 | 84 |

Batch B runs near the 300 s limit; later runs split it into B1 (files 1-6) and B2 (files 7-11).

Reds: the 2 failures are root-permission tests (register P09-B01, P09-B02, platform-only). Skips: P09-B03 (root), one historical-verification skip in test_cpos_launch.py (needs a retained folder, by design).

Gates:
- `uv run python tools/quality_gate.py --checks code --base 930f567` exit 0 (0 findings, 0 changed files).
- `uv run python tools/quality_gate.py --checks imports` exit 0.

## QUALITY — Blocked (round cap)

Answer key: RUN/features.csv (43 rows) and RUN/tests.csv (355 rows), committed 87eb3effa, unchanged since. Both entry points are mapped (update_library.main -> P09-F01, handoff_delivery.main -> P09-F26): unmapped entry points 0.

Four find rounds ran (rounds.md). Round 4 added 5 new rows, so the loop hit the round cap: the validated High and Medium rows were fixed and regressed, and no confirm round ran.

Counts (validator verdicts, rows Q01-Q19 plus Q20 from a fix review):
- valid: 15 rows (Q01, Q03, Q05, Q06, Q08, Q09, Q11, Q13, Q14, Q15, Q16, Q18, Q19 valid; Q04, Q10 valid but cross-section)
- new per round: 5, 3, 6, 5
- invalid: 2 candidates (E4 -> Q12 not-a-defect; G2 mutant already killed)
- duplicate: 3 candidates (D2 = Q05, E9 = E1, E5 = Q01)
- cross-section: 2 (Q04 credit_os/evidence.py; Q10 credit_os/cashflow.py)
- needs-decision: 3 (Q02, Q07, Q17)
- fixed: 5 (all Medium): Q03, Q13, Q14, Q15, Q18
- open Low: Q01, Q05, Q06, Q08, Q09, Q11, Q16, Q19, Q20 (Q20 reviewer-reported, not validated)
- High: 0 validated.

Fix commits (`fix(P09): ...`): 38fce0179 (Q18), dff8e0b74 + 4a7764e44 (Q03/Q14), c4c36ea3b + c903d7e97 (Q13), 859308b03 (Q15). Kind diff from base (excluding RUN): 268 changed lines (cap 800).

Gates after the last quality fix (c903d7e97):
- A own + sweep tests: exit 1, 2 failed (the root-only P09-B01/B02), 1632 passed, 2 skipped.
- B1 exit 0 (1270 passed, 1 skipped); B2 exit 0 (492 passed); C exit 0 (562 passed).
- `tools/quality_gate.py --checks code --base 930f567` exit 0; `--checks imports` exit 0 (after Q13).
- Probes for fixed rows exit 0, except the two mutant probes (qf-tstr4-ltm-sign, qf-tstr4-chip-quote-fraction-prefix), whose fixed test lists omit the new test files; the kills were shown in scratch copies by the implementer and re-checked by the reviewer.

Reviews: mx-precise on Q18, Q03/Q14 (round 1 Medium: untested siblings, closed by round 2), Q15; mx-adversary on Q13 (round 1 Medium: Windows junction, closed by round 2; Lows recorded on the row). No High or Medium open.

Cross-section (not fixed here): Q04 `credit_os/evidence.py:38-46` run_json misses RecursionError; Q10 `credit_os/cashflow.py:171` CARRYING regex reads "1.234" from "1.234,5".

Decisions for the owner:
- Q02: should the library card summary follow the reader-and-issuer-report lead rule (CP-6 else CP-2; CP-1B on an earnings update)? A fix changes the existing assertion tests/test_changes.py::test_cp8_is_never_the_library_summary_when_cp2_is_absent.
- Q07: an interrupted `deliver()` leaves a partial output folder: clean up, or keep for diagnosis?
- Q17: does "Every number is a decimal string" (2026-11-11-module-presets-and-changes.md:106) exclude a grouping comma in the Changes pack?

Reader-visible fixes needing browser evidence: Q13 (a FIFO, link or oversized source text now shows "source text unreadable: ..."), Q15 (fewer false quote highlights). Not run in a browser.

Ledger lines:
- P09-Q03 agent=mx-scaffold,mx-feature fix-rounds=2 gates-first-pass=y
- P09-Q14 agent=mx-scaffold,mx-feature fix-rounds=2 gates-first-pass=y
- P09-Q13 agent=mx-feature,mx-scaffold fix-rounds=2 gates-first-pass=n
- P09-Q15 agent=mx-scaffold fix-rounds=1 gates-first-pass=n
- P09-Q18 agent=mx-scaffold fix-rounds=1 gates-first-pass=n
