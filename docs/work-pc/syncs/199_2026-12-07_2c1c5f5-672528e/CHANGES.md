# Changes for the work PC

From `2c1c5f572e5c` (the version the work PC last adapted) to `672528e3b1d2` (2026-12-07T16:27:05Z). 86 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `8bd79fb4c` 2026-12-07 docs(work-pc): change pack for 2c1c5f572
- `672528e3b` 2026-12-07 Coverage W6 integration with the CP-8 Credit Direction comparison (D387) (Merge pull request #572 from EricMG13/claude/int-cov-w6)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `METHODOLOGY-REVIEW.md` | +1 −1 | L1315 |
| modified | `VERIFICATION.md` | +19 −11 | L7-18, L35-41, removed after L993 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/audit/2026-12-04-quality-loop/tools/anchor-sources.json` | +2 −0 | L8, L11 |
| modified | `docs/reuse/selected-methods/manifest.json` | +3 −3 | L1220, L1222, L1224 |
| added | `docs/rulings/2026-12-07-cp8-credit-direction-comparison.md` | +228 −0 | L1-228 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +87 −6 | L57-58, L64, L72, removed after L75, L166, L188-189, L196-197, L620, L693-752, L802, L805, L882, L885, L895, L898, L1156-1162, L1169-1170, L1303, L1335 |
| modified | `react_frontend/coverage_engine/live_builder.py` | +10 −0 | L147-156 |
| modified | `react_frontend/coverage_engine/live_market.py` | +3 −2 | L487, L489, L505 |
| added | `react_frontend/library.py` | +216 −0 | L1-216 |
| modified | `react_frontend/library_cards.py` | +64 −22 | L19-20, L594-621, L625-628, L630, L638, L642, L644-648, removed after L649, L652, L655, L658, L660-678 |
| added | `react_frontend/library_evidence.py` | +141 −0 | L1-141 |
| added | `react_frontend/signal_companions.py` | +355 −0 | L1-355 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_vii/methods/cp8.md` | +15 −1 | L42, L148, L196-208 |
| modified | `src/deploy_workflow/changes.py` | +66 −0 | L71-73, L78, L1025-1079, L1215, L1253-1257, L1270 |
| modified | `src/deploy_workflow/changes_check.py` | +126 −2 | L1-2, L54-56, L82, L89-90, L97-99, L340-412, L1816-1818, L1846-1884 |
| modified | `src/deploy_workflow/owners/cpos.py` | +8 −3 | L205, L221-222, removed after L257, L259-263 |
| modified | `src/deploy_workflow/owners/cpos_history.py` | +7 −3 | L422, L425-426, L429-431, L443 |
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +22 −11 | L60, removed after L1566, L1571, L1573-1575, removed after L1580, L1582-1592, L2333, L2344, L2387, L2413-2415 |
| modified | `src/deploy_workflow/update_library.py` | +13 −5 | L39, L426-429, L441, L446-452 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/fixtures/canned_provider_launcher.py` | +35 −0 | L26-59, L145 |
| modified | `tests/test_changes.py` | +38 −9 | L17, L35, L665, L668, L672, removed after L676, L683, L688, L2030-2051, L2054, L2154, L2190-2192, L2266-2267, L2442-2443 |
| added | `tests/test_changes_direction.py` | +376 −0 | L1-376 |
| added | `tests/test_cp8_direction_reservation.py` | +57 −0 | L1-57 |
| modified | `tests/test_cp8_history_launch_publish.py` | +45 −8 | L18, L65, L68, L156, L235-242, L277-286, L329-331, L349-352, L386, L390, L396-400, L480-481, L489-495 |
| modified | `tests/test_cpos_launch.py` | +1 −1 | L4217 |
| modified | `tests/test_cpos_parallel.py` | +4 −1 | L929-932 |
| added | `tests/test_library_evidence.py` | +287 −0 | L1-287 |
| modified | `tests/test_react_performance.py` | +3 −2 | L267-269 |
| added | `tests/test_signal_companions.py` | +346 −0 | L1-346 |
| modified | `tests/test_update_library.py` | +191 −0 | L14, L29-30, L32, L738-924 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/scripts/connected-proof.mjs` | +11 −2 | L1864-1874 |
| modified | `web/src/clean-sheet/CleanShell.test.tsx` | +26 −6 | L211-213, L351-355, L444-448, L485-489, L538-542, L608-610 |
| modified | `web/src/clean-sheet/CleanShell.tsx` | +14 −5 | L60, L62, L113-117, L160, L164, L166-169, L197 |
| added | `web/src/clean-sheet/CommandPalette.companions.test.tsx` | +203 −0 | L1-203 |
| modified | `web/src/clean-sheet/CommandPalette.tsx` | +53 −5 | L5-15, L20, L26-37, L96, L102, removed after L119, L121, L124-134, L233-239, L258-265 |
| modified | `web/src/clean-sheet/copy.audit.test.tsx` | +5 −1 | L51-55 |
| modified | `web/src/pages/connected/ConnectedApp.leaving.test.tsx` | +5 −1 | L515-519 |
| modified | `web/src/pages/connected/ConnectedApp.sheet.test.tsx` | +3 −3 | L89, L442, L508 |
| modified | `web/src/pages/connected/ConnectedApp.signal.test.tsx` | +9 −2 | L36, L59-60, L68, L137-141 |
| modified | `web/src/pages/connected/ConnectedApp.tsx` | +12 −0 | L27, L368, L403-409, L429, L438-439 |
| modified | `web/src/pages/connected/Coverage.tsx` | +2 −2 | L4-5 |
| modified | `web/src/pages/connected/LibraryIndex.tsx` | +113 −33 | L3, L14-15, L26-39, L54, L61, L83, L121-129, L137, L144-150, L166, L190-195, L197, L199-213, L216, L226-227, L232, L237, L243-248, L255, L258-264, L266-271, L276, L279-285, L287-306 |
| modified | `web/src/pages/connected/ReportLibrary.tsx` | +30 −12 | L57, L62, L266, L271, L278-280, L286-302, L362-363, L399-401, L493 |
| modified | `web/src/pages/connected/ReportLibrary.wayfinding.test.tsx` | +5 −1 | L302-306 |
| modified | `web/src/pages/connected/api.ts` | +5 −1 | L396-400 |
| modified | `web/src/pages/connected/coverage/TemperatureDot.tsx` | +12 −4 | L20, L22-28, L35-38 |
| added | `web/src/pages/connected/libraryTable/CompletenessChips.tsx` | +88 −0 | L1-88 |
| added | `web/src/pages/connected/libraryTable/EvidenceHub.test.tsx` | +198 −0 | L1-198 |
| added | `web/src/pages/connected/libraryTable/EvidenceHubTab.tsx` | +144 −0 | L1-144 |
| modified | `web/src/pages/connected/libraryTable/LibraryFilterBar.tsx` | +32 −27 | L4, L6, L11, L17-18, L22-25, L27-30, L40, L57, L59, removed after L60, L64, L66-68, L70-72, L77, L85-87, L95-96, L100, L103, L108 |
| modified | `web/src/pages/connected/libraryTable/LibraryTable.tsx` | +21 −1 | L14-15, L119-120, L171-180, L329-330, L334-335, L431-432, L437 |
| modified | `web/src/pages/connected/libraryTable/adapter.ts` | +76 −1 | L35-61, L65-68, L230-274 |
| modified | `web/src/pages/connected/libraryTable/address.ts` | +4 −0 | L11-12, L29-30 |
| modified | `web/src/pages/connected/libraryTable/columns.tsx` | +13 −0 | L15-16, L149-159 |
| modified | `web/src/pages/connected/libraryTable/model.ts` | +4 −0 | L103-104, L114-115 |
| added | `web/src/pages/connected/paletteBridge.ts` | +245 −0 | L1-245 |
| modified | `web/src/pages/connected/publishedReport.ts` | +111 −7 | L194-206, L232, L630-715, L1177-1178, L1180-1188 |
| added | `web/src/pages/connected/report/CapitalStructureView.tsx` | +454 −0 | L1-454 |
| added | `web/src/pages/connected/report/ReportCompanions.test.tsx` | +209 −0 | L1-209 |
| added | `web/src/pages/connected/report/RiskScoreGauges.direction.test.tsx` | +226 −0 | L1-226 |
| added | `web/src/pages/connected/report/RiskScoreGauges.tsx` | +170 −0 | L1-170 |
| modified | `web/src/pages/connected/report/leads/cp2.tsx` | +15 −1 | L40, L793, L795-798, L810-818 |
| modified | `web/src/pages/connected/report/leads/foundation/template.tsx` | +24 −3 | L11-15, L165-181, L183-184 |
| added | `web/src/pages/connected/report/overview/OverviewCockpit.tsx` | +100 −0 | L1-100 |
| modified | `web/src/pages/connected/reportPalette.audit.test.tsx` | +5 −1 | L67-71 |
| modified | `web/src/pages/connected/workbench/CoverageWorkbench.shell.test.tsx` | +28 −4 | L23, L67-73, L90-109 |
| modified | `web/src/pages/connected/workbench/CoverageWorkbench.tsx` | +49 −12 | L37, L40-46, L202-207, L212-214, L217-219, L230-236, L531, L533-543, L548-552, L554-558 |
| modified | `web/src/pages/connected/workbench/SavedViewsMenu.test.tsx` | +11 −2 | L51, L60-63, L66, L80-84 |
| modified | `web/src/pages/connected/workbench/SavedViewsMenu.tsx` | +48 −9 | L14-19, L185-186, L190-207, L212-230, L259-260, L279 |
| modified | `web/src/pages/connected/workbench/ScreenerPreview.tsx` | +2 −1 | L100, L110 |
| modified | `web/src/pages/signal/FeedControls.tsx` | +10 −6 | L2, L29, L239-246 |
| modified | `web/src/pages/signal/FeedPage.tsx` | +302 −106 | L8, L17, L19-24, L46, L48-49, L123, L127, L182-194, L197, L202, L205, L265, L267, L289, L371, L373, removed after L380, L395-397, L437-447, L496-501, L519, L522, L529-537, L541-544, L559-572, removed after L582, L586, L605, L612-615, L618-619, L628-630, L646, L651, L654, L662, L706, L717, L720, L724, L745-750, L753-754, L796-807, L815, L822-823, L840-848, L967-968, removed after L972, L975, L990-991, L997-1002, L1004-1034, L1038-1049, L1077-1113, L1135-1142, L1144-1152, L1154-1195, L1197-1214 |
| added | `web/src/pages/signal/RunChangesRail.tsx` | +78 −0 | L1-78 |
| added | `web/src/pages/signal/SignalCompanions.test.tsx` | +120 −0 | L1-120 |
| modified | `web/src/pages/signal/SignalPage.tsx` | +12 −3 | L1-2, L14, L195-200, L214, L246, L281 |
| added | `web/src/pages/signal/SignalReadingPane.tsx` | +110 −0 | L1-110 |
| added | `web/src/pages/signal/companions.ts` | +60 −0 | L1-60 |
| modified | `web/src/pages/signal/live/SignalLive.tsx` | +115 −5 | L4, L12-14, L29-127, L189-195, L266-270 |
| modified | `web/src/pages/signal/live/libraryBridge.test.tsx` | +5 −1 | L377-381 |
| modified | `web/src/pages/signal/live/libraryBridge.tsx` | +24 −13 | L60, L188, removed after L193, L196-206, L208-209, L241, L298-299, L305-310 |
| modified | `web/src/pages/signal/live/screens.test.tsx` | +2 −0 | L62-63 |
| modified | `web/src/pages/signal/live/test-helpers.tsx` | +6 −4 | L96-99, L105, L108 |
| modified | `web/src/pages/signal/narrow.test.tsx` | +1 −1 | L59 |
| modified | `web/src/pages/signal/parts/useWide.ts` | +7 −7 | L13, L15, L22-26 |
| added | `web/src/pages/signal/scoped-pagination.test.tsx` | +90 −0 | L1-90 |
| modified | `web/src/styles/clean-sheet.css` | +4 −1 | L215, L371-373 |
