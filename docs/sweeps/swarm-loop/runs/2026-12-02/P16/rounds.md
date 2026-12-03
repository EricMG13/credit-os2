# P16 rounds

| kind | round | lenses | returned | valid | new | invalid | duplicate | cross-section | needs-decision | start UTC | end UTC | agents |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| quality | 1 | Execute, Inventory, Journeys, Hostile input and permissions | 11 findings (qexec 3, qinv 3, qjour 1, qhost 4) | 7 | 10 root causes (7 valid + 3 needs-decision) | 0 | 1 (qhost-4 = qinv-1) | 0 | 3 (Q06, Q07, Q08) | 2026-12-02T20:52:52Z | 2026-12-02T21:10Z | 4 mx-feature finders, 1 mx-precise validator (answer key: 1 mx-feature builder, 1 mx-precise key review; plan: 1 mx-advisor) |
| quality | 2 | Data and ordering, Operations, Test strength (only 3 lenses not run in round 1) | 10 (qops 2, qdata 5, qtest 3) | 6 (E1, E5, E7, 3 Info test gaps) | 8 rows (Q11-Q18) | 1 (E2) | 0 | 0 | 3 (Q13, Q14, Q16) | 2026-12-02T20:58:57Z | 2026-12-02T21:25Z | 3 mx-feature finders, 1 mx-precise validator |
| quality | 3 | Execute, Inventory, Journeys, Hostile input and permissions | 4 (q3exec 2, q3inv 1, q3jour 0, q3host 1) | 1 (G4) | 3 rows new valid/decision/cross (Q19, Q20, Q22) | 1 (G3) | 0 | 1 (Q20, P15) | 1 (Q19) | 2026-12-02T21:13:07Z | 2026-12-02T21:25Z | 4 mx-feature finders, 1 mx-precise validator |
| quality | 4 | Data and ordering, Operations, Test strength | 11 (q4ops 1, q4data 3, q4test 7 Info probes) | 4 root causes (H2, H3, H4, H5 partial) | 5 rows (Q23-Q27) | 2 q4test parts (six-issuers, category format char: killed by existing tests) | 0 | 0 | 1 (Q23) | 2026-12-02T21:27:13Z | 2026-12-02T22:09Z | 3 mx-feature finders, 1 mx-precise validator |

Quality find loop stopped at the round cap (round 4 still produced new valid rows). Per contract: fix and regress the validated High and Medium only (Q11, Q22), then report the kind Blocked (round cap).
| refactoring | 1 | Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable | 4 (r1ledger 0, r1defect 2, r1dup 1, r1dead 1) | 2 (Q30, Q31) + 1 cross-section found by validator (Q29) | 5 rows (Q28-Q32) | 0 | 0 | 1 (Q29) | 2 (Q28, Q32) | 2026-12-02T22:26:07Z | 2026-12-02T22:45Z | 4 mx-feature finders, 1 mx-precise validator |
| refactoring | 2 | Complexity, Boundaries (only lenses not run in round 1) | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2026-12-02T22:38Z | 2026-12-02T22:41Z | 2 mx-feature finders (no validator: nothing returned) |

Refactoring find loop broke after round 2: new = 0 and every lens has run. Measurements: ruff-gate on OWNED all pass (max-complexity 15); jscpd threshold 3: 0 clones (min-tokens 30/min-lines 4: 10 boilerplate clones, 57 lines); lint-imports 5 contracts kept; quality_gate imports 0.
| refactoring | 3 (confirm) | Defects, Duplicated truth | 3 (r3defect 2, r3dup 1) | 1 (Q33 Info) | 2 rows (Q33, Q34) | 0 | 1 (r3defect-2 = r3dup-1) | 0 | 1 (Q34) | 2026-12-02T22:51:21Z | 2026-12-02T22:55Z | 2 mx-feature finders, 1 mx-precise validator |

Confirm round found a new valid row (Q33, introduced by the Q30 fix): loop restarts — fix Q33, then confirm again.

Between confirm rounds: Q33 fixed (122bd6c2e; docstring Low ba18611e0); Q31 round 2 (ab47fa5e8, a review Low); Q35 opened from the Q31 adversary review and fixed (07daa3175, 74ba9a69e; round 2 5f554732f for two review Lows). REGRESS before round 4: all 36 quality probes unchanged from the quality regress; refactoring probes: fixed rows exit 0; Q28, Q32, Q34 (decisions) exit 1; r3dup-copies exits 1 by its own AttributeError (probe defect, Q33 checks). Measurements on 5f554732f: ruff-gate on OWNED all pass; jscpd threshold 3: 0 clones; min-tokens 30/min-lines 4: 10 clones, 57 lines; lint-imports 5 kept; quality_gate imports 0.
| refactoring | 4 (confirm) | Defects, Duplicated truth (+ Dead for new or orphaned symbols); Complexity, Boundaries measured by the controller | 2 (r4defect 1, r4dup 1) | 1 (Q36 Low) | 1 row (Q36) | 1 (r4dup: no observable effect, code-only expectation) | 0 | 0 | 0 | 2026-12-02T23:39:18Z | 2026-12-02T23:52Z | 2 mx-feature finders, 1 mx-precise validator |

Confirm round 4 found a new valid row (Q36, introduced by the Q35 round-2 fix): loop restarts — fix Q36, then confirm again.
| refactoring | 5 (confirm, past the 4-round cap) | Defects (incl. route and GET-query fuzz, parser stress), Duplicated truth + Dead for new/orphaned symbols | 2 (r5dup 2; r5defect 0) | 0 | 0 | 2 (r5dup: structural-count probes, no behavioural disagreement, code-only) | 0 | 0 | 0 | 2026-12-02T23:45Z | 2026-12-02T23:50Z | 2 mx-feature finders, 1 mx-precise validator |

Round 5 ran past the brief's 4-round cap: the controller launched it before applying the cap. Its result (new = 0, every lens run) is recorded as evidence only. The kind's stop state follows the cap rule: round 4 produced a new valid row (Q36 Low), so refactoring is Blocked (round cap). Q36 (Low) was fixed (44e213fe7) because it was a regression from the Q35 fix; nothing found in round 5 was fixed.

Optimization kind start `74d8a7e51` (final refactored tree) at 2026-12-02T23:59:35Z. One finder measured at a time (sequential).
| optimization | 1 | Test critical path, Offline latency, Memory, Deterministic work counts | 4 candidates (o1test 1, o1lat 1, o1mem 0, o1count 2) | 1 acceptable (Q37) | 2 rows (Q37, Q38) | 2 below threshold (O-test-1 canonical_url cache 5.9% of one test; O-count-2 rule_on memo 13.3-14.5% on this tree) | 0 | 1 (P15 issuers.add_issuer cost, unmeasured as a change) | 1 (Q38 synchronous=NORMAL) | 2026-12-02T23:59:35Z | 2026-12-03T00:31Z | 4 mx-feature finders (sequential), 1 mx-precise validator |

Round 1 notes: O-count-2 rises to 19.5-22.3% once Q37 lands (validator, combined trial tree), so it is re-measured in round 2 on the tree with Q37. Memory: retained heap is the output payload; a streaming parse idea for feeds.parse is unmeasured (it touches the DTD refusal, Risk 5).
