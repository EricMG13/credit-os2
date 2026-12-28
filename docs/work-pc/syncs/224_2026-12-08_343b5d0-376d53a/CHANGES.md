# Changes for the work PC

From `343b5d0e09b5` (the version the work PC last adapted) to `376d53a3c038` (2026-12-08T12:09:27Z). 19 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `9b9d290ce` 2026-12-08 docs(work-pc): change pack for 343b5d0e0
- `376d53a3c` 2026-12-08 feat(cost-visibility): run detail, run page and resume preview hide costs from non-admins (C-b1b) (Merge pull request #588 from EricMG13/claude/last-items-c-b1b)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +5 −0 | L7-11 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +11 −1 | L389-398, L425 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/accounts/cost_visibility.py` | +16 −1 | L18-33 |
| modified | `src/deploy_workflow/run_start/service.py` | +1 −1 | L785 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_cost_visibility_answer_key.py` | +56 −0 | L311-366 |
| modified | `tests/test_cost_visibility_gate.py` | +6 −0 | L45-50 |
| modified | `tests/test_run_fault_resume.py` | +3 −2 | L1525-1526, L1869 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/ConnectedApp.tsx` | +15 −2 | L27, L306-319 |
| modified | `web/src/pages/connected/RunProgress.tsx` | +11 −6 | L22, L657, L661, L751, L761-767 |
| added | `web/src/pages/connected/costVisibility.answerKey.test.tsx` | +319 −0 | L1-319 |
| added | `web/src/pages/connected/costVisibility.role.test.tsx` | +73 −0 | L1-73 |
| added | `web/src/pages/connected/costVisibility.testWrapper.tsx` | +7 −0 | L1-7 |
| added | `web/src/pages/connected/costVisibility.ts` | +13 −0 | L1-13 |
| modified | `web/src/pages/connected/report/Record.capMeter.test.tsx` | +2 −1 | L6, L50 |
| modified | `web/src/pages/connected/report/Record.finalAudit.test.tsx` | +13 −10 | L6, L66, L80, L102, L119, L137-139, L148, L169, L193, L207, L216 |
| modified | `web/src/pages/connected/report/Record.test.tsx` | +2 −0 | L6, L71 |
| modified | `web/src/pages/connected/report/Record.tsx` | +14 −4 | L16, L127-128, L140, L240-241, L276-282, L290 |
| modified | `web/src/pages/connected/runProgressParts.tsx` | +52 −32 | L10, L50-55, L57-58, L85, L91, L269, L343-346, L349, L355-358, L365, L400-425, L429, L487-489 |
| modified | `web/src/pages/connected/runResume.test.tsx` | +19 −14 | L6, L133, L152, L190, L221-223, L299-301, L327, L354, L374, L396, L417, L435, L454, L481, L511 |
