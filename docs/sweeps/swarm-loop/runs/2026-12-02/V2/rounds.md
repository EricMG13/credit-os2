# V2-live rounds

| kind | round | lenses | returned | valid | new | invalid | duplicate | cross-section | needs-decision | start UTC | end UTC | agents |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| quality | 1 | Execute, Inventory, Journeys, Hostile input and permissions | 8 | 1 | 1 | 1 (V2-Q03) | 3 | 1 (V2-Q02b, split) | 3 (V2-Q02, V2-Q04, V2-Q05) | 20:47 | 20:58 | 4 mx-feature finders + 1 mx-precise validator (+1 mx-precise answer-key review) |
| quality | 2 | Data and ordering, Operations, Test strength (3: no other lens was eligible without a consecutive repeat) | 14 | 10 | 10 | 4 (V2-Q10, V2-Q14, V2-Q15, V2-Q17) | 0 | 0 | 0 | 20:55 | 21:30 | 3 mx-feature finders + 1 mx-precise validator |
| quality | 3 | Execute, Inventory, Journeys, Hostile input and permissions | 8 | 3 | 3 | 0 | 3 (merged into V2-Q20, V2-Q23, V2-Q21) | 0 | 2 (V2-Q21, V2-Q22) | 21:18 | 21:40 | 4 mx-feature finders + 1 mx-precise validator |
| quality | 4 (cap) | Data and ordering, Operations, Test strength | 11 | 9 | 9 | 1 (V2-Q26) | 0 | 0 | 1 (V2-Q27) | 21:24 | 21:52 | 3 mx-feature finders + 1 mx-precise validator |

## Answer-key review (mx-precise, read-only, 2026-12-02 ~20:55Z)

Unmapped entry points: 0. Appended (append-only) F61–F63 (owned modules outside the entry-point list, written exclusions that keep them in finder scope) and T532–T535 (superseding T264, T246, T177 citations; T534 states the ruling's three-write bound).
Controller ruling for validation: rows whose cited oracle the review found silent or contrary are treated as `code-only` (crash/inconsistency only, never a value pass): T001, T028, T029, T030, T032, T039, T041, T046, T047, T055, T065, T075, T082, T088, T154, T156, T177, T246, T262, T263, T264, T271, T272, T289, T308, T327, T336, T345, T354, T363, T372, T381, T390, T399, T408, T417, T426, T435, T444, T453, T462, T471, T480, T489, T498, T507, T516, T525; feature-level F11, F12, F13, F26 citations likewise.


Quality find loop stopped at the round cap (round 4 new = 9 > 0). Per contract: FIX and REGRESS validated High and Medium only (V2-Q01, V2-Q09, V2-Q20), then report quality Blocked (round cap). Low and Info rows stay open for the owner/next sweep.

| kind | round | lenses | returned | valid | new | invalid | duplicate | cross-section | needs-decision | start UTC | end UTC | agents |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| refactoring | 1 | Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable | 13 | 8 (R01,R02,R04,R06,R07,R08,R09,R12) | 12 | 0 (3 probes rejected, rows kept on valid probes/measurements) | 1 (R1-DUP-3 into R03) | 0 (R08 wider copies noted) | 4 (R03,R05,R10,R11) | 22:00 | 22:16 | 4 mx-feature finders + 1 mx-precise validator |
| refactoring | 2 | Complexity, Boundaries (2: only never-run lenses; round-1 lenses barred consecutively) | 8 | 5 (R16-R20) | 8 | 0 | 0 | 3 (R13,R14,R15) | 0 | 22:06 | 22:10 | 2 mx-feature finders + 1 mx-precise validator |
| refactoring | 3 | Defects, Duplicated truth, Dead and unreachable | 15 | 6 (R21,R23,R27,R29,R30 + R22 cross-section) | 13 | 1 (R25) | 2 (R24->R32, R26->Q23) | 1 (R22) | 6 (R28,R31,R32,R33,R34,R35) | 22:08 | 22:17 | 3 mx-feature finders + 1 mx-precise validator |
| refactoring | 4 | Ledger reconciliation, Complexity, Boundaries (hidden noqa) | 5 | 3 (R36,R37,R40; all Info) | 0 | 1 (R39) | 1 (R38->R33) | 0 | 0 | 22:11 | 22:18 | 3 mx-feature finders + 1 mx-precise validator; round cap and 40-row cap reached |
| optimization | 1 | Deterministic work counts, Memory, Test critical path, Offline latency (timed lenses run alone; the two deterministic lenses ran together) | 7 | 3 (O01, O02, O03) | 3 | 0 | 0 | 1 (O05) | 0 | 22:26 | 22:50 | 4 mx-feature finders + 1 mx-precise validator; memory lens clean (0 over 15%); O04 below threshold |
| optimization | 2 (confirm) | Deterministic work counts, Offline latency (re-measured on the fixed tree; timed lens alone) | 1 | 1 (O08) | 1 | 0 | 0 | 0 | 0 | 22:58 | 23:14 | 2 mx-feature finders + 1 mx-precise validator (validator re-run after a container restart); also reviewer Lows O06, O07 from V2-O03 reviews |
| optimization | 3 (confirm) | Deterministic work counts, Offline latency (timed lens alone) | 1 | 1 (O09) | 1 | 0 | 0 | 0 | 0 | 23:20 | 23:32 | 2 mx-feature finders + 1 mx-precise validator |
| optimization | 4 (confirm, last) | Deterministic work counts, Offline latency (timed lens alone) | 2 | 2 (O10, O11) | 2 | 0 | 0 | 0 | 0 | 23:44 | 00:00 | 2 mx-feature finders + 1 mx-precise validator (validator re-run after a container restart); round cap reached with new rows |

After round 4: the V2-O10 guard test was compacted to keep the kind within its 800-line size cap (917 -> 800; 214eb92eb, 6e760c5c4; test-only; mx-precise rerun of all four mutants, Low only). Final regress and final-tree checks ran 00:25–00:50Z on 2026-12-03.
