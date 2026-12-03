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
| Q-R3 | quality | Execute, Inventory, Journeys, Hostile input and permissions | 4 (mx-feature) | 1 (mx-precise) | 6 raw (5 after dedupe) | 3 (Q25, Q26, Q28) | 3 | 1 (T04 multiple-rounding part) | 1 | 0 | 2 (Q27, Q29) | 2026-12-02T20:35Z | 2026-12-02T21:18Z |
| Q-R4 | quality | Data and ordering, Operations, Test strength | 3 (mx-feature) | 1 (mx-precise) | 8 raw (8 after dedupe) | 6 (Q30-Q33 new; U06 merged into Q17, U08 merged into Q20) | 4 | 2 (U02, U03) | 2 (merges) | 0 | 0 | 2026-12-02T21:12Z | 2026-12-02T22:27Z |

Invalid rulings, round 4:
- U02 cp8 RULES absence message names no field — invalid: by design (protocol section 2; same rule in cp3d.py:2777-2787, cp2e.py:2157). probe q4-ops-cp8-rules-absence-no-field.probe sha256 prefix 989f1573602b7831
- U03 cp8 identical field-less lines for a missing Prior Case record — invalid: documented "one defect, one issue, never de-duplicated" (cp8.py:570), mirrors readiness.citation_issues; bounded_issues counts cut lines. probe q4-ops-cp8-missing-prior-case-identical-lines.probe sha256 prefix 80b08f616dbc104e

Quality find loop stopped at the round cap (round 4 had 4 new valid findings). Per contract: fix and regress validated High and Medium, then report quality Blocked (round cap). Low and Info rows stay open.

| R-R1 | refactoring | Ledger reconciliation, Defects, Duplicated truth, Complexity | 4 (mx-feature) | 1 (mx-precise) | 7 raw (6 after dedupe; RR1 raised by r1-defects and by the Q02 re-review) | 3 (F34, F35; RR1 folded into Q02 as residue of its fix, no new row) | 2 | 1 (RR4) | 0 | 2 (RX1, RX2) | 0 | 2026-12-02T22:59Z | 2026-12-02T23:08Z |

Round R-R1 notes:
- Ledger reconciliation (r1-ledger): no existing ledger id covers a structural item in cp2g.py, cp2h.py or cp8.py (final-audit-sweep 2026-11-30, refactoring 2026-12-02, audit 2026-11-16-final, docs/TODO.md); the validator spot-checked both registers. Mapping: R-07 fixed (web); D-01 still present, web cp1a.tsx ~ cp2g.tsx, outside OWNED; R-08/REF-006 fixed; audit R1-002, R1-009, C4-033 outside OWNED.
- RR1 cp8 `_without_cf` docstring and `_text` comments say "Cf" only after the Q02 round-1 fix: valid Low, recorded under Q02 (residue of its fix). probe r1-defects-without-cf-docstring.probe exit 1.
- RR4 cp2g `_t2h7` 11 branches — invalid: under the gate limit of 12 (ruff-gate shows no PLR0912); flagged only by a private max-branches=8 config. probe r1-complexity-cp2g-t2h7-branches.probe.
- RX1 cross-section: `_run_text_issues` / `_RUN_TEXT` byte-identical in cp2g, cp2h and cp4c (`_RUN_TEXT` also cp1c, cp1d, cp2e, cp3d); a shared helper must live outside OWNED. probe r1-dup-run-text-issues.probe exit 1.
- RX2 cross-section: the negative-cash reason literal is duplicated in src/deploy_workflow/cpos_forecast.py (`NEGATIVE_CASH`) of cp2g `NC_NEGATIVE_CASH`; repair belongs in cpos_forecast (`NEGATIVE_CASH = cp2g.NC_NEGATIVE_CASH`); drift already pinned by tests/test_sweep_p04_cp2g_negative_cash.py. probe r1-defects-negative-cash-duplicate.probe exit 1.
| R-R2 | refactoring | Dead and unreachable code, Boundaries | 2 (mx-feature) | 1 (mx-precise) | 5 raw (5 after dedupe) | 0 | 0 | 0 | 0 | 2 (RB1, RB2) | 1 (F36, merging RD1-RD3) | 2026-12-02T23:05Z | 2026-12-02T23:15Z |

Round R-R2 notes:
- RB1 cross-section: cpos_forecast.py (8), cpos_periods.py (10) and cpos_facilities.py (3) read cp2g private symbols `_EXACT`, `_exact`, `_ratio`, `_known`, `_apply`, `_OPERAND_WORDS` (21 reaches; same .importlinter layer, imports gate 0). Repair needs files outside OWNED (public names or a shared exact-arithmetic module). probe r2-bound-cp2g-private-reach.probe exit 1.
- RB2 cross-section: cp8 imports `_with_rules` (deploy_vii.live.submission; also cp1c, cp1d, cp2e, cp3d, cpdr) and `_FORBIDDEN_TEXT` (deploy_vii.report_view; deliberate reuse of the renderer's null spellings). The public name belongs in deploy_vii. probe r2-bound-cp8-private-imports.probe exit 1.
- All six refactoring lenses have now run (R-R1: Ledger reconciliation, Defects, Duplicated truth, Complexity; R-R2: Dead and unreachable, Boundaries) and R-R2 returned 0 new valid findings: the find loop stops; fixes F34, F35 and the Q02 residue are in; a CONFIRM round follows.
| R-RC | refactoring (confirm) | Defects, Duplicated truth, Complexity | 3 (mx-feature) | 1 (mx-precise) | 3 raw (1 after dedupe; 2 side notes duplicate Q31 and Q26) | 1 (F37) | 1 | 0 | 2 (Q31, Q26) | 0 | 0 | 2026-12-02T23:16Z | 2026-12-02T23:27Z |

Round R-RC notes:
- rc-complexity: 0. ruff-gate on OWNED 44 = 32 E501 + 12 PLR0913; the 46 -> 44 drop is PLR0911 fixed (F35) plus the pre-existing `_gap_row` PLR0913 suppressed with a documented `# noqa` (signature unchanged), i.e. one fix and one suppression.
- rc-defects: 0 new; the three refactor commits introduce no defect. Side notes duplicate Q31 (impossible date reported as absent) and Q26 (vacuous only-date check).
- rc-dup: F37 (valid Low). jscpd 10 clones / 106 lines (1.21%) after F34; the refactor added no clone.
- The confirm round found a new valid row, so F37 is fixed and a final confirm round (round 4 of 4) follows.
| R-R4 | refactoring (final confirm) | Dead and unreachable code, Boundaries | 2 (mx-feature) | 1 (mx-precise) | 2 raw (2 after dedupe) | 1 (F38) | 1 | 1 (R4b) | 0 | 0 | 0 | 2026-12-02T23:21Z | 2026-12-02T23:36Z |

Round R-R4 notes:
- r4-bound: 0. Imports gate 0 at ff84b3a06; the refactor adds no cross-module reach (`THESIS_OPTIONAL` reads pydantic's public `model_fields` on cp8's own model). Below the value filter: `Thesis.fields()` still hand-lists the seven names.
- R4b `cp2g.validate_forward` / `cp2h.validate_triggers` have no caller — invalid: public functions are entry points by the section brief, sit in the "lease Public API" block, and answer-key rows F14, F25 (tests.csv lines 119, 221) name them.
- Round 4 of 4 returned a new valid row (F38, Low), so the refactoring kind stops at the round cap: Blocked (round cap). F38 is Low and stays open (the round cap fixes High and Medium only; refactoring raised no High or Medium).
- F37 review (mx-precise) PASS; Lows: the `is ThesisField` filter would drop a future field typed `ThesisField | None` (fail-open, same gap the literal had for new fields); the rc-dup probe now passes trivially (it matches `Assign`, the code is an `AnnAssign`), the new behavioural test is the real check.

## Optimization

Baseline on the final refactored tree (code ff84b3a06; worktrees at d4080184b, 8916c664c, 209aedcf8: records only after ff84b3a06). One finder measured at a time; validators ran their reruns alone.

| round | kind | lenses | finders | validators | returned | accepted | new | rejected | duplicate | cross-section | needs-decision | start UTC | end UTC |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| O-R1 | optimization | Test critical path, Offline latency, Memory, Deterministic work counts (sequential, one measuring at a time) | 4 (mx-feature) | 2 (mx-precise) | 3 candidates (O1 latency, Val-slots memory, O2 work count) | 1 (G39) | 1 | 2 (O1, Val slots) | 0 | 1 (test-path hotspots outside OWNED) | 0 | 2026-12-02T23:33Z | 2026-12-02T23:54Z |

Optimization notes:
- Test critical path (o1): section batch (682 tests) K=5 wall 17.84, 17.61, 17.08, 17.22, 17.87 s; median 17.61 s, IQR 0.62 s. The slowest tests (tests/test_cp8_history_launch_publish.py x4: 3.13, 2.86, 2.44, 0.93 s; test_negative_cash_not_calculable 1.50 s) spend their time in the launcher/handoff plumbing (cpos_launch.main, handoff_contract._checked_handoff, model/handoff._run_module, model/redact._spans) and in cpos_forecast._tables / cpos_periods; OWNED code is under 1% of the batch (cp2g tottime ~0.5 ms). Lane stopped: no OWNED hotspot. Cross-section follow-up: cpos_forecast._tables, cpos_periods.py `_number`, launcher/handoff.
- Offline latency (o2): CP-2G fixture tests/fixtures/tdg_sol_high_2026_11_13, 4 forecast cases + test_breaks, direct calls. Validator rerun: 178.5 us IQR 6.1 per case. Candidate O1 (`_exact` with a prebuilt Context instead of a localcontext per call): -14.5% (152.7 us IQR 6.6), Impact 3, Confidence 3, Risk 5 (canonicalises every published CP-2G figure; reached by cpos_forecast and cpos_periods) -> score 1.8, REJECTED. The simple patch is also not exact under `_EXACT` for >80-digit or below-Etiny(80) inputs (unreachable today); an exact variant exists and scores the same. CP-2H and CP-8 latency not measured: no retained full submission fixture (building one would invent data).
- Memory (o3): CP-2G fixture peak 61,156 B, retained 54,204 B (reproduced across fresh processes). Trial `Val` slots=True: retained -15.05%, peak -13.3%, no time gain; Impact 1, Confidence 3, Risk 5 (validator; finder said 3) -> score 0.6, REJECTED.
- Work counts (o4): G39 ACCEPTED (validator rerun above). cp2h parsing: single pass, precompiled regexes, tiny inputs: no candidate.
- Observation (pre-existing, not registered, reachability unverified): cp2g `_exact` silently rounds a default-context input above 80 significant digits (raw CP-1/CP-1D amounts reach it via `b.num`); identical before and after any patch considered.

| O-RC | optimization (confirm) | Deterministic work counts, Offline latency, Memory, Test critical path (re-measure on the G39 tree) | 1 (mx-feature) | 1 (mx-precise) | 1 candidate | 1 (G40) | 1 | 0 | 0 | 0 | 0 | 2026-12-02T23:58Z | 2026-12-03T00:05Z |
| O-RC2 | optimization (confirm 2) | same four, re-measured on the G40 tree | 1 (mx-feature) | 1 (mx-precise) | 1 candidate (isnumeric map swap) | 0 | 0 | 1 (below floor, score 0.8) | 0 | 0 | 0 | 2026-12-03T00:08Z | 2026-12-03T00:21Z |

Confirm notes:
- O-RC: G40 accepted (normalise 200 -> 100, search 300 -> 200, is_blank 10,900 -> 5,500; `_text` long text 2,505 us IQR 128.5 -> 1,435 us IQR 61, -43%; score 3.0). Fixed in 3c807d87e, mx-precise PASS, mx-adversary no finding.
- O-RC2: validator reran o4-work-text (exact, twice), o4-work-time (median 1,465.1 us, IQR 87.3), o2-latency-harness (177.8 us, IQR 8.6; baseline 178.5 / 6.1), o3-memory-fixture (54,204 / 61,156 B) and oc2-isnumeric (5.0% gain, under 2 x IQR, score 0.8). 0 new valid, no regression: the optimization kind is Clean.
- Deviation: `probes/oc2-isnumeric.probe` ends with a full code-point equivalence sweep (~1.1M iterations), over the 1,000-iteration probe bound; the validator ran it without that sweep; the probe is left as committed (probes are not edited) and nothing rests on the sweep.

## Size-cap release (owner, 2026-12-03)

The swarm coordinator relayed an owner ruling: the per-kind size cap is now 1,200 changed lines. The row cap (40), the round cap (4) and the 8-hour cap are unchanged. No find round was started. The quality kind's size-blocked rows Q22–Q24 were fixed with tests only:
- mx-scaffold implemented them, at 2026-12-03T01:20Z.
- The controller reran the mutant kills; all three failed on their mutants, as required.
- mx-precise reviewed and gave PASS on all three, with no High or Medium. Its one Low (Q23) is that a missing opening debt is not pinned. It stays open: the register is at its 40-row cap, so it is noted on Q23's row.
