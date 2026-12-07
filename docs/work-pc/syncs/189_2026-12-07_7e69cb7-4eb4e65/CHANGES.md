# Changes for the work PC

From `7e69cb7f3089` (the version the work PC last adapted) to `4eb4e653d3c4` (2026-12-07T06:30:13Z). 14 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `f6f60b129` 2026-12-07 docs(work-pc): change pack for 7e69cb7f3
- `4eb4e653d` 2026-12-07 [DRAFT — D-W2-04] feat(coverage-engine): PR 2E-1b-2 Coverage v2 HTTP routes, AdmissionGate, and Purge 410 (Merge pull request #461 from EricMG13/feat/cov-w2e1b2-coverage-http)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +8 −0 | L7-14 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/audit/2026-12-04-quality-loop/tools/anchor-sources.json` | +1 −0 | L6 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +63 −7 | L16, L59-60, L62, L591-593, L650-665, L692-693, L714, L755, L792, L803, L835, L1042-1057, removed after L1137, L1144-1154, L1160, L1165-1168, L1186 |
| modified | `react_frontend/coverage_engine/analytics.py` | +5 −1 | L169-172, L181 |
| added | `react_frontend/coverage_engine/http_routes.py` | +260 −0 | L1-260 |
| modified | `react_frontend/coverage_engine/service.py` | +27 −10 | L16, L30-37, L98, L107, L126-127, L131, L137, L150, L161, L171, L207-209, L270, L280, L289, L292, L300, L318 |
| modified | `react_frontend/coverage_engine/service_projections.py` | +12 −7 | L12-13, L52, L133-139, L148, L228 |
| modified | `react_frontend/coverage_engine/signal_projection.py` | +1 −1 | L172 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/http_base.py` | +98 −0 | L41, L43, L46, L70, L110-203 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_auth_deny_by_default.py` | +85 −7 | L139-149, L273, L283-284, L376-384, L402-404, L413, L416, L475-501, L512, L763, L792-794, L904-906, L922-943 |
| added | `tests/test_coverage_http_answer_key.py` | +206 −0 | L1-206 |
| added | `tests/test_coverage_http_errors.py` | +70 −0 | L1-70 |
| modified | `tests/test_coverage_service_round3.py` | +143 −2 | L3-4, L7-9, L54-68, L70-192 |
| modified | `tests/test_http_base.py` | +88 −0 | L12, L909-995 |
