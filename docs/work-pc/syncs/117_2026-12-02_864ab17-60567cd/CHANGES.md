# Changes for the work PC

From `864ab17ece15` (the version the work PC last adapted) to `60567cd2e051` (2026-12-02T18:03:21Z). 3 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `15251dc9c` 2026-12-02 docs(work-pc): change pack for 864ab17ec
- `60567cd2e` 2026-12-02 ci: shard the web tests, split the web job, cancel superseded runs (Merge pull request #333 from EricMG13/claude/gate-checks-performance-d2e68e)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.gitignore` | +1 −0 | L33 |

### .github

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.github/workflows/checks.yml` | +67 −3 | L7-11, L76-77, removed after L114, L149-208 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/QUALITY-GATE.md` | +5 −3 | L189-193 |
