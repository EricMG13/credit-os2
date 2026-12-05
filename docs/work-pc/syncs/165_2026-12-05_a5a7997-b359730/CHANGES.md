# Changes for the work PC

From `a5a79978d77b` (the version the work PC last adapted) to `b359730bad62` (2026-12-05T16:30:41Z). 6 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `a346cde14` 2026-12-05 docs(work-pc): change pack for a5a79978d
- `b359730ba` 2026-12-05 feat(run): a checker stop records a reader-safe reason (D-SVC-301, R15) (Merge pull request #404 from EricMG13/ql/fix-medium-checker-stop-reason)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/run_activity.py` | +41 −3 | L23, L210-218, L276-304, L430, L488 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/model/handoff.py` | +10 −3 | L123, L1483-1487, L2666-2669 |
| modified | `src/deploy_workflow/owners/cpos.py` | +6 −4 | L88, L383-386, L1723 |
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +2 −1 | L285, L2240 |
| modified | `src/deploy_workflow/run_events.py` | +65 −2 | L16, L18, L34-82, L91, L115, L124-125, L138, L211-219 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/quality_loop/test_f_svc_037.py` | +152 −0 | L1-152 |
