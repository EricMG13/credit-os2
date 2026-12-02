# P03 rounds

| kind | round | lenses | returned | valid | new | invalid | duplicate | cross-section | needs-decision | start UTC | end UTC | agents |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| quality | 1 | Execute, Inventory, Journeys, Hostile input and permissions | 4 finders returned 8 items (7 probes + 1 answer-key note) | 2 | 2 | 5 | 0 | 0 | 0 | 20:46:10 | 21:10 | 4 mx-feature finders, 1 mx-precise validator |
| quality | 2 | Data and ordering, Operations, Test strength (only 3 eligible: all others ran in round 1) | 3 finders returned 5 probes + 2 refiled corrected probes | 2 | 2 | 4 | 0 | 1 (P03-Q-009 research) | 0 | 20:58:30 | 21:24 | 3 mx-feature finders (1 resumed to refile), 1 mx-precise validator (resumed once) |
| quality | 3 | Execute, Inventory, Journeys, Hostile input and permissions | 4 finders returned 5 probes + 1 answer-key note | 2 | 2 | 2 | 0 | 1 (P03-Q-019 prompts) | 0 | 21:24:30 | 21:32 | 4 mx-feature finders, 1 mx-precise validator |
| quality | 4 (cap) | Data and ordering, Operations, Test strength | 3 finders returned 10 probes | 8 | 8 | 2 | 0 | 0 | 0 | 21:33 | 22:03 | 3 mx-feature finders, 1 mx-precise validator |
| refactoring | 1 | Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable | 4 finders returned 11 probes (9 root causes after merging 2 pairs) | 6 | 6 | 1 | 2 (merged probes) | 0 | 2 | 22:04:26 | 22:13 | 4 mx-feature finders, 1 mx-precise validator |
| refactoring | 2 | Complexity, Boundaries (only 2 eligible: the other 4 ran in round 1) | 2 finders returned 5 probes | 4 | 4 | 0 | 0 | 1 (P03-R-010 deploy_vii, financial_workflow) | 0 | 22:14 | 22:18 | 2 mx-feature finders, 1 mx-precise validator |
| refactoring | 3 | Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable | 4 finders returned 6 probes | 4 | 4 | 0 | 1 (into P03-R-009) | 0 | 1 | 22:19 | 22:26 | 4 mx-feature finders, 1 mx-precise validator |
| refactoring | 4 | Complexity, Boundaries | 2 finders returned 4 probes (1 reported 0 new) | 0 | 0 | 3 | 1 | 0 | 0 | 22:27 | 22:30 | 2 mx-feature finders, 1 mx-precise validator |
| refactoring | FIX + REGRESS | (fix batches A, B, C; then regress) | 7 rows fixed in 7 commits; 5 rows not attempted (PR size) | - | - | - | - | - | - | 22:31 | 23:13 | 3 mx-feature builders, 3 mx-precise reviewers, 1 mx-adversary (R-004 ordering) |
| optimization | 1 | Test critical path, Offline latency, Memory, Deterministic work counts (sequential, one measuring at a time) | 3 finders 0 findings; 1 finder 1 probe (first work-count run lost to a container restart, rerun) | 0 | 0 | 1 | 0 | 0 | 0 | 23:14 | 23:45 | 4 mx-feature finders (1 rerun), 1 mx-precise validator |
| optimization | confirm | Test critical path, Offline latency, Memory, Deterministic work counts (one finder, sequential), on paths round 1 did not measure | 1 finder, 0 candidates, no probe | 0 | 0 | 0 | 0 | 0 | 0 | 23:47 | 00:03 | 1 mx-feature finder (no candidate to validate) |
