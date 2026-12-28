# Changes for the work PC

From `1a34b7f2abfb` (the version the work PC last adapted) to `601a4081d5bb` (2026-12-01T10:52:22Z). 14 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `c3deb23a` 2026-12-01 docs(work-pc): change pack for 1a34b7f2
- `601a4081` 2026-12-01 Redo R01/R03 — Published comparison, trajectory and report dates (Merge pull request #279 from EricMG13/codex/redo-published-report)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +18 −105 | L888-902, L905-907 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/sources.py` | +34 −13 | L24, L216-245, L262, L264, L273 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_react_performance.py` | +19 −6 | L91-102, L106, L120-121, L209-212 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/scripts/connected-proof.mjs` | +1 −1 | L1726 |
| modified | `web/src/pages/connected/ReportLibrary.identity.test.tsx` | +1 −1 | L349 |
| modified | `web/src/pages/connected/ReportLibrary.overview.test.tsx` | +35 −12 | L212, L218-221, L241, L243, L245-253, L258, L262, L266, L269-270, L280, L282-294 |
| modified | `web/src/pages/connected/ReportLibrary.tsx` | +6 −4 | L16, removed after L38, L374-376, L570, L604 |
| modified | `web/src/pages/connected/publishedReport.test.ts` | +33 −4 | L25-26, L28-32, L480-505 |
| modified | `web/src/pages/connected/publishedReport.ts` | +40 −7 | L138-150, L156, L163-168, L440-444, L446, L448-460, removed after L478, L480 |
| modified | `web/src/pages/connected/report.auditFollowups.test.tsx` | +3 −3 | L413-415 |
| modified | `web/src/pages/connected/report/Changes.test.tsx` | +144 −0 | L84-227 |
| modified | `web/src/pages/connected/report/Changes.tsx` | +8 −1 | L7, L23, L201, L206, L211, L476-478 |
| modified | `web/src/pages/connected/report/History.tsx` | +29 −18 | L13, L22, L29, L272, L281, L290, L294-295, L306, L311, L316, L319-320, L322-323, L334, L337-349 |
| added | `web/src/pages/connected/report/changes/RunTrajectory.tsx` | +230 −0 | L1-230 |
