# Changes for the work PC

From `17b0869c8a24` (the version the work PC last adapted) to `78bca4e80b3e` (2026-12-02T01:20:23Z). 12 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `4b1c2c2e` 2026-12-02 docs(work-pc): change pack for 17b0869c
- `78bca4e8` 2026-12-02 Deferred #298 fixes: forecast grid opening view per case, display notation in unowned files (Merge pull request #312 from EricMG13/claude/deferred-298-fixes)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +8 −0 | L7-14 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| added | `docs/rulings/2026-12-01-forecast-grid-default-view.md` | +28 −0 | L1-28 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/scripts/connected-proof.mjs` | +11 −1 | L308, L1521-1524, L1530-1531, L1534-1535, L1548-1549 |
| modified | `web/src/pages/connected/ReportLibrary.identity.test.tsx` | +2 −2 | L144-145 |
| modified | `web/src/pages/connected/report/Calendar.bad-date.test.tsx` | +2 −2 | L60, L82 |
| modified | `web/src/pages/connected/report/Calendar.tsx` | +7 −1 | L490-496 |
| modified | `web/src/pages/connected/report/ForecastBreaks.test.tsx` | +3 −3 | L232, L234, L572 |
| modified | `web/src/pages/connected/report/ForecastBreaks.tsx` | +1 −1 | L137 |
| modified | `web/src/pages/connected/report/IdentityBand.tsx` | +4 −1 | L1, L106-108 |
| modified | `web/src/pages/connected/report/forecastData.ts` | +2 −1 | L4, L537 |
| modified | `web/src/pages/connected/visuals/ForecastStatement.test.tsx` | +176 −0 | L1184-1359 |
| modified | `web/src/pages/connected/visuals/ForecastStatement.tsx` | +28 −1 | L641-642, L663, L675-699 |
