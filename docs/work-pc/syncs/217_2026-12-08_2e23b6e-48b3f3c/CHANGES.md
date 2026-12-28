# Changes for the work PC

From `2e23b6e914d7` (the version the work PC last adapted) to `48b3f3ca4de4` (2026-12-08T08:26:04Z). 9 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `027b812c2` 2026-12-08 docs(work-pc): change pack for 2e23b6e91
- `48b3f3ca4` 2026-12-08 fix(coverage): LTM T4.9 date-binding, Qualitative 5-passage cap & plain text, covenant labels & singular issuer count [Stack 3/5] (Merge pull request #591 from EricMG13/fix/pr2b-coverage-workbench)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/coverage_engine/statements.py` | +50 −3 | L54-55, L68-69, L92-98, L411-444, L501-505 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_coverage_statements.py` | +133 −0 | L208-340 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/workbench/CreditRiskLens.test.tsx` | +31 −0 | L183-213 |
| modified | `web/src/pages/connected/workbench/MaturityCovenantsCards.tsx` | +26 −1 | L250-270, L274-278 |
| modified | `web/src/pages/connected/workbench/QualitativeLens.test.tsx` | +71 −0 | L250-320 |
| modified | `web/src/pages/connected/workbench/QualitativeLens.tsx` | +103 −68 | L6, L16-17, L54, L113-143, L145-212 |
| added | `web/src/pages/connected/workbench/ScreenerControls.test.tsx` | +30 −0 | L1-30 |
| modified | `web/src/pages/connected/workbench/ScreenerControls.tsx` | +2 −1 | L28-29 |
| modified | `web/src/pages/connected/workbench/qualitativeModel.ts` | +5 −2 | L2, L77, L101-103 |
