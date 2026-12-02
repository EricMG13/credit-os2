# P13 ledger reconciliation (finder r1ledg, refactoring, round 1)

Ledgers read: docs/sweeps/final-audit-sweep/runs/2026-11-30 (register REF-001..009, PERF-001), docs/sweeps/refactoring/runs/2026-12-02 (R-01..R-10, D-01/02, REF-005/007/008/009, PERF-001, N-01/02), docs/audit/2026-11-16-final (SUMMARY, 4-register register.md/jsonl 523 rows, parked, owner-decisions, 5-repair T*.md), docs/TODO.md.

Method: grep of each ledger for `deploy_workflow/research`, the 18 module names (intake, plan, steps, weblookup, webfetch, websearch, peers, peer_basis, dossier, review, evidence, contracts, tables, anchors, brief, pdf_*), `cpdr`, `weblookup`; JSON rows scanned in register/baseline/repair-findings .jsonl.

| Existing id | Touches research/ | Status on current tree | Evidence |
|---|---|---|---|
| Final audit sweep 2026-11-30: REF-001..009, PERF-001 | no (tools, credit_snapshot, sector_rv_refresh, web charts, coverage) | not-applicable | none of their Owned paths is under src/deploy_workflow/research/ |
| Refactoring 2026-12-02: R-01..R-10, D-01, D-02, N-01, N-02 | no | not-applicable | owned paths are tools, owners/cpos, calc_checks, prose_checks, financial_workflow, web leads |
| REF-005 (physical-line splitting `replace("\r\n","\n")` in 21 places, 14 non-Signal modules) | possibly (deferred, no module list) | not-applicable here: deferred cross-layer move, no divergence reproduced; the ledger names no research file, so no measurable per-file item | status unchanged "deferred" in refactoring register |
| 2026-11-16 audit: all 523 register rows | no row cites a research/ path | not-applicable | grep of register.md/jsonl, baseline-findings, repair-findings: 0 hits |
| 2026-11-16 T16 review note on R2-001 (Low, 5-repair/T16.md:478,666,742): `research/tables.py:35` `GAP_SHOWN = "∅ G#"` is unbound, so web `GAP_ID` (`web/src/pages/connected/publishedReport.ts:777`, now `/∅\s*\[?G\d+\b/`) does not match it | yes (tables.py:35, :516) | not-applicable / cross-section: the web pattern is unchanged and still does not match `G#`, but the unbound spelling `∅ G#` is the ruled module-output convention shared by owners/cp2e.py:1009, cp3c.py:1125, cp3d.py:1322, deploy_vii/liquidity_series.py:25 and envelope.py:7 ("bound at render time"). Changing research/tables.py alone would diverge from the other three owners and alter a handoff value, so it is not a research-owned refactor. Any residue is web-side (publishedReport.ts), outside OWNED | grep `GAP_SHOWN`, `G#` across src/ and web/src; no web code binds `G#`; no research test pins it |
| docs/TODO.md items 1-27 | no | not-applicable | none names research/, CP-DR web lookup, search or fetch; closest (items 14/26) are sector RV and the Credit Snapshot, outside OWNED |

Result: zero open ledger items map to src/deploy_workflow/research/. No findings, no probes written (a probe that exits non-zero would need a defect or a BEFORE measurement; the only candidate, the T16 `∅ G#` note, is a documented convention and web-side).
