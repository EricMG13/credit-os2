# Changes for the work PC

From `e416383be1a5` (the version the work PC last adapted) to `10aa0b65993b` (2026-12-05T14:02:37Z). 44 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `da2246061` 2026-12-05 docs(work-pc): change pack for e416383be
- `71c0696cb` 2026-12-05 fix(snapshot): integrate Credit Snapshot unit hardening (#422, #423, #426) (Merge pull request #429 from EricMG13/pm/snapshot-units-422-426)
- `2871aa76f` 2026-12-05 fix(inputs,handoff): integrate method, input, and delimiter parsing stack (#361, #371, #383, #396, #406) (Merge pull request #430 from EricMG13/pm/methods-research-361-406)
- `4a436c6ca` 2026-12-05 fix(report): the operating flow asserts no side the handoff does not state (D-WRP1-018) (Merge pull request #400 from EricMG13/ql/fix-medium-operating-flow)
- `10aa0b659` 2026-12-05 fix(forecast): withhold the model of an older forecast block with no scale (D-ORC-302) (Merge pull request #427 from EricMG13/ql/fix-critical-prepin-scale-2)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_vii/inputs/portfolio_export.py` | +4 −2 | L689-692 |
| modified | `src/deploy_workflow/credit_os_catalogue.py` | +12 −1 | L24, L326-335, L535 |
| modified | `src/deploy_workflow/credit_snapshot_formulas.py` | +140 −49 | L128, L136-140, L171, L441-514, L522, L1048, L1099, L1131-1136, L1138-1139, L1142-1146, L1149-1161, L1163, L1165-1166, L1169-1170, L1182, removed after L1189, L1191-1192, L1393-1394, L1398-1410, L1431-1437 |
| modified | `src/deploy_workflow/credit_snapshot_workbook.py` | +296 −26 | L41, L54, L58, L655-658, L663-672, L889-1092, L1372-1404, L1406-1410, L1412-1426, L2581-2596, L2603, L2622, L3209, L3228, L3281, L3303 |
| modified | `src/deploy_workflow/handoff_delivery.py` | +7 −0 | L974-976, L978-981 |
| modified | `src/deploy_workflow/library_index.py` | +42 −2 | L222-254, L256-258, L296-298, L300, L939, L941 |
| modified | `src/deploy_workflow/method_scripts.py` | +39 −8 | L352-379, L381, L517, L815-819, L822, L923-925 |
| modified | `src/deploy_workflow/method_scripts_cp1.py` | +35 −2 | L143-150, L228-248, L252-254, L258, L267-268 |
| modified | `src/deploy_workflow/method_scripts_cp1b.py` | +1 −1 | L310 |
| modified | `src/deploy_workflow/method_scripts_cp1c.py` | +73 −29 | L13, L772-788, L969, L1193, L1195, L1239, L1249, L1270-1272, L1278, L1284-1286, L1292, L1296-1302, L1381, L1385, L1407, L1479-1480, L1484-1512, L1647 |
| modified | `src/deploy_workflow/method_scripts_cp3.py` | +3 −1 | L56, L278-279 |
| modified | `src/deploy_workflow/method_scripts_cp3_ev.py` | +4 −4 | L427, L494, L653-654 |
| modified | `src/deploy_workflow/method_scripts_cp3d.py` | +32 −22 | L333-334, L1341-1343, L1345, L1348-1351, L1353-1354, L1545, L1557, L1646-1647, L1651-1653, L1655, L1879-1890 |
| modified | `src/deploy_workflow/model/handoff.py` | +175 −16 | L1148, L1159, L1166-1168, L1174-1180, L1195-1199, L1689-1726, L1731-1750, L1781-1783, L1786, L1791-1855, L1879-1880, L1890-1899, L1910, L1916-1930, L1946-1948 |
| modified | `src/deploy_workflow/owners/cpos.py` | +13 −0 | L77, L1188, L1234-1235, L1370-1378 |
| modified | `src/deploy_workflow/owners/cpos_forecast.py` | +14 −0 | L584-597 |
| modified | `src/deploy_workflow/research/weblookup.py` | +18 −0 | L767-783, L1105 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/quality_loop/test_f_eng1_010.py` | +44 −0 | L1-44 |
| added | `tests/quality_loop/test_f_joined_figure.py` | +293 −0 | L1-293 |
| added | `tests/quality_loop/test_f_mod3_010.py` | +64 −0 | L1-64 |
| added | `tests/quality_loop/test_f_mod3_010_retained.py` | +74 −0 | L1-74 |
| added | `tests/quality_loop/test_f_mod3_016.py` | +63 −0 | L1-63 |
| added | `tests/quality_loop/test_f_mod3_017.py` | +33 −0 | L1-33 |
| added | `tests/quality_loop/test_f_mod3_019.py` | +114 −0 | L1-114 |
| added | `tests/quality_loop/test_f_mod3_023.py` | +49 −0 | L1-49 |
| added | `tests/quality_loop/test_f_mod3_027.py` | +52 −0 | L1-52 |
| added | `tests/quality_loop/test_f_mrs_020.py` | +149 −0 | L1-149 |
| added | `tests/quality_loop/test_f_mrs_020_grouping.py` | +86 −0 | L1-86 |
| added | `tests/quality_loop/test_f_mrs_020_search_address.py` | +127 −0 | L1-127 |
| modified | `tests/test_cpdr_websearch.py` | +1 −1 | L699 |
| added | `tests/test_cpos_unscaled_forecast.py` | +292 −0 | L1-292 |
| added | `tests/test_credit_snapshot_cash_unit.py` | +79 −0 | L1-79 |
| added | `tests/test_credit_snapshot_debt_units.py` | +584 −0 | L1-584 |
| modified | `tests/test_credit_snapshot_formulas.py` | +1 −1 | L1078 |
| modified | `tests/test_credit_snapshot_statement_units.py` | +221 −1 | L7-8, L13, L117-334 |
| modified | `tests/test_portfolio_export_review.py` | +1 −1 | L352 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/components/path/CreditFlow.module.css` | +5 −15 | L28-30, removed after L31, L35-36 |
| modified | `web/src/components/path/CreditFlow.tsx` | +8 −15 | L18-20, L22, L25, L35, removed after L48, removed after L49, removed after L51, removed after L52, L56-57 |
| modified | `web/src/pages/KitTransDigm.tsx` | +3 −5 | L28, removed after L29, L134, L140 |
| modified | `web/src/pages/connected/report/leads/BusinessOperating.tsx` | +12 −11 | L12, L23-33 |
| modified | `web/src/pages/connected/report/leads/businessOperatingData.ts` | +9 −22 | removed after L4, L11-15, L17, L35-36, L48 |
| added | `web/src/pages/connected/report/leads/cp1a.ql-F-WRP1-026.test.tsx` | +114 −0 | L1-114 |
| modified | `web/src/pages/connected/report/leads/cp1a.test.tsx` | +7 −7 | L565-568, L570, L572-573 |
| modified | `web/src/pages/kitTransDigmData.ts` | +1 −4 | L7, removed after L15 |
