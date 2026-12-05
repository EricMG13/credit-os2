# Changes for the work PC

From `34be427dda96` (the version the work PC last adapted) to `181f0ff9dc29` (2026-12-04T16:55:53Z). 4 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `c75ff3fa6` 2026-12-04 docs(work-pc): change pack for 34be427dd
- `181f0ff9d` 2026-12-04 test(web): make three flaky web tests deterministic (C2-002, K7, C3-012) (Merge pull request #410 from EricMG13/claude/confident-elgamal-6d65d1)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +8 −0 | L7-14 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/ConnectedApp.leaving.test.tsx` | +17 −0 | L33-39, L45, L51, L56, L70, L86, L94, L108, L118, L123, L232 |
| modified | `web/src/pages/connected/ConnectedApp.options.test.tsx` | +8 −6 | L88, L201-207 |
| modified | `web/src/pages/connected/report.auditFollowups.test.tsx` | +3 −1 | L145-147 |
