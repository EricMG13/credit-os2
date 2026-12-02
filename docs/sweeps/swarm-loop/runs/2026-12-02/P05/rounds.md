# P05 rounds

| kind | round | lenses | returned | valid | new | invalid | duplicate | cross-section | needs-decision | start UTC | end UTC | agents |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| quality | 1 | Execute, Inventory, Journeys, Hostile input and permissions | 15 candidates (exec 5, inv 1, jour 5, host 4) -> 10 root causes | 7 (6 owned + 1 cross-section split) | 10 rows | 0 | 5 merged as duplicates at dedupe | 1 (Q01X) | 3 (Q07, Q09, Q10) | 20:58Z | 21:08Z | 4 mx-feature finders; 1 mx-precise validator (dispatched 21:09Z) |
| quality | 2 | Data and ordering, Operations, Test strength (K=3 forced: only 3 lenses not run in round 1) | 13 candidates (data 6, ops 1, test 6) -> 8 root causes | 7 | 7 | 1 (Q11 not-a-defect) | 5 test-gap probes merged into Q18 | 0 | 0 | 21:09Z | 21:16Z | 3 mx-feature finders; 1 mx-precise validator (dispatched 21:16Z) |
| quality | 3 | Execute, Inventory, Journeys, Hostile input and permissions | 14 candidates (exec 4, inv 0, jour 4, host 6) | 10 (5 Medium, 5 Low) | 13 rows | 0 | 1 (J2 -> Q08) | 1 (Q31) | 2 (Q29, Q30) | 21:16Z | 21:27Z | 4 mx-feature finders; 1 mx-precise validator (21:27Z-21:33Z) |
| quality | — | FIND stopped after round 3 (D-P05-02, row budget) | | | | | | | | | | |
| refactoring | 1 | Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable | 2 candidates (ledger 0, defects 0, dup 1, dead 1) | 1 (R01, Low) | 1 row | 1 (RD1 invalid: jscpd 0.63% < 3% contract target; unifying `_rows` would change CP-3C/CP-4C refusal text; not registered) | 0 | 0 | 0 | 22:00Z | 22:14Z | 4 mx-feature finders; 1 mx-precise validator |
| refactoring | 2 | Complexity, Boundaries (K=2; the other four lenses ran in round 1) | 4 candidates (cx 3, bound 1) | pending | | | | | | 22:06Z | | 2 mx-feature finders; 1 mx-precise validator (dispatched 22:16Z) |
