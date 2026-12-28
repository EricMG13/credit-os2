# Changes for the work PC

From `dec460db6649` (the version the work PC last adapted) to `9f33632bb89c` (2026-12-08T08:22:59Z). 10 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `d60052464` 2026-12-08 docs(work-pc): change pack for dec460db6
- `9f33632bb` 2026-12-08 fix(live): Copilot compaction/truncation recovery, Opus 1M budget, prose checks & turn-limit stop reason [Stack 1/5] (Merge pull request #589 from EricMG13/fix/pr1-live-blockers)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +17 −0 | L7-23 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/run_activity.py` | +4 −0 | L203-206 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/model/copilot_adapter.py` | +308 −35 | L20, L38-39, L46, L56, L317-319, L942, L1208-1211, L1213, removed after L1214, L1216-1228, L1326, L1425-1427, L1435, L1462-1503, L1559-1763, L1832-1834, L1836-1841, L1843-1846, L1851-1866 |
| modified | `src/deploy_workflow/model/handoff.py` | +6 −0 | L3063-3067, L3464 |
| modified | `src/deploy_workflow/prose_checks.py` | +79 −8 | L1164-1224, L1261-1265, L1269-1275, removed after L1276, L2015-2020 |
| modified | `src/deploy_workflow/run_events.py` | +12 −3 | L71-77, L80, L229-230, L233-234 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/model/test_copilot_adapter.py` | +419 −0 | L1481-1714, L2844-3028 |
| modified | `tests/test_handoff_transport.py` | +26 −0 | L333-358 |
| modified | `tests/test_prose_checks.py` | +53 −0 | L18, L1491-1542 |
| modified | `tests/test_react_run_activity.py` | +24 −0 | L282-305 |
