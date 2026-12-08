# Changes for the work PC

From `9beaacc9e0cf` (the version the work PC last adapted) to `ef7ef9671ff5` (2026-12-08T14:54:01Z). 18 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `be4e52b41` 2026-12-08 docs(work-pc): change pack for 9beaacc9e
- `ef7ef9671` 2026-12-08 fix(report): ALSN Lows, billions as written, headline dash, signal ties (Lows G1) (Merge pull request #607 from EricMG13/claude/lows-report)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +14 −28 | L7-20, removed after L976 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/coverage_engine/statements.py` | +14 −1 | L98-102, L416-419, L447, L449-452 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/prose_checks.py` | +11 −1 | L2006-2015, L2035 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_coverage_statements.py` | +34 −0 | L341-374 |
| modified | `tests/test_prose_checks.py` | +13 −0 | L1529-1541 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/report/BreakPoints.test.tsx` | +4 −0 | L521-524 |
| modified | `web/src/pages/connected/report/BreakPoints.tsx` | +8 −2 | L170-173, L183, L416-418 |
| modified | `web/src/pages/connected/report/ShapedNarrative.test.tsx` | +1 −1 | L286 |
| modified | `web/src/pages/connected/report/claimSplit.ts` | +3 −1 | L87-89 |
| modified | `web/src/pages/connected/report/leads/BusinessCapitalTimeline.test.tsx` | +1 −1 | L195 |
| modified | `web/src/pages/connected/report/leads/businessCapital.ts` | +6 −1 | L41-46 |
| modified | `web/src/pages/connected/report/leads/businessStructureData.ts` | +3 −6 | L74-76 |
| modified | `web/src/pages/connected/report/leads/cp1a.test.tsx` | +2 −2 | L615, L649 |
| added | `web/src/pages/connected/report/leads/slotShadows.test.ts` | +30 −0 | L1-30 |
| modified | `web/src/pages/connected/visuals/ForecastStatement.test.tsx` | +7 −4 | L1442, L1446, L1450, L1455-1458 |
| modified | `web/src/pages/connected/visuals/ForecastStatement.tsx` | +5 −2 | L498, L512-514, L518 |
| added | `web/src/pages/connected/workbench/ScopedSignalStrip.test.tsx` | +32 −0 | L1-32 |
| modified | `web/src/pages/connected/workbench/ScopedSignalStrip.tsx` | +6 −1 | L31-36 |
