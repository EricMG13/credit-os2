# Changes for the work PC

From `1d390c6a5223` (the version the work PC last adapted) to `6a29f0beabbf` (2026-12-07T22:13:58Z). 18 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `0df7319c7` 2026-12-07 docs(work-pc): change pack for 1d390c6a5
- `6a29f0bea` 2026-12-07 feat(last-items A-b1): launcher BICS sector selects, sponsors list, equity and Bloomberg tickers (Merge pull request #577 from EricMG13/claude/last-items-a-b1)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/ConnectedApp.options.test.tsx` | +4 −2 | L6, L56, removed after L226, L228-229 |
| modified | `web/src/pages/connected/ConnectedApp.sheet.test.tsx` | +22 −14 | L5, L155-159, L192, L194, L197-198, L368-369, L371, L374-376, L379, L382-386 |
| modified | `web/src/pages/connected/ConnectedApp.support.tsx` | +2 −2 | L9, L60 |
| modified | `web/src/pages/connected/ConnectedApp.test.tsx` | +4 −5 | L266, L272-274 |
| modified | `web/src/pages/connected/StartRun.tsx` | +51 −24 | L23, L33, L496, L507, L641, L646-649, L653-656, L735-736, L742-759, L762-765, L768, L1046, L1167-1176, L1725-1726 |
| modified | `web/src/pages/connected/api.ts` | +5 −0 | L26-27, L29, L31-32 |
| modified | `web/src/pages/connected/start/ContextStep.rvPrefill.test.tsx` | +190 −41 | L12, L17, removed after L18, L20-38, L40-44, L49-52, L54-55, L57-60, removed after L63, L65, L71-76, L81, L84, L94, L98-101, L103-135, L137, L150, L152, L158, L161-263 |
| modified | `web/src/pages/connected/start/ContextStep.test.tsx` | +16 −7 | L4, L33, L136-144, L146-147, L206-208 |
| modified | `web/src/pages/connected/start/ContextStep.tsx` | +61 −74 | L41-42, L45, L280-288, L290-306, L309-334, L341, L346, L353-356, removed after L369 |
| modified | `web/src/pages/connected/start/carry.sent.test.tsx` | +42 −3 | L13, L37, L46-47, L59-60, L87, L92, L241-274 |
| modified | `web/src/pages/connected/start/connectedTesting.ts` | +35 −0 | L88-121, L124 |
| modified | `web/src/pages/connected/start/contextSummary.test.ts` | +8 −12 | L218-221, L223-224, L231, removed after L233, L236 |
| modified | `web/src/pages/connected/start/contextSummary.ts` | +16 −8 | L28, L219, L224-230, L233, L236-239, L242-243 |
| modified | `web/src/pages/connected/start/intake.ts` | +9 −5 | L12, L20, L268-271, removed after L272, L348-350 |
| modified | `web/src/pages/connected/start/intakeHooks.ts` | +24 −18 | L2-3, L132, L136, L140-149, L152-153, removed after L154, L162-163, L168, L184, L188-190, L201 |
| modified | `web/src/pages/connected/start/plain.ts` | +10 −6 | L135-136, removed after L244, L246-247, L250, L274-277, L296 |
| modified | `web/src/pages/connected/start/reviewInputs.ts` | +18 −15 | L13-14, L16, L114, L116-120, L124-131, L133, removed after L134 |
| added | `web/src/pages/connected/start/sector.ts` | +47 −0 | L1-47 |
