# T1 rounds

| round | kind | lenses | returned | valid | new | invalid | duplicate | cross-section | needs-decision | agents (finder/validator/other) | start UTC | end UTC |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Q-1 | quality | Execute, Inventory, Journeys, Hostile input and permissions | 28 probe-backed findings from 4 finders (25 after dedupe) | 16 | 16 | 4 (Q1-A9, A10, A11, B8) | 3 (A6, A7, A8 -> T1-Q06) | 0 | 2 (T1-Q17, T1-Q18) | 4 / 2 / 1 builder | 2026-12-02T20:18Z | 2026-12-02T20:32Z |
| Q-2 | quality | Data and ordering, Operations, Test strength | 19 (4 + 4 + 11) | 18 | 18 (13 rows after grouping test-strength gaps by module, T1-Q19..Q31) | 1 (Q2-C4) | 0 | 0 | 0 | 3 / 2 | 2026-12-02T20:34Z | 2026-12-02T21:00Z |
