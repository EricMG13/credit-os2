# Changes for the work PC

From `636badabba28` (the version the work PC last adapted) to `7a2027334b4f` (2026-12-08T08:53:50Z). 95 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `da69f1dfd` 2026-12-08 docs(work-pc): change pack for 636badabb
- `7a2027334` 2026-12-08 perf+refactor(app): unified refactoring and optimization sweep (section app) (Merge pull request #594 from EricMG13/app_performance_optimization_sweep)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +7 −15 | L7-13, removed after L984 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| added | `docs/sweeps/both/CONTRACT.md` | +78 −0 | L1-78 |
| added | `docs/sweeps/both/goal.txt` | +9 −0 | L1-9 |
| added | `docs/sweeps/both/runs/2026-12-07/knowledge.md` | +29 −0 | L1-29 |
| added | `docs/sweeps/both/runs/2026-12-07/measurements.md` | +71 −0 | L1-71 |
| added | `docs/sweeps/both/runs/2026-12-07/progress.md` | +31 −0 | L1-31 |
| added | `docs/sweeps/both/runs/2026-12-07/register.md` | +37 −0 | L1-37 |
| added | `docs/sweeps/both/runs/2026-12-07/report.md` | +59 −0 | L1-59 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/admission.py` | +109 −14 | L7-10, L12, removed after L13, L16-17, L19-21, L29, L49-117, L123, L125-126, L128-153 |
| modified | `react_frontend/coverage.py` | +7 −7 | L11, L201-202, L489-492 |
| modified | `react_frontend/coverage_engine/live_market.py` | +10 −1 | L210-211, L214-221 |
| modified | `react_frontend/coverage_engine/service.py` | +116 −11 | L4, L7, L9, L33-52, L61, L110-112, L123-128, L136, removed after L313, L323-397, L433-438, L440 |
| modified | `react_frontend/coverage_engine/service_projections.py` | +294 −67 | L12, L47-65, L73-93, L96-104, L129-137, L139, L185-189, L219-223, L229, L232-233, L235, L249-255, L260, L266-396, L398-403, L408-409, L411-418, L447-455, L496, L498-499, L502, L504-508, L512, L530, L532-538, L555-559, L573-577, L586, L594-605, L607-609, L613, L624-628, L632, L907-908, L926, L936-937 |
| modified | `react_frontend/screens.py` | +15 −9 | L524-526, L618-628, L634 |
| modified | `react_frontend/sources.py` | +33 −6 | L11, L15, L28, L37-65, L369 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_coverage_live_market.py` | +93 −0 | L15-16, L94-184 |
| modified | `tests/test_coverage_perf_budget.py` | +291 −0 | L4, L7, L9, L17-19, L290-574 |
| modified | `tests/test_react_coverage.py` | +42 −0 | L904-945 |
| modified | `tests/test_react_performance.py` | +374 −1 | L11, L14, L484-855 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/.fallowrc.json` | +0 −2 | removed after L2, removed after L4 |
| added | `web/scripts/bundle-split.test.mjs` | +123 −0 | L1-123 |
| modified | `web/src/pages/connected/ConnectedApp.options.test.tsx` | +4 −2 | L982, L997-999 |
| modified | `web/src/pages/connected/ConnectedApp.preload.test.tsx` | +24 −5 | L6, L10, L14-16, L52-55, L63, removed after L65, L69-70, L74-85 |
| modified | `web/src/pages/connected/ConnectedApp.tsx` | +16 −10 | L21, L168-177, L179-180, removed after L184, L186-188 |
| modified | `web/src/pages/connected/ReportLibrary.custom.test.tsx` | +3 −1 | L205-207 |
| modified | `web/src/pages/connected/ReportLibrary.decisions.test.tsx` | +5 −1 | L294-298 |
| modified | `web/src/pages/connected/ReportLibrary.design.test.tsx` | +4 −1 | L508-511 |
| modified | `web/src/pages/connected/ReportLibrary.frame.test.tsx` | +1 −1 | L249 |
| modified | `web/src/pages/connected/ReportLibrary.tsx` | +220 −101 | L2, L4, L22, removed after L24, removed after L37, L42, removed after L43, removed after L58, L63-89, L106-121, L148, L218-231, L250-256, L263, L265-267, L281-282, L328, L371-374, L376-386, L390-404, L416-417, L427-429, removed after L449, removed after L476, removed after L479, L491-551, L564, L1116-1117, L1130-1146, L1155-1156, L1161-1184, L1216-1217 |
| modified | `web/src/pages/connected/RunProgress.tsx` | +608 −382 | L124-137, removed after L138, L149, L208, L232, L251-333, L337, L339, removed after L340, L343, L346-363, L365-461, L463-506, L508-511, L514, L516-536, L538-767, L770-828, L831-837, L841-851, L853-862, L866, L873-874 |
| added | `web/src/pages/connected/ahead.test.ts` | +50 −0 | L1-50 |
| modified | `web/src/pages/connected/ahead.ts` | +20 −3 | L9-10, L14-31 |
| modified | `web/src/pages/connected/export/ReportExportPreview.tsx` | +54 −8 | L1, L6-7, L9-15, L80, L130, L142, L144, L147, L266-304 |
| modified | `web/src/pages/connected/export/purposeReport.tsx` | +118 −804 | removed after L7, removed after L10, removed after L12, L17, L25, L32-50, removed after L51, removed after L71, L78-80, removed after L81, L83-86, removed after L154, removed after L166, L171-175, removed after L179, removed after L225, removed after L285, L287-299, L301, removed after L373, removed after L389, L404-406, removed after L434, L490-514, L516-522, L584, L627, L703-705, L793-795, removed after L962, removed after L1013, L1022, removed after L1025, L1027-1049, L1052, removed after L1053, L1055, L1058, L1062, removed after L1064 |
| added | `web/src/pages/connected/export/purposeReportMeta.ts` | +825 −0 | L1-825 |
| modified | `web/src/pages/connected/export/reportExport.tsx` | +35 −125 | L2-4, removed after L11, L13-22, L35-39, L41-47, removed after L48, L60, L67, L81-85, L89, L102, L108 |
| added | `web/src/pages/connected/export/reportExportMeta.ts` | +155 −0 | L1-155 |
| modified | `web/src/pages/connected/libraryTable/LibraryTable.tsx` | +18 −10 | L23, L393-395, L400-403, L405-411, L413, L418-419, removed after L420 |
| modified | `web/src/pages/connected/libraryTable/measure.ts` | +6 −0 | L40-45 |
| modified | `web/src/pages/connected/libraryTable/model.nextEventSort.test.ts` | +88 −0 | L53-140 |
| modified | `web/src/pages/connected/libraryTable/model.ts` | +16 −4 | L251-254, L258-269 |
| modified | `web/src/pages/connected/report/Calendar.tsx` | +30 −0 | L7, L724-752 |
| added | `web/src/pages/connected/report/Evidence.auditFocus.test.tsx` | +90 −0 | L1-90 |
| modified | `web/src/pages/connected/report/Evidence.tsx` | +40 −6 | L5, L7, L9, L17, L50-67, L491, L495-504, removed after L506, L512, L729, L824, L922-925 |
| modified | `web/src/pages/connected/report/EvidenceAudit.tsx` | +17 −66 | L1-2, L4-6, L8-11, L13-16, L18-21 |
| modified | `web/src/pages/connected/report/EvidenceHandoffs.tsx` | +41 −65 | L1, L13, L54-92 |
| modified | `web/src/pages/connected/report/EvidenceSources.tsx` | +127 −146 | L1, L29, L315-319, L321-401, L403-406, L408-442 |
| added | `web/src/pages/connected/report/EvidenceUnusedResolved.tsx` | +22 −0 | L1-22 |
| added | `web/src/pages/connected/report/EvidenceUnusedView.tsx` | +78 −0 | L1-78 |
| modified | `web/src/pages/connected/report/Forecast.tsx` | +1 −1 | L38 |
| modified | `web/src/pages/connected/report/ForecastCash.tsx` | +1 −1 | L6 |
| modified | `web/src/pages/connected/report/ForecastHeader.tsx` | +1 −1 | L16 |
| modified | `web/src/pages/connected/report/ForecastRecord.tsx` | +6 −1 | L14-19 |
| modified | `web/src/pages/connected/report/ForecastScopeTile.tsx` | +1 −1 | L6 |
| modified | `web/src/pages/connected/report/History.tsx` | +2 −170 | removed after L0, removed after L8, L13, L17, removed after L65, removed after L191 |
| modified | `web/src/pages/connected/report/News.test.tsx` | +7 −1 | L1, L311-316 |
| added | `web/src/pages/connected/report/RunSwitcher.tsx` | +182 −0 | L1-182 |
| added | `web/src/pages/connected/report/evidenceTableCells.tsx` | +48 −0 | L1-48 |
| modified | `web/src/pages/connected/report/forecastData.ts` | +1 −1 | L2 |
| added | `web/src/pages/connected/report/gapReader.savedDedup.test.ts` | +99 −0 | L1-99 |
| modified | `web/src/pages/connected/report/gapReader.ts` | +3 −1 | L362-364 |
| modified | `web/src/pages/connected/report/leads/committee.tsx` | +2 −2 | L5, L466 |
| modified | `web/src/pages/connected/report/leads/cp2g.tsx` | +4 −74 | removed after L0, L3, removed after L5, L9, removed after L15, L20, L33 |
| added | `web/src/pages/connected/report/leads/cp2gPath.ts` | +52 −0 | L1-52 |
| added | `web/src/pages/connected/report/leads/cp2gSlots.ts` | +58 −0 | L1-58 |
| modified | `web/src/pages/connected/report/leads/cp3.tsx` | +9 −11 | L14-18, removed after L19, L27-28, L117, L132 |
| added | `web/src/pages/connected/report/leads/cp3Slots.ts` | +53 −0 | L1-53 |
| modified | `web/src/pages/connected/report/leads/credit.tsx` | +2 −14 | removed after L0, L2, L7, removed after L8 |
| added | `web/src/pages/connected/report/leads/creditCore.ts` | +19 −0 | L1-19 |
| modified | `web/src/pages/connected/report/leads/index.test.ts` | +128 −1 | L1-7, L9-50, L55-133 |
| modified | `web/src/pages/connected/report/leads/modelLead.tsx` | +1 −1 | L12 |
| added | `web/src/pages/connected/report/leads/slotLeads.ts` | +33 −0 | L1-33 |
| modified | `web/src/pages/connected/report/leads/structure.tsx` | +2 −8 | L2, L8 |
| added | `web/src/pages/connected/report/leads/structureCore.ts` | +13 −0 | L1-13 |
| modified | `web/src/pages/connected/report/moduleSlotRows.ts` | +4 −4 | L1, L4, L10, L48 |
| modified | `web/src/pages/connected/report/overview/CallRow.tsx` | +1 −1 | L22 |
| modified | `web/src/pages/connected/report/overview/callRow.specialist.test.tsx` | +1 −1 | L11 |
| modified | `web/src/pages/connected/report/overview/resize.fixture.ts` | +13 −9 | L1-3, L5, L21-29 |
| modified | `web/src/pages/connected/report/overview/stressData.ts` | +1 −1 | L3 |
| modified | `web/src/pages/connected/visuals/ForecastStatement.tsx` | +1 −1 | L17 |
| modified | `web/src/pages/connected/visuals/ForecastTable.tsx` | +1 −1 | L7 |
| modified | `web/src/pages/connected/visuals/LegacyForecast.tsx` | +23 −356 | removed after L1, removed after L2, L9, removed after L27, L30-47, L157-159, removed after L161, removed after L167, removed after L314, L327 |
| added | `web/src/pages/connected/visuals/LimitsVisual.tsx` | +316 −0 | L1-316 |
| modified | `web/src/pages/connected/visuals/PortfolioLimits.tsx` | +1 −2 | L6 |
| modified | `web/src/pages/connected/visuals/charts.tsx` | +2 −8 | removed after L0, L23, L28 |
| modified | `web/src/pages/connected/visuals/forecastWritten.ts` | +1 −1 | L4 |
| modified | `web/src/pages/connected/visuals/index.tsx` | +3 −289 | removed after L0, L2, L6-7 |
| added | `web/src/pages/connected/visuals/legacyForecastGrid.ts` | +366 −0 | L1-366 |
| modified | `web/src/pages/connected/visuals/visualData.ts` | +9 −1 | L1, L31-38, removed after L296 |
| modified | `web/src/pages/connected/workbench/CoverageWorkbench.tsx` | +469 −188 | L218-317, L319-320, L323-329, removed after L331, removed after L332, L341, removed after L343, L363, L401-419, L421-461, L469, L473, L476-485, removed after L486, L489-490, removed after L507, L512, L523-538, removed after L540, L545-546, L549-705, L707, L710-714, L716-817 |
| modified | `web/src/pages/connected/workbench/MonitorRatingTabbedCard.tsx` | +259 −133 | L129-133, L135-140, L142, L148-176, L184, L189-192, L200-208, L213, L217-228, L237, L239-243, L256-425, L451, L455-468 |
| modified | `web/src/pages/connected/workbench/SavedViewsMenu.tsx` | +2 −17 | L23, L46, removed after L47 |
| modified | `web/src/pages/connected/workbench/WatchlistManager.tsx` | +20 −14 | L39, removed after L80, L220-238 |
| modified | `web/src/pages/model/sections/AnalysisCharts.tsx` | +52 −48 | L1, L11-40, L44-56, L63-70 |
| modified | `web/src/setup.ts` | +7 −22 | L2-3, L16-20 |
