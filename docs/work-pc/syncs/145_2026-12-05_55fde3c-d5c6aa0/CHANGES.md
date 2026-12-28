# Changes for the work PC

From `55fde3c7e47e` (the version the work PC last adapted) to `d5c6aa0e3729` (2026-12-05T10:34:04Z). 32 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `6d6923ef6` 2026-12-05 fix(snapshot): figures taken from statement rows keep their written unit (Merge pull request #421 from EricMG13/ql/fix-critical-snapshot-units)
- `b183400c8` 2026-12-05 docs(work-pc): change pack for 55fde3c7e
- `f7d58e70e` 2026-12-05 fix(web): money unit on ratio rows, bare percent break points, interim forecast markers (quality loop) (Merge pull request #357 from EricMG13/ql/fix-critical-web)
- `d5c6aa0e3` 2026-12-05 fix: filings cap, resume chains, peer leverage, unconfigured search (quality loop) (Merge pull request #359 from EricMG13/ql/fix-medium-runs)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/coverage_peers.py` | +13 −15 | L11, L15, removed after L72, L74-77, L81, L83-88 |
| modified | `react_frontend/run_activity.py` | +13 −7 | L275-278, L282-286, L290-293 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/credit_snapshot_workbook.py` | +32 −4 | L646-652, L670, L842-857, L1144-1150, L2996 |
| modified | `src/deploy_workflow/inbox/runs.py` | +19 −1 | L12, L330-347 |
| modified | `src/deploy_workflow/inbox/scheduler.py` | +11 −14 | L373-380, L419-420, L427 |
| modified | `src/deploy_workflow/model/handoff.py` | +1 −1 | L1142 |
| modified | `src/deploy_workflow/research/plan.py` | +21 −8 | L367, L383-384, L391-392, L401, L427, L429, L457, L466, L478, L490, L495-497, L502-505, L532, L550 |
| modified | `src/deploy_workflow/run_start/public_sources.py` | +16 −3 | L512-519, L527-529, L535-536, L543-544, L558 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/quality_loop/test_f_mrs_021.py` | +39 −0 | L1-39 |
| added | `tests/quality_loop/test_f_run_012.py` | +66 −0 | L1-66 |
| added | `tests/quality_loop/test_f_run_019.py` | +36 −0 | L1-36 |
| added | `tests/quality_loop/test_f_svc_042.py` | +23 −0 | L1-23 |
| modified | `tests/test_coverage_peers.py` | +21 −0 | L104-124 |
| modified | `tests/test_cpdr_two_pass.py` | +35 −0 | L2125-2159 |
| added | `tests/test_credit_snapshot_statement_units.py` | +114 −0 | L1-114 |
| modified | `tests/test_run_fault_resume.py` | +61 −0 | L2251-2311 |
| modified | `tests/test_run_start_public_sources.py` | +25 −0 | L12, L14, L285-307 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/api.ts` | +2 −0 | L506-507 |
| modified | `web/src/pages/connected/coverage/SidePanel.test.tsx` | +55 −0 | L123-177 |
| modified | `web/src/pages/connected/coverage/model.ts` | +16 −2 | L20, L1148-1152, L1155-1164 |
| added | `web/src/pages/connected/report/BreakPoints.ql-F-WRP2-064.test.tsx` | +38 −0 | L1-38 |
| modified | `web/src/pages/connected/report/BreakPoints.test.tsx` | +15 −0 | L30-44 |
| modified | `web/src/pages/connected/report/BreakPoints.tsx` | +5 −3 | L38-39, L123, L142-143 |
| added | `web/src/pages/connected/report/leads/earningsDelta.moneyUnit.test.tsx` | +55 −0 | L1-55 |
| added | `web/src/pages/connected/report/leads/earningsDelta.ql-F-WRP1-017.test.tsx` | +63 −0 | L1-63 |
| modified | `web/src/pages/connected/report/leads/earningsDelta.test.tsx` | +112 −0 | L1578-1689 |
| modified | `web/src/pages/connected/report/leads/earningsDeltaData.ts` | +34 −5 | L466, L519-544, L554, L580-582, L584, L592-593 |
| modified | `web/src/pages/connected/start/PublicFilings.test.tsx` | +12 −0 | L197-208 |
| modified | `web/src/pages/connected/start/PublicFilings.tsx` | +8 −1 | L290-296, L309 |
| added | `web/src/utils/periodLabel.ql-F-WSH-031.test.tsx` | +28 −0 | L1-28 |
| modified | `web/src/utils/periodLabel.test.ts` | +20 −0 | L13-32 |
| modified | `web/src/utils/periodLabel.ts` | +16 −7 | removed after L84, L87-99, L119-121 |
