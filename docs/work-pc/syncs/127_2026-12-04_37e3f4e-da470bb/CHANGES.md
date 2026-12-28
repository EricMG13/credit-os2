# Changes for the work PC

From `37e3f4e33df7` (the version the work PC last adapted) to `da470bbc81d7` (2026-12-04T13:10:53Z). 26 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `fa6fa6bed` 2026-12-04 docs(work-pc): change pack for 37e3f4e33
- `fb1d1c2e0` 2026-12-04 fix(provenance): a synthetic run is never labelled Model provider (audit S9) (Merge pull request #389 from EricMG13/fix/audit-s9-run-kind)
- `da470bbc8` 2026-12-04 fix(start): standing portfolios on a fresh root and in a no-cost test (audit S4) (Merge pull request #387 from EricMG13/fix/audit-s4-start-portfolios)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/run_metadata.py` | +13 −22 | L18-25, L118, L121, L124-126 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/credit_snapshot.py` | +10 −4 | L2503, L2519-2521, L2525-2530 |
| modified | `src/deploy_workflow/library_index.py` | +111 −3 | L32, L36, L47, L50-51, L59, L620-717, L750-756 |
| modified | `src/deploy_workflow/owners/cpos.py` | +19 −2 | L72-77, L1239-1241, L1354-1363 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/library_fixtures.py` | +49 −8 | L9, L128-166, L281-289 |
| added | `tests/test_audit_s9_delivery_words.py` | +131 −0 | L1-131 |
| added | `tests/test_audit_s9_missing_fields.py` | +27 −0 | L1-27 |
| added | `tests/test_audit_s9_mutants.py` | +111 −0 | L1-111 |
| added | `tests/test_audit_s9_real_logs.py` | +72 −0 | L1-72 |
| added | `tests/test_audit_s9_run_kind.py` | +188 −0 | L1-188 |
| modified | `tests/test_credit_os_store.py` | +2 −2 | L1264, L1272 |
| modified | `tests/test_credit_snapshot.py` | +2 −2 | L1920, L1923 |
| modified | `tests/test_library_index.py` | +1 −1 | L101 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/scripts/connected-proof.mjs` | +14 −9 | L218-220, L241-248, L250-251, L437 |
| modified | `web/src/pages/connected/StartRun.tsx` | +1 −1 | L610 |
| modified | `web/src/pages/connected/api.ts` | +0 −3 | removed after L461 |
| modified | `web/src/pages/connected/start/ComparisonPortfolio.test.tsx` | +2 −2 | L106, L170 |
| modified | `web/src/pages/connected/start/StandingPortfolios.test.tsx` | +13 −37 | L3-4, L127, L143, L185-187, L194, L197-198, L201, removed after L293, L297, L384 |
| modified | `web/src/pages/connected/start/StandingPortfolios.tsx` | +5 −1 | L7, L28-30, L38 |
| added | `web/src/pages/connected/start/StartRun.noFetchNote.audit.test.tsx` | +47 −0 | L1-47 |
| added | `web/src/pages/connected/start/comparisonPortfolio.audit.test.tsx` | +43 −0 | L1-43 |
| modified | `web/src/pages/connected/start/plain.ts` | +7 −5 | L105-106, L109-112, L125 |
| modified | `web/src/pages/connected/start/requests.comparison.test.tsx` | +1 −1 | L168 |
| added | `web/src/pages/connected/start/standingPortfolios.audit.test.tsx` | +175 −0 | L1-175 |
| deleted | `web/src/pages/connected/start/standingPortfolios.ensure.test.tsx` | +0 −146 | — |
| modified | `web/src/pages/connected/start/standingPortfoliosModel.ts` | +25 −45 | L1, removed after L3, L18, L31-32, L35, L45-46, L107-108, L112-114, L116, removed after L120, L125-129, L131, L133, removed after L134, L141, L144, L147, L149, L193 |
