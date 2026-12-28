# Changes for the work PC

From `931c3c9acc4b` (the version the work PC last adapted) to `44fd6f19bf3d` (2026-12-02T02:25:23Z). 8 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `87528799` 2026-12-02 docs(work-pc): change pack for 931c3c9a
- `44fd6f19` 2026-12-02 Redo batch: remove dead Coverage data exports (Merge pull request #315 from EricMG13/claude/batch-dead-exports)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +14 −0 | L7-20 |

### .github

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.github/workflows/checks.yml` | +1 −1 | L107 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/coverage/ciGuard.test.ts` | +1 −1 | L13 |
| deleted | `web/src/pages/connected/coverage/shared.ts` | +0 −10 | — |
| deleted | `web/src/pages/connected/coverageData.s21-1-3.test.ts` | +0 −57 | — |
| deleted | `web/src/pages/connected/coverageData.search.test.ts` | +0 −91 | — |
| modified | `web/src/pages/connected/coverageData.test.ts` | +3 −284 | removed after L1, removed after L2, removed after L3, removed after L4, removed after L11, L105, removed after L106, removed after L112, removed after L126, L151, removed after L158, removed after L162, L228, removed after L233, removed after L238, removed after L243 |
| modified | `web/src/pages/connected/coverageData.ts` | +1 −226 | removed after L2, removed after L201, removed after L210, L246, removed after L304 |
