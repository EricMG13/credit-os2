# Changes for the work PC

From `48b3f3ca4de4` (the version the work PC last adapted) to `69f9f2ad353d` (2026-12-08T08:26:30Z). 14 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `414b94fb8` 2026-12-08 docs(work-pc): change pack for 48b3f3ca4
- `69f9f2ad3` 2026-12-08 fix(charts,forecast): basis rounding, ForecastHeader split, compact periods, dynamic wall & Calendar outlier break [Stack 4/5] (Merge pull request #592 from EricMG13/fix/pr3-charts-forecast)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/report/Calendar.axis.test.tsx` | +61 −0 | L326-386 |
| modified | `web/src/pages/connected/report/Calendar.layout.test.tsx` | +39 −0 | L354-392 |
| modified | `web/src/pages/connected/report/Forecast.periods.test.tsx` | +18 −0 | L327-344 |
| modified | `web/src/pages/connected/report/Forecast.tsx` | +3 −1 | L478-480 |
| modified | `web/src/pages/connected/report/ForecastHeader.test.tsx` | +13 −0 | L397-409 |
| modified | `web/src/pages/connected/report/ForecastHeader.tsx` | +24 −4 | L195, L197-199, L203-222 |
| modified | `web/src/pages/connected/report/leads/foundation/Maturity.test.tsx` | +44 −0 | L14, L504-546 |
| modified | `web/src/pages/connected/report/leads/foundation/maturityGeometry.ts` | +17 −6 | L53-54, L90-94, L137, L150-156, L160, L168 |
| modified | `web/src/pages/connected/report/overview/StructureRow.test.tsx` | +67 −1 | L6, L550-615 |
| modified | `web/src/pages/connected/report/overview/StructureRow.tsx` | +39 −5 | L244-249, L269, L299, L316-335, L385-387, L464, removed after L467, L469-474, L478 |
| modified | `web/src/pages/connected/report/overview/structureData.ts` | +14 −9 | L155, L158, L160, L162-164, L170, L181-187 |
| modified | `web/src/pages/connected/visuals/EventAxis.tsx` | +217 −45 | L46-50, L587-678, L711, L722, L734-735, L739-742, L756-759, L763-773, L786-790, L796-800, L816-820, L833-841, L858-860, L874-926, L928-929, L932-936, L978-979, L982-983, L986-989, L1001-1002 |
| modified | `web/src/pages/connected/visuals/ForecastStatement.test.tsx` | +103 −0 | L1360-1462 |
| modified | `web/src/pages/connected/visuals/ForecastStatement.tsx` | +26 −1 | L1, L478-496, L506-507, L509-512 |
