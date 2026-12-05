# Changes for the work PC

From `eaee780d37b0` (the version the work PC last adapted) to `34be427dda96` (2026-12-04T16:08:43Z). 31 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `d94abddd4` 2026-12-04 docs(work-pc): change pack for eaee780d3
- `4272d008c` 2026-12-04 fix(coverage): audit S11 — error states, controls, panel placement, Issuers card height (Merge pull request #378 from EricMG13/fix/audit-s11-coverage-page)
- `34be427dd` 2026-12-04 fix(report): issuer report audit fixes (S7) (Merge pull request #385 from EricMG13/fix/audit-s7-report)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/artifacts.py` | +34 −4 | L5-7, L25-26, L50-71, L73-75, L79-82 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_audit_s7_artifacts.py` | +48 −0 | L1-48 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/scripts/connected-proof.mjs` | +23 −4 | L834-840, L843-850, L852-859 |
| modified | `web/src/clean-sheet/Limitations.tsx` | +5 −2 | L72-73, L140-142 |
| modified | `web/src/components/kit/ToggleChips.tsx` | +21 −10 | L9, L14, L28-32, L43-51, L53, L65-66, L68, L70 |
| modified | `web/src/pages/connected/Coverage.critique.test.tsx` | +5 −5 | L1077-1080, L1088 |
| added | `web/src/pages/connected/Coverage.impeccable.audit.test.tsx` | +89 −0 | L1-89 |
| added | `web/src/pages/connected/Coverage.s11.audit.test.tsx` | +84 −0 | L1-84 |
| added | `web/src/pages/connected/Coverage.s11b.audit.test.tsx` | +106 −0 | L1-106 |
| modified | `web/src/pages/connected/Coverage.tsx` | +84 −17 | L1, L3, L98-99, L101-105, L109, L115, L131, L142, L290-292, L296-300, L316-320, L323-327, L330, L394-407, L424, L524-549, L553-562, L575 |
| added | `web/src/pages/connected/ReportLibrary.calendarFilter.audit.test.tsx` | +133 −0 | L1-133 |
| modified | `web/src/pages/connected/ReportLibrary.tsx` | +12 −1 | L346-348, L378-385, L1052 |
| modified | `web/src/pages/connected/coverage/PanelCard.tsx` | +5 −1 | L65-69 |
| modified | `web/src/pages/connected/coverage/SidePanel.tsx` | +11 −1 | L161-171 |
| modified | `web/src/pages/connected/coverage/useRowUnits.ts` | +5 −2 | L9, L74-75, L124-125 |
| modified | `web/src/pages/connected/coverageBento/layoutRows.answerKey.test.ts` | +14 −12 | L3, L20-25, L28-30, L34, L36, L43, L54 |
| modified | `web/src/pages/connected/coverageBento/layoutRows.test.ts` | +1 −1 | L9 |
| modified | `web/src/pages/connected/coverageBento/layoutRows.ts` | +17 −7 | removed after L15, removed after L17, L20, removed after L21, L24-39 |
| modified | `web/src/pages/connected/coverageData.ts` | +11 −1 | L2, L245-254 |
| added | `web/src/pages/connected/report/ArtifactDownloads.audit.test.tsx` | +47 −0 | L1-47 |
| modified | `web/src/pages/connected/report/ArtifactDownloads.tsx` | +39 −4 | L1, L7, L11-41, L74, L84-88 |
| added | `web/src/pages/connected/report/Calendar.audit.test.tsx` | +111 −0 | L1-111 |
| modified | `web/src/pages/connected/report/Calendar.test.tsx` | +6 −8 | L34, L68-69, L72-73, L85 |
| modified | `web/src/pages/connected/report/Calendar.tsx` | +57 −23 | L27, removed after L29, L146, L298, L308-315, L322-339, L357-358, L375, L389, L392-394, L456-462, L469, L492, L574, L586-587, L589, L591-593, L595, L610-612, L629 |
| modified | `web/src/pages/connected/report/Forecast.kinds.test.tsx` | +28 −1 | L122, L279-305 |
| modified | `web/src/pages/connected/report/Forecast.recovery.test.tsx` | +6 −17 | L985, L989-993 |
| added | `web/src/pages/connected/report/ForecastCaseSwitch.audit.test.tsx` | +32 −0 | L1-32 |
| modified | `web/src/pages/connected/report/ForecastHeader.tsx` | +3 −1 | L72, L75-76 |
| added | `web/src/pages/connected/report/calendarRows.ts` | +32 −0 | L1-32 |
| modified | `web/src/pages/connected/report/leads/cp2g.test.tsx` | +7 −7 | L206, L209-214 |
| modified | `web/src/pages/connected/report/overview/DatesRow.tsx` | +8 −22 | L6, L23, removed after L25, L27-32 |
