# Changes for the work PC

From `ed65fa000212` (the version the work PC last adapted) to `17a51c82898c` (2026-12-03T16:22:51Z). 3 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `5f604d249` 2026-12-03 docs(work-pc): change pack for ed65fa000
- `17a51c828` 2026-12-03 fix(cp4): refuse a threshold number split by a space, mark or invisible character (Merge pull request #347 from EricMG13/fix/cp4-split-threshold)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +10 −0 | L7-16 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_vii/cp4_legal.py` | +75 −1 | L27, L304-366, L409-412, L792-798 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_cp4_split_threshold.py` | +246 −0 | L1-246 |
