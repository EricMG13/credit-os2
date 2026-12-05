# Changes for the work PC

From `b359730bad62` (the version the work PC last adapted) to `efebe937fb88` (2026-12-05T16:53:44Z). 4 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `b741d3208` 2026-12-05 docs(work-pc): change pack for b359730ba
- `efebe937f` 2026-12-05 fix(snapshot): no source references on the Model sheet (quality loop) (Merge pull request #365 from EricMG13/ql/fix-high-model-refs)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/credit_snapshot.py` | +81 −0 | L320-400 |
| modified | `src/deploy_workflow/credit_snapshot_workbook.py` | +170 −28 | L352-382, L392-394, L456-532, L853-854, L858-865, L867-868, L878, L1092, L1097, L1118, L1280-1293, L1359, L1362-1364, L1368-1382, L3140, L3143, L3210, L3212, L3217, L3219, removed after L3222, L3229-3230, removed after L3232, L3539, L3577 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/quality_loop/test_d_dlv1_001.py` | +383 −0 | L1-383 |
| added | `tests/quality_loop/test_f_dlv1_002.py` | +95 −0 | L1-95 |
