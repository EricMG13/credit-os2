# Changes for the work PC

From `78d90fb736e5` (the version the work PC last adapted) to `f8aecf78c3a9` (2026-12-01T04:56:16Z). 12 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `c98c2add` 2026-12-01 docs(work-pc): change pack for 78d90fb7
- `f8aecf78` 2026-12-01 R02a: Source pane and trace control states (Merge pull request #271 from EricMG13/fix/redo-r02-trace-controls)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/components/base/tooltip/tooltip.tsx` | +2 −2 | L2, L137 |
| added | `web/src/components/gap/LimitationsCount.tsx` | +21 −0 | L1-21 |
| modified | `web/src/pages/library/RunFrame.test.tsx` | +3 −3 | L292, L294, L308 |
| modified | `web/src/pages/library/parts/TraceCitations.ts` | +13 −4 | L13-15, L17-19, L21-27 |
| modified | `web/src/pages/library/parts/TraceControl.missing.test.tsx` | +2 −1 | L6, L63 |
| added | `web/src/pages/library/parts/TraceControl.states.test.tsx` | +139 −0 | L1-139 |
| modified | `web/src/pages/library/parts/TraceControl.tsx` | +93 −7 | L1-2, L6-7, L32-34, L45-46, L60-113, L115, L117-124, L128-132, L137-151, L174 |
| modified | `web/src/pages/library/parts/TraceDrawer.tsx` | +70 −27 | L1, L6, removed after L9, L12-14, L20, L30, L47-48, L63, L70, L74-75, L77-90, L92-98, L102-137 |
| modified | `web/src/pages/library/parts/TraceParts.test.tsx` | +29 −6 | L7, L32-39, L42-46, L50-51, L131-143 |
| modified | `web/src/pages/library/parts/TraceParts.tsx` | +220 −43 | L22-34, L36-39, L41-55, L59-69, L74-75, L82-144, L146-166, L168-180, L182-232, L234-236, L349-357, L359, L361-366, L368-375 |
| modified | `web/src/pages/library/parts/TraceReadable.test.tsx` | +2 −1 | L8, L33 |
| modified | `web/src/styles/theme.css` | +5 −0 | L62-66 |
