# Changes for the work PC

From `3aa43b3fa79c` (the version the work PC last adapted) to `da51b505433c` (2026-12-03T10:27:11Z). 794 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `930f56724` 2026-12-02 docs(work-pc): change pack for 3aa43b3fa
- `da51b5054` 2026-12-03 Design grill redo: Library, Coverage, module pages, kit, themes (Merge pull request #336 from EricMG13/design/base)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.gitignore` | +1 −1 | L30 |
| modified | `.importlinter` | +1 −1 | L37 |
| modified | `AGENTS.md` | +8 −7 | L40-42, L74-77, L81 |
| modified | `DESIGN.md` | +165 −22 | L19-21, L29-35, L42-47, L157-222, L227-228, L273, L278-280, L283-286, L289-299, L301-308, L315, L321-324, L336-360, L398-401, L422-424, L432-448 |
| modified | `METHODOLOGY-REVIEW.md` | +38 −0 | L3-40 |
| modified | `VERIFICATION.md` | +967 −973 | L7-973 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/design/design-system.md` | +155 −2 | L39-40, L545-697 |
| modified | `docs/design/layout/README.md` | +1 −1 | L42 |
| modified | `docs/design/layout/library.md` | +2 −2 | L12, L25 |
| modified | `docs/design/preview/check-render.cjs` | +62 −14 | L6, L13-19, removed after L21, L23-26, L44, L47-50, L52, L87-93, L165-171, L202-205, L239-244, L277-287, L302, L305, L308, L315, L327-331 |
| added | `docs/design/preview/check-render.test.cjs` | +201 −0 | L1-201 |
| added | `docs/design/preview/coverage-bento-browser.answerKey.mjs` | +673 −0 | L1-673 |
| added | `docs/design/preview/coverage-fixture.cjs` | +495 −0 | L1-495 |
| added | `docs/design/preview/coverage-grid-browser.answerKey.mjs` | +767 −0 | L1-767 |
| added | `docs/design/preview/coverage-northbridge-browser.answerKey.mjs` | +1220 −0 | L1-1220 |
| modified | `docs/design/preview/drive-synthetic-run.cjs` | +3 −3 | L1, L5, L8 |
| added | `docs/design/preview/library-300.fixture.cjs` | +66 −0 | L1-66 |
| added | `docs/design/preview/library-probe.cjs` | +230 −0 | L1-230 |
| added | `docs/design/preview/railOverlay.test.cjs` | +170 −0 | L1-170 |
| added | `docs/design/preview/rowHeight.test.cjs` | +116 −0 | L1-116 |
| added | `docs/design/preview/s1-acceptance.cjs` | +1058 −0 | L1-1058 |
| modified | `docs/design/preview/screenshot.cjs` | +21 −4 | L2-4, L8, L10-21, L24-26, L36-37 |
| added | `docs/design/preview/test-browser.cjs` | +41 −0 | L1-41 |
| added | `docs/superpowers/design-grill/01-ruling-design-grill.md` | +1409 −0 | L1-1409 |
| added | `docs/superpowers/design-grill/02-spec-amendments.md` | +1589 −0 | L1-1589 |
| added | `docs/superpowers/design-grill/03-plan.md` | +863 −0 | L1-863 |
| added | `docs/superpowers/design-grill/declared-inputs-21st.md` | +55 −0 | L1-55 |
| modified | `docs/superpowers/specs/2026-11-30-redo-redesign.md` | +1050 −107 | L3-6, L19-22, L25-27, L105-110, L122-129, L131-135, L137-143, L147-162, L166, L168-174, L176, L188-200, L206-210, L217-879, L882-887, L892-893, L904-905, L909-912, L916-917, L935-941, L947, L964-969, L974-979, L989-1024, L1050-1051, L1053-1059, L1064-1081, L1084-1093, L1095-1096, L1100-1101, L1104-1119, L1122-1123, L1129-1130, L1132-1133, L1141-1210, L1214-1253, L1262-1264, L1290-1291, L1307-1353, L1365-1372, L1377-1378 |
| modified | `docs/sweeps/refactoring/CONTRACT.md` | +32 −42 | L1, L3-7, L11-13, L19-23, L27-29, L33-34, L36, L38-44, L48, L55-56, L60-61 |
| modified | `docs/sweeps/refactoring/goal.txt` | +5 −5 | L1-5 |
| added | `docs/sweeps/refactoring/runs/2026-12-03/register.md` | +36 −0 | L1-36 |
| modified | `docs/templates/README.md` | +1 −2 | L207 |

### proof

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `proof/handoffs/CP-1.md` | +20 −5 | L60, L67-71, L185-187, L203-205, L217-224 |
| modified | `proof/handoffs/CP-5.md` | +15 −0 | L85-99 |
| modified | `proof/test_launcher.py` | +6 −4 | L481-482, L484, L486-488 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +22 −3 | L58-64, L144-149, L160-162, L176, L384, L582-585 |
| modified | `react_frontend/coverage.py` | +3 −0 | L638-640 |
| modified | `react_frontend/coverage_market.py` | +348 −54 | L13, L17, L19-29, L37-39, L41, L56-59, L64-74, L76-77, L82-84, L132-146, L148-150, L186-210, L214-248, L250-254, L256-261, L265-269, L276-282, removed after L283, L286, L294, L299-302, L305, L309-482, removed after L536, L538-554, L558-569 |
| modified | `react_frontend/coverage_typed.py` | +2 −0 | L16, L35 |
| modified | `react_frontend/library_cards.py` | +336 −2 | L6, L8-12, L14, L18-23, L314-636 |
| modified | `react_frontend/market.py` | +1710 −230 | L5, L9, L11, L13-15, L22-23, L25, removed after L26, L29-47, L55, removed after L65, L76-84, L87-100, removed after L157, removed after L170, L239-265, L286, L288-290, L293-305, L307-1920 |
| modified | `react_frontend/screens.py` | +256 −21 | L83-96, L98-102, L104-110, L152-153, L186-191, L194-200, L247-251, L289-293, L299, L343-352, L360-362, L402-404, L410-414, L449, L455, L483, L485-495, removed after L503, L505, L507, L529-655, L729-734, L749, L755, L757, L767-780, L992-1004, L1006-1008, L1030 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_vii/inputs/portfolio.py` | +27 −14 | L16, L40, L43-49, L53-54, L686-691, L695, L713, L718-725 |
| modified | `src/deploy_vii/inputs/portfolio_export.py` | +62 −3 | L28-29, L45-47, L543-578, L580-584, L587-592, L896, L957-965 |
| modified | `src/deploy_vii/inputs/rv_quotes.py` | +74 −24 | L16-17, L24, L29-38, L41, L106-112, L124-126, L177-195, L203-209, L212-222, L226-238 |
| modified | `src/deploy_vii/preparation.py` | +448 −64 | L3, L8, L13, L16, L19, L42-89, L413-553, L555-601, L608-609, L632-747, L749-752, L755, L758-759, L761-763, L765, L768-773, L777-786, L807-808, L813-816, L818, L823, L829, L834, L842-848, L859, L863-865, L868, L873, L876, L880-882, L885, L892-894, L901-904, L906-907, L909-913, L919-934, L952, L956, L968, L985 |
| modified | `src/deploy_workflow/accounts/screens.py` | +77 −6 | L21, L154-157, L165-166, L279-286, L290-308, L412, L420-421, L424, L439, L459-462, L464, L469-475, L492, L494, L501, L522-523, L548-559, L624-632 |
| added | `src/deploy_workflow/bics_sectors.py` | +126 −0 | L1-126 |
| modified | `src/deploy_workflow/credit_snapshot.py` | +6 −1 | L2717-2722 |
| modified | `src/deploy_workflow/market_file.py` | +30 −212 | L1, removed after L4, removed after L6, removed after L9, removed after L10, removed after L18, L28-35, L37, L41, L58-74, L95-96, removed after L109, removed after L120, removed after L122 |
| modified | `src/deploy_workflow/method_scripts.py` | +24 −6 | L1018-1019, L1046-1053, L1056-1057, L1061-1062, L1107-1109, L1112-1114, L1153-1154, L1157, L1161 |
| modified | `src/deploy_workflow/method_scripts_completeness.py` | +12 −4 | L392-397, L399, L403, L406-409 |
| modified | `src/deploy_workflow/method_scripts_cp1b.py` | +52 −11 | L35, L60, L92-104, L110-112, L413-431, L444, L447-450, L481-485, L487-490, L501 |
| modified | `src/deploy_workflow/model/handoff.py` | +17 −9 | L52-59, L634, L642, L645, L653, L672, L677, L691-692, L707 |
| added | `src/deploy_workflow/openfigi_check.py` | +490 −0 | L1-490 |
| modified | `src/deploy_workflow/owners/cpos.py` | +85 −3 | L73-74, L81, L287, L290, L293-295, L308, L310-312, L344-345, L410-478, L784, L809 |
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +14 −3 | L85, L218-219, L2236, L2245-2247, L2253-2259 |
| modified | `src/deploy_workflow/owners/cpos_launch_prompts.py` | +2 −1 | L456-457 |
| modified | `src/deploy_workflow/owners/cpos_launch_review.py` | +10 −0 | L40-44, L56-60 |
| modified | `src/deploy_workflow/owners/cpos_launch_tables.py` | +344 −9 | L11, L99-114, L124, L193-199, L234-239, L277-307, L363, L373, L1403-1551, L2921-2928, L2937-2941, L2948, L2950, L2952-2953, L2978-3091 |
| modified | `src/deploy_workflow/portfolio_workbook.py` | +65 −32 | L19, L31-36, L38, L110-139, L144-149, L151-152, L154-155, L161-162, L177, L181-183, L185-197 |
| modified | `src/deploy_workflow/reference_portfolios.py` | +6 −2 | L496-498, L1213-1215 |
| modified | `src/deploy_workflow/run_events.py` | +1 −1 | L83 |
| modified | `src/deploy_workflow/run_start/submissions.py` | +19 −7 | L1643, L1995, L2021-2022, L2091, L2124, L2228, L2249-2253, L2388, L2638-2639, L2786, L2797-2798, L2814 |
| added | `src/deploy_workflow/rv_book.py` | +562 −0 | L1-562 |
| added | `src/deploy_workflow/rv_matching.py` | +295 −0 | L1-295 |
| modified | `src/deploy_workflow/sector_rv_refresh.py` | +13 −3 | L424-428, L431, L440, L729-734 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/cash_bridge_helper.py` | +120 −0 | L1-120 |
| deleted | `tests/fixtures/coverage/m3-synthetic-market.csv` | +0 −10 | — |
| modified | `tests/fixtures/coverage/membership.cases.json` | +1542 −1 | L2, L1386-2926 |
| added | `tests/fixtures/period-kinds/cases.json` | +17 −0 | L1-17 |
| added | `tests/rv_book_workbook.py` | +255 −0 | L1-255 |
| added | `tests/test_bics_sectors.py` | +130 −0 | L1-130 |
| added | `tests/test_bics_sectors_answer_key.py` | +110 −0 | L1-110 |
| added | `tests/test_capital_structure_basis.py` | +95 −0 | L1-95 |
| added | `tests/test_capital_structure_contract.py` | +285 −0 | L1-285 |
| added | `tests/test_capital_structure_review.py` | +123 −0 | L1-123 |
| added | `tests/test_capital_structure_worked.py` | +46 −0 | L1-46 |
| added | `tests/test_cash_bridge_fixes.py` | +279 −0 | L1-279 |
| added | `tests/test_cash_bridge_flags.py` | +259 −0 | L1-259 |
| modified | `tests/test_coverage_market.py` | +172 −100 | L1-6, L11, L13, L18, L20, L22, removed after L23, L25-26, L29, removed after L30, L32, L46-54, L57-59, L62-64, L67-87, L92-100, L103-106, L109-112, L115, L119-123, L126-130, L133-136, L140, L150-157, L160-169, L171-194, L196, L203-205, L209-211, removed after L307, L314, L318-322, L327-340, L342-343, L349-351, L369-382 |
| modified | `tests/test_coverage_service.py` | +15 −5 | L14, L19-20, L24-25, L28-32, L34, L94-96, L101 |
| modified | `tests/test_coverage_typed.py` | +12 −2 | L67-77, L81 |
| added | `tests/test_cpos_cash_bridge_decode.py` | +48 −0 | L1-48 |
| added | `tests/test_cpos_cash_bridge_record.py` | +304 −0 | L1-304 |
| modified | `tests/test_cpos_launch.py` | +134 −2 | L1887-1890, L1903-1904, L2224-2341, L8962-8971 |
| modified | `tests/test_cpos_launch_tables.py` | +11 −0 | L686-696 |
| modified | `tests/test_credit_screening_pathway.py` | +4 −1 | L159-162 |
| added | `tests/test_issuer_index_ratings_answer_key.py` | +211 −0 | L1-211 |
| added | `tests/test_library_calendar_payload_answer_key.py` | +501 −0 | L1-501 |
| added | `tests/test_library_rv_streaks.py` | +78 −0 | L1-78 |
| added | `tests/test_library_rv_wiring_answer_key.py` | +422 −0 | L1-422 |
| added | `tests/test_library_sectors_answer_key.py` | +323 −0 | L1-323 |
| added | `tests/test_library_secured_leverage_answer_key.py` | +279 −0 | L1-279 |
| added | `tests/test_library_secured_leverage_source_answer_key.py` | +71 −0 | L1-71 |
| added | `tests/test_market_admin_http_answer_key.py` | +415 −0 | L1-415 |
| added | `tests/test_market_clear_binding_http_answer_key.py` | +308 −0 | L1-308 |
| modified | `tests/test_market_desk.py` | +100 −21 | L9, removed after L13, L17-21, L23-24, L29-30, L36-39, L42-43, L51, L53, L57, L61, L68, L71-72, L79-80, L102-103, L128-200 |
| modified | `tests/test_market_file.py` | +71 −170 | L1-13, L16-17, L21-24, L26-27, removed after L28, L30-38, L40-42, L44-45, L49, L52, L55, L57-58, L61-72, L74-92 |
| modified | `tests/test_market_store_corrupt.py` | +81 −49 | L3-9, removed after L24, L26-27, L30, L32-33, L35, L38-50, L53-59, L61-67, L78, removed after L81, L85-92, L95, L98-100, L102, L121-123, L140, L172, L174-176, L182-183, L185-188, L191, L196, L198, L201-207, L212, L216-217 |
| modified | `tests/test_method_scripts_rest.py` | +1 −1 | L798 |
| modified | `tests/test_ocr_benchmark.py` | +42 −2 | L580, L585, L596-635 |
| added | `tests/test_openfigi_answer_key.py` | +296 −0 | L1-296 |
| added | `tests/test_openfigi_check.py` | +794 −0 | L1-794 |
| added | `tests/test_period_columns_cp1b_cp2g.py` | +161 −0 | L1-161 |
| added | `tests/test_period_columns_wiring.py` | +98 −0 | L1-98 |
| added | `tests/test_preparation_caps.py` | +429 −0 | L1-429 |
| added | `tests/test_preparation_memory.py` | +208 −0 | L1-208 |
| added | `tests/test_preparation_round4.py` | +119 −0 | L1-119 |
| added | `tests/test_preparation_round5.py` | +140 −0 | L1-140 |
| added | `tests/test_preparation_round6.py` | +116 −0 | L1-116 |
| modified | `tests/test_r17b_news_join.py` | +8 −3 | L306-307, L315-320 |
| modified | `tests/test_react_library_cards.py` | +61 −0 | L341-401 |
| modified | `tests/test_react_performance.py` | +6 −1 | L267-268, L270-271, L280-281 |
| modified | `tests/test_reference_portfolios.py` | +3 −1 | L1721-1722, L1724 |
| added | `tests/test_rv_book.py` | +716 −0 | L1-716 |
| added | `tests/test_rv_book_answer_key.py` | +306 −0 | L1-306 |
| added | `tests/test_rv_book_path.py` | +62 −0 | L1-62 |
| added | `tests/test_rv_book_workbook.py` | +131 −0 | L1-131 |
| added | `tests/test_rv_desk.py` | +1763 −0 | L1-1763 |
| added | `tests/test_rv_desk_admin.py` | +1997 −0 | L1-1997 |
| added | `tests/test_rv_desk_admin_answer_key.py` | +448 −0 | L1-448 |
| added | `tests/test_rv_desk_answer_key.py` | +579 −0 | L1-579 |
| added | `tests/test_rv_desk_clear_answer_key.py` | +348 −0 | L1-348 |
| added | `tests/test_rv_figi_borrower_answer_key.py` | +240 −0 | L1-240 |
| added | `tests/test_rv_matching.py` | +196 −0 | L1-196 |
| added | `tests/test_rv_matching_answer_key.py` | +102 −0 | L1-102 |
| added | `tests/test_rv_matching_figi.py` | +292 −0 | L1-292 |
| added | `tests/test_rv_matching_figi_answer_key.py` | +166 −0 | L1-166 |
| added | `tests/test_rv_number_bounds.py` | +139 −0 | L1-139 |
| modified | `tests/test_rv_quotes.py` | +141 −0 | L51-191 |
| added | `tests/test_rv_reply.py` | +150 −0 | L1-150 |
| added | `tests/test_rv_reply_answer_key.py` | +737 −0 | L1-737 |
| added | `tests/test_rv_reply_feed_answer_key.py` | +274 −0 | L1-274 |
| added | `tests/test_screens_bare_name_endpoint.py` | +48 −0 | L1-48 |
| added | `tests/test_screens_cover_endpoint.py` | +55 −0 | L1-55 |
| added | `tests/test_screens_cutover_answer_key.py` | +501 −0 | L1-501 |
| modified | `tests/test_screens_membership.py` | +7 −1 | L860, L862-867 |
| added | `tests/test_screens_rv_cutover.py` | +1229 −0 | L1-1229 |
| added | `tests/test_screens_sector_levels.py` | +277 −0 | L1-277 |
| added | `tests/test_screens_sector_levels_answer_key.py` | +448 −0 | L1-448 |
| modified | `tests/test_sector_rv_refresh.py` | +16 −0 | L1298-1313 |
| modified | `tests/test_update_library.py` | +10 −17 | removed after L1208, removed after L1210, L1213-1215, L1217-1223 |
| added | `tests/test_workbook_refusals.py` | +238 −0 | L1-238 |
| added | `tests/test_workbook_refusals_round2.py` | +180 −0 | L1-180 |

### tools

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tools/bandit-baseline.json` | +1 −2 | L21, removed after L30 |
| modified | `tools/instruction_trial.py` | +1 −1 | L297 |
| modified | `tools/ocr_benchmark_compare.py` | +20 −1 | L16, L964-977, L984, L989, L1004-1006 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/.fallowrc.json` | +1 −1 | L16 |
| modified | `web/.prettierignore` | +1 −1 | L2 |
| modified | `web/connected.html` | +1 −0 | L13 |
| modified | `web/index.html` | +1 −0 | L14 |
| modified | `web/package.json` | +1 −1 | L55 |
| added | `web/public/assets/theme-init.js` | +18 −0 | L1-18 |
| modified | `web/scripts/classes.mjs` | +4 −0 | L7-10 |
| modified | `web/scripts/classes.test.mjs` | +31 −1 | L3, L12, L158-186 |
| modified | `web/scripts/connected-proof-coverage.test.mjs` | +11 −5 | L100, L130-131, L158-162, L165-167 |
| modified | `web/scripts/connected-proof.mjs` | +75 −63 | L189-194, L1024-1027, L1029-1033, L1035-1043, removed after L1218, L1242-1247, L1302, L1309-1311, L1524-1525, L1530, L1534, L1538, L1552, L1818-1819, L1825, L1828, L1835, L1885-1886, L1890, L2036-2049, L2225-2227, L2230-2235, L2243-2244, L2246, removed after L2267, L2274 |
| modified | `web/scripts/kit-chrome.mjs` | +4 −0 | L243-246 |
| modified | `web/scripts/no-browser.test.mjs` | +25 −0 | L110-134 |
| modified | `web/scripts/open-from-disk.mjs` | +1 −5 | L10, removed after L105 |
| modified | `web/src/clean-sheet/AdminConsole.tsx` | +3 −2 | L40, L42-43 |
| modified | `web/src/clean-sheet/CleanShell.test.tsx` | +66 −10 | L11-12, L41-50, L56, L62-63, L166-190, L343, L352, L432, L555-557, L578-597 |
| modified | `web/src/clean-sheet/CleanShell.tsx` | +13 −26 | L12, L15-21, removed after L25, L69, L138-139, L141, removed after L144, L161 |
| modified | `web/src/clean-sheet/CommandPalette.tsx` | +36 −8 | L15-36, L230, L263, L265, L272-282 |
| added | `web/src/components/application/table/data-table.answerKey.test.tsx` | +89 −0 | L1-89 |
| added | `web/src/components/application/table/data-table.help.answerKey.test.tsx` | +99 −0 | L1-99 |
| added | `web/src/components/application/table/data-table.helpFocus.test.tsx` | +43 −0 | L1-43 |
| added | `web/src/components/application/table/data-table.pinned.test.tsx` | +55 −0 | L1-55 |
| added | `web/src/components/application/table/data-table.pinnedFocus.answerKey.test.tsx` | +118 −0 | L1-118 |
| added | `web/src/components/application/table/data-table.pinnedFocus.test.tsx` | +183 −0 | L1-183 |
| added | `web/src/components/application/table/data-table.rowHeight.test.tsx` | +34 −0 | L1-34 |
| added | `web/src/components/application/table/data-table.rowaria.test.tsx` | +66 −0 | L1-66 |
| added | `web/src/components/application/table/data-table.rowindex.answerKey.test.tsx` | +47 −0 | L1-47 |
| added | `web/src/components/application/table/data-table.tsx` | +354 −0 | L1-354 |
| modified | `web/src/components/application/table/table.tsx` | +47 −21 | L2, L15, L21, L29, L36, L57, L65-67, removed after L69, L75-76, L79, L99-103, L106-107, L111-128, L132, L140-144, L179, removed after L191, L198, L201, removed after L224, L231 |
| modified | `web/src/components/base/badges/badges.tsx` | +1 −1 | L32 |
| added | `web/src/components/base/button-group/button-group.test.tsx` | +31 −0 | L1-31 |
| modified | `web/src/components/base/button-group/button-group.tsx` | +2 −2 | L22, L115 |
| modified | `web/src/components/base/buttons/button.test.tsx` | +28 −6 | L109-110, L141-142, L148, L152, L168, L172, L176, L200-218 |
| modified | `web/src/components/base/buttons/button.tsx` | +5 −3 | L45, L54-56, L97 |
| modified | `web/src/components/base/select/popover.tsx` | +1 −1 | L17 |
| added | `web/src/components/base/select/select-menu.answerKey.test.tsx` | +31 −0 | L1-31 |
| added | `web/src/components/base/select/select-menu.tsx` | +46 −0 | L1-46 |
| modified | `web/src/components/base/select/select.tsx` | +1 −1 | L65 |
| modified | `web/src/components/base/tooltip/tooltip.tsx` | +1 −1 | L123 |
| modified | `web/src/components/card/cards.test.tsx` | +2 −1 | L168-169 |
| added | `web/src/components/chart/ChartFrame.note.test.tsx` | +23 −0 | L1-23 |
| added | `web/src/components/chart/ChartFrame.print.test.tsx` | +18 −0 | L1-18 |
| modified | `web/src/components/chart/ChartFrame.tsx` | +19 −2 | L3, L12, L82-96, L102-103 |
| modified | `web/src/components/chart/ScatterPlot.test.tsx` | +27 −0 | L89-115 |
| modified | `web/src/components/chart/ScatterPlot.tsx` | +10 −1 | L165-174 |
| modified | `web/src/components/chart/periodOrder.charts.test.tsx` | +23 −6 | L34-42, L75-76, L96-99, L113-118, L139-140 |
| added | `web/src/components/gap/StaleMark.answerKey.test.tsx` | +68 −0 | L1-68 |
| added | `web/src/components/gap/StaleMark.test.tsx` | +42 −0 | L1-42 |
| added | `web/src/components/gap/StaleMark.tsx` | +14 −0 | L1-14 |
| added | `web/src/components/kit/Bento.answerKey.test.tsx` | +45 −0 | L1-45 |
| added | `web/src/components/kit/Bento.tsx` | +103 −0 | L1-103 |
| added | `web/src/components/kit/ConfidenceGauge.test.tsx` | +40 −0 | L1-40 |
| added | `web/src/components/kit/ConfidenceGauge.tsx` | +99 −0 | L1-99 |
| added | `web/src/components/kit/DeltaBadge.answerKey.test.tsx` | +71 −0 | L1-71 |
| added | `web/src/components/kit/DeltaBadge.tsx` | +45 −0 | L1-45 |
| added | `web/src/components/kit/MetricTile.answerKey.test.tsx` | +96 −0 | L1-96 |
| added | `web/src/components/kit/MetricTile.link.test.tsx` | +21 −0 | L1-21 |
| added | `web/src/components/kit/MetricTile.temperature.test.tsx` | +36 −0 | L1-36 |
| added | `web/src/components/kit/MetricTile.tsx` | +96 −0 | L1-96 |
| added | `web/src/components/kit/PeriodChips.tsx` | +26 −0 | L1-26 |
| added | `web/src/components/kit/ProseTimeline.answerKey.test.tsx` | +32 −0 | L1-32 |
| added | `web/src/components/kit/ProseTimeline.tsx` | +31 −0 | L1-31 |
| modified | `web/src/components/kit/Segmented.tsx` | +3 −13 | L5-6, L19, removed after L33, removed after L49, removed after L59 |
| added | `web/src/components/kit/StatusChip.tsx` | +99 −0 | L1-99 |
| added | `web/src/components/kit/ToggleChips.tsx` | +72 −0 | L1-72 |
| added | `web/src/components/kit/chips.answerKey.test.tsx` | +106 −0 | L1-106 |
| added | `web/src/components/metric/deltaBadgeProps.test.ts` | +12 −0 | L1-12 |
| added | `web/src/components/metric/deltaBadgeProps.ts` | +22 −0 | L1-22 |
| modified | `web/src/components/pipeline/Pipeline.tsx` | +1 −1 | L47 |
| added | `web/src/components/pipeline/pipeline.o25.answerKey.test.tsx` | +26 −0 | L1-26 |
| modified | `web/src/components/timeline/Timeline.tsx` | +1 −1 | L47 |
| modified | `web/src/pages/Kit7d.test.tsx` | +2 −2 | L39-40 |
| modified | `web/src/pages/connected/AccountSettings.test.tsx` | +22 −2 | L26-32, L34-45, L217-218, L236 |
| added | `web/src/pages/connected/ConnectedApp.leaveReportTitle.test.tsx` | +55 −0 | L1-55 |
| added | `web/src/pages/connected/ConnectedApp.leaving.test.tsx` | +490 −0 | L1-490 |
| added | `web/src/pages/connected/ConnectedApp.limits.test.tsx` | +1091 −0 | L1-1091 |
| added | `web/src/pages/connected/ConnectedApp.options.test.tsx` | +1399 −0 | L1-1399 |
| added | `web/src/pages/connected/ConnectedApp.reportLoadingTitle.test.tsx` | +38 −0 | L1-38 |
| added | `web/src/pages/connected/ConnectedApp.reportTitle.test.tsx` | +40 −0 | L1-40 |
| added | `web/src/pages/connected/ConnectedApp.sheet.test.tsx` | +796 −0 | L1-796 |
| modified | `web/src/pages/connected/ConnectedApp.signal.test.tsx` | +1 −0 | L44 |
| added | `web/src/pages/connected/ConnectedApp.support.tsx` | +210 −0 | L1-210 |
| modified | `web/src/pages/connected/ConnectedApp.test.tsx` | +21 −3899 | L1-2, removed after L3, L5-23, removed after L1165 |
| modified | `web/src/pages/connected/ConnectedApp.tsx` | +4 −2 | L1, L339-341 |
| added | `web/src/pages/connected/Coverage.bento.answerKey.test.tsx` | +793 −0 | L1-793 |
| modified | `web/src/pages/connected/Coverage.critique.test.tsx` | +268 −104 | L3, L10-11, L33-94, L142-143, L146-152, L157-159, L162-166, L235, L249-253, L255-272, L274-275, L278-293, L295-307, L311-319, L333-335, L359-360, L380-381, L422-425, L446-447, L459-461, L465-467, L471-473, L500-502, L540, L571, L578-579, L584-586, L596-599, L637, L639-641, L643-651, L653-654, L667-668, L670-673, L682-684, L692, L736, L750-751, L765, L799, L828, L837-838, L845-846, L862, L870-872, L941-942, L961-962, L985-987, L997-998, L1003, L1013-1014, L1018, L1026-1039, L1069-1072, L1076-1091 |
| modified | `web/src/pages/connected/Coverage.page.test.tsx` | +122 −35 | L2, L97-100, L166-172, L221-231, L252-255, L264-265, L282-311, L319-320, L381-385, L389, L391-402, L405-407, L410-412, L414-421, L423, L456-458, L500-501, L513-520, L526-535, L540, L542-545 |
| modified | `web/src/pages/connected/Coverage.panel.test.tsx` | +226 −150 | L99-106, L120, L124-152, L242-243, L319-320, L330-331, L348-350, L364-365, L385-393, L398, L440-444, L470-471, L514-515, L522-527, removed after L528, L548-551, L573-580, L588-592, L610-611, L615-616, L618-619, L628-631, L711-713, L715, L717-720, L728-733, L735, L742-746, L755-757, L766-770, L780-785, L791, removed after L796, L813-815, L817, L819-823, L827-828, L830, L834-847, removed after L848, L850, L852-853, L867-869, L877, L882-885, L888-889, removed after L894, L898, L904, removed after L909, L915-917, removed after L920, L927-929, L932-935, L937, L959-961, L963-966, L973-975, L978-980, L983-990, L998-1001, L1027-1028, L1048-1054, L1073-1076 |
| added | `web/src/pages/connected/Coverage.shell.test.tsx` | +189 −0 | L1-189 |
| modified | `web/src/pages/connected/Coverage.tsx` | +268 −237 | L1, L5, L7-8, L15, L17-36, removed after L54, removed after L64, removed after L82, L84-85, L87-88, L90-93, removed after L112, L117, L123-124, L130-131, removed after L163, removed after L183, L190, L198-204, L227-298, L300-319, L321-346, L348-351, L353, L356-363, L365-377, removed after L379, L381-382, L384-391, L413-417, L419-424, L426-462, L469, L474-492 |
| modified | `web/src/pages/connected/HeadlineFigures.signal.test.tsx` | +33 −42 | L1, L55-63, L65-66, L87-98, L122-127, L187, L189-190, removed after L192 |
| modified | `web/src/pages/connected/HeadlineFigures.trace.test.tsx` | +66 −135 | removed after L10, L12-13, removed after L19, L23, removed after L59, L70-80, L82-92, L94-96, L99-100, L124-125, L161-164, L178-187, L191-210 |
| modified | `web/src/pages/connected/LibraryIndex.colour.test.tsx` | +21 −99 | L3, L50-51, L61-62, L65, L68-69, L71-75, L78, L83, L87, L94-96, L102-103 |
| modified | `web/src/pages/connected/LibraryIndex.metricTrace.test.tsx` | +65 −45 | L21, L61, L70-71, L78, L98-102, L106-108, L123-124, L127, removed after L128, L132-134, L139, L143-145, L147-156, L172, L178-180, L189, L244-270 |
| modified | `web/src/pages/connected/LibraryIndex.specialistCache.test.tsx` | +49 −125 | L1-3, L5-6, L8-9, L17, L19-28, L36-49, L51-67 |
| deleted | `web/src/pages/connected/LibraryIndex.specialistFailure.test.tsx` | +0 −114 | — |
| modified | `web/src/pages/connected/LibraryIndex.tsx` | +118 −450 | L1-2, L6, L8, L10-14, L16-22, L39, L50, L76-91, L104-116, L118, L120, L131, L133-157, L159, L161-190, L192-201, removed after L205, L216, L219 |
| added | `web/src/pages/connected/MarketFileSettings.lows.test.tsx` | +161 −0 | L1-161 |
| added | `web/src/pages/connected/MarketFileSettings.m1fix.test.tsx` | +264 −0 | L1-264 |
| added | `web/src/pages/connected/MarketFileSettings.r4.test.tsx` | +127 −0 | L1-127 |
| added | `web/src/pages/connected/MarketFileSettings.setup.test.tsx` | +367 −0 | L1-367 |
| added | `web/src/pages/connected/MarketFileSettings.support.tsx` | +91 −0 | L1-91 |
| added | `web/src/pages/connected/MarketFileSettings.test.tsx` | +868 −0 | L1-868 |
| modified | `web/src/pages/connected/MarketFileSettings.tsx` | +840 −118 | L1, L3-7, L25-61, L69-79, L82-85, L90, L92, L148-205, L241-540, L543-545, L547-549, L555-748, L753-836, L838-848, L850-876, L878, L881-885, L887, removed after L889, L891-921, L923-978, L980-985 |
| modified | `web/src/pages/connected/ReportContent.findings.test.tsx` | +46 −0 | L137-182 |
| modified | `web/src/pages/connected/ReportContent.moduleLead.test.tsx` | +6 −6 | L23, L26, L31, L34-36 |
| modified | `web/src/pages/connected/ReportContent.tsx` | +47 −15 | L5, L182-184, L187, L192, L782-810, L823-827, L850-851, L938-941, L953 |
| modified | `web/src/pages/connected/ReportLibrary.decisions.test.tsx` | +23 −19 | L1, L110, L114-119, L233-235, L254-256, L259, L261-263, L276, L302-303, L318-319 |
| modified | `web/src/pages/connected/ReportLibrary.design.test.tsx` | +97 −101 | L66-82, L98-100, L110-135, L144-145, L147-150, L152-154, L156-166, L168-170, L172-173, L185, L187, L194-197, L201, L203-205, L210, L588, L590-597, L604-605, L639-640, L642, L644 |
| modified | `web/src/pages/connected/ReportLibrary.frame.test.tsx` | +6 −1 | L229-230, L232-235 |
| modified | `web/src/pages/connected/ReportLibrary.overview.test.tsx` | +5 −13 | L144, L171, L292, L305-306 |
| modified | `web/src/pages/connected/ReportLibrary.place.test.tsx` | +19 −0 | L152-170 |
| added | `web/src/pages/connected/ReportLibrary.tabs.answerKey.test.tsx` | +68 −0 | L1-68 |
| modified | `web/src/pages/connected/ReportLibrary.tsx` | +38 −35 | L5, removed after L14, removed after L52, removed after L200, removed after L202, L221-225, L233-249, removed after L280, L464, L483-485, L497, L697, L957, removed after L959, L961-968 |
| added | `web/src/pages/connected/ReportLibrary.underline.answerKey.test.tsx` | +56 −0 | L1-56 |
| modified | `web/src/pages/connected/coverage/AgencyMark.tsx` | +5 −2 | L12-15, L30 |
| added | `web/src/pages/connected/coverage/FigureSources.tsx` | +29 −0 | L1-29 |
| added | `web/src/pages/connected/coverage/FilterChips.answerKey.test.tsx` | +542 −0 | L1-542 |
| added | `web/src/pages/connected/coverage/FilterChips.test.tsx` | +225 −0 | L1-225 |
| added | `web/src/pages/connected/coverage/FilterChips.tsx` | +504 −0 | L1-504 |
| deleted | `web/src/pages/connected/coverage/FilterRail.tsx` | +0 −274 | — |
| added | `web/src/pages/connected/coverage/GridView.answerKey.test.tsx` | +1061 −0 | L1-1061 |
| added | `web/src/pages/connected/coverage/GridView.help.answerKey.test.tsx` | +240 −0 | L1-240 |
| added | `web/src/pages/connected/coverage/GridView.test.tsx` | +266 −0 | L1-266 |
| modified | `web/src/pages/connected/coverage/GridView.tsx` | +188 −114 | L1, L3-10, L13, L15-16, L19, L21, L28, removed after L32, removed after L33, L55-65, L67-68, removed after L81, L91-135, L143-144, L150, L153-154, L159, L161, L164, L173, L182-196, L214, L218-219, L226-228, L232, L236-246, removed after L249, L251-258, removed after L261, L267-271, L278-283, L289, L291-292, L294-299, L304-307, L311-316, L332-348, L351, L354, removed after L357, L359-374 |
| added | `web/src/pages/connected/coverage/PanelCard.answerKey.test.tsx` | +144 −0 | L1-144 |
| added | `web/src/pages/connected/coverage/PanelCard.test.tsx` | +80 −0 | L1-80 |
| added | `web/src/pages/connected/coverage/PanelCard.tsx` | +95 −0 | L1-95 |
| added | `web/src/pages/connected/coverage/ScatterView.test.tsx` | +208 −0 | L1-208 |
| modified | `web/src/pages/connected/coverage/ScatterView.tsx` | +299 −96 | L2-7, L12, L17, L19, L21-22, L24, L36-93, L124-140, L147-153, L158, L160-169, L172-174, L188-200, L202-204, L218-232, L241-247, L271-281, L283-294, L299, L343, L347-349, L353-356, L359, L363, L365-452, L455-457, L468-470, L478-480, L484-505 |
| added | `web/src/pages/connected/coverage/SidePanel.test.tsx` | +184 −0 | L1-184 |
| modified | `web/src/pages/connected/coverage/SidePanel.tsx` | +176 −170 | L1, L4, L15, L30-31, L40-41, L53-59, L66-77, L82-83, L87-90, L94-104, L114, L122, L128, removed after L139, L147, L150, removed after L151, L156-158, L160, removed after L163, L166, L169-174, L181-186, L191-202, L206, L209-213, L224-232, L234-236, removed after L240, removed after L242, L244, L251-252, L254, L260-261, L267-268, L279-282, L285, L289, L291, L295, L304, L306-309, L313-371, L377 |
| added | `web/src/pages/connected/coverage/StripPopover.answerKey.test.tsx` | +60 −0 | L1-60 |
| added | `web/src/pages/connected/coverage/StripPopover.test.tsx` | +38 −0 | L1-38 |
| added | `web/src/pages/connected/coverage/StripPopover.tsx` | +43 −0 | L1-43 |
| added | `web/src/pages/connected/coverage/TemperatureDot.test.tsx` | +37 −0 | L1-37 |
| added | `web/src/pages/connected/coverage/TemperatureDot.tsx` | +42 −0 | L1-42 |
| added | `web/src/pages/connected/coverage/TrendView.break.test.tsx` | +93 −0 | L1-93 |
| modified | `web/src/pages/connected/coverage/TrendView.test.tsx` | +11 −4 | L2, L36-37, L40-43, L86-89 |
| modified | `web/src/pages/connected/coverage/TrendView.tsx` | +151 −62 | L4-7, L23-42, L45-53, L55-57, L67-68, L70-72, L75-117, L120-121, L156-158, L161, L164-166, L178-181, L190-192, L200-202, L209-237, L239-245, L281-292 |
| modified | `web/src/pages/connected/coverage/cohort.test.ts` | +33 −5 | L35-42, L223-227, L308-312, L323-330, L335-341 |
| modified | `web/src/pages/connected/coverage/cohort.ts` | +12 −3 | L48-49, L103-106, L221-226 |
| added | `web/src/pages/connected/coverage/columnHelp.answerKey.test.ts` | +85 −0 | L1-85 |
| added | `web/src/pages/connected/coverage/columnHelp.test.ts` | +59 −0 | L1-59 |
| added | `web/src/pages/connected/coverage/columnHelp.ts` | +24 −0 | L1-24 |
| modified | `web/src/pages/connected/coverage/coverageCss.test.ts` | +39 −61 | L16-20, L26-28, removed after L29, L38, L54-55, L59-61, L64-70, L86, L100-116 |
| modified | `web/src/pages/connected/coverage/coverageMath.cases.json` | +9 −53 | L56, L68, L80, L92, L97, L109, L121, L161, L165 |
| modified | `web/src/pages/connected/coverage/coverageMath.test.ts` | +54 −14 | L74-76, L101-108, L300-306, L311-315, L343-346, L357-359, L363-366, L375-378, L388-390, L397-401, L418-422, L430-432 |
| modified | `web/src/pages/connected/coverage/coverageMath.ts` | +13 −3 | L231-233, L282-283, L295-298, L312-313, L360-361 |
| added | `web/src/pages/connected/coverage/deltaTone.answerKey.test.ts` | +143 −0 | L1-143 |
| modified | `web/src/pages/connected/coverage/direction.test.ts` | +15 −3 | L56-61, L96-100, L152-155 |
| modified | `web/src/pages/connected/coverage/direction.ts` | +21 −12 | L3, L6-10, L27-29, removed after L41, L46-48, L58-60, L65, L70-74 |
| added | `web/src/pages/connected/coverage/figureTrace.test.ts` | +81 −0 | L1-81 |
| added | `web/src/pages/connected/coverage/figureTrace.ts` | +69 −0 | L1-69 |
| added | `web/src/pages/connected/coverage/marketGroup.answerKey.test.ts` | +99 −0 | L1-99 |
| added | `web/src/pages/connected/coverage/model.columns.test.ts` | +77 −0 | L1-77 |
| added | `web/src/pages/connected/coverage/model.order.answerKey.test.ts` | +67 −0 | L1-67 |
| added | `web/src/pages/connected/coverage/model.rvColumns.test.ts` | +182 −0 | L1-182 |
| added | `web/src/pages/connected/coverage/model.temperature.test.ts` | +145 −0 | L1-145 |
| modified | `web/src/pages/connected/coverage/model.test.ts` | +147 −62 | L25-28, L40-45, L59-65, L75-78, L80-83, L87-93, L100-107, L111-114, L124-129, L132-135, L167-170, L175-176, L178-183, L208-213, L221-228, L233-235, L247-255, L275-276, L283-293, L302-310, L317-326, L334-340, L346-349, L375-379, L412-418 |
| modified | `web/src/pages/connected/coverage/model.ts` | +450 −127 | L6, L8, L17-27, L30, L52-53, L69-71, L123-127, L133-136, L139, L153-155, L160-163, L180-181, L187-188, L222, L227-229, L238, L274-279, L285-286, L291-292, L295-298, L302-315, L346-348, L361-362, L365-366, L374-376, L378-381, L385-428, L433-443, L446-453, removed after L454, L457-459, L467, L469-491, L493-503, removed after L504, L506-509, L513-543, L547-549, L554, L556-563, L577-580, L583-585, L588-591, L597-644, L675-676, L678-682, removed after L683, L690-691, L696-701, L748-749, L752-755, L780-782, L792-793, L802, L811-814, L818, L821-822, L829-842, L850-852, L870-871, L890-892, L899-900, L911-912, L936-939, L951-966, L980-985, L988-989, L1005-1006, L1029-1034, L1039-1044, L1052-1057, removed after L1072, L1077-1082, L1087-1088, L1117-1119, L1138-1141, L1165-1173, L1176-1183, L1189-1195, L1200-1206, L1212-1213 |
| added | `web/src/pages/connected/coverage/noEndDate.answerKey.test.ts` | +33 −0 | L1-33 |
| added | `web/src/pages/connected/coverage/noEndDate.test.ts` | +19 −0 | L1-19 |
| added | `web/src/pages/connected/coverage/noEndDate.ts` | +22 −0 | L1-22 |
| added | `web/src/pages/connected/coverage/panelReaders.test.ts` | +65 −0 | L1-65 |
| added | `web/src/pages/connected/coverage/panelReaders.ts` | +43 −0 | L1-43 |
| modified | `web/src/pages/connected/coverage/replyFixture.ts` | +565 −17 | L11-453, L464-475, L480-484, L486-506, L511-518, L526-541, L544-550, L555-567, L569-576, L591-606, L611-613, L617-629 |
| added | `web/src/pages/connected/coverage/rvReply.answerKey.test.ts` | +505 −0 | L1-505 |
| added | `web/src/pages/connected/coverage/rvReply.test.ts` | +51 −0 | L1-51 |
| added | `web/src/pages/connected/coverage/rvReply.ts` | +187 −0 | L1-187 |
| added | `web/src/pages/connected/coverage/screens.test.ts` | +82 −0 | L1-82 |
| modified | `web/src/pages/connected/coverage/screens.ts` | +31 −6 | L20-22, L56-63, L83-85, L87-88, L117-119, L124-128, L138-140, L146-149 |
| modified | `web/src/pages/connected/coverage/scrollClear.test.ts` | +32 −57 | L1, L7-17, L27-28, L40, L61-64, removed after L66, L72-73, L81, L83-84, L93-96, removed after L103, L105-106, L111-112 |
| modified | `web/src/pages/connected/coverage/scrollClear.ts` | +11 −20 | L4-7, L9-11, removed after L12, removed after L18, L22-25, removed after L27 |
| added | `web/src/pages/connected/coverage/sideCards.answerKey.test.tsx` | +706 −0 | L1-706 |
| added | `web/src/pages/connected/coverage/smallText.answerKey.test.ts` | +154 −0 | L1-154 |
| added | `web/src/pages/connected/coverage/useRowUnits.test.tsx` | +107 −0 | L1-107 |
| added | `web/src/pages/connected/coverage/useRowUnits.ts` | +123 −0 | L1-123 |
| added | `web/src/pages/connected/coverageBento/ParallelCoordinates.answerKey.test.tsx` | +186 −0 | L1-186 |
| added | `web/src/pages/connected/coverageBento/ParallelCoordinates.test.tsx` | +98 −0 | L1-98 |
| added | `web/src/pages/connected/coverageBento/ParallelCoordinates.tsx` | +162 −0 | L1-162 |
| added | `web/src/pages/connected/coverageBento/RvBookPanelViews.test.tsx` | +152 −0 | L1-152 |
| added | `web/src/pages/connected/coverageBento/RvBookPanelViews.tsx` | +130 −0 | L1-130 |
| added | `web/src/pages/connected/coverageBento/columnChooser.answerKey.test.ts` | +93 −0 | L1-93 |
| added | `web/src/pages/connected/coverageBento/columnChooser.test.ts` | +85 −0 | L1-85 |
| added | `web/src/pages/connected/coverageBento/columnChooser.ts` | +78 −0 | L1-78 |
| added | `web/src/pages/connected/coverageBento/coverageBento.files.test.ts` | +12 −0 | L1-12 |
| added | `web/src/pages/connected/coverageBento/layoutModel.answerKey.test.ts` | +148 −0 | L1-148 |
| added | `web/src/pages/connected/coverageBento/layoutModel.test.ts` | +49 −0 | L1-49 |
| added | `web/src/pages/connected/coverageBento/layoutModel.ts` | +69 −0 | L1-69 |
| added | `web/src/pages/connected/coverageBento/layoutRows.answerKey.test.ts` | +55 −0 | L1-55 |
| added | `web/src/pages/connected/coverageBento/layoutRows.test.ts` | +15 −0 | L1-15 |
| added | `web/src/pages/connected/coverageBento/layoutRows.ts` | +29 −0 | L1-29 |
| added | `web/src/pages/connected/coverageBento/parallelCoordinatesModel.ts` | +78 −0 | L1-78 |
| added | `web/src/pages/connected/coverageBento/rvBookPanels.answerKey.test.tsx` | +451 −0 | L1-451 |
| added | `web/src/pages/connected/coverageBento/rvBookPanels.ts` | +147 −0 | L1-147 |
| added | `web/src/pages/connected/coverageBento/rvCell.test.ts` | +51 −0 | L1-51 |
| added | `web/src/pages/connected/coverageBento/rvCell.ts` | +39 −0 | L1-39 |
| modified | `web/src/pages/connected/coverageData.ts` | +47 −1 | L112-141, L149-150, L163-168, L184-185, L189-195 |
| added | `web/src/pages/connected/directionRule.answerKey.test.ts` | +348 −0 | L1-348 |
| added | `web/src/pages/connected/directionRule.ts` | +127 −0 | L1-127 |
| modified | `web/src/pages/connected/export/purposeReport.test.tsx` | +7 −2 | L1, L299-301, L303-305 |
| modified | `web/src/pages/connected/export/purposeReport.tsx` | +3 −2 | L2, L680, L682 |
| deleted | `web/src/pages/connected/libraryRows/CreditView.tsx` | +0 −337 | — |
| deleted | `web/src/pages/connected/libraryRows/FigureMark.test.tsx` | +0 −301 | — |
| deleted | `web/src/pages/connected/libraryRows/FigureMark.tsx` | +0 −173 | — |
| deleted | `web/src/pages/connected/libraryRows/IssuerRow.nextEventQualifier.test.tsx` | +0 −136 | — |
| deleted | `web/src/pages/connected/libraryRows/IssuerRow.s21-2-2.test.tsx` | +0 −59 | — |
| deleted | `web/src/pages/connected/libraryRows/IssuerRow.test.tsx` | +0 −845 | — |
| deleted | `web/src/pages/connected/libraryRows/IssuerRow.tsx` | +0 −630 | — |
| modified | `web/src/pages/connected/libraryRows/figureTrace.tsx` | +29 −13 | L26-34, L43-44, L49-54, L58, L60, L63, L95-98, L113, L119, L142, L155, L173 |
| modified | `web/src/pages/connected/libraryRows/group.ts` | +4 −4 | L65, L85-87 |
| modified | `web/src/pages/connected/libraryRows/nextEvent.test.ts` | +1 −0 | L72 |
| modified | `web/src/pages/connected/libraryRows/nextEvent.ts` | +4 −57 | removed after L0, removed after L3, L9-10, L25, L39, removed after L48 |
| modified | `web/src/pages/connected/libraryStates.test.tsx` | +34 −32 | L91-93, L101-107, L110-112, L121-128, L134-135, L147-148, L161, L166-167, L173, L188-189, L199-200, L238 |
| added | `web/src/pages/connected/libraryTable/FigureTrace.tsx` | +47 −0 | L1-47 |
| added | `web/src/pages/connected/libraryTable/LibraryFilterBar.tsx` | +110 −0 | L1-110 |
| added | `web/src/pages/connected/libraryTable/LibraryTable.change.test.tsx` | +63 −0 | L1-63 |
| added | `web/src/pages/connected/libraryTable/LibraryTable.test.tsx` | +789 −0 | L1-789 |
| added | `web/src/pages/connected/libraryTable/LibraryTable.tsx` | +466 −0 | L1-466 |
| added | `web/src/pages/connected/libraryTable/NoteMark.inline.key.test.tsx` | +48 −0 | L1-48 |
| added | `web/src/pages/connected/libraryTable/NoteMark.tsx` | +71 −0 | L1-71 |
| added | `web/src/pages/connected/libraryTable/adapter.key.test.ts` | +461 −0 | L1-461 |
| added | `web/src/pages/connected/libraryTable/adapter.rvKey.key.test.ts` | +95 −0 | L1-95 |
| added | `web/src/pages/connected/libraryTable/adapter.test.ts` | +164 −0 | L1-164 |
| added | `web/src/pages/connected/libraryTable/adapter.ts` | +195 −0 | L1-195 |
| added | `web/src/pages/connected/libraryTable/address.ts` | +41 −0 | L1-41 |
| added | `web/src/pages/connected/libraryTable/calendarPayload.test.ts` | +81 −0 | L1-81 |
| added | `web/src/pages/connected/libraryTable/calendarPayload.ts` | +44 −0 | L1-44 |
| added | `web/src/pages/connected/libraryTable/columns.test.tsx` | +217 −0 | L1-217 |
| added | `web/src/pages/connected/libraryTable/columns.tsx` | +204 −0 | L1-204 |
| added | `web/src/pages/connected/libraryTable/fixture300.ts` | +49 −0 | L1-49 |
| added | `web/src/pages/connected/libraryTable/gridKeys.ts` | +50 −0 | L1-50 |
| added | `web/src/pages/connected/libraryTable/libraryCalendarPayload.key.test.ts` | +682 −0 | L1-682 |
| added | `web/src/pages/connected/libraryTable/measure.ts` | +39 −0 | L1-39 |
| added | `web/src/pages/connected/libraryTable/model.key.test.ts` | +320 −0 | L1-320 |
| added | `web/src/pages/connected/libraryTable/model.nextEventSort.test.ts` | +69 −0 | L1-69 |
| added | `web/src/pages/connected/libraryTable/model.rating.key.test.ts` | +81 −0 | L1-81 |
| added | `web/src/pages/connected/libraryTable/model.test.ts` | +181 −0 | L1-181 |
| added | `web/src/pages/connected/libraryTable/model.ts` | +363 −0 | L1-363 |
| added | `web/src/pages/connected/libraryTable/openName.ts` | +11 −0 | L1-11 |
| added | `web/src/pages/connected/libraryTable/parts.key.test.tsx` | +152 −0 | L1-152 |
| added | `web/src/pages/connected/libraryTable/parts.test.tsx` | +51 −0 | L1-51 |
| added | `web/src/pages/connected/libraryTable/parts.tsx` | +110 −0 | L1-110 |
| added | `web/src/pages/connected/libraryTable/qualifiers.ts` | +13 −0 | L1-13 |
| added | `web/src/pages/connected/libraryTable/quickItems.ts` | +67 −0 | L1-67 |
| added | `web/src/pages/connected/libraryTable/runSector.key.test.tsx` | +125 −0 | L1-125 |
| added | `web/src/pages/connected/libraryTable/runSector.placeholder.test.tsx` | +74 −0 | L1-74 |
| added | `web/src/pages/connected/libraryTable/searchText.ts` | +20 −0 | L1-20 |
| added | `web/src/pages/connected/libraryTable/timeLabels.test.ts` | +78 −0 | L1-78 |
| added | `web/src/pages/connected/libraryTable/timeLabels.ts` | +39 −0 | L1-39 |
| added | `web/src/pages/connected/libraryTable/useRowWindow.key.test.tsx` | +147 −0 | L1-147 |
| added | `web/src/pages/connected/libraryTable/useRowWindow.test.tsx` | +144 −0 | L1-144 |
| added | `web/src/pages/connected/libraryTable/useRowWindow.ts` | +136 −0 | L1-136 |
| modified | `web/src/pages/connected/publishedReport.ts` | +2 −1 | L321-322 |
| modified | `web/src/pages/connected/report.auditFollowups.test.tsx` | +6 −3 | L153-155, L241-242, L370 |
| modified | `web/src/pages/connected/report/BreakPoints.test.tsx` | +39 −0 | L392-430 |
| modified | `web/src/pages/connected/report/BreakPoints.tsx` | +4 −2 | L2, L268, L274, L372 |
| added | `web/src/pages/connected/report/Confidence.answerKey.test.tsx` | +68 −0 | L1-68 |
| modified | `web/src/pages/connected/report/Confidence.recovery.test.tsx` | +61 −2 | L9-10, L96-152, L189, L208 |
| modified | `web/src/pages/connected/report/Confidence.tsx` | +2 −15 | L1, removed after L32, L43 |
| modified | `web/src/pages/connected/report/CreditScreening.pages.test.tsx` | +0 −2 | removed after L7, removed after L109 |
| modified | `web/src/pages/connected/report/Downside.tsx` | +4 −4 | L16, L18, L744, L775 |
| added | `web/src/pages/connected/report/Evidence.chartTables.test.tsx` | +76 −0 | L1-76 |
| modified | `web/src/pages/connected/report/Evidence.finalAudit.test.tsx` | +1 −1 | L207 |
| modified | `web/src/pages/connected/report/Evidence.redo.test.tsx` | +18 −5 | L172-177, L664, L681, L780-784, L806-810 |
| modified | `web/src/pages/connected/report/Evidence.t21.test.tsx` | +4 −1 | L173, L205-207 |
| modified | `web/src/pages/connected/report/Evidence.test.tsx` | +8 −2 | L135-138, L172-175 |
| modified | `web/src/pages/connected/report/Evidence.tsx` | +12 −0 | L35, L810-811, L836-844 |
| added | `web/src/pages/connected/report/EvidenceGaps.CP-8.md` | +10 −0 | L1-10 |
| added | `web/src/pages/connected/report/EvidenceGaps.attribution.test.tsx` | +65 −0 | L1-65 |
| added | `web/src/pages/connected/report/EvidenceGaps.limitations.test.tsx` | +41 −0 | L1-41 |
| added | `web/src/pages/connected/report/EvidenceGaps.runRows.test.tsx` | +110 −0 | L1-110 |
| modified | `web/src/pages/connected/report/EvidenceGaps.severity.test.tsx` | +2 −2 | L64, L118 |
| modified | `web/src/pages/connected/report/EvidenceGaps.test.tsx` | +6 −2 | L5, L60, L153-156 |
| modified | `web/src/pages/connected/report/EvidenceGaps.tsx` | +191 −243 | removed after L3, removed after L4, L9, L11-12, L14, L17-24, L27-32, L34-35, L37-38, L40-41, L45-46, L55-56, L59-61, L68, L71-72, L84-90, L93, L101, L104, L107, L109, L132, L157, L192-201, L218, L221, L224, L226, L229-231, L238-248, L255-310, L314-320, L322-355, L360, L362-369, L374, L397, L399-405 |
| modified | `web/src/pages/connected/report/EvidenceSources.test.tsx` | +6 −3 | L81-83, L130, L142-143 |
| modified | `web/src/pages/connected/report/EvidenceSources.tsx` | +9 −28 | removed after L240, removed after L241, removed after L244, removed after L245, removed after L254, L256-261, removed after L267, removed after L276, L436, removed after L567, L576-577, removed after L647 |
| modified | `web/src/pages/connected/report/EvidenceTrust.tsx` | +2 −2 | L125, L182 |
| modified | `web/src/pages/connected/report/Forecast.cases.test.tsx` | +21 −14 | L56, L58, L90, L109, L111, L122-125, L207-209, L325-326, L336-338, L355-358 |
| added | `web/src/pages/connected/report/Forecast.kinds.test.tsx` | +278 −0 | L1-278 |
| modified | `web/src/pages/connected/report/Forecast.layout.test.tsx` | +1 −1 | L209 |
| added | `web/src/pages/connected/report/Forecast.notes.test.tsx` | +169 −0 | L1-169 |
| modified | `web/src/pages/connected/report/Forecast.periods.test.tsx` | +5 −4 | L60, L62, L272-273, L306 |
| modified | `web/src/pages/connected/report/Forecast.reader-text.test.tsx` | +7 −6 | L6, L114, L123, L142, L158, L167, L174 |
| modified | `web/src/pages/connected/report/Forecast.recovery.test.tsx` | +20 −12 | L14-15, L21-23, L561-562, L568-569, L571-572, L574, L576, L647-648, L692-694, L990-991 |
| modified | `web/src/pages/connected/report/Forecast.test.tsx` | +16 −158 | L3, L6, removed after L11, removed after L74, L132, L135-141, L144, L179-182, L184 |
| modified | `web/src/pages/connected/report/Forecast.tsx` | +106 −20 | L7-16, L38, L40, L51-52, L73, L79, L285-309, L520, L532-533, L584-595, L693-699, L776-791, L803-809, L849, L856-859, L861-872, L879, L881, L920, removed after L1028 |
| modified | `web/src/pages/connected/report/ForecastBreaks.tsx` | +17 −14 | L85, L123, L144, L291, L352, L481, L506-509, L665, L693, L697, L819, L836, L936, L965 |
| added | `web/src/pages/connected/report/ForecastHeader.bar.answerKey.test.tsx` | +83 −0 | L1-83 |
| modified | `web/src/pages/connected/report/ForecastHeader.test.tsx` | +7 −32 | L82-84, L86, L89-90, L108, removed after L312 |
| added | `web/src/pages/connected/report/ForecastHeader.toolbar.test.tsx` | +63 −0 | L1-63 |
| modified | `web/src/pages/connected/report/ForecastHeader.tsx` | +37 −84 | removed after L1, L3, L5, removed after L53, removed after L62, removed after L63, L65-66, L68-74, removed after L76, L303-328, removed after L347 |
| added | `web/src/pages/connected/report/ForecastRecord.grouping.answerKey.test.tsx` | +129 −0 | L1-129 |
| added | `web/src/pages/connected/report/ForecastRecord.missing.test.tsx` | +63 −0 | L1-63 |
| modified | `web/src/pages/connected/report/ForecastRecord.test.tsx` | +1 −1 | L70 |
| modified | `web/src/pages/connected/report/ForecastRecord.tsx` | +44 −14 | L4, L163-181, L201-203, L217-218, L232-234, L249-251, L259, L286-292, L296-297, L301-302, L313 |
| modified | `web/src/pages/connected/report/IssuerFrontPage.tsx` | +21 −16 | L1, L99, L186, L224, L227, L245-248, L280, L301, L346, L384, L421, L428, L480, L511-513, L517, L552 |
| modified | `web/src/pages/connected/report/MacroSensitivity.round1.test.tsx` | +7 −53 | L3, L5, L7, L29, L40, L45, L55 |
| modified | `web/src/pages/connected/report/MacroSensitivity.test.tsx` | +29 −53 | L3, L5, L8, L18, L58-59, L61-62, L172, L188, removed after L189, L191, L237-254 |
| modified | `web/src/pages/connected/report/MacroSensitivity.tsx` | +243 −133 | L1, L3-6, L17-19, L21, removed after L25, L28-29, removed after L31, L210, L223, removed after L305, L319-384, L387-388, L393-394, L398-435, L440, L461, L484-485, L487-491, L493, L703, L726-789, L792-793, L798-799, L803, L805-806, L808, L815-820, L824, L827-850, L856, L867-873 |
| added | `web/src/pages/connected/report/ModuleFrame.findings.answerKey.test.tsx` | +85 −0 | L1-85 |
| added | `web/src/pages/connected/report/ModuleFrame.findingsO20.answerKey.test.tsx` | +128 −0 | L1-128 |
| modified | `web/src/pages/connected/report/ModuleFrame.leadLess.test.tsx` | +4 −2 | L60-63 |
| added | `web/src/pages/connected/report/ModuleFrame.leadList.test.tsx` | +140 −0 | L1-140 |
| modified | `web/src/pages/connected/report/ModuleFrame.round1.test.tsx` | +39 −9 | L1, L61-68, L82-87, L121-126, L145-147, L207-221 |
| modified | `web/src/pages/connected/report/ModuleFrame.round2.test.tsx` | +17 −17 | L1, L59-61, L107, L116-119, L122, L134-137, L140, L155-156 |
| modified | `web/src/pages/connected/report/ModuleFrame.tsx` | +343 −175 | L1-2, L4, L11-13, removed after L19, L27-29, L94-176, L178, L180-182, L184, L186-193, L195-227, L229-242, L263-279, removed after L290, L333-334, removed after L343, L347, L490-502, L522-551, L554-570, L593, L608, L610-611, L617-618, L630, L653-657, L670-680, L682-695, L786, L825-831, L945, L950-951, L961-963, L984-988, L1006-1030, L1032-1034, removed after L1044, removed after L1054, L1056-1057, removed after L1058, removed after L1064, L1066-1073, L1075-1078, removed after L1079, removed after L1088, L1090-1101, L1144 |
| modified | `web/src/pages/connected/report/ModuleProse.tsx` | +25 −34 | L3, removed after L4, L9-10, L116, L118-119, L121, L211-214, removed after L217, removed after L220, L222-229, L233, L235-238, L240 |
| modified | `web/src/pages/connected/report/ModuleStats.test.tsx` | +36 −8 | L48, L50, L53-57, L60-70, L85, L88-104 |
| modified | `web/src/pages/connected/report/ModuleStats.tsx` | +21 −70 | L1, L3, L13, removed after L60, L73-76, removed after L83, L85, L87-99 |
| added | `web/src/pages/connected/report/Modules.bento.test.tsx` | +55 −0 | L1-55 |
| modified | `web/src/pages/connected/report/Modules.currency.test.tsx` | +12 −4 | L11, L32, L34-41, L45-46 |
| modified | `web/src/pages/connected/report/Modules.frame.test.tsx` | +68 −73 | L3, L7-8, removed after L19, L48-54, L81-83, L87, L94, L103, L108-112, L114, L138-139, L142-143, L154-155, L170, L194, L196, L217, L261, L265, L273-281, L290, L305, L315-318, L322, L325, L328-333, L342, L350-351, L353-354, L362, L377, L379, L387-388, L392 |
| added | `web/src/pages/connected/report/Modules.limitationsNav.test.tsx` | +47 −0 | L1-47 |
| modified | `web/src/pages/connected/report/Modules.navigator.test.tsx` | +1 −1 | L98 |
| modified | `web/src/pages/connected/report/Modules.order.test.tsx` | +56 −22 | L10, L102-110, L154-156, L160-161, L163-168, L172, L174-183, L194-195, L205, L232, L311, L322-324, L327-333, L356, L376-377, L380-385 |
| modified | `web/src/pages/connected/report/Modules.pathwayNames.test.tsx` | +4 −9 | L1, L6, removed after L9, L41, L49 |
| added | `web/src/pages/connected/report/Modules.regions.test.tsx` | +77 −0 | L1-77 |
| modified | `web/src/pages/connected/report/Modules.review.test.tsx` | +8 −28 | removed after L8, L14, removed after L27, L80-81, L275, L281-282, L343-344 |
| modified | `web/src/pages/connected/report/Modules.signal.test.tsx` | +4 −5 | L165-167, L171 |
| modified | `web/src/pages/connected/report/Modules.test.tsx` | +35 −37 | L33, L35-39, L49-51, L59, L72, L197, L199-200, L213, L460, L462-465, L471, L487, L491, L534, L546, L562, L587, L612-616, L624, L651, L716 |
| modified | `web/src/pages/connected/report/Modules.tsx` | +59 −32 | L22-25, L36, L41, L46, L89-101, L115-120, L129-134, L150, removed after L155, L209-212, L321, L340-346, removed after L378, L461-468, removed after L483, L524-525, L539, L541-543 |
| added | `web/src/pages/connected/report/PeriodControl.tsx` | +30 −0 | L1-30 |
| modified | `web/src/pages/connected/report/PublishedTrace.tsx` | +1 −1 | L314 |
| modified | `web/src/pages/connected/report/RunCharts.test.tsx` | +124 −7 | L6, L259-270, L299-402, L404, L406-411 |
| added | `web/src/pages/connected/report/Securities.instruments.test.tsx` | +80 −0 | L1-80 |
| modified | `web/src/pages/connected/report/Securities.tsx` | +129 −1 | L5-6, L8-10, L21, L30, L174, L501-621 |
| added | `web/src/pages/connected/report/YearChange.test.tsx` | +33 −0 | L1-33 |
| modified | `web/src/pages/connected/report/YearChange.tsx` | +13 −12 | L1-3, L5, L23-27, L29-32 |
| added | `web/src/pages/connected/report/answerKey.G11.test.tsx` | +74 −0 | L1-74 |
| added | `web/src/pages/connected/report/answerKey.G13.test.tsx` | +140 −0 | L1-140 |
| added | `web/src/pages/connected/report/answerKey.G14.test.tsx` | +93 −0 | L1-93 |
| added | `web/src/pages/connected/report/answerKey.G17.test.tsx` | +40 −0 | L1-40 |
| added | `web/src/pages/connected/report/answerKey.G28.ltm.test.tsx` | +136 −0 | L1-136 |
| added | `web/src/pages/connected/report/answerKey.G28.test.tsx` | +67 −0 | L1-67 |
| added | `web/src/pages/connected/report/answerKey.G29.test.tsx` | +66 −0 | L1-66 |
| added | `web/src/pages/connected/report/answerKey.G6.test.tsx` | +103 −0 | L1-103 |
| added | `web/src/pages/connected/report/answerKey.I2.test.tsx` | +105 −0 | L1-105 |
| added | `web/src/pages/connected/report/answerKey.U.test.tsx` | +57 −0 | L1-57 |
| added | `web/src/pages/connected/report/answerKey.fixture.tsx` | +70 −0 | L1-70 |
| modified | `web/src/pages/connected/report/evidenceSearchModel.test.ts` | +46 −0 | L1, L5-6, L164-206 |
| modified | `web/src/pages/connected/report/evidenceSearchModel.ts` | +31 −28 | L14, L97-124, L126-127 |
| added | `web/src/pages/connected/report/fixtures/blocks.ts` | +30 −0 | L1-30 |
| added | `web/src/pages/connected/report/fixtures/chartEntry.tsx` | +44 −0 | L1-44 |
| added | `web/src/pages/connected/report/fixtures/headlineFigures.tsx` | +118 −0 | L1-118 |
| added | `web/src/pages/connected/report/fixtures/rateLadder.ts` | +52 −0 | L1-52 |
| added | `web/src/pages/connected/report/forecastData.kinds.test.ts` | +63 −0 | L1-63 |
| modified | `web/src/pages/connected/report/forecastData.test.ts` | +1 −1 | L127 |
| modified | `web/src/pages/connected/report/forecastData.ts` | +52 −2 | L19-21, L283-330, L362 |
| modified | `web/src/pages/connected/report/forecastDrivers.empty.test.ts` | +2 −2 | L8, L30 |
| modified | `web/src/pages/connected/report/forecastDrivers.test.ts` | +16 −15 | L13, L119, L122-124, L135-136, L184, L189-190, L193-195, L200-201, L205 |
| modified | `web/src/pages/connected/report/forecastDrivers.ts` | +8 −3 | L150, L205, L207, L269-273 |
| added | `web/src/pages/connected/report/gapReader.answerKey.test.tsx` | +161 −0 | L1-161 |
| added | `web/src/pages/connected/report/gapReader.ownLimitations.test.ts` | +83 −0 | L1-83 |
| added | `web/src/pages/connected/report/gapReader.test.ts` | +394 −0 | L1-394 |
| added | `web/src/pages/connected/report/gapReader.ts` | +443 −0 | L1-443 |
| added | `web/src/pages/connected/report/gaugeGaps.cardOmitted.test.tsx` | +67 −0 | L1-67 |
| added | `web/src/pages/connected/report/gaugeGaps.counts.test.tsx` | +80 −0 | L1-80 |
| added | `web/src/pages/connected/report/gaugeGaps.test.tsx` | +165 −0 | L1-165 |
| added | `web/src/pages/connected/report/greySquares.answerKey.test.tsx` | +67 −0 | L1-67 |
| added | `web/src/pages/connected/report/leadlessProse.answerKey.test.tsx` | +128 −0 | L1-128 |
| modified | `web/src/pages/connected/report/leads/BusinessRevenueMix.tsx` | +26 −17 | L2-3, L7, L32-51, removed after L53, L65, L68, L160 |
| modified | `web/src/pages/connected/report/leads/businessMix.ts` | +3 −1 | L143-145 |
| modified | `web/src/pages/connected/report/leads/committee.page.test.tsx` | +53 −14 | L12, L108, L152-171, L190-202, L206, removed after L207, removed after L209, L212-213, L220-222, L309-317, L319-320, L404 |
| modified | `web/src/pages/connected/report/leads/committee.tsx` | +31 −21 | removed after L9, L11-19, L22, L167, L209, L266, L274, L296, L352, L368, L370, L372, L382, L465, L478, L564, L566, L570, L572, L581, L588, L595, L608-609 |
| modified | `web/src/pages/connected/report/leads/cp1a.test.tsx` | +57 −44 | L11, L95, L111-112, L115, L117-119, L132, L137, L139, L172, L177, L194-195, L233, L242, L258-276, L341, L353-363, L385, L407, L410-413, L480, L514, L564 |
| modified | `web/src/pages/connected/report/leads/cp1a.tsx` | +16 −9 | L13, L18-23, L31-33, L67, L83, L104, L128, L142, L156 |
| modified | `web/src/pages/connected/report/leads/cp2.fixed.test.tsx` | +16 −15 | L115-116, L118, L120, L123-124, L127, L137-140, L158, L306, L324, L337-338 |
| modified | `web/src/pages/connected/report/leads/cp2.test.tsx` | +3 −4 | L260-261, L263 |
| modified | `web/src/pages/connected/report/leads/cp2.tsx` | +38 −36 | removed after L9, L11, L15, L19, removed after L21, removed after L22, L24, L325, L336, L426, L477, L496, L548, L570, L935-938, L943-955, L1011-1017, L1020, L1034-1035 |
| modified | `web/src/pages/connected/report/leads/cp2a.tsx` | +11 −30 | L4-5, L9-10, L98-99, L152, L157-160 |
| modified | `web/src/pages/connected/report/leads/cp2d.test.tsx` | +37 −62 | L5, L7, L10, L23-24, L26-29, L86, L121-124, L127, L130-131, L139, L147, L156, L167, L191, L203, L213, L222, L242, L244, L298-300, L304-305, L326, L365, L371, L396, L412 |
| modified | `web/src/pages/connected/report/leads/cp2d.tsx` | +5 −2 | L87-88, L91, L98, L110 |
| modified | `web/src/pages/connected/report/leads/cp2e.test.tsx` | +115 −134 | L4, L8, L10, L14-33, L47-48, L50-53, L71, L110, L136, L142, L157, L168, L174-175, L177-180, L182-188, L191, L193-194, L208, L210, L216, L218-219, L229, L234-235, L237, L240-241, L244, L266, L270-273, L276, L279-280, L308, L357, L386, L416, L429, L431-432, L437, L493, L497, L501, L507, L530, L558, L565-590, L606, L635, L646, L696 |
| modified | `web/src/pages/connected/report/leads/cp2e.tsx` | +58 −17 | removed after L7, L16, L18, L27, L276-280, L327, L347-349, L381, L384, L396, L403-411, L415-420, L427, L448, L452-464, L470, L475-476, L480-486, L493, L500, L512 |
| modified | `web/src/pages/connected/report/leads/cp2g.test.tsx` | +9 −10 | L142-143, L159, L161, L166, L171, L209, L258, L297 |
| modified | `web/src/pages/connected/report/leads/cp2g.tsx` | +11 −10 | L8, L67, L73-77, L81, L83, L94, L103 |
| modified | `web/src/pages/connected/report/leads/cp2h.test.tsx` | +27 −25 | L6, L113-122, L135-136, L168-169, L199, L217, L220-221, L228, L232-233, L256, L273, L278-279, L305 |
| modified | `web/src/pages/connected/report/leads/cp2h.tsx` | +4 −1 | L163, L177, L180, L187 |
| modified | `web/src/pages/connected/report/leads/cp2hReal.test.tsx` | +3 −2 | L10, L42, L54 |
| modified | `web/src/pages/connected/report/leads/cp3.test.tsx` | +18 −14 | L6, L25, L83, L128, L157, L169, L183, L196-197, L202-203, L209, L217-219, L266, L269, L317 |
| modified | `web/src/pages/connected/report/leads/cp3.tsx` | +16 −3 | L3, L18, L83, L85, L96-98, L114-121, L124 |
| modified | `web/src/pages/connected/report/leads/cp3c.test.tsx` | +22 −23 | L71, L104, L126, L136, L155, L187, L190, L196-197, L210, L221, L238, L256, L266, L288, L297-298, L306, L328, L331, L349, L367 |
| modified | `web/src/pages/connected/report/leads/cp3c.tsx` | +10 −2 | L395-402, L405, L412 |
| modified | `web/src/pages/connected/report/leads/cp3d.fidelity.test.tsx` | +3 −2 | L2, L6, L79 |
| modified | `web/src/pages/connected/report/leads/cp3d.test.tsx` | +60 −62 | L6, L10-24, L84, L132, L185, L204, L238, L258, L270, L302, L323, L332, L373, L394, L407, L434, L445, L454, L470, L491, L523-540, L549-550, L566, L585, L601, L609, L613-614 |
| modified | `web/src/pages/connected/report/leads/cp3d.tsx` | +12 −6 | removed after L6, L20, L22, L599, L632, L641-648 |
| modified | `web/src/pages/connected/report/leads/cp3dReal.test.tsx` | +5 −4 | L10, L35, L42, L58, L84 |
| modified | `web/src/pages/connected/report/leads/cp4.test.tsx` | +173 −24 | L3-4, L7, L134, L139-141, L143-146, L281, L285, L289-290, L313-354, L356-361, L364-367, L375-480 |
| modified | `web/src/pages/connected/report/leads/cp4.tsx` | +144 −30 | L6, L9-16, L91-202, L204-205, L207-218, L224, L226-230, L232, L235, L242 |
| modified | `web/src/pages/connected/report/leads/cp4Real.test.tsx` | +4 −3 | L3, L8, L67, L82 |
| modified | `web/src/pages/connected/report/leads/cp4c.fidelity.test.tsx` | +4 −3 | L2, L6, L58, L80 |
| modified | `web/src/pages/connected/report/leads/cp4c.test.tsx` | +24 −25 | L7, L93, L115, L153, L176, L197, L202, L204, L209, L216, L225, L236, L242, L253, L262-263, L269, L280-284, L335, L411 |
| modified | `web/src/pages/connected/report/leads/cp4c.tsx` | +8 −7 | removed after L7, L20, L23, L377, L402, L466-468, L471 |
| modified | `web/src/pages/connected/report/leads/cp4cReal.test.tsx` | +4 −3 | L5, L10, L43, L51 |
| modified | `web/src/pages/connected/report/leads/cpdr.test.tsx` | +30 −46 | L3, L6, L19, L21-22, L27, L67-68, L99-104, L109-111, L131-133, L136-137, L156-157, L171, L186, L199, L207, L216, L218 |
| modified | `web/src/pages/connected/report/leads/cpdr.tsx` | +4 −0 | L162, L169, L177, L184 |
| modified | `web/src/pages/connected/report/leads/draws.test.tsx` | +1 −1 | L131 |
| modified | `web/src/pages/connected/report/leads/earningsDelta.test.tsx` | +73 −43 | L697-705, L828, L831, L892-897, L902, L904-909, L914, L918, L920, L922, L947-950, L952-953, removed after L972, L974-978, L1015, L1039, L1041-1051, L1071, L1074-1075, L1089-1096, L1101-1103, L1173-1178, L1601 |
| added | `web/src/pages/connected/report/leads/earningsDelta.tiles.answerKey.test.tsx` | +40 −0 | L1-40 |
| modified | `web/src/pages/connected/report/leads/earningsDelta.tsx` | +117 −64 | L1-2, L6-7, L10, removed after L50, L64-65, L67-96, L101-102, L162, L207, L563-580, L582-593, L596, L599-628, L632-637, L642-650 |
| modified | `web/src/pages/connected/report/leads/earningsDeltaData.ts` | +2 −2 | L57, L218 |
| modified | `web/src/pages/connected/report/leads/earningsQuality.fidelity.test.tsx` | +13 −3 | L87-96, L170, L197, L272 |
| modified | `web/src/pages/connected/report/leads/earningsQuality.test.tsx` | +13 −2 | L434-442, L528, L530-532 |
| modified | `web/src/pages/connected/report/leads/earningsQuality.tsx` | +18 −10 | L18-19, L149, L223, L235, L237, L241, L309, L321, L328, L520, L533-539 |
| modified | `web/src/pages/connected/report/leads/earningsQualityReal.test.tsx` | +12 −3 | L282, L284-286, L474-479, L481-482 |
| added | `web/src/pages/connected/report/leads/fixtures/cp5_g16_register.md` | +113 −0 | L1-113 |
| modified | `web/src/pages/connected/report/leads/fixtures/cp5_synthetic.json` | +151 −55 | L20-21, L28, L32-34, L41, L45-47, L54, L58-60, L67, L71, L75, L85, L89, L93, L97, L101, L105, L109, L113, L117, L121, L125, L129, L133, L137, L141, L145, L155, L159, L163, L173, L177, L181, L191, L195, L199, L209, L213, L217, L224-319, L323, L327, L331, L335, L345, L349-350, L358, L362-363 |
| added | `web/src/pages/connected/report/leads/fixtures/cp5_tracked_pre_g16.md` | +98 −0 | L1-98 |
| added | `web/src/pages/connected/report/leads/fixtures/sourceNote.ts` | +40 −0 | L1-40 |
| added | `web/src/pages/connected/report/leads/foundation/CapitalLadder.test.tsx` | +157 −0 | L1-157 |
| modified | `web/src/pages/connected/report/leads/foundation/CashLadder.test.tsx` | +122 −13 | L7, L10, L12, L129-131, L190-191, L374-375, L445-446, L540-545, L547-548, L551, L553-556, L559-569, L787-872 |
| modified | `web/src/pages/connected/report/leads/foundation/CashLadder.tsx` | +12 −9 | L3-4, L57-58, L61-62, L71, L73, L82, L116, L120, L152 |
| modified | `web/src/pages/connected/report/leads/foundation/DebtStack.test.tsx` | +7 −4 | L8, L49-51, L110-112 |
| modified | `web/src/pages/connected/report/leads/foundation/DebtStack.tsx` | +329 −6 | L1-3, L5-10, L22, L217, L219, L222, L237-552 |
| modified | `web/src/pages/connected/report/leads/foundation/EarningsDebt.test.tsx` | +98 −56 | L43-51, L53-57, L122-123, L125-136, L139-140, L143, L146-151, L153, L177-182, L187-199, L239-240, L284-285, L316-318, L459-464, L466, L549, L552-553, L555-559, L595, L607-608, L610-611, L618-625, L632-633, L635-636, L642, L691 |
| modified | `web/src/pages/connected/report/leads/foundation/EarningsDebt.tsx` | +66 −55 | L2, L5, removed after L20, L23-24, removed after L26, removed after L30, L40, L47-54, L309-320, removed after L335, L338, removed after L342, removed after L347, removed after L351, removed after L384, L390, L403, L464, removed after L481, L488, L499-502, removed after L531, removed after L551, L560-586, L599, L601, L605, L616, L650 |
| added | `web/src/pages/connected/report/leads/foundation/EarningsDebt.writtenChange.test.tsx` | +68 −0 | L1-68 |
| modified | `web/src/pages/connected/report/leads/foundation/EbitdaBridge.tsx` | +8 −7 | L3-4, L34, L36, L51, L53, L59, L76 |
| modified | `web/src/pages/connected/report/leads/foundation/Foundation.comparison.fidelity.test.tsx` | +41 −154 | L26-37, L46, removed after L49, L58, L62-65, L67-69, L71, L75, removed after L83, L99, removed after L102, removed after L106, L111, removed after L114, L131, L135, L145, L149, L186, removed after L189, L210, removed after L214, L219, removed after L221, L250, removed after L254, L259, removed after L261, L269, L274, removed after L275, removed after L305, L322, L326, L334, removed after L337, L369, removed after L372, L374 |
| modified | `web/src/pages/connected/report/leads/foundation/Foundation.test.tsx` | +25 −27 | L16, removed after L47, L50-51, L63-70, L201, L264-265, L267-268, L303-306, L319-320, L327-328, L335 |
| modified | `web/src/pages/connected/report/leads/foundation/Foundation.tsx` | +10 −19 | L2-3, L10, removed after L14, L62-65, L73, L75, L96 |
| added | `web/src/pages/connected/report/leads/foundation/Gauges.collected.test.ts` | +35 −0 | L1-35 |
| added | `web/src/pages/connected/report/leads/foundation/Gauges.test.tsx` | +40 −0 | L1-40 |
| modified | `web/src/pages/connected/report/leads/foundation/Gauges.tsx` | +202 −65 | L1-2, L4, L6, L9-10, L12-13, L23, L29, L33, L42, L50, L54-66, L87, L89-113, L115-150, L156-222, L225-226, L229, L236-277, removed after L278, L280, L282 |
| modified | `web/src/pages/connected/report/leads/foundation/InterestCover.fidelity.test.tsx` | +11 −38 | removed after L7, L73, removed after L86, L106, L108-114, L188, L194, removed after L196 |
| modified | `web/src/pages/connected/report/leads/foundation/InterestCover.test.tsx` | +23 −12 | L8, L55-57, L90-93, L95, L110-112, L227, L243-247, L291-293, L298, L345 |
| modified | `web/src/pages/connected/report/leads/foundation/InterestCover.tsx` | +14 −8 | L1, L3-4, L178, L184, L186, L200, L213-218, L231 |
| modified | `web/src/pages/connected/report/leads/foundation/Margins.test.tsx` | +80 −4 | L35-38, L41, L74, L93-166 |
| modified | `web/src/pages/connected/report/leads/foundation/Margins.tsx` | +73 −96 | L1-3, L7, L10, L12, L14, L27, L30-35, L44-47, L49, L51-53, L57-77, L89, L93-94, removed after L98, L111-115, removed after L122, L126-127, L138-155, L191, L208 |
| modified | `web/src/pages/connected/report/leads/foundation/Maturity.test.tsx` | +15 −11 | L9, L164-165, L205-206, L217-218, L240-241, L324-325, L341-342, L499-500 |
| modified | `web/src/pages/connected/report/leads/foundation/Maturity.tsx` | +10 −9 | L12-13, L292, L294, L298, L301, L323, L337, L350, L352 |
| modified | `web/src/pages/connected/report/leads/foundation/NetDebt.tsx` | +6 −5 | L5-6, L509, L511, L516, L537 |
| deleted | `web/src/pages/connected/report/leads/foundation/Periods.test.tsx` | +0 −323 | — |
| deleted | `web/src/pages/connected/report/leads/foundation/Periods.tsx` | +0 −407 | — |
| modified | `web/src/pages/connected/report/leads/foundation/Segments.test.tsx` | +11 −10 | L9, L193-197, L229-233 |
| modified | `web/src/pages/connected/report/leads/foundation/Segments.tsx` | +10 −9 | L4-5, L386, L422, L443, L446, L458, L462, L467, L510 |
| added | `web/src/pages/connected/report/leads/foundation/capitalStructure.test.ts` | +189 −0 | L1-189 |
| added | `web/src/pages/connected/report/leads/foundation/cashLadderSteps.test.ts` | +236 −0 | L1-236 |
| modified | `web/src/pages/connected/report/leads/foundation/coverGeometry.ts` | +16 −13 | L1-2, L205-206, L209-210, L212, L216, L219-224, L242, L244 |
| modified | `web/src/pages/connected/report/leads/foundation/earningsDebtGeometry.ts` | +84 −20 | L1-2, L4-5, L62-64, L89-99, L150-151, L154, L165-223, L234-235, L511, L513 |
| added | `web/src/pages/connected/report/leads/foundation/earningsReading.answerKey.test.ts` | +40 −0 | L1-40 |
| added | `web/src/pages/connected/report/leads/foundation/earningsReading.unlistedUnit.test.ts` | +14 −0 | L1-14 |
| modified | `web/src/pages/connected/report/leads/foundation/financialSlots.test.tsx` | +7 −6 | L7, L66, L139, L147, L181-182, L209 |
| modified | `web/src/pages/connected/report/leads/foundation/foundationData.test.ts` | +1 −14 | removed after L40, L567, removed after L1194, removed after L1459 |
| modified | `web/src/pages/connected/report/leads/foundation/foundationData.ts` | +216 −16 | L454-455, L480-484, L488-490, L536-549, L698-762, L767-773, L795-810, L1655-1753, removed after L1833, L1854-1858 |
| added | `web/src/pages/connected/report/leads/foundation/foundationDataReview.test.ts` | +96 −0 | L1-96 |
| modified | `web/src/pages/connected/report/leads/foundation/ladderGeometry.ts` | +64 −10 | L1, L26-29, L46-67, L95, L100, L102-105, L262-283, L289-297 |
| added | `web/src/pages/connected/report/leads/foundation/periodCards.test.tsx` | +156 −0 | L1-156 |
| added | `web/src/pages/connected/report/leads/foundation/periodChips.test.tsx` | +50 −0 | L1-50 |
| added | `web/src/pages/connected/report/leads/foundation/periodKind.tsx` | +255 −0 | L1-255 |
| added | `web/src/pages/connected/report/leads/foundation/periodNav.test.tsx` | +21 −0 | L1-21 |
| added | `web/src/pages/connected/report/leads/foundation/periodsData.test.ts` | +96 −0 | L1-96 |
| modified | `web/src/pages/connected/report/leads/foundation/periodsData.ts` | +7 −7 | L28, L33, L143, L266-268, L270 |
| modified | `web/src/pages/connected/report/leads/foundation/template.test.tsx` | +67 −17 | L7-8, removed after L42, L46, L48-50, L52-54, L66-76, L79, L128, L130-132, L136-144, L146, L149-180 |
| modified | `web/src/pages/connected/report/leads/foundation/template.tsx` | +110 −91 | L1, L6-8, L12-13, L15, removed after L17, L20, L22-27, L42-49, L57-83, L91-137, L140-142, L145-146, L149-150, L153-154, L157, L160, removed after L161, L163, L169, L184 |
| added | `web/src/pages/connected/report/leads/foundation/tiles.answerKey.test.tsx` | +123 −0 | L1-123 |
| added | `web/src/pages/connected/report/leads/instrumentRows.test.ts` | +102 −0 | L1-102 |
| added | `web/src/pages/connected/report/leads/instrumentRows.ts` | +87 −0 | L1-87 |
| added | `web/src/pages/connected/report/leads/kit/FigureTile.emptyLabel.test.tsx` | +25 −0 | L1-25 |
| added | `web/src/pages/connected/report/leads/kit/FigureTile.regionLabel.answerKey.test.tsx` | +42 −0 | L1-42 |
| added | `web/src/pages/connected/report/leads/kit/GapTile.regionLabel.test.tsx` | +25 −0 | L1-25 |
| added | `web/src/pages/connected/report/leads/kit/LeadFrame.notes.answerKey.test.tsx` | +42 −0 | L1-42 |
| added | `web/src/pages/connected/report/leads/kit/LeadFrame.numeric.answerKey.test.tsx` | +43 −0 | L1-43 |
| modified | `web/src/pages/connected/report/leads/kit/LeadFrame.tsx` | +14 −6 | L19, L63, L71-72, L90, L116, L279, L295-299, L340, L365, removed after L415 |
| deleted | `web/src/pages/connected/report/leads/kit/LeadParagraphs.tsx` | +0 −30 | — |
| added | `web/src/pages/connected/report/leads/kit/changes.quarter.property.test.ts` | +135 −0 | L1-135 |
| modified | `web/src/pages/connected/report/leads/kit/changes.test.ts` | +2 −1 | L42-43 |
| modified | `web/src/pages/connected/report/leads/kit/changes.ts` | +31 −10 | L6-8, L94-112, L118, L145-147, L163-165, L177-178 |
| modified | `web/src/pages/connected/report/leads/kit/marks/Dumbbell.tsx` | +33 −4 | L1, L20-21, L101, L139-141, L151-153, L177-182, L205, L219-220, L366-379 |
| added | `web/src/pages/connected/report/leads/kit/quarterCallers.test.tsx` | +196 −0 | L1-196 |
| added | `web/src/pages/connected/report/leads/kit/quarterChange.answerKey.test.ts` | +57 −0 | L1-57 |
| added | `web/src/pages/connected/report/leads/kit/slotContent.test.tsx` | +60 −0 | L1-60 |
| modified | `web/src/pages/connected/report/leads/kit/slotContent.tsx` | +48 −24 | L1-5, L11-19, L22-31, L33, removed after L34, L36-52, L73-78 |
| modified | `web/src/pages/connected/report/leads/kit/tables.test.ts` | +17 −2 | L353-359, L361-369 |
| modified | `web/src/pages/connected/report/leads/kit/tables.ts` | +15 −5 | L2, L5, L190-192, L201-210 |
| added | `web/src/pages/connected/report/leads/kit/unfilledSlots.answerKey.test.ts` | +44 −0 | L1-44 |
| added | `web/src/pages/connected/report/leads/kit/unfilledSlots.ts` | +18 −0 | L1-18 |
| added | `web/src/pages/connected/report/leads/lead.page.tsx` | +36 −0 | L1-36 |
| added | `web/src/pages/connected/report/leads/leadlessProse.test.tsx` | +132 −0 | L1-132 |
| added | `web/src/pages/connected/report/leads/modelLead.button.answerKey.test.tsx` | +17 −0 | L1-17 |
| added | `web/src/pages/connected/report/leads/modelLead.forecastTiles.answerKey.test.tsx` | +50 −0 | L1-50 |
| modified | `web/src/pages/connected/report/leads/modelLead.test.tsx` | +26 −4 | L110, L112-118, L196-208, L404-407, L409 |
| added | `web/src/pages/connected/report/leads/modelLead.tilesEmpty.test.tsx` | +22 −0 | L1-22 |
| modified | `web/src/pages/connected/report/leads/modelLead.tsx` | +130 −7 | L1-10, L13-14, L16, L18, L30-138, L440, L445, L463, L472, L476, L481-482 |
| modified | `web/src/pages/connected/report/leads/parts.test.tsx` | +3 −1 | L668-670 |
| modified | `web/src/pages/connected/report/leads/parts.tsx` | +97 −14 | L2-13, L19, L22, L33, L38-66, L214, L250, L446, L463, L510, L521, L816, L896, L915, L1047-1049, L1074, L1143-1144, L1167, L1291-1327 |
| modified | `web/src/pages/connected/report/leads/peerBenchmark.test.tsx` | +17 −1 | L330-332, L494-507 |
| modified | `web/src/pages/connected/report/leads/peerBenchmark.tsx` | +34 −29 | L5-6, L249-260, L361, L394, L404, L406, L414, L416, L419-423, L425, L437-441, L443, L530-531 |
| modified | `web/src/pages/connected/report/leads/proof.fixture.ts` | +29 −0 | L10-38 |
| added | `web/src/pages/connected/report/leads/rateShockData.test.ts` | +127 −0 | L1-127 |
| added | `web/src/pages/connected/report/leads/rateShockData.ts` | +130 −0 | L1-130 |
| modified | `web/src/pages/connected/report/leads/ratings.fixture.tsx` | +4 −19 | L1-2, L4-5 |
| modified | `web/src/pages/connected/report/leads/recoveryWaterfall.test.tsx` | +3 −2 | L1, L5, L37 |
| modified | `web/src/pages/connected/report/leads/securityComparables.test.tsx` | +8 −6 | L5, L46-47, L274-275, L298, L325, L340 |
| modified | `web/src/pages/connected/report/leads/securityComparables.tsx` | +3 −4 | removed after L9, L11, L414, L478 |
| added | `web/src/pages/connected/report/leads/securityMatrix.answerKey.test.tsx` | +28 −0 | L1-28 |
| added | `web/src/pages/connected/report/leads/securityMatrix.chips.test.tsx` | +64 −0 | L1-64 |
| added | `web/src/pages/connected/report/leads/securityMatrix.target.answerKey.test.tsx` | +24 −0 | L1-24 |
| modified | `web/src/pages/connected/report/leads/securityMatrix.tsx` | +35 −9 | L1, L3, L7-8, L210-219, L228-238, L245, L276, L292, L305-306, L308-311, L321 |
| modified | `web/src/pages/connected/report/leads/shortSnapshot.fidelity.test.tsx` | +6 −3 | L109-112, L176, L207 |
| modified | `web/src/pages/connected/report/leads/shortSnapshot.screens.test.tsx` | +8 −9 | L126, L155, L171, L220-221, L250-251, L280 |
| modified | `web/src/pages/connected/report/leads/shortSnapshot.test.tsx` | +70 −57 | L11, L184-185, L194, L243-245, L248-249, L302-304, L308-309, L311-314, L334-335, L340-341, L350, L357-360, removed after L361, L364, L366-368, L372, L375-376, L388-389, L435-438, L451-452, L460, L462-464, L469, L485, L500, L505-506, L509, L531-533, L594-598, L600-602, L604-606, L609, L614, L634, L640 |
| modified | `web/src/pages/connected/report/leads/shortSnapshot.tsx` | +36 −30 | L1, L3, removed after L4, L6, L8, removed after L35, L49, L51, removed after L55, L60, L71-78, removed after L89, L153, L155, L229, L273, L283, L285, L303-316, L319 |
| modified | `web/src/pages/connected/report/leads/sourceReadiness.test.tsx` | +14 −9 | L18, L401-402, L429, L458-461, L469, L530-531, L545, L561, L572 |
| modified | `web/src/pages/connected/report/leads/sourceReadiness.tsx` | +9 −7 | L6, L8, L153, L169, L232-234, L237, L244 |
| added | `web/src/pages/connected/report/leads/structureCardData.test.ts` | +151 −0 | L1-151 |
| added | `web/src/pages/connected/report/leads/structureCardData.ts` | +173 −0 | L1-173 |
| modified | `web/src/pages/connected/report/leads/types.ts` | +3 −1 | L2, L35-36 |
| modified | `web/src/pages/connected/report/leads/validation.page.test.tsx` | +33 −33 | L6, L24-32, L64, L86, L105-114, L116-118, L121-123, L144-145, L147, L182, L185 |
| added | `web/src/pages/connected/report/leads/validation.targets.test.tsx` | +70 −0 | L1-70 |
| modified | `web/src/pages/connected/report/leads/validation.test.tsx` | +153 −19 | L13, L130-237, L337, L339-340, L450-451, L519-524, L652, L672-674, L782-783, L786-788, L849, L885-907 |
| modified | `web/src/pages/connected/report/leads/validation.tsx` | +139 −79 | L1-4, L8-15, L17, L22, removed after L32, removed after L39, L41, L47, L226, L257, L289-302, L362-368, L403, L424, L434-443, L452, L467, L472-516, L526-536, L539, L544, L549, L555, L580, L587-588, L603, L605, L607, L617, L625, L672, L684, L712-726, L729 |
| added | `web/src/pages/connected/report/leads/validationData.pattern.test.ts` | +20 −0 | L1-20 |
| modified | `web/src/pages/connected/report/leads/validationData.ts` | +31 −14 | L5, removed after L298, L323, L350-377, L388 |
| added | `web/src/pages/connected/report/leverageNotes.test.ts` | +50 −0 | L1-50 |
| added | `web/src/pages/connected/report/leverageNotes.ts` | +53 −0 | L1-53 |
| added | `web/src/pages/connected/report/limitations.answerKey.test.tsx` | +202 −0 | L1-202 |
| added | `web/src/pages/connected/report/moduleSlotRows.ts` | +52 −0 | L1-52 |
| added | `web/src/pages/connected/report/moneySymbolMap.answerKey.test.ts` | +40 −0 | L1-40 |
| modified | `web/src/pages/connected/report/overview/CallRow.tsx` | +25 −103 | L4, removed after L26, L29-30, L84, L93, L146, L151, L170, L191, L234, L271, L333-334, removed after L437, L439-440, L442-444, L482-484, L486-488, L548 |
| modified | `web/src/pages/connected/report/overview/DatesRow.tsx` | +6 −6 | L107, L148, L176, L213-214, L216 |
| modified | `web/src/pages/connected/report/overview/JudgementRow.tsx` | +9 −5 | L1, L56, L93, L116-117, L119-122 |
| added | `web/src/pages/connected/report/overview/LimitsRow.test.tsx` | +37 −0 | L1-37 |
| modified | `web/src/pages/connected/report/overview/LimitsRow.tsx` | +15 −231 | L1-3, L5-6, L9-10, L12-16, L18-20 |
| modified | `web/src/pages/connected/report/overview/OverviewCreditGauges.test.tsx` | +98 −15 | L10-12, L44, L51, L74-82, L123, L125-126, L134-141, removed after L142, L145-214, L265, L273, L275 |
| modified | `web/src/pages/connected/report/overview/OverviewCreditGauges.tsx` | +120 −103 | L1-3, L7, removed after L16, L65-67, L69-77, L84-129, L160-163, L178-179, L182-233 |
| modified | `web/src/pages/connected/report/overview/OverviewPassage.tsx` | +8 −4 | L1, L32, L36-37, L41-44 |
| modified | `web/src/pages/connected/report/overview/StressRow.test.tsx` | +120 −12 | L308-312, L657-660, L680, L685-696, L782-879 |
| modified | `web/src/pages/connected/report/overview/StressRow.tsx` | +9 −6 | removed after L14, L35-36, L51-52, L58, L80-81, L84-85 |
| modified | `web/src/pages/connected/report/overview/StructureRow.test.tsx` | +1 −1 | L396 |
| modified | `web/src/pages/connected/report/overview/StructureRow.tsx` | +1 −1 | L360 |
| modified | `web/src/pages/connected/report/overview/Tile.tsx` | +6 −5 | L47, L93, L118, L154, L168-169 |
| modified | `web/src/pages/connected/report/overview/callRow.review.test.tsx` | +17 −17 | removed after L7, L250, L254-255, L369-370, L375-378, L446-447, L455, L457-459, L470-471 |
| modified | `web/src/pages/connected/report/overview/callRows.test.tsx` | +3 −1 | L169-170, L175 |
| added | `web/src/pages/connected/report/overview/confidenceTile.answerKey.test.tsx` | +148 −0 | L1-148 |
| modified | `web/src/pages/connected/report/overview/creditGaugeData.ts` | +103 −52 | L4-5, L7-12, L15, L18-23, L26-35, L39-55, L60, L62-66, L68, removed after L73, L113-125, L154-155, L157, L209, L212, L216-251 |
| modified | `web/src/pages/connected/report/overview/decision.ts` | +1 −6 | L4, removed after L34 |
| added | `web/src/pages/connected/report/overview/disclosureCue.answerKey.test.tsx` | +175 −0 | L1-175 |
| modified | `web/src/pages/connected/report/overview/downsideLayout.ts` | +68 −4 | L1-3, L6, L29-86, L102, L107-108, L117-119 |
| modified | `web/src/pages/connected/report/overview/drawnFigures.test.ts` | +41 −0 | L75-115 |
| modified | `web/src/pages/connected/report/overview/drawnFigures.ts` | +4 −3 | L9-10, L24, L103 |
| added | `web/src/pages/connected/report/overview/figureParts.gapKey.test.tsx` | +17 −0 | L1-17 |
| modified | `web/src/pages/connected/report/overview/figureParts.tsx` | +11 −6 | L39, L56, L59-64, L84, L94, L113 |
| modified | `web/src/pages/connected/report/overview/figureTile.tsx` | +1 −1 | L33 |
| added | `web/src/pages/connected/report/overview/gaugeChangeReader.test.tsx` | +87 −0 | L1-87 |
| added | `web/src/pages/connected/report/overview/gaugeGapRows.test.ts` | +74 −0 | L1-74 |
| modified | `web/src/pages/connected/report/overview/lowerRows.test.tsx` | +1 −88 | removed after L5, removed after L35, L50, removed after L59, removed after L261 |
| modified | `web/src/pages/connected/report/overview/markLayout.ts` | +6 −1 | L34, L58, L60-63 |
| modified | `web/src/pages/connected/report/overview/marksScale.test.tsx` | +6 −0 | L3, L130-134 |
| added | `web/src/pages/connected/report/overview/oneReader.answerKey.test.tsx` | +91 −0 | L1-91 |
| added | `web/src/pages/connected/report/overview/overviewFixes.answerKey.test.tsx` | +170 −0 | L1-170 |
| modified | `web/src/pages/connected/report/overview/read.ts` | +2 −1 | L1, L138 |
| modified | `web/src/pages/connected/report/overview/stressData.real.test.ts` | +17 −1 | L82-85, L87-99 |
| modified | `web/src/pages/connected/report/overview/stressData.ts` | +7 −2 | L17, L294-299 |
| modified | `web/src/pages/connected/report/overview/tile.test.tsx` | +11 −1 | L34, L72-81 |
| added | `web/src/pages/connected/report/overview/tiles.answerKey.test.tsx` | +82 −0 | L1-82 |
| added | `web/src/pages/connected/report/regionQueries.test.ts` | +33 −0 | L1-33 |
| added | `web/src/pages/connected/report/regionQueries.ts` | +32 −0 | L1-32 |
| modified | `web/src/pages/connected/reportView.earnings.test.tsx` | +1 −1 | L104 |
| modified | `web/src/pages/connected/reportView.test.ts` | +1 −1 | L494 |
| modified | `web/src/pages/connected/reportView.ts` | +1 −1 | L221 |
| added | `web/src/pages/connected/sectorStated.ts` | +8 −0 | L1-8 |
| modified | `web/src/pages/connected/shellFinalAudit.test.tsx` | +55 −114 | L65-70, L75, L77-78, L83-87, L90-91, L93-97, L101-105, L108-116, L118-122, L128-130, L217-221, L223-224, L226, L228, L230, L232-233 |
| added | `web/src/pages/connected/signal.oTen.answerKey.test.ts` | +19 −0 | L1-19 |
| modified | `web/src/pages/connected/signal.test.ts` | +4 −3 | L26-27, L29-30 |
| modified | `web/src/pages/connected/signal.ts` | +30 −55 | L17, removed after L76, L82-94, removed after L100, L109-112, L115-116, L127, L131-132, L134-140 |
| modified | `web/src/pages/connected/start/DocumentsStep.tsx` | +18 −14 | L33, L158, L189, L237-239, L242, L278, L324, L419, L454, L468, L483, L540, L543-545, L566 |
| modified | `web/src/pages/connected/start/ReviewSheet.tsx` | +12 −12 | L147, L171, L216, L369, L447, L466, L550, L798, L831, L865, L882, L920 |
| modified | `web/src/pages/connected/visuals/ChartQualifications.test.tsx` | +20 −11 | L1, removed after L36, L42-52, L75-82 |
| modified | `web/src/pages/connected/visuals/ChartQualifications.tsx` | +24 −8 | L24-46, L51 |
| added | `web/src/pages/connected/visuals/EventAxis.belowRule.test.tsx` | +101 −0 | L1-101 |
| added | `web/src/pages/connected/visuals/EventAxis.minPlot.test.tsx` | +157 −0 | L1-157 |
| modified | `web/src/pages/connected/visuals/EventAxis.tsx` | +75 −17 | L17-18, L49-50, L64-65, L150, L160, L182-201, L224, L230, L233-234, L242-248, L259, L306, L310-316, L327, L330, L337-340, L457, L463, L474, L476, L521, L563, L621, L631, L648, L667-673, L720, L791, L798-799, L838 |
| modified | `web/src/pages/connected/visuals/EventLane.tsx` | +2 −2 | L153, L426 |
| modified | `web/src/pages/connected/visuals/ForecastGrid.tsx` | +1 −1 | L172 |
| added | `web/src/pages/connected/visuals/ForecastPath.labels.test.tsx` | +156 −0 | L1-156 |
| added | `web/src/pages/connected/visuals/ForecastPath.notes.test.tsx` | +97 −0 | L1-97 |
| modified | `web/src/pages/connected/visuals/ForecastPath.test.tsx` | +25 −14 | L54-63, L663-664, L702-714 |
| modified | `web/src/pages/connected/visuals/ForecastPath.tsx` | +143 −44 | L23, L202-219, L735-755, L757, L765, L769, L817-818, L835, L844, L868, L882, L889, L939, L947, L949-954, L956-957, L960-970, L975-1015, L1017, L1020-1022, L1028-1030, L1034, L1038-1040, L1044-1047, L1434, L1443-1447, L1455-1456, L1485, L1512-1518 |
| modified | `web/src/pages/connected/visuals/ForecastStatement.test.tsx` | +3 −3 | L695, L881, L982 |
| modified | `web/src/pages/connected/visuals/ForecastStatement.tsx` | +5 −2 | L168-171, L184 |
| modified | `web/src/pages/connected/visuals/ForecastTable.test.tsx` | +38 −35 | L183-220 |
| modified | `web/src/pages/connected/visuals/ForecastTable.tsx` | +7 −1 | L1, L77-82 |
| modified | `web/src/pages/connected/visuals/LegacyForecast.axes.test.tsx` | +3 −3 | L74-75, L131 |
| modified | `web/src/pages/connected/visuals/LegacyForecast.periods.test.tsx` | +12 −2 | L8-17, L79, L126 |
| modified | `web/src/pages/connected/visuals/LegacyForecast.test.tsx` | +27 −12 | L108, L265, L275, L349-350, L377, L379-380, L396, L463, L528, L534-545, L567-568, L735-736 |
| modified | `web/src/pages/connected/visuals/LegacyForecast.tsx` | +23 −10 | L2, L12-21, L188-190, L194-196, L200, removed after L405, L543-545, L551, L557 |
| modified | `web/src/pages/connected/visuals/LegacyVisuals.test.tsx` | +5 −1 | L33-37 |
| modified | `web/src/pages/connected/visuals/PortfolioLimits.test.tsx` | +6 −3 | L42-47 |
| modified | `web/src/pages/connected/visuals/charts.periodOrder.test.tsx` | +8 −2 | L56-59, L61-64 |
| modified | `web/src/pages/connected/visuals/charts.tsx` | +5 −5 | L20, L132, L219, L292, L557 |
| modified | `web/src/pages/connected/visuals/forecastWritten.ts` | +3 −2 | L1, L63, L69 |
| modified | `web/src/pages/connected/visuals/visualData.test.ts` | +13 −1 | L2, L95-106 |
| modified | `web/src/pages/connected/visuals/visualData.ts` | +19 −1 | L1, L165-170, L176, L234-244 |
| modified | `web/src/pages/library/parts/MetricTile.yearChange.test.tsx` | +9 −9 | L6, L52-58, L60 |
| added | `web/src/pages/library/parts/ModuleNav.jump.test.tsx` | +167 −0 | L1-167 |
| modified | `web/src/pages/library/parts/ModuleNav.tsx` | +46 −29 | removed after L4, L20, L37-38, L341, L453-466, L468-495 |
| modified | `web/src/pages/library/parts/RunFeed.tsx` | +1 −1 | L16 |
| modified | `web/src/pages/library/parts/RunFrame.tsx` | +2 −2 | L89-90 |
| modified | `web/src/pages/library/parts/SourcesSwitch.tsx` | +1 −1 | L43 |
| modified | `web/src/pages/library/parts/StageNav.test.tsx` | +1 −1 | L234 |
| added | `web/src/pages/library/parts/TraceButton.answerKey.test.tsx` | +47 −0 | L1-47 |
| added | `web/src/pages/library/parts/TraceButton.inline.test.tsx` | +33 −0 | L1-33 |
| added | `web/src/pages/library/parts/TraceControl.motion.test.tsx` | +19 −0 | L1-19 |
| modified | `web/src/pages/library/parts/TraceControl.states.test.tsx` | +11 −4 | L19, L30, L38, L41-48 |
| modified | `web/src/pages/library/parts/TraceControl.tsx` | +45 −12 | L1-2, L60-78, L80, L82, L84, L87-88, L120-121, L128-139, L155-156, L166-167, L204 |
| modified | `web/src/pages/model/AnalysisPage.test.tsx` | +8 −2 | L167-168, L170, L174, L221-222, L224, L228 |
| modified | `web/src/pages/model/ForecastPage.test.tsx` | +18 −19 | L4, L165-169, L356-362, L412-416 |
| modified | `web/src/pages/model/PortfolioFitPage.test.tsx` | +13 −14 | L4, L145-149, L231-232, L266-270 |
| modified | `web/src/pages/model/StatementsSections.test.tsx` | +25 −29 | L4, L80-81, L87-91, L234-238, L284-285, L309-313, L337-341 |
| modified | `web/src/pages/model/parts/Banner.tsx` | +1 −1 | L17 |
| modified | `web/src/pages/model/parts/ModelShell.tsx` | +2 −2 | L106, L124 |
| modified | `web/src/pages/model/parts/SectionIndex.tsx` | +1 −1 | L42 |
| modified | `web/src/pages/model/slice/test-fixture.ts` | +13 −0 | L1, L3, L42-52 |
| modified | `web/src/pages/run/activity/Feed.tsx` | +1 −1 | L12 |
| modified | `web/src/pages/run/activity/ModuleSteps.tsx` | +1 −1 | L139 |
| modified | `web/src/pages/run/start/Documents.test.tsx` | +1 −1 | L145 |
| modified | `web/src/pages/run/start/Documents.tsx` | +1 −1 | L30 |
| modified | `web/src/pages/signal/SignalFrame.tsx` | +1 −1 | L158 |
| modified | `web/src/pages/signal/frame.test.tsx` | +2 −2 | L135, L138 |
| modified | `web/src/pages/signal/live/libraryBridge.test.tsx` | +25 −0 | L7, L541-564 |
| modified | `web/src/pages/signal/live/libraryBridge.tsx` | +3 −2 | L11, L377, L424 |
| added | `web/src/shell/NavigationRail.overlay.answerKey.test.tsx` | +65 −0 | L1-65 |
| modified | `web/src/shell/NavigationRail.tsx` | +59 −1 | L12-20, L23, L76-82, L89-90, L97-98, L108-128, L154-155, L157, L165-166, L168, L180, L195-202, L212-213 |
| added | `web/src/shell/theme.test.tsx` | +127 −0 | L1-127 |
| added | `web/src/shell/theme.ts` | +61 −0 | L1-61 |
| added | `web/src/styles/amount-scale.test.ts` | +59 −0 | L1-59 |
| modified | `web/src/styles/clean-sheet-coverage.css` | +21 −198 | L1, removed after L8, removed after L18, L22, L34, removed after L43, L45, removed after L63, L65, L69, L102, L110-116, L121, removed after L124, removed after L128, removed after L133, L135, L155, L164-165, L178, L220, removed after L226, removed after L229 |
| modified | `web/src/styles/clean-sheet-ops.css` | +1 −1 | L58 |
| modified | `web/src/styles/clean-sheet-report.css` | +8 −18 | L40-42, removed after L43, L57, L137, L161, L191, L257 |
| modified | `web/src/styles/clean-sheet-signal.css` | +1 −1 | L123 |
| modified | `web/src/styles/clean-sheet.css` | +52 −21 | L14, L17, L123-125, removed after L128, L131-134, removed after L213, L218, removed after L227, L229-231, L235-238, removed after L241, L245-252, L281-288, L318-333, L336, removed after L366, L475, L481, removed after L483 |
| added | `web/src/styles/designDoc.contract.test.ts` | +51 −0 | L1-51 |
| added | `web/src/styles/report-chip.test.ts` | +27 −0 | L1-27 |
| added | `web/src/styles/theme.contract.test.ts` | +298 −0 | L1-298 |
| modified | `web/src/styles/theme.css` | +494 −15 | L13, L18-20, L22, L31, L64-88, L134-135, L170-173, L298, L315-316, L320, L322, L356-807 |
| modified | `web/src/styles/theme.test.ts` | +490 −2 | L35-45, L99, L318-319, L376-851 |
| added | `web/src/utils/creditColour.answerKey.test.ts` | +39 −0 | L1-39 |
| added | `web/src/utils/creditColour.o25.answerKey.test.ts` | +14 −0 | L1-14 |
| added | `web/src/utils/creditColour.temperatureMark.test.ts` | +28 −0 | L1-28 |
| modified | `web/src/utils/creditColour.test.ts` | +1 −1 | L23 |
| modified | `web/src/utils/creditColour.ts` | +31 −1 | L5, L46-75 |
| added | `web/src/utils/notation.contract.test.ts` | +443 −0 | L1-443 |
| added | `web/src/utils/periodKinds.test.ts` | +86 −0 | L1-86 |
| added | `web/src/utils/periodKinds.ts` | +27 −0 | L1-27 |
