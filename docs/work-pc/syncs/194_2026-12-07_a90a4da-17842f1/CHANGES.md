# Changes for the work PC

From `a90a4da2b5a9` (the version the work PC last adapted) to `17842f17a901` (2026-12-07T09:09:04Z). 82 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `f72d73cc9` 2026-12-07 docs(work-pc): change pack for a90a4da2b
- `17842f17a` 2026-12-07 Signal S1.1c–S1.3 integration (#514–#532) (Merge pull request #568 from EricMG13/claude/int-sig-s1a)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +8 −0 | L7-14 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/superpowers/specs/2026-12-05-credit-intelligence-spec-plan.md` | +2 −0 | L494-495 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/signal_host.py` | +492 −23 | L38, L40-41, L45, L48-51, L55-56, L65-70, L74, L78-79, L84, L87, L95, L97, L124-358, L373-374, removed after L376, L379-391, L402-403, L407-578, L585-592, L595-599, L607, L612, L627-643, removed after L772, L774-785, L787 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/handoff_contract.py` | +123 −3 | L7-8, L11, L14-133 |
| modified | `src/deploy_workflow/handoff_delivery.py` | +24 −4 | L23, L46, L186-190, L832-835, L855-862, L983, L988-991 |
| modified | `src/deploy_workflow/inbox/runs.py` | +16 −5 | L18-19, L22, L91, L158, L171-172, L462, L464, L466, L469-474 |
| modified | `src/deploy_workflow/inbox/scheduler.py` | +23 −12 | L40, L548, L766, L1012-1014, L1016-1027, L1038-1039, L1043, L1065-1066 |
| modified | `src/deploy_workflow/intel/__init__.py` | +2 −2 | L5, L7 |
| added | `src/deploy_workflow/intel/email_parsers.py` | +542 −0 | L1-542 |
| added | `src/deploy_workflow/intel/leak_guard.py` | +184 −0 | L1-184 |
| modified | `src/deploy_workflow/markdown_delivery.py` | +5 −1 | L1419, L1427-1430 |
| modified | `src/deploy_workflow/model/handoff.py` | +164 −29 | L61-67, L111, L145, L372-374, L928-930, L938-942, L1138-1140, L1142-1146, L1151-1156, L1219-1220, L1224-1229, L1231-1236, L1452-1464, L1468, L1475, L1588, L1591, L2198, L2218, L2252, L2536, L2593-2595, L2598-2601, L2695, L2983-2991, L2996-3036, L3146-3176, L3219, L3230-3232, L3235-3236 |
| modified | `src/deploy_workflow/owners/cpos.py` | +1271 −136 | L21, L26, L57-59, L61-63, L68, L87, L114, L136-159, L182-184, L386-646, L656-662, L667, L689, L691-706, L710-712, L716-718, L1056-1059, L1062-1063, L1069-1169, L1173-1176, removed after L1190, L1192-1194, L1197-1198, L1216-1221, L1259-1263, L1272-1281, L1363-1366, L1541-1739, L1749, L1751-1752, L1781-1787, L1826-1828, L1907-1910, L1912-1921, L1960, L1977-1981, L2010-2024, L2310-2360, L2364, L2366-2374, L2378, L2380-2426, L2430, L2432-2433, L2435-2436, L2444, L2446, L2448-2469, L2471-2473, L2485-2486, L2488, L2491-2494, removed after L2495, L2497-2569, L2590, L2604-2606, L2623-2625, L2656, L2658, L2669-2670, L2808-2812, L2819-3052, L3059, L3069-3097, L3100-3113, removed after L3115, L3117-3154 |
| modified | `src/deploy_workflow/owners/cpos_history.py` | +363 −4 | L24-40, L99-420, L508-513, L519-521, L539, L547-548, L552-558, L575-579 |
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +126 −20 | L28, L72-76, L140, L161, L314, L552, L1780, L1836, L1838-1842, L1849, L1861, L1870-1883, L1885, L1887, L1941-1950, L1959-1962, L1996-2019, L2039, L2065, L2264-2266, L2341, L3719, L3731-3771, L3781, L3817, L3834-3835, L3868 |
| modified | `src/deploy_workflow/owners/cpos_launch_prompts.py` | +10 −9 | L422-431 |
| modified | `src/deploy_workflow/research/weblookup.py` | +65 −20 | L35, L117, L127-130, L167-168, L1188, L1196-1200, L1202-1204, L1366-1380, L1382, L1385-1386, L1395-1417, L1421-1427 |
| modified | `src/deploy_workflow/run_events.py` | +11 −9 | L20, L222-225, L233-235, L237-239 |
| modified | `src/deploy_workflow/run_start/submissions.py` | +327 −74 | L43-49, L1526, L1541-1544, L1657-1681, L1714, L1721, L1727-1736, L1798-1802, L2044-2131, L2133-2138, L2162-2171, L2175-2184, L2221-2233, L2239-2240, L2249-2250, L2253, L2268-2270, L2273-2282, L2306-2316, L2318-2325, L2332, L2428, L2449-2450, L2452-2457, L2530, L2535, L2537-2543, L2556, L2558, L2581-2585, L2597, L2831, L2836-2839, L2982-2983, L2992-2993, L2995, L2999-3001, L3004-3012, L3014-3026, L3065-3073, L3109-3114, L3117-3141, L3176-3180, L3184, L3203 |
| modified | `src/deploy_workflow/signal/ai_call.py` | +14 −2 | L191, L204-212, L294, L305-307 |
| modified | `src/deploy_workflow/signal/ai_digest.py` | +101 −7 | L25, L31-32, L101-102, L129-133, L136, L158-220, L261-270, L275, L282, L285-287, L291-292, L313, L321, L327, L346-352 |
| modified | `src/deploy_workflow/signal/ai_ledger.py` | +96 −9 | L46, L49, L58-59, L81, L95-171, L440-441, L468, L481-482, L487-493, L580, L582 |
| modified | `src/deploy_workflow/signal/ai_pass.py` | +132 −31 | L38, L41, L44, L46, L57, L102-127, L140-146, L155-157, L160-161, L166, L170-171, L173-184, L186-191, L207, L236-258, L265, L268-270, L275, L279-286, L289-291, L299-300, L335, L342, L346, L350, L354-362, L415-420, L425-426, L429-433 |
| modified | `src/deploy_workflow/signal/ai_tags.py` | +10 −0 | L68-77 |
| modified | `src/deploy_workflow/signal/ai_view.py` | +2 −0 | L74, L100 |
| modified | `src/deploy_workflow/signal/api_settings.py` | +86 −1 | L18-29, L50-57, L166-228, L356-357, L359 |
| modified | `src/deploy_workflow/signal/cli.py` | +70 −8 | L18, L25-26, L41, L44, L77-84, L98, L104-107, L168, L172-184, L186, L189, L192-194, L221-232, L243, L267-278, L289, L303-308, L341 |
| modified | `src/deploy_workflow/signal/digests.py` | +64 −24 | L84-87, L134-136, L191-197, L690-721, L728, L769, L780-781, L944, L1006-1018 |
| modified | `src/deploy_workflow/signal/digestview.py` | +62 −13 | L42, L53-54, L166, L200-201, L228-229, L259-263, L272-294, L296-301, L307-313, L329-330, L344-346, L518, L520-525, L534 |
| added | `src/deploy_workflow/signal/email_ingest.py` | +195 −0 | L1-195 |
| added | `src/deploy_workflow/signal/email_watch.py` | +641 −0 | L1-641 |
| modified | `src/deploy_workflow/signal/feeds.py` | +3 −0 | L51-53 |
| modified | `src/deploy_workflow/signal/feedview.py` | +20 −4 | L19, L23, L52-54, L247, L259-262, L266-267, L276-278, L309-313 |
| modified | `src/deploy_workflow/signal/ingest.py` | +4 −1 | L23, L158-159, L235 |
| modified | `src/deploy_workflow/signal/issuer_view.py` | +7 −5 | L24, L119-121, L124, L131, L133 |
| modified | `src/deploy_workflow/signal/issuers.py` | +29 −6 | L45, L51, L287, L292, L306-307, L311-321, L371, L441-442, L454-457, L491-495 |
| modified | `src/deploy_workflow/signal/logos.py` | +6 −2 | L45, L233-234, L312, L318-319 |
| modified | `src/deploy_workflow/signal/routing.py` | +2 −0 | L12, L46 |
| modified | `src/deploy_workflow/signal/service.py` | +14 −4 | L182-193, L206, L401 |
| modified | `src/deploy_workflow/signal/snapshot.py` | +38 −12 | L90, L156, L220-221, L434-441, L459-462, L468, L471, L483-484, L494-495, L558, L694, L698, L700, L704-715 |
| modified | `src/deploy_workflow/signal/store.py` | +375 −25 | L6, L15-16, L25, L33-35, L557-669, L683, L981, L983-989, L1173-1175, L1200-1202, L1208-1258, L1277-1289, L1293, L1298-1302, L1307-1455, L1467-1469, L1519, L1530, L1625-1628, L1631, L1637-1638, L1652, L1674-1675, L1687-1688, L1710-1713 |
| modified | `src/deploy_workflow/signal/texts.py` | +1 −0 | L35 |
| modified | `src/deploy_workflow/signal/topics.py` | +41 −13 | L17, L20, L72-74, L77, L79-80, L82-90, L130, L133-155 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_auth_signal_migration.py` | +22 −16 | L11, L357-359, L363, L467, L481, L533, L573, L599, L628, L651, L698-699, L744-745, L903, L1032, L1091, L1189, L1191, L1274 |
| modified | `tests/test_cash_bridge_fixes.py` | +2 −1 | L209, L221 |
| modified | `tests/test_cp8_comparison.py` | +14 −1 | L15, L39-51 |
| modified | `tests/test_cpdr_websearch.py` | +49 −1 | L11, L13, L20, L33-34, L37, L473-515 |
| added | `tests/test_cpos_completed_comparison.py` | +201 −0 | L1-201 |
| modified | `tests/test_cpos_launch.py` | +151 −4 | L9, L13, L2097-2102, L2105-2107, L2112-2115, L7567-7685, L9463-9470, L9472, L9474-9476, L9479, L9482-9485 |
| added | `tests/test_cpos_signal_audit_hardening.py` | +1312 −0 | L1-1312 |
| added | `tests/test_cpos_signal_authority_runtime.py` | +424 −0 | L1-424 |
| added | `tests/test_cpos_signal_history_and_comparison.py` | +445 −0 | L1-445 |
| added | `tests/test_cpos_signal_provenance_purge.py` | +330 −0 | L1-330 |
| added | `tests/test_cpos_signal_resume_and_cp8.py` | +211 −0 | L1-211 |
| added | `tests/test_cpos_signal_retained_provenance.py` | +154 −0 | L1-154 |
| modified | `tests/test_inbox_runs.py` | +11 −14 | L185, L192-194, L212, L365-366, L393, L426, L435, L437 |
| modified | `tests/test_inbox_scheduler.py` | +8 −6 | removed after L12, L15, L24, L420, L422-425, L439 |
| added | `tests/test_intel_email_parsers.py` | +679 −0 | L1-679 |
| added | `tests/test_intel_leak_guard.py` | +115 −0 | L1-115 |
| modified | `tests/test_signal_ai_cli.py` | +2 −1 | L27, L125 |
| modified | `tests/test_signal_ai_limits.py` | +8 −2 | L26, L53, L56, L156-160 |
| modified | `tests/test_signal_ai_names.py` | +12 −2 | L32, L60-61, L72-77, L80, L104-105 |
| modified | `tests/test_signal_ai_pass.py` | +1 −0 | L130 |
| added | `tests/test_signal_ai_pass_guards.py` | +270 −0 | L1-270 |
| modified | `tests/test_signal_ai_recover.py` | +1 −0 | L35 |
| added | `tests/test_signal_cross_module_fixes.py` | +256 −0 | L1-256 |
| added | `tests/test_signal_digest_guards.py` | +341 −0 | L1-341 |
| added | `tests/test_signal_email_claim_commit_order.py` | +106 −0 | L1-106 |
| added | `tests/test_signal_email_ingest.py` | +689 −0 | L1-689 |
| added | `tests/test_signal_email_watch.py` | +729 −0 | L1-729 |
| added | `tests/test_signal_host_projection.py` | +403 −0 | L1-403 |
| modified | `tests/test_signal_import.py` | +4 −2 | L41-42, L85-86 |
| modified | `tests/test_signal_kinds.py` | +11 −3 | L43, L46-54, L305 |
| modified | `tests/test_signal_links_news.py` | +4 −3 | L100, L103-105 |
| added | `tests/test_signal_migration_12_and_policy.py` | +255 −0 | L1-255 |
| modified | `tests/test_signal_store.py` | +4 −4 | L158, L347-348, L405 |
| modified | `tests/test_signal_topics.py` | +69 −1 | L15, L23, L26, L29, L93-157 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/signal/StoryCard.tsx` | +1 −1 | L70 |
| modified | `web/src/pages/signal/live/issuers.test.tsx` | +7 −5 | L489-495 |
| modified | `web/src/pages/signal/parts/KindDot.tsx` | +2 −2 | L14, L27 |
| modified | `web/src/pages/signal/slice.test.ts` | +33 −2 | L291, L294, L452-482 |
| modified | `web/src/pages/signal/slice.ts` | +17 −5 | L59, L102-103, L434-438, L601-602, L641, L644-646, L657-659 |
