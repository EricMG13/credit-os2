# Changes for the work PC

From `a36156426ce5` (the version the work PC last adapted) to `c3c1c967dfe9` (2026-12-02T00:21:02Z). 79 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `53bc1e50` 2026-12-02 docs(work-pc): change pack for a3615642
- `c3c1c967` 2026-12-02 Redo R16: Coverage page on the R15 data service (Merge pull request #308 from EricMG13/claude/redo-r16-coverage-page)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +11 −0 | L7-17 |

### .github

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.github/workflows/checks.yml` | +1 −1 | L86 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| added | `web/scripts/connected-proof-coverage.test.mjs` | +181 −0 | L1-181 |
| modified | `web/scripts/connected-proof.mjs` | +32 −10 | L2197-2224, removed after L2244, L2251-2254 |
| added | `web/src/pages/connected/Coverage.critique.test.tsx` | +906 −0 | L1-906 |
| deleted | `web/src/pages/connected/Coverage.detail.test.tsx` | +0 −99 | — |
| added | `web/src/pages/connected/Coverage.page.test.tsx` | +451 −0 | L1-451 |
| added | `web/src/pages/connected/Coverage.panel.test.tsx` | +1009 −0 | L1-1009 |
| deleted | `web/src/pages/connected/Coverage.s21-1-4.test.tsx` | +0 −55 | — |
| deleted | `web/src/pages/connected/Coverage.test.tsx` | +0 −861 | — |
| modified | `web/src/pages/connected/Coverage.tsx` | +386 −921 | L1-2, removed after L3, L5, L7, removed after L9, L11, removed after L12, L14-43, L45-49, removed after L51, L53-54, L56, L70-77, L79-107, L109-142, removed after L143, L146-169, L171-185, L187-192, L194-197, L199-214, L216, L218-235, L237-240, L242-256, L258-260, L262-267, removed after L268, L271-284, L286-317, L319-330, L333-334, L337, removed after L338, removed after L340, L343-355, L358-387, L389-395, L397-400, L402-420, L422-429, L431, L433-436, L438-441, L443-448, L450-451, removed after L455, removed after L458, L477, removed after L488 |
| added | `web/src/pages/connected/coverage/AgencyMark.tsx` | +31 −0 | L1-31 |
| deleted | `web/src/pages/connected/coverage/Controls.tsx` | +0 −54 | — |
| added | `web/src/pages/connected/coverage/FilterRail.tsx` | +274 −0 | L1-274 |
| deleted | `web/src/pages/connected/coverage/Find.s21-2-3.test.tsx` | +0 −42 | — |
| deleted | `web/src/pages/connected/coverage/Find.tsx` | +0 −174 | — |
| added | `web/src/pages/connected/coverage/GridView.tsx` | +303 −0 | L1-303 |
| deleted | `web/src/pages/connected/coverage/Headroom.test.tsx` | +0 −285 | — |
| deleted | `web/src/pages/connected/coverage/Headroom.tsx` | +0 −399 | — |
| deleted | `web/src/pages/connected/coverage/IssuerDetail.tsx` | +0 −105 | — |
| deleted | `web/src/pages/connected/coverage/LeftOut.test.tsx` | +0 −44 | — |
| deleted | `web/src/pages/connected/coverage/LeftOut.tsx` | +0 −29 | — |
| deleted | `web/src/pages/connected/coverage/Market.test.tsx` | +0 −171 | — |
| deleted | `web/src/pages/connected/coverage/Market.tsx` | +0 −131 | — |
| deleted | `web/src/pages/connected/coverage/Matrix.tsx` | +0 −293 | — |
| deleted | `web/src/pages/connected/coverage/Monitor.test.tsx` | +0 −566 | — |
| deleted | `web/src/pages/connected/coverage/Monitor.tsx` | +0 −601 | — |
| deleted | `web/src/pages/connected/coverage/MonitorDetails.tsx` | +0 −178 | — |
| deleted | `web/src/pages/connected/coverage/PatternHistory.tsx` | +0 −604 | — |
| deleted | `web/src/pages/connected/coverage/Patterns.test.tsx` | +0 −490 | — |
| deleted | `web/src/pages/connected/coverage/Patterns.tsx` | +0 −680 | — |
| deleted | `web/src/pages/connected/coverage/PortfolioCommandCenter.tsx` | +0 −862 | — |
| deleted | `web/src/pages/connected/coverage/Rank.tsx` | +0 −166 | — |
| deleted | `web/src/pages/connected/coverage/Refinancing.test.tsx` | +0 −354 | — |
| deleted | `web/src/pages/connected/coverage/Refinancing.tsx` | +0 −536 | — |
| deleted | `web/src/pages/connected/coverage/RunStates.tsx` | +0 −59 | — |
| deleted | `web/src/pages/connected/coverage/RvBookAndPortfolio.test.tsx` | +0 −654 | — |
| deleted | `web/src/pages/connected/coverage/RvBookHub.tsx` | +0 −594 | — |
| added | `web/src/pages/connected/coverage/ScatterView.tsx` | +304 −0 | L1-304 |
| added | `web/src/pages/connected/coverage/SidePanel.tsx` | +373 −0 | L1-373 |
| deleted | `web/src/pages/connected/coverage/StateMark.tsx` | +0 −95 | — |
| deleted | `web/src/pages/connected/coverage/Trend.heading.test.tsx` | +0 −51 | — |
| deleted | `web/src/pages/connected/coverage/Trend.s21-2-1.test.tsx` | +0 −54 | — |
| deleted | `web/src/pages/connected/coverage/Trend.test.tsx` | +0 −718 | — |
| deleted | `web/src/pages/connected/coverage/Trend.tsx` | +0 −681 | — |
| added | `web/src/pages/connected/coverage/TrendView.tsx` | +190 −0 | L1-190 |
| deleted | `web/src/pages/connected/coverage/ZeroAxisBar.tsx` | +0 −67 | — |
| deleted | `web/src/pages/connected/coverage/boundUnit.test.ts` | +0 −88 | — |
| deleted | `web/src/pages/connected/coverage/boundUnit.ts` | +0 −54 | — |
| added | `web/src/pages/connected/coverage/ciGuard.test.ts` | +15 −0 | L1-15 |
| deleted | `web/src/pages/connected/coverage/cleanSheetParts.tsx` | +0 −85 | — |
| modified | `web/src/pages/connected/coverage/cohort.ts` | +1 −1 | L44 |
| added | `web/src/pages/connected/coverage/coverageCss.test.ts` | +94 −0 | L1-94 |
| deleted | `web/src/pages/connected/coverage/creditScreening.names.test.tsx` | +0 −135 | — |
| deleted | `web/src/pages/connected/coverage/decisionModules.test.tsx` | +0 −148 | — |
| added | `web/src/pages/connected/coverage/membership.test.ts` | +54 −0 | L1-54 |
| added | `web/src/pages/connected/coverage/model.test.ts` | +336 −0 | L1-336 |
| added | `web/src/pages/connected/coverage/model.ts` | +896 −0 | L1-896 |
| deleted | `web/src/pages/connected/coverage/monitorMath.ts` | +0 −72 | — |
| deleted | `web/src/pages/connected/coverage/portfolioCsv.ts` | +0 −399 | — |
| deleted | `web/src/pages/connected/coverage/portfolioMath.test.ts` | +0 −547 | — |
| deleted | `web/src/pages/connected/coverage/portfolioMath.ts` | +0 −505 | — |
| added | `web/src/pages/connected/coverage/replyFixture.ts` | +85 −0 | L1-85 |
| deleted | `web/src/pages/connected/coverage/review.test.tsx` | +0 −46 | — |
| deleted | `web/src/pages/connected/coverage/sameLabelUnits.test.tsx` | +0 −56 | — |
| added | `web/src/pages/connected/coverage/screens.ts` | +126 −0 | L1-126 |
| added | `web/src/pages/connected/coverage/scrollClear.test.ts` | +83 −0 | L1-83 |
| added | `web/src/pages/connected/coverage/scrollClear.ts` | +28 −0 | L1-28 |
| added | `web/src/pages/connected/coverage/shared.ts` | +10 −0 | L1-10 |
| deleted | `web/src/pages/connected/coverage/shared.tsx` | +0 −71 | — |
| deleted | `web/src/pages/connected/coverage/trendLayout.test.ts` | +0 −294 | — |
| deleted | `web/src/pages/connected/coverage/trendLayout.ts` | +0 −244 | — |
| deleted | `web/src/pages/connected/coverage/useNarrow.ts` | +0 −21 | — |
| added | `web/src/pages/connected/coverage/useWidth.ts` | +23 −0 | L1-23 |
| deleted | `web/src/pages/connected/coverage/views.test.tsx` | +0 −548 | — |
| modified | `web/src/pages/connected/coverageData.search.test.ts` | +14 −1 | L5-18 |
| modified | `web/src/pages/connected/coverageData.test.ts` | +22 −2 | removed after L9, L20-32, L209-211, L526-531 |
| modified | `web/src/pages/connected/coverageData.ts` | +14 −51 | L11, L14, L205-206, removed after L220, L347, L375, L468, L470-476, removed after L529 |
| modified | `web/src/styles/clean-sheet-coverage.css` | +296 −91 | L1, L9-11, L14-16, L19-20, L23-75, L78-81, L84-134, L138-148, L156, L161, L166-173, L176-177, L180-208, L212-215, L218-221, L224-225, L228-231, L234-235, L238-240, removed after L241, L243-245, L248-297, removed after L298, L300-305, L308-323, L325, L327-342, removed after L343, L345-346, L348-361 |
