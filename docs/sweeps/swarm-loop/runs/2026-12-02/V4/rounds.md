# V4 rounds

| kind | round | lenses | returned | valid | new | invalid | duplicate | cross-section | needs-decision | start UTC | end UTC | agents |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| quality | 1 | Execute, Inventory, Journeys, Hostile input and permissions | 7 findings from 4 finders (journeys 0) | 6 root causes valid or cross-section (A,B,C,D + passive-breach decision) | 7 rows | 0 (probe D cp4 lines invalid as written) | 1 (execute A = inventory A) | 2 (E readiness.py, F execution.py) | 1 (V4-Q-03) | 2026-12-02T20:50:05Z | 2026-12-02T21:05:49Z | 4 mx-feature finders, 1 mx-feature builder, 1 mx-precise validator |
| quality | 2 | Data and ordering (two finders, CP-0..CP-2 and CP-3..CP-6), Operations, Test strength | 6 findings + 1 variant of V4-Q-04 | 5 (I, J, K, L, call_scale) + 1 decision (H) | 6 rows | 1 (G unreachable) | 1 ("1 000x" -> V4-Q-04) | 0 | 2 (V4-Q-08, V4-Q-13) | 2026-12-02T21:05:49Z | 2026-12-02T21:25:06Z | 4 mx-feature finders, 1 mx-precise validator |
| quality | 3 | Execute, Hostile input, Inventory, Journeys (CP-2/3/5/6 and display spelling) | 6 findings + 1 answer-key discrepancy | 2 (M cross-section, N) + 1 decision (S) | 3 rows | 1 (O unreachable) | 3 (P, Q -> V4-Q-05; R -> V4-Q-09) | 1 (V4-Q-14 display.py) | 1 (V4-Q-16) | 2026-12-02T21:25:06Z | 2026-12-02T21:32:06Z | 4 mx-feature finders, 1 mx-precise validator |
| quality | 4 | Data and ordering, Operations, Test strength (two finders) | 5 test-strength findings (data 0, operations 0) | 3 (U, V, W) + 1 decision (X) | 4 rows + 1 deferred | 1 (T probe cannot fail; gap real, deferred V4-Q-21) | 0 | 0 | 1 (V4-Q-20) | 2026-12-02T21:32:06Z | 2026-12-02T21:49:06Z | 4 mx-feature finders, 1 mx-precise validator |
| refactoring | 1 | Ledger reconciliation, Duplicated truth, Complexity, Dead and unreachable | 13 candidates (ledger 0, dup 4, complexity 4, dead 4 + 1 info) | 10 valid (1 High behavioural V4-R-07, 2 Medium, 6 Low, 1 Info) | 12 rows | 0 | 0 | 0 (cross-section note on V4-R-09) | 2 (V4-R-06 wording, V4-R-10) + 1 not-a-defect (V4-R-11) | 2026-12-02T23:00:25Z | 2026-12-02T23:10:00Z | mx-feature x4, mx-precise validator |
| refactoring | 2 | Defects, Boundaries, Duplicated truth (vs rest of src), Dead and unreachable (chains, params, fields) | 8 candidates (defects 1, boundaries 4, dup 2, dead 1) | 4 valid (all Low) | 8 rows | 0 | 0 (dead chains = V4-R-09) | 3 (V4-R-14, 15, 16) | 1 (V4-R-20) | 2026-12-02T23:07:31Z | 2026-12-02T23:15:00Z | mx-feature x4, mx-precise validator |
| refactoring | 3 | Defects via drifted copies (x2 scopes), Duplicated truth within file, Dead and unreachable (behaviour) | 4 candidates (drift-a 1, drift-b 1, within 2, reach 0) | 4 valid (1 High, 1 Medium, 2 Low; all at base) | 4 rows | 0 | 0 | 0 | 0 | 2026-12-02T23:12:03Z | 2026-12-02T23:15:00Z | mx-feature x4, mx-precise validator |
| refactoring | 4 | Defects via drifted copies: cp4 quote/sentence, cp5/cp6 numbers and screens, phrase-regex builders, cp0-cp2 vs readiness/quality/envelope | 3 candidates (cp4 1, cp5/cp6 1, builders 1, cp0-cp2 0) | 3 valid (3 Medium, all at base; one is an incomplete fix of V4-Q-05) | 3 rows | 0 | 0 (V4-R-25 linked to V4-Q-05) | 0 | 0 | 2026-12-02T23:14:28Z | 2026-12-02T23:18:00Z | mx-feature x4, mx-precise validator |

## Optimization

KIND_START `25e285c6d` (product tree `516e79aab`, the final refactored tree).

### Round 1 (00:38:14Z start)

Lenses: test critical path (o1-tests), then deterministic work counts and offline screen latency (o1-work). They run one after the other, so only one finder measures at a time.
