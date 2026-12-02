# P02 rounds

| kind | round | lenses | returned | valid | new | invalid | duplicate | cross-section | needs-decision | start UTC | end UTC | agents |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| quality | 1 | Execute, Inventory, Journeys, Hostile input and permissions | 4 finders returned; 4 raw findings (ex 0, inv 2, jr 1, hi 1); 3 after dedupe | 1 | 1 | 1 | 1 (jr+inv merged into Q-01) | 1 (Q-03 cp2g) | 0 | 20:56:30Z | 21:03Z | 4 mx-feature finders, 1 mx-precise validator |
| quality | 2 | Data and ordering, Operations, Test strength (only never-run lenses; 3 finders) | 3 finders returned; 8 raw (do 1, op 1, ts 6); 8 after dedupe | 6 | 6 | 1 (Q-04) | 0 | 0 | 1 (Q-05) | 21:02Z | 21:30Z | 3 mx-feature finders, 1 mx-precise validator |
| quality | 3 | Execute, Inventory, Journeys, Hostile input and permissions (focus cp1a-cp1d) | 4 finders returned; 9 raw (ex3 4, inv3 2, jr3 1, hi3 2); 4 after dedupe | 1 (Q-12) | 1 | 1 (Q-15) | 5 (merged into Q-12, Q-13) | 0 | 2 (Q-13, Q-14) | 21:19Z | 21:30Z | 4 mx-feature finders, 1 mx-precise validator |
| quality | 4 | Data and ordering, Operations, Test strength (focus cp1a-cp1d store paths, forecast, periods) | 3 finders returned; 2 raw (do4 2, op4 0, ts4 0; ts4 ran 64 mutants against a 40 cap, all killed); 1 root cause split a/b | 1 (Q-16a) | 1 | 0 | 0 | 1 (Q-16b schema.py) | 0 | 21:31Z | 21:52Z | 3 mx-feature finders, 1 mx-precise validator |

Quality find loop stopped at the round cap (round 4 produced a new valid finding). Per contract: fix and regress the validated High and
Medium only (Q-01, Q-12, Q-16a); Low test gaps Q-06..Q-11 stay open; kind reported Blocked (round cap).

Quality FIX (round cap path): Q-01 (1 fix round), Q-16a (2 rounds: 9f323d7e2, f0bf06611 fixing an adversary Medium), Q-12 (3 rounds:
f98d26366, a93de6bc5, then mx-autonomous plan and a fresh mx-feature 5ea746b55). Agents: 6 mx-feature/mx-scaffold implementers, 1 mx-autonomous,
6 mx-precise reviews, 5 mx-adversary reviews. REGRESS at 5ea746b55: probes for fixed rows exit 0 (8), all others exit 1 (16); section, extended
and launch tests green; gates code/imports 0. No CONFIRM round (kind stopped at the round cap).

| refactoring | 1 | Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable | 4 finders returned; 8 raw (ledger 0 open; rd 2, dt 3, dd 2); 6 after dedupe (rd+dt named-operands merged into R-03) | 4 (R-01, R-02, R-03, R-05) | 4 | 0 | 1 | 0 (R-02 fix is cross-section, row valid) | 2 (R-04, R-06) | 22:13Z | 22:25Z | 4 mx-feature finders, 1 mx-precise validator |
| refactoring | 2 | Complexity, Boundaries | 2 finders returned; 7 raw (cx 2, bd 5); 7 after dedupe | 1 (R-10) | 1 | 0 | 1 (R-08 → R-02) | 3 (R-11, R-12, R-13) | 2 (R-07, R-09) | 22:13Z | 22:26Z | 2 mx-feature finders, 1 mx-precise validator |
| refactoring | 3 | Defects, Duplicated truth, Dead and unreachable (never consecutive with round 2; Ledger not rerun: no open ledger item) | 3 finders returned; 3 raw (rd3 0, dt3 2, dd3 1); 3 after dedupe | 0 | 0 | 3 (R-14, R-15, R-16) | 0 | 0 | 0 | 22:27Z | 22:33Z | 3 mx-feature finders, 1 mx-precise validator |

Refactoring find loop stopped after round 3: new = 0 and every lens (Ledger reconciliation, Defects, Duplicated truth, Dead and
unreachable, Complexity, Boundaries) has run. FIX: R-03 (Medium) first; Low batch R-01, R-05, R-10. Decision rows R-04, R-06, R-07, R-09;
deferred cross-section R-02, R-08, R-11, R-12, R-13.

Refactoring FIX: R-03 (1 round, b84c32e6f, mx-feature), R-01/R-05/R-10 (1 round, e79796b91, mx-scaffold). Reviews: 2 mx-precise PASS (no
High/Medium; one Low on R-03's test). No mx-adversary (pure structural moves, no money arithmetic, ordering or trust-boundary change).
Size from KIND_START c4af255b2: 155 lines (cap 800). REGRESS at 12b86eaa2: fixed-row probes exit 0 (13), all others exit 1 (28); section +
sweep tests 973 passed; importers and extended net 941 + 77 passed; test_cpos_launch 1140 passed, 1 skipped; gate code 0, lint-imports 5
kept 0 broken. CONFIRM = round 4 (Complexity, Boundaries, Ledger reconciliation; not consecutive with round 3's lenses), started 22:40Z.

| kind | round | lenses | returned | valid | new | invalid | duplicate | cross-section | needs-decision | start UTC | end UTC | agents |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| refactoring | 4 (CONFIRM) | Complexity, Boundaries, Ledger reconciliation | 3 finders returned; 2 raw (cx4 1, bd4 1, rl4 0); 2 after dedupe | 0 new | 0 | 0 | 1 (R-17 → R-01, fix incomplete) | 1 (R-18, root cause of R-11..R-13) | 0 | 22:40Z | 22:50Z | 3 mx-feature finders, 1 mx-precise validator |

Confirm round: new = 0. R-17 reopens R-01 (its fix left the sibling unit-clause copy); completed as R-01's second fix round (Low, does not
count toward the fix-round limit). Round cap reached, so no fifth FIND round re-confirms that 2-line completion; it is regressed and reviewed.

REGRESS at b162e0d8d (after the R-01 completion): section + sweep + credit snapshot 1052 passed; importers/extended 941 passed;
test_cpos_launch 1140 passed, 1 skipped; gate code 0; lint-imports 5 kept 0 broken. Refactoring kind: Clean.

## Optimization (on the final refactored tree 45e8ede7f; one finder measuring at a time)

| kind | round | lens | result | start UTC | end UTC | agents |
|---|---|---|---|---|---|---|
| optimization | 1 | Test critical path (`ot`) | no candidate: owned code 0.39 s of 86.65 s profiled (0.45%) in the two slowest launch tests; a 15% suite gain (~39 s) is out of reach from owned files. Baselines (single runs): own+importers 1172 passed 20.60 s; test_cpos_launch 1140 passed 1 skipped 258.9 s. Non-owned hot spots noted for their sections: model/redact.py `_spans` 7.4% self, handoff_delivery `hide_comments` 7.9 s cum, test helper `usd_only_examples` 4.75 s, fsync 3.25 s | 22:49Z | 22:55Z | 1 mx-feature finder |
| optimization | 2 | Offline latency and deterministic work counts (`ol`) | no candidate accepted. Baseline `cp1_issues` (test_cpos_cp1_check fixture, 200 calls/sample, K=5 after warm-up): median 2.358 ms, IQR 0.106; `money_unit` median 0.112 ms, IQR 0.001. Work count: one `cp1_issues` call parses `_table` 20 times for 6 distinct headings (probe ol-cp1-issues-table-reparse, exit 1). Trial memo (scratch copy): median 2.406 → 2.206 ms (8.3%, IQRs 0.191/0.297) — below the 10% floor and below 2x IQR; not a hot path (owned code 0.45% of profiled launch time), so the 70% call reduction does not meet "on a hot path"; risk 3 (shared mutable row lists). Score 1x2/3 = 0.7 < 2.0. Not implemented. Forecast/periods entry points not timed in this lens (taken up by the memory finder) | 22:55Z | 22:56Z | 1 mx-feature finder |
| optimization | 3 | Memory (`om`) + forecast/periods latency gap | memory: no candidate (model_files peak 162.8 KB, cur 19.8 KB; trial moves peak <1%; history peak 9%, below 15%). Latency: model_files(history=True) median 4.896 ms IQR 0.041, history 1.405 ms IQR 0.062, reported_forecast_years 0.778 ms IQR 0.008, cp1_issues 2.312 ms IQR 0.002. One candidate O-01: 10 `_tables` parses of one CP-1 text per model_files call; trial one-slot cache 3.064 → 1.683 ms (history=False) and 4.569 → 3.204 ms (history=True), two A/B rounds, >= 10% and >= 2x IQR; behaviour intact (570 tests). Accepted for implementation (score 4.5) | 22:57Z | 23:00Z | 1 mx-feature finder |
| optimization | 4 (CONFIRM) | Work counts and offline latency on the final tree (`oc`) | after-measurement (om-measure, K=5 after warm-up): model_files(history=True) median 3.268 ms IQR 0.425; history=False 1.897 ms IQR 0.150; history 1.286 ms IQR 0.020; reported_forecast_years 0.885 ms IQR 0.019; cp1_issues 2.322 ms IQR 0.076; per model_files(history=True): `_tables` 1, `reader_passages` 1 (O-01 holds). Owned code: no candidate (period_tables 3x = 3.8% of model_files; `_cells` hoist ~1%: rejected). One candidate O-02 in method_scripts_cp1c.py: validated cross-section, not hot. New valid in-section: 0 | 23:14Z | 23:18Z | 1 mx-feature finder, 1 mx-precise validator |

O-01 FIX: 20dcc67bc (mx-feature) then the Low batch c118cea22 (public `parse` signature restored, shared tables through private `_parse`;
history literal test). Reviews: mx-precise PASS x2, mx-adversary no regression (52 hand + 1,500 fuzz cases, history bytes equal on 5
fixtures). The adversary also found pre-existing Q-19 (validated Low, open). Optimization size from 45e8ede7f: 140 lines. Kind: Clean.
