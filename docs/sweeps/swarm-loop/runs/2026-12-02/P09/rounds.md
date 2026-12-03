# P09-delivery rounds

Start (recorded): 2026-12-02T20:36:44Z. Wall-clock limit: 2026-12-03T04:36:44Z.

| kind | round | lenses | returned | valid | new | invalid | duplicate | cross-section | needs-decision | start UTC | end UTC | agents |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| quality | 1 | Execute, Inventory, Journeys, Hostile input and permissions | 5 (exec 1, inv 2, jour 0, host 2) | 3 (Q01, Q03, Q05) | 5 rows (Q01-Q05) | 0 | 0 | 1 (Q04) | 1 (Q02) | 20:54 | 21:04 | 4 mx-feature finders, 1 mx-precise validator |
| quality | 2 | Data and ordering, Operations, Test strength (3: no other never-run lens; round-1 lenses not repeated consecutively) | 4 (data 1, ops 3, tstr 0 with 15/15 mutants killed) | 2 (Q06, Q08) | 3 rows (Q06-Q08) | 0 | 1 (D2 = Q05) | 0 | 1 (Q07) | 21:03 | 21:14 | 3 mx-feature finders, 1 mx-precise validator |
| quality | 3 | Execute, Inventory, Journeys, Hostile input and permissions (focus: less-covered modules) | 9 (exec3 2, inv3 1, jour3 2, host3 4) | 5 candidates in 4 rows (Q09, Q11, Q13, Q14) | 6 rows (Q09-Q14) | 1 (E4 -> Q12 not-a-defect) | 2 (E9 = E1, E5 = Q01) | 1 (Q10) | 0 | 21:12 | 21:26 | 4 mx-feature finders, 1 mx-precise validator |
| quality | 4 | Data and ordering, Operations, Test strength | 8 (data4 4, ops4 0, tstr4 4) | 7 candidates in 5 rows (Q15 = F1+F2+G4, Q16, Q17, Q18, Q19) | 5 rows (Q15-Q19) | 1 (G2: mutant killed by tests/test_cpos_launch.py:9451, missing from the probe's file list) | 0 | 0 | 1 (Q17) | 21:28 | 22:55 | 3 mx-feature finders, 1 mx-precise validator |

Quality round cap reached at round 4 with 5 new rows: FIX the validated High and Medium (Q03, Q13, Q14, Q15, Q18), then QUALITY is Blocked (round cap). Lows (Q01, Q05, Q06, Q08, Q09, Q11, Q16, Q19) stay open.
| refactoring | 1 | Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable | 11 (ledger 4 + 3 fixed-at-base, defects 2, dup 4, dead 1) | 8 rows (R01, R03-R09) | 10 rows (R01-R10) | 0 | 2 (L2 = H3, L3 = H2) | 0 | 1 (R02) | 23:19 | 23:30 | 4 mx-feature finders, 1 mx-precise validator |
| refactoring | 2 | Complexity, Boundaries (2: every other lens ran in round 1) | 7 (cx 3, bnd 4) | 4 rows (R11, R12, R14, R15) | 5 rows (R11-R15) | 1 (N4: deferred imports bridge a real cycle; overlaps Q13) | 1 (N2 = N1) | 1 (N3 remainder, inside R15) | 1 (R13 deferred: does not fit the cap) | 23:31 | 23:46 | 2 mx-feature finders, 1 mx-precise validator |
| refactoring | 3 | Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable (round-2 lenses not repeated) | 8 (ledger3 1, defects3 0, dup3 4, dead3 3) | 6 rows (R16, R17, R19, R21, R22; R18 valid but cross-section home) | 7 rows (R16-R22) | 1 (Y2: test seams, importer test uses parse_locators) | 0 | 1 (R18) | 1 (R20) | 23:36 | 23:52 | 4 mx-feature finders, 1 mx-precise validator |
| refactoring | 4 | Complexity, Boundaries (round-3 lenses not repeated) | 2 (cx4 0, bnd4 2) | 0 new rows | 0 | 1 (W1: nothing consumes `changes.__all__`; repo uses `__all__` as a re-export marker) | 1 (W2 = R14 siblings) | 0 | 0 | 23:47 | 23:52 | 2 mx-feature finders, 1 mx-precise validator |

Refactoring find loop: round 4 found no new valid row and every lens has run, so the loop broke. FIX all open rows (Medium R01, then Low and Info), then REGRESS and CONFIRM.

Refactoring fix phase:
- Ended 00:32 UTC (it started after round 4 ended at 23:52), four file-disjoint groups:
  - group 1: R01, R03, R04, R09, R21
  - group 2: R05, R12, R19
  - group 3: R07, R11, R22
  - group 4: R08, R16
- Each group was regressed (A, B1, B2, C) and gated before its commits.
- After R16 the kind diff reached 788 of 800 lines. R06, R14, R15 and R17 (Info) do not fit, so REFACTORING is Blocked (PR size).
- No confirm round ran.
| optimization | 1 | Test critical path, Offline latency, Memory, Deterministic work counts | 6 (tcp 0, lat 2, mem 1, work 2; 1 duplicated across lat and work) | 3 rows (O01, O02, O03) | 3 rows (O01-O03) | 1 (O4: re-using the verified CP-1/CP-2 bytes for the Model drops build_model's `model_input_changed` refusal under a concurrent rewrite; behaviour change at a trust boundary; score 0.67) | 1 (lat C1 = work C2 -> O02) | 0 | 0 | 00:22 | 00:37 | 4 mx-feature finders, 1 mx-precise validator |
| optimization | 2 (confirm) | Test critical path, Offline latency, Memory, Deterministic work counts | 1 (tcp 0, lat 0, mem 1, work 0) | 1 row (O04) | 1 row (O04) | 0 | 0 | 0 | 0 | 00:39 | 00:55 | 4 mx-feature finders, 1 mx-precise validator |

The optimization confirm round found 1 new valid row, so the kind is not Clean yet: fix O04, regress, then run another confirm round (round 3 of 4).
| optimization | 3 (confirm) | Test critical path, Offline latency, Memory, Deterministic work counts | 1 (tcp 0, lat 0, mem 1, work 0) | 0 | 0 | 1 (relocate in place: 0.1-11% of tracemalloc peak at realistic sizes, 25 runs or fewer with ordinary handoffs, so under the 15% bar; passes only on inflated fixtures; it would also write into the shared constant ROW_CHARTS; re-scored 1x3/2 = 1.5) | 0 | 0 | 0 | 01:01 | 01:20 | 4 mx-feature finders, 1 mx-precise validator |

Optimization confirm round 3 ran on 9467dd595 (all of O01-O04 in) and found no new valid row. The owner's size-cap ruling then reopened refactoring rows R06, R14, R15 and R17. Their fixes change owned code after this round, so one more optimization confirm round (round 4, the last) runs on the final tree.
| optimization | 4 (confirm, last) | Test critical path, Offline latency, Memory, Deterministic work counts | 0 (tcp 0, lat 0, mem 0, work 0) | 0 | 0 | 0 | 0 | 0 | 0 | 01:30 | 01:36 | 4 mx-feature finders; no validator (0 candidates returned) |

Optimization confirm round 4 ran on b79039a4f, the final product tree (R06/R17 and R14/R15 in), and returned 0 candidates. The finders re-confirmed O01 (linear scan, 0.16 / 0.64 / 2.56 ms at 929 / 3,979 / 16,579 characters), O02 (999,000 -> 8,975 characters, output hash c6a0753e8e23), O03 (232 re.sub calls per markdown_files) and O04 (2 `SchemaSerializer.to_json` calls, no `model_dump_json` frame). They also found the R14/R15 module-level imports off every measured repeated path: the import cost sits in modules outside OWNED and is paid once per process. OPTIMIZATION stops Clean.
