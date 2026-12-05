# Changes for the work PC

From `3f83621cae77` (the version the work PC last adapted) to `27e3a7ff753e` (2026-12-04T15:19:43Z). 14 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `e51b4a872` 2026-12-04 docs(work-pc): change pack for 3f83621ca
- `27e3a7ff7` 2026-12-04 fix(run-start): service entry point, local user, no-cost dates, unread documents (audit S5) (Merge pull request #390 from EricMG13/fix/audit-s5-start-service)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| added | `docs/rulings/2026-12-04-market-route-other-methods.md` | +39 −0 | L1-39 |

### proof

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `proof/admission.py` | +24 −3 | L18-30, L65-69, L109-113, L115 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +39 −8 | removed after L14, L440-442, L625-635, L737-740, L747, L768, L888-895, L898, L1010, L1038, L1051, L1095-1101 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +17 −5 | L402-403, L562-568, L610, L626, L633, L825, L828-829, L866-867 |
| added | `src/deploy_workflow/run_start/__main__.py` | +8 −0 | L1-8 |
| modified | `src/deploy_workflow/run_start/service.py` | +2 −2 | L811-812 |
| modified | `src/deploy_workflow/run_start/submissions.py` | +2 −0 | L898-899 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_audit_s5_local_user_market.py` | +93 −0 | L1-93 |
| added | `tests/test_audit_s5_market_auth.py` | +44 −0 | L1-44 |
| added | `tests/test_audit_s5_reading_text.py` | +62 −0 | L1-62 |
| added | `tests/test_audit_s5_run_start_entry.py` | +102 −0 | L1-102 |
| added | `tests/test_audit_s5_synthetic.py` | +150 −0 | L1-150 |
| modified | `tests/test_auth_deny_by_default.py` | +35 −4 | L335-346, L384-386, L402-417, L428-429, L707, L817 |
| modified | `tests/test_react_frontend.py` | +1 −0 | L628 |
