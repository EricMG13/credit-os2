# P02 rounds

| kind | round | lenses | returned | valid | new | invalid | duplicate | cross-section | needs-decision | start UTC | end UTC | agents |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| quality | 1 | Execute, Inventory, Journeys, Hostile input and permissions | 4 finders returned; 4 raw findings (ex 0, inv 2, jr 1, hi 1); 3 after dedupe | 1 | 1 | 1 | 1 (jr+inv merged into Q-01) | 1 (Q-03 cp2g) | 0 | 20:56:30Z | 21:03Z | 4 mx-feature finders, 1 mx-precise validator |
| quality | 2 | Data and ordering, Operations, Test strength (only never-run lenses; 3 finders) | 3 finders returned; 8 raw (do 1, op 1, ts 6); 8 after dedupe | 6 | 6 | 1 (Q-04) | 0 | 0 | 1 (Q-05) | 21:02Z | 21:30Z | 3 mx-feature finders, 1 mx-precise validator |
| quality | 3 | Execute, Inventory, Journeys, Hostile input and permissions (focus cp1a-cp1d) | 4 finders returned; 9 raw (ex3 4, inv3 2, jr3 1, hi3 2); 4 after dedupe | 1 (Q-12) | 1 | 1 (Q-15) | 5 (merged into Q-12, Q-13) | 0 | 2 (Q-13, Q-14) | 21:19Z | 21:30Z | 4 mx-feature finders, 1 mx-precise validator |
| quality | 4 | Data and ordering, Operations, Test strength (focus cp1a-cp1d store paths, forecast, periods) | 3 finders returned; 2 raw (do4 2, op4 0, ts4 0; ts4 ran 64 mutants against a 40 cap, all killed); 1 root cause split a/b | 1 (Q-16a) | 1 | 0 | 0 | 1 (Q-16b schema.py) | 0 | 21:31Z | 21:52Z | 3 mx-feature finders, 1 mx-precise validator |

Quality find loop stopped at the round cap (round 4 produced a new valid finding). Per contract: fix and regress the validated High and
Medium only (Q-01, Q-12, Q-16a); Low test gaps Q-06..Q-11 stay open; kind reported Blocked (round cap).
