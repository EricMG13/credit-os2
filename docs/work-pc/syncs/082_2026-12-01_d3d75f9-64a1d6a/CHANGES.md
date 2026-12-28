# Changes for the work PC

From `d3d75f9f9f92` (the version the work PC last adapted) to `64a1d6a92025` (2026-12-01T04:12:51Z). 30 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `68443530` 2026-12-01 docs(work-pc): change pack for d3d75f9f
- `64a1d6a9` 2026-12-01 Redesign the workspace shell and report header (Merge pull request #254 from EricMG13/feat/redo-r03-shell)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/scripts/connected-proof.mjs` | +3 −4 | L1443-1444, L1875 |
| modified | `web/src/clean-sheet/CleanShell.test.tsx` | +67 −13 | L1, L10, L16, L41-43, removed after L45, L47, L49, L51-52, L62-109, L121, L142, L151, L175, L308, L311, L397, L434, L483 |
| modified | `web/src/clean-sheet/CleanShell.tsx` | +58 −109 | L11-12, L17, L19, L21, L23-24, L28, L30, L33, L43, removed after L59, L74, L79-80, L83, L86, removed after L122, L124, L135-152, L154-155, L162, L166, L169-170, L172, removed after L175, L177, L181-195 |
| modified | `web/src/pages/connected/ConnectedApp.auth.test.tsx` | +7 −2 | L1, L43-47, L55 |
| modified | `web/src/pages/connected/ConnectedApp.loading.test.tsx` | +1 −1 | L20 |
| modified | `web/src/pages/connected/ConnectedApp.signal.test.tsx` | +64 −7 | L3, removed after L43, L45, L47, L90-93, L96, L99, L106-139, L154-174 |
| modified | `web/src/pages/connected/ConnectedApp.test.tsx` | +8 −10 | L1831-1832, L5034-5037, L5039-5040 |
| modified | `web/src/pages/connected/ConnectedApp.tsx` | +54 −26 | L18, L95, L97, L100-103, L184, L190-191, L274-296, L317-318, L324-338, removed after L351, L368, L372, L377, L402 |
| modified | `web/src/pages/connected/LibraryIndex.colour.test.tsx` | +1 −1 | L187 |
| modified | `web/src/pages/connected/ReportLibrary.overview.test.tsx` | +38 −4 | L217-220, L240-273 |
| modified | `web/src/pages/connected/ReportLibrary.place.test.tsx` | +3 −6 | L126, L131-132, removed after L134 |
| modified | `web/src/pages/connected/ReportLibrary.tsx` | +31 −84 | removed after L14, L43, L60, L70, L242, L355, L374-375, L536, L538-545, L655, L664, L669-670, L673-674, L681, L683-685, L687, L697, L700, removed after L985, L989, L1020 |
| modified | `web/src/pages/connected/ReportLibrary.wayfinding.test.tsx` | +13 −3 | L11-12, L140-149, L302 |
| modified | `web/src/pages/connected/coverage/RvBookAndPortfolio.test.tsx` | +13 −7 | L404-405, L555-560, L580-583, L622 |
| modified | `web/src/pages/connected/layout.tsx` | +1 −1 | L5 |
| modified | `web/src/pages/connected/libraryStates.test.tsx` | +3 −1 | L130-132 |
| modified | `web/src/pages/connected/profile-refresh.test.tsx` | +5 −5 | L42, L50, L53, L73, L81 |
| modified | `web/src/pages/connected/report.auditFollowups.test.tsx` | +21 −8 | L1, L168-170, L200-202, L240-249, L251-254 |
| modified | `web/src/pages/connected/report/History.tsx` | +134 −27 | L1-12, removed after L16, L25, L27, L234-348, L359, L361, L378, L385-386 |
| modified | `web/src/pages/connected/start/CustomRun.test.tsx` | +5 −3 | L158-162 |
| modified | `web/src/pages/connected/start/StartRun.auth.test.tsx` | +12 −8 | L115, removed after L135, L141, L146-147, L149, L174, L186, removed after L206, L212, L217-218, L220, L245 |
| modified | `web/src/pages/signal/live/libraryBridge.test.tsx` | +1 −1 | L268 |
| added | `web/src/shell/NavigationRail.tsx` | +177 −0 | L1-177 |
| modified | `web/src/shell/Shell.tsx` | +1 −1 | L9 |
| modified | `web/src/styles/clean-sheet-coverage.css` | +10 −10 | L10-11, L15-17, L25, L122, L132-133, L137, removed after L148 |
| modified | `web/src/styles/clean-sheet-modules.css` | +11 −3 | L19-20, L54-55, L96-102 |
| modified | `web/src/styles/clean-sheet-ops.css` | +13 −3 | L4, L42, L70-71, L86-94 |
| modified | `web/src/styles/clean-sheet-report.css` | +104 −3 | L4-12, L20-39, L102, L124-196, L270, removed after L287 |
| modified | `web/src/styles/clean-sheet-signal.css` | +2 −1 | L59, L127 |
| modified | `web/src/styles/clean-sheet.css` | +191 −67 | L30-48, L51, L55, L60-63, L102-103, L106-114, L118-157, L160-162, L189, L199-201, L204-276, L278-294, L366-376, L399-400, L403-404, L425-427, removed after L446, removed after L453, removed after L480 |
