# Changes for the work PC

From `8d3d8fd4d55e` (the version the work PC last adapted) to `1c6fa8f8a63e` (2026-12-05T10:33:29Z). 30 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `6c09a0439` 2026-12-05 fix(web): saved credit bands reach report pages; multi-measure scenario rows say so (D-WCV-001, D-WRP2-101) (Merge pull request #372 from EricMG13/ql/fix-medium-web-bands)
- `b6a048219` 2026-12-05 fix(signal): draw market attribution notices (quality loop) (Merge pull request #356 from EricMG13/ql/fix-high-attribution)
- `c095edaf4` 2026-12-05 docs(work-pc): change pack for 8d3d8fd4d
- `1c6fa8f8a` 2026-12-05 fix(web): name and print covenant and distressed report tables (quality loop) (Merge pull request #367 from EricMG13/ql/fix-high-purpose-reports)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +5 −2 | L92-94, L109, L389 |
| modified | `react_frontend/coverage.py` | +18 −0 | L601-618 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/quality_loop/test_f_wcv_040.py` | +63 −0 | L1-63 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| added | `web/src/pages/connected/MarketFileSettings.ql-F-WCV-040.test.tsx` | +242 −0 | L1-242 |
| added | `web/src/pages/connected/export/purposeReport.fixture.tsx` | +79 −0 | L1-79 |
| added | `web/src/pages/connected/export/purposeReport.ql-F-WRP3-046.test.tsx` | +76 −0 | L1-76 |
| added | `web/src/pages/connected/export/purposeReport.rowIds.test.tsx` | +105 −0 | L1-105 |
| modified | `web/src/pages/connected/export/purposeReport.test.tsx` | +2 −70 | L3, L8, removed after L10 |
| modified | `web/src/pages/connected/export/purposeReport.tsx` | +158 −66 | L7, L36, L54-55, L117-118, L134-136, L307-309, L322-332, L340, L343-347, L923-955, L972-973, L977-1026, L1040-1070, L1097-1102, L1132-1133, L1170-1174 |
| modified | `web/src/pages/connected/export/purposeReport.withheld.test.tsx` | +10 −65 | L1, L3-4, removed after L5, removed after L7, L24-28, L41, L147 |
| added | `web/src/pages/connected/export/purposeReport.written.test.tsx` | +119 −0 | L1-119 |
| modified | `web/src/pages/connected/publishedReport.ts` | +3 −0 | L1, L340-341 |
| added | `web/src/pages/connected/report/Downside.ql-F-WRP2-063.test.tsx` | +33 −0 | L1-33 |
| modified | `web/src/pages/connected/report/Downside.tsx` | +8 −1 | L591-597, L600 |
| modified | `web/src/pages/connected/report/PublishedTrace.tsx` | +5 −1 | L8, L12, L195-196, L263 |
| modified | `web/src/pages/connected/report/leads/foundation/Gauges.test.tsx` | +10 −0 | L41-50 |
| modified | `web/src/pages/connected/report/leads/foundation/Gauges.tsx` | +6 −2 | L4, L253-257 |
| modified | `web/src/pages/connected/report/overview/OverviewCreditGauges.test.tsx` | +12 −0 | L352-363 |
| modified | `web/src/pages/connected/report/overview/OverviewCreditGauges.tsx` | +9 −7 | L7, L74-75, L85, L167-168, L191, L215, L218 |
| modified | `web/src/pages/connected/visuals/ForecastStatement.tsx` | +6 −4 | L4-5, L348, L384, L576, L625 |
| modified | `web/src/pages/connected/visuals/drawnQualifications.ts` | +1 −1 | L43 |
| modified | `web/src/pages/connected/visuals/forecastLenderRows.ts` | +6 −5 | L1, L35, L39, L41, L46, L50 |
| modified | `web/src/pages/signal/issuers-slice.test.ts` | +7 −0 | L378-384 |
| modified | `web/src/pages/signal/issuers.test.tsx` | +6 −0 | L395-400 |
| modified | `web/src/pages/signal/live/snapshot.format2.sample.json` | +3 −0 | L228-230 |
| added | `web/src/pages/signal/parts/MarketTable.ql-f-sig-087.test.tsx` | +52 −0 | L1-52 |
| modified | `web/src/pages/signal/parts/MarketTable.tsx` | +8 −1 | L6-7, L211-216 |
| modified | `web/src/pages/signal/slice.ts` | +7 −2 | L55-56, L567-571 |
| modified | `web/src/utils/creditColour.ts` | +32 −0 | L1, L57-87 |
| modified | `web/test-fixtures/signal-scenes.json` | +2 −1 | L3474-3475 |
