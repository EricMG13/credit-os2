# Changes for the work PC

From `1b228ef21557` (the version the work PC last adapted) to `d736c6e553a7` (2026-12-02T03:46:59Z). 25 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `443fc3c4` 2026-12-02 docs(work-pc): change pack for 1b228ef2
- `d736c6e5` 2026-12-02 Redo batch: post-merge Lows and Infos (Coverage, Trend, rail, Signal links, screens evaluator) (Merge pull request #316 from EricMG13/claude/redo-low-batch)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +18 −14 | L7-24, removed after L965, removed after L997 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/coverage.py` | +13 −6 | L158, L389-391, L521, L541-543, L689-693 |
| modified | `react_frontend/coverage_periods.py` | +1 −0 | L21 |
| modified | `react_frontend/screens.py` | +18 −6 | L493-494, L497-498, L503-504, L533-535, L539-542, L552-556 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_coverage_typed.py` | +12 −0 | L493-504 |
| modified | `tests/test_r17d_design_round.py` | +8 −0 | L178-185 |
| modified | `tests/test_screens_membership.py` | +110 −0 | L6-8, L352-458 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/connected.html` | +1 −0 | L11 |
| added | `web/src/connected-page.test.ts` | +9 −0 | L1-9 |
| modified | `web/src/pages/connected/Coverage.critique.test.tsx` | +21 −0 | L793-813 |
| modified | `web/src/pages/connected/Coverage.page.test.tsx` | +9 −0 | L452-460 |
| modified | `web/src/pages/connected/Coverage.panel.test.tsx` | +3 −2 | L209-210, L912 |
| modified | `web/src/pages/connected/Coverage.tsx` | +11 −2 | L79-88, L105 |
| modified | `web/src/pages/connected/coverage/SidePanel.tsx` | +1 −1 | L304 |
| added | `web/src/pages/connected/coverage/TrendView.test.tsx` | +90 −0 | L1-90 |
| modified | `web/src/pages/connected/coverage/TrendView.tsx` | +22 −7 | L12-16, L98, L101, L130-142, L145-146 |
| modified | `web/src/pages/connected/coverage/coverageCss.test.ts` | +44 −0 | L95-138 |
| modified | `web/src/pages/connected/coverage/model.test.ts` | +2 −2 | L267, L276 |
| modified | `web/src/pages/connected/coverage/model.ts` | +2 −1 | L5, L600 |
| modified | `web/src/pages/connected/coverage/scrollClear.test.ts` | +57 −0 | L49, L52-75, L108-139 |
| modified | `web/src/pages/connected/coverage/scrollClear.ts` | +13 −0 | L9-13, L15-16, L31-36 |
| modified | `web/src/pages/signal/live/libraryBridge.tsx` | +13 −4 | L187, L191-193, removed after L194, L196-204 |
| added | `web/src/pages/signal/live/libraryLinks.test.ts` | +50 −0 | L1-50 |
| modified | `web/src/styles/clean-sheet-coverage.css` | +49 −2 | L32, L111-114, L116-127, L160-178, L287-294, L342-346 |
| modified | `web/src/styles/clean-sheet.css` | +1 −0 | L19 |
