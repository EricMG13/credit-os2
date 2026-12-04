# Changes for the work PC

From `0f2c3994da0e` (the version the work PC last adapted) to `ed65fa000212` (2026-12-03T15:18:48Z). 299 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `86ac2e524` 2026-12-03 docs(work-pc): change pack for 0f2c3994d
- `ed65fa000` 2026-12-03 sweep(integration): swarm loop sweep fixes, cross-section fixes and Low batch (merge last) (Merge pull request #345 from EricMG13/claude/sweep-integration)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +39 −14 | L7-45, removed after L987 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_vii/audit_basis.py` | +26 −1 | L9, L11, L16-39 |
| modified | `src/deploy_vii/business_context.py` | +130 −18 | L30-31, L53, L434, L460-509, removed after L552, L558-561, L636-653, L672, L676, L1160-1161, L1163-1164, L1178-1225 |
| modified | `src/deploy_vii/canonical_audit.py` | +10 −4 | L12, L41-46, L407, L425, L464 |
| modified | `src/deploy_vii/canonical_gaps.py` | +150 −96 | L7, L23, L69-85, L87, L126-149, L154, L156-160, L171, L178-179, L184, L196-197, L199-200, L204-211, L220-227, L242-249, L262-274, L277-278, L288-298, L301-310, L320-327, L332-336, L345-351, L353-354, L356, L373, L375-376, L511-516 |
| modified | `src/deploy_vii/canonical_kpis.py` | +2 −3 | L30, L413 |
| modified | `src/deploy_vii/canonical_tables.py` | +31 −36 | L31, L155, L160, L167-173, L194-197, L227, L264, L296, L369, L484, L571, L662, L696, L714, L734, L753, L776, L839, L893-895, L902 |
| modified | `src/deploy_vii/cash_bridge.py` | +1 −5 | L120 |
| modified | `src/deploy_vii/cp1_workflow.py` | +2 −2 | L44, L72 |
| modified | `src/deploy_vii/cp2_synthesis.py` | +7 −35 | L38, L50, L54, L58, L342, removed after L399, L471, L566, removed after L576 |
| modified | `src/deploy_vii/cp3_relative_value.py` | +31 −72 | L48, L65, L71, L74, L76, L118, L212-213, L436, removed after L882, L1061-1063, removed after L1068, L1257, L1356, removed after L1372, L1497-1509, L1517, L1519, L1584-1585 |
| modified | `src/deploy_vii/cp4_legal.py` | +101 −41 | L31, L42, L51, L399, L417, L593-597, L603, L609, L614-681, L685-686, L688-689, L692, L698-700, L702, L726, L777, L851, L855, L861, L863-868, L1023, removed after L1035 |
| modified | `src/deploy_vii/cp6_committee.py` | +10 −37 | L50, L62, L67, L70, L72, L240, L246, L613, removed after L679, L853, L963, removed after L973 |
| modified | `src/deploy_vii/expense_composition.py` | +9 −6 | L32, L50-54, L56-58 |
| modified | `src/deploy_vii/financial_adapter.py` | +6 −13 | L26, L41, L100, L110, L305, L354 |
| modified | `src/deploy_vii/financial_contracts.py` | +78 −6 | L7, L14, L17, L36-39, L54-120, L353-355, L652 |
| modified | `src/deploy_vii/financial_model.py` | +2 −3 | L26, L272 |
| modified | `src/deploy_vii/financial_periods.py` | +2 −3 | L22, L330 |
| modified | `src/deploy_vii/financial_reconciliation.py` | +20 −31 | L16, L21, L32, L37, L134, L360, L812, L820, L855-866 |
| modified | `src/deploy_vii/financial_series.py` | +2 −1 | L26, L508 |
| modified | `src/deploy_vii/financial_validation.py` | +90 −13 | L6, L57-82, L159-160, L172-176, L200-204, L233-238, L251-256, L275-279, L300-304, L338-356, L360-367, L369-370 |
| modified | `src/deploy_vii/live/schema.py` | +48 −27 | L54, L60, L195-200, L203, L735, L739-740, L767, L781, L785-786, L800-806, L811-812, L816, L838-843, L851, L861-863, L867-870, L872-873, L875, L880-881, L895-897 |
| modified | `src/deploy_vii/live/submission.py` | +10 −5 | L108-113, L546, L903-904, L1327 |
| modified | `src/deploy_vii/methods/cp2h.md` | +1 −1 | L24 |
| modified | `src/deploy_vii/model/_cells.py` | +9 −2 | L41-42, L122-128 |
| modified | `src/deploy_vii/model/dates.py` | +3 −1 | L5, L8, L30 |
| modified | `src/deploy_vii/model/debt.py` | +4 −4 | L37, removed after L67, L105, L114, L295 |
| modified | `src/deploy_vii/model/history.py` | +9 −8 | L83, removed after L203, L288, L324, L402, L409, L501, L549-550, L575 |
| modified | `src/deploy_vii/model/registers.py` | +0 −1 | removed after L63 |
| modified | `src/deploy_vii/model/statements.py` | +4 −5 | L64, L206, L227, L246 |
| modified | `src/deploy_vii/model_interface.py` | +36 −28 | L10, L26, L29, L202, L228-234, L242-244, L252, L255-257, L262-263, L296, L311, L358-363, L400, L528, L539, L600, L614-617 |
| modified | `src/deploy_vii/model_readiness.py` | +6 −10 | L11, L383, L417-420 |
| modified | `src/deploy_vii/period_reconciliation.py` | +6 −17 | L11, L14, L41, L408, L554, L587 |
| modified | `src/deploy_vii/statement_extract.py` | +26 −6 | L46-51, L113-116, L437-446, L452-457 |
| modified | `src/deploy_vii/statement_history.py` | +2 −2 | L30, L364 |
| modified | `src/deploy_vii/statement_output.py` | +8 −12 | L18, L21, L103, L184, L198-201 |
| modified | `src/deploy_vii/statement_validation.py` | +61 −45 | L12-13, L163-170, L172-193, L240-261, L434, L449, L547-551 |
| modified | `src/deploy_workflow/changes.py` | +13 −21 | removed after L109, removed after L110, L114, L123, L329, removed after L524, L531, L535-537, L581, L684, L734-735, L834, L842 |
| modified | `src/deploy_workflow/changes_check.py` | +17 −14 | L86, L317-319, L651, L1495-1496, L1502-1507, L1659, L1708, L1722, L1827 |
| modified | `src/deploy_workflow/credit_os/cashflow.py` | +70 −9 | L15, L170, L172-187, L373-377, L379-380, L456-460, L462-497, L638, L643-644, L647 |
| modified | `src/deploy_workflow/credit_os/evidence.py` | +28 −4 | L45-46, L109-119, L123-126, L148, L297-298, L311-312, L332-337 |
| modified | `src/deploy_workflow/credit_os/handoff_fields.py` | +13 −2 | L131-133, L294-303 |
| modified | `src/deploy_workflow/credit_os/source.py` | +4 −1 | L14, L121-123 |
| modified | `src/deploy_workflow/credit_os_catalogue.py` | +3 −8 | L31-32, removed after L72, L339, removed after L486 |
| modified | `src/deploy_workflow/credit_os_chips.py` | +35 −8 | removed after L36, L345-361, L394, L501, L546-549, L607-611, L613-615, L618-619, L742, L783 |
| modified | `src/deploy_workflow/financial_workflow.py` | +10 −1 | L11, L1799, L2669, L2724-2730 |
| modified | `src/deploy_workflow/handoff_delivery.py` | +116 −83 | L18, L20, L42, L94-109, L193-197, L236-237, L260, L268, L521-587, L694, L697, L760, L795-803, L815-816, L818, removed after L822, L824, L847, L849, L960-961, removed after L967, L969 |
| modified | `src/deploy_workflow/library_index.py` | +28 −14 | L38, L320-321, L326, L410, L417-418, L425-432, L446-447, L606-615, L627 |
| modified | `src/deploy_workflow/markdown_delivery.py` | +33 −42 | removed after L32, L56, L65, L70, L72, L74-87, removed after L110, L115, removed after L302, L304, L529-532, removed after L721, removed after L735, L773, L776, L791, L810-811, removed after L962, removed after L1085, L1088, removed after L1100, L1392-1393, removed after L1402, L1404 |
| modified | `src/deploy_workflow/model_handoff_delivery.py` | +94 −47 | L32, removed after L36, L38, L49-50, L52, L65, L138-141, L151-153, removed after L191, L208, L294-295, L299-300, L308-310, L368, removed after L424, L496, L513-516, L524, L630, L848, L1146, L1150-1154, L1158, L1165-1168, L1181, L1186-1199, L1267-1302, L1409-1410 |
| modified | `src/deploy_workflow/owners/cp1c.py` | +13 −2 | L158-161, L373-374, L378-384 |
| modified | `src/deploy_workflow/owners/cp1d.py` | +11 −25 | L67, L79-81, removed after L87, removed after L96, removed after L271, L413-414, L416, L495-497, L505, removed after L2630, removed after L2646 |
| modified | `src/deploy_workflow/owners/cp2a.py` | +98 −49 | L26, L62, L64, L73-74, L91, L629-630, L821-824, L887, removed after L893, removed after L895, L899, L919, L942, L1216, removed after L1217, removed after L1239, L1243, L1377-1378, L1466, removed after L1480, removed after L1482, L1561, L1565, L1618-1621, L1651, L1718-1745, L1751-1752, L1761-1766, L1799-1812, L1814, L1816, L1821-1823, L1825, L1829-1837, L1841-1842, L1860-1861, L1899 |
| modified | `src/deploy_workflow/owners/cp2d.py` | +53 −105 | removed after L19, removed after L56, L58, L67-69, L74, L83, removed after L408, L429, L462, L491, L497, L518, L561, L670-681, L691, L850, L855, L857-858, L926, removed after L1059, removed after L1128, removed after L1143, L1148, removed after L1157, removed after L1167, L1172, removed after L1177, L1185, removed after L1196, L1218, L1541, L1579, removed after L1799, L1964, L1968, L1972, L2009, L2075, L2085, L2095, L2209, L2327, L2368, L2372, L2497, L2499, L2744, L2835, L2884-2885 |
| modified | `src/deploy_workflow/owners/cp2e.py` | +21 −24 | L44, L56, L58, removed after L184, removed after L193, removed after L264, removed after L328, L714-717, L969-970, L1009, L1397-1405, L2022, L2089 |
| modified | `src/deploy_workflow/owners/cp2g.py` | +21 −6 | L38, L263-264, L837, L843, L1891-1898, L1961, L2044, L2061, L2063-2067 |
| modified | `src/deploy_workflow/owners/cp2h.py` | +21 −6 | L43, L188, L191-194, L277-280, L298-303, L312-314, L1781, L1786 |
| modified | `src/deploy_workflow/owners/cp3c.py` | +45 −38 | L232-260, L285, L1176, L1809-1820, L1860, L1868 |
| modified | `src/deploy_workflow/owners/cp3d.py` | +32 −30 | removed after L71, L910-913, L916, L920, L923-930, L934, L937, L940-942, L945-951, L953, removed after L1630, L2467-2471 |
| modified | `src/deploy_workflow/owners/cp4.py` | +1 −1 | L55 |
| modified | `src/deploy_workflow/owners/cp4c.py` | +248 −170 | L440-453, L468-469, L510-511, L741-747, L754, L756, removed after L757, L774-775, L1186-1213, L1238, L1295, L1974, L2057, L2068, L2129-2161, removed after L2163, L2225, L2365-2366, L2370-2376, L2378, L2380-2383, L2385-2390, L2392-2443, L2445-2521, L3347-3349 |
| modified | `src/deploy_workflow/owners/cp8.py` | +158 −59 | L69-79, L154-162, L365-373, L456-507, L510-511, L516-517, L522-523, L535, L537-538, L540, L542, L544-545, L548-551, L553, L557-563, L583-585, L652-664, L706-707, L748-753, L848, removed after L896, L899-908, L911, L914-916, L918, L920, L922, L928-929, L2088, L2093, L2217-2218, L2376-2379 |
| modified | `src/deploy_workflow/owners/cpl10.py` | +18 −58 | removed after L52, L54, L66-68, L101, L362, removed after L618, removed after L649, L674-678, L743, L764, L1135, removed after L1300, L1385, L1519, L1568-1569 |
| modified | `src/deploy_workflow/owners/cpos_cp1_check.py` | +20 −1 | L1148-1162, removed after L1165, L1172-1176 |
| modified | `src/deploy_workflow/owners/cpos_forecast.py` | +71 −30 | L286-290, L293, L386, L388, L390, L411-413, L431, L509, L515, L532-542, L551, L657-663, L679-681, L685, L687, L856-866, L882, L911, removed after L913, L1227-1230, L1236-1243, L1291-1294, L1366, L1369, L1379 |
| modified | `src/deploy_workflow/owners/cpos_periods.py` | +14 −11 | L24, L1006-1016, L1022-1023 |
| modified | `src/deploy_workflow/owners/period_basis.py` | +9 −0 | L12, L40-47 |
| modified | `src/deploy_workflow/owners/valuation_basis.py` | +24 −18 | removed after L7, L15, L89, L175-178, L224, L228, L233, L238-241, L244-247, L279-282, L316, L328, L330 |
| modified | `src/deploy_workflow/reader_summary.py` | +10 −5 | L13-18, L37-38, L40, L45 |
| modified | `src/deploy_workflow/research/brief.py` | +6 −6 | L25, L81, L84, L86-88 |
| modified | `src/deploy_workflow/research/contracts.py` | +17 −0 | L5, L9, L221-235 |
| modified | `src/deploy_workflow/research/evidence.py` | +0 −64 | removed after L185, removed after L191 |
| modified | `src/deploy_workflow/research/intake.py` | +73 −61 | L23-28, removed after L31, removed after L80, L105-107, L116-122, L284-295, L297, L299, L302, L306, L354-378, L383-384, L390, L394, L396, L403-404, removed after L405, L407, L418, L427, L431, L434, L459-461, L470 |
| modified | `src/deploy_workflow/research/pdf_extract.py` | +8 −16 | removed after L34, L149, L287-288, L336, L339, removed after L342, L364, L366, L389 |
| modified | `src/deploy_workflow/research/peers.py` | +33 −21 | L35, L88-89, L193-196, L207, L281, L287-289, L365, L367, L381-383, L385, L388, L400-402, L404, L408, L423, L427, L430, L432, L448-450, L452, L458 |
| modified | `src/deploy_workflow/research/plan.py` | +2 −17 | removed after L6, L16, removed after L245, L247, removed after L550 |
| modified | `src/deploy_workflow/research/review.py` | +3 −4 | L25, removed after L30, L142, L333 |
| modified | `src/deploy_workflow/research/steps.py` | +3 −2 | L28-29, L134 |
| modified | `src/deploy_workflow/research/tables.py` | +7 −0 | L179-185 |
| modified | `src/deploy_workflow/research/webfetch.py` | +0 −3 | removed after L89 |
| modified | `src/deploy_workflow/research/weblookup.py` | +0 −3 | removed after L1973 |
| modified | `src/deploy_workflow/signal/ai_call.py` | +2 −2 | L151, L320 |
| modified | `src/deploy_workflow/signal/ai_ledger.py` | +3 −1 | L69, L483, L491 |
| modified | `src/deploy_workflow/signal/ai_pass.py` | +1 −1 | L48 |
| modified | `src/deploy_workflow/signal/ai_run.py` | +1 −2 | L17, removed after L18 |
| modified | `src/deploy_workflow/signal/cli.py` | +3 −1 | removed after L25, L28-30 |
| modified | `src/deploy_workflow/signal/digests.py` | +8 −10 | removed after L1251, L1253-1260 |
| modified | `src/deploy_workflow/signal/feeds.py` | +3 −1 | L19-20, L298 |
| modified | `src/deploy_workflow/signal/feedview.py` | +50 −30 | L47, L201-205, L218-238, L252, L263, L307-308, L519-520, L524-529, L531-533, L535-542 |
| modified | `src/deploy_workflow/signal/fetch.py` | +40 −13 | L51, removed after L62, L82, removed after L167, L202, L233, L312-336, L372-380, L434, L460 |
| modified | `src/deploy_workflow/signal/filings.py` | +1 −1 | L49 |
| modified | `src/deploy_workflow/signal/group_view.py` | +21 −15 | L139-146, L234, L275, L284, L570, L593, L595, L597, removed after L686, L688, L727, L880-882, L885 |
| modified | `src/deploy_workflow/signal/identity.py` | +5 −1 | L12, L28-29, L35-36 |
| modified | `src/deploy_workflow/signal/ingest.py` | +9 −3 | L115-118, L122-126 |
| modified | `src/deploy_workflow/signal/issuers.py` | +14 −1 | L61, L315-326, L331 |
| modified | `src/deploy_workflow/signal/logos.py` | +10 −1 | L270-277, L282, L284 |
| modified | `src/deploy_workflow/signal/market.py` | +9 −4 | L394, L404, L841-844, L855, L896, L940 |
| modified | `src/deploy_workflow/signal/notif.py` | +2 −1 | L9-10 |
| modified | `src/deploy_workflow/signal/snapshot.py` | +7 −2 | L230, L241-243, L437, L507, L521 |
| modified | `src/deploy_workflow/signal/texts.py` | +9 −1 | L1, L13, L22, L27, L116-120 |
| modified | `src/deploy_workflow/signal/threads.py` | +19 −7 | L56, L106-114, L317-322, L325-327 |
| modified | `src/deploy_workflow/update_library.py` | +4 −6 | L41-42, L402, L541, removed after L542 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_sweep_integration_low_carrying.py` | +69 −0 | L1-69 |
| added | `tests/test_sweep_integration_low_cp8_on_page.py` | +26 −0 | L1-26 |
| added | `tests/test_sweep_integration_low_cp8_signed_note.py` | +41 −0 | L1-41 |
| added | `tests/test_sweep_integration_low_exact_zero.py` | +44 −0 | L1-44 |
| added | `tests/test_sweep_integration_low_gateway_id_items.py` | +112 −0 | L1-112 |
| added | `tests/test_sweep_integration_low_policy_duplicate_key.py` | +59 −0 | L1-59 |
| added | `tests/test_sweep_integration_p04_q04_q05.py` | +41 −0 | L1-41 |
| added | `tests/test_sweep_integration_p04_q27.py` | +223 −0 | L1-223 |
| added | `tests/test_sweep_integration_p04_q29.py` | +87 −0 | L1-87 |
| added | `tests/test_sweep_integration_p10_r11.py` | +145 −0 | L1-145 |
| added | `tests/test_sweep_integration_p16_q29.py` | +68 −0 | L1-68 |
| added | `tests/test_sweep_integration_t1_q38.py` | +75 −0 | L1-75 |
| added | `tests/test_sweep_integration_t1_q41.py` | +94 −0 | L1-94 |
| added | `tests/test_sweep_integration_t1_q42.py` | +86 −0 | L1-86 |
| added | `tests/test_sweep_integration_v2_q36.py` | +135 −0 | L1-135 |
| added | `tests/test_sweep_integration_v2_q36_round1.py` | +197 −0 | L1-197 |
| added | `tests/test_sweep_integration_v4_q04.py` | +21 −0 | L1-21 |
| added | `tests/test_sweep_integration_v5_q04.py` | +55 −0 | L1-55 |
| added | `tests/test_sweep_p02_basis_unit_clause.py` | +22 −0 | L1-22 |
| added | `tests/test_sweep_p02_cp1d_structure.py` | +30 −0 | L1-30 |
| added | `tests/test_sweep_p02_forecast_keys.py` | +75 −0 | L1-75 |
| added | `tests/test_sweep_p02_forecast_nesting.py` | +19 −0 | L1-19 |
| added | `tests/test_sweep_p02_forecast_parse_once.py` | +74 −0 | L1-74 |
| added | `tests/test_sweep_p02_named_operands.py` | +50 −0 | L1-50 |
| added | `tests/test_sweep_p02_peer_basis.py` | +54 −0 | L1-54 |
| added | `tests/test_sweep_p02_peer_basis_closed.py` | +84 −0 | L1-84 |
| added | `tests/test_sweep_p02_peer_basis_wording.py` | +86 −0 | L1-86 |
| added | `tests/test_sweep_p02_statement_units.py` | +77 −0 | L1-77 |
| added | `tests/test_sweep_p03_context_refused.py` | +17 −0 | L1-17 |
| added | `tests/test_sweep_p03_cpl10_copied_cell.py` | +28 −0 | L1-28 |
| added | `tests/test_sweep_p03_currency_default.py` | +45 −0 | L1-45 |
| added | `tests/test_sweep_p03_e501_code_lines.py` | +26 −0 | L1-26 |
| added | `tests/test_sweep_p03_horizon.py` | +32 −0 | L1-32 |
| added | `tests/test_sweep_p03_issue_clip.py` | +32 −0 | L1-32 |
| added | `tests/test_sweep_p03_millions_scale.py` | +27 −0 | L1-27 |
| added | `tests/test_sweep_p03_module_builder.py` | +82 −0 | L1-82 |
| added | `tests/test_sweep_p03_month_arithmetic.py` | +71 −0 | L1-71 |
| added | `tests/test_sweep_p03_required_params.py` | +56 −0 | L1-56 |
| added | `tests/test_sweep_p03_submit_guard.py` | +189 −0 | L1-189 |
| added | `tests/test_sweep_p03_valuation_basis.py` | +53 −0 | L1-53 |
| added | `tests/test_sweep_p03_write_only_fields.py` | +55 −0 | L1-55 |
| added | `tests/test_sweep_p04_cp2g_break_boundaries.py` | +27 −0 | L1-27 |
| added | `tests/test_sweep_p04_cp2g_negative_cash.py` | +121 −0 | L1-121 |
| added | `tests/test_sweep_p04_cp2g_outflows.py` | +41 −0 | L1-41 |
| added | `tests/test_sweep_p04_cp2g_repayment_boundary.py` | +55 −0 | L1-55 |
| added | `tests/test_sweep_p04_cp2g_stale_new_input.py` | +26 −0 | L1-26 |
| added | `tests/test_sweep_p04_cp2g_trajectory_cells.py` | +105 −0 | L1-105 |
| added | `tests/test_sweep_p04_cp2h_headroom_compose.py` | +140 −0 | L1-140 |
| added | `tests/test_sweep_p04_cp2h_threshold_bound.py` | +34 −0 | L1-34 |
| added | `tests/test_sweep_p04_cp8_breached.py` | +28 −0 | L1-28 |
| added | `tests/test_sweep_p04_cp8_derive_checker.py` | +223 −0 | L1-223 |
| added | `tests/test_sweep_p04_cp8_gap_fields.py` | +82 −0 | L1-82 |
| added | `tests/test_sweep_p04_cp8_observation.py` | +80 −0 | L1-80 |
| added | `tests/test_sweep_p04_cp8_prohibited.py` | +36 −0 | L1-36 |
| added | `tests/test_sweep_p04_cp8_text_single_reading.py` | +57 −0 | L1-57 |
| added | `tests/test_sweep_p04_cp8_thesis_optional.py` | +28 −0 | L1-28 |
| added | `tests/test_sweep_p04_cp8_without_cf_work.py` | +42 −0 | L1-42 |
| added | `tests/test_sweep_p04_first_year_unknown.py` | +32 −0 | L1-32 |
| added | `tests/test_sweep_p05_cp3c.py` | +151 −0 | L1-151 |
| added | `tests/test_sweep_p05_cp3d.py` | +27 −0 | L1-27 |
| added | `tests/test_sweep_p05_cp4.py` | +48 −0 | L1-48 |
| added | `tests/test_sweep_p05_cp4c.py` | +336 −0 | L1-336 |
| added | `tests/test_sweep_p05_r01_dead_members.py` | +9 −0 | L1-9 |
| added | `tests/test_sweep_p05_r02_cp4c_structure.py` | +201 −0 | L1-201 |
| added | `tests/test_sweep_p05_r03_cp3c_structure.py` | +177 −0 | L1-177 |
| added | `tests/test_sweep_p05_r04_cp3d_structure.py` | +222 −0 | L1-222 |
| added | `tests/test_sweep_p09_build_model_shape.py` | +17 −0 | L1-17 |
| added | `tests/test_sweep_p09_cells.py` | +21 −0 | L1-21 |
| added | `tests/test_sweep_p09_checked_bytes.py` | +28 −0 | L1-28 |
| added | `tests/test_sweep_p09_chips_unknown_key.py` | +56 −0 | L1-56 |
| added | `tests/test_sweep_p09_comment_opener.py` | +32 −0 | L1-32 |
| added | `tests/test_sweep_p09_cp8_counted.py` | +73 −0 | L1-73 |
| added | `tests/test_sweep_p09_crlf_lines.py` | +16 −0 | L1-16 |
| added | `tests/test_sweep_p09_import_homes.py` | +50 −0 | L1-50 |
| added | `tests/test_sweep_p09_json_depth.py` | +79 −0 | L1-79 |
| added | `tests/test_sweep_p09_ltm.py` | +32 −0 | L1-32 |
| added | `tests/test_sweep_p09_mapped_module_shape.py` | +18 −0 | L1-18 |
| added | `tests/test_sweep_p09_model_inputs.py` | +50 −0 | L1-50 |
| added | `tests/test_sweep_p09_quote_span.py` | +23 −0 | L1-23 |
| added | `tests/test_sweep_p09_receipt.py` | +61 −0 | L1-61 |
| added | `tests/test_sweep_p09_required_params.py` | +26 −0 | L1-26 |
| added | `tests/test_sweep_p09_shared_patterns.py` | +23 −0 | L1-23 |
| added | `tests/test_sweep_p09_source_decimal.py` | +23 −0 | L1-23 |
| added | `tests/test_sweep_p09_source_text.py` | +107 −0 | L1-107 |
| added | `tests/test_sweep_p09_spend_overflow.py` | +37 −0 | L1-37 |
| added | `tests/test_sweep_p09_upstream_chips.py` | +8 −0 | L1-8 |
| added | `tests/test_sweep_p09_view_bytes.py` | +47 −0 | L1-47 |
| added | `tests/test_sweep_p09_whole_file_gate.py` | +22 −0 | L1-22 |
| added | `tests/test_sweep_p09_workflow_run.py` | +19 −0 | L1-19 |
| added | `tests/test_sweep_p10_carrying.py` | +108 −0 | L1-108 |
| added | `tests/test_sweep_p10_cell_strings.py` | +56 −0 | L1-56 |
| added | `tests/test_sweep_p10_earnings_delta.py` | +151 −0 | L1-151 |
| added | `tests/test_sweep_p10_evidence_depth.py` | +23 −0 | L1-23 |
| added | `tests/test_sweep_p10_evidence_fifo.py` | +39 −0 | L1-39 |
| added | `tests/test_sweep_p10_evidence_links.py` | +36 −0 | L1-36 |
| added | `tests/test_sweep_p10_minus_negatives.py` | +37 −0 | L1-37 |
| added | `tests/test_sweep_p10_model_dir.py` | +15 −0 | L1-15 |
| added | `tests/test_sweep_p10_period_charts.py` | +56 −0 | L1-56 |
| added | `tests/test_sweep_p10_plain_amount.py` | +41 −0 | L1-41 |
| added | `tests/test_sweep_p10_stated_gap.py` | +37 −0 | L1-37 |
| added | `tests/test_sweep_p10_transport.py` | +23 −0 | L1-23 |
| added | `tests/test_sweep_p13_anchors.py` | +109 −0 | L1-109 |
| added | `tests/test_sweep_p13_brief_lock.py` | +112 −0 | L1-112 |
| added | `tests/test_sweep_p13_cutoff_reserved.py` | +68 −0 | L1-68 |
| added | `tests/test_sweep_p13_dead_code.py` | +63 −0 | L1-63 |
| added | `tests/test_sweep_p13_dossier.py` | +130 −0 | L1-130 |
| added | `tests/test_sweep_p13_fetch_guards.py` | +126 −0 | L1-126 |
| added | `tests/test_sweep_p13_intake_refactor.py` | +32 −0 | L1-32 |
| added | `tests/test_sweep_p13_peer_amount.py` | +65 −0 | L1-65 |
| added | `tests/test_sweep_p13_peer_basis.py` | +107 −0 | L1-107 |
| added | `tests/test_sweep_p13_peers.py` | +105 −0 | L1-105 |
| added | `tests/test_sweep_p13_refactor_shared.py` | +71 −0 | L1-71 |
| added | `tests/test_sweep_p13_review.py` | +129 −0 | L1-129 |
| added | `tests/test_sweep_p13_tables_view.py` | +79 −0 | L1-79 |
| added | `tests/test_sweep_p15_digest_handlers.py` | +115 −0 | L1-115 |
| added | `tests/test_sweep_p15_logo_isolation.py` | +62 −0 | L1-62 |
| added | `tests/test_sweep_p15_market_isolation.py` | +42 −0 | L1-42 |
| added | `tests/test_sweep_p15_refactor_guards.py` | +57 −0 | L1-57 |
| added | `tests/test_sweep_p15_refactor_round3.py` | +152 −0 | L1-152 |
| added | `tests/test_sweep_p16_card_queries.py` | +190 −0 | L1-190 |
| added | `tests/test_sweep_p16_digest_switch.py` | +53 −0 | L1-53 |
| added | `tests/test_sweep_p16_error_text_bound.py` | +33 −0 | L1-33 |
| added | `tests/test_sweep_p16_etag_star.py` | +176 −0 | L1-176 |
| added | `tests/test_sweep_p16_feed_error_text.py` | +40 −0 | L1-40 |
| added | `tests/test_sweep_p16_identity_joiners.py` | +42 −0 | L1-42 |
| added | `tests/test_sweep_p16_not_modified_unconditional.py` | +58 −0 | L1-58 |
| added | `tests/test_sweep_p16_not_modified_validators.py` | +44 −0 | L1-44 |
| added | `tests/test_sweep_p16_rule_reads.py` | +110 −0 | L1-110 |
| added | `tests/test_sweep_t1_budget_deadline.py` | +123 −0 | L1-123 |
| added | `tests/test_sweep_t1_canary_failure.py` | +76 −0 | L1-76 |
| added | `tests/test_sweep_t1_charge_held.py` | +218 −0 | L1-218 |
| added | `tests/test_sweep_t1_charge_held_inflight.py` | +209 −0 | L1-209 |
| added | `tests/test_sweep_t1_dashboard_handler.py` | +66 −0 | L1-66 |
| added | `tests/test_sweep_t1_export_digest.py` | +62 −0 | L1-62 |
| added | `tests/test_sweep_t1_gateway_guards.py` | +97 −0 | L1-97 |
| added | `tests/test_sweep_t1_gateway_input_bound.py` | +47 −0 | L1-47 |
| added | `tests/test_sweep_t1_ledger_guards.py` | +125 −0 | L1-125 |
| added | `tests/test_sweep_t1_meter_guards.py` | +100 −0 | L1-100 |
| added | `tests/test_sweep_t1_pause_resume.py` | +67 −0 | L1-67 |
| added | `tests/test_sweep_t1_route_gates.py` | +82 −0 | L1-82 |
| added | `tests/test_sweep_t1_settle_metered.py` | +119 −0 | L1-119 |
| added | `tests/test_sweep_v2_exact_json.py` | +75 −0 | L1-75 |
| added | `tests/test_sweep_v2_fill_scalars.py` | +198 −0 | L1-198 |
| added | `tests/test_sweep_v2_fiscal_year.py` | +42 −0 | L1-42 |
| added | `tests/test_sweep_v2_iso_date_cache.py` | +55 −0 | L1-55 |
| added | `tests/test_sweep_v2_json_exponent.py` | +29 −0 | L1-29 |
| added | `tests/test_sweep_v2_marked_fields_scalars.py` | +69 −0 | L1-69 |
| added | `tests/test_sweep_v2_no_row_reasons.py` | +34 −0 | L1-34 |
| added | `tests/test_sweep_v2_normalise_schema_once.py` | +60 −0 | L1-60 |
| added | `tests/test_sweep_v2_pro_forma_balance.py` | +104 −0 | L1-104 |
| added | `tests/test_sweep_v2_schema_per_class.py` | +176 −0 | L1-176 |
| added | `tests/test_sweep_v2_too_deep.py` | +107 −0 | L1-107 |
| added | `tests/test_sweep_v4_cp1a_conclusions.py` | +36 −0 | L1-36 |
| added | `tests/test_sweep_v4_cp1a_conclusions_r2.py` | +28 −0 | L1-28 |
| added | `tests/test_sweep_v4_cp3_facility_names.py` | +50 −0 | L1-50 |
| added | `tests/test_sweep_v4_cp4_cut_quote.py` | +39 −0 | L1-39 |
| added | `tests/test_sweep_v4_cp4_cut_quote_r2.py` | +27 −0 | L1-27 |
| added | `tests/test_sweep_v4_cp4_status.py` | +11 −0 | L1-11 |
| added | `tests/test_sweep_v4_guards.py` | +286 −0 | L1-286 |
| added | `tests/test_sweep_v4_phrase_normalise.py` | +68 −0 | L1-68 |
| added | `tests/test_sweep_v4_q01_business_recovery.py` | +26 −0 | L1-26 |
| added | `tests/test_sweep_v4_r22_reverted.py` | +23 −0 | L1-23 |
| added | `tests/test_sweep_v4_screen_gaps.py` | +38 −0 | L1-38 |
| added | `tests/test_sweep_v4_screen_gaps_r2.py` | +54 −0 | L1-54 |
| added | `tests/test_sweep_v4_screen_gaps_r3.py` | +36 −0 | L1-36 |
| added | `tests/test_sweep_v4_screen_work.py` | +54 −0 | L1-54 |
| added | `tests/test_sweep_v4_sentence_context.py` | +71 −0 | L1-71 |
| added | `tests/test_sweep_v4_sentence_context_r2.py` | +30 −0 | L1-30 |
| added | `tests/test_sweep_v4_shared_helpers.py` | +35 −0 | L1-35 |
| added | `tests/test_sweep_v5_audit_basis.py` | +44 −0 | L1-44 |
| added | `tests/test_sweep_v5_balance_movement.py` | +70 −0 | L1-70 |
| added | `tests/test_sweep_v5_book_issues.py` | +71 −0 | L1-71 |
| added | `tests/test_sweep_v5_book_lookup.py` | +36 −0 | L1-36 |
| added | `tests/test_sweep_v5_calculation_gaps.py` | +88 −0 | L1-88 |
| added | `tests/test_sweep_v5_cash_bridge.py` | +127 −0 | L1-127 |
| added | `tests/test_sweep_v5_currency_clause.py` | +37 −0 | L1-37 |
| added | `tests/test_sweep_v5_downstream_gaps.py` | +53 −0 | L1-53 |
| added | `tests/test_sweep_v5_facility_fx.py` | +80 −0 | L1-80 |
| added | `tests/test_sweep_v5_history_selection.py` | +50 −0 | L1-50 |
| added | `tests/test_sweep_v5_identity_issues.py` | +62 −0 | L1-62 |
| added | `tests/test_sweep_v5_liquidity_gap.py` | +23 −0 | L1-23 |
| added | `tests/test_sweep_v5_missing_vs_zero.py` | +53 −0 | L1-53 |
| added | `tests/test_sweep_v5_negative_zero.py` | +109 −0 | L1-109 |
| added | `tests/test_sweep_v5_opex_composition.py` | +56 −0 | L1-56 |
| added | `tests/test_sweep_v5_period_windows.py` | +55 −0 | L1-55 |
| added | `tests/test_sweep_v5_projected_facts.py` | +61 −0 | L1-61 |
| added | `tests/test_sweep_v5_readiness_windows.py` | +44 −0 | L1-44 |
| added | `tests/test_sweep_v5_reconciliation.py` | +98 −0 | L1-98 |
| added | `tests/test_sweep_v5_restructuring_checks.py` | +35 −0 | L1-35 |
| added | `tests/test_sweep_v5_review_parse.py` | +62 −0 | L1-62 |
| added | `tests/test_sweep_v5_row_index.py` | +44 −0 | L1-44 |
| added | `tests/test_sweep_v5_validation_cache.py` | +63 −0 | L1-63 |

### tools

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tools/dev_ledger.py` | +326 −46 | L268-279, L287-291, L306-319, L378-383, L385, L388-391, L399-433, L442-465, L525-531, L533-539, L562-571, L599-603, L648-657, L661-662, L664-665, L725-745, L750-765, L769-902, L924-929, L1171-1174, L1245 |
| modified | `tools/dev_meter.py` | +28 −2 | L30, L176-194, L212-219 |
| modified | `tools/dev_meter_gateway.py` | +89 −24 | L32-39, L134, L178-248, L277-279, removed after L366, removed after L369, L373-374, L464-466, L469 |
| modified | `tools/dev_observe.py` | +13 −3 | L702-706, L717, L722-727, L1055 |
| modified | `tools/dev_route.py` | +9 −1 | L679-687 |
