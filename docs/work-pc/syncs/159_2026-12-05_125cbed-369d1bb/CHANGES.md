# Changes for the work PC

From `125cbed95714` (the version the work PC last adapted) to `369d1bbd90e8` (2026-12-05T15:02:45Z). 4 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `67c285743` 2026-12-05 docs(work-pc): change pack for 125cbed95
- `ef760cf82` 2026-12-05 test(coverage): raise findByRole timeout in Coverage.s11b.audit.test.tsx (Merge pull request #435 from EricMG13/pm/fix-coverage-s11b-timeout)
- `369d1bbd9` 2026-12-05 fix(inputs): a boolean workbook cell is never read as 1 or 0 (D-ENG1-010) (Merge pull request #394 from EricMG13/ql/fix-medium-export-bool)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_vii/inputs/portfolio_export.py` | +2 −2 | L44, L534 |
| modified | `src/deploy_vii/inputs/rv_quotes.py` | +16 −2 | L310-318, L368, L375-380 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_xlsx_boolean_cells.py` | +120 −0 | L1-120 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/Coverage.s11b.audit.test.tsx` | +5 −1 | L28-32 |
