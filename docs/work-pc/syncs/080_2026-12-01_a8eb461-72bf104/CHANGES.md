# Changes for the work PC

From `a8eb4618e970` (the version the work PC last adapted) to `72bf104e1bbe` (2026-12-01T03:59:57Z). 18 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `91e52d37` 2026-12-01 docs(work-pc): change pack for a8eb4618
- `72bf104e` 2026-12-01 R01a: Compact Calendar and print-preview periods (Merge pull request #270 from EricMG13/fix/redo-r01-calendar-notation)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/scripts/connected-proof.mjs` | +1 −1 | L791 |
| modified | `web/src/pages/connected/export/ReportExportPreview.test.tsx` | +6 −0 | L163-168 |
| modified | `web/src/pages/connected/export/ReportExportPreview.tsx` | +13 −1 | L5, L149-156, L245-248 |
| modified | `web/src/pages/connected/report/Calendar.axis.test.tsx` | +17 −15 | L64-65, L69-70, L98, L157, L189-191, L199, L221, L251-252, L262-263, L270, L276 |
| modified | `web/src/pages/connected/report/Calendar.content.test.tsx` | +10 −7 | L93-96, L98, L100, L116-117, L127, L133 |
| modified | `web/src/pages/connected/report/Calendar.dense.test.tsx` | +11 −7 | L84, L111, L115, L117-120, L143, L172-173, L175 |
| modified | `web/src/pages/connected/report/Calendar.layout.test.tsx` | +10 −7 | L119, L202-205, L241, L289, L327, L351-352 |
| modified | `web/src/pages/connected/report/Calendar.phone.test.tsx` | +1 −1 | L103 |
| modified | `web/src/pages/connected/report/Calendar.test.tsx` | +7 −8 | L68, L70-71, L76-78, L87 |
| modified | `web/src/pages/connected/report/Calendar.tsx` | +4 −4 | L20, removed after L24, L305, L313, L453 |
| modified | `web/src/pages/connected/visuals/EventAxis.tsx` | +11 −7 | L3, L6, L32, L134-136, L354, L445, L481, L489, L676 |
| modified | `web/src/pages/connected/visuals/EventLane.fixture.ts` | +27 −0 | L214-240 |
| modified | `web/src/pages/connected/visuals/EventLane.test.tsx` | +22 −6 | L4-11, L50-54, L84, L93-95, L97-99, L106, L170 |
| modified | `web/src/pages/connected/visuals/EventLane.tsx` | +11 −5 | L6, L28-30, L32, L50-52, L237, L405, L438 |
| modified | `web/src/pages/connected/visuals/LegacyVisuals.test.tsx` | +5 −5 | L397, L501-502, L505-506 |
| added | `web/src/utils/periodLabel.cases.json` | +53 −0 | L1-53 |
| added | `web/src/utils/periodLabel.test.ts` | +31 −0 | L1-31 |
| added | `web/src/utils/periodLabel.ts` | +150 −0 | L1-150 |
