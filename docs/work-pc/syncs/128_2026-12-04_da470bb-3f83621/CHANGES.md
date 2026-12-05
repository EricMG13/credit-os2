# Changes for the work PC

From `da470bbc81d7` (the version the work PC last adapted) to `3f83621cae77` (2026-12-04T14:25:12Z). 4 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `3f5baf14a` 2026-12-04 docs(work-pc): change pack for da470bbc8
- `3f83621ca` 2026-12-04 fix(provenance): resumed runs read their chain's run kind (audit S9.5) (Merge pull request #393 from EricMG13/fix/audit-s9-run-kind-chain)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/run_activity.py` | +4 −78 | L18, removed after L313, removed after L406, L436-438 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/library_index.py` | +150 −17 | L687-738, L740, L747, L749-843, L846 |
| modified | `src/deploy_workflow/owners/cpos.py` | +3 −1 | L1359-1361 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_audit_s9_chain.py` | +422 −0 | L1-422 |
