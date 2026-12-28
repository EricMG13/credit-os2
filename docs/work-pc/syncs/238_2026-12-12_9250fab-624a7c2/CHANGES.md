# Changes for the work PC

From `9250fab54632` (the version the work PC last adapted) to `624a7c2fcf26` (2026-12-12T11:02:06Z). 35 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `71af79a12` 2026-12-12 docs(work-pc): change pack for 9250fab54
- `624a7c2fc` 2026-12-12 Factory gaps P3 C1b: Codex service tier dispatch and reviewer candidate isolation (Merge pull request #612 from EricMG13/claude/fg3-c1b-dispatch-tier)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +41 −26 | L7-47, removed after L976 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/fixtures/dev_dispatch/account_read_response.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_dispatch/initialize_response.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_dispatch/inputs/cohort_builder.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_dispatch/inputs/cohort_reviewer.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_dispatch/inputs/policy.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_dispatch/model_list_page1.json` | +44 −0 | L1-44 |
| added | `tests/fixtures/dev_dispatch/model_list_page2.json` | +43 −0 | L1-43 |
| added | `tests/fixtures/dev_dispatch/seeds/b_luna.sql` | +14 −0 | L1-14 |
| added | `tests/fixtures/dev_dispatch/seeds/b_luna_sol_canary.sql` | +20 −0 | L1-20 |
| added | `tests/fixtures/dev_dispatch/seeds/b_sol.sql` | +14 −0 | L1-14 |
| added | `tests/fixtures/dev_dispatch/seeds/b_sol_luna_canary.sql` | +20 −0 | L1-20 |
| added | `tests/fixtures/dev_dispatch/seeds/r_astra63_high.sql` | +14 −0 | L1-14 |
| added | `tests/fixtures/dev_dispatch/seeds/r_sol_xhigh.sql` | +14 −0 | L1-14 |
| added | `tests/fixtures/dev_dispatch/seeds/race_b_luna_canary_start.sql` | +16 −0 | L1-16 |
| added | `tests/fixtures/dev_dispatch/seeds/race_b_terra_canary_start.sql` | +18 −0 | L1-18 |
| added | `tests/fixtures/dev_dispatch/thread_settings_updated_luna_tier_default.json` | +26 −0 | L1-26 |
| added | `tests/fixtures/dev_dispatch/thread_settings_updated_luna_tier_priority.json` | +26 −0 | L1-26 |
| added | `tests/fixtures/dev_dispatch/thread_settings_updated_sol_tier_null.json` | +26 −0 | L1-26 |
| added | `tests/fixtures/dev_dispatch/thread_settings_updated_sol_tier_priority.json` | +26 −0 | L1-26 |
| added | `tests/fixtures/dev_dispatch/thread_settings_updated_sol_tier_ultrafast.json` | +26 −0 | L1-26 |
| added | `tests/fixtures/dev_dispatch/thread_start_response_luna_medium_observed_default.json` | +31 −0 | L1-31 |
| added | `tests/fixtures/dev_dispatch/thread_start_response_luna_medium_observed_null.json` | +31 −0 | L1-31 |
| added | `tests/fixtures/dev_dispatch/thread_start_response_luna_medium_observed_priority.json` | +31 −0 | L1-31 |
| added | `tests/fixtures/dev_dispatch/thread_start_response_sol_high_observed_null.json` | +31 −0 | L1-31 |
| added | `tests/fixtures/dev_dispatch/thread_start_response_sol_high_observed_priority.json` | +31 −0 | L1-31 |
| added | `tests/fixtures/dev_dispatch/thread_start_response_sol_high_observed_ultrafast.json` | +31 −0 | L1-31 |
| added | `tests/fixtures/dev_dispatch/thread_start_response_sol_xhigh_observed_ultrafast.json` | +31 −0 | L1-31 |
| added | `tests/fixtures/dev_dispatch/thread_start_sol_ultrafast.json` | +21 −0 | L1-21 |
| added | `tests/fixtures/dev_dispatch/thread_start_untiered.json` | +20 −0 | L1-20 |
| added | `tests/fixtures/dev_dispatch/turn_completed.json` | +12 −0 | L1-12 |
| added | `tests/fixtures/dev_dispatch/turn_start_response.json` | +1 −0 | L1 |
| modified | `tests/test_dev_dispatch.py` | +1088 −0 | L490-491, L620-621, L722-723, L780-1861 |
| modified | `tests/test_dev_ledger.py` | +48 −0 | L1201-1248 |

### tools

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tools/dev_dispatch.py` | +225 −65 | L23, L31, L52-53, L61, L136-144, L168, L178, L195-200, L216-228, L231-234, L336, L359-362, L369-435, L439-440, L444-446, L448-451, L470, L500-508, L510-511, L529-536, L589, L614-630, L633, L724-741, L746-754, L761-762, L768-769, L785-786, L805, L808, L821-825, L828-837, L859, L873-878, L894, L908, L923, L942-945, L967-968 |
