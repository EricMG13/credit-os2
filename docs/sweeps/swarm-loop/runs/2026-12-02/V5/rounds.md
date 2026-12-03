# V5-financial rounds

| kind | round | lenses | returned | valid | new | invalid | duplicate | cross-section | needs-decision | start UTC | end UTC | agents |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| quality | 1 | execute, inventory, journeys, hostile input | 4 finders, 8 findings (5 groups) | 4 (1 cross-section) | 5 rows | 0 | 0 | 1 (V5-Q03) | 2 (V5-Q04, V5-Q05) | 20:44 | 20:57 | builder 1, finders 4, validator 1 |
| quality | 2 | data and ordering, operations, test strength (only 3 eligible: no lens repeats consecutively) | 3 finders, 9 findings (8 groups) | 9 (2 cross-section) | 9 rows | 0 | 0 | 2 (V5-Q06, V5-Q07) | 0 | 21:00 | 22:37 | finders 3, validator 1 |
| quality | 3 | execute, inventory, journeys, hostile input (focus on least-examined modules) | 4 finders, 2 findings | 1 | 1 row (V5-Q15) | 0 | 1 (V1 -> V5-Q05) | 0 | 0 | 22:38 | 22:47 | finders 4, validator 1 |
| quality | 4 | data and ordering, operations, test strength (final round; focus on least-examined modules) | 3 finders, 6 findings (6 groups) | 4 groups -> 7 rows | 7 rows (V5-Q16..Q22) | 2 (P1 optimization lead -> optimization kind; T4 probe did not finish) | 0 | 0 | 0 | 22:48 | 23:40 | finders 3, validator 1 |
| refactoring | 1 | ledger reconciliation, defects, duplicated truth (jscpd), dead and unreachable | 4 finders, 9 findings (5 groups) | 5 groups -> 6 rows | 6 rows (V5-R01..R06) | 0 | 0 | 0 | 1 (V5-R06) | 23:55 | 00:01 | finders 4, validator 1 |
| refactoring | 2 | complexity, boundaries (only 2 eligible: no lens repeats consecutively) | 2 finders, 9 findings (8 groups + 1 duplicate) | 8 groups -> 8 rows | 8 rows (V5-R07..R14) | 0 | 1 (B5 -> V5-Q03) | 1 (V5-R13) | 2 (V5-R11, V5-R12) | 23:57 | 00:05 | finders 2, validator 1 |
| refactoring | 3 | ledger reconciliation, defects, duplicated truth, dead and unreachable | 4 finders, 6 findings (5 groups) | 3 groups -> 3 rows | 3 rows (V5-R15..R17) | 2 (G1 report-header stamp, G2 period prologue: acceptable clones, required fields / different rules) | 0 | 0 | 0 | 00:01 | 00:18 | finders 4, validator 1 |
| refactoring | 4 | complexity, boundaries | 2 finders, 0 findings | 0 | 0 | 0 | 0 | 0 | 0 | 00:05 | 00:07 | finders 2 (validated with round 3) |
| refactoring | 5 (confirm) | defects, duplicated truth (on the fixed tree) | 2 finders, 2 findings (1 group) | 0 inside owned | 1 row (V5-R18, cross-section) | 0 | 1 (same root cause from both finders) | 1 (V5-R18) | 0 | 00:33 | 00:38 | finders 2, validator 1 |
| optimization | 1 | work counts, test critical path, offline latency, memory (one measuring finder at a time) | 4 finders, 4 findings | 4 | 4 rows (V5-O01..O04) | 0 | 0 | 0 | 0 | 00:40 | 01:30 | finders 4 (memory finder relaunched after a container restart), validator 1 |
| optimization | 2 (confirm 1, on the fixed tree) | work counts, memory | 2 finders, 1 finding | 1 | 1 row (V5-O05) | 0 | 0 | 0 | 0 | 01:42 | 01:55 | finders 2, validator 1 |
| optimization | 3 (confirm 2, on the final tree) | test critical path, offline latency (one measuring finder) | 1 finder, 0 findings | 0 | 0 | 0 | 0 | 0 | 0 | 02:49 | 02:58 | finder 1 |
