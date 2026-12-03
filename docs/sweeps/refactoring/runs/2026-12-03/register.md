# Register · refactoring discover · design grill branch · 3 December 2026

Start `d8ed474b7` (tree `7892a058d`), base `930f56724`; contract `../../CONTRACT.md`. Defect rows come from the seven read-only area reviews
(R2, `mx-precise`), each with a probe run against an export of the start commit (exit 1 = the defect reproduced). Probe paths are in the
lead coordinator's scratchpad (`r2/<area>/`). "Owner list" means the final PR's owner section.

| ID | Sev | Status | Root cause and evidence | Owned paths | Disposition |
|---|---|---|---|---|---|
| SW-01 | High | open | A flagged FIGI on two RV-book rows gives two OpenFIGI rows one id (`${figi}\|${kind}`); react-aria throws "Duplicate key" and the whole app shows "This page could not be loaded." New on this branch. Probe `A5-kit-shell/probes/p2-shared-figi.test.tsx`, exit 1. | `web/src/pages/connected/MarketFileSettings.tsx` | R4-admin (`design/ei-r4-admin`) |
| SW-02 | Medium | open | Library Next event sorts the written date text, so "2026-Q3" sorts after "2026-12-01". Probe `A2-library/nextEventSort.test.ts`, exit 1. | `libraryTable/model.ts`, `libraryRows/nextEvent.ts` | R4-library |
| SW-03 | Medium | open | A module page's own limitations (a saved output not used in the report, a blocked module, CP-8) are no longer counted on its source icon or in What's missing: the header readers go through `runLimitations`' filters. Probe `A4-report/.../p1-saved-output-limitations.test.ts`, exit 1. Ruling: coordinator 2026-12-03 "R2 A4 M1". | `report/{gapReader,ModuleFrame,Modules,EvidenceGaps}` | R4-report |
| SW-04 | Low | open | Admin page: a status re-read that answers after an action drops the action's reply until the next read. Probe `p1-race.test.tsx`, exit 1. | `MarketFileSettings.tsx` | rides SW-01 |
| SW-05 | Low | open | Sorting the Library by Sector L1 moves nothing (groups always A to Z). Probe `sectorSort.test.ts`, exit 1. | `libraryTable/model.ts`, `LibraryTable.tsx` | rides SW-02 |
| SW-06 | Low | open | "On this page" lists Limitations when the tile draws nothing. Probe `p3-limitations-nav.test.tsx`, exit 1. | `report/Modules.tsx` | rides SW-03 |
| SW-07 | Low | deferred | Gauge change compares with the point before the latest, not one year earlier (an H1 or mid-year LTM between drops the badge). Probe `A3-leads/probe1.test.ts` P1, P2. | `leads/foundation/Gauges.tsx`, `overview/creditGaugeData.ts` | owner list |
| SW-08 | Low | deferred | "(Critical Issues: 1) Material Issues: 2. …" keeps the second count (O-6). Probe P3. | `leads/validationData.ts` | owner list |
| SW-09 | Low | decision | A Borrower Name renamed onto another issuer's splits its rows between two matched issuers; one blank-FIGI row turns both into "matches two issuers" (G-22). Documented exclusion. Probe `A6a-desk/probes/p1_split_name.py`, exit 1. | `src/deploy_workflow/rv_matching.py` | owner: is a merger rename one issuer? |
| SW-10 | Low | deferred | An OpenFIGI `{"error": …}` reply item is recorded "not found", not "check failed: <reason>" (§6.2a). Probe `p6_openfigi_error_item.py`, exit 1. | `src/deploy_workflow/openfigi_check.py` | owner list |
| SW-11 | Low | deferred | An owner Admin marking their own pre-C9s screen as desk default raises its revision and drops its baseline (one pass of notes lost); the comment says it should not. Adjacent to the recorded known limit. Probe `A6b-python/probes/p1_owner_desk_mark_pre_c9s.py`, exit 1. | `src/deploy_workflow/accounts/screens.py` | owner list |
| SW-12 | Low | deferred | Coverage's size heading is fixed "Size ($Mn)" although a plain `Size` tab is read as the same header (§6.2). Probe `A1-coverage/probes/a1.test.ts` P1. | `coverageBento/columnChooser.ts` | owner list |
| SW-13 | Low | decision | "3Y price" and "3Y spread" are offered as columns though the back end always sends them missing (C-S4-2); cells are bare "–". Probe P8. | `coverage/model.ts` | owner: remove the two columns or give them a reason |
| SW-14 | Info | decision | No currency is sent, so no market-group position mark is ever drawn on 3Y DM (known limit, no inferred currency). | `coverage/model.ts` | owner confirms |
| SW-15 | Info | decision | T8: a non-portfolio `.xlsx` over the cell cap on a portfolio pathway is reported as an unreadable portfolio workbook. | `src/deploy_workflow/portfolio_workbook.py` | owner (T8 is an owner item) |
| SW-16 | Low | fixed-at-base | Load-sensitive tests: FilterChips S6-C9a (dialog not awaited after Escape; 25/30 → 30/30, E8) and Coverage K4-12 (one 5 s budget for four renders in a crowded CI shard; split per card, E9); CI `47004851959` 16/16. | test files | evidence in `VERIFICATION.md` |
| SW-17 | Medium | platform-only | `ConnectedApp.test.tsx` CI timeouts and the late "More context" heading: not reproduced locally under load (E4); the file is split, cause unknown. | test files | watch CI |
| SW-18 | Low | deferred | Web duplication 2.84 % → 2.97 % (gate 3 %); source clones touching changed files: 18 pairs, 218 lines (largest: `theme.css` theme blocks 65, `FigureSources`/`GridView` 15, `EvidenceHandoffs`/`EvidenceSources` 14, `ScatterView`/`TrendView` 11). | see `.superpowers/.../sweep/duplication-changed.txt` | next phase sweep |
| SW-19 | Low | deferred | Duplicated source of truth: Coverage's default temperature bounds copy `creditColour.ts` `DEFAULT_BANDS` (A1 tournament). | `coverage/model.ts`, `utils/creditColour.ts` | next phase sweep |
| SW-20 | Info | deferred | Carried from 2 December: REF-005 (line-split idiom, 21 places), REF-007, PERF-001, REF-008/009 (environment). Not re-checked here. | — | next phase sweep |

Measured with no row: Python complexity on changed files 0 findings; unused exports and files 0 (knip, Fallow 3.51.0); whole-branch
quality gate 0 findings. Rewrite-tournament proposals of R2 that are taste or readability only are not rows (contract: measured costs only).

Not verified: the files each R2 reviewer listed as not read; the sensitive Python files beyond their changed hunks (the pre-merge review
reads them in full); TypeScript function complexity (no project metric); whether real handoffs reach SW-07, SW-08 and SW-12; the SW-17 cause.
