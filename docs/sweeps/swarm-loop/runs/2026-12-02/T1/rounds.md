# T1 rounds

| round | kind | lenses | returned | valid | new | invalid | duplicate | cross-section | needs-decision | agents (finder/validator/other) | start UTC | end UTC |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Q-1 | quality | Execute, Inventory, Journeys, Hostile input and permissions | 28 probe-backed findings from 4 finders (25 after dedupe) | 16 | 16 | 4 (Q1-A9, A10, A11, B8) | 3 (A6, A7, A8 -> T1-Q06) | 0 | 2 (T1-Q17, T1-Q18) | 4 / 2 / 1 builder | 2026-12-02T20:18Z | 2026-12-02T20:32Z |
| Q-2 | quality | Data and ordering, Operations, Test strength | 19 (4 + 4 + 11) | 18 | 18 (13 rows after grouping test-strength gaps by module, T1-Q19..Q31) | 1 (Q2-C4) | 0 | 0 | 0 | 3 / 2 | 2026-12-02T20:34Z | 2026-12-02T21:00Z |
| Q-3 | quality | Execute, Inventory, Journeys, Hostile input and permissions | 15 (4 + 4 + 3 + 4; 11 after dedupe) | 6 | 6 (T1-Q32..Q37) | 0 whole (Q3-E4 partial-output part invalid) | 1 (Q3-E7 -> T1-Q15) | 0 | 4 (T1-Q38, Q39, Q40; Q3-E6 folded into T1-Q17) | 4 / 1 / 1 advisor | 2026-12-02T21:01Z | 2026-12-02T21:14Z |

Find loop stopped after round 3: the register holds 40 rows, the brief's row cap. Round 4 was not run. Per the brief a row cap stops later kinds; fixes for the registered rows proceed (High, then Medium, then Low/Info within the 800-line size cap) and the quality kind will report Blocked (row cap).

## Fix phase (quality)

Window: 2026-12-02T21:14Z (round 3 register commit) to 2026-12-02T21:32Z (last fix commit, committer time). Per-step times were not recorded separately; some commits were rebuilt after an agent's mistaken reset, so their committer times reflect the rebuild.

| phase | rows | agents |
|---|---|---|
| plan critique | fix plan for T1-Q01..Q04, Q26..Q28 | 1 mx-advisor |
| fix | T1-Q01, Q02, Q03, Q04, Q26, Q27, Q28 (High, then Medium; test-strength rows as test-only commits) | 7 mx-feature fixers + 1 mx-feature integration repair (T1-Q27 after T1-Q04) |
| review | T1-Q01; T1-Q26..Q28; T1-Q02..Q04 | 3 mx-precise, 2 mx-adversary, 1 mx-invariants |
| review Lows | T1-Q01 recover test, T1-Q02 docstring, T1-Q03 test citation | 1 mx-scaffold |

No review raised a High or Medium, so no fix round counted. No confirm round was run: the quality kind stopped Blocked (row cap), and the size budget (787 of 800 changed lines) left no room to fix further rows.

## Fix phase after the owner ruling of 2026-12-03 (quality)

The per-kind size cap rose to 1,200 lines. No find round ran; only the five Medium rows held back for size were fixed. Window: 2026-12-03, from about 01:15Z to the last fix push (2133e63ab).

| phase | rows | agents |
|---|---|---|
| fix | T1-Q35, Q36, Q37 (mx-feature), T1-Q29, Q30 (mx-scaffold) | 3 mx-feature, 2 mx-scaffold |
| review | T1-Q35 (precise + adversary), Q36, Q37, Q29, Q30 | 5 mx-precise, 1 mx-adversary |
| fix round 1 (one review Medium each) | T1-Q35 (mx-feature); Q36, Q37, Q29, Q30 (mx-scaffold) | 1 mx-feature, 4 mx-scaffold |
| re-review | Q29, Q30, Q36, Q37 together; Q35 | 1 mx-precise, 1 mx-adversary |

Totals for this phase: 4 mx-feature, 6 mx-scaffold, 6 mx-precise, 2 mx-adversary. No row needed a second round.
