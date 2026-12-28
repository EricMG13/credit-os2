# Changes for the work PC

From `6a29f0beabbf` (the version the work PC last adapted) to `164edc69e4a3` (2026-12-07T22:15:05Z). 17 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `c3cc84202` 2026-12-07 docs(work-pc): change pack for 6a29f0bea
- `164edc69e` 2026-12-07 feat(last-items A-b2): RV Book loan checklist writes identity.loan_ids (Merge pull request #578 from EricMG13/claude/last-items-a-b2)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +5 −0 | L7-11 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/ConnectedApp.sheet.test.tsx` | +1 −1 | L384 |
| modified | `web/src/pages/connected/StartRun.tsx` | +36 −4 | L25, L34-41, L649-650, L659-663, L670, L759-760, L762-765, L767-769, L774, L795-802, L1758 |
| modified | `web/src/pages/connected/api.ts` | +3 −0 | L33, L42-43 |
| modified | `web/src/pages/connected/start/ContextStep.rvPrefill.test.tsx` | +70 −1 | L1, L102, L160-161, L181, L219-283 |
| modified | `web/src/pages/connected/start/ContextStep.test.tsx` | +1 −0 | L146 |
| modified | `web/src/pages/connected/start/ContextStep.tsx` | +7 −0 | L45, L371-376 |
| added | `web/src/pages/connected/start/LoanChecklist.tsx` | +76 −0 | L1-76 |
| modified | `web/src/pages/connected/start/carry.sent.test.tsx` | +39 −0 | L275-313 |
| modified | `web/src/pages/connected/start/contextSummary.test.ts` | +4 −1 | L234, L237-239 |
| modified | `web/src/pages/connected/start/contextSummary.ts` | +7 −2 | L242-248 |
| modified | `web/src/pages/connected/start/intake.ts` | +5 −1 | L15, L21, L274, L353-354 |
| modified | `web/src/pages/connected/start/intakeHooks.ts` | +3 −1 | L3, L137, L156 |
| modified | `web/src/pages/connected/start/plain.test.ts` | +3 −0 | L230-232 |
| modified | `web/src/pages/connected/start/plain.ts` | +4 −1 | L137, L279, L298-299 |
| modified | `web/src/pages/connected/start/reviewInputs.ts` | +10 −1 | L13, L115, L136-143 |
| modified | `web/src/pages/connected/start/sector.ts` | +40 −1 | L1, L30-64, L74-77 |
