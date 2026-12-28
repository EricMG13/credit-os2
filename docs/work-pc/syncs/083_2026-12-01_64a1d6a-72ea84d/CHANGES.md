# Changes for the work PC

From `64a1d6a92025` (the version the work PC last adapted) to `72ea84dc8842` (2026-12-01T04:17:53Z). 39 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `aaad1b7e` 2026-12-01 docs(work-pc): change pack for 64a1d6a9
- `72ea84dc` 2026-12-01 Show compact periods and credit figures (Merge pull request #253 from EricMG13/feat/redo-r01-display-notation)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/scripts/connected-proof.mjs` | +1 −1 | L749 |
| modified | `web/src/pages/connected/HeadlineFigures.signal.test.tsx` | +18 −16 | L54-55, L57-58, L60, L63-64, L66, L68, L96, L102, L106, L132, L135, L196-198, L201 |
| modified | `web/src/pages/connected/LibraryIndex.metricTrace.test.tsx` | +1 −1 | L196 |
| modified | `web/src/pages/connected/ReportLibrary.design.test.tsx` | +3 −3 | L178, L228-229 |
| modified | `web/src/pages/connected/libraryRows/FigureMark.test.tsx` | +7 −6 | L20-21, L23, L63, L81-82, L87 |
| modified | `web/src/pages/connected/libraryRows/FigureMark.tsx` | +32 −21 | L3, L5-6, removed after L33, L50, L52-54, L89-91, L105-114, L121, L132, L134-135, L140, L145-146, L148-149, L156-157, L162 |
| modified | `web/src/pages/connected/libraryRows/IssuerRow.s21-2-2.test.tsx` | +1 −1 | L55 |
| modified | `web/src/pages/connected/libraryRows/IssuerRow.test.tsx` | +4 −4 | L76, L92, L94, L344 |
| modified | `web/src/pages/connected/moneyUnits.ts` | +14 −18 | L1-3, removed after L4, removed after L28, removed after L31, L34, L38-46, L65 |
| modified | `web/src/pages/connected/publishedReport.test.ts` | +35 −1 | L408-442 |
| modified | `web/src/pages/connected/publishedReport.ts` | +32 −12 | L1-2, L6, L480, L482-495, L501, L504-509, L515-521 |
| modified | `web/src/pages/connected/report/Changes.colour.test.tsx` | +13 −4 | L126, L132-143 |
| modified | `web/src/pages/connected/report/Changes.round3.test.tsx` | +6 −6 | L89-91, L108-110 |
| modified | `web/src/pages/connected/report/Changes.test.tsx` | +13 −11 | L104-105, removed after L106, L108, L111-114, L116, L214-215, L340, L1394-1395 |
| modified | `web/src/pages/connected/report/Changes.tsx` | +3 −3 | L6, removed after L42, L203, L207 |
| modified | `web/src/pages/connected/report/YearChange.tsx` | +12 −18 | L3, L5, L12, L20, L23-26, L28-31 |
| modified | `web/src/pages/connected/report/changes/MaturityPair.tsx` | +44 −12 | L9-10, L28, L30-32, L74, L81, L96, L153, L158-162, L199-214, L221, L227-234, L238, L301, L329, L333 |
| modified | `web/src/pages/connected/report/changes/MeasureList.tsx` | +4 −2 | L130, L134-136 |
| modified | `web/src/pages/connected/report/changes/model.test.ts` | +3 −3 | L79-80, L115 |
| modified | `web/src/pages/connected/report/changes/model.ts` | +7 −7 | L16, L40, L180, L191, L196, L199, L204 |
| modified | `web/src/pages/connected/report/changes/pieces.test.tsx` | +8 −7 | L116, L119-120, L127, L129-130, L390-391 |
| modified | `web/src/pages/connected/report/leads/kit/changes.ts` | +22 −0 | L1-2, L86-105 |
| modified | `web/src/pages/connected/report/leads/kit/numbers.ts` | +2 −1 | L1-2 |
| modified | `web/src/pages/connected/report/leads/kit/tables.ts` | +5 −4 | L66-68, L79, L90 |
| modified | `web/src/pages/connected/reportView.test.ts` | +1 −1 | L1335 |
| added | `web/src/pages/connected/signal.notation.cases.json` | +116 −0 | L1-116 |
| added | `web/src/pages/connected/signal.notation.test.ts` | +7 −0 | L1-7 |
| modified | `web/src/pages/connected/signal.ts` | +114 −34 | L1-16, L18, L20, L22-24, L27-43, L46-53, L56-73, L95-144 |
| modified | `web/src/pages/library/parts/MetricTile.yearChange.test.tsx` | +11 −4 | L32-38, L52, L56-57, L60 |
| added | `web/src/utils/basisTag.ts` | +21 −0 | L1-21 |
| added | `web/src/utils/creditColour.cases.json` | +20 −0 | L1-20 |
| added | `web/src/utils/creditColour.test.ts` | +46 −0 | L1-46 |
| added | `web/src/utils/creditColour.ts` | +40 −0 | L1-40 |
| added | `web/src/utils/decimalText.ts` | +59 −0 | L1-59 |
| added | `web/src/utils/displayNumber.cases.json` | +30 −0 | L1-30 |
| added | `web/src/utils/displayNumber.test.ts` | +31 −0 | L1-31 |
| added | `web/src/utils/displayNumber.ts` | +55 −0 | L1-55 |
| added | `web/src/utils/moneyNotation.ts` | +17 −0 | L1-17 |
| modified | `web/src/utils/periodLabel.ts` | +1 −1 | L43 |
