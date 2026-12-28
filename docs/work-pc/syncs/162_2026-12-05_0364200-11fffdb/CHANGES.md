# Changes for the work PC

From `0364200474b6` (the version the work PC last adapted) to `11fffdb56d4d` (2026-12-05T15:44:21Z). 10 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `e53c38ea7` 2026-12-05 fix(snapshot): market tabs, gap reasons, refresh disclosure, workbook checks, asset type (D-DLV1-002/003/004/007/011/012) (Merge pull request #370 from EricMG13/ql/fix-medium-snapshot)
- `11fffdb56` 2026-12-05 docs(work-pc): change pack for 036420047

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/credit_snapshot.py` | +88 −29 | L108-118, L420-421, L423, L432-433, L445, L1200-1202, L1216-1221, L2468, L2537-2539, L2548-2549, L2659-2663, L2667-2676, L2699-2704, L2708-2728, L2741-2742, L2744-2745, L2751-2752, L2756, L2761, L2766-2767, L2772-2775 |
| modified | `src/deploy_workflow/credit_snapshot_workbook.py` | +1 −0 | L190 |
| modified | `src/deploy_workflow/portfolio_workbook.py` | +24 −6 | L65-66, L70, L180, L187, L201, L334-342, L349-352, L354, L367, L369-371 |
| modified | `src/deploy_workflow/sector_rv_refresh.py` | +19 −2 | L590-599, L603-604, L610-616 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/quality_loop/test_f_dlv1_007.py` | +92 −0 | L1-92 |
| added | `tests/quality_loop/test_f_dlv1_008_asset_type.py` | +54 −0 | L1-54 |
| added | `tests/quality_loop/test_f_dlv1_017.py` | +22 −0 | L1-22 |
| added | `tests/quality_loop/test_f_dlv1_022.py` | +27 −0 | L1-27 |
| added | `tests/quality_loop/test_snapshot_fix_edges.py` | +188 −0 | L1-188 |
| modified | `tests/test_credit_snapshot.py` | +5 −1 | L1624-1628 |
