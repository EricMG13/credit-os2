# Changes for the work PC

From `861ada4fb8af` (the version the work PC last adapted) to `287156035db9` (2026-12-04T17:31:04Z). 36 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `e7fd31d20` 2026-12-04 docs(work-pc): change pack for 861ada4fb
- `287156035` 2026-12-04 fix(report): compact period labels on Financial foundation tiles (S8, 2/2) (Merge pull request #414 from EricMG13/fix/audit-s8b-foundation)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/scripts/connected-proof.mjs` | +2 −1 | L1425, L1428 |
| modified | `web/src/pages/connected/report/answerKey.G28.ltm.test.tsx` | +2 −2 | L114, L125 |
| added | `web/src/pages/connected/report/leads/foundation/CapitalLadder.periodLabels.audit.test.tsx` | +28 −0 | L1-28 |
| modified | `web/src/pages/connected/report/leads/foundation/CashLadder.fidelity.test.tsx` | +4 −4 | L41-44 |
| modified | `web/src/pages/connected/report/leads/foundation/CashLadder.test.tsx` | +16 −23 | L128, L257, L279, L286, L319, L334-335, L368, L522, L545, L581, L590, L723, L746-747, L797 |
| modified | `web/src/pages/connected/report/leads/foundation/CashLadder.tsx` | +7 −4 | L1, L47, L49, L142, L147-149 |
| modified | `web/src/pages/connected/report/leads/foundation/DebtStack.tsx` | +4 −1 | L1, L530-532 |
| modified | `web/src/pages/connected/report/leads/foundation/EarningsDebt.test.tsx` | +31 −30 | L86, L117-119, L148, L176, L203, L224, L248, L285, L341, L474-475, L481, L539, L546-548, L595, L608, L631, L633-634, L636, L643, L652, L662, L680, L688, L691-692 |
| modified | `web/src/pages/connected/report/leads/foundation/EarningsDebt.tsx` | +17 −7 | L1, L70, L182, L489-496, L501, L541-543, L549, L558 |
| modified | `web/src/pages/connected/report/leads/foundation/Foundation.comparison.fidelity.test.tsx` | +8 −8 | L34, L62, L152, L219, L259, L277, L326, L374 |
| modified | `web/src/pages/connected/report/leads/foundation/Foundation.test.tsx` | +14 −16 | L261, L263, L265, L268, L276, L291-293, L295, L300, L303, L315, L318, L329 |
| modified | `web/src/pages/connected/report/leads/foundation/InterestCover.fidelity.test.tsx` | +6 −6 | L106, L121, L124, L194, L201-202 |
| modified | `web/src/pages/connected/report/leads/foundation/InterestCover.test.tsx` | +23 −23 | L82-83, L90, L95, L103, L105, L193, L213, L227, L244, L291, L298, L314-315, L320-321, L325-329, L333, L345 |
| modified | `web/src/pages/connected/report/leads/foundation/InterestCover.tsx` | +7 −3 | L1, L40, L195-199 |
| modified | `web/src/pages/connected/report/leads/foundation/Maturity.test.tsx` | +9 −9 | L127, L148-152, L168, L230, L398 |
| modified | `web/src/pages/connected/report/leads/foundation/Maturity.tsx` | +4 −3 | L1, L105, L189, L331 |
| modified | `web/src/pages/connected/report/leads/foundation/NetDebt.fidelity.test.tsx` | +3 −3 | L63, L80, L83 |
| modified | `web/src/pages/connected/report/leads/foundation/NetDebt.test.tsx` | +15 −19 | L92, L157-158, L205, L236-237, L263-264, L325, L378, L405, L431, L437, L538, L575 |
| modified | `web/src/pages/connected/report/leads/foundation/NetDebt.tsx` | +13 −5 | L1, L332, L477, L495-503, L528 |
| modified | `web/src/pages/connected/report/leads/foundation/Segments.fidelity.test.tsx` | +5 −5 | L26-28, L52, L54 |
| modified | `web/src/pages/connected/report/leads/foundation/Segments.test.tsx` | +42 −44 | L36, L67-68, L77-79, L82, L93, L103, L116-119, L148, L158, L162, L164, L168-169, L172, L191-192, L228, L297, L348, L353, L355, L371, L394, L409-410, L412, L436, L497, L531, L534, L542, L549, L551, L559, L564, L607 |
| modified | `web/src/pages/connected/report/leads/foundation/Segments.tsx` | +21 −15 | L1, L51-53, L63, L112-113, L139-140, L328, L367-368, L400, L419, L432, L452, L483, L487, L494-496 |
| modified | `web/src/pages/connected/report/leads/foundation/coverGeometry.ts` | +11 −7 | L1, L99, L104, L138-141, L173, L224, L240, L257 |
| modified | `web/src/pages/connected/report/leads/foundation/earningsDebtGeometry.ts` | +17 −10 | L1, L86, L233, L242, L246, L382-384, L401, L513-515, L531-533, L568, L631 |
| modified | `web/src/pages/connected/report/leads/foundation/earningsReading.answerKey.test.ts` | +1 −1 | L24 |
| modified | `web/src/pages/connected/report/leads/foundation/earningsReading.unlistedUnit.test.ts` | +1 −1 | L11 |
| modified | `web/src/pages/connected/report/leads/foundation/ladderGeometry.ts` | +9 −8 | L1, L136-138, L151, L154-155, L226, L289 |
| modified | `web/src/pages/connected/report/leads/foundation/maturityGeometry.ts` | +2 −1 | L1, L133 |
| modified | `web/src/pages/connected/report/leads/foundation/netDebtGeometry.ts` | +18 −7 | L1, L140, L171, L265-266, L297-302, L328-332, L415, L437 |
| modified | `web/src/pages/connected/report/leads/foundation/periodCards.test.tsx` | +4 −4 | L76, L78-80 |
| added | `web/src/pages/connected/report/leads/foundation/periodLabels.audit.test.tsx` | +55 −0 | L1-55 |
| added | `web/src/pages/connected/report/leads/foundation/periodLogic.written.audit.test.tsx` | +95 −0 | L1-95 |
| modified | `web/src/pages/connected/report/leads/foundation/periodsData.test.ts` | +3 −5 | L68-69, L71 |
| modified | `web/src/pages/connected/report/leads/foundation/periodsData.ts` | +2 −1 | L1, L283 |
| modified | `web/src/pages/connected/report/leads/foundation/realLabels.test.ts` | +8 −4 | L5, L72-75, L87-89 |
| modified | `web/src/pages/connected/report/leads/foundation/segmentsGeometry.ts` | +4 −1 | L1, L98-100 |
