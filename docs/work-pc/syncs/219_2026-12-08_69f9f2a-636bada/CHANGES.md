# Changes for the work PC

From `69f9f2ad353d` (the version the work PC last adapted) to `636badabba28` (2026-12-08T08:27:12Z). 18 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `b47537f4e` 2026-12-08 docs(work-pc): change pack for 69f9f2ad3
- `636badabb` 2026-12-08 fix(engine,ux): T4.4 gross profit check, context_limit stop reason, bridge commas, runway clarity & Chrome visual polish [Stack 5/5] (Merge pull request #593 from EricMG13/fix/pr4-engine-ux)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +1 −1 | L20 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/run_activity.py` | +4 −0 | L207-210 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/owners/cpos_cp1_check.py` | +77 −0 | L1202-1277, L1462 |
| modified | `src/deploy_workflow/run_events.py` | +19 −12 | L228-241, L243-244, removed after L248, L253-255 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_cpos_cp1_check.py` | +183 −0 | L2169-2351 |
| modified | `tests/test_react_run_activity.py` | +39 −0 | L306-344 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/libraryTable/EvidenceHub.test.tsx` | +41 −0 | L199-239 |
| modified | `web/src/pages/connected/libraryTable/EvidenceHubTab.tsx` | +15 −3 | L30-34, L54-60, L83, L134, L137 |
| modified | `web/src/pages/connected/report/leads/bridge.test.tsx` | +26 −1 | L3, L105-129 |
| modified | `web/src/pages/connected/report/leads/bridge.tsx` | +24 −8 | L10-21, L31-38, L92, L187, L197, L210 |
| modified | `web/src/pages/connected/report/leads/cp2d.test.tsx` | +25 −0 | L429-453 |
| modified | `web/src/pages/connected/report/leads/cp3c.test.tsx` | +3 −2 | L395, L411-412 |
| modified | `web/src/pages/connected/report/leads/cp3c.tsx` | +1 −1 | L130 |
| modified | `web/src/pages/connected/report/leads/foundation/Maturity.test.tsx` | +38 −0 | L546-583 |
| modified | `web/src/pages/connected/report/leads/foundation/maturityGeometry.ts` | +25 −9 | L53-54, L56, L73, L77-94, L103, L105, L112 |
| modified | `web/src/pages/connected/report/leads/liquidityRunway.tsx` | +4 −1 | L69-72 |
| added | `web/src/pages/connected/runProgressParts.test.tsx` | +36 −0 | L1-36 |
| modified | `web/src/pages/connected/runProgressParts.tsx` | +1 −1 | L151 |
