# Changes for the work PC

From `024cdd970012` (the version the work PC last adapted) to `24aeab8e369b` (2026-12-07T13:43:56Z). 173 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `4bff29625` 2026-12-07 docs(work-pc): change pack for 024cdd970
- `24aeab8e3` 2026-12-07 Signal S2 integration: News Pack and CP-NEWS (#549–#556) (Merge pull request #571 from EricMG13/claude/int-sig-s2)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `METHODOLOGY-REVIEW.md` | +2 −1 | L1319, L1321 |
| modified | `VERIFICATION.md` | +19 −21 | L7-25, removed after L986 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/reuse/selected-methods/CPOS_REGISTER_SCOPE.md` | +4 −0 | L41-44 |
| modified | `docs/reuse/selected-methods/manifest.json` | +10 −1 | L1117, L1189-1197 |
| added | `docs/reuse/selected-methods/skills/cp-news-issuer-news/SKILL.md` | +39 −0 | L1-39 |

### proof

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `proof/admission.py` | +31 −2 | L8, L34-58, L62-65, L99 |
| added | `proof/handoffs/CP-NEWS.md` | +49 −0 | L1-49 |
| modified | `proof/launcher.py` | +1 −0 | L221 |
| modified | `proof/test_launcher.py` | +2 −2 | L36, L710 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +20 −7 | L46, L474-477, L572-581, L584-585, L587-588, L590 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_vii/contracts.py` | +37 −12 | L61-72, L78-79, L82-83, L86-87, L90-91, L94-95, L108, L116-127, L134, L207 |
| modified | `src/deploy_vii/methodology.json` | +24 −6 | L125-136, L200-201, L315-316, L494-495, L540-541, L564-565, L716-717 |
| modified | `src/deploy_vii/report_view.py` | +1 −0 | L113 |
| modified | `src/deploy_workflow/credit_os/evidence.py` | +214 −1 | L6-8, L10, L19, L25, L28-33, L487-680, L708-714, L763 |
| modified | `src/deploy_workflow/credit_os/store.py` | +8 −0 | L185-187, L195, L339-341, L443 |
| modified | `src/deploy_workflow/credit_os_chips.py` | +50 −19 | L72, L325-329, L334, L343-344, L373, L378, L383, L385-390, L650-655, L657, L794, L863-873, L876, L892, L895, L907-909, L927, L931-936 |
| modified | `src/deploy_workflow/credit_snapshot.py` | +19 −1 | L233-239, L241-244, L257-262, L324-325 |
| modified | `src/deploy_workflow/handoff_contract.py` | +18 −1 | L8, L174-190 |
| modified | `src/deploy_workflow/inbox/activity.py` | +20 −4 | L54-58, L62-63, L69-71, L74-77, L156-161 |
| modified | `src/deploy_workflow/inbox/runs.py` | +17 −1 | L75-77, L202-205, L218-223, L229, L455-457 |
| modified | `src/deploy_workflow/inbox/scheduler.py` | +58 −26 | L308-309, L318-327, L551, L697-712, L724-728, L730-740, L745-753, L756, removed after L765, L789, L1046-1047 |
| modified | `src/deploy_workflow/inbox/teams.py` | +6 −1 | L457-462 |
| modified | `src/deploy_workflow/intel/grounding.py` | +24 −0 | L14-37 |
| modified | `src/deploy_workflow/intel/leak_guard.py` | +19 −2 | L8, L31, L73-77, L132-142, L161 |
| added | `src/deploy_workflow/intel/news_pack.py` | +808 −0 | L1-808 |
| modified | `src/deploy_workflow/model/handoff.py` | +829 −90 | L16, L27, L32, L68-74, L110, L119, L127-128, L132, L136-137, L210, L214-216, L218, L234-246, L262, L267, L402-411, L950-1238, L1256-1260, L1268-1279, L1282, L1308-1309, L1317, L1322-1326, L1329, L1361, L1374-1378, L1392-1396, L1489, L1516-1617, L1621-1627, L1630, L1636, L1640-1650, L1661-1671, L1702-1703, L1707-1712, L1716, L1718-1719, L1724-1732, L1735-1737, L1761-1762, L1767, L1970-1972, L2320-2326, L2337-2346, L2434, L2445-2463, L2473-2475, L2614-2618, L2625, L2627-2628, L2644, L2657, L2729-2750, L2791-2795, L2819, L2828-2843, L2856-2879, L2881, L2884-2885, L2887-2956, L2977-2982, L3114, L3194-3198, L3200, L3224-3265, L3274, L3284, L3301-3305, L3308-3315, L3370, L3384-3385, L3413, L3418-3424, L3462-3466, L3469-3481, L3723, L3749 |
| modified | `src/deploy_workflow/owners/cpos.py` | +393 −60 | L20, L24, L82-91, L531, L611-613, L647, L651, L676, L685, L723, L1079, L1225-1235, L1254-1259, L1274-1286, L1296-1301, L1328, L1777-1778, L1805, L1842-1851, L1953-1954, L1962-1966, L1983, removed after L2619, L2621-2623, L2637-2681, L2684, L2774, L2784, L2849-2884, L2886-2888, L2890-2944, removed after L2946, L2949, L2952, L2963-2964, L3014-3025, L3028-3032, L3038-3150, L3152-3174, L3212, L3273-3275, L3412-3413, L3485, L3497-3500 |
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +279 −78 | L35, L84-85, L92-100, L141, L554, L649-725, L743, L746-750, L757-760, L762-763, L765-766, L985, L1211-1212, L1810, L1814, L1847, L1909-1910, L1929, L2102-2112, L2119, L2140-2152, L2158, L2192-2193, L2206, L2223-2224, L2380-2384, L2446, L2543-2545, L2548-2551, L2559-2601, L3396-3404, L3406, removed after L3409, L3411, L3413-3415, L3417, L3419-3424, L3426, L3431, L3434, L3438-3448, L3450, L3458, L3460-3464, removed after L3466, L3469, L3487-3489, L3491-3492, L3494-3498, L3500, L3504, L3506, L3509, L3546, L3563, L3587, L3593, L3595-3598, L3667-3671, L3911, L4003, L4034-4039 |
| modified | `src/deploy_workflow/owners/cpos_launch_methods.py` | +21 −3 | L18, L21-33, L175, L177, L195-199 |
| modified | `src/deploy_workflow/owners/cpos_launch_tables.py` | +8 −0 | L1166-1173 |
| modified | `src/deploy_workflow/research/contracts.py` | +6 −4 | L11, L16, L228-229, L231, L236, removed after L237 |
| modified | `src/deploy_workflow/research/webfetch.py` | +13 −3 | L416, L428-430, L439-440, L455-457, L574, L587, L594, L612 |
| modified | `src/deploy_workflow/research/weblookup.py` | +588 −108 | L25, L28, L38-39, L42, L58, L154, removed after L533, L592-604, L697-729, L731-743, L748, L753, L755, L802-1111, L1115-1116, L1119-1126, L1134-1135, L1195-1197, L1199, L1203, L1206-1323, L1332-1333, removed after L1396, L1399, L1412-1419, L1426, L1430, L1434-1441, L1445-1447, L1449, L1460-1461, L1464, L1477-1481, L1497-1504, removed after L1505, L1523, removed after L1544, L1546-1547, L2075-2078, L2085, L2091-2096, L2100, L2102-2105, L2191, L2194-2195, L2205-2207, L2220-2224, L2229, L2235-2236 |
| added | `src/deploy_workflow/run_start/news_pack.py` | +57 −0 | L1-57 |
| modified | `src/deploy_workflow/run_start/prior.py` | +9 −2 | L102, L109-115, L122 |
| modified | `src/deploy_workflow/run_start/reference_portfolio.py` | +1 −1 | L171 |
| modified | `src/deploy_workflow/run_start/service.py` | +93 −10 | L96, L206, L237, L272, L281-287, L289, L298-300, L327-330, L388-389, L425, L430, L446-449, L456-457, L462-463, L479-519, L522, L564, L582, L586-595, L604-605, L793-798 |
| modified | `src/deploy_workflow/run_start/submissions.py` | +848 −150 | L23-24, L55-75, L78, L80, L124-126, L159-162, L226-227, removed after L229, L238-247, L359, L370-372, L393-421, L439, L511-512, L611-641, removed after L652, L655-656, L756-758, L761-764, removed after L1028, L1130-1136, L1141-1145, L1158-1159, L1164-1178, L1195-1201, L1210-1214, L1216-1221, L1254-1255, L1272, L1281, L1331-1352, L1360, L1368, L1388-1398, L1400-1402, L1404, L1433-1445, L1480, L1561, L1579-1583, L1586, L1594, L1598, L1625, L1627, L1633-1636, L1653-1654, L1693-1712, removed after L1715, L1729, L1751, L2102, L2113, L2121-2123, L2153-2159, L2162-2166, L2169-2170, L2177-2182, L2185-2220, removed after L2221, L2223, L2227-2231, L2233-2241, L2244, L2246, L2249, L2251, L2253-2255, L2257, L2259, L2261-2264, L2419, L2422-2426, L2433-2457, L2473-2484, removed after L2500, L2503, L2505, L2513, L2518, L2520-2521, L2560-2561, L2563, L2565, L2567-2568, L2596, L2695, L2728-2729, L2786-2790, L2822, L2849, L2852, removed after L2854, L2856, L2859-2880, L2926, L3027-3035, L3037, L3504, L3508-3901 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/fixtures/fake_launcher.py` | +1 −0 | L37 |
| modified | `tests/fixtures/real_shape_launcher.py` | +1 −0 | L46 |
| modified | `tests/fixtures/run-expectations/outcome-key.json` | +1 −0 | L457 |
| modified | `tests/test_approved_summary_limits.py` | +5 −6 | removed after L4, L30-34 |
| modified | `tests/test_auth_scheduler_actor.py` | +30 −10 | L40, L129, L156, L185, L192-193, L195-197, L204, L214, L217, L220, L224-240 |
| modified | `tests/test_changes.py` | +2 −2 | L545-546 |
| modified | `tests/test_cp8_comparison.py` | +95 −1 | L15-21, L54, L59-70, L119-193 |
| added | `tests/test_cp_news_delivery.py` | +564 −0 | L1-564 |
| added | `tests/test_cp_news_registration.py` | +414 −0 | L1-414 |
| modified | `tests/test_cpdr_two_pass.py` | +19 −6 | L825-830, removed after L831, L1492-1499, L1522, L1577-1580 |
| modified | `tests/test_cpos_history_pins.py` | +1 −0 | L418 |
| modified | `tests/test_cpos_launch.py` | +185 −39 | L71-83, L111-123, L126-128, L130-142, L147-159, L163, L168, L174-186, L191, L199-200, L204-207, L209, L212, L214, L222, L226-227, L230, L241-252, L604, L617-628, L690, L1837-1848, L2002, L2007-2014, L2145-2146, L2152, L2154-2165, L2167, L2762-2764, L2766, L4219, L4424-4455, L10018 |
| added | `tests/test_cpos_news_pack_isolation.py` | +734 −0 | L1-734 |
| modified | `tests/test_cpos_parallel.py` | +15 −7 | L827, L834-842, L844-845, L848-850 |
| modified | `tests/test_cpos_prepin_scale.py` | +1 −1 | L183 |
| modified | `tests/test_cpos_register_scope.py` | +2 −1 | L33, L232 |
| modified | `tests/test_cpos_signal_audit_hardening.py` | +1 −1 | L590 |
| modified | `tests/test_cpos_signal_resume_and_cp8.py` | +21 −0 | L71-91 |
| modified | `tests/test_credit_os_store.py` | +3 −0 | L466-468 |
| modified | `tests/test_credit_screening_pathway.py` | +7 −7 | L88, L139, L159, L161-162, L192, L453 |
| modified | `tests/test_custom_estimate.py` | +31 −25 | L221, L223, L225, L227, L234, L236, L238, L247, L249, L251, L253, L260, L262, L264, L266, L273, L275, L277, L286, L288, L290, L292, L475, L479, L600-606 |
| added | `tests/test_dpr38_cp8_signal_authority.py` | +169 −0 | L1-169 |
| added | `tests/test_dpr38_explicit_comparison_verifier.py` | +141 −0 | L1-141 |
| added | `tests/test_dpr39_module_web_recheck.py` | +50 −0 | L1-50 |
| added | `tests/test_dpr39_resume_disabled_lookup.py` | +59 −0 | L1-59 |
| added | `tests/test_dpr39_web_counter_durability.py` | +32 −0 | L1-32 |
| added | `tests/test_dpr43_approved_preview_binding.py` | +309 −0 | L1-309 |
| added | `tests/test_handoff_cpnews_web_budget.py` | +1627 −0 | L1-1627 |
| modified | `tests/test_handoff_transport.py` | +3 −3 | L120-122 |
| modified | `tests/test_inbox_scheduler.py` | +1 −0 | L1544 |
| modified | `tests/test_inbox_teams.py` | +27 −17 | L371, L378, L399, L401, L406-407, L437, L443, L446, L448-458, L466-470, L528, L768 |
| modified | `tests/test_instruction_trial.py` | +11 −0 | L163-173 |
| modified | `tests/test_method_scripts_rest.py` | +3 −0 | L245-247 |
| modified | `tests/test_pathway_tiers.py` | +65 −8 | L43-54, L56-67, L79-91, L124-135, L137-149, L157, L169, L183 |
| modified | `tests/test_react_coverage.py` | +2 −2 | L184, L221 |
| modified | `tests/test_react_runtime_identity.py` | +4 −2 | L69-70, L105-106 |
| modified | `tests/test_run_fault_resume.py` | +13 −8 | L83-88, L989, L999, L1001-1002, L1005, L1007-1008 |
| modified | `tests/test_run_start_custom.py` | +11 −3 | L23, L29, L41, L68-73, L161, L163 |
| added | `tests/test_run_start_news_pack.py` | +486 −0 | L1-486 |
| added | `tests/test_run_start_news_pack_wiring.py` | +960 −0 | L1-960 |
| modified | `tests/test_run_start_prior.py` | +4 −1 | L95, L99, L108, L118 |
| modified | `tests/test_run_start_reference_portfolio.py` | +5 −3 | L352, L354-355, L416-417 |
| modified | `tests/test_run_start_scheduler.py` | +58 −4 | L136, L253-298, L365-367, L811-813, L815-817, L821, L823 |
| modified | `tests/test_run_start_service.py` | +4 −0 | L162-165 |
| modified | `tests/test_run_start_submissions.py` | +29 −7 | L252-258, L348-350, L358, L368, L418-419, L421-422, L746-750, L950, L952-958 |
| added | `tests/test_s2_2c_resume_web_wiring.py` | +597 −0 | L1-597 |
| added | `tests/test_s2_3b_cpnews_runtime.py` | +918 −0 | L1-918 |
| added | `tests/test_s2_4b_cpnews_downstream_ex4.py` | +646 −0 | L1-646 |
| modified | `tests/test_sector_rv_refresh.py` | +3 −1 | L970-972 |
| modified | `tests/test_signal_ai_briefing.py` | +11 −2 | L362-371, L388 |
| modified | `tests/test_signal_migration_12_and_policy.py` | +5 −1 | L171-175 |
| modified | `tests/test_sweep_p09_receipt.py` | +2 −1 | L40-41 |
| modified | `tests/test_sweep_p13_refactor_shared.py` | +28 −2 | L4, L8-9, removed after L41, L63-87 |
| modified | `tests/test_web_lookup_tools.py` | +1 −1 | L111 |
| added | `tests/test_weblookup_s2_2a.py` | +604 −0 | L1-604 |

### tools

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tools/bandit-baseline.json` | +0 −2 | removed after L45, removed after L46 |
| modified | `tools/instruction_trial.py` | +7 −2 | L42, L121-125, L219 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/scripts/connected-proof.mjs` | +5 −4 | L358, L515-516, L2137, L2139 |
| added | `web/scripts/connected-static.mjs` | +30 −0 | L1-30 |
| added | `web/scripts/connected-static.test.mjs` | +35 −0 | L1-35 |
| modified | `web/scripts/open-from-disk.mjs` | +338 −29 | L6, L10-11, L17-19, L158-458, L502-532 |
| modified | `web/scripts/policy.test.mjs` | +5 −0 | L17-21 |
| modified | `web/src/pages/connected/ConnectedApp.limits.test.tsx` | +11 −6 | L380, L867, L880, L896, L958, L1062-1067 |
| modified | `web/src/pages/connected/ConnectedApp.sheet.test.tsx` | +1 −1 | L608 |
| modified | `web/src/pages/connected/ConnectedApp.test.tsx` | +6 −1 | L140, L220, L225-228 |
| modified | `web/src/pages/connected/ReportContent.tsx` | +17 −1 | L18, L39, L491, L502, L530-532, L534-538, L544, L563-564, L572, L647 |
| modified | `web/src/pages/connected/ReportLibrary.identity.test.tsx` | +9 −1 | L282-290 |
| modified | `web/src/pages/connected/ReportLibrary.overview.test.tsx` | +1 −0 | L299 |
| modified | `web/src/pages/connected/ReportLibrary.tabs.answerKey.test.tsx` | +1 −1 | L49 |
| modified | `web/src/pages/connected/ReportLibrary.tsx` | +7 −0 | L26, L49, L54, L76, L286, L369, L396 |
| modified | `web/src/pages/connected/ReportLibrary.wayfinding.test.tsx` | +3 −2 | L261, L266, L308 |
| modified | `web/src/pages/connected/StartRun.tsx` | +45 −5 | L110, L602-603, L631-636, L660-678, L782, L828, L881-886, L892, L987-990, L1058, L1254, L1388, L1695 |
| modified | `web/src/pages/connected/api.test.ts` | +2 −2 | L122, L126 |
| modified | `web/src/pages/connected/api.ts` | +165 −7 | L511-517, L644-758, L813-824, L835, L859, L880-891, L901, L919, L938, L951-962, L973, L993 |
| modified | `web/src/pages/connected/creditScreening.pathway.test.ts` | +1 −1 | L10 |
| modified | `web/src/pages/connected/drawnNames.test.ts` | +14 −1 | L4-9, L36-43 |
| modified | `web/src/pages/connected/drawnNames.ts` | +12 −0 | L33-44 |
| modified | `web/src/pages/connected/publishedReport.ts` | +117 −9 | L20-37, L55-64, L67, L69, L89, L92-94, L96, L98-99, L290-356, L395, L892-897, L912-914, L1002-1004 |
| added | `web/src/pages/connected/report/Calendar.cpnews.test.tsx` | +449 −0 | L1-449 |
| modified | `web/src/pages/connected/report/Calendar.tsx` | +49 −30 | L16, removed after L18, L21, L25-26, L46, removed after L59, L63-91, L94-96, L107-109, L115, L117-119, L121-124, removed after L137, L143, removed after L225 |
| modified | `web/src/pages/connected/report/Evidence.tsx` | +156 −113 | L12, L16, L23, L25, L69-77, L87-89, L92, L107, L113, L210, L233, L236-238, L254, L270, L289, L294, L298, L302, L304-313, L454-460, L794, L825-833, L835-843, L845-847, L849-935 |
| modified | `web/src/pages/connected/report/EvidenceSources.tsx` | +75 −3 | L11, L16-21, L492-495, L574-628, L638, L650, L652-654, L657, L687-688, L728 |
| added | `web/src/pages/connected/report/News.test.tsx` | +878 −0 | L1-878 |
| added | `web/src/pages/connected/report/News.tsx` | +575 −0 | L1-575 |
| modified | `web/src/pages/connected/report/PublishedTrace.tsx` | +26 −10 | L14, L24-25, L28, L180, L188, L191-195, L255-258, L280-290 |
| modified | `web/src/pages/connected/report/calendarRows.ts` | +12 −0 | L1-2, L57-66 |
| added | `web/src/pages/connected/report/newsModel.ts` | +408 −0 | L1-408 |
| added | `web/src/pages/connected/report/newsPackLinks.tsx` | +123 −0 | L1-123 |
| added | `web/src/pages/connected/report/overview/NewsStrip.tsx` | +90 −0 | L1-90 |
| modified | `web/src/pages/connected/report/overview/reason.tsx` | +1 −1 | L15 |
| modified | `web/src/pages/connected/report/stages.ts` | +1 −1 | L7 |
| modified | `web/src/pages/connected/richText.tsx` | +9 −4 | L9-14, L17, L19-20 |
| modified | `web/src/pages/connected/start/CustomRun.test.tsx` | +2 −2 | L237, L433 |
| modified | `web/src/pages/connected/start/DocumentsStep.tsx` | +2 −0 | L28, L651 |
| added | `web/src/pages/connected/start/NewsPackPanel.test.tsx` | +1044 −0 | L1-1044 |
| added | `web/src/pages/connected/start/NewsPackPanel.tsx` | +398 −0 | L1-398 |
| modified | `web/src/pages/connected/start/PurposeStep.creditScreening.test.tsx` | +1 −1 | L30 |
| modified | `web/src/pages/connected/start/ReviewSheet.hostSearch.test.tsx` | +18 −0 | L56-73 |
| modified | `web/src/pages/connected/start/ReviewSheet.tsx` | +2 −1 | L521-522 |
| modified | `web/src/pages/connected/start/StartRun.finalAudit.test.tsx` | +1 −1 | L534 |
| modified | `web/src/pages/connected/start/customSelection.cases.json` | +62 −18 | L182, L205, L223, L226-228, L231-232, L236-238, L241-243, L246-248, L251-253, L507-548 |
| modified | `web/src/pages/connected/start/customSelection.data.json` | +29 −6 | L84-94, L121, L165, L235-236, L248-259, L270, L303 |
| modified | `web/src/pages/connected/start/customSelection.test.ts` | +1 −1 | L332 |
| modified | `web/src/pages/connected/start/everythingSent.test.tsx` | +1 −0 | L33 |
| modified | `web/src/pages/connected/start/intake.ts` | +3 −0 | L22, L338-339 |
| modified | `web/src/pages/connected/start/intakeHooks.ts` | +12 −6 | L66-71, removed after L77, L79-80, L88, L103-105 |
| added | `web/src/pages/connected/start/newsPackModel.ts` | +323 −0 | L1-323 |
| modified | `web/src/pages/connected/start/plain.test.ts` | +20 −0 | L44-51, L56-67 |
| modified | `web/src/pages/connected/start/plain.ts` | +20 −8 | L186-199, L201, L210-214 |
| modified | `web/src/pages/connected/start/requests.golden.paths.test.tsx` | +2 −0 | L66, L601 |
| modified | `web/src/pages/connected/start/requests.golden.test.tsx` | +1 −0 | L54 |
| modified | `web/src/pages/connected/start/requests.golden/carried-from-earlier.golden` | +8 −0 | L30-37 |
| modified | `web/src/pages/connected/start/requests.golden/carried-with-left-out.golden` | +8 −0 | L30-37 |
| modified | `web/src/pages/connected/start/requests.golden/custom-portfolio-fit.golden` | +8 −0 | L25-32 |
| modified | `web/src/pages/connected/start/requests.golden/deep-advanced-live.golden` | +10 −2 | L32-39, L59, L68 |
| modified | `web/src/pages/connected/start/requests.golden/different-issuer.golden` | +8 −0 | L41-48 |
| modified | `web/src/pages/connected/start/requests.golden/earnings-update.golden` | +8 −0 | L32-39 |
| modified | `web/src/pages/connected/start/requests.golden/expired-at-reading.golden` | +8 −0 | L40-47 |
| modified | `web/src/pages/connected/start/requests.golden/expired-at-submit.golden` | +16 −0 | L25-32, L91-98 |
| modified | `web/src/pages/connected/start/requests.golden/expired-at-summary.golden` | +16 −0 | L25-32, L82-89 |
| modified | `web/src/pages/connected/start/requests.golden/id-refused-at-submit.golden` | +16 −0 | L25-32, L63-70 |
| modified | `web/src/pages/connected/start/requests.golden/id-refused-at-summary.golden` | +16 −0 | L25-32, L54-61 |
| modified | `web/src/pages/connected/start/requests.golden/leave-out-put-back.golden` | +9 −1 | L25-32, L69 |
| modified | `web/src/pages/connected/start/requests.golden/northbridge-synthetic.golden` | +8 −0 | L39-46 |
| modified | `web/src/pages/connected/start/requests.golden/prior-unreadable.golden` | +8 −0 | L29-36 |
| modified | `web/src/pages/connected/start/requests.golden/prior-with-error.golden` | +8 −0 | L29-36 |
| modified | `web/src/pages/connected/start/requests.golden/reading-refuses-file.golden` | +8 −0 | L32-39 |
| modified | `web/src/pages/connected/start/requests.golden/refusal-names-cutoff.golden` | +8 −0 | L25-32 |
| modified | `web/src/pages/connected/start/requests.golden/rejected-documents.golden` | +8 −0 | L43-50 |
| modified | `web/src/pages/connected/start/requests.golden/submit-retry.golden` | +8 −0 | L25-32 |
| modified | `web/src/pages/connected/start/requests.golden/typed-id-and-class.golden` | +8 −0 | L29-36 |
| modified | `web/src/pages/connected/start/requests.golden/upload-fails-midway.golden` | +8 −0 | L28-35 |
| modified | `web/src/pages/library/parts/DerivationTree.tsx` | +15 −4 | L4, L6, L10, L22, L25-27, L29-35, L39 |
| modified | `web/src/pages/library/parts/TraceCitations.ts` | +7 −0 | L2, L14-19 |
| modified | `web/src/pages/library/parts/TraceParts.tsx` | +22 −8 | L3, L6, L149, L174, L183, L189-191, L228, L242-244, L261, L265, L269, L293-295, L318, L360, L374, L385 |
