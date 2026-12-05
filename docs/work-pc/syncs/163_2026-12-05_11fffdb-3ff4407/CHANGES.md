# Changes for the work PC

From `11fffdb56d4d` (the version the work PC last adapted) to `3ff44078ee7a` (2026-12-05T15:56:37Z). 16 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `042c9c41e` 2026-12-05 docs(work-pc): change pack for 11fffdb56
- `573cf9b31` 2026-12-05 fix(delivery): leave closing Bloomberg codes off instrument names in the Snapshot and charts (D216) (Merge pull request #412 from EricMG13/ql/fix-medium-report-ids-py)
- `3ff44078e` 2026-12-05 fix(cp-os): four launch and archive-search defects (quality loop) (Merge pull request #366 from EricMG13/ql/fix-medium-orc)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.importlinter` | +1 −1 | L39 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/credit_snapshot.py` | +15 −1 | L55, L353, L513-514, L788-794, L2522-2525 |
| modified | `src/deploy_workflow/credit_snapshot_workbook.py` | +161 −30 | L52, L103, L284-286, L365-366, L377-378, L690-728, L747-758, L804-816, L1492-1496, L1500-1503, L2317, L2335, L2342, L2346-2348, L2361, L2363, L2366-2372, L2374-2375, L2382, L2386, L2396-2398, L2402-2409, L3118-3119, L3123, L3126, L3138-3139, L3146, L3149, L3153, L3166, L3171, L3182, L3372-3392, L3405-3419, L3432 |
| added | `src/deploy_workflow/drawn_names.py` | +122 −0 | L1-122 |
| modified | `src/deploy_workflow/markdown_delivery.py` | +35 −12 | L55, L468-475, L477, L479-480, L546, L750-754, L756-758, L779, L851-852, L856-860, L1166-1169, L1196-1197 |
| modified | `src/deploy_workflow/owners/cpos.py` | +3 −0 | L1556-1558 |
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +31 −6 | L1650, L1677-1681, L1713, L1829, L1888, L3011-3015, removed after L3018, removed after L3026, L3199-3212, L3286, L3297, L3320 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/quality_loop/test_d_orc_006_edges.py` | +48 −0 | L1-48 |
| added | `tests/quality_loop/test_d_orc_007_edges.py` | +32 −0 | L1-32 |
| added | `tests/quality_loop/test_d_orc_011_edges.py` | +23 −0 | L1-23 |
| added | `tests/quality_loop/test_f_mrs_019.py` | +18 −0 | L1-18 |
| added | `tests/quality_loop/test_f_orc_014.py` | +27 −0 | L1-27 |
| added | `tests/quality_loop/test_f_orc_017.py` | +22 −0 | L1-22 |
| added | `tests/quality_loop/test_f_orc_029.py` | +39 −0 | L1-39 |
| added | `tests/test_drawn_instrument_names.py` | +483 −0 | L1-483 |
| modified | `tests/test_markdown_delivery_literal.py` | +34 −0 | L279-312 |
