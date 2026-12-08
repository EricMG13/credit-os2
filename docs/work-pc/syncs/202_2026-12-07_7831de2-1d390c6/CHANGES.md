# Changes for the work PC

From `7831de2394f2` (the version the work PC last adapted) to `1d390c6a5223` (2026-12-07T21:49:35Z). 27 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `b5755e123` 2026-12-07 docs(work-pc): change pack for 7831de239
- `1d390c6a5` 2026-12-07 feat(last-items C-a): issuer name opens the latest report (D362) (Merge pull request #576 from EricMG13/claude/last-items-c-a)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +5 −0 | L7-11 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/quality_loop/test_harness.py` | +1 −1 | L30 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/scripts/connected-proof-coverage.test.mjs` | +1 −0 | L54 |
| modified | `web/scripts/connected-proof.mjs` | +7 −2 | L2284-2287, L2289-2291 |
| added | `web/src/pages/connected/IssuerNameLink.tsx` | +38 −0 | L1-38 |
| modified | `web/src/pages/connected/libraryTable/LibraryTable.test.tsx` | +43 −0 | L270-312 |
| modified | `web/src/pages/connected/libraryTable/LibraryTable.tsx` | +1 −0 | L194 |
| modified | `web/src/pages/connected/libraryTable/columns.test.tsx` | +30 −0 | L50-79 |
| modified | `web/src/pages/connected/libraryTable/columns.tsx` | +10 −3 | L8, L20-21, L118-124 |
| modified | `web/src/pages/connected/workbench/CoverageWorkbench.invariants.test.tsx` | +1 −1 | L213 |
| modified | `web/src/pages/connected/workbench/CoverageWorkbench.shell.test.tsx` | +7 −7 | L88, L107, L136, L154, L199, L234, L319 |
| modified | `web/src/pages/connected/workbench/CoverageWorkbench.tsx` | +11 −1 | L17-18, L171-179 |
| modified | `web/src/pages/connected/workbench/CreditRiskLens.test.tsx` | +1 −1 | L133 |
| modified | `web/src/pages/connected/workbench/DownsideRecoveryRow.tsx` | +10 −2 | L3-4, L7, L96-102 |
| modified | `web/src/pages/connected/workbench/InspectorAndTrace.test.tsx` | +1 −1 | L97 |
| added | `web/src/pages/connected/workbench/IssuerDetailsButton.tsx` | +28 −0 | L1-28 |
| modified | `web/src/pages/connected/workbench/MaturityCovenantsCards.tsx` | +12 −2 | L7-8, L10, L183-191 |
| modified | `web/src/pages/connected/workbench/MonitorBentoRow46.test.tsx` | +3 −3 | L144, L149-150 |
| modified | `web/src/pages/connected/workbench/MonitorLens.core.test.tsx` | +1 −1 | L100 |
| modified | `web/src/pages/connected/workbench/MonitorMoversCard.tsx` | +7 −9 | removed after L2, L7-8, L102-106 |
| added | `web/src/pages/connected/workbench/MonitorMoversLink.test.tsx` | +45 −0 | L1-45 |
| modified | `web/src/pages/connected/workbench/QualitativeLens.test.tsx` | +5 −2 | L106-109, L151 |
| modified | `web/src/pages/connected/workbench/QualitativeLens.tsx` | +22 −11 | L5, L7, removed after L19, L116-126, L207-215 |
| added | `web/src/pages/connected/workbench/ScreenerNameLink.test.tsx` | +93 −0 | L1-93 |
| modified | `web/src/pages/connected/workbench/ScreenerPreview.tsx` | +14 −5 | L5-6, removed after L18, L257-260, L402-409 |
| modified | `web/src/pages/connected/workbench/WorkbenchRegressions.test.tsx` | +7 −3 | L38-40, L43, L49-51 |
| modified | `web/src/pages/connected/workbench/qualitativeModel.ts` | +14 −3 | L106-107, L118-120, L132-140 |
