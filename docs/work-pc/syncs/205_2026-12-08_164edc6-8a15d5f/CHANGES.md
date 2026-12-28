# Changes for the work PC

From `164edc69e4a3` (the version the work PC last adapted) to `8a15d5f03e55` (2026-12-08T00:17:13Z). 7 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `b45c43847` 2026-12-07 docs(work-pc): change pack for 164edc69e
- `8a15d5f03` 2026-12-08 feat(rv): parse the RV Book v3 Loans layout (B1a1) (Merge pull request #579 from EricMG13/claude/last-items-b1a1)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/coverage_engine/live_market.py` | +5 −2 | L432-434, L439-440 |
| modified | `react_frontend/market_match.py` | +2 −1 | L19, L155 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/coverage_vocabulary.py` | +4 −0 | L412-414, L455 |
| modified | `src/deploy_workflow/rv_book.py` | +125 −15 | L36-37, L41, L44, L56-66, L144-145, L149-158, L163, L173, L487, L489, L501-502, L505-507, L509, L516, L520, L628, L652, L657, L750-819, removed after L820, L835, L860-870, L904 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/rv_book_workbook.py` | +86 −0 | L256-341 |
| modified | `tests/test_live_builder.py` | +17 −0 | L660-676 |
| added | `tests/test_rv_book_v3_answer_key.py` | +192 −0 | L1-192 |
