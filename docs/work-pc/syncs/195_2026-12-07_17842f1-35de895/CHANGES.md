# Changes for the work PC

From `17842f17a901` (the version the work PC last adapted) to `35de89542609` (2026-12-07T09:33:02Z). 54 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `6e6ae4038` 2026-12-07 docs(work-pc): change pack for 17842f17a
- `35de89542` 2026-12-07 Coverage Workbench Wave 4 integration (#473, #474, #484–#489, #491, #494) (Merge pull request #567 from EricMG13/claude/int-cov-w4)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +31 −44 | L7-37, removed after L78, removed after L86, removed after L94, removed after L973 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/coverage_engine/http_routes.py` | +33 −9 | L60, L65-66, L124-128, L139-142, L147, L181-194, L199-201, L223, L229, L237 |
| modified | `react_frontend/coverage_engine/live_builder.py` | +121 −32 | L14, L21, L30, L53-59, L160, L164, L168-169, L172-173, L181, L187-189, L283-319, L352, L358-362, L366, L377, L382-390, L396-397, L399, L404-415, L419-426, L429-432, L437, L439, L444, L447-453, L458, L467-468, L484-487, L489, L495-496 |
| modified | `react_frontend/coverage_engine/live_market.py` | +278 −35 | L3-4, L7-8, removed after L9, L11, L13-14, L20, L24, L31-175, L216-244, L281-287, L316-329, L331, removed after L335, L341-342, L345-346, L348-353, L360-363, L375-400, L427-431, L433, L439, L474-475, L477-479, L482-500, L505-506 |
| modified | `react_frontend/coverage_engine/profiles.py` | +15 −4 | L6, L11, L330-341, L355 |
| modified | `react_frontend/coverage_engine/query_engine.py` | +68 −6 | L17, L29, L40, L50-51, L175-177, removed after L179, L342-354, L374-375, L390-391, L402, L466-467, L481-487, L491-498, L549-550, L579, L581, L584-586, L595, L605, L622-626, L628, L653-662 |
| modified | `react_frontend/coverage_engine/service.py` | +22 −6 | L5, L13, L197-200, L222, L225, L227-228, L233-243, L291 |
| modified | `react_frontend/coverage_engine/service_projections.py` | +653 −11 | L4, L7, L12, L16, L18, L31-42, L45, L48, L111-705, L779-795, L924-925, L936-940, L1056-1066, L1068-1071 |
| modified | `react_frontend/coverage_engine/snapshot_store.py` | +2 −0 | L37-38 |
| modified | `react_frontend/coverage_engine/statements.py` | +22 −6 | L40-41, L52, L67, L126, L326-329, L362-366, L369, L439-444, L453 |
| modified | `react_frontend/market_history.py` | +110 −16 | L61, L74-77, L269-271, L323-331, L349-363, L403-426, L430, L432-442, L444-451, L453-485, L498 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/coverage_vocabulary.py` | +14 −1 | L111-119, L245, L267-268, L357, L466 |
| modified | `src/deploy_workflow/recommendation.py` | +4 −1 | L146-147, L662, L668 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_coverage_query_engine.py` | +59 −0 | L124-182 |
| modified | `tests/test_coverage_service.py` | +79 −0 | L17-19, L196-271 |
| modified | `tests/test_coverage_statements.py` | +11 −0 | L65, L84, L99-107 |
| added | `tests/test_coverage_workbench_regressions.py` | +222 −0 | L1-222 |
| modified | `tests/test_csv_export_and_query_ext.py` | +48 −0 | L14, L107-110, L158-200 |
| modified | `tests/test_live_builder.py` | +712 −12 | L5, L10, L16, L18, L25, L29, L35, L54-55, L70, L100-226, L244-245, L263-264, removed after L273, L281, L284-285, L291-296, L298, L634-694, L783-784, L794, L812-891, removed after L924, removed after L955, L972-1388 |
| modified | `tests/test_recommendation.py` | +7 −0 | L1920-1926 |
| modified | `tests/test_service_projections.py` | +12 −1 | L110, L127-137 |
| modified | `tests/test_snapshot_ring.py` | +13 −1 | L17-29 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/components/application/slideout-menus/slideout-menu.tsx` | +3 −0 | L93, L104, L130 |
| modified | `web/src/pages/connected/ConnectedApp.tsx` | +8 −1 | L22, L182-188 |
| modified | `web/src/pages/connected/Coverage.tsx` | +10 −0 | L15, L576-584 |
| added | `web/src/pages/connected/workbench/CoverageWorkbench.shell.test.tsx` | +259 −0 | L1-259 |
| added | `web/src/pages/connected/workbench/CoverageWorkbench.tsx` | +493 −0 | L1-493 |
| added | `web/src/pages/connected/workbench/FilterDrawer.test.tsx` | +155 −0 | L1-155 |
| added | `web/src/pages/connected/workbench/FilterDrawer.tsx` | +140 −0 | L1-140 |
| added | `web/src/pages/connected/workbench/FilterDrawerTabs.tsx` | +301 −0 | L1-301 |
| added | `web/src/pages/connected/workbench/InspectorAndTrace.test.tsx` | +171 −0 | L1-171 |
| added | `web/src/pages/connected/workbench/IssuerInspector.tsx` | +349 −0 | L1-349 |
| added | `web/src/pages/connected/workbench/MonitorBentoRow3.test.tsx` | +227 −0 | L1-227 |
| added | `web/src/pages/connected/workbench/MonitorBentoRow46.test.tsx` | +211 −0 | L1-211 |
| added | `web/src/pages/connected/workbench/MonitorHeatmapCard.tsx` | +137 −0 | L1-137 |
| added | `web/src/pages/connected/workbench/MonitorKpiRow.tsx` | +101 −0 | L1-101 |
| added | `web/src/pages/connected/workbench/MonitorLens.core.test.tsx` | +158 −0 | L1-158 |
| added | `web/src/pages/connected/workbench/MonitorLens.tsx` | +262 −0 | L1-262 |
| added | `web/src/pages/connected/workbench/MonitorMoversCard.tsx` | +156 −0 | L1-156 |
| added | `web/src/pages/connected/workbench/MonitorRatingTabbedCard.tsx` | +361 −0 | L1-361 |
| added | `web/src/pages/connected/workbench/MonitorScorecardCard.tsx` | +156 −0 | L1-156 |
| added | `web/src/pages/connected/workbench/MonitorSectorChartCard.tsx` | +227 −0 | L1-227 |
| added | `web/src/pages/connected/workbench/ScopeBar.tsx` | +163 −0 | L1-163 |
| added | `web/src/pages/connected/workbench/ScopedSignalStrip.tsx` | +72 −0 | L1-72 |
| added | `web/src/pages/connected/workbench/ScreenerControls.tsx` | +68 −0 | L1-68 |
| added | `web/src/pages/connected/workbench/ScreenerLens.tsx` | +1 −0 | L1 |
| added | `web/src/pages/connected/workbench/ScreenerPreview.tsx` | +404 −0 | L1-404 |
| added | `web/src/pages/connected/workbench/WorkbenchBentoCard.tsx` | +113 −0 | L1-113 |
| added | `web/src/pages/connected/workbench/WorkbenchRegressions.test.tsx` | +129 −0 | L1-129 |
| added | `web/src/pages/connected/workbench/screenerPacks.test.ts` | +400 −0 | L1-400 |
| added | `web/src/pages/connected/workbench/screenerPacks.ts` | +232 −0 | L1-232 |
| added | `web/src/pages/connected/workbench/useVirtualRows.ts` | +69 −0 | L1-69 |
| added | `web/src/pages/connected/workbench/workbenchApi.ts` | +215 −0 | L1-215 |
| added | `web/src/pages/connected/workbench/workbenchTypes.ts` | +268 −0 | L1-268 |
