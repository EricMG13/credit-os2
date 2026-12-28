# Changes for the work PC

From `672528e3b1d2` (the version the work PC last adapted) to `85f7adc90990` (2026-12-07T19:52:42Z). 17 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `799803503` 2026-12-07 docs(work-pc): change pack for 672528e3b
- `39eccbfab` 2026-12-07 docs: last-items spec, plan and ruling (PR 0) (Merge pull request #573 from EricMG13/claude/last-items-pr0)
- `85f7adc90` 2026-12-07 feat(launcher): issuer identity fields and BICS/loan match service (PR A-a) (Merge pull request #574 from EricMG13/claude/last-items-a-a)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +5 −0 | L994-998 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| added | `docs/rulings/2026-12-07-last-items.md` | +244 −0 | L1-244 |
| added | `docs/superpowers/plans/2026-12-07-last-items.md` | +590 −0 | L1-590 |
| added | `docs/superpowers/specs/2026-12-07-last-items.md` | +758 −0 | L1-758 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +7 −1 | L19, L399-404 |
| modified | `react_frontend/market.py` | +2 −1 | L27, L31 |
| modified | `react_frontend/market_match.py` | +36 −2 | L17-23, L26, L36, L45, L49-67, L115-121 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| added | `src/deploy_vii/bics.py` | +24 −0 | L1-24 |
| modified | `src/deploy_vii/context.py` | +59 −3 | L24, L103-109, L124-137, L143, L147-149, L628-660 |
| modified | `src/deploy_workflow/bics_sectors.py` | +1 −17 | L16, removed after L20 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_bics_sectors.py` | +1 −1 | L9, removed after L10 |
| added | `tests/test_identity_fields_answer_key.py` | +112 −0 | L1-112 |
| modified | `tests/test_library_sectors_answer_key.py` | +2 −1 | L16-17 |
| modified | `tests/test_market_match_http.py` | +129 −0 | L5-6, L101-227 |
| modified | `tests/test_react_frontend.py` | +37 −0 | L160-194, L212, L712 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/api.test.ts` | +15 −0 | L40-54 |
| modified | `web/src/pages/connected/api.ts` | +6 −0 | L468-470, L476, L483, L503 |
