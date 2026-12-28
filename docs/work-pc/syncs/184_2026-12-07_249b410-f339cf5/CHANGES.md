# Changes for the work PC

From `249b41041123` (the version the work PC last adapted) to `f339cf5e6b98` (2026-12-07T01:46:17Z). 21 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `c0e8acb19` 2026-12-07 docs(work-pc): change pack for 249b41041
- `f339cf5e6` 2026-12-07 Merge 76b2194c1ef3e875ec2af276a08d506fbc724576 into c0e8acb19e8ab128bdfffacc9c8b17160592757c

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +20 −51 | L16-35, removed after L968 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/components/chart/BulletChart.tsx` | +3 −1 | L25-26, L86 |
| added | `web/src/pages/connected/ReportContent.duplicateLine.test.tsx` | +39 −0 | L1-39 |
| modified | `web/src/pages/connected/publishedReport.ts` | +10 −1 | L198-207 |
| modified | `web/src/pages/connected/report/Evidence.test.tsx` | +49 −0 | L575-623 |
| modified | `web/src/pages/connected/report/Evidence.tsx` | +37 −6 | L126, L129, L180-186, L241, L560-577, L588-596 |
| modified | `web/src/pages/connected/report/Forecast.recovery.test.tsx` | +88 −0 | L328-359, L1034-1089 |
| modified | `web/src/pages/connected/report/Forecast.tsx` | +2 −0 | L737-738 |
| modified | `web/src/pages/connected/report/ForecastScopeTile.test.tsx` | +30 −0 | L137-166 |
| modified | `web/src/pages/connected/report/ForecastScopeTile.tsx` | +22 −0 | L136-137, L145-148, L189-204 |
| added | `web/src/pages/connected/report/leads/bridge.statedGap.test.ts` | +25 −0 | L1-25 |
| modified | `web/src/pages/connected/report/leads/bridge.tsx` | +11 −4 | L4, L29-36, L38, L40 |
| added | `web/src/pages/connected/report/overview/gapReason.statedGap.test.ts` | +9 −0 | L1-9 |
| modified | `web/src/pages/connected/report/overview/read.ts` | +3 −2 | L16, L368-369 |
| added | `web/src/pages/connected/statedGap.test.ts` | +19 −0 | L1-19 |
| added | `web/src/pages/connected/statedGap.ts` | +26 −0 | L1-26 |
| added | `web/src/pages/connected/visuals/EdgeMap.statedGap.test.tsx` | +31 −0 | L1-31 |
| modified | `web/src/pages/connected/visuals/EdgeMap.tsx` | +2 −1 | L3, L305 |
| added | `web/src/pages/connected/visuals/charts.bulletGap.test.tsx` | +187 −0 | L1-187 |
| added | `web/src/pages/connected/visuals/charts.statedGap.test.tsx` | +43 −0 | L1-43 |
| modified | `web/src/pages/connected/visuals/charts.tsx` | +44 −4 | L12-13, L83, L252, L499-530, L545, L548-552, L558-559 |
