# V4 rounds

| kind | round | lenses | returned | valid | new | invalid | duplicate | cross-section | needs-decision | start UTC | end UTC | agents |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| quality | 1 | Execute, Inventory, Journeys, Hostile input and permissions | 7 findings from 4 finders (journeys 0) | 6 root causes valid or cross-section (A,B,C,D + passive-breach decision) | 7 rows | 0 (probe D cp4 lines invalid as written) | 1 (execute A = inventory A) | 2 (E readiness.py, F execution.py) | 1 (V4-Q-03) | 2026-12-02T20:50:05Z | 2026-12-02T21:05:49Z | 4 mx-feature finders, 1 mx-feature builder, 1 mx-precise validator |
| quality | 2 | Data and ordering (two finders, CP-0..CP-2 and CP-3..CP-6), Operations, Test strength | 6 findings + 1 variant of V4-Q-04 | 5 (I, J, K, L, call_scale) + 1 decision (H) | 6 rows | 1 (G unreachable) | 1 ("1 000x" -> V4-Q-04) | 0 | 2 (V4-Q-08, V4-Q-13) | 2026-12-02T21:05:49Z | 2026-12-02T21:25:06Z | 4 mx-feature finders, 1 mx-precise validator |
