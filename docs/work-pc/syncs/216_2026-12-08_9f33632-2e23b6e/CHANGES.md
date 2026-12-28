# Changes for the work PC

From `9f33632bb89c` (the version the work PC last adapted) to `2e23b6e914d7` (2026-12-08T08:25:22Z). 12 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `09059ccad` 2026-12-08 docs(work-pc): change pack for 9f33632bb
- `2e23b6e91` 2026-12-08 fix(report): parse ALSN Downside/BreakPoints/Margins schemas, CP-3C 5-year bar layout & Waterfall tspan spacing [Stack 2/5] (Merge pull request #590 from EricMG13/fix/pr2a-report-parsers)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/report/BreakPoints.test.tsx` | +106 −0 | L446-551 |
| modified | `web/src/pages/connected/report/BreakPoints.tsx` | +31 −5 | L26, L69-86, L162-167, L171-172, L174, L375, L377-378 |
| modified | `web/src/pages/connected/report/Downside.test.tsx` | +150 −0 | L693-842 |
| modified | `web/src/pages/connected/report/Downside.tsx` | +81 −24 | L42-47, L101-116, L123, L128-129, L214-216, L218-221, L226, L229, L270-280, L284-285, L287, L290-296, L316, L322-335, L340-341, L343-344, L351, L582-587 |
| modified | `web/src/pages/connected/report/leads/cp3c.test.tsx` | +24 −0 | L394-417 |
| modified | `web/src/pages/connected/report/leads/cp3c.tsx` | +11 −5 | L106-108, L125, L130, L163, L172-175, L202 |
| modified | `web/src/pages/connected/report/leads/foundation/Margins.test.tsx` | +31 −0 | L167-197 |
| modified | `web/src/pages/connected/report/leads/foundation/Margins.tsx` | +5 −3 | L21, L23, L25, L82, L85 |
| modified | `web/src/pages/connected/report/leads/kit/marks/Waterfall.tsx` | +29 −15 | L1, L614-638, L659, L679, L696 |
| modified | `web/src/pages/connected/report/leads/kit/marks/waterfallExtensions.test.tsx` | +31 −0 | L302-332 |
| modified | `web/src/pages/connected/report/overview/stressData.round1.test.ts` | +129 −0 | L110-238 |
| modified | `web/src/pages/connected/report/overview/stressData.ts` | +27 −7 | L15-21, L172-173, L176-181, L194-203, L222-223 |
