# Changes for the work PC

From `79d75911fae4` (the version the work PC last adapted) to `e416383be1a5` (2026-12-05T12:58:56Z). 4 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `85e660ed9` 2026-12-05 fix(report): CP-2A stress flow asserts no side the handoff does not state (Merge pull request #391 from EricMG13/ql/fix-high-stress-lanes)
- `1d88b262c` 2026-12-05 docs(work-pc): change pack for 79d75911f
- `e416383be` 2026-12-05 fix(report): the stress flow card states its skipped rows (D-WRP1-017) (Merge pull request #399 from EricMG13/ql/fix-medium-map-gaps)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### web

| Status | File | +/- | Where |
|---|---|---|---|
| added | `web/src/pages/connected/report/leads/cp2a.ql-F-WRP1-032.test.tsx` | +82 −0 | L1-82 |
| modified | `web/src/pages/connected/report/leads/cp2a.tsx` | +11 −13 | L9, L17, L97-105 |
| modified | `web/src/pages/connected/report/leads/draws.test.tsx` | +3 −3 | L101, L104-105 |
| modified | `web/src/pages/connected/report/leads/parts.tsx` | +24 −10 | L934, L939-961 |
