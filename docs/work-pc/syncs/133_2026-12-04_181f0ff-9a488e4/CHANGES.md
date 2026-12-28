# Changes for the work PC

From `181f0ff9dc29` (the version the work PC last adapted) to `9a488e427bbf` (2026-12-04T17:02:09Z). 9 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `4718f447c` 2026-12-04 docs(work-pc): change pack for 181f0ff9d
- `9a488e427` 2026-12-04 fix(delivery): Credit Snapshot file name, scope limits and 15-digit numbers (audit S10) (Merge pull request #415 from EricMG13/fix/audit-s10-workbook-delivery)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/deliverables.py` | +24 −1 | L260-271, L291-299, L305-307 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/credit_snapshot_workbook.py` | +69 −13 | L20-22, L44, L48, L305-324, L353-354, L359, L364-366, L373, L378-383, L427-437, L2583-2584, L2587-2589, L2656-2658, L2660, L2665, L2667-2668, L2672-2673, L2680-2681, L2684, L2906-2907, L2999 |
| modified | `src/deploy_workflow/handoff_delivery.py` | +4 −0 | L18, L986-988 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_audit_s10_delivery.py` | +102 −0 | L1-102 |
| added | `tests/test_audit_s10_rounding.py` | +181 −0 | L1-181 |
| added | `tests/test_audit_s10_scope_limits.py` | +125 −0 | L1-125 |
| modified | `tests/test_credit_snapshot_fidelity.py` | +5 −4 | L681, L683-684, L698, L921 |
| modified | `tests/test_credit_snapshot_formulas.py` | +7 −2 | L1137, L1148-1153 |
| modified | `tests/test_react_frontend.py` | +3 −1 | L960-962 |
