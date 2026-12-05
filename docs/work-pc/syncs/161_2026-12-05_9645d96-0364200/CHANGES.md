# Changes for the work PC

From `9645d969afa4` (the version the work PC last adapted) to `0364200474b6` (2026-12-05T15:44:13Z). 11 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `d7e42f6bb` 2026-12-05 docs(work-pc): change pack for 9645d969a
- `424654580` 2026-12-05 fix(forecast): withhold the model of an older Financial foundation block with no scale (D-ORC-302) (Merge pull request #428 from EricMG13/ql/fix-critical-prepin-scale-3)
- `036420047` 2026-12-05 fix: enforce or refuse pinned scenario assumptions (quality loop) (Merge pull request #364 from EricMG13/ql/fix-high-pins)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/handoff_delivery.py` | +6 −4 | L974-976, L979, L982-983 |
| modified | `src/deploy_workflow/library_index.py` | +9 −6 | L228-231, L241-243, L245, L249 |
| modified | `src/deploy_workflow/method_scripts.py` | +13 −2 | L228-229, L231, L234-242, L245 |
| modified | `src/deploy_workflow/owners/cpos_forecast.py` | +7 −7 | L584-590 |
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +99 −3 | L30, L64, L139, L178, L216, L1085-1086, L1600-1633, L1883, L1939, L2297, L2566-2620 |
| modified | `src/deploy_workflow/owners/cpos_launch_prompts.py` | +39 −2 | L8, L13, L17, L314-349 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/quality_loop/test_d_orc_008_pins.py` | +229 −0 | L1-229 |
| added | `tests/quality_loop/test_d_orc_008_refusal.py` | +130 −0 | L1-130 |
| added | `tests/quality_loop/test_f_orc_040.py` | +58 −0 | L1-58 |
| modified | `tests/test_cpos_unscaled_forecast.py` | +163 −6 | L1-3, L12-20, L75, removed after L76, L221-327, L407-449 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| added | `web/src/pages/connected/start/plain.ql-d-orc-008.test.ts` | +24 −0 | L1-24 |
