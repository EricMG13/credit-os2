# P04 rounds

| round | kind | lenses | finders | validators | returned | valid | new | invalid | duplicate | cross-section | needs-decision | start UTC | end UTC |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Q-R1 | quality | Execute, Inventory, Journeys, Hostile input and permissions | 4 (mx-feature) + 1 builder (mx-feature) | 1 (mx-precise) | 17 raw (13 after dedupe; 4 merged duplicates) | 7 (Q01, Q02, Q06, Q07, Q08, Q11, Q14) | 7 | 4 (Q09, Q10, Q12, Q13) | 4 | 2 (Q04, Q05) | 1 (Q03) | 2026-12-02T20:20Z | 2026-12-02T20:29Z |
| Q-R2 | quality | Data and ordering, Operations, Test strength | 3 (mx-feature) | 1 (mx-precise) | 18 raw (15 after dedupe) | 9 (Q16-Q24) | 9 | 5 (R01, R03, R04, R06, R15) | 3 | 0 | 1 (Q15) | 2026-12-02T20:25Z | 2026-12-02T20:52Z |

Invalid rulings from round 2 on are logged here, not in the register (keeps the 40-row cap for later kinds):
- R01 cp8 observation dated after run as-of accepted — invalid: `Upstream.as_of` is the period of the run-level counts; a later market quote is legitimate; no oracle. probe q2-ops-cp8-realized-after-run-asof.probe sha256 4602b599f7add1c375c89fd1a9377e830f354e565f3ac0a4c1db1bb446c92925
- R03 cp2g select_cp1 ValueError escapes validation — invalid: documented fail-closed (`src/deploy_vii/methods/cp2g.md:46`). probe q2-data-cp2g-select-cp1-valueerror-escapes.probe sha256 3000a83a5aa92a1c74e240d23ab9f0f2ca04ff3ad77e2fac3aa69a68c3339ecc
- R04 cp2g overpayment sum in thread context — invalid: unreachable (AMOUNT_PATTERN bounds digits; nothing sets a thread context). probe q2-data-cp2g-overpay-check-thread-context.probe sha256 c2b7e2155e9ecea1b58efd2589160f016d70772812a7732b952615f1522bc7fe
- R06 cp2h known text-only T2H.6 fact crash — invalid: CP-2G never writes such a fact. probe q2-data-cp2h-known-text-fact-crash.probe sha256 979d756a0aa1ce2e1636d0e3fb418c28b151120f4bbed64e6f9d3ce5ce8b5a70
- R15 cp8 _authority invariant / dedup / NC reason swap — invalid as submitted (no reproducer); Info.
| Q-R3 | quality | Execute, Inventory, Journeys, Hostile input and permissions | 4 (mx-feature) | 1 (mx-precise) | 6 raw (5 after dedupe) | 3 (Q25, Q26, Q28) | 3 | 1 (T04 multiple-rounding part) | 1 | 0 | 2 (Q27, Q29) | 2026-12-02T20:35Z | 2026-12-02T21:05Z |
| Q-R4 | quality | Data and ordering, Operations, Test strength | 3 (mx-feature) | 1 (mx-precise) | 8 raw (8 after dedupe) | 6 (Q30-Q33 new; U06 merged into Q17, U08 merged into Q20) | 4 | 2 (U02, U03) | 2 (merges) | 0 | 0 | 2026-12-02T21:00Z | 2026-12-02T22:40Z |

Invalid rulings, round 4:
- U02 cp8 RULES absence message names no field — invalid: by design (protocol section 2; same rule in cp3d.py:2777-2787, cp2e.py:2157). probe q4-ops-cp8-rules-absence-no-field.probe sha256 prefix 989f1573602b7831
- U03 cp8 identical field-less lines for a missing Prior Case record — invalid: documented "one defect, one issue, never de-duplicated" (cp8.py:570), mirrors readiness.citation_issues; bounded_issues counts cut lines. probe q4-ops-cp8-missing-prior-case-identical-lines.probe sha256 prefix 80b08f616dbc104e

Quality find loop stopped at the round cap (round 4 had 4 new valid findings). Per contract: fix and regress validated High and Medium, then report quality Blocked (round cap). Low and Info rows stay open.
