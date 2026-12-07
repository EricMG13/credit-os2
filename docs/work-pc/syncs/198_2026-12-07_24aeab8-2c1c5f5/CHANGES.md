# Changes for the work PC

From `24aeab8e369b` (the version the work PC last adapted) to `2c1c5f572e5c` (2026-12-07T14:27:50Z). 183 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `84d020dde` 2026-12-07 docs(work-pc): change pack for 24aeab8e3
- `2c1c5f572` 2026-12-07 Coverage Workbench Wave 5 integration (#495–#504, #506, #507) (Merge pull request #570 from EricMG13/claude/int-cov-w5)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +16 −17 | L7-22, removed after L985 |

### .github

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.github/workflows/checks.yml` | +1 −1 | L112 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/audit/2026-12-04-quality-loop/tools/anchor-sources.json` | +0 −1 | removed after L35 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/coverage_engine/http_routes.py` | +214 −52 | L5, L7, L9-10, L31, L153-189, L191-332, L334, L337-342, L344-352, L354, L356-357, L360-362, L378-385 |
| modified | `react_frontend/coverage_engine/live_builder.py` | +199 −20 | L9, L22, L24, L28, L60, L158-167, L196-198, L211, L244, L248-250, L267, L269-281, L286-304, L372-412, L414-419, L431, L438-441, L446-448, L450-451, L475-478, removed after L479, L492-555, L581, L598, L603, L605-609, L623-624, L635-636, L639, L643, L649-651, L666 |
| modified | `react_frontend/coverage_engine/live_market.py` | +106 −10 | L10, L166-171, L294, L296, L320-327, L367, L377-384, L386, L525-603 |
| modified | `react_frontend/coverage_engine/query_engine.py` | +31 −3 | L7, L14, L128-132, L134-137, L154-155, L308-315, L322-323, removed after L414, L416, L431-435, L604-605 |
| modified | `react_frontend/coverage_engine/risk_extractors.py` | +279 −40 | L10-11, L16-18, removed after L21, L55-81, L94-126, L137-139, L308-396, L398, removed after L399, L401-402, L404-419, L421-424, L427-429, L431, L433-434, L438, L441, L443, L445, L449-451, L456, L458-463, L470-520, L531-532, L534, L543-545, L547-552, L554-569 |
| modified | `react_frontend/coverage_engine/service.py` | +235 −36 | L5, L9, L14, L29, L31-39, L56-59, L61, L85-87, L93, L98-101, L103-105, L146, L161, L164, L167-168, L211-217, L233, L242-300, L309-313, L328-330, L332-334, L336-337, L343-429, L469-470, L476, L483-484, L486, L488-492, L494, L497-502, L507-510, L517-525, L559-561 |
| modified | `react_frontend/coverage_engine/service_projections.py` | +340 −113 | L4, removed after L11, L45, L49-50, L54-65, L92, L123-124, L128, L169-174, L176, L179-181, L195-197, L205, L207-208, L210-211, L215-224, removed after L227, L236-241, L243-253, L255-264, L268, L271-272, L276-279, L302, L308-310, L313, L315, L320-321, L381, L386, L736-740, L742-747, L848, L887-895, L897-1079, L1083-1088, L1093-1101, L1105, L1108-1113, L1115-1121, L1123-1132, L1153-1154, L1259-1261 |
| modified | `react_frontend/coverage_engine/snapshot_store.py` | +28 −10 | L39, L125-127, L133, L136-141, L145, L149, L157, L159-161, L163, L167-172, L198-199, L212-213 |
| modified | `react_frontend/coverage_engine/statements.py` | +21 −10 | L127-128, L154, L328, L418-422, L451-455, L464-465, L492-496 |
| modified | `react_frontend/market_history.py` | +32 −10 | L39, L42-43, L167-172, L374-378, L384, L390-396, L403-406, L434, L454-458 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/coverage_vocabulary.py` | +5 −3 | L592-596 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/coverage_perf_fixtures.py` | +140 −0 | L1-140 |
| modified | `tests/test_coverage_http_errors.py` | +1 −1 | L27 |
| added | `tests/test_coverage_live_builder.py` | +310 −0 | L1-310 |
| added | `tests/test_coverage_live_market.py` | +91 −0 | L1-91 |
| added | `tests/test_coverage_perf_budget.py` | +283 −0 | L1-283 |
| modified | `tests/test_coverage_risk_extractors.py` | +52 −5 | L17, L24, L26-28, L90-91, L96-98, L117-126, L136-167 |
| modified | `tests/test_coverage_service.py` | +11 −0 | L232-234, L236-243 |
| modified | `tests/test_live_builder.py` | +42 −10 | L263-265, L289, L293-296, L308-309, L596, L1351-1352, L1354, L1393-1420 |
| modified | `tests/test_screens_rv_identity_alerts.py` | +2 −1 | L37-38 |
| modified | `tests/test_service_projections.py` | +6 −1 | L119-124 |
| modified | `tests/test_snapshot_ring.py` | +1 −0 | L29 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/scripts/connected-proof-coverage.test.mjs` | +59 −76 | L10, L12-31, L33, removed after L54, L67, L76, L85, L100-102, L106, L109-116, L118-125, L133, L140-149, L165-167 |
| modified | `web/scripts/connected-proof.mjs` | +29 −32 | L2271-2277, L2280-2281, L2283, L2287-2291, L2293-2297, L2309, L2312-2315, L2318-2321 |
| modified | `web/src/pages/connected/ConnectedApp.leaving.test.tsx` | +18 −7 | L4, L484, L496-510, L523 |
| modified | `web/src/pages/connected/ConnectedApp.options.test.tsx` | +35 −8 | L3-4, L1059-1085, L1087-1088, L1093-1096 |
| modified | `web/src/pages/connected/ConnectedApp.tsx` | +1 −8 | removed after L23, L181 |
| deleted | `web/src/pages/connected/Coverage.bento.answerKey.test.tsx` | +0 −793 | — |
| deleted | `web/src/pages/connected/Coverage.critique.test.tsx` | +0 −1091 | — |
| deleted | `web/src/pages/connected/Coverage.impeccable.audit.test.tsx` | +0 −89 | — |
| deleted | `web/src/pages/connected/Coverage.page.test.tsx` | +0 −547 | — |
| deleted | `web/src/pages/connected/Coverage.panel.test.tsx` | +0 −1175 | — |
| deleted | `web/src/pages/connected/Coverage.ql-F-WCV-004.test.tsx` | +0 −32 | — |
| deleted | `web/src/pages/connected/Coverage.s11.audit.test.tsx` | +0 −84 | — |
| deleted | `web/src/pages/connected/Coverage.s11b.audit.test.tsx` | +0 −110 | — |
| deleted | `web/src/pages/connected/Coverage.shell.test.tsx` | +0 −189 | — |
| modified | `web/src/pages/connected/Coverage.tsx` | +2 −618 | removed after L0, removed after L1, L4-5 |
| modified | `web/src/pages/connected/MarketFileSettings.ql-F-WCV-040.test.tsx` | +111 −15 | L3, removed after L6, L10, L138-174, L220-254, L256-292 |
| added | `web/src/pages/connected/coverage/AgencyMark.test.tsx` | +38 −0 | L1-38 |
| modified | `web/src/pages/connected/coverage/AgencyMark.tsx` | +33 −1 | L2-34 |
| deleted | `web/src/pages/connected/coverage/FigureSources.tsx` | +0 −29 | — |
| deleted | `web/src/pages/connected/coverage/FilterChips.answerKey.test.tsx` | +0 −541 | — |
| deleted | `web/src/pages/connected/coverage/FilterChips.s16.audit.test.tsx` | +0 −53 | — |
| deleted | `web/src/pages/connected/coverage/FilterChips.test.tsx` | +0 −225 | — |
| deleted | `web/src/pages/connected/coverage/FilterChips.tsx` | +0 −507 | — |
| deleted | `web/src/pages/connected/coverage/GridView.answerKey.test.tsx` | +0 −1065 | — |
| deleted | `web/src/pages/connected/coverage/GridView.help.answerKey.test.tsx` | +0 −240 | — |
| deleted | `web/src/pages/connected/coverage/GridView.test.tsx` | +0 −266 | — |
| deleted | `web/src/pages/connected/coverage/GridView.tsx` | +0 −378 | — |
| deleted | `web/src/pages/connected/coverage/PanelCard.answerKey.test.tsx` | +0 −144 | — |
| deleted | `web/src/pages/connected/coverage/PanelCard.test.tsx` | +0 −80 | — |
| deleted | `web/src/pages/connected/coverage/PanelCard.tsx` | +0 −99 | — |
| deleted | `web/src/pages/connected/coverage/ScatterView.test.tsx` | +0 −208 | — |
| deleted | `web/src/pages/connected/coverage/ScatterView.tsx` | +0 −510 | — |
| deleted | `web/src/pages/connected/coverage/SidePanel.test.tsx` | +0 −239 | — |
| deleted | `web/src/pages/connected/coverage/SidePanel.tsx` | +0 −389 | — |
| deleted | `web/src/pages/connected/coverage/StripPopover.answerKey.test.tsx` | +0 −60 | — |
| deleted | `web/src/pages/connected/coverage/StripPopover.test.tsx` | +0 −38 | — |
| deleted | `web/src/pages/connected/coverage/StripPopover.tsx` | +0 −43 | — |
| deleted | `web/src/pages/connected/coverage/TrendView.break.test.tsx` | +0 −93 | — |
| deleted | `web/src/pages/connected/coverage/TrendView.test.tsx` | +0 −97 | — |
| deleted | `web/src/pages/connected/coverage/TrendView.tsx` | +0 −294 | — |
| modified | `web/src/pages/connected/coverage/ciGuard.test.ts` | +1 −1 | L13 |
| deleted | `web/src/pages/connected/coverage/cohort.test.ts` | +0 −355 | — |
| deleted | `web/src/pages/connected/coverage/cohort.ts` | +0 −227 | — |
| deleted | `web/src/pages/connected/coverage/columnHelp.answerKey.test.ts` | +0 −85 | — |
| deleted | `web/src/pages/connected/coverage/columnHelp.test.ts` | +0 −59 | — |
| deleted | `web/src/pages/connected/coverage/columnHelp.ts` | +0 −62 | — |
| deleted | `web/src/pages/connected/coverage/coverageCss.test.ts` | +0 −116 | — |
| modified | `web/src/pages/connected/coverage/coverageMath.ts` | +5 −4 | L141, L222, L229, L256, L297 |
| deleted | `web/src/pages/connected/coverage/deltaTone.answerKey.test.ts` | +0 −143 | — |
| deleted | `web/src/pages/connected/coverage/figureTrace.test.ts` | +0 −81 | — |
| deleted | `web/src/pages/connected/coverage/figureTrace.ts` | +0 −69 | — |
| deleted | `web/src/pages/connected/coverage/filtersScatter.audit.test.tsx` | +0 −84 | — |
| deleted | `web/src/pages/connected/coverage/marketGroup.answerKey.test.ts` | +0 −99 | — |
| deleted | `web/src/pages/connected/coverage/membership.test.ts` | +0 −54 | — |
| deleted | `web/src/pages/connected/coverage/model.columns.test.ts` | +0 −77 | — |
| deleted | `web/src/pages/connected/coverage/model.order.answerKey.test.ts` | +0 −67 | — |
| deleted | `web/src/pages/connected/coverage/model.rvColumns.test.ts` | +0 −182 | — |
| deleted | `web/src/pages/connected/coverage/model.temperature.test.ts` | +0 −145 | — |
| deleted | `web/src/pages/connected/coverage/model.test.ts` | +0 −421 | — |
| deleted | `web/src/pages/connected/coverage/model.ts` | +0 −1286 | — |
| deleted | `web/src/pages/connected/coverage/names.audit.test.ts` | +0 −52 | — |
| deleted | `web/src/pages/connected/coverage/noEndDate.answerKey.test.ts` | +0 −33 | — |
| deleted | `web/src/pages/connected/coverage/noEndDate.test.ts` | +0 −19 | — |
| deleted | `web/src/pages/connected/coverage/noEndDate.ts` | +0 −22 | — |
| deleted | `web/src/pages/connected/coverage/panelReaders.test.ts` | +0 −65 | — |
| deleted | `web/src/pages/connected/coverage/panelReaders.ts` | +0 −43 | — |
| deleted | `web/src/pages/connected/coverage/replyFixture.ts` | +0 −633 | — |
| deleted | `web/src/pages/connected/coverage/rvNote.audit.test.tsx` | +0 −113 | — |
| deleted | `web/src/pages/connected/coverage/rvReply.answerKey.test.ts` | +0 −505 | — |
| deleted | `web/src/pages/connected/coverage/rvReply.test.ts` | +0 −51 | — |
| deleted | `web/src/pages/connected/coverage/rvReply.ts` | +0 −187 | — |
| deleted | `web/src/pages/connected/coverage/screens.test.ts` | +0 −82 | — |
| deleted | `web/src/pages/connected/coverage/screens.ts` | +0 −151 | — |
| deleted | `web/src/pages/connected/coverage/scrollClear.test.ts` | +0 −115 | — |
| deleted | `web/src/pages/connected/coverage/scrollClear.ts` | +0 −32 | — |
| deleted | `web/src/pages/connected/coverage/sideCards.answerKey.test.tsx` | +0 −706 | — |
| modified | `web/src/pages/connected/coverage/smallText.answerKey.test.ts` | +23 −25 | L4, L22, L32, L115-116, L123-124, L127-133, L136-144 |
| deleted | `web/src/pages/connected/coverage/useRowUnits.test.tsx` | +0 −107 | — |
| deleted | `web/src/pages/connected/coverage/useRowUnits.ts` | +0 −126 | — |
| deleted | `web/src/pages/connected/coverageBento/ParallelCoordinates.answerKey.test.tsx` | +0 −186 | — |
| deleted | `web/src/pages/connected/coverageBento/ParallelCoordinates.test.tsx` | +0 −98 | — |
| deleted | `web/src/pages/connected/coverageBento/ParallelCoordinates.tsx` | +0 −162 | — |
| deleted | `web/src/pages/connected/coverageBento/RvBookPanelViews.test.tsx` | +0 −152 | — |
| deleted | `web/src/pages/connected/coverageBento/RvBookPanelViews.tsx` | +0 −131 | — |
| deleted | `web/src/pages/connected/coverageBento/columnChooser.answerKey.test.ts` | +0 −93 | — |
| deleted | `web/src/pages/connected/coverageBento/columnChooser.test.ts` | +0 −85 | — |
| deleted | `web/src/pages/connected/coverageBento/columnChooser.ts` | +0 −78 | — |
| deleted | `web/src/pages/connected/coverageBento/coverageBento.files.test.ts` | +0 −12 | — |
| deleted | `web/src/pages/connected/coverageBento/layoutModel.answerKey.test.ts` | +0 −148 | — |
| deleted | `web/src/pages/connected/coverageBento/layoutModel.test.ts` | +0 −49 | — |
| deleted | `web/src/pages/connected/coverageBento/layoutModel.ts` | +0 −69 | — |
| deleted | `web/src/pages/connected/coverageBento/layoutRows.answerKey.test.ts` | +0 −57 | — |
| deleted | `web/src/pages/connected/coverageBento/layoutRows.test.ts` | +0 −15 | — |
| deleted | `web/src/pages/connected/coverageBento/layoutRows.ts` | +0 −39 | — |
| deleted | `web/src/pages/connected/coverageBento/parallelCoordinatesModel.ts` | +0 −78 | — |
| deleted | `web/src/pages/connected/coverageBento/rvBookPanels.answerKey.test.tsx` | +0 −451 | — |
| deleted | `web/src/pages/connected/coverageBento/rvBookPanels.ts` | +0 −157 | — |
| deleted | `web/src/pages/connected/coverageBento/rvCell.test.ts` | +0 −51 | — |
| deleted | `web/src/pages/connected/coverageBento/rvCell.ts` | +0 −39 | — |
| deleted | `web/src/pages/connected/coverageBento/sectorAverages.audit.test.tsx` | +0 −70 | — |
| modified | `web/src/pages/connected/coverageData.test.ts` | +2 −249 | L1-2 |
| modified | `web/src/pages/connected/coverageData.ts` | +0 −328 | removed after L0, removed after L32 |
| modified | `web/src/pages/connected/directionRule.answerKey.test.ts` | +2 −20 | removed after L15, L123, removed after L135, removed after L146, L149 |
| modified | `web/src/pages/connected/drawnNames.ts` | +8 −1 | L27, L33-39 |
| modified | `web/src/pages/connected/report/forecastDrivers.ts` | +1 −1 | L57 |
| modified | `web/src/pages/connected/start/ContextStep.rvPrefill.test.tsx` | +2 −2 | L113, L121 |
| added | `web/src/pages/connected/workbench/ChartsCompareLens.tsx` | +29 −0 | L1-29 |
| added | `web/src/pages/connected/workbench/CollectionParts.tsx` | +38 −0 | L1-38 |
| added | `web/src/pages/connected/workbench/CoverageWorkbench.chartsInvariants.test.tsx` | +193 −0 | L1-193 |
| added | `web/src/pages/connected/workbench/CoverageWorkbench.invariants.test.tsx` | +262 −0 | L1-262 |
| modified | `web/src/pages/connected/workbench/CoverageWorkbench.shell.test.tsx` | +66 −14 | L8-14, L61, L66-70, removed after L85, L87, L109, L162, L202, L263-311 |
| modified | `web/src/pages/connected/workbench/CoverageWorkbench.tsx` | +107 −74 | L6, L14-15, L29-31, removed after L32, L39, L76-79, removed after L80, L93, L98, L166-167, L210-220, L225, removed after L228, L239, L247, L251, L273, L275, L280-281, L283, L287, L291, removed after L298, L301, L322, L359-360, L388, L391-392, removed after L393, L403-427, L430, L441-475, L492, L497 |
| added | `web/src/pages/connected/workbench/CreditRiskLens.test.tsx` | +182 −0 | L1-182 |
| added | `web/src/pages/connected/workbench/CreditRiskLens.tsx` | +52 −0 | L1-52 |
| added | `web/src/pages/connected/workbench/DownsideRecoveryRow.tsx` | +227 −0 | L1-227 |
| modified | `web/src/pages/connected/workbench/FilterDrawer.test.tsx` | +5 −0 | L36-40 |
| modified | `web/src/pages/connected/workbench/FilterDrawer.tsx` | +5 −2 | L12-13, L19, L46, L62 |
| modified | `web/src/pages/connected/workbench/FilterDrawerTabs.tsx` | +17 −5 | L15-17, L26-30, L93-98, L117-118, L203 |
| modified | `web/src/pages/connected/workbench/InspectorAndTrace.test.tsx` | +3 −1 | L55-56, L138 |
| modified | `web/src/pages/connected/workbench/IssuerInspector.tsx` | +78 −22 | L21-22, L26, L99, L107, L139-147, L159, L161, L171-173, L178, L182, L186-199, L202-212, L227, L234-252, L264, L266-276 |
| added | `web/src/pages/connected/workbench/MaturityCovenantsCards.tsx` | +307 −0 | L1-307 |
| modified | `web/src/pages/connected/workbench/MonitorBentoRow3.test.tsx` | +2 −0 | L106-107 |
| modified | `web/src/pages/connected/workbench/MonitorHeatmapCard.tsx` | +9 −5 | L62-64, L71-73, L87, L123, L135 |
| modified | `web/src/pages/connected/workbench/MonitorKpiRow.tsx` | +1 −1 | L93 |
| modified | `web/src/pages/connected/workbench/MonitorLens.core.test.tsx` | +3 −1 | L60-62 |
| modified | `web/src/pages/connected/workbench/MonitorLens.tsx` | +7 −4 | L4, L34, L50, L83, L93-94, L256 |
| modified | `web/src/pages/connected/workbench/MonitorMoversCard.tsx` | +7 −2 | L61-66, L156 |
| modified | `web/src/pages/connected/workbench/MonitorRatingTabbedCard.tsx` | +3 −3 | L49, L232, L345 |
| modified | `web/src/pages/connected/workbench/MonitorSectorChartCard.tsx` | +1 −1 | L21 |
| added | `web/src/pages/connected/workbench/OverlaidTrendsOverlays.test.tsx` | +296 −0 | L1-296 |
| added | `web/src/pages/connected/workbench/OverlaidTrendsView.test.tsx` | +216 −0 | L1-216 |
| added | `web/src/pages/connected/workbench/OverlaidTrendsView.tsx` | +343 −0 | L1-343 |
| added | `web/src/pages/connected/workbench/QualitativeLens.test.tsx` | +246 −0 | L1-246 |
| added | `web/src/pages/connected/workbench/QualitativeLens.tsx` | +220 −0 | L1-220 |
| added | `web/src/pages/connected/workbench/RvHistoryPanel.tsx` | +196 −0 | L1-196 |
| added | `web/src/pages/connected/workbench/SavedViewsMenu.test.tsx` | +190 −0 | L1-190 |
| added | `web/src/pages/connected/workbench/SavedViewsMenu.tsx` | +268 −0 | L1-268 |
| added | `web/src/pages/connected/workbench/ScatterAndCurveView.tsx` | +296 −0 | L1-296 |
| added | `web/src/pages/connected/workbench/ScatterCompare.test.tsx` | +97 −0 | L1-97 |
| modified | `web/src/pages/connected/workbench/ScopeBar.tsx` | +113 −18 | L1, L6-7, L9, L13, L15, L40, L43-71, L89, L95-150, L157, L161-162, L164, L173, L177, L205-213, L221, L225-226, L229, L238 |
| modified | `web/src/pages/connected/workbench/ScopedSignalStrip.tsx` | +2 −5 | L38, L58 |
| modified | `web/src/pages/connected/workbench/ScreenerControls.tsx` | +8 −3 | L1, L8-13, L51 |
| modified | `web/src/pages/connected/workbench/ScreenerPreview.tsx` | +38 −23 | L1, L3, L23, L99-100, L104, L108, L110, L118, L136-140, L142, L148-154, L209, L241, L259, L270, L342, L362, L364, L367-369, L378, L402-406 |
| added | `web/src/pages/connected/workbench/SideBySideCompareView.tsx` | +146 −0 | L1-146 |
| added | `web/src/pages/connected/workbench/TrendPlot.tsx` | +156 −0 | L1-156 |
| added | `web/src/pages/connected/workbench/WatchlistManager.test.tsx` | +242 −0 | L1-242 |
| added | `web/src/pages/connected/workbench/WatchlistManager.tsx` | +232 −0 | L1-232 |
| modified | `web/src/pages/connected/workbench/WorkbenchBentoCard.tsx` | +1 −1 | L87 |
| modified | `web/src/pages/connected/workbench/WorkbenchRegressions.test.tsx` | +4 −3 | L7, L31-32, L34 |
| added | `web/src/pages/connected/workbench/invariantFixture.tsx` | +80 −0 | L1-80 |
| added | `web/src/pages/connected/workbench/qualitativeModel.ts` | +215 −0 | L1-215 |
| modified | `web/src/pages/connected/workbench/screenerPacks.test.ts` | +26 −2 | L7, L37, L43-64, L285-286 |
| modified | `web/src/pages/connected/workbench/screenerPacks.ts` | +117 −30 | L1, L5, L105-107, L110-113, L130, L138-148, L150-151, L154-164, L170-191, L204, L208-221, L229-244, L255-260, L267, L271, L290-296, L298, L300, L303, L307-318 |
| added | `web/src/pages/connected/workbench/trendsHelpers.ts` | +138 −0 | L1-138 |
| modified | `web/src/pages/connected/workbench/workbenchApi.ts` | +92 −6 | L3-4, L13-14, L16-17, L19-20, L23-72, L118, L120, L123, L128-132, L141-144, L155-176 |
| modified | `web/src/pages/connected/workbench/workbenchTypes.ts` | +136 −17 | L1-2, L17-20, L22, L25, L31-33, L58, L69, L75-98, L134-150, L154-158, L161, L169, L179, L181-185, L206-228, L303, L311, L319, L321, L331, L341, L347-386 |
| modified | `web/src/styles/clean-sheet-coverage.css` | +2 −95 | L1, removed after L8, L75, removed after L87, removed after L106, removed after L115, removed after L131, removed after L139 |
| modified | `web/src/utils/creditColour.ts` | +15 −11 | L88-100, L109-110 |
