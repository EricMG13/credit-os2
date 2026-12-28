# Changes for the work PC

From `e3f09a7690f9` (the version the work PC last adapted) to `e548f89115cd` (2026-12-07T00:45:31Z). 18 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `b1e00e20b` 2026-12-07 docs(work-pc): change pack for e3f09a769
- `e548f8911` 2026-12-07 Merge 9db201eb8e599b8ec87233b1785b6cae8a26f52b into b1e00e20b74146886c0c8e42125544f08e896227

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `METHODOLOGY-REVIEW.md` | +3 −1 | L52, L78-79 |
| modified | `VERIFICATION.md` | +8 −0 | L16-23 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| added | `docs/rulings/2026-12-06-cp2a-downside-designation.md` | +57 −0 | L1-57 |

### proof

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `proof/handoffs/CP-2A.md` | +5 −5 | L85-89 |
| modified | `proof/handoffs/CP-2G.md` | +5 −5 | L82, L213-214, L217-218 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/method_scripts.py` | +20 −0 | L261-280 |
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +199 −6 | L198, L200, L2447, L2719, L2728, L2731-2732, L2776-2941, L2944-2951, L2958, L2960-2976 |
| modified | `src/deploy_workflow/owners/cpos_launch_prompts.py` | +30 −6 | L305-308, L319-324, L354-360, L450-458, L594-597 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/quality_loop/test_d_orc_008_pins.py` | +6 −2 | L220, L226, L229-232 |
| modified | `tests/test_coverage_risk_answer_key.py` | +24 −3 | L131-154 |
| modified | `tests/test_coverage_risk_extractors.py` | +6 −2 | L40-45 |
| added | `tests/test_cp2a_designation.py` | +449 −0 | L1-449 |
| added | `tests/test_cp2g_downside_copy.py` | +183 −0 | L1-183 |
| modified | `tests/test_cpos_launch.py` | +7 −1 | L1894-1899, L1906 |
| modified | `tests/test_cpos_launch_tables.py` | +4 −4 | L538-540, L542 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/scripts/connected-proof.mjs` | +1 −1 | L1362 |
| modified | `web/src/pages/connected/report/Downside.test.tsx` | +37 −0 | L511-523, L649-672 |
| modified | `web/src/pages/connected/report/Downside.tsx` | +20 −15 | L96-112, L116, L255-256 |
