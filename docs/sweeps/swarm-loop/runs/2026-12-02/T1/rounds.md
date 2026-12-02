# T1 rounds

| round | kind | lenses | returned | valid | new | invalid | duplicate | cross-section | needs-decision | agents (finder/validator/other) | start UTC | end UTC |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Q-1 | quality | Execute, Inventory, Journeys, Hostile input and permissions | 28 probe-backed findings from 4 finders (25 after dedupe) | 16 | 16 | 4 (Q1-A9, A10, A11, B8) | 3 (A6, A7, A8 -> T1-Q06) | 0 | 2 (T1-Q17, T1-Q18) | 4 / 2 / 1 builder | 2026-12-02T20:18Z | 2026-12-02T20:32Z |
| Q-2 | quality | Data and ordering, Operations, Test strength | 19 (4 + 4 + 11) | 18 | 18 (13 rows after grouping test-strength gaps by module, T1-Q19..Q31) | 1 (Q2-C4) | 0 | 0 | 0 | 3 / 2 | 2026-12-02T20:34Z | 2026-12-02T21:00Z |
| Q-3 | quality | Execute, Inventory, Journeys, Hostile input and permissions | 15 (4 + 4 + 3 + 4; 11 after dedupe) | 6 | 6 (T1-Q32..Q37) | 0 whole (Q3-E4 partial-output part invalid) | 1 (Q3-E7 -> T1-Q15) | 0 | 4 (T1-Q38, Q39, Q40; Q3-E6 folded into T1-Q17) | 4 / 1 / 1 advisor | 2026-12-02T21:01Z | 2026-12-02T21:14Z |

Find loop stopped after round 3: the register holds 40 rows, the brief's row cap. Round 4 was not run. Per the brief a row cap stops later kinds; fixes for the registered rows proceed (High, then Medium, then Low/Info within the 800-line size cap) and the quality kind will report Blocked (row cap).
