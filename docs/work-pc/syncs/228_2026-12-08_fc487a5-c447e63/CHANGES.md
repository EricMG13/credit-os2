# Changes for the work PC

From `fc487a53e125` (the version the work PC last adapted) to `c447e63ad4ad` (2026-12-08T13:23:48Z). 254 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `fc3ec6ba8` 2026-12-08 docs(work-pc): change pack for fc487a53e
- `c447e63ad` 2026-12-08 feat(report,ui): shaped credit narrative, Impeccable visual polish & adversarial remediation (Merge pull request #601 from EricMG13/restore_credit_narrative)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `DESIGN.md` | +8 −0 | L476-483 |
| modified | `VERIFICATION.md` | +10 −0 | L7-15, L32 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| added | `docs/rulings/2026-12-08-shaped-credit-narrative.md` | +53 −0 | L1-53 |
| added | `docs/superpowers/plans/2026-12-08-shaped-credit-narrative.md` | +155 −0 | L1-155 |
| added | `docs/superpowers/specs/2026-12-08-shaped-credit-narrative.md` | +129 −0 | L1-129 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +4 −0 | L78, L304-306 |
| modified | `react_frontend/library_cards.py` | +45 −11 | L290-300, L302, L313-337, L341, L343-349 |
| modified | `react_frontend/run_activity.py` | +282 −1 | L15, L20-24, L28, L33-34, L461-732, L785 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/run_expectations.py` | +113 −10 | L78-80, L82-84, L86-107, L160-177, L277-278, L298, L301-310, L318-362, L368-369, L374-380 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_react_library_cards.py` | +32 −0 | L180, L186-216 |
| modified | `tests/test_react_run_activity.py` | +529 −0 | L1-2, L347-873 |
| modified | `tests/test_run_expectations_documents.py` | +238 −1 | L6-7, L12, L151-385 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/scripts/connected-proof.mjs` | +7 −5 | L2059-2060, L2062-2063, L2065, removed after L2067, L2069-2070 |
| modified | `web/src/clean-sheet/NotificationsDrawer.tsx` | +104 −4 | L14, L25-94, L267-268, L304-307, L310, L353-356, L366, L368-372, L395-402, L478-485 |
| modified | `web/src/components/application/modals/modal.tsx` | +2 −2 | L40-41 |
| added | `web/src/components/kit/Bento.test.tsx` | +29 −0 | L1-29 |
| modified | `web/src/components/kit/Bento.tsx` | +1 −1 | L16 |
| modified | `web/src/components/kit/ConfidenceGauge.test.tsx` | +45 −0 | L41-85 |
| modified | `web/src/components/kit/ConfidenceGauge.tsx` | +23 −4 | L43-45, removed after L48, L52-71 |
| modified | `web/src/components/kit/Segmented.tsx` | +1 −1 | L9 |
| modified | `web/src/components/pipeline/Pipeline.tsx` | +21 −9 | L21-22, L50, L82, L142, L150, L155-157, L173, L196-197, L202-203, L432-438 |
| modified | `web/src/pages/connected/AccountSettings.test.tsx` | +3 −2 | L83, L88-89 |
| modified | `web/src/pages/connected/AccountSettings.tsx` | +1 −1 | L77 |
| modified | `web/src/pages/connected/HelpPage.test.tsx` | +46 −9 | L1, L10-12, L16-21, L23-25, L27-29, L50-79 |
| modified | `web/src/pages/connected/HelpPage.tsx` | +248 −83 | L1-2, L5, L9-55, L58-97, L100-111, L114-115, L118-128, L131-247, removed after L248, L250-254, L256-266 |
| modified | `web/src/pages/connected/IssuerNameLink.tsx` | +2 −1 | L3, L33 |
| modified | `web/src/pages/connected/LibraryIndex.tsx` | +4 −4 | L276, L287, L290-291 |
| modified | `web/src/pages/connected/ReportContent.moduleLead.test.tsx` | +20 −9 | L1-2, L6-9, L16, L22, L27-29, L33-41 |
| modified | `web/src/pages/connected/ReportContent.records.test.tsx` | +10 −5 | L233-236, L279-280, L283-284, L304-305 |
| modified | `web/src/pages/connected/ReportContent.tsx` | +71 −59 | L5, L12-13, L801-828, L836, L843, L845, L849-871, L873, L876-887, L890 |
| modified | `web/src/pages/connected/ReportLibrary.calendarFilter.audit.test.tsx` | +11 −6 | L99, removed after L104, L106-109, L121, L124, L127, L129, L132, L136 |
| modified | `web/src/pages/connected/ReportLibrary.decisions.test.tsx` | +5 −2 | L279, L288-291 |
| modified | `web/src/pages/connected/ReportLibrary.design.test.tsx` | +10 −6 | L575, L587-591, L605, L611, L644-645 |
| modified | `web/src/pages/connected/ReportLibrary.overview.test.tsx` | +2 −2 | L137, L142 |
| modified | `web/src/pages/connected/ReportLibrary.tsx` | +74 −22 | L38-46, L59, L173-195, L198-200, L384, L483, L629-633, L647-651, L660-681, L725-726, L730, L1206 |
| modified | `web/src/pages/connected/ReportLibrary.wayfinding.test.tsx` | +11 −0 | L297-307 |
| modified | `web/src/pages/connected/RunActivity.tsx` | +81 −37 | L14, L16, L21, L35-37, L39-40, L46-49, L51-55, L57, L71, L150-183, L217-230, L252-257, L342, L354-360 |
| added | `web/src/pages/connected/RunC12.test.tsx` | +622 −0 | L1-622 |
| modified | `web/src/pages/connected/RunProgress.tsx` | +43 −9 | L298, L310-317, L349-371, L377, L673, L682, L727-731, L733, L740, L898 |
| modified | `web/src/pages/connected/api.ts` | +11 −1 | L286, L332-333, L1118-1125 |
| modified | `web/src/pages/connected/layout.tsx` | +1 −1 | L8 |
| modified | `web/src/pages/connected/libraryTable/CompletenessChips.tsx` | +15 −2 | L60-67, L81, L89-94 |
| modified | `web/src/pages/connected/libraryTable/EvidenceHub.test.tsx` | +23 −2 | L228-235, L244-248, L250-259 |
| modified | `web/src/pages/connected/libraryTable/EvidenceHubTab.tsx` | +67 −21 | removed after L2, L33-37, L54-55, L61, L74-132 |
| modified | `web/src/pages/connected/libraryTable/LibraryTable.test.tsx` | +1 −1 | L179 |
| modified | `web/src/pages/connected/libraryTable/LibraryTable.tsx` | +188 −31 | L1-9, L11, L333-377, L399, L468-472, L480, L482, L484, L486-489, L491, L500-534, L568-570, L579-613, L615-617, L619-627, L629-662 |
| added | `web/src/pages/connected/libraryTable/LibraryTable.w03.test.tsx` | +141 −0 | L1-141 |
| modified | `web/src/pages/connected/libraryTable/columns.tsx` | +13 −6 | L60, L66-73, L154-155, L216, L218 |
| modified | `web/src/pages/connected/report.auditFollowups.test.tsx` | +3 −4 | L253, L255-256 |
| modified | `web/src/pages/connected/report/BreakPoints.test.tsx` | +5 −0 | L521-525 |
| modified | `web/src/pages/connected/report/BreakPoints.tsx` | +16 −2 | L2, L8-14, L283-290 |
| added | `web/src/pages/connected/report/Calendar.crowding.test.tsx` | +165 −0 | L1-165 |
| added | `web/src/pages/connected/report/Calendar.pagination.test.tsx` | +153 −0 | L1-153 |
| modified | `web/src/pages/connected/report/Calendar.tsx` | +70 −4 | L3, L468-469, L473, L477, L497, L503-504, L612-618, L627-634, L646-653, L661-694, L826, L828-831 |
| modified | `web/src/pages/connected/report/CapitalStructureView.tsx` | +152 −25 | L35-39, L42-46, L48, L205-215, L224, L253, L255-256, L258-259, L273, L293-364, L366-371, L417, L466, L477, L479, L482, L519-558 |
| modified | `web/src/pages/connected/report/Changes.test.tsx` | +1 −0 | L309 |
| modified | `web/src/pages/connected/report/Changes.tsx` | +12 −9 | L605, L617-627 |
| added | `web/src/pages/connected/report/CommentaryGrid.test.tsx` | +167 −0 | L1-167 |
| added | `web/src/pages/connected/report/CommentaryGrid.tsx` | +216 −0 | L1-216 |
| modified | `web/src/pages/connected/report/CompanyProfile.test.tsx` | +117 −0 | L184-300 |
| modified | `web/src/pages/connected/report/CompanyProfile.tsx` | +252 −24 | L2-11, L29-201, L204-256, L263-264, L267-269, L287, L306-315 |
| modified | `web/src/pages/connected/report/Downside.test.tsx` | +22 −0 | L843-864 |
| modified | `web/src/pages/connected/report/Downside.tsx` | +18 −5 | L394, L462-463, L656-661, L664, L673-680 |
| modified | `web/src/pages/connected/report/Evidence.redo.test.tsx` | +14 −0 | L823-836 |
| added | `web/src/pages/connected/report/EvidenceGaps.dedup.test.tsx` | +117 −0 | L1-117 |
| modified | `web/src/pages/connected/report/EvidenceGaps.tsx` | +31 −16 | L2, L69-91, L104, L110, L121-125 |
| modified | `web/src/pages/connected/report/EvidenceTrust.tsx` | +9 −1 | L2, L18-24, L61 |
| modified | `web/src/pages/connected/report/Forecast.layout.test.tsx` | +155 −4 | L88, L91, removed after L94, L97, L102, L104-105, L112-260 |
| modified | `web/src/pages/connected/report/Forecast.tsx` | +52 −35 | L418-420, L594, L667-697, L701, L734, L736, removed after L740, L756, L758, L909-910, L938-947 |
| modified | `web/src/pages/connected/report/ForecastAssumptions.tsx` | +2 −2 | L334, L340 |
| modified | `web/src/pages/connected/report/ForecastBreaks.test.tsx` | +434 −1 | L6-11, L808-1235 |
| modified | `web/src/pages/connected/report/ForecastBreaks.tsx` | +86 −1 | L2, L16, L20, L25, L525-526, L530, L533-534, L538, L544-606, L611, L633, L1167, L1178, L1187-1195 |
| modified | `web/src/pages/connected/report/ForecastHeader.test.tsx` | +96 −2 | L294, removed after L296, L298, L408, L411-503 |
| modified | `web/src/pages/connected/report/ForecastHeader.tsx` | +27 −14 | L4, L149, L154, L159, L205, L208, L216, L237, removed after L239, L241, L319, L415-419, L438, L471-477, L481, L551, L554, L577 |
| modified | `web/src/pages/connected/report/ForecastPlanningGrid.test.tsx` | +21 −0 | L83-103 |
| modified | `web/src/pages/connected/report/ForecastPlanningGrid.tsx` | +97 −71 | L7, L38, L43-49, L78-98, L100-106, L108-109, L111-119, L122-125, L127-129, L131, L133-144, L146-166, L168-174, L176 |
| modified | `web/src/pages/connected/report/MacroSensitivity.test.tsx` | +70 −1 | L2, L5, L256-323 |
| modified | `web/src/pages/connected/report/MacroSensitivity.tsx` | +69 −13 | L1-2, L772-815, L819-841 |
| modified | `web/src/pages/connected/report/ModuleFrame.findings.answerKey.test.tsx` | +20 −22 | L1-3, L54-67, L70, removed after L71, L75-76 |
| modified | `web/src/pages/connected/report/ModuleFrame.findingsO20.answerKey.test.tsx` | +9 −12 | L1-4, L74, L78, L81-82, L86 |
| modified | `web/src/pages/connected/report/ModuleFrame.leadLess.test.tsx` | +6 −8 | L1-4, L58, removed after L59, removed after L60, L62 |
| modified | `web/src/pages/connected/report/ModuleFrame.leadList.test.tsx` | +28 −24 | L1-4, L82-84, L91-92, L97-98, L101, L103-104, L106, L109, L121, L123-126, L129, L136-138, L141-143 |
| modified | `web/src/pages/connected/report/ModuleFrame.tsx` | +193 −224 | L2, removed after L3, removed after L24, removed after L25, L40, L55, L93-95, L99-101, removed after L117, L121-139, removed after L144, removed after L161, L170, L173, L180, L192-193, L195-206, L504-505, removed after L511, L517-518, L520, L522-528, L749-884 |
| modified | `web/src/pages/connected/report/ModuleRecords.test.tsx` | +28 −0 | L779-806 |
| modified | `web/src/pages/connected/report/ModuleRecords.tsx` | +9 −1 | L543, L554, L558-564 |
| modified | `web/src/pages/connected/report/Modules.currency.test.tsx` | +9 −4 | L5, L45-52 |
| modified | `web/src/pages/connected/report/Modules.frame.test.tsx` | +28 −8 | L314-317, L338-343, L345, L347, L349, L351-357, L364, L366, L368-370, L375, L377, L379 |
| added | `web/src/pages/connected/report/Modules.narrative.answerKey.test.tsx` | +177 −0 | L1-177 |
| modified | `web/src/pages/connected/report/Modules.order.test.tsx` | +1 −1 | L148, removed after L151 |
| modified | `web/src/pages/connected/report/Modules.test.tsx` | +173 −0 | L5, L7, L723-893 |
| modified | `web/src/pages/connected/report/Modules.tsx` | +124 −18 | L1, L8, L12, L23, L40, L46, L51, L133-141, L144-161, L165, L181-183, L238-239, L247-248, L253, L266-267, L275-276, L325-354, L397, L410-452, L510, L636-637 |
| added | `web/src/pages/connected/report/News.pr3.test.tsx` | +269 −0 | L1-269 |
| modified | `web/src/pages/connected/report/News.test.tsx` | +2 −2 | L388, L401 |
| modified | `web/src/pages/connected/report/News.tsx` | +62 −62 | removed after L0, L8, removed after L50, removed after L56, removed after L58, L69, L73, L79-80, L86, L96, L114, L118, L122-124, L138-140, L150, L152, L156, L159-161, L163-165, L196-199, L272, L276, L289-292, L385, L402-421, L436, L461, L465, removed after L475, L494, L530, L556, L558 |
| modified | `web/src/pages/connected/report/PublishedTrace.tsx` | +13 −3 | L16-22, removed after L37, L133, L148-151, L153 |
| added | `web/src/pages/connected/report/PublishedTrace.w08.test.tsx` | +339 −0 | L1-339 |
| added | `web/src/pages/connected/report/ShapedNarrative.test.tsx` | +291 −0 | L1-291 |
| added | `web/src/pages/connected/report/ShapedNarrative.tsx` | +168 −0 | L1-168 |
| modified | `web/src/pages/connected/report/answerKey.I2.test.tsx` | +22 −24 | L1-4, L46, L49, L52-62, L65, L69-70, L97, removed after L99, L101 |
| added | `web/src/pages/connected/report/claimSplit.ts` | +157 −0 | L1-157 |
| modified | `web/src/pages/connected/report/forecastData.ts` | +215 −1 | L3, L31, L33, L245-456 |
| modified | `web/src/pages/connected/report/forecastDrivers.ts` | +9 −7 | L279-281, L285-288, L357, L362 |
| modified | `web/src/pages/connected/report/leadlessProse.answerKey.test.tsx` | +6 −9 | L1-4, L115, removed after L118, L122 |
| modified | `web/src/pages/connected/report/leads/BusinessCapitalTimeline.test.tsx` | +98 −0 | L162-259 |
| modified | `web/src/pages/connected/report/leads/BusinessCapitalTimeline.tsx` | +2 −2 | L42, L48 |
| modified | `web/src/pages/connected/report/leads/businessCapital.ts` | +78 −27 | L1, L8-17, L22-23, L29-41, L54-59, L61-62, L69-74, L78-82, L86-94, L162-167, L169-174, L176, L180, L183, L185-188, L191, L212, L241-242, L244 |
| modified | `web/src/pages/connected/report/leads/businessStructureData.ts` | +69 −12 | L1, removed after L3, L6, L8-9, L11-12, L14-15, L18-22, L54-99, L101, L105, L107-110, L114-116, L122 |
| modified | `web/src/pages/connected/report/leads/committee.page.test.tsx` | +37 −23 | L116-117, removed after L119, L122, L154, L157-162, removed after L163, L208-220, L222-223, L225, L228, L231, L235-238, L240, L246, L324-325, removed after L326, L329 |
| modified | `web/src/pages/connected/report/leads/committee.tsx` | +0 −15 | removed after L592 |
| modified | `web/src/pages/connected/report/leads/cp1a.test.tsx` | +79 −4 | L9, L110-111, L114-115, L118-119, L580-651 |
| modified | `web/src/pages/connected/report/leads/cp1a.tsx` | +0 −18 | removed after L0, removed after L35, removed after L124 |
| modified | `web/src/pages/connected/report/leads/cp2.fixed.test.tsx` | +3 −1 | L123-124, L126 |
| modified | `web/src/pages/connected/report/leads/cp2.tsx` | +149 −84 | L84-138, L151-156, L158, L174, L177, L179-180, L182-185, L187, L221, L227-239, L247-248, L261-266, L270, L272, L289-290, L343, L347-349, L352, L950-953, L957-960, L965-971, L975-990, removed after L991, removed after L1038, L1049-1063, L1100, removed after L1114 |
| added | `web/src/pages/connected/report/leads/cp2.w04.test.tsx` | +395 −0 | L1-395 |
| modified | `web/src/pages/connected/report/leads/cp2a.tsx` | +1 −22 | removed after L3, L8, removed after L131, removed after L135 |
| modified | `web/src/pages/connected/report/leads/cp2d.test.tsx` | +3 −4 | removed after L18, L121, L243, L297 |
| modified | `web/src/pages/connected/report/leads/cp2d.tsx` | +0 −8 | removed after L107 |
| modified | `web/src/pages/connected/report/leads/cp2e.test.tsx` | +9 −1 | removed after L42, L704-712 |
| modified | `web/src/pages/connected/report/leads/cp2e.tsx` | +0 −8 | removed after L509 |
| modified | `web/src/pages/connected/report/leads/cp2g.test.tsx` | +20 −1 | L297, L299, L354-371 |
| modified | `web/src/pages/connected/report/leads/cp2g.tsx` | +5 −3 | removed after L2, L12-16, removed after L35 |
| modified | `web/src/pages/connected/report/leads/cp2gSlots.ts` | +1 −37 | removed after L0, L2, removed after L21 |
| modified | `web/src/pages/connected/report/leads/cp2h.test.tsx` | +1 −7 | L106 |
| modified | `web/src/pages/connected/report/leads/cp2h.tsx` | +0 −8 | removed after L184 |
| modified | `web/src/pages/connected/report/leads/cp3.test.tsx` | +9 −3 | L180-184, L186-189 |
| modified | `web/src/pages/connected/report/leads/cp3.tsx` | +1 −12 | L14, removed after L122 |
| modified | `web/src/pages/connected/report/leads/cp3Slots.ts` | +2 −22 | removed after L0, L2, removed after L6, L16, removed after L32 |
| modified | `web/src/pages/connected/report/leads/cp3c.test.tsx` | +1 −7 | L191, removed after L289 |
| modified | `web/src/pages/connected/report/leads/cp3c.tsx` | +0 −14 | removed after L415 |
| modified | `web/src/pages/connected/report/leads/cp4.test.tsx` | +0 −1 | removed after L286 |
| modified | `web/src/pages/connected/report/leads/cp4.tsx` | +33 −19 | L1, L204-206, L211, L213-227, L241-251, L259, L261, removed after L268 |
| added | `web/src/pages/connected/report/leads/cp4.w03.test.tsx` | +81 −0 | L1-81 |
| modified | `web/src/pages/connected/report/leads/cp4c.tsx` | +0 −13 | removed after L468 |
| modified | `web/src/pages/connected/report/leads/cpdr.test.tsx` | +4 −3 | L110, L112, L156-157 |
| modified | `web/src/pages/connected/report/leads/cpdr.tsx` | +0 −8 | removed after L181 |
| modified | `web/src/pages/connected/report/leads/earningsDelta.test.tsx` | +128 −0 | L22-23, L1783-1908 |
| modified | `web/src/pages/connected/report/leads/earningsDelta.tsx` | +248 −65 | L6, L8, L11, L19, L153-177, L189-211, L213-241, L253, L264, L275, L369-374, L387-441, L615, L618-620, L630, L632-635, L638, L642-683, L693-743 |
| modified | `web/src/pages/connected/report/leads/earningsDeltaData.ts` | +27 −2 | L1, L3, L81-82, L317, L321-335, L346, L390, L467, L485, L620, L635, L651 |
| modified | `web/src/pages/connected/report/leads/earningsQuality.test.tsx` | +205 −1 | L7, L12-13, L741-942 |
| modified | `web/src/pages/connected/report/leads/earningsQuality.tsx` | +65 −16 | L11, L57-58, L93, L353-355, L357, L361, L368, L375-392, L404, L407, L434-439, L451, L458, L465-469, L474-485, L515-516, L519, L535-541 |
| modified | `web/src/pages/connected/report/leads/earningsQualityData.ts` | +74 −20 | L602, L608-613, L664-701, L710-713, L723-729, L737-738, L753-755, L760, L763-774 |
| modified | `web/src/pages/connected/report/leads/foundation/CashLadder.test.tsx` | +172 −29 | L519, L523-532, L536-544, L552-556, removed after L568, L571, L586-601, L879-1008 |
| modified | `web/src/pages/connected/report/leads/foundation/CashLadder.tsx` | +74 −19 | L1-2, L69-89, L91, L144-164, L180-189, L191-209 |
| modified | `web/src/pages/connected/report/leads/foundation/Gauges.test.tsx` | +128 −3 | L3-6, L9-11, L55-175 |
| modified | `web/src/pages/connected/report/leads/foundation/Gauges.tsx` | +7 −4 | L214-219, L224 |
| modified | `web/src/pages/connected/report/leads/foundation/Margins.tsx` | +2 −2 | removed after L6, L16, L48 |
| added | `web/src/pages/connected/report/leads/foundation/capitalStructureView.test.tsx` | +172 −0 | L1-172 |
| modified | `web/src/pages/connected/report/leads/foundation/foundationData.test.ts` | +49 −0 | L44, L1630-1677 |
| modified | `web/src/pages/connected/report/leads/foundation/ladderGeometry.ts` | +8 −4 | L33-34, L36-40, L140 |
| modified | `web/src/pages/connected/report/leads/foundation/periodKind.tsx` | +87 −10 | L4, L7, L26-68, L75-80, L89-94, L113-122, L126-138, L164, L191-195, L324 |
| modified | `web/src/pages/connected/report/leads/foundation/template.test.tsx` | +5 −5 | removed after L42, L149, L171-174 |
| modified | `web/src/pages/connected/report/leads/foundation/template.tsx` | +11 −76 | removed after L0, removed after L1, L3, L14, removed after L27, L72-79, L113, removed after L142 |
| modified | `web/src/pages/connected/report/leads/kit/slotContent.tsx` | +4 −4 | L22-25 |
| modified | `web/src/pages/connected/report/leads/leadlessProse.test.tsx` | +13 −20 | L1-4, L28-30, L50, L58-59, L115, L122, L124 |
| modified | `web/src/pages/connected/report/leads/parts.tsx` | +1 −1 | L1334 |
| modified | `web/src/pages/connected/report/leads/peerBenchmark.test.tsx` | +218 −0 | L580-797 |
| modified | `web/src/pages/connected/report/leads/peerBenchmark.tsx` | +130 −13 | L69, L80-84, L107-193, L368-372, L403, L418-420, L446-458, L460-461, L463-475 |
| modified | `web/src/pages/connected/report/leads/peerBenchmarkData.ts` | +223 −6 | L87-95, L119-316, L392-397, L413-420, L440, L469 |
| modified | `web/src/pages/connected/report/leads/registry.test.ts` | +0 −3 | removed after L23, removed after L30, removed after L39 |
| modified | `web/src/pages/connected/report/leads/securityMatrix.tsx` | +369 −44 | L1-2, L5-12, L14-19, L22, L177, L199-206, L208-220, L290-555, L570, L577-585, L588, L590-607, removed after L608, L610-644 |
| added | `web/src/pages/connected/report/leads/securityMatrix.w09.test.tsx` | +169 −0 | L1-169 |
| modified | `web/src/pages/connected/report/leads/shortSnapshot.test.tsx` | +9 −7 | L596-597, L599-602, L616-618 |
| modified | `web/src/pages/connected/report/leads/shortSnapshot.tsx` | +0 −13 | removed after L6, removed after L315 |
| modified | `web/src/pages/connected/report/leads/sourceReadiness.test.tsx` | +5 −1 | removed after L455, L585-589 |
| modified | `web/src/pages/connected/report/leads/sourceReadiness.tsx` | +2 −15 | L7, L237, removed after L241 |
| modified | `web/src/pages/connected/report/leads/validation.page.test.tsx` | +48 −26 | L40-84, L131, removed after L132, L136-137 |
| modified | `web/src/pages/connected/report/leads/validation.test.tsx` | +0 −1 | removed after L702 |
| modified | `web/src/pages/connected/report/leads/validation.tsx` | +0 −12 | removed after L726 |
| modified | `web/src/pages/connected/report/moduleRecordsModel.test.ts` | +25 −0 | L1049-1073 |
| modified | `web/src/pages/connected/report/moduleRecordsModel.ts` | +4 −1 | L117, L131, L147, L163 |
| modified | `web/src/pages/connected/report/moduleSlotRows.ts` | +18 −2 | L4, L26, L29, L32-45, L66 |
| added | `web/src/pages/connected/report/narrativeModel.answerKey.test.ts` | +230 −0 | L1-230 |
| added | `web/src/pages/connected/report/narrativeModel.ts` | +157 −0 | L1-157 |
| modified | `web/src/pages/connected/report/newsModel.ts` | +85 −27 | L41-42, L103-149, L152, L179-181, L350-381 |
| modified | `web/src/pages/connected/report/overview/CallRow.tsx` | +76 −82 | L21, L61-62, L64-66, removed after L71, L73-74, removed after L77, L80-81, L94, L105-134, L136-142, L226-227, L230, L233-234, L236, removed after L237, L239-241, L289, L384-385, L397-401, removed after L404, L406-407, L409, L412, L425-426, L506, L578, L580-582 |
| added | `web/src/pages/connected/report/overview/DatesRow.dedup.test.tsx` | +128 −0 | L1-128 |
| modified | `web/src/pages/connected/report/overview/DatesRow.tsx` | +119 −4 | L26-110, L112-114, L116, L118-147 |
| modified | `web/src/pages/connected/report/overview/JudgementRow.tsx` | +83 −50 | L3, removed after L7, L103-104, L106, L124-125, L136-139, removed after L140, L145-148, L151, L153, L157-160, L162-179, L190, L204-205, L207-215, removed after L222, L224, L226-257 |
| added | `web/src/pages/connected/report/overview/ModuleViewsRow.answerKey.test.tsx` | +156 −0 | L1-156 |
| added | `web/src/pages/connected/report/overview/ModuleViewsRow.tsx` | +151 −0 | L1-151 |
| modified | `web/src/pages/connected/report/overview/OverviewPassage.tsx` | +33 −30 | L1, L3, L7-8, L13-16, removed after L17, L21-25, L27-35, removed after L37, L39, L41-50 |
| added | `web/src/pages/connected/report/overview/StressRow.svgIds.test.tsx` | +92 −0 | L1-92 |
| modified | `web/src/pages/connected/report/overview/StressRow.tsx` | +29 −7 | L1, L134, L140, L152, L193, L199, L211-220, L257, L273, L301-308, L338, L373, L400 |
| modified | `web/src/pages/connected/report/overview/callRow.review.test.tsx` | +17 −20 | L214-216, L259, L266-269, L291, L335, L340-343, L464-466 |
| modified | `web/src/pages/connected/report/overview/callRows.test.tsx` | +40 −16 | L165-174, L185, L188, L279-280, L284-303, L307-308, L313-316 |
| added | `web/src/pages/connected/report/overview/creditGaugeData.c09.test.ts` | +180 −0 | L1-180 |
| modified | `web/src/pages/connected/report/overview/creditGaugeData.ts` | +10 −4 | L94-96, L143-146, L148, removed after L151, L155, L188 |
| modified | `web/src/pages/connected/report/overview/disclosureCue.answerKey.test.tsx` | +21 −3 | L163-167, L169-183, L186 |
| deleted | `web/src/pages/connected/report/overview/drawnFigures.test.ts` | +0 −115 | — |
| deleted | `web/src/pages/connected/report/overview/drawnFigures.ts` | +0 −122 | — |
| modified | `web/src/pages/connected/report/overview/judgementRow.test.tsx` | +38 −19 | L88, L102-103, L108, L110-114, L185, L213-218, L220, L222, L225-244 |
| modified | `web/src/pages/connected/report/overview/leadLess.test.tsx` | +21 −12 | L100-102, L109, L112-115, L119, L122-126, L129, L131-136 |
| modified | `web/src/pages/connected/report/overview/overviewFixes.answerKey.test.tsx` | +16 −8 | L115-130 |
| modified | `web/src/pages/connected/report/overview/read.ts` | +16 −1 | L4, L8-9, L37-43, L54, L63-66, L70 |
| modified | `web/src/pages/connected/reportView.test.ts` | +165 −4 | L1, L17, L1159-1200, L1202-1222, L1226-1325 |
| modified | `web/src/pages/connected/reportView.ts` | +73 −9 | L2-3, L6, L167-203, L205-207, L221-222, L230, L234, L237-250, L257-268 |
| modified | `web/src/pages/connected/runActivityParts.tsx` | +101 −3 | L15, L25-66, L110, L228, L292-347 |
| modified | `web/src/pages/connected/runProgressParts.tsx` | +39 −4 | L151, L577-578, L588-614, L622-623, L625-626, L630, L635-637, L687 |
| modified | `web/src/pages/connected/start/DocumentsStep.test.tsx` | +20 −0 | L222-241 |
| modified | `web/src/pages/connected/start/DocumentsStep.tsx` | +8 −2 | L435, L441-447 |
| modified | `web/src/pages/connected/start/IntakePanels.tsx` | +20 −6 | L24, L106-114, L161, L257-262, L319-321 |
| modified | `web/src/pages/connected/start/ReadinessRail.test.tsx` | +3 −0 | L160-162 |
| modified | `web/src/pages/connected/start/ReadinessRail.tsx` | +4 −4 | L96, L104, L129, L147 |
| modified | `web/src/pages/connected/start/ReviewStep.test.tsx` | +4 −0 | L269-272 |
| modified | `web/src/pages/connected/start/S3.impeccable.audit.test.tsx` | +81 −2 | L9-16, L211, L214-285 |
| modified | `web/src/pages/connected/start/intake.ts` | +6 −2 | L82-83, L87-89, L456 |
| added | `web/src/pages/connected/visuals/EdgeMap.layout.test.tsx` | +191 −0 | L1-191 |
| modified | `web/src/pages/connected/visuals/EdgeMap.tsx` | +370 −107 | L7-8, L21-22, L25-26, L29-32, L42, L48, L52-61, L63, L68-72, L74, L80-102, L106, L121, L138-164, L168, L174, L176-178, L182-280, L286-289, L292-295, L299-300, L302-313, L316-319, L323-328, L330, L336-342, L351-352, L354, L357, L363-375, L377, L379-380, L386-395, L397-408, L412-414, L417-422, L424-441, L443-472, L474-508, L553-557, L571-576 |
| modified | `web/src/pages/connected/visuals/EventAxis.tsx` | +121 −26 | L26-27, L37, L199-200, L204-205, L212-227, L243, L251-281, L283-292, L316-317, L326-327, L330, L333-341, L344-355, L414, L437-441, L491, L509, L539, L546, L562-563, L650-657, L851-856, L911, L957, L959, L964 |
| added | `web/src/pages/connected/visuals/EventAxis.w11.test.tsx` | +150 −0 | L1-150 |
| modified | `web/src/pages/connected/visuals/ForecastGrid.test.tsx` | +13 −0 | L200-212 |
| modified | `web/src/pages/connected/visuals/ForecastGrid.tsx` | +29 −5 | L9, L12, L121-122, L143-146, L556, L566-569, L582-594, L596, L601, L631 |
| modified | `web/src/pages/connected/visuals/ForecastPath.labels.test.tsx` | +102 −0 | L157-258 |
| modified | `web/src/pages/connected/visuals/ForecastPath.tsx` | +52 −15 | L257-258, L273, L281, L297-300, L303, L478-482, L484-500, L503-504, L506, L714-725, L1359, L1463, L1472, L1497, L1502, L1509 |
| modified | `web/src/pages/connected/visuals/ForecastStatement.test.tsx` | +66 −0 | L1463-1528 |
| modified | `web/src/pages/connected/visuals/ForecastStatement.tsx` | +17 −13 | L2, removed after L28, L334-346, L407, L647, L763 |
| modified | `web/src/pages/connected/visuals/ForecastTable.test.tsx` | +68 −0 | L290-357 |
| modified | `web/src/pages/connected/visuals/ForecastTable.tsx` | +18 −6 | L2, L122-123, L128-129, removed after L132, L135-141, L145-146, L148, L196-197, L391 |
| added | `web/src/pages/connected/visuals/forecastCellFormat.ts` | +125 −0 | L1-125 |
| added | `web/src/pages/connected/workbench/ChartsCompare.w06.test.tsx` | +474 −0 | L1-474 |
| modified | `web/src/pages/connected/workbench/CoverageWorkbench.tsx` | +3 −3 | L99, L101, L838 |
| modified | `web/src/pages/connected/workbench/CreditRiskLens.test.tsx` | +115 −3 | L184, L199-215, L225-246, L250-324 |
| modified | `web/src/pages/connected/workbench/CreditRiskLens.tsx` | +1 −1 | L30 |
| modified | `web/src/pages/connected/workbench/MaturityCovenantsCards.tsx` | +150 −29 | L1-2, L120-133, L135-139, L141-144, L146-150, L169-171, L181, L185, L223-272, L308, L321, L329, L335-370, L379-390, L396, L400, L434-437, L447-449, L452-456 |
| modified | `web/src/pages/connected/workbench/MonitorKpiRow.tsx` | +1 −1 | L91 |
| modified | `web/src/pages/connected/workbench/MonitorLens.core.test.tsx` | +131 −1 | L4-6, L8, L164-290 |
| modified | `web/src/pages/connected/workbench/MonitorLens.tsx` | +2 −2 | L200, L219 |
| modified | `web/src/pages/connected/workbench/MonitorRatingTabbedCard.tsx` | +44 −6 | L4, L243-252, L416, L436-439, L463-490 |
| modified | `web/src/pages/connected/workbench/MonitorScorecardCard.tsx` | +29 −1 | L100, L120-147 |
| modified | `web/src/pages/connected/workbench/OverlaidTrendsOverlays.test.tsx` | +11 −9 | L93, L129-131, L134, L139, L154-158 |
| modified | `web/src/pages/connected/workbench/OverlaidTrendsView.test.tsx` | +13 −8 | L116, L118, L120-124, L201-206 |
| modified | `web/src/pages/connected/workbench/OverlaidTrendsView.tsx` | +432 −37 | L1, L4-6, L8, L10, L12, L18, L63-64, L66-67, L69, L72-226, L228-347, L354, L433, L441-449, L459-462, L476-477, L488-553, L563-582, L600-602, L647-657, L660-680, L683-688 |
| modified | `web/src/pages/connected/workbench/QualitativeLens.test.tsx` | +78 −0 | L321-398 |
| modified | `web/src/pages/connected/workbench/QualitativeLens.tsx` | +141 −34 | L18-19, L22, L46-101, L119-145, L149, L152, L167, L174, L198, L302-312, L316, L329-366 |
| modified | `web/src/pages/connected/workbench/ScatterAndCurveView.tsx` | +43 −8 | L4, L24-29, L82, L109-114, L128, L160-169, L262-274, L300-304 |
| modified | `web/src/pages/connected/workbench/SideBySideCompareView.tsx` | +29 −9 | L9, L17, L28-39, L43-48, L51, L54-59, L101, L156 |
| modified | `web/src/pages/connected/workbench/TrendPlot.tsx` | +44 −8 | L4-5, L12-18, L20-34, L38-43, L59-60, L62-71, L78-79 |
| modified | `web/src/pages/connected/workbench/WorkbenchBentoCard.tsx` | +3 −3 | L21, L84, L86 |
| modified | `web/src/pages/connected/workbench/trendsHelpers.ts` | +48 −5 | L5-35, L38-50, L87-90 |
| modified | `web/src/pages/library/parts/TraceDrawer.tsx` | +12 −3 | L8, L48, L50, L84-86, L93-98 |
| added | `web/src/pages/library/parts/TraceDrawer.w08.test.tsx` | +461 −0 | L1-461 |
| modified | `web/src/pages/library/parts/TraceParts.tsx` | +226 −16 | L1, L37-38, L61-69, L74-86, L196-325, L328, L331, L369-370, L374-375, L397-402, L460-504, L507-509, L514-515, L519-520, L528-534 |
| modified | `web/src/pages/run/start/Start.tsx` | +3 −3 | L113-114, L148 |
| modified | `web/src/pages/signal/FeedControls.tsx` | +102 −15 | L3, L121-122, L135-136, L142-143, L195-285, L287, L300, L306-307 |
| modified | `web/src/pages/signal/FeedPage.tsx` | +10 −0 | L1124-1133 |
| modified | `web/src/pages/signal/SettingsPage.tsx` | +3 −9 | L1, L276, removed after L278, L281 |
| added | `web/src/pages/signal/SignalC12.test.tsx` | +62 −0 | L1-62 |
| modified | `web/src/pages/signal/settings/IssuersSection.tsx` | +1 −1 | L51 |
| modified | `web/src/pages/signal/settings/SourcesSection.tsx` | +1 −1 | L142 |
| modified | `web/src/pages/signal/sources.test.tsx` | +3 −3 | L164, L169-170 |
| modified | `web/src/styles/clean-sheet-modules.css` | +16 −8 | L16-18, L98-110 |
| added | `web/src/styles/clean-sheet-modules.rail.test.ts` | +42 −0 | L1-42 |
| modified | `web/src/styles/clean-sheet.css` | +11 −0 | L122-132 |
| modified | `web/src/utils/notation.contract.test.ts` | +0 −1 | removed after L53 |
