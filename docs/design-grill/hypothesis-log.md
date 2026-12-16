# Design-grill hypothesis log

Orders step 2's guesses for the `design-grill` skill. A design-grill session only proposes changes
to this file in its report; the coordinator commits them (see `.agents/skills/design-grill/SKILL.md`
§ What happens next). Rows describe screens by page and element only: no client or customer name,
figure, file name or record ID.

## Ranking rule

A category's score is **Confirmed**: the number of times it was the owner's actual problem, from
seeded rulings and from rounds in either mode. Rank guesses by Confirmed, highest first. Break a
tie by fewer misses (Guessed − Hit). Break a remaining tie by how badly the screen breaks a
design rule.

After a round, add 1 to Confirmed for the category of each confirmed problem. In "I guess" mode,
also add 1 to Guessed for each hypothesis asked, and 1 to Hit for a hypothesis that was
confirmed. A problem that fits no category becomes a new row.

## Ranking

Seeded with one count per ruling the owner had already made, each in its main category only, plus every scored round from sessions `2026-12-16-credit-snapshot`, `2026-12-16-coverage` and `2026-12-16-design-grill-2`.

| Category | Confirmed | Guessed | Hit | Seed rulings |
|---|---:|---:|---:|---|
| Wrong form or unit for the data | 12 | 0 | 0 | `D-1`, `D-18`, `D-28`, `D-38`, `2026-11-26-money-unit-symbols`, `2026-11-29-dates-on-x-axis`, `G-7`, `G-9`, `ICS-2` |
| Inconsistent controls (toggles, buttons, shadows) | 11 | 0 | 0 | `G-10`, `G-18`, `G-28`, `D253` |
| Cluttered, cramped or repetitive | 10 | 1 | 1 | `D-32`, `D-41`, `D-49`, `G-11`, `G-15`, `G-19` |
| Colour misused as decoration, or signal missing | 9 | 0 | 0 | `2026-11-25-blue-accent`, `2026-11-26-colour-as-signal`, `D-33 / D-42`, `G-3`, `G-12`, `G-27`, `CS-2` |
| Space wasted: big empty cards, flat nesting | 8 | 0 | 0 | `D-24`, `D-26 / D-29`, `D-47`, `G-6`, `G-13`, `G-17`, `2026-12-05-coverage-workbench` |
| Caveats and machinery on the reading page | 6 | 0 | 0 | `2026-11-25-remove-module-ids`, `D-19 / D-20`, `G-8`, `G-31` |
| Empty placeholder drawn instead of nothing | 4 | 0 | 0 | `OD-03`, `D-22`, `G-5`, `ICS-4` |
| Content collapsed or hidden that should be open | 3 | 0 | 0 | `G-4`, `G-14`, `2026-12-08-shaped-credit-narrative` |

## Rounds

One row per round, either mode, newest last.

| Session | Mode | Screen (page, element) | Hypotheses asked (ranked) | Confirmed category | Owner's problem, in design terms |
|---|---|---|---|---|---|
| `2026-12-16-credit-snapshot` | You say it | Credit Snapshot (Reader and Edit views), recommendations strip, issuer profile, narrative panels, capital structure table, relative value table, and chart headers | — | Inconsistent controls (toggles, buttons, shadows) | Reader mode keeps interactive workbench controls visible instead of matching a pure print document, while Edit mode locks most populated non-calculated fields and mixes inconsistent inline input chrome. |
| `2026-12-16-credit-snapshot` | I guess | Credit Snapshot (Snapshot tab), Recommendations strip (elements 1, 3, 4, 5) | 1. Cluttered, cramped or repetitive | Cluttered, cramped or repetitive | Uneven multi-line warning prose stacks crowd portfolio columns and stagger bottom control baselines across columns (confirmed in Diagnose, later deferred by owner during Grill). |
| `2026-12-16-coverage` | You say it | Coverage › Charts & compare › Overlaid trends card (2-period comparison and bottom trace row) | — | Wrong form or unit for the data | Form choice and containment: two-period multi-issuer comparison fell back to stacked bordered text boxes with detached bottom period trace links instead of a chronological X-axis overlay line chart with an in-card summary strip and standard trace icons (`F-1`). |
| `2026-12-16-coverage` | You say it | Coverage › Charts & compare › Overlaid trends controls panel toggle | — | Inconsistent controls (toggles, buttons, shadows) | Affordance and proportion: show/hide controls button stretched across the full rail width with a heavy border instead of a compact 32 px card-header icon button with an active-count chip when collapsed (`F-2`). |
| `2026-12-16-coverage` | You say it | Coverage › Charts & compare › Overlaid trends card (`% Change` / indexed mode, view switch, anchor line) | — | Wrong form or unit for the data | Form, notation, colour signal, and control consistency: `% Change` view lacked a dashed zero baseline, repeated zero-anchor prefixes, spaced `%` symbols, dropped better/worse directional colour, used separate buttons instead of a G-10 segmented switch, and rendered anchor metadata outside the card header (`F-3`). |
| `2026-12-16-coverage` | You say it | Coverage › Monitor › Scope summary KPI strip (4-column header row) | — | Space wasted: big empty cards, flat nesting | Density and visual hierarchy on the four-column KPI summary strip confirmed as an issue and deferred for a later design session (Deferred). |
| `2026-12-16-coverage` | You say it | Start run › Documents › Action row (`Inspect documents` button) and shared `Button` disabled state | — | Inconsistent controls (toggles, buttons, shadows) | Affordance and state consistency: disabled buttons washed out via half-opacity instead of design-system disabled tokens, and `Inspect documents` lacked a leading icon and subtle blue-tinted ready state once files were uploaded (`F-4`). |
| `2026-12-16-coverage` | You say it | Start run › Purpose › Pathway selection cards and app-wide pricing / cap surfaces | — | Caveats and machinery on the reading page | Machinery on analyst pages and unclear encoding: monetary caps, spending-cap bars, and unlabelled depth dot meters cluttered pathway cards and UI screens across roles; replaced with no UI pricing anywhere and explicit clock + duration and plain labelled module count / scope (`F-5`). |
| `2026-12-16-design-grill-2` | You say it | Library › Issuer table › Metric cells (leverage and coverage columns) | — | Cluttered, cramped or repetitive | Density and repetition: every metric cell repeated `"YoY"` inside its delta pill and rendered a per-cell source/trace icon button; keep figure and directional delta pill, drop repeated `"YoY"` (stated once in header/subtitle) and omit per-cell trace icons in Library (`F-1`). |
| `2026-12-16-design-grill-2` | You say it | Library › Issuer table › Horizontal panning controls (`← Left` / `More columns →`) | — | Inconsistent controls (toggles, buttons, shadows) | Control pattern and viewport fit: manual horizontal scroll buttons replaced by a G-10 `<Segmented>` two-view toggle (`Credit metrics` \| `Status & schedule`) fitting `1024`/`1280`/`1440` px with zero horizontal scroll (`F-2`). |
| `2026-12-16-design-grill-2` | You say it | Library › Issuer table › Status column (`Delivered` pill) and table tooltips | — | Cluttered, cramped or repetitive | Repetition and clipping: redundant `Delivered` pills cluttered normal completed rows (surface pills only for abnormal states), and tooltips inside overflow scroll containers clipped against table edges instead of portalling with collision-aware positioning and `shadow-2` (`F-3`). |
| `2026-12-16-design-grill-2` | You say it | Coverage › Screener › Toolbar `Columns` button | — | Inconsistent controls (toggles, buttons, shadows) | Control weight and hierarchy: heavy dark-bordered `Columns (N)` button overpowered peer toolbar actions; replaced with a quiet 32 px icon + label + count pill + chevron trigger (`F-4`). |
| `2026-12-16-design-grill-2` | You say it | Shared active rounded pills, chips, tabs, and rail items | — | Inconsistent controls (toggles, buttons, shadows) | Border collision: active rounded items combined heavy/double dark borders or straight vertical edge bars with rounded corners; standardised on one clean `surface-selected` tint, single theme-aware edge (`border-success-edge` / `border-action-subtle-hover`), and `:focus-visible`-only ring (`F-5`). |
| `2026-12-16-design-grill-2` | You say it | Coverage › Charts & compare › `Issuers` multi-select dropdown | — | Inconsistent controls (toggles, buttons, shadows) | Proportion and usability: full-width stretched dropdown with raw caret and no search replaced by a compact bounded `280–340 px` floating popover (`surface-card`, `border-subtle`, `shadow-2`) with `ChevronDown`, inline search, `Select all` / `Clear`, and removable selected chips (`F-6`). |
| `2026-12-16-design-grill-2` | You say it | Library › Issuer table › Sticky metric column overlap, `Secured lev` delta colour, and sector group bars | — | Colour misused as decoration, or signal missing | Missing colour signal and layout separation: `Secured lev` lacked lower-is-better colour in the direction table, sticky scrolling clipped `Total lev`, and sector group headers lacked tinted `surface-subtle` bars with sticky labels (`F-7`). |
| `2026-12-16-design-grill-2` | You say it | Coverage › Tables › Credit-temperature dots (`G-3`) | — | Colour misused as decoration, or signal missing | Visual noise in tabular figures: warm/hot temperature dots cluttered Coverage table cells; removed from Coverage tables in favour of plain tabular figures while keeping opt-in `Pastel Shading` inside Screener's `Display` menu (`F-8`). |
| `2026-12-16-design-grill-2` | You say it | Coverage › Screener › Double pill toolbar and clipped `Export` button | — | Cluttered, cramped or repetitive | Toolbar hierarchy and overflow: two competing rows of boxed pills cramped controls and clipped `Export`; split into clean `O-25` underline preset tabs (Row 1) and a single-line Row 2 toolbar (`<Segmented>` mode left; quiet `Columns`, `Display ▾` popover, and unclipped icon-led `Export` right) (`F-9`). |
| `2026-12-16-design-grill-2` | You say it | Coverage › Monitor › `Fundamental credit` card, `"computed"` labels app-wide, and `Expand` behaviour | — | Caveats and machinery on the reading page; Wrong form or unit for the data | Machinery on reading surfaces and inverted encoding: removed visible `"computed"` badges/text app-wide (keeping derivation provenance in Trace drawer / Evidence, `F-10`); replaced inverted blue fill bars on `Fundamental credit` with a single-row 1–5 band-coloured marker-dot strip + sector-header count + quiet ghost `Collapse`, and established the app-wide rule that expanding any card must reveal additional information (`F-11`). |
