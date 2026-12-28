# Changes for the work PC

From `6a4f46f1c414` (the version the work PC last adapted) to `4c553c0a8b7e` (2026-12-06T04:48:01Z). 80 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `99519612c` 2026-12-06 docs(work-pc): change pack for 6a4f46f1c
- `4c553c0a8` 2026-12-06 Integrate Coverage Workbench stack (#438–#456) with D-W2-02/03 fixes (Merge pull request #458: Coverage Workbench stack (#438–#456) integration)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.importlinter` | +2 −2 | L37-38 |
| modified | `VERIFICATION.md` | +45 −36 | L7-51, removed after L988 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/audit/2026-12-04-quality-loop/tools/anchor-sources.json` | +2 −0 | L5, L10 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +52 −13 | L36, L52, L59, L587, L613, L630-639, L666-670, L676-685, L689, L765, L775, L790, L1058-1064, L1080-1090 |
| added | `react_frontend/coverage_engine/__init__.py` | +1 −0 | L1 |
| added | `react_frontend/coverage_engine/analytics.py` | +362 −0 | L1-362 |
| added | `react_frontend/coverage_engine/authz.py` | +176 −0 | L1-176 |
| added | `react_frontend/coverage_engine/csv_export.py` | +70 −0 | L1-70 |
| added | `react_frontend/coverage_engine/live_builder.py` | +362 −0 | L1-362 |
| added | `react_frontend/coverage_engine/live_market.py` | +186 −0 | L1-186 |
| added | `react_frontend/coverage_engine/profiles.py` | +427 −0 | L1-427 |
| added | `react_frontend/coverage_engine/query_engine.py` | +505 −0 | L1-505 |
| added | `react_frontend/coverage_engine/risk_extractors.py` | +506 −0 | L1-506 |
| added | `react_frontend/coverage_engine/service.py` | +317 −0 | L1-317 |
| added | `react_frontend/coverage_engine/service_projections.py` | +397 −0 | L1-397 |
| added | `react_frontend/coverage_engine/signal_projection.py` | +273 −0 | L1-273 |
| added | `react_frontend/coverage_engine/snapshot_store.py` | +164 −0 | L1-164 |
| added | `react_frontend/coverage_engine/statements.py` | +520 −0 | L1-520 |
| added | `react_frontend/coverage_engine/watchlist_routes.py` | +157 −0 | L1-157 |
| added | `react_frontend/coverage_portfolios.py` | +289 −0 | L1-289 |
| modified | `react_frontend/market.py` | +317 −6 | L18, L53-54, L179-181, L212-216, L229-231, L274-278, L333-345, L372-373, L396-400, L490, L772, L816, L929, L1392-1400, L1407-1410, L1415-1421, L1435-1437, L1440, L1520-1760, L2188-2190, L2253-2256, L2262-2263 |
| added | `react_frontend/market_history.py` | +438 −0 | L1-438 |
| added | `react_frontend/market_match.py` | +172 −0 | L1-172 |
| modified | `react_frontend/screens.py` | +23 −2 | L27, L53, L758-760, L781-791, L887-890, L1289, L1311-1312 |
| modified | `react_frontend/signal_host.py` | +35 −5 | L43, L57-58, L110-118, L120-138, L161-164 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/accounts/screens.py` | +143 −45 | L25, L59-71, L194, L197, L203, L210, L313-317, L327-332, L334, L341-361, L402-411, L418-429, L439, L441-445, L453, L470-477, L479-482, L485-492, removed after L497, L499, L501, L503-505, L508-515, L517-522, removed after L523, L540-541, L562-563, L575, L582-583, L589-596, L635, L706-711, L724, L727 |
| added | `src/deploy_workflow/accounts/screens_v2.py` | +302 −0 | L1-302 |
| added | `src/deploy_workflow/accounts/watchlists.py` | +370 −0 | L1-370 |
| modified | `src/deploy_workflow/owners/cpos.py` | +22 −0 | L45, L93, L145, L212-228, L1123-1124 |
| modified | `src/deploy_workflow/owners/cpos_history.py` | +8 −1 | L14, L25, L80, L122-123, L139, L158, L161 |
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +21 −0 | L50, L313, L409, L1734-1750, L2200 |
| modified | `src/deploy_workflow/rv_book.py` | +5 −4 | L56, L132, L135, L149, L422 |
| added | `src/deploy_workflow/rv_history_pin.py` | +280 −0 | L1-280 |
| added | `src/deploy_workflow/sector_taxonomy.py` | +64 −0 | L1-64 |
| modified | `src/deploy_workflow/signal/service.py` | +15 −3 | L119, L143-144, L150-156, L160-162, L170-171 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_auth_deny_by_default.py` | +56 −14 | L134-138, L147-149, L169-170, L173, L353-361, L399, L420, L422-447, L452-454, L460-461, L467, L711-712 |
| added | `tests/test_coverage_analytics.py` | +204 −0 | L1-204 |
| added | `tests/test_coverage_analytics_answer_key.py` | +77 −0 | L1-77 |
| added | `tests/test_coverage_portfolios_answer_key.py` | +331 −0 | L1-331 |
| added | `tests/test_coverage_profiles.py` | +145 −0 | L1-145 |
| added | `tests/test_coverage_profiles_answer_key.py` | +225 −0 | L1-225 |
| added | `tests/test_coverage_query_engine.py` | +273 −0 | L1-273 |
| added | `tests/test_coverage_query_engine_answer_key.py` | +130 −0 | L1-130 |
| added | `tests/test_coverage_risk_answer_key.py` | +133 −0 | L1-133 |
| added | `tests/test_coverage_risk_extractors.py` | +215 −0 | L1-215 |
| added | `tests/test_coverage_service_answer_key.py` | +294 −0 | L1-294 |
| added | `tests/test_coverage_service_round3.py` | +64 −0 | L1-64 |
| added | `tests/test_coverage_statements.py` | +196 −0 | L1-196 |
| added | `tests/test_coverage_statements_answer_key.py` | +178 −0 | L1-178 |
| added | `tests/test_cp8_rv_pin.py` | +244 −0 | L1-244 |
| added | `tests/test_cp8_rv_pin_answer_key.py` | +216 −0 | L1-216 |
| added | `tests/test_csv_export_and_query_ext.py` | +148 −0 | L1-148 |
| added | `tests/test_live_builder.py` | +348 −0 | L1-348 |
| added | `tests/test_market_history_answer_key.py` | +289 −0 | L1-289 |
| added | `tests/test_market_history_guards.py` | +107 −0 | L1-107 |
| added | `tests/test_market_match_answer_key.py` | +197 −0 | L1-197 |
| added | `tests/test_market_match_http.py` | +98 −0 | L1-98 |
| added | `tests/test_market_match_sector_limit.py` | +69 −0 | L1-69 |
| added | `tests/test_market_pin_deadline.py` | +150 −0 | L1-150 |
| added | `tests/test_screens_v2_store.py` | +167 −0 | L1-167 |
| added | `tests/test_screens_v2_store_answer_key.py` | +191 −0 | L1-191 |
| added | `tests/test_sector_taxonomy.py` | +109 −0 | L1-109 |
| added | `tests/test_service_projections.py` | +265 −0 | L1-265 |
| added | `tests/test_signal_loop_failopen.py` | +55 −0 | L1-55 |
| added | `tests/test_signal_projection.py` | +286 −0 | L1-286 |
| added | `tests/test_signal_projection_answer_key.py` | +163 −0 | L1-163 |
| added | `tests/test_snapshot_ring.py` | +57 −0 | L1-57 |
| added | `tests/test_snapshot_ring_answer_key.py` | +121 −0 | L1-121 |
| added | `tests/test_watchlists_authz.py` | +202 −0 | L1-202 |
| added | `tests/test_watchlists_authz_answer_key.py` | +177 −0 | L1-177 |
| added | `tests/test_watchlists_http.py` | +302 −0 | L1-302 |
| added | `tests/test_watchlists_http_answer_key.py` | +219 −0 | L1-219 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/ConnectedApp.tsx` | +8 −2 | L241, L254, L288, L292, L378-380, L458 |
| added | `web/src/pages/connected/MarketFileSettings.history.test.tsx` | +35 −0 | L1-35 |
| modified | `web/src/pages/connected/MarketFileSettings.tsx` | +62 −0 | L2, L81-86, L952-1005, L1066 |
| modified | `web/src/pages/connected/StartRun.tsx` | +45 −3 | L116, L123, L129-131, L271, L278, L335, L497, L508, L512, L629-641, L698-699, L701-714, L991-992, L1447-1448, L1645 |
| added | `web/src/pages/connected/start/ContextStep.rvPrefill.test.tsx` | +121 −0 | L1-121 |
| modified | `web/src/pages/connected/start/ContextStep.tsx` | +48 −0 | L3, L279-293, L309-340 |
| modified | `web/src/pages/connected/start/intake.ts` | +17 −2 | L263-271, L329, L719-723, L734, L750 |
| modified | `web/src/pages/connected/start/intakeHooks.ts` | +79 −1 | L3, L124-201 |
