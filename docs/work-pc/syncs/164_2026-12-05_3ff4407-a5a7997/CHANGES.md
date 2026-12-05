# Changes for the work PC

From `3ff44078ee7a` (the version the work PC last adapted) to `a5a79978d77b` (2026-12-05T16:16:08Z). 6 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `226d1e69e` 2026-12-05 docs(work-pc): change pack for 3ff44078e
- `a5a79978d` 2026-12-05 fix(rv): read Bloomberg-headed desk books and say when a sheet is refused (D-DLV1-005) (Merge pull request #405 from EricMG13/ql/fix-medium-rv-header)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/credit_snapshot.py` | +67 −18 | L434-436, L2552, L2744, L2746-2747, L2751, L2753, L2756-2784, L2787-2789, L2803-2814, L2830-2843 |
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +3 −2 | L735, L773, L775 |
| modified | `src/deploy_workflow/run_expectations.py` | +15 −3 | L868-881, removed after L882, L886 |
| modified | `src/deploy_workflow/rv_book.py` | +2 −2 | L25, L99 |
| modified | `src/deploy_workflow/sector_rv_refresh.py` | +80 −26 | L58-61, L202, L229, L232, L253, L452-453, L455, L457-471, L473, L476-493, L503-522, L639, L643-648, L657, L670-672, L693, L911, L942, L1010 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/quality_loop/test_f_dlv1_007.py` | +265 −2 | L1, L3-5, L15, L17, L21, L23, L25, L29, L31-173, L244-355 |
