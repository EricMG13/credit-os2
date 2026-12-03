# P10 rounds

| round | kind | lenses | finders | validators | returned | valid | new | invalid | duplicate | cross-section | needs-decision | start UTC | end UTC |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Q1 | quality | Execute, Inventory, Journeys, Hostile input | 4 mx-feature | 1 mx-precise | 14 (7+3+3+1) | 12 (11 valid + 1 needs-decision after split into 13 root causes) | 12 | 1 (C8) | 3 (dedupe) | 0 (twins in workflow.py noted) | 1 (Q-12) | 20:21 | 20:32 |
| Q2 | quality | Data and ordering, Operations, Test strength | 3 mx-feature | 1 mx-precise | 12 (6+3+3) | 7 valid + 2 needs-decision | 9 | 2 (D6, D9) | 1 (D8 -> Q-04) | 0 | 2 (Q-15, Q-20) | 20:29 | 21:13 |
| Q3 | quality | Execute, Inventory, Journeys, Hostile input | 4 mx-feature | 1 mx-precise | 8 (3+1+2+2) | 4 valid owned + 2 cross-section | 6 | 0 | 3 (E1 found by 4 finders) | 2 (Q-27, Q-28 web/src) | 0 | 21:09 | 21:22 |
| Q4 | quality | Data and ordering, Operations, Test strength | 3 mx-feature | 1 mx-precise | 5 (1+2+2, plus 1 unprobed group) | 3 valid + 1 needs-decision | 4 | 2 (G2, G6) | 0 | 0 | 1 (Q-33) | 21:19 | 21:36 |
| R1 | refactoring | Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable | 4 mx-feature | 1 mx-precise | 11 finder rows (RA counted twice) -> 10 candidates | 6 valid (R-01..R-05, R-08) + 4 needs-decision | 10 (+1 cross-section twin) | 0 | 1 (RA two finder rows) | 1 (R-11) | 4 (R-06, R-07, R-09, R-10) | 21:55 | 22:05 |
| R2 | refactoring | Complexity, Boundaries (only never-run lenses; round-1 lenses not repeated consecutively) | 2 mx-feature | 1 mx-precise | 6 (4+2) | 5 valid + 1 needs-decision | 6 | 0 | 0 | 0 | 1 (R-12) | 22:01 | 22:21 |
| R3 | refactoring | Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable | 4 mx-feature | 1 mx-precise | 9 (3+2+3+1) | 6 valid + 1 needs-decision | 7 | 1 (R-22) | 1 (ledger F2 = dup F1+F2; split into 2 root causes) | 0 | 1 (R-25) | 22:22 | 22:32 |
| R4 | refactoring | Complexity, Boundaries | 2 mx-feature | 1 mx-precise | 3 (1+2) | 2 valid (R-26, R-27) | 2 (+2 cross-section) | 0 | 0 | 2 (R-28, R-29) | 0 | 22:33 | 22:42 |
| O1 | optimization | Test critical path, Offline latency, Memory, Deterministic work counts (one finder at a time) | 4 mx-feature (sequential) | 1 mx-precise | 2 (0+1+1+0) | 1 (O-02) | 1 | 1 (O-01) | 0 | 0 | 0 | 23:10 | 23:28 |
| OC (confirm) | optimization | Test critical path, Offline latency, Memory, Deterministic work counts (one finder at a time; work-count finder relaunched once after a container restart) | 5 mx-feature runs (4 lenses; 1 lost to restart) | 1 mx-precise | 1 (0+0+0+1) | 0 | 0 | 1 (O-03) | 0 | 0 | 0 | 23:37 | 00:01 |
