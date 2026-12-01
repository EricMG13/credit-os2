# Changes for the work PC

From `a1baf0bb974a` (the version the work PC last adapted) to `656cc6b67644` (2026-12-01T20:58:24Z). 284 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `b6944f83` 2026-12-01 docs(work-pc): change pack for a1baf0bb
- `656cc6b6` 2026-12-01 Redo batch 1 — land #280–#297 together (Merge pull request #298 from EricMG13/claude/redo-batch-1)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.importlinter` | +2 −2 | L38, L70 |
| modified | `METHODOLOGY-REVIEW.md` | +88 −0 | L3-45, L1034-1078 |
| modified | `VERIFICATION.md` | +101 −36 | L7-98, L429, removed after L515, removed after L591, removed after L912, removed after L921, removed after L934, L960, L963-965, L974-977 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/design/layout/README.md` | +1 −1 | L43 |
| modified | `docs/design/layout/overview.md` | +1 −1 | L25 |
| added | `docs/rulings/2026-12-01-lead-less-prose.md` | +33 −0 | L1-33 |
| added | `docs/rulings/2026-12-01-unsettled-rating-status.md` | +35 −0 | L1-35 |
| modified | `docs/superpowers/specs/2026-11-30-redo-redesign.md` | +13 −6 | L197-204, L253, L306-309 |

### proof

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `proof/admission.py` | +40 −7 | L1, L14-17, L23, L27, L32, L53-55, L58, L67-94 |
| modified | `proof/handoffs/CP-0.md` | +1 −0 | L5 |
| modified | `proof/handoffs/CP-1.md` | +40 −0 | L5, L172-210 |
| modified | `proof/handoffs/CP-1A.md` | +16 −4 | L5, L10, L16, L21-22, L38, L119, L175-183 |
| modified | `proof/handoffs/CP-1B.md` | +13 −1 | L5, L10, L16, L21-22, L72-79 |
| modified | `proof/handoffs/CP-1C.md` | +1 −0 | L5 |
| modified | `proof/handoffs/CP-1D.md` | +13 −1 | L5, L10, L16, L21-22, L63-70 |
| modified | `proof/handoffs/CP-2.md` | +28 −1 | L5, L10, L16, L21-22, L26, L104-125 |
| modified | `proof/handoffs/CP-2A.md` | +19 −1 | L5, L10, L16, L21-22, L148-161 |
| modified | `proof/handoffs/CP-2D.md` | +13 −1 | L5, L10, L16, L21-22, L61-68 |
| modified | `proof/handoffs/CP-2E.md` | +42 −22 | L5-7, L11-13, L17-19, L23-24, L58-61, L67-68, L74-75, L87, L93-97, L103, L173-185, L189-191 |
| modified | `proof/handoffs/CP-2G.md` | +141 −2 | L5, L10, L16, L21-22, L82-204, L207-219 |
| added | `proof/handoffs/CP-2H.md` | +151 −0 | L1-151 |
| modified | `proof/handoffs/CP-3.md` | +76 −5 | L5, L10, L16, L21-22, L26, L31, L38-100, L142, L232-233, L241-243 |
| modified | `proof/handoffs/CP-3C.md` | +23 −1 | L5, L10, L16, L21-26, L129-142 |
| added | `proof/handoffs/CP-3D.md` | +137 −0 | L1-137 |
| modified | `proof/handoffs/CP-4-structural.md` | +26 −2 | L5, L11, L17, L23-24, L33-50, L179-181 |
| modified | `proof/handoffs/CP-4.md` | +27 −4 | L5, L10, L16, L21-22, L38-56, L243-245 |
| added | `proof/handoffs/CP-4C.md` | +191 −0 | L1-191 |
| modified | `proof/handoffs/CP-5.md` | +5 −1 | L5, L10, L16, L21-22 |
| modified | `proof/handoffs/CP-6.md` | +7 −1 | L5, L10, L16, L21-22, L26, L66 |
| modified | `proof/handoffs/CP-DR.md` | +5 −1 | L5, L10, L16, L21-22 |
| modified | `proof/launcher.py` | +73 −7 | L18-27, L33-40, L56-57, L72-90, L102-110, L112-114, L135-142, L157-163, L166-170, L208, L222 |
| modified | `proof/northbridge-credit-agreement.txt` | +2 −0 | L8-9 |
| modified | `proof/northbridge-filing.txt` | +12 −1 | L1-12 |
| added | `proof/northbridge-restructuring-notice.txt` | +5 −0 | L1-5 |
| modified | `proof/test_launcher.py` | +358 −3 | L22-28, L133-134, L217-339, L354, L363, L383-384, L455, L463-636, L649-655, L668-691, L747-756, L788-793 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/credit_os/cashflow.py` | +190 −6 | L9, L25-30, L182-183, L710, L712-714, L1673-1841, L1862, L1879, L1881-1886 |
| modified | `src/deploy_workflow/credit_os/store.py` | +4 −0 | L260, L1082-1084 |
| modified | `src/deploy_workflow/credit_snapshot.py` | +2 −1 | L79, L1221 |
| modified | `src/deploy_workflow/credit_snapshot_formulas.py` | +2 −1 | L42, L1105 |
| modified | `src/deploy_workflow/owners/cpos_forecast.py` | +229 −35 | L3, L6-7, L19, L36, L43-47, L64, L66, L70, L140-209, L222, L246-265, L283-302, L561-562, L824-826, L832, L865-908, L1087-1094, L1191-1195, L1220, L1222-1223, L1226, L1232-1254, L1265-1266, L1296, L1309-1314, L1359-1364 |
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +59 −18 | L196-197, L225-226, L233-235, L243-249, L261, L263, L1229-1233, L1235-1237, L1252-1256, L1261-1262, L2060-2063, L2141-2143, L2158-2172, L2260-2262, L2269-2271 |
| modified | `src/deploy_workflow/owners/cpos_launch_prompts.py` | +38 −17 | L95-103, L399-415, L418-419, L421-423, L533, L930-935 |
| modified | `src/deploy_workflow/owners/cpos_launch_tables.py` | +1235 −5 | L11, L14-15, L25, L27-28, L30, L55-352, L983, L1037, L1846-2773 |
| added | `src/deploy_workflow/owners/cpos_security_tables.py` | +346 −0 | L1-346 |
| modified | `src/deploy_workflow/prose_checks.py` | +117 −6 | L37, L54-55, L196, L200, L211-216, L220-226, L338-345, L1922-2012 |
| modified | `src/deploy_workflow/run_expectations.py` | +1 −1 | L542 |
| modified | `src/deploy_workflow/update_library.py` | +6 −1 | L445-449, L475 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/canned_r07_tables.py` | +215 −0 | L1-215 |
| modified | `tests/fixtures/canned_provider_launcher.py` | +19 −4 | L16-17, L80, L82-88, L90, L92-98, L143 |
| modified | `tests/test_changes.py` | +6 −2 | L2027, L2043, L2051, L2056, L2061-2062 |
| modified | `tests/test_cpos_forecast_review.py` | +214 −0 | L8, L86-298 |
| modified | `tests/test_cpos_forecast_withholding_on_acceptance.py` | +6 −1 | L17, L43-46, L48 |
| modified | `tests/test_cpos_launch.py` | +221 −24 | L41, L639-640, L643, L645-646, L705-711, L751-753, L767-780, L788-797, L820, L834, L909-931, L933, L1885-1886, L1893, L1897, L1899-1900, L2176-2297, L2502-2505, L2507, L2741-2744, L7825-7834, removed after L7838, removed after L7839, L9882-9888, L9902 |
| modified | `tests/test_cpos_launch_tables.py` | +638 −0 | L3-7, L14-19, L59-685 |
| modified | `tests/test_cpos_parallel.py` | +3 −2 | L870, L873, L920 |
| added | `tests/test_cpos_security_tables.py` | +128 −0 | L1-128 |
| modified | `tests/test_credit_os_store.py` | +12 −0 | L306-317 |
| modified | `tests/test_credit_screening_pathway.py` | +6 −10 | L153-156, L158-159 |
| modified | `tests/test_credit_snapshot.py` | +18 −0 | L307-324 |
| modified | `tests/test_credit_snapshot_formulas.py` | +21 −0 | L1460-1480 |
| modified | `tests/test_custom_phases.py` | +20 −0 | L15, L244-262 |
| modified | `tests/test_run_fault_resume.py` | +6 −2 | L60, L93-97 |
| modified | `tests/test_sector_rv_refresh.py` | +2 −2 | L21, removed after L24, L452 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/scripts/connected-proof.mjs` | +411 −138 | L515, L521, L546, L556-569, L572-579, L582-583, L587-588, L601-603, L618-621, L623, L845-846, L851-860, L862-867, L870, L884-886, L892-897, L899-903, removed after L904, L906-907, L909-926, L930-966, L1017-1018, L1024-1047, L1049-1050, L1054, L1068-1086, L1121-1123, L1126-1181, L1183-1197, L1200-1204, removed after L1205, L1233, L1247-1262, L1313-1314, L1318, L1475-1476, L1482-1491, L1493-1498, L1500-1503, L1512, L1516-1518, L1522-1524, L1526-1527, L1532, L1535, L1537-1539, L1542-1544, L1647, L1650, L1652, L1656-1657, L1668-1670, L1679, L1681, L1685-1686, L1706-1768, L1848-1852, L1984-1995, L2006, L2008, L2030, L2033, L2035, L2155 |
| modified | `web/src/components/metric/CreditGaugeStrip.tsx` | +1 −1 | L8 |
| modified | `web/src/components/path/CreditFlow.tsx` | +29 −4 | L2, L9, L21, L25, L34-35, L52, L57, L62-64, L66-70, L76-88 |
| modified | `web/src/components/timeline/CapitalTimeline.module.css` | +14 −0 | L47-50, L96-105 |
| modified | `web/src/components/timeline/CapitalTimeline.tsx` | +17 −8 | L2-3, L9, L23-24, L30-31, L36, L39-40, L44-45, L48, L60-61, L64, L72 |
| modified | `web/src/pages/connected/HeadlineFigures.trace.test.tsx` | +48 −121 | L74-75, L83, L163, L172, removed after L191, L210-222, L224, L228-233, L244, L247-254, L259, L262-266, removed after L267, L271-278, removed after L279 |
| modified | `web/src/pages/connected/ReportContent.tsx` | +2 −2 | L444, L518 |
| modified | `web/src/pages/connected/ReportLibrary.custom.test.tsx` | +2 −1 | L217-218 |
| modified | `web/src/pages/connected/ReportLibrary.design.test.tsx` | +8 −43 | L439, L497, L555, L566-568, removed after L569, L609, L641 |
| modified | `web/src/pages/connected/ReportLibrary.frame.test.tsx` | +3 −1 | L353-355 |
| modified | `web/src/pages/connected/ReportLibrary.overview.test.tsx` | +21 −10 | L3, L135, L137-138, removed after L140, removed after L142, L144, L176-179, L184-186, L359-367 |
| modified | `web/src/pages/connected/ReportLibrary.tsx` | +11 −12 | L51, removed after L53, L130-133, L257, L270, L279-280, removed after L282, L284, L405 |
| modified | `web/src/pages/connected/publishedReport.ts` | +9 −5 | L675-679, L721-724 |
| modified | `web/src/pages/connected/report.auditFollowups.test.tsx` | +14 −0 | L157-170 |
| modified | `web/src/pages/connected/report/CompanyProfile.tsx` | +26 −13 | L3, L35-52, L65-69, L71, L75 |
| modified | `web/src/pages/connected/report/CreditScreening.pages.test.tsx` | +1 −3 | removed after L8, removed after L111, L120 |
| modified | `web/src/pages/connected/report/Downside.test.tsx` | +152 −102 | L2, L4, L236-237, L241-244, L246, L250-254, L256-258, L261, L267, L269, L313, L317-397, removed after L398, L411, L413, L417, L428-435, L451, L497, L499-508, L521, L525-531, L542, L559-567, L570-571, L580-583, L586-587, L611 |
| modified | `web/src/pages/connected/report/Downside.tsx` | +317 −176 | L1-4, removed after L14, L16-18, L20, L22-31, L201-202, L278-283, L289, L292, L295-296, L311-320, removed after L322, L338, L346, L348, L352-359, L368, L374-383, L413, L416-451, L462, L468, L471, L478, L481-495, L507, L523-531, L534, L538-539, L541-547, L550-557, L559-560, L562-590, L593-610, L613-687, L698, L700, L706-717, L733, removed after L742, L744-775 |
| modified | `web/src/pages/connected/report/Evidence.contracts.test.tsx` | +15 −17 | L91-105 |
| modified | `web/src/pages/connected/report/Evidence.finalAudit.test.tsx` | +16 −16 | L60, L126-134, L138, L155, L158, L175, L182-183 |
| modified | `web/src/pages/connected/report/Evidence.redesign.test.tsx` | +17 −14 | L99, L102-110, L113, L117-120, L123-124 |
| added | `web/src/pages/connected/report/Evidence.redo.test.tsx` | +809 −0 | L1-809 |
| modified | `web/src/pages/connected/report/Evidence.round1.test.tsx` | +1 −1 | L58 |
| modified | `web/src/pages/connected/report/Evidence.round2.test.tsx` | +1 −1 | L88 |
| modified | `web/src/pages/connected/report/Evidence.t21.test.tsx` | +12 −16 | L179, L203, removed after L207, removed after L208, L210-211, L213, L216, L218-223 |
| modified | `web/src/pages/connected/report/Evidence.test.tsx` | +33 −30 | L133-138, L140-142, L149, L165-167, L169, L188-191, L200, L210, L225, L235, L254, L274-280, L285, L396, L405 |
| modified | `web/src/pages/connected/report/Evidence.tsx` | +280 −377 | removed after L3, removed after L18, L24, L29-31, L285-291, L293-300, L305-313, L315, L317, removed after L322, L324-328, L333, removed after L335, removed after L336, L338, removed after L340, removed after L341, L343-344, L348-372, L433-442, L444-445, L476, removed after L506, L606, L614-626, L628-711, L715, L717-723, L728, L732, L734, removed after L735, L737-822, removed after L823, L825-826, L828-833 |
| added | `web/src/pages/connected/report/EvidenceAudit.tsx` | +102 −0 | L1-102 |
| modified | `web/src/pages/connected/report/EvidenceGaps.severity.test.tsx` | +22 −34 | L28-31, L34, L57, L60-63, L65, L109-117, L119-120 |
| modified | `web/src/pages/connected/report/EvidenceGaps.test.tsx` | +40 −156 | L2, L58-59, L61-70, L73-77, L79-80, L83-86, L136-148, L150-152 |
| modified | `web/src/pages/connected/report/EvidenceGaps.tsx` | +374 −384 | L1, removed after L2, L4, removed after L15, L17-18, L20-21, L27, L30, L32-37, L39-41, L44-49, L51-72, L74-110, L113-126, L128-132, L135-137, L140-145, removed after L146, L148, L152-158, L161, L163-166, L169-174, L176-184, L186-188, L191-197, L201-211, L214-234, L236-261, L265-267, L269-272, removed after L273, L275-278, removed after L279, L281-291, L296-303, L305-322, L324-326, L332, L334-336, L338-372, L376-390, L392-418, L422-433, L435-458 |
| modified | `web/src/pages/connected/report/EvidenceSearch.test.tsx` | +27 −42 | L60, L71, L73-76, L78, L81-82, removed after L84, L89, removed after L91, L94-96, L98, L110-112, L114, removed after L115, removed after L118, L120, removed after L121, L145, L167, L169, L176, L180-181, L184, removed after L186, L188 |
| modified | `web/src/pages/connected/report/EvidenceSearch.tsx` | +40 −21 | L5, L14, L100-125, L138-149, removed after L152, removed after L155 |
| added | `web/src/pages/connected/report/EvidenceTrust.tsx` | +189 −0 | L1-189 |
| modified | `web/src/pages/connected/report/Forecast.cases.test.tsx` | +35 −17 | L67-75, L77, L108-110, L125-126, L128, L134, L158, L160, L216, L274-278, L282-283, L322, L331-334, L349-351 |
| modified | `web/src/pages/connected/report/Forecast.layout.test.tsx` | +2 −2 | L83, L93 |
| modified | `web/src/pages/connected/report/Forecast.periods.test.tsx` | +35 −26 | L64-70, L76, L135, L142, L180, L182-183, L188-191, L257-258, L263-268, L292-295, L300-304, L323 |
| modified | `web/src/pages/connected/report/Forecast.recovery.test.tsx` | +58 −19 | L22-25, L455, L478, L485-486, L490, L498-504, removed after L505, L521, L528-530, L597, L604-606, L608, L840-841, L843-845, L977-1004 |
| modified | `web/src/pages/connected/report/Forecast.test.tsx` | +6 −2 | L283, L285-289 |
| modified | `web/src/pages/connected/report/Forecast.tsx` | +487 −141 | L1-2, L26, L29, L34, L55-61, L65-72, L78-79, L223-224, L227, L243-259, L263-264, L308, L328-410, L416-426, L430-470, L475, L480-481, L483, L486-487, L491-492, L494, L507-556, L566-572, L574-580, L583, L586, L592-606, L608-673, L721-850, removed after L862, L866-868, L873-874, L884, L886, L889, L917, L919, L923-933 |
| modified | `web/src/pages/connected/report/ForecastBreaks.real.test.tsx` | +21 −16 | L3, L105-114, L117-118, L120-122, L125, L127, L130-132 |
| modified | `web/src/pages/connected/report/ForecastBreaks.round3.test.tsx` | +1 −1 | L13 |
| modified | `web/src/pages/connected/report/ForecastBreaks.round5.test.tsx` | +15 −6 | L1, L34-41, L52-53, L63, L71-72, L83 |
| modified | `web/src/pages/connected/report/ForecastBreaks.test.tsx` | +114 −5 | L1-2, L8-12, L377-382, L384-387, L532-540, L715-802 |
| modified | `web/src/pages/connected/report/ForecastBreaks.tsx` | +225 −47 | L1, removed after L7, removed after L11, L36, L46-56, L265-324, L332, L339-340, L372-373, L591, L739, L741, L747-750, L756-770, L777-783, L794, L801-809, L850-864, L866-868, L877, L901-907, L910-920, L922, L928-937, L974-985, L1004-1018, L1022, L1028-1033, L1040-1053, L1056-1057, removed after L1070, L1092, L1102, L1113-1120 |
| modified | `web/src/pages/connected/report/ForecastCash.round1.test.tsx` | +9 −9 | L1, L3, L27, L42-47 |
| modified | `web/src/pages/connected/report/ForecastCash.test.tsx` | +90 −323 | L1, L3, L12, L15, L20-26, L28-29, L31, L33, L35-52, L54-58, L60, L62-65, L68, L72-75, L79-82, L84, L86-87, L90-94, L97-101, removed after L102, L104, L106-109, L112-119, L121-127, removed after L128, L130-134 |
| modified | `web/src/pages/connected/report/ForecastCash.tsx` | +232 −406 | L1, L3-13, L16, L22-37, L39-51, L53-77, L80-86, L89-116, L118-119, L122-124, L126-127, L132-142, L144-188, removed after L189, L192-193, L206, L208-229, L231-271, L273 |
| modified | `web/src/pages/connected/report/ForecastHeader.round3.test.tsx` | +6 −7 | L1, L6, L51, L71-73 |
| modified | `web/src/pages/connected/report/ForecastHeader.tsx` | +18 −8 | L40-48, L92, L103-105, L113-115, L118, L359 |
| added | `web/src/pages/connected/report/ForecastPlanningGrid.test.tsx` | +82 −0 | L1-82 |
| added | `web/src/pages/connected/report/ForecastPlanningGrid.tsx` | +160 −0 | L1-160 |
| modified | `web/src/pages/connected/report/ForecastRecord.tsx` | +95 −10 | L14-19, L29, L45, L49, L52, L54, L66-68, L76, L114, L135, L154-155, L162, L187-243, L246, L251, L261-271, L293, L303-304, L320, L339 |
| modified | `web/src/pages/connected/report/MacroSensitivity.retained.test.tsx` | +6 −2 | L140, L142, L144-147 |
| modified | `web/src/pages/connected/report/MacroSensitivity.test.tsx` | +27 −1 | L63-64, L254-278 |
| modified | `web/src/pages/connected/report/MacroSensitivity.tsx` | +100 −40 | L2-3, L28, L60, L142, L150-159, L171-194, L279-300, L346-354, L362, L368-370, L376-380, L405, L411, L430, L442-443, L456-457, L460, L471-472, L526, L536, L568-569, L637-638, L677, L708, L728-729, L735 |
| added | `web/src/pages/connected/report/ModuleFrame.leadLess.test.tsx` | +63 −0 | L1-63 |
| modified | `web/src/pages/connected/report/ModuleFrame.round1.test.tsx` | +1 −3 | L1, removed after L73, removed after L107 |
| modified | `web/src/pages/connected/report/ModuleFrame.tsx` | +3 −1 | L142-144 |
| modified | `web/src/pages/connected/report/ModuleRecords.tsx` | +3 −1 | L542, L552, L556 |
| modified | `web/src/pages/connected/report/Modules.frame.test.tsx` | +1 −5 | L109, removed after L185 |
| modified | `web/src/pages/connected/report/Modules.order.test.tsx` | +96 −63 | L129, L137, L139, L141-153, L156, L158-161, L237-258, L260, L285-295, L297, L299-304, L306-307, L310-334, L336, L347-352 |
| modified | `web/src/pages/connected/report/Modules.pathwayNames.test.tsx` | +1 −4 | L45, removed after L47 |
| modified | `web/src/pages/connected/report/Modules.test.tsx` | +10 −6 | removed after L152, removed after L204, L281, L284-285, L288-293, L295, removed after L462 |
| modified | `web/src/pages/connected/report/Modules.tsx` | +71 −18 | L9, L12-13, L19, L59-65, removed after L72, L84, L87, L102-110, L124, L126, L130-148, L152-154, L156-176, L284, L304, L387, L517 |
| modified | `web/src/pages/connected/report/PublishedTrace.tsx` | +5 −1 | L34, L210-213 |
| modified | `web/src/pages/connected/report/ScriptChecks.test.tsx` | +4 −7 | L107, L110-111, L130 |
| modified | `web/src/pages/connected/report/ScriptChecks.tsx` | +34 −1 | L5-6, L116-142, L147-148, L153-154, L174 |
| modified | `web/src/pages/connected/report/Securities.test.tsx` | +11 −10 | L120-123, L178-179, L280-282, L358-359 |
| modified | `web/src/pages/connected/report/Securities.tsx` | +44 −15 | L15, L17-23, L167, L334, L339-343, L495, L554-579, L588, L599 |
| added | `web/src/pages/connected/report/downsideReferences.test.ts` | +40 −0 | L1-40 |
| added | `web/src/pages/connected/report/downsideReferences.ts` | +170 −0 | L1-170 |
| added | `web/src/pages/connected/report/evidenceCoverage.ts` | +217 −0 | L1-217 |
| modified | `web/src/pages/connected/report/evidenceSearchModel.round1.test.ts` | +1 −1 | L75 |
| modified | `web/src/pages/connected/report/evidenceSearchModel.test.ts` | +2 −2 | L110-111 |
| modified | `web/src/pages/connected/report/evidenceSearchModel.ts` | +109 −18 | L2-13, L18-25, L43-71, L78-83, L97-125, L131-134, L136, L139-141, L147-151, L154-164, L167, removed after L198 |
| modified | `web/src/pages/connected/report/forecastData.test.ts` | +24 −0 | L117, L389-410, L417 |
| modified | `web/src/pages/connected/report/forecastData.ts` | +8 −9 | L41-42, removed after L95, L113, L148-149, L366, L368-369 |
| modified | `web/src/pages/connected/report/forecastDrivers.ts` | +154 −2 | L1-3, L39-40, L48-50, L62, L226-370 |
| added | `web/src/pages/connected/report/leads/BusinessCapitalTimeline.test.tsx` | +161 −0 | L1-161 |
| added | `web/src/pages/connected/report/leads/BusinessCapitalTimeline.tsx` | +143 −0 | L1-143 |
| added | `web/src/pages/connected/report/leads/BusinessOperating.tsx` | +49 −0 | L1-49 |
| added | `web/src/pages/connected/report/leads/BusinessRevenueMix.tsx` | +161 −0 | L1-161 |
| added | `web/src/pages/connected/report/leads/BusinessStructure.tsx` | +103 −0 | L1-103 |
| modified | `web/src/pages/connected/report/leads/blocked.test.tsx` | +19 −2 | L1, L3, L37-53 |
| modified | `web/src/pages/connected/report/leads/bridge.tsx` | +22 −16 | L200-221 |
| modified | `web/src/pages/connected/report/leads/bullet.tsx` | +19 −3 | L61, L97-110, L209, L216, L222, L240 |
| added | `web/src/pages/connected/report/leads/businessCapital.totals.test.tsx` | +188 −0 | L1-188 |
| added | `web/src/pages/connected/report/leads/businessCapital.ts` | +236 −0 | L1-236 |
| added | `web/src/pages/connected/report/leads/businessMix.ts` | +200 −0 | L1-200 |
| added | `web/src/pages/connected/report/leads/businessOperatingData.ts` | +62 −0 | L1-62 |
| added | `web/src/pages/connected/report/leads/businessStructureData.ts` | +84 −0 | L1-84 |
| modified | `web/src/pages/connected/report/leads/committee.fidelity.test.tsx` | +3 −2 | L26-28 |
| added | `web/src/pages/connected/report/leads/committee.page.test.tsx` | +414 −0 | L1-414 |
| modified | `web/src/pages/connected/report/leads/committee.test.tsx` | +33 −17 | L4, L6, L121-122, L125, L169, L206-218, L288, L290, L384-393, L395, L464 |
| modified | `web/src/pages/connected/report/leads/committee.tsx` | +344 −62 | L4-9, L11-13, L18-19, L21, L142-144, L146-151, L153-154, L173-174, L191-192, L194, L199, L207-214, L216, L219-224, L250, L255, L259-266, L272, L281-286, L291, L298-299, L302-315, L326, L339, L349-392, L395, L399-603, L606-615, removed after L619, L622-625 |
| modified | `web/src/pages/connected/report/leads/committeeData.ts` | +12 −4 | L18-19, L22, L85-86, L89, L110, L135-139 |
| added | `web/src/pages/connected/report/leads/covenantBaskets.tsx` | +115 −0 | L1-115 |
| added | `web/src/pages/connected/report/leads/covenantLadder.tsx` | +164 −0 | L1-164 |
| modified | `web/src/pages/connected/report/leads/cp1a.test.tsx` | +368 −81 | L3-5, L10, L14-23, L63, L93, L108-109, L111, L115-125, L128-129, L134-137, L139-141, L146, L173-174, L179-188, L194, L196, L231, L241-251, removed after L254, L257-273, L275-277, removed after L278, L281-562 |
| modified | `web/src/pages/connected/report/leads/cp1a.tsx` | +151 −137 | L1-4, L6-11, L13-15, L17-44, L47-60, L63-69, L71, L74-154, removed after L155, L157-158, L161-163, L169-170 |
| added | `web/src/pages/connected/report/leads/cp2.fixed.test.tsx` | +341 −0 | L1-341 |
| modified | `web/src/pages/connected/report/leads/cp2.tsx` | +540 −24 | L2, L5, L7-8, L15-25, L28, L36, L38-40, L54-66, L69-70, L77-119, L149-151, L153-166, L172-173, L178-184, L187, L197-201, L209-210, L217-219, L278-294, L297-299, L367, L636-1039 |
| modified | `web/src/pages/connected/report/leads/cp2a.test.tsx` | +27 −26 | L41, removed after L43, L46, L48-50, L52, L54-70, L157, L160-162 |
| modified | `web/src/pages/connected/report/leads/cp2a.tsx` | +174 −50 | L3-7, L10-13, L17, L19-20, L25, L28-38, L44-45, L47-185, L188-190, L194, L196-200 |
| modified | `web/src/pages/connected/report/leads/cp2aReal.test.tsx` | +13 −3 | L163, L168-176, L178-180 |
| modified | `web/src/pages/connected/report/leads/cp2d.test.tsx` | +195 −50 | L5, L7-9, L14-47, L50, L102, L130, L139-142, L145, L147-148, L151, L160-164, L171, L180, L191, L215, L227, L237, L246, L266, L269, L302, L307, L322-451 |
| modified | `web/src/pages/connected/report/leads/cp2d.tsx` | +77 −57 | removed after L1, L4-10, L31, removed after L32, L34-35, removed after L36, L41, L67-106, L108-133 |
| modified | `web/src/pages/connected/report/leads/cp2e.test.tsx` | +310 −105 | L4-7, L9, L14-51, L66-67, L69, L82, L84, L89, L93, L105-106, L123, L126-127, L132-133, L138-139, L146-149, L153-154, L156, L170-172, L189-191, L202, L211-213, L220-222, L224-232, L234, L236-238, L282-283, L286, L289, L291-297, L324, L331-332, L336-340, L373, L376-377, L385, L390, L392-397, L399, L401-407, L432, L440, L446-449, L529-530, L545-546, L554-723 |
| modified | `web/src/pages/connected/report/leads/cp2e.tsx` | +249 −152 | L1, L12-15, L20, L22-26, L28, removed after L33, L35, L40, L64-76, L81-82, L85-86, L88-91, L96-98, L102, L104, L107, L109-113, L128, L130-135, L138, L146-147, L156, L158-159, removed after L160, L162, removed after L172, L174, L177, L180, L191, L197, L202, L206-211, L222, L225-233, L245-247, L253-258, L260-261, L263-270, L272, removed after L274, L282, L284, L313-314, L319-320, removed after L335, L340-359, L361-362, L364-413, L415-436, L438-484 |
| modified | `web/src/pages/connected/report/leads/cp2g.test.tsx` | +302 −433 | L3-8, L13-16, L18, L20-25, L27-53, L55-56, L58-67, L69-96, L98-108, L110-116, L118, L120-135, L137-142, L144-154, removed after L155, L157-168, L170-173, L176-182, L185-202, L205-213, L215-219, L222-228, L230-232, L235-247, L250-266, L269-289, L292-306, L309-310, L312, L314-315, L317, L320-326, L329-344, L346-350, L352 |
| modified | `web/src/pages/connected/report/leads/cp2g.tsx` | +60 −572 | L1-4, L6-7, L9-11, removed after L13, L63-65, L68-72, L74-75, L77-93, L95-97, L100-101, L103-121 |
| modified | `web/src/pages/connected/report/leads/cp2h.test.tsx` | +183 −268 | L4-5, L9, L28, L90, L101, L105-144, L146, L148-149, L151, L153-157, L160-176, L179-208, L211-228, L230-232, L235-251, removed after L252, L254-258, L260-262, removed after L263, L266-273, L275, L277-278, L280-282, L285, L287-297, L299-301, L303-308 |
| modified | `web/src/pages/connected/report/leads/cp2h.tsx` | +159 −285 | L1-4, L6, L8-11, L13, L15, removed after L18, removed after L19, L21-22, L25, L27-45, L48-55, L57, L60-62, L64-93, L96, L100-108, L112-120, L122-127, L129-133, L135, L140-150, L152-156, removed after L157, L160-181, L183-197 |
| modified | `web/src/pages/connected/report/leads/cp2hReal.test.tsx` | +20 −35 | L5, L8, L39-48, L51-58 |
| modified | `web/src/pages/connected/report/leads/cp3.test.tsx` | +95 −55 | L1, L3-4, L11-17, removed after L22, L24-25, L81, L126, L150, L152-153, L167, L170-171, L178-179, L182, L192-193, L195-197, L200, removed after L203, L206-212, L214-216, L221, L243, L254, L259, L262, L265-315, removed after L317 |
| modified | `web/src/pages/connected/report/leads/cp3.tsx` | +109 −43 | removed after L1, L5, removed after L10, L13-15, L17-19, L21-22, L24-94, L97-98, L102-121, L123-129 |
| modified | `web/src/pages/connected/report/leads/cp3c.test.tsx` | +119 −95 | L3-5, L70, L79-81, L95, L103, L107, L109-113, L125, L129, L131, L135, L138-145, L154, L170-171, L175-177, L187-201, L208, L220, L234-236, L247-251, L253-254, L265, L270, L288-309, L328, L338-371 |
| modified | `web/src/pages/connected/report/leads/cp3c.tsx` | +241 −251 | L2-6, L10-11, L13-16, L19, L23-24, L26-27, L41-45, L51, L54, L59, L73-78, L86, L89, L96-106, L114, L117, L123-127, L187, L198, L209-220, L224-226, L228-229, L231-241, L247-248, L251-267, removed after L276, L279-323, L329, L335-336, L338-364, L366-404, L407-414, L416-435 |
| modified | `web/src/pages/connected/report/leads/cp3cReal.test.tsx` | +5 −5 | L5, L15, L17-19 |
| modified | `web/src/pages/connected/report/leads/cp3d.fidelity.test.tsx` | +34 −12 | L5, L21-23, L32-41, L48-58, L60, removed after L61, L77, L90, L103, L106-110 |
| modified | `web/src/pages/connected/report/leads/cp3d.test.tsx` | +389 −45 | L3-4, L38-39, L43, L67, L99-101, L115, L125-126, L131-457, L459, L475, L490, L492, L496, L503-518, L521-530, removed after L531, L533-543, L552, L568, L587, L603, L606, L611, L619, L621 |
| modified | `web/src/pages/connected/report/leads/cp3d.tsx` | +312 −101 | L2-3, L7-9, L11, L13-23, L26, removed after L33, L35, L37, L43, L51, L78-99, L102-106, L115, L125, L127-128, L131, L133-134, L142-144, L160-225, L336-341, L343, L349, L354-356, L360, L362, L378, L384-404, L406-449, L452, L454-481, removed after L482, L490, L506-507, L511, L514, L516-528, L536, L544, L547-552, L555, L560, L563-569, L571-591, L598-603, L611, L617-624, L634, L640-644, L646-647 |
| modified | `web/src/pages/connected/report/leads/cp3dReal.test.tsx` | +45 −7 | L5, L8, L33, L40-52, L55-79, L82-85 |
| modified | `web/src/pages/connected/report/leads/cp4.test.tsx` | +148 −207 | L3-4, L132, L134-135, L137-162, removed after L171, L174-177, L179, L181-184, L186-187, L189-194, L196-200, L202-204, L207-214, L217-226, L228-261, L263-270, L273-292, L295-303, L305, L311, L327, removed after L332 |
| modified | `web/src/pages/connected/report/leads/cp4.tsx` | +142 −223 | L1-4, L6-10, removed after L12, L15-16, L18-36, L38-57, L59-63, L67-92, L94-95, L98-113, L115-116, L119-138, L140-160 |
| modified | `web/src/pages/connected/report/leads/cp4Real.test.tsx` | +22 −27 | L3, L6, L64-76, L79-85 |
| modified | `web/src/pages/connected/report/leads/cp4c.fidelity.test.tsx` | +3 −4 | L5, L56, L78 |
| modified | `web/src/pages/connected/report/leads/cp4c.test.tsx` | +53 −59 | L4-5, L91, L113, L146-150, L162-168, L174, L195, L200-204, L209, L211-213, L215-220, L228, L239, L245, L255-256, L266-270, L275-279, L281-282, L285, L335, L411 |
| modified | `web/src/pages/connected/report/leads/cp4c.tsx` | +150 −73 | L7-8, L12-14, removed after L16, removed after L20, L28, removed after L35, L38, L77-78, L109-110, L113-123, L126, L137-153, L158, removed after L196, L206, L279, L285, L306, L318-331, removed after L357, L364-370, L372-373, L377, L406-479, L481-487 |
| modified | `web/src/pages/connected/report/leads/cp4cReal.test.tsx` | +3 −4 | L8, L41, L49 |
| modified | `web/src/pages/connected/report/leads/cpdr.test.tsx` | +213 −96 | L1, L3-8, L12-33, removed after L34, L37-93, L95-138, L140-149, removed after L150, L153-163, L165-178, L182-185, L188-216, L219-226, L228-234 |
| modified | `web/src/pages/connected/report/leads/cpdr.tsx` | +191 −36 | L1-2, L4-177, L179-193 |
| modified | `web/src/pages/connected/report/leads/draws.test.tsx` | +32 −25 | L13, L17, L32, L36, L100-119, L124, L128-134, removed after L154 |
| added | `web/src/pages/connected/report/leads/fixtures/cp6_northbridge_saved.md` | +144 −0 | L1-144 |
| modified | `web/src/pages/connected/report/leads/foundation/Gauges.tsx` | +24 −15 | L9, L15-22, L31, L48-49, L69-79, L82 |
| modified | `web/src/pages/connected/report/leads/index.ts` | +3 −1 | L4, L11-12 |
| modified | `web/src/pages/connected/report/leads/kit/marks/index.ts` | +1 −1 | L5 |
| added | `web/src/pages/connected/report/leads/kit/slotContent.tsx` | +88 −0 | L1-88 |
| modified | `web/src/pages/connected/report/leads/lanes.test.tsx` | +36 −52 | L4-5, L9-42 |
| added | `web/src/pages/connected/report/leads/legal.fixture.tsx` | +17 −0 | L1-17 |
| added | `web/src/pages/connected/report/leads/liquidityRunway.tsx` | +101 −0 | L1-101 |
| added | `web/src/pages/connected/report/leads/market.fixture.tsx` | +30 −0 | L1-30 |
| modified | `web/src/pages/connected/report/leads/parts.tsx` | +34 −14 | L25-29, L31-38, L89-90, L92-100, L103-111, L124, removed after L1176 |
| modified | `web/src/pages/connected/report/leads/proof.fixture.ts` | +17 −17 | L8, L11, L13-14, L17-18, L23, L30, L32, L34, L36-37, L43, L54, L56-57, L60 |
| added | `web/src/pages/connected/report/leads/ratingRegister.history.test.tsx` | +106 −0 | L1-106 |
| added | `web/src/pages/connected/report/leads/ratingRegister.tsx` | +166 −0 | L1-166 |
| added | `web/src/pages/connected/report/leads/ratings.fixture.tsx` | +20 −0 | L1-20 |
| modified | `web/src/pages/connected/report/leads/read.test.ts` | +2 −2 | L267, L275 |
| modified | `web/src/pages/connected/report/leads/read.ts` | +13 −6 | L1-2, removed after L45, L66, L148-156, L439 |
| added | `web/src/pages/connected/report/leads/readiness.fixture.tsx` | +17 −0 | L1-17 |
| added | `web/src/pages/connected/report/leads/recovery.fixture.tsx` | +19 −0 | L1-19 |
| added | `web/src/pages/connected/report/leads/recoveryWaterfall.test.tsx` | +106 −0 | L1-106 |
| added | `web/src/pages/connected/report/leads/recoveryWaterfall.tsx` | +305 −0 | L1-305 |
| added | `web/src/pages/connected/report/leads/refinancing.fixture.tsx` | +17 −0 | L1-17 |
| added | `web/src/pages/connected/report/leads/refinancingPaths.tsx` | +173 −0 | L1-173 |
| modified | `web/src/pages/connected/report/leads/registry.test.ts` | +31 −0 | L18-48 |
| added | `web/src/pages/connected/report/leads/security.fixture.tsx` | +30 −0 | L1-30 |
| added | `web/src/pages/connected/report/leads/securityComparables.test.tsx` | +341 −0 | L1-341 |
| added | `web/src/pages/connected/report/leads/securityComparables.tsx` | +587 −0 | L1-587 |
| added | `web/src/pages/connected/report/leads/securityMatrix.tsx` | +297 −0 | L1-297 |
| modified | `web/src/pages/connected/report/leads/shortSnapshot.fidelity.test.tsx` | +56 −32 | L1, L4, L29, L39-43, L45-49, L57, L60-62, L97-98, L105, L107-109, L112-118, L120-126, removed after L127, L132-134, L145-146, L157-159, L171-173, L190-191, L200-205 |
| added | `web/src/pages/connected/report/leads/shortSnapshot.fixture.tsx` | +49 −0 | L1-49 |
| modified | `web/src/pages/connected/report/leads/shortSnapshot.screens.test.tsx` | +35 −11 | L4, L10-11, L124, L153, L170, L183, L208-227, L230, L240, L249-253, L280 |
| modified | `web/src/pages/connected/report/leads/shortSnapshot.test.tsx` | +293 −162 | L4, L7-8, L211-213, L222-227, L231-237, L239-242, L244-247, L249-250, L276-277, L284-299, removed after L300, L304, L318-327, removed after L328, L330-332, L338, L343-346, L348, L350, L352-354, L360-361, L368-373, L382, L386-388, L390-399, L401-409, L413-419, L421, L424-426, L429-438, L444-448, L452, L458-467, L480-482, L484-486, L488-491, L494, L515-524, L528, L534-542, L551-673 |
| modified | `web/src/pages/connected/report/leads/shortSnapshot.tsx` | +195 −142 | L1, L4, L6-8, L13-14, L19, L34, L37-55, L57, L60-61, L63-68, L70, L72-73, L77-85, L89-90, L93, L101, L103-161, L163-164, L167, L170-219, L301-326, L328-331 |
| modified | `web/src/pages/connected/report/leads/shortSnapshotData.ts` | +74 −35 | L1-3, L6, L10-11, L22-24, L27-31, removed after L34, L44, L48-52, L178-198, L200-203, L206, L222, L224-225, removed after L228, L230, L238-248, L252, removed after L259, L268-269, L273, L277, L295, removed after L296, removed after L318, L345, L351-356 |
| modified | `web/src/pages/connected/report/leads/sourceReadiness.fidelity.test.tsx` | +11 −6 | L4-5, L31, L36, L52-54, L60, L71, L73-74 |
| modified | `web/src/pages/connected/report/leads/sourceReadiness.test.tsx` | +196 −82 | L9-17, L116-117, L129, removed after L156, removed after L160, L177-178, L182, L194-196, L198-205, L209, L225, L236, L240-272, L280, L296, L316, L327, L379, L399-403, L405-411, L413, L415-417, L419, L426-430, L446-467, L469, L471-523, L525-536, L552, L554-560, L562-569, L574-575, L577 |
| modified | `web/src/pages/connected/report/leads/sourceReadiness.tsx` | +151 −124 | L2-9, L12-13, L18, L20-22, L24, L26-30, L33-34, L36, L105, L109-111, L118, L121, L123, L128, L131, L133-134, L136-141, L146-205, L207-228, L231-254, L256-260 |
| modified | `web/src/pages/connected/report/leads/sourceReadinessData.ts` | +81 −63 | L3-4, removed after L55, L58-71, L73, L76-82, L85-88, L90, L106, L109-110, L113-114, removed after L117, L125-136, L141, L163, L165, L167-171, L173, L175-176, L178, L182-191, L193-205 |
| modified | `web/src/pages/connected/report/leads/types.ts` | +5 −0 | L19-23 |
| modified | `web/src/pages/connected/report/leads/validation.fidelity.test.tsx` | +5 −5 | L1, L4-5, L24, L45 |
| added | `web/src/pages/connected/report/leads/validation.fixture.tsx` | +43 −0 | L1-43 |
| added | `web/src/pages/connected/report/leads/validation.page.test.tsx` | +230 −0 | L1-230 |
| modified | `web/src/pages/connected/report/leads/validation.test.tsx` | +84 −17 | L5, L9, L12-13, L89, L130-134, L232, L239-274, L304, L314-316, L352-356, L386, L414, L418, L443-459, L499, L587-593 |
| modified | `web/src/pages/connected/report/leads/validation.tsx` | +456 −216 | L2, L4-8, L11-14, L17-18, L21, L23, L118-124, L132, L166-167, L173-177, L179-208, L210, L213-230, L233-254, L256-281, L287-299, L301-309, L312-348, L350-352, L354, L356-391, L393-398, L400, L402-465, L467-486, L488, L490-494, L496-511, L514, L518, L520-576, L579-584, L604-610, L630-633, L641, L643-661, L664-685 |
| modified | `web/src/pages/connected/report/leads/validationData.ts` | +93 −52 | L5-6, L90, L105, L108-111, L188-196, L200-202, L206-222, L241, L244-247, L254, L256-260, L263, L267-270, L272, L291-292, removed after L295, L299-309, L312-313, L318-320, L322, L324, L353-359, L371, L375, L378, L380, L382, L393, L398-400, L406-407, L424 |
| modified | `web/src/pages/connected/report/leads/written.test.tsx` | +28 −14 | L1, L5, L28, L34-35, L37-59 |
| modified | `web/src/pages/connected/report/leads/written.tsx` | +3 −87 | L2, L5-6, removed after L106 |
| modified | `web/src/pages/connected/report/moduleFrameModel.ts` | +1 −1 | L122 |
| modified | `web/src/pages/connected/report/moduleRecordsModel.ts` | +14 −1 | L116, L157-168, L266 |
| modified | `web/src/pages/connected/report/overview/CallRow.tsx` | +12 −45 | L27-28, L88, L99-101, removed after L291, removed after L355, L431-436 |
| deleted | `web/src/pages/connected/report/overview/FigureRow.round1.test.tsx` | +0 −132 | — |
| deleted | `web/src/pages/connected/report/overview/FigureRow.tsx` | +0 −606 | — |
| modified | `web/src/pages/connected/report/overview/JudgementRow.tsx` | +95 −105 | L6-8, L11-13, L15-16, L102-129, L133-146, L148-151, L154, removed after L155, L160-161, L167, L171-173, L179-181, L183, L185, removed after L188, L190-194, L197-220 |
| added | `web/src/pages/connected/report/overview/OverviewCreditGauges.test.tsx` | +268 −0 | L1-268 |
| added | `web/src/pages/connected/report/overview/OverviewCreditGauges.tsx` | +219 −0 | L1-219 |
| added | `web/src/pages/connected/report/overview/OverviewPassage.tsx` | +45 −0 | L1-45 |
| deleted | `web/src/pages/connected/report/overview/PipelineRow.layout.test.tsx` | +0 −159 | — |
| deleted | `web/src/pages/connected/report/overview/PipelineRow.tsx` | +0 −200 | — |
| modified | `web/src/pages/connected/report/overview/StressRow.test.tsx` | +2 −208 | L2, removed after L134, L171, removed after L172, removed after L177, removed after L457, removed after L730 |
| modified | `web/src/pages/connected/report/overview/StressRow.tsx` | +5 −278 | removed after L4, L10, removed after L13, removed after L14, removed after L17, removed after L18, removed after L20, removed after L24, removed after L25, removed after L28, removed after L30, L41, removed after L47, L556, removed after L557, removed after L560, L565, L585 |
| modified | `web/src/pages/connected/report/overview/callRow.review.test.tsx` | +3 −1 | L338-340 |
| modified | `web/src/pages/connected/report/overview/callRows.test.tsx` | +44 −188 | removed after L5, removed after L9, removed after L21, removed after L122, L155, L158, L236, L239-243, L246-251, L254-255, removed after L258, L260, L264-290, removed after L388 |
| added | `web/src/pages/connected/report/overview/creditGaugeData.ts` | +200 −0 | L1-200 |
| added | `web/src/pages/connected/report/overview/drawnFigures.test.ts` | +74 −0 | L1-74 |
| added | `web/src/pages/connected/report/overview/drawnFigures.ts` | +121 −0 | L1-121 |
| deleted | `web/src/pages/connected/report/overview/figureRow.test.tsx` | +0 −859 | — |
| modified | `web/src/pages/connected/report/overview/judgementRow.test.tsx` | +56 −27 | L10-12, L67, L88, L90, L102-103, L108, L110-113, L131, removed after L160, L173, L178, L184-215, L217-224 |
| added | `web/src/pages/connected/report/overview/leadLess.test.tsx` | +128 −0 | L1-128 |
| modified | `web/src/pages/connected/report/overview/lowerRows.test.tsx` | +0 −68 | removed after L6, removed after L74, removed after L428 |
| modified | `web/src/pages/connected/report/overview/marks.tsx` | +0 −10 | removed after L510 |
| modified | `web/src/pages/connected/report/overview/notes.tsx` | +11 −8 | L177-180, L183-184, L186-189, L191 |
| modified | `web/src/pages/connected/report/overview/read.ts` | +20 −8 | L2, removed after L5, L13, L32, L47-56, L84-90 |
| modified | `web/src/pages/connected/report/overview/rowsDesign.test.tsx` | +9 −12 | L224, L270, L274, L354, L380-384 |
| modified | `web/src/pages/connected/report/overview/stressData.ts` | +5 −2 | L67-70, L74 |
| modified | `web/src/pages/connected/report/traceCitations.ts` | +4 −3 | L28, L46, L86, L150 |
| modified | `web/src/pages/connected/reportView.earnings.test.tsx` | +9 −7 | L1, L103-104, L107-112 |
| added | `web/src/pages/connected/visuals/EdgeMap.fit.test.tsx` | +83 −0 | L1-83 |
| modified | `web/src/pages/connected/visuals/EdgeMap.tsx` | +128 −36 | L2, L6-7, L9-13, L17-58, L97, L103-105, L109, L111-114, L121-123, L132-150, L152-154, L156-157, L175, L182, L187-188, L220, L245, L247, L253-277, L280-284, L287, L296, L305-307 |
| modified | `web/src/pages/connected/visuals/ForecastGrid.tsx` | +167 −26 | L5, L14, L31, L33, L131-134, L137-141, L143-160, removed after L162, L168-200, L221-229, L270-287, L322-332, L342, L349, L353, L365-366, L370-372, L378-379, L383, L395-396, L400-402, L426-429, L474, L477-478, L491, L493, L506, L534-536, L538-540, L548, L552, L554-559, L569, L581-595, L598-606 |
| modified | `web/src/pages/connected/visuals/ForecastPath.test.tsx` | +44 −16 | L382-385, L571-574, L594-601, L632-635, L705-728 |
| modified | `web/src/pages/connected/visuals/ForecastPath.tsx` | +21 −5 | L5-6, L84-87, L94, L1095-1104, L1165, L1169, L1174, L1184 |
| modified | `web/src/pages/connected/visuals/ForecastStatement.test.tsx` | +308 −7 | L119, L272, L274, L694, L696, L728, L881-1182 |
| modified | `web/src/pages/connected/visuals/ForecastStatement.tsx` | +279 −79 | L1-3, L25-32, L42, L103, L113, L115-126, L195, L199-219, L243, L266, L273, L325-345, L351-390, L410, L412-417, L421-422, L426-432, L434-445, L448-453, L455-484, L491, L494, L501-512, L530-533, L550, L553-554, L556, L558, L567, L570, L579, L582-585, L594-605, L610, L619-626, L628, L646-647, L651-653, L661, L667-676, L678, L684, L686, L690-717, L719-722 |
| modified | `web/src/pages/connected/visuals/LegacyForecast.test.tsx` | +14 −9 | L350, L352-361, L377-378, removed after L379, L381 |
| modified | `web/src/pages/connected/visuals/LegacyForecast.tsx` | +6 −0 | L25-26, L34-35, L53, L64 |
| added | `web/src/pages/connected/visuals/forecastLenderRows.ts` | +87 −0 | L1-87 |
| added | `web/src/pages/connected/visuals/forecastWritten.ts` | +119 −0 | L1-119 |
| modified | `web/src/utils/creditColour.ts` | +11 −6 | L21, L26, L31, L34, L36-42 |
