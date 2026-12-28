# Changes for the work PC

From `e548f89115cd` (the version the work PC last adapted) to `249b41041123` (2026-12-07T01:09:32Z). 14 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `3a6602817` 2026-12-07 docs(work-pc): change pack for e548f8911
- `249b41041` 2026-12-07 Merge 4cedb7223869437253f4c87ada26fd0ee2f8a333 into 3a66028176142f83582c466787fe6d46c69be528

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/coverage.py` | +7 −4 | L17, L120-122, L130-132 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_vii/markdown_comments.py` | +13 −5 | L8-10, L12, L17, L25-32 |
| modified | `src/deploy_workflow/credit_os/handoff_fields.py` | +17 −2 | L493-497, L525-536 |
| modified | `src/deploy_workflow/credit_os/source.py` | +36 −17 | L19, L112-113, L116-117, L138, L241, L244-246, L249, L254-258, L270-271, L277-289, L292-294, L297-298 |
| modified | `src/deploy_workflow/credit_os/store.py` | +70 −18 | L246, L258, L492, L1086, L1088, L1091-1092, L1096-1153, L1362, L1369-1370, L1400-1401 |
| modified | `src/deploy_workflow/handoff_delivery.py` | +3 −1 | L474-476 |
| modified | `src/deploy_workflow/owners/cpos_launch_tables.py` | +15 −17 | L18-19, L1355, L3131, L3138-3148 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/fixtures/stated-gap/cases.json` | +20 −0 | L1-20 |
| added | `tests/test_credit_os_source_regex.py` | +68 −0 | L1-68 |
| modified | `tests/test_credit_os_store.py` | +140 −0 | L3403-3460, L3478-3559 |
| added | `tests/test_launch_table_reader_parity.py` | +75 −0 | L1-75 |
| added | `tests/test_markdown_comments.py` | +21 −0 | L1-21 |
| modified | `tests/test_react_coverage.py` | +15 −0 | L889-903 |
| added | `tests/test_stated_gap_fixture.py` | +23 −0 | L1-23 |
