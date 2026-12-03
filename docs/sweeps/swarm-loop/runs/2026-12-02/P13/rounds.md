# P13 rounds

| round | kind | lenses | agents (finders/validators/other) | returned | valid | new | invalid | duplicate | cross-section | needs-decision | start UTC | end UTC |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Q-builder | quality | answer key (features.csv 46 rows, tests.csv 399 rows) | 0/0/1 builder | 1 | - | - | - | - | - | - | 20:16Z | 20:20Z |
| 1 | quality | Execute, Inventory, Journeys, Hostile input and permissions | 4/1/0 | 3 (exec 1, inv 0, jour 0, host 2) | 3 | 3 | 0 | 0 | 0 | 0 | 20:20Z | 20:29Z |
| 2 | quality | Data and ordering, Operations, Test strength | 3/1/0 | 12 (data 2, ops 1, tstr 9) | 12 | 11 (Q13 duplicate-of Q11) | 0 | 1 | 0 | 0 | 20:29Z | 23:08Z (validator ran mutants against a 92-file broader set, 2h14m) |
| 3 | quality | Execute, Inventory, Journeys, Hostile input and permissions | 4/1/0 | 5 (exec 0, inv 1, jour 1, host 3) | 4 | 4 | 0 | 0 | 1 (Q18 deploy_vii) | 0 | 20:42Z | 21:05Z |
| 4 | quality | Data and ordering, Operations, Test strength | 3/3/0 (validator part 2 re-run after a container restart) | 11 (data 1, ops 1, tstr 9) | 9 | 6 registered (Q22-Q27); 3 valid Low not registered (40-row cap): websearch key redaction unguarded, websearch bounds unguarded, web_handoff quote check W9/W17 unguarded | 2 (Q21 log paths: owner ruling R13 accepts paths; tstr T8 depth-gate equivalent/no oracle) | 0 | 0 | 0 | 21:00Z | 01:45Z |
| R-1 | refactoring | Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable | 4/1/0 | 8 (ledg 0, def 1, dup 2, dead 5) | 6 | 6 | 2 (R02 two independent ruled caps; R08 used by another section's tests) | 0 | 0 | 0 | 23:30Z | 23:43Z |
| R-2 | refactoring | Complexity, Boundaries | 2/1/0 | 7 (cplx 5, bnd 2) | 2 | 2 | 4 (R12-R15 flat signatures whose callers are outside OWNED) | 0 | 1 (R10) | 0 | 23:38Z | 23:44Z |
| R-4 | refactoring | Complexity, Boundaries | 2/0/0 | 0 (cplx 0: no function >60 lines or nesting >4; bnd 0: lint-imports 5 kept 0 broken) | 0 | 0 | 0 | 0 | 0 | 0 | 23:49Z | 23:52Z |
| R-3 | refactoring | Duplicated truth, Dead and unreachable, Defects | 3/1/0 | 5 (dup 2, dead 1, def 2) | 3 | 3 | 0 | 0 | 0 | 2 (R16, R20) | 23:45Z | 23:54Z |
| R-C (confirm) | refactoring | Defects, Duplicated truth, Dead and unreachable, Complexity and Boundaries on the fixed tree 190f8a771 | 4/1/0 | 2 (def 0, dup 2, dead 0, cplx/bnd 0) | 0 | 0 | 1 (C2 request() header plumbing: different send contracts on a ruled trust-boundary class, code-only oracle) | 1 (C1 MAX_TEXT_CHARS twice = P13-R02, ruled caps) | 0 | 0 | 00:12Z | 00:15Z |
| O-1 | optimization | Test critical path (baseline 5ccf2e783) | 1/0/0 | 0 (section median 12.37 s, IQR 0.16 s; no OWNED path can give 15%) | 0 | 0 | 0 | 0 | 0 | 0 | 01:53Z | 01:55Z |
| O-2 | optimization | Offline latency | 1/0/0 | 0 (every pure path < 3 ms; PDF child fixed ~115 ms, slimming scores 0.8 < 2.0) | 0 | 0 | 0 | 0 | 0 | 0 | 01:55Z | 01:57Z |
| O-3 | optimization | Memory (tracemalloc) | 1/1/0 | 2 (A `_norm_text` peak -79%, score 3.0; B `_indented_json` peak -41%, score 3.0-5.0) | 2 accepted by validator | 0 registered (40-row register cap reached) | 0 | 0 | 0 | 0 | 01:57Z | 02:18Z |
