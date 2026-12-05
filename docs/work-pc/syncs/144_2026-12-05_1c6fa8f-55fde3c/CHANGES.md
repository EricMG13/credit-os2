# Changes for the work PC

From `1c6fa8f8a63e` (the version the work PC last adapted) to `55fde3c7e47e` (2026-12-05T10:33:46Z). 17 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `689868d88` 2026-12-05 fix(visuals): refused or untitled drawings state why (D-WCV-005, D-WCV-006) (Merge pull request #369 from EricMG13/ql/fix-medium-web-visuals)
- `34d7e494a` 2026-12-05 docs(work-pc): change pack for 1c6fa8f8a
- `d77558897` 2026-12-05 fix(evidence): a module filter narrows Find a figure's sources (D-WRP2-003) (Merge pull request #398 from EricMG13/ql/fix-medium-find-filter)
- `55fde3c7e` 2026-12-05 fix(forecast): send back a new unscaled block over a non-millions CP-1 (D-ORC-001) (Merge pull request #420 from EricMG13/ql/fix-critical-prepin-scale)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/handoff_contract.py` | +4 −0 | L50-53 |
| modified | `src/deploy_workflow/owners/cpos.py` | +22 −5 | L305-325, L375 |
| modified | `src/deploy_workflow/owners/cpos_cp1_statements.py` | +12 −0 | L155-166 |
| modified | `src/deploy_workflow/owners/cpos_forecast.py` | +19 −1 | L30, L565-582 |
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +29 −2 | L2242-2245, L2371-2375, L2417, L2645-2663 |
| modified | `src/deploy_workflow/run_start/submissions.py` | +1 −0 | L2103 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_cpos_prepin_scale.py` | +229 −0 | L1-229 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/report/Evidence.tsx` | +1 −0 | L695 |
| added | `web/src/pages/connected/report/EvidenceSearch.ql-F-WRP2-030.test.tsx` | +82 −0 | L1-82 |
| modified | `web/src/pages/connected/report/evidenceSearchModel.ts` | +36 −9 | L16, L73-96, L102, L109, L201, L210-217 |
| modified | `web/src/pages/connected/visuals/EdgeMap.tsx` | +10 −4 | L3, L296-301, L308-310 |
| modified | `web/src/pages/connected/visuals/EventLane.tsx` | +39 −26 | L7, L98-118, L121-131, L548-552, L554 |
| modified | `web/src/pages/connected/visuals/LegacyVisuals.test.tsx` | +4 −1 | L39-42 |
| modified | `web/src/pages/connected/visuals/charts.tsx` | +101 −87 | L22, L36-42, L97-102, L114, L117-120, L131-133, L155-159, L161, L179, L197, L199, L204-207, L224, L226-229, L321, L328, L330, L332, L337, L340, L362-365, L369, L377, L380-382, L417, L419, L421-422, L435-437, L468, L470, L472-473, L482-486, L497, L500, L502, L517-518, L532, L534, L536-537, L544, L557-560, L579-584, L586, L589, L591, L594, L599, L601, L603, L605, L607, L609 |
| added | `web/src/pages/connected/visuals/index.ql-F-WCV-056.test.tsx` | +103 −0 | L1-103 |
| modified | `web/src/pages/connected/visuals/index.tsx` | +118 −76 | L25-30, L64-69, L80, L82-83, L89, L113-141, L181-190, removed after L196, L198-207, removed after L208, L228-236, L238-254, L256-282 |
| modified | `web/src/pages/connected/visuals/visualData.ts` | +3 −0 | L27-29 |
