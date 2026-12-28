# Changes for the work PC

From `70d5d2444393` (the version the work PC last adapted) to `d73da04f664d` (2026-12-05T14:36:31Z). 17 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `0208d328d` 2026-12-05 fix(report): leave instrument codes and register ids off report pages (D-WRP2-107, D-WRP2-108, D216) (Merge pull request #408 from EricMG13/ql/fix-medium-report-ids)
- `d73da04f6` 2026-12-05 docs(work-pc): change pack for 70d5d2444

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/ReportContent.tsx` | +2 −0 | L13, L313 |
| modified | `web/src/pages/connected/ReportLibrary.place.test.tsx` | +36 −0 | L283-318 |
| modified | `web/src/pages/connected/ReportLibrary.tsx` | +3 −2 | L39, L411-412 |
| added | `web/src/pages/connected/drawnNames.test.ts` | +108 −0 | L1-108 |
| added | `web/src/pages/connected/drawnNames.ts` | +143 −0 | L1-143 |
| modified | `web/src/pages/connected/publishedReport.ts` | +3 −2 | L6, L397, L404 |
| modified | `web/src/pages/connected/report/Modules.tsx` | +3 −1 | L7, L509, L527 |
| modified | `web/src/pages/connected/report/PublishedTrace.tsx` | +5 −2 | L17, L285-288 |
| added | `web/src/pages/connected/report/Securities.ql-F-WRP2-070.test.tsx` | +69 −0 | L1-69 |
| modified | `web/src/pages/connected/report/Securities.tsx` | +6 −2 | L19, L709-710, L719-721 |
| added | `web/src/pages/connected/report/drawnNames.pages.test.tsx` | +167 −0 | L1-167 |
| modified | `web/src/pages/connected/report/leads/cp3dReal.test.tsx` | +4 −1 | L68-70, L76 |
| modified | `web/src/pages/connected/report/leads/securityComparables.tsx` | +2 −1 | L9, L177 |
| modified | `web/src/pages/connected/report/leads/securityMatrix.tsx` | +2 −2 | L7, L130 |
| added | `web/src/pages/connected/report/moduleRecordsModel.ql-F-WRP2-014.test.tsx` | +52 −0 | L1-52 |
| modified | `web/src/pages/connected/report/moduleRecordsModel.round3.test.ts` | +49 −1 | L3, L65-112 |
| modified | `web/src/pages/connected/report/moduleRecordsModel.ts` | +114 −21 | L204-207, L216-218, L220, L229-291, L297-298, L456-495, L501 |
