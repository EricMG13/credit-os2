# P13 rounds

| round | kind | lenses | agents (finders/validators/other) | returned | valid | new | invalid | duplicate | cross-section | needs-decision | start UTC | end UTC |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Q-builder | quality | answer key (features.csv 46 rows, tests.csv 399 rows) | 0/0/1 builder | 1 | - | - | - | - | - | - | 20:16Z | 20:20Z |
| 1 | quality | Execute, Inventory, Journeys, Hostile input and permissions | 4/1/0 | 3 (exec 1, inv 0, jour 0, host 2) | 3 | 3 | 0 | 0 | 0 | 0 | 20:20Z | 20:29Z |
| 2 | quality | Data and ordering, Operations, Test strength | 3/1/0 | 12 (data 2, ops 1, tstr 9) | 12 | 11 (Q13 duplicate-of Q11) | 0 | 1 | 0 | 0 | 20:29Z | 23:08Z (validator ran mutants against a 92-file broader set, 2h14m) |
| 3 | quality | Execute, Inventory, Journeys, Hostile input and permissions | 4/1/0 | 5 (exec 0, inv 1, jour 1, host 3) | 4 | 4 | 0 | 0 | 1 (Q18 deploy_vii) | 0 | 20:42Z | 21:05Z |
