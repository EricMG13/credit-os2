# Changes for the work PC

From `71d5a363a0e1` (the version the work PC last adapted) to `e98f8f49ee31` (2026-12-08T14:34:51Z). 5 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `bf79d6345` 2026-12-08 docs(work-pc): change pack for 71d5a363a
- `e98f8f49e` 2026-12-08 fix: CP-1 gross-profit skip and amendment file names (Lows G2) (Merge pull request #605 from EricMG13/claude/lows-python)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +8 −22 | L7-14, removed after L978 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/owners/cpos_cp1_check.py` | +17 −2 | L1214-1224, L1232-1236, L1238 |
| modified | `src/deploy_workflow/run_expectations.py` | +1 −1 | L160 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_cpos_cp1_check.py` | +25 −0 | L2325-2336, L2364-2376 |
| modified | `tests/test_run_expectations_documents.py` | +2 −0 | L110-111 |
