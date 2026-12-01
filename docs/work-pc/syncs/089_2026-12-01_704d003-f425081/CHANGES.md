# Changes for the work PC

From `704d0031d131` (the version the work PC last adapted) to `f425081d7b56` (2026-12-01T06:58:45Z). 25 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `6e3d952d` 2026-12-01 docs(work-pc): change pack for 704d0031
- `f425081d` 2026-12-01 Redo R04 — TransDigm visual kit (Merge pull request #276 from EricMG13/codex/redo-r04-kit)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### web

| Status | File | +/- | Where |
|---|---|---|---|
| added | `web/src/components/chart/AssumptionHeatGrid.module.css` | +35 −0 | L1-35 |
| added | `web/src/components/chart/AssumptionHeatGrid.tsx` | +57 −0 | L1-57 |
| added | `web/src/components/chart/ChartYearTabs.tsx` | +36 −0 | L1-36 |
| added | `web/src/components/chart/DivergingRows.module.css` | +41 −0 | L1-41 |
| added | `web/src/components/chart/DivergingRows.tsx` | +29 −0 | L1-29 |
| added | `web/src/components/chart/LeverageLadder.module.css` | +45 −0 | L1-45 |
| added | `web/src/components/chart/LeverageLadder.tsx` | +57 −0 | L1-57 |
| added | `web/src/components/chart/PartDonut.module.css` | +77 −0 | L1-77 |
| added | `web/src/components/chart/PartDonut.tsx` | +72 −0 | L1-72 |
| added | `web/src/components/chart/RevealFigure.module.css` | +16 −0 | L1-16 |
| added | `web/src/components/chart/RevealFigure.tsx` | +27 −0 | L1-27 |
| added | `web/src/components/chart/StressBars.module.css` | +73 −0 | L1-73 |
| added | `web/src/components/chart/StressBars.tsx` | +69 −0 | L1-69 |
| added | `web/src/components/chart/redoVisuals.test.tsx` | +120 −0 | L1-120 |
| added | `web/src/components/metric/CreditGaugeStrip.module.css` | +59 −0 | L1-59 |
| added | `web/src/components/metric/CreditGaugeStrip.tsx` | +46 −0 | L1-46 |
| added | `web/src/components/path/CreditFlow.module.css` | +134 −0 | L1-134 |
| added | `web/src/components/path/CreditFlow.tsx` | +79 −0 | L1-79 |
| added | `web/src/components/timeline/CapitalTimeline.module.css` | +91 −0 | L1-91 |
| added | `web/src/components/timeline/CapitalTimeline.tsx` | +70 −0 | L1-70 |
| modified | `web/src/pages/Kit.tsx` | +2 −0 | L23, L126 |
| modified | `web/src/pages/Kit7e.test.tsx` | +22 −7 | L74-87, L89-96 |
| added | `web/src/pages/KitTransDigm.module.css` | +74 −0 | L1-74 |
| added | `web/src/pages/KitTransDigm.tsx` | +344 −0 | L1-344 |
| added | `web/src/pages/kitTransDigmData.ts` | +109 −0 | L1-109 |
