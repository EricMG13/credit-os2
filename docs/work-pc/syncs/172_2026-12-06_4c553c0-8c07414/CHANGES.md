# Changes for the work PC

From `4c553c0a8b7e` (the version the work PC last adapted) to `8c07414f8d1a` (2026-12-06T05:36:19Z). 8 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `884cd2b4f` 2026-12-06 docs(work-pc): change pack for 4c553c0a8
- `8c07414f8` 2026-12-06 fix(screens): close the three #458 security-review Lows (revision, v1 409/omittedV2Only, share/alert authz) (Merge pull request #460 from EricMG13/claude/funny-dijkstra-eim8lb)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +25 −1 | L60-61, L937-954, L1097-1101 |
| modified | `react_frontend/coverage_engine/authz.py` | +44 −1 | L7, L177-219 |
| modified | `react_frontend/screens.py` | +9 −1 | L1101-1104, L1138-1142 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/accounts/screens.py` | +71 −4 | L25, L45-47, L70-89, L390, L392-394, L444, L453-471, L475-478, L496, L535-536, L545, L555-556, L561-569, L625-626, L786, L791 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_screens_sector_levels.py` | +3 −2 | L264-265, L270 |
| added | `tests/test_screens_security_lows.py` | +175 −0 | L1-175 |
| modified | `tests/test_screens_v2_store.py` | +11 −5 | L61-62, L64, L66, L68-73, L76 |
| modified | `tests/test_screens_v2_store_answer_key.py` | +2 −1 | L177-178 |
