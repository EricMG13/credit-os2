# P15 rounds

| kind | round | lenses | returned | valid | new | invalid | duplicate | cross-section | needs-decision | start UTC | end UTC | agents |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| setup | 0 | baseline | - | - | - | - | - | - | - | 2026-12-02T20:36Z | 2026-12-02T20:45Z | 0 |
| quality | answer key | builder + check | - | - | - | - | - | - | - | 2026-12-02T20:45Z | 2026-12-02T20:49Z | 1 mx-feature, 1 mx-precise |
| quality | 1 | Execute, Inventory, Journeys, Hostile input and permissions | 9 | 6 | 6 | 0 | 1 | 2 | 0 | 2026-12-02T20:49Z | 2026-12-02T21:00Z | 4 mx-feature finders, 1 mx-precise validator |
| quality | 2 | Data and ordering, Operations, Test strength | 13 | 12 | 11 | 0 | 1 | 0 | 1 | 2026-12-02T21:00Z | 2026-12-02T21:24Z | 3 mx-feature finders (3 unused lenses; no repeat of round 1), 1 mx-precise validator |
| quality | 3 | Execute, Inventory, Journeys, Hostile input and permissions | 13 | 12 | 6 | 0 | 1 | 0 | 6 | 2026-12-02T21:17Z | 2026-12-02T21:41Z | 4 mx-feature finders, 1 mx-precise validator |
| quality | 4 | Data and ordering, Operations, Test strength (each capped at 2 findings: row budget) | 4 | 4 | 4 | 0 | 0 | 0 | 0 | 2026-12-02T21:45Z | 2026-12-02T22:17Z | 3 mx-feature finders, 1 mx-precise validator; round cap reached with new=4 -> fix High/Medium only |
| refactoring | 1 | Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable | 9 | 8 | 5 | 0 | 1 | 3 | 0 | 2026-12-02T22:12Z | 2026-12-02T22:32Z | 4 mx-feature finders, 1 mx-precise validator; ledger lens: no open ledger item in OWNED files |
| refactoring | 2 | Complexity, Boundaries | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2026-12-02T22:33Z | 2026-12-02T22:33Z | 2 mx-feature finders (only 2 unused lenses; no repeat of round 1); no reproducer to validate. Measurements: ruff-gate on owned files = 2 I001 (R-008) only; complexity under limits (max C901 12 vs 15); lint-imports 5 kept 0 broken; quality_gate --checks imports 0. new=0 and every lens has run: loop ends |
| refactoring | 3 (confirm) | Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable | 4 | 4 | 3 | 0 | 1 | 0 | 0 | 2026-12-02T22:46Z | 2026-12-02T23:02Z | 4 mx-feature finders, 1 mx-precise validator; new=3 valid Low/Info (R-009..R-011) -> loop restarts: fix Low/Info in one batch, regress, confirm again (round 4 = round cap) |
| refactoring | 3 fix + regress | R-009, R-010, R-011 (one Low/Info batch) | - | - | - | - | - | - | - | 2026-12-02T23:02Z | 2026-12-02T23:05Z | 1 mx-feature fixer, 1 mx-precise review (approve), 1 mx-adversary (R-010, R-011: approve); own+sweep 268 passed, importers 1303 passed |
| refactoring | 4 (confirm, round cap) | Complexity, Boundaries (the two lenses not run in round 3) | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2026-12-02T23:05Z | 2026-12-02T23:08Z | 2 mx-feature finders; ruff-gate on owned files: all checks passed; no import cycle in signal; private imports only the registered R-005; new=0 and every lens has run: loop ends |
