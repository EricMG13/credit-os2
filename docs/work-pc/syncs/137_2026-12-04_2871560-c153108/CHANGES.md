# Changes for the work PC

From `287156035db9` (the version the work PC last adapted) to `c153108b126f` (2026-12-04T17:37:13Z). 7 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `2432ac3ea` 2026-12-04 docs(work-pc): change pack for 287156035
- `c153108b1` 2026-12-04 fix(coverage): report state reads Unverified as the Library does (S16) (Merge pull request #381 from EricMG13/fix/audit-s16-coverage-state)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +9 −14 | L7-15, removed after L992 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/coverage.py` | +6 −3 | L411, L436-438, L443-444 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_audit_s16_unverified.py` | +29 −0 | L1-29 |
| modified | `tests/test_screens_parity_round.py` | +3 −3 | L28, L44-45 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| added | `web/src/pages/connected/coverage/FilterChips.s16.audit.test.tsx` | +53 −0 | L1-53 |
| modified | `web/src/pages/connected/coverage/model.ts` | +2 −2 | L917-918 |
| modified | `web/src/pages/connected/coverageData.ts` | +1 −1 | L27 |
