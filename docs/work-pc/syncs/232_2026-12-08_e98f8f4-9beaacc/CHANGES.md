# Changes for the work PC

From `e98f8f49ee31` (the version the work PC last adapted) to `9beaacc9e0cf` (2026-12-08T14:53:10Z). 14 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `2018af298` 2026-12-08 docs(work-pc): change pack for e98f8f49e
- `9beaacc9e` 2026-12-08 fix: tab chunk failure contained; Admin cap figures; role-pending resume (Lows G3) (Merge pull request #606 from EricMG13/claude/lows-shell-cost)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +12 −0 | L7-18 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/inbox/scheduler.py` | +1 −1 | L734 |
| modified | `src/deploy_workflow/run_start/service.py` | +19 −8 | L740-758 |
| modified | `src/deploy_workflow/run_start/submissions.py` | +9 −0 | L159-167 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_cap_changed_admin_figure.py` | +37 −0 | L1-37 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/ConnectedApp.tsx` | +4 −2 | L27, L311-313 |
| added | `web/src/pages/connected/ReportLibrary.chunkFailure.test.tsx` | +71 −0 | L1-71 |
| added | `web/src/pages/connected/ReportLibrary.retryScope.test.tsx` | +100 −0 | L1-100 |
| modified | `web/src/pages/connected/ReportLibrary.tsx` | +90 −60 | L23, L92-105, L107-116, L550-614 |
| added | `web/src/pages/connected/RunProgress.fallbackCosts.test.tsx` | +36 −0 | L1-36 |
| modified | `web/src/pages/connected/costVisibility.ts` | +11 −0 | L14-24 |
| added | `web/src/pages/connected/retryableLazy.tsx` | +51 −0 | L1-51 |
| modified | `web/src/pages/connected/runProgressParts.tsx` | +8 −2 | L10, L270, L343, L501-505 |
| added | `web/src/pages/connected/runResume.rolePending.test.tsx` | +131 −0 | L1-131 |
