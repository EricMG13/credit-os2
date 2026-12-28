# Changes for the work PC

From `f8aecf78c3a9` (the version the work PC last adapted) to `a8f272d562cc` (2026-12-01T04:57:13Z). 26 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `acc9a6a1` 2026-12-01 docs(work-pc): change pack for f8aecf78
- `a8f272d5` 2026-12-01 Add source pane states and missing-value controls (Merge pull request #255 from EricMG13/feat/redo-r02-source-pane)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/scripts/connected-proof.mjs` | +2 −4 | L1237-1238 |
| added | `web/src/components/gap/CollapsedRows.test.tsx` | +39 −0 | L1-39 |
| added | `web/src/components/gap/CollapsedRows.tsx` | +34 −0 | L1-34 |
| modified | `web/src/components/gap/GapPanel.tsx` | +16 −5 | L2, L4-17, L21 |
| added | `web/src/components/gap/MissingValue.tsx` | +37 −0 | L1-37 |
| modified | `web/src/components/gap/gap.test.tsx` | +10 −12 | L3, L40-48 |
| modified | `web/src/pages/connected/report/CompanyProfile.test.tsx` | +6 −1 | L50-55 |
| modified | `web/src/pages/connected/report/PublishedTrace.citations.test.tsx` | +66 −3 | L219-221, L225-229, L233-290 |
| added | `web/src/pages/connected/report/PublishedTrace.foundation.test.tsx` | +84 −0 | L1-84 |
| added | `web/src/pages/connected/report/PublishedTrace.roles.test.tsx` | +186 −0 | L1-186 |
| modified | `web/src/pages/connected/report/PublishedTrace.tsx` | +147 −85 | L12-13, removed after L14, L17, L26, L33, L62, L86-107, L111-115, L118-147, removed after L184, removed after L187, L189, L192-193, L195-209, L211-212, L214-231, L234, L238-246, L248, L253-267, L273-279, L293-305 |
| modified | `web/src/pages/connected/report/TraceSplit.tsx` | +48 −45 | removed after L2, L5, L17-20, L37-38, L57, L59, L62, L81, L83-86, L95-96, L98-128 |
| modified | `web/src/pages/connected/report/leads/earningsDelta.test.tsx` | +5 −2 | L1292-1296 |
| modified | `web/src/pages/connected/report/leads/earningsQuality.test.tsx` | +7 −1 | removed after L625, L629-635 |
| modified | `web/src/pages/connected/report/leads/kit/LeadFrame.test.tsx` | +28 −0 | L8, L39-65 |
| modified | `web/src/pages/connected/report/leads/kit/LeadFrame.tsx` | +78 −13 | L4-5, L14-15, L21-22, L24, L66, L74, L76-83, L91-98, L283-284, L302-303, L308-309, L311-319, L323-329, L356-381, L391-393, L404, L407 |
| modified | `web/src/pages/connected/report/leads/kit/UnreadFigures.test.tsx` | +14 −6 | L83, L110-111, L115-118, L128-134 |
| modified | `web/src/pages/connected/report/leads/kit/UnreadFigures.tsx` | +56 −43 | L2, L8, L12-13, L77, L79, L90-92, L95-96, L114, L119-124, L134-135, L146-179, L186-187 |
| modified | `web/src/pages/connected/report/leads/kit/marks/GapSlot.tsx` | +50 −21 | L1-2, removed after L7, removed after L8, L11-27, L29-30, L33, L36, removed after L48, removed after L49, L53-70, L79, L128, L131-137 |
| modified | `web/src/pages/connected/report/overview/rowsDesign.test.tsx` | +1 −1 | L203 |
| modified | `web/src/pages/connected/report/traceCitations.ts` | +162 −7 | L1-7, L10-152, L159-168, L170-171 |
| modified | `web/src/pages/library/RunFrame.test.tsx` | +1 −0 | L292 |
| modified | `web/src/pages/library/parts/MetricTile.traced.test.tsx` | +14 −8 | L1, L6, L18-22, L27, L29-33, L40 |
| modified | `web/src/pages/library/parts/MetricTile.tsx` | +76 −16 | L5-6, L8-18, L21-22, L25-53, L60-68, L70-75, L77, L80-95, removed after L96 |
| modified | `web/src/pages/library/parts/TraceCitations.ts` | +1 −1 | L14 |
| modified | `web/src/pages/library/parts/TraceParts.tsx` | +12 −7 | L24, L26, L86, L104-105, L108-113, L385 |
