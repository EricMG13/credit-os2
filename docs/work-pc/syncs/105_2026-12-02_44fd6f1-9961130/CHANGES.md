# Changes for the work PC

From `44fd6f19bf3d` (the version the work PC last adapted) to `9961130f758f` (2026-12-02T02:48:08Z). 5 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `f1638958` 2026-12-02 docs(work-pc): change pack for 44fd6f19
- `9961130f` 2026-12-02 ci: pin every workflow action to a commit SHA (Merge pull request #310 from EricMG13/claude/jovial-lamarr-13c634)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +8 −1 | L7-13, L19 |

### .github

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.github/workflows/checks.yml` | +10 −10 | L12, L15, L34, L37, L41, L76, L90, L114, L135, L150 |
| modified | `.github/workflows/weekly-tests.yml` | +3 −3 | L14, L17, L21 |
| modified | `.github/workflows/work-pc-pack.yml` | +2 −2 | L26, L30 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_repo_rules.py` | +57 −0 | L351-407 |
