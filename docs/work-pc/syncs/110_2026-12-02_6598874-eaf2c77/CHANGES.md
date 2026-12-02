# Changes for the work PC

From `65988744af39` (the version the work PC last adapted) to `eaf2c7734a7f` (2026-12-02T14:04:45Z). 31 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `0a5bc8ff` 2026-12-02 docs(work-pc): change pack for 65988744
- `eaf2c773` 2026-12-02 Refactoring sweep: gate attribution fix, gate findings on main, shared spend-cap and report-lead code (Merge pull request #321 from EricMG13/claude/sweep-prepare-30b072)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +14 −10 | L7-20, removed after L974 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| added | `docs/sweeps/refactoring/CONTRACT.md` | +71 −0 | L1-71 |
| added | `docs/sweeps/refactoring/goal.txt` | +5 −0 | L1-5 |
| added | `docs/sweeps/refactoring/runs/2026-12-02/knowledge.md` | +8 −0 | L1-8 |
| added | `docs/sweeps/refactoring/runs/2026-12-02/progress.md` | +24 −0 | L1-24 |
| added | `docs/sweeps/refactoring/runs/2026-12-02/register.md` | +25 −0 | L1-25 |
| added | `docs/sweeps/refactoring/runs/2026-12-02/report.md` | +14 −0 | L1-14 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/market.py` | +1 −1 | L22, removed after L24 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/calc_checks.py` | +6 −23 | L3-6, L27-28, removed after L129 |
| modified | `src/deploy_workflow/financial_workflow.py` | +0 −8 | removed after L818 |
| modified | `src/deploy_workflow/owners/cpos.py` | +34 −42 | L994, L1270-1301, L1725 |
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +1 −1 | removed after L132, L134 |
| modified | `src/deploy_workflow/run_start/submissions.py` | +2 −1 | L32-33 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_cpos_launch.py` | +1 −1 | removed after L40, L58 |
| added | `tests/test_cpos_live_binding.py` | +123 −0 | L1-123 |
| modified | `tests/test_credit_os_chips.py` | +1 −1 | removed after L29, L31 |
| modified | `tests/test_dev_meter_gateway.py` | +20 −3 | L14, L57-58, L465-466, L638-652 |
| modified | `tests/test_quality_gate.py` | +29 −0 | L1218-1246 |

### tools

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tools/dev_ledger.py` | +21 −17 | L891-910, L941 |
| modified | `tools/dev_meter_gateway.py` | +36 −14 | L113-130, L142, L151-153, L157-170 |
| modified | `tools/quality_gate.py` | +17 −1 | L73, L325-327, L385, L391-402 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/report/leads/cp1a.tsx` | +5 −18 | L1-2, L13, L18, L30 |
| modified | `web/src/pages/connected/report/leads/cp2d.test.tsx` | +19 −0 | L453-471 |
| modified | `web/src/pages/connected/report/leads/cp2d.tsx` | +3 −16 | L6, L9, L73 |
| modified | `web/src/pages/connected/report/leads/cp2g.tsx` | +5 −18 | L1, L8, L67-68, L83 |
| modified | `web/src/pages/connected/report/leads/cp3c.test.tsx` | +22 −0 | L373-394 |
| modified | `web/src/pages/connected/report/leads/cp3c.tsx` | +3 −16 | L15, L17, L286 |
| modified | `web/src/pages/connected/report/leads/cp4.test.tsx` | +22 −0 | L333-354 |
| modified | `web/src/pages/connected/report/leads/cp4.tsx` | +3 −16 | L7, L9, L22 |
| added | `web/src/pages/connected/report/leads/kit/LeadParagraphs.tsx` | +30 −0 | L1-30 |
| added | `web/src/pages/connected/report/leads/kit/chartGap.tsx` | +28 −0 | L1-28 |
