# Changes for the work PC

From `fcf4443bc74e` (the version the work PC last adapted) to `124d800aeaf8` (2026-12-08T01:29:12Z). 8 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `fb002c2cf` 2026-12-08 docs(work-pc): change pack for fcf4443bc
- `124d800ae` 2026-12-08 fix(rv): find the RV header row by search; v3 consumers verified (B1b) (Merge pull request #582 from EricMG13/claude/last-items-b1b)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +5 −0 | L7-11 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/credit_snapshot.py` | +21 −21 | L3134, L3137, L3140-3145, L3161-3162, L3190, L3200-3202, L3204, L3240-3244, L3246 |
| modified | `src/deploy_workflow/rv_book.py` | +1 −1 | L58 |
| modified | `src/deploy_workflow/sector_rv_refresh.py` | +48 −18 | L19, L23, L162-169, L500-521, L525-527, L533, L541, L668, L946-955 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_credit_snapshot.py` | +13 −0 | L1876-1888 |
| modified | `tests/test_live_builder.py` | +25 −1 | L22, L677-700 |
| added | `tests/test_rv_book_v3_consumers.py` | +88 −0 | L1-88 |
| modified | `tests/test_sector_rv_refresh.py` | +121 −0 | L23, L955-987, L1350-1436 |
