# Changes for the work PC

From `7a2027334b4f` (the version the work PC last adapted) to `5b6f8993db88` (2026-12-08T09:19:10Z). 2 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `54e4ab837` 2026-12-08 docs(work-pc): change pack for 7a2027334
- `5b6f8993d` 2026-12-08 test(coverage): freeze the collected-suite heap during the perf budget benchmark (Merge pull request #598 from EricMG13/claude/perf-budget-gc-freeze)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +4 −0 | L7-10 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_coverage_perf_budget.py` | +80 −36 | L3, L5, L10, L12, L145-157, L159-221 |
