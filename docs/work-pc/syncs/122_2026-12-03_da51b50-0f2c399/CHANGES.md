# Changes for the work PC

From `da51b505433c` (the version the work PC last adapted) to `0f2c3994da0e` (2026-12-03T10:44:39Z). 3 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `cb81ba53e` 2026-12-03 docs(work-pc): change pack for da51b5054
- `0f2c3994d` 2026-12-03 fix(coverage): money Trend filter over a negative or zero prior (D23) (Merge pull request #337 from EricMG13/design/d23-trend-negative-prior)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +15 −26 | L7-21, removed after L962 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/fixtures/coverage/membership.cases.json` | +538 −0 | L1919-2456 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/coverage/model.ts` | +49 −13 | L763-764, L766-768, L770, L776-781, L785, removed after L802, L804-834, L837, L849, L858, L862, L1034 |
