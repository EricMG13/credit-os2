# Changes for the work PC

From `9a488e427bbf` (the version the work PC last adapted) to `85f7d1fbf766` (2026-12-04T17:10:45Z). 7 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `c5da1fdcb` 2026-12-04 docs(work-pc): change pack for 9a488e427
- `85f7d1fbf` 2026-12-04 fix(report): compact period labels on Overview structure and the Forecast span (S8, 1/2) (Merge pull request #413 from EricMG13/fix/audit-s8a-overview-forecast)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/report/Forecast.tsx` | +2 −1 | L1, L461 |
| added | `web/src/pages/connected/report/overview/StructureRow.periodLabels.audit.test.tsx` | +61 −0 | L1-61 |
| modified | `web/src/pages/connected/report/overview/StructureRow.test.tsx` | +6 −6 | L90, L246, L295, L313, L326, L349 |
| modified | `web/src/pages/connected/report/overview/StructureRow.tsx` | +4 −2 | L1, L181-182, L216 |
| added | `web/src/pages/connected/visuals/ForecastPath.span.audit.test.tsx` | +93 −0 | L1-93 |
| modified | `web/src/pages/connected/visuals/ForecastPath.test.tsx` | +2 −4 | L325, L517 |
| modified | `web/src/pages/connected/visuals/ForecastPath.tsx` | +3 −1 | L1458-1459, L1461 |
