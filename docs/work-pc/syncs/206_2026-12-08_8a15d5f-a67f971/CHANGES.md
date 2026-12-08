# Changes for the work PC

From `8a15d5f03e55` (the version the work PC last adapted) to `a67f971fb815` (2026-12-08T00:17:29Z). 14 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `5b7f9a633` 2026-12-08 docs(work-pc): change pack for 8a15d5f03
- `a67f971fb` 2026-12-08 feat(rv): refuse the two-tab Universe layout; port fixtures (B1a2) (Merge pull request #580 from EricMG13/claude/last-items-b1a2)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `AGENTS.md` | +1 −1 | L77 |
| modified | `VERIFICATION.md` | +5 −19 | L7-11, removed after L980 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/rulings/2026-12-05-coverage-workbench-and-rv-book.md` | +1 −1 | L56 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/rv_book.py` | +21 −107 | removed after L20, L39, L43-44, removed after L53, L60-62, L488, removed after L489, L503, L505, L512, L516, removed after L622, L647, removed after L686, removed after L706, L711, L748, L758, L764, removed after L773, L775-776, L779-780, L784 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_coverage_workbench_regressions.py` | +4 −3 | L90, L104, L113, L115 |
| modified | `tests/test_market_history_answer_key.py` | +5 −5 | L16, L18, L43, L55, L69 |
| modified | `tests/test_market_match_answer_key.py` | +10 −10 | L15, L18, L31, L49, L61, L73, L85, L114, L123, L130 |
| modified | `tests/test_market_match_http.py` | +4 −4 | L50, L104, L120, L215 |
| modified | `tests/test_market_match_sector_limit.py` | +5 −5 | L11-12, L25, L34, L36 |
| modified | `tests/test_pr458_low_findings.py` | +3 −3 | L44, L48-49 |
| modified | `tests/test_rv_book.py` | +73 −35 | L88-90, L96, L99, L199, L206, L209-214, L354-356, L803-814, L819, L823-824, L830-831, L833, L843-844, L850-851, L853, L855, L858-859, L865-868, L873, L875-896, L909, L918-919, L933 |
| modified | `tests/test_rv_book_v2_answer_key.py` | +51 −94 | L6-9, L39, removed after L106, L124, removed after L127, removed after L132, L135-155, L160-162, L164-166, L179, L181-186, L214, L243-252 |
| modified | `tests/test_rv_book_v3_answer_key.py` | +22 −2 | L33, L82-97, L127, L129, L141, L147, L166 |
| modified | `tests/test_rv_desk.py` | +2 −2 | L1861, L1891 |
