# Changes for the work PC

From `07857d6280ae` (the version the work PC last adapted) to `8ed4b1d58dcc` (2026-12-05T12:58:20Z). 13 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `2cd232cbf` 2026-12-05 fix(intake): refuse sources that resolve outside the sources folder (Merge pull request #407 from EricMG13/ql/fix-medium-source-links)
- `cbeaa7521` 2026-12-05 docs(work-pc): change pack for 07857d628
- `8ed4b1d58` 2026-12-05 fix: withhold a forecast whose inputs state no scale (quality loop) (Merge pull request #358 from EricMG13/ql/fix-cp1-scale)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/library_index.py` | +10 −0 | L610-618, L933 |
| modified | `src/deploy_workflow/owners/cpos.py` | +2 −0 | L1233-1234 |
| modified | `src/deploy_workflow/owners/cpos_forecast.py` | +15 −1 | L59-60, L1305-1317 |
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +18 −1 | L569-585, L600 |
| modified | `src/deploy_workflow/update_library.py` | +2 −0 | L288-289 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/quality_loop/test_d_orc_300_edges.py` | +87 −0 | L1-87 |
| added | `tests/quality_loop/test_f_orc_010.py` | +27 −0 | L1-27 |
| added | `tests/quality_loop/test_f_orc_034.py` | +209 −0 | L1-209 |
| modified | `tests/test_cpos_launch.py` | +4 −1 | L5513-5514, L5579-5580 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/publishedReport.ts` | +2 −0 | L253-254 |
| modified | `web/src/pages/connected/report/Forecast.tsx` | +18 −3 | L89, L424-439, L1012 |
| added | `web/src/pages/connected/report/Forecast.withheld.test.tsx` | +73 −0 | L1-73 |
| modified | `web/src/pages/connected/report/ForecastHeader.tsx` | +16 −4 | L170, L175, L186-188, L303-307, L341-346 |
