# Changes for the work PC

From `701ea06cd18f` (the version the work PC last adapted) to `187af24bb225` (2026-12-04T18:19:28Z). 20 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `f0a4f75c9` 2026-12-04 docs(work-pc): change pack for 701ea06cd
- `187af24bb` 2026-12-04 fix(coverage): Coverage controls and Market file messages (audit S12) (Merge pull request #419 from EricMG13/fix/audit-s12-coverage-controls)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/Coverage.page.test.tsx` | +2 −2 | L516, L519 |
| modified | `web/src/pages/connected/Coverage.panel.test.tsx` | +2 −2 | L389, L392 |
| added | `web/src/pages/connected/MarketFileSettings.audit.test.tsx` | +57 −0 | L1-57 |
| modified | `web/src/pages/connected/MarketFileSettings.tsx` | +27 −2 | L161-164, L172-179, L182, L189, L193, L956, L959-969 |
| modified | `web/src/pages/connected/coverage/FilterChips.answerKey.test.tsx` | +16 −17 | L88, removed after L95, removed after L123, L144, removed after L149, L164, L303, L482-484, L486-491, L498-499, L513, removed after L516 |
| modified | `web/src/pages/connected/coverage/FilterChips.tsx` | +4 −1 | L15, L145-146, L242 |
| modified | `web/src/pages/connected/coverage/GridView.answerKey.test.tsx` | +8 −4 | L652, L659, L672-674, L676-678 |
| modified | `web/src/pages/connected/coverage/GridView.help.answerKey.test.tsx` | +1 −1 | L68 |
| modified | `web/src/pages/connected/coverage/GridView.tsx` | +3 −2 | L13, L332, L340 |
| modified | `web/src/pages/connected/coverage/ScatterView.tsx` | +9 −6 | L29, L325-331, L334 |
| modified | `web/src/pages/connected/coverage/columnHelp.ts` | +40 −2 | L1-2, L6-32, L37-47 |
| added | `web/src/pages/connected/coverage/filtersScatter.audit.test.tsx` | +84 −0 | L1-84 |
| modified | `web/src/pages/connected/coverage/model.ts` | +18 −2 | L209-212, L372-374, L377-379, L383-386, L390-392, L396 |
| added | `web/src/pages/connected/coverage/names.audit.test.ts` | +52 −0 | L1-52 |
| added | `web/src/pages/connected/coverage/rvNote.audit.test.tsx` | +113 −0 | L1-113 |
| modified | `web/src/pages/connected/coverageBento/RvBookPanelViews.tsx` | +2 −1 | L13, L107 |
| modified | `web/src/pages/connected/coverageBento/columnChooser.answerKey.test.ts` | +1 −1 | L65 |
| modified | `web/src/pages/connected/coverageBento/columnChooser.ts` | +1 −1 | L56 |
| modified | `web/src/pages/connected/coverageBento/rvBookPanels.ts` | +10 −0 | L121-130 |
| added | `web/src/pages/connected/coverageBento/sectorAverages.audit.test.tsx` | +70 −0 | L1-70 |
