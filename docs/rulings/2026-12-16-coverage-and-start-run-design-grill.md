# Ruling: Coverage, Library, buttons, UI price removal, `"computed"` labels, and Expand detail (`2026-12-16-coverage` & `2026-12-16-design-grill-2`)

**Status:** approved by the owner 2026-12-16 (base `origin/main` `8dfcd58c4`). **Date:** 2026-12-16. **By:** owner; drafted by `mx-architect`.
**Spec:** [`docs/superpowers/specs/2026-12-16-design-grill-fixes.md`](../superpowers/specs/2026-12-16-design-grill-fixes.md) · **Plan:** [`docs/superpowers/plans/2026-12-16-design-grill-fixes.md`](../superpowers/plans/2026-12-16-design-grill-fixes.md).

This is a decision record. It lifts no paid-run pause, changes no backend spending cap or cap-enforcement rule, authorises no provider call, and authorises no merge. Every finding describes screens by page and element only; zero client/issuer names, concrete figures, run IDs, or screenshot filenames appear here. No new npm or PyPI dependency is added.

## 1. Settled findings — Session 1 (`2026-12-16-coverage/F-1` to `F-5`)

### `2026-12-16-coverage/F-1` — Multi-issuer period overlay line chart on Coverage
- **Screen:** Coverage › Charts & compare › Overlaid trends card (`1024`, `1280`, `1440` px; Light, Dim, Dark).
- **Problem:** Two-period multi-issuer comparisons fell back from a chart to stacked bordered text boxes (`PairedDeltaCard`) with plain text `Trace` buttons and detached bottom `Trace <period>` links outside the card border.
- **Chosen fix:** Render multi-issuer period comparisons (`OverlaidTrendsView.tsx` / `TrendPlot.tsx`) on a single chronological X-axis multi-series overlay line chart across two or more periods (never stacked bordered text boxes), with distinct categorical lines, point markers, true breaks for missing periods, a synced multi-issuer hover/keyboard comparison tooltip (`shadow-2`), an in-card hairline-divided issuer summary strip (colour swatch, issuer label, start-to-latest values, directional `DeltaBadge`, standard 32 px `TraceButton`), and cohort trace controls inside the card border (standard 32 px `TraceButton`) and in Data Table — zero detached bottom `Trace <period>` links and zero visible `"computed"` labels per `design-grill-2/F-10`.
- **Sources & licences:** `21st.dev/@serafimcloud/components/badge-delta` (`mit`, `DeltaBadge.tsx`), `21st.dev/@paceui/components/tanstack-charts-pinned-nested-chart-tooltip` (`no-license`, look reference only), `21st.dev/@shadcnspace/components/apple-dock` (`unknown`, look reference only, `TraceControl.tsx`), shadcnblocks chart card (`not read`, reference only).
- **Rule:** Multi-issuer period comparisons on Coverage render on a single chronological X-axis multi-series overlay line chart across two or more periods (never stacked bordered text boxes), with distinct categorical lines, point markers, true breaks for missing periods, a synced multi-issuer hover tooltip, an in-card hairline-divided issuer summary strip with a standard 32 px trace icon, and no detached bottom period trace links outside the card border.
- **Amends:** `DESIGN.md` § Choosing the form ("One measure, two periods" on Coverage Overlaid Trends).

### `2026-12-16-coverage/F-2` — Compact card-header controls show/hide toggle
- **Screen:** Coverage › Charts & compare › Overlaid trends controls rail and card header row.
- **Problem:** The controls show/hide toggle stretched full-width across the rail with a heavy border even when collapsed.
- **Chosen fix:** Replace stretched show/hide controls buttons with a compact content-sized 32 px icon button (`size-8`, `radius-sm`, `Sliders04` from `@untitledui/icons`, `aria-expanded`, zero shadow per `G-18`) in the card header row; when collapsed, hide the controls rail so the chart expands to 12 columns and show the 32 px toggle paired with a tabular active-count chip (`radius-xs`).
- **Sources & licences:** Untitled UI React + `@untitledui/icons` (`Sliders04`, installed — `MIT`).
- **Rule:** Chart and workbench panel controls show/hide toggles use a compact content-sized 32 px icon button inside the card header row (`aria-expanded`, `radius-sm`, no shadow per `G-18`, active-count chip when collapsed), never a full-width stretched bordered button.
- **Amends:** Reinforces `G-18` and `DESIGN.md` § Tokens.

### `2026-12-16-coverage/F-3` — Indexed / `% change` overlay chart, baselines, formatting, and G-10 view switch
- **Screen:** Coverage › Charts & compare › Overlaid trends card (`Indexed (100)` and `% Change`).
- **Problem:** Transform views lacked dashed reference baselines, spaced `%`, stripped better/worse colour, repeated zero-anchor prefixes, used unstyled separate buttons instead of G-10 `Segmented`, and placed anchor metadata as loose body text.
- **Chosen fix:** Render indexed and `% change` multi-period comparisons on `TrendPlot.tsx` anchored at a horizontal dashed baseline (`0%` for `% change`, `100` for `Indexed (100)`) included in the Y-axis domain; drop repeated zero-anchor prefixes in `% change` summary rows; enforce uniform 1-dp no-space `%` formatting (`docs/superpowers/specs/2026-11-30-redo-redesign.md` §1.2 via `displayNumber`, inline en-dash `–` vs table parentheses); preserve better/worse directional colour on directional measures by evaluating underlying raw endpoints (`C-D5-2`); use G-10 `<Segmented>` (`Figure | Table`, `32 px`, `8 px` radius, `surface-subtle` track, `surface-card` active segment) in the card header; and show compact anchor notation in the card header subtitle (`redo-redesign.md` §1.1, preserving `E` forecast suffixes and non-Q4 FYE disambiguators).
- **Sources & licences:** `21st.dev/@balick/components/segmented-control` (`MIT`, `Segmented.tsx`), `21st.dev/@serafimcloud/components/badge-delta` (`mit`, `DeltaBadge.tsx`).
- **Rule:** Indexed / `% change` multi-period comparisons use the chronological X-axis overlay line chart anchored at a dashed baseline (`0%` for `% change`, `100` for `Indexed (100)`), drop repeated zero-anchor prefixes from the summary strip, use uniform no-space `%` formatting (`docs/superpowers/specs/2026-11-30-redo-redesign.md` §1.2), preserve better/worse colour on directional measures (`DESIGN.md` direction table), place a G-10 segmented `Figure | Table` switch in the card header, and put compact anchor notation in the card header subtitle.
- **Amends:** Reinforces `G-7`, `G-10`, `DESIGN.md` § Colour as signal / § Figures.

### `2026-12-16-coverage/F-4` — Tokenised disabled buttons and ready state on `Inspect documents`
- **Screen:** Shared `Button` & `ButtonUtility`; Start run › Documents (`Inspect documents`).
- **Problem:** Disabled buttons relied on `disabled:opacity-50` across themes; `Inspect documents` lacked an icon and clear disabled-to-ready transition.
- **Chosen fix:** Replace `disabled:opacity-50` in `button.tsx` and `button-utility.tsx` with `DESIGN.md` disabled tokens (`surface-subtle` fill, `before:` `border-subtle` 1 px edge for zero 2 px layout shift, `text-disabled` ink; link variants use `text-disabled` without box fill). Add a subtle-brand ready variant (`action-subtle` fill, theme-aware `border-success-edge` 1 px edge — `#bfdbfe` Light, `#1e3a8a` Dark, `#4f628a` Dim — `pastel-blue-ink` text/icon, `action-subtle-hover` hover, zero shadow per `G-18`). On `DocumentsStep.tsx`, add leading `FileSearch02` icon and `color="action-subtle"` on `Inspect documents`.
- **Sources & licences:** Untitled UI React (`button.tsx`, `button-utility.tsx`) + `@untitledui/icons` (`FileSearch02`, installed — `MIT`).
- **Rule:** Disabled buttons in `Button` and `ButtonUtility` use `DESIGN.md` disabled tokens (`surface-subtle` fill, `before:` `border-subtle` 1 px edge with zero shift, `text-disabled` ink) instead of `disabled:opacity-50`; on Start run › Documents, `Inspect documents` uses a leading inspect icon and transitions to an `action-subtle` ready state (theme-aware `border-success-edge` 1 px edge, `pastel-blue-ink` ink, zero shadow per `G-18`) once documents are uploaded.
- **Amends:** Reinforces `G-18` and `DESIGN.md` § Tokens.

### `2026-12-16-coverage/F-5` — No prices, monetary caps, or cap bars anywhere in UI; duration & scope on pathway cards
- **Screen:** Application-wide UI across all roles (Start run, Readiness rail, Custom picker, Review & Submit, Run progress, Resume, Evidence › Record, Admin console, Signal › Settings › AI, Help, Account settings, static `/run/*`).
- **Problem:** Monetary run caps, cost estimates, settled spend, orange spending-cap bars, Signal monthly spend bars, and unlabelled depth dot meters surfaced internal pricing machinery on analyst and admin UI screens.
- **Chosen fix:** (1) Remove all prices, monetary spending-cap figures, cost estimates, settled-spend columns, and spending-cap bars from the UI for every role (including Admin and sign-in-off / local-user sessions); issuer financial data in reports/Coverage/Model is unaffected. (2) Keep backend cap calculation, `_bind_cap`, per-call holds, Signal CLI (`signal ai cap`/`status`), budget enforcement, and on-disk audit records unchanged; `accounts.cost_visibility.may_see_costs` returns `False` unconditionally, Signal `ai_view.settings_ai` returns `spend: None` unconditionally while re-homing non-monetary diagnostics (`DAY_FULL`, `status.invalid`) onto `statusNote`, and the UI never sends `X-Shown-Cap`. (3) Pathway cards (`Purpose.tsx` / `PurposeStep.tsx`) drop cap bars, cap text, `"USD 0.00"`, and depth dot meters, displaying leading `Clock` icon + explicit duration (`~25 min`, `"Time varies"`, or `"Not yet timed"`) + plain labelled module count / scope in `text-small-strong tabular-nums`. (4) Signal Settings renames `"AI and cost"` → `"AI"`, removes the spend bar and dollar figures, displays `statusNote`, and keeps status alerts + disabled switches.
- **Sources & licences:** Untitled UI React + `@untitledui/icons` (`Clock`, installed — `MIT`).
- **Rule:** No prices, monetary spending-cap figures, or spending-cap progress bars appear anywhere in the application UI for any role (including Admin and sign-in-off sessions); backend cap enforcement and audit records remain unchanged; pathway cards show a leading clock icon with explicit duration and plain labelled module count / scope in `text-small-strong tabular-nums`.
- **Amends:** Supersedes the 2026-12-07 `"Admins see every figure"` clause of `docs/rulings/2026-11-11-run-start-submit.md`, `AGENTS.md`, `docs/superpowers/specs/2026-12-07-last-items.md` §6 (`C1`–`C8`, `D425`), and the UI spend-bar clause of `docs/rulings/2026-11-25-signal-ai-pass.md`.

## 2. Settled findings — Session 2 (`2026-12-16-design-grill-2/F-1` to `F-11`)

### `2026-12-16-design-grill-2/F-1` — Library table metric cells (drop repeated `"YoY"` & per-cell trace icons)
- **Screen:** Library › Issuer table › Numeric metric columns (`Total lev`, `Secured lev`, `Net lev`, `Int cover`).
- **Problem:** Every cell repeated `"YoY"` in its delta pill and rendered a per-cell source/trace icon, adding repetitive noise and horizontal width.
- **Chosen fix:** Keep the right-aligned tabular figure and green/red-orange `DeltaBadge` pill (`↑ +…x`, `↓ –…x`), drop only the repeated `"YoY"` word from cell pills (state period basis once in table header/subtitle; keep full phrasing in `aria-label`), and omit per-cell source/trace icons in the Library index table (keep gap indicators only for missing values with a stated gap reason; report pages and Coverage retain per-figure trace icons).
- **Sources & licences:** `21st.dev/@serafimcloud/components/badge-delta` (`mit`, `DeltaBadge.tsx`).
- **Rule:** Library index table metric cells keep the right-aligned tabular figure and directional `DeltaBadge` pill without repeating `"YoY"` in every cell and omit per-cell source/trace icons (Library index exception; reports and Coverage keep trace icons).
- **Amends:** Adds narrow Library-index exception to `AGENTS.md`, `DESIGN.md` § Information architecture / § Tokens, and `redo-redesign.md` §1.2–1.3.

### `2026-12-16-design-grill-2/F-2` — Library table G-10 two-view switcher (`Credit metrics` | `Status & schedule`)
- **Screen:** Library › Issuer table toolbar and columns (`1024`, `1280`, `1440` px).
- **Problem:** Eleven wide columns overflowed desktop viewports and forced manual `← Left` / `More columns →` panning.
- **Chosen fix:** Remove `← Left` and `More columns →` buttons and replace with G-10 `<Segmented>` (`Credit metrics` | `Status & schedule`) in the Library toolbar (`Credit metrics`: `Issuer`, `Total lev`, `Secured lev`, `Net lev`, `Int cover`, `Rating`; `Status & schedule`: `Issuer`, `Latest run`, `Completeness`, `Rating`, `Next event`; expanded rows include `"View in Coverage"`), fitting `1024`, `1280`, and `1440` px with zero horizontal scroll.
- **Sources & licences:** `21st.dev/@balick/components/segmented-control` (`MIT`, `Segmented.tsx`).
- **Rule:** The Library table replaces horizontal panning buttons with a G-10 `<Segmented>` two-view toggle (`Credit metrics` | `Status & schedule`) fitting `1024`, `1280`, and `1440` px with zero horizontal scroll.
- **Amends:** Refines `G-19`.

### `2026-12-16-design-grill-2/F-3` — Remove redundant `Delivered` pill on normal rows & portal all table tooltips
- **Screen:** Library › Issuer table status column and table tooltips (`CompletenessChips`, `StageBadgeLegend`, `NoteMark`).
- **Problem:** Blue `• Delivered` pills repeated on normal rows and tooltips inside overflow containers clipped at table edges.
- **Chosen fix:** Omit the `• Delivered` pill (and tooltip) on normal delivered rows (surface status pills only for abnormal/non-delivered states: `Partial`, `Unverified`, `Test preview`, `No report published`, `Blocked`, `Failed`); portal all table tooltips (`tooltip.tsx`, `NoteMark.tsx`) to `document.body` with collision-aware viewport positioning and `shadow-2`.
- **Sources & licences:** Untitled UI React / React Aria + `react-dom` `createPortal` (installed — `MIT` / `Apache-2.0`).
- **Rule:** Library rows omit `Delivered` pills on normal delivered rows (pills only for abnormal/non-delivered states), and all table tooltips portal out of overflow containers with collision-aware positioning and `shadow-2`.
- **Amends:** Refines `G-17` / `G-19`; reinforces `DESIGN.md` § Tokens (`shadow-2`).

### `2026-12-16-design-grill-2/F-4` — Quiet Coverage Screener `Columns` toolbar trigger
- **Screen:** Coverage › Screener › Toolbar `Columns` button (`ScreenerControls.tsx`).
- **Problem:** Heavy dark-bordered `Columns (N)` button with raw parentheses overpowered toolbar peers.
- **Chosen fix:** Replace with a quiet 32 px hairline/ghost trigger (`Columns03` icon + `"Columns"` + compact `surface-subtle` numeric count pill + `ChevronDown`, `:focus-visible`-only ring, zero shadow, no raw parentheses).
- **Sources & licences:** Untitled UI React + `@untitledui/icons` (`Columns03`, `ChevronDown`, installed — `MIT`).
- **Rule:** Toolbar column choosers use a quiet 32 px trigger with leading columns icon, plain label, compact numeric count pill, and chevron (subtle hairline/ghost chrome, no heavy dark outline or raw parentheses).
- **Amends:** Reinforces `G-18`.

### `2026-12-16-design-grill-2/F-5` — Clean rounded pill / active indicator edges (no border collision)
- **Screen:** Rounded active pills, toggle chips, tabs, and rail items (`ScreenerControls.tsx`, `ToggleChips.tsx`, `DownsideRecoveryRow.tsx`, `ModuleViewsRow.tsx`, `clean-sheet.css`).
- **Problem:** Heavy/double dark borders (`border-border-strong` / nested `border-border-control`) and straight vertical side bars (`border-s-2`) collided visually with rounded corners.
- **Chosen fix:** Active rounded items use one clean `surface-selected` fill tint + single theme-aware 1 px edge (`border-success-edge` / `border-action-subtle-hover`) + `:focus-visible`-only focus ring, with zero colliding vertical bars over rounded corners.
- **Sources & licences:** Existing repo kit components (no new dependency).
- **Rule:** Active rounded pills, chips, tabs, and rail items use one clean `surface-selected` tint with a single theme-aware 1 px edge (`border-success-edge` / `border-action-subtle-hover`) and `:focus-visible`-only ring — never a colliding vertical bar or double/heavy dark border over rounded corners.
- **Amends:** Reinforces `G-10`, `G-18`.

### `2026-12-16-design-grill-2/F-6` — Compact bounded Coverage `Issuers` multi-select popover
- **Screen:** Coverage › Charts & compare › Overlaid trends › `Issuers` multi-select (`OverlaidTrendsView.tsx`).
- **Problem:** Stretched full-width dropdown with raw ASCII caret lacked search, bulk actions, and removable selected chips.
- **Chosen fix:** Compact trigger with crisp `ChevronDown` (`:focus-visible`-only ring) and removable selected issuer chips (`RemovableChip` / `XClose`), opening a bounded `280–340 px` floating popover (`surface-card`, `border-subtle`, `shadow-2`) with inline search box and `Select all` / `Clear` actions.
- **Sources & licences:** `21st.dev/@jolbol1/components/select` (`mit`, look reference), existing `Chip.tsx` + `@untitledui/icons` (`MIT`).
- **Rule:** Multi-issuer pickers on Coverage open a compact bounded `280–340 px` floating popover (`surface-card`, `border-subtle`, `shadow-2`) with `ChevronDown` (`:focus-visible`-only ring), inline search, `Select all` / `Clear`, and removable selected chips.
- **Amends:** Reinforces `G-31`.

### `2026-12-16-design-grill-2/F-7` — Library clipping fix, `Secured lev` colour signal, and sector group bars
- **Screen:** Library › Issuer table (`Total lev`, `Secured lev`, sector group headers).
- **Problem:** Horizontal scrolling hid `Total lev` behind sticky `Issuer`; `Secured lev` was missing from the lower-is-better colour table; sector headers appeared as blank white gaps.
- **Chosen fix:** Eliminate overlap via `DG2-F1`+`DG2-F2` zero horizontal scroll; add `Secured debt / EBITDA` (`secured_leverage`, zero-or-positive endpoint rule per `C-D5-2`) as `lower` is better in `DESIGN.md`, `directionRule.ts`, and `signal.ts`; style sector group headers as full-width tinted `surface-subtle` bars with hairline dividers and sticky left labels.
- **Sources & licences:** Existing repo table and direction-rule modules (no new dependency).
- **Rule:** `Secured debt / EBITDA` (`Secured lev`) follows the lower-is-better colour table (zero-or-positive multiples only); Library sector group headers render as tinted `surface-subtle` full-width bars with sticky left labels, and metric cells never clip behind sticky `Issuer`.
- **Amends:** `DESIGN.md` § Colour as signal and `redo-redesign.md` §1.9.2 (`DIRECTION_RULES`, 16th row).

### `2026-12-16-design-grill-2/F-8` — Remove credit-temperature dots from Coverage tables
- **Screen:** Coverage › Screener (`ScreenerPreview.tsx`) and Monitor summary table (`MonitorLens.tsx`).
- **Problem:** Warm/hot `G-3` temperature dots cluttered dense tabular numbers.
- **Chosen fix:** Remove `TemperatureDot` from Coverage tables (plain tabular figures only; keep opt-in off-by-default `Pastel Shading` inside Screener's `Display` menu; non-table `RiskScoreGauges.tsx` unaffected).
- **Sources & licences:** Existing Coverage table modules (no new dependency).
- **Rule:** Coverage tables draw plain tabular figures without `G-3` credit-temperature dots, keeping opt-in off-by-default `Pastel Shading` inside Screener's `Display` menu.
- **Amends:** `DESIGN.md` § Redo review (`G-3`) and § Coverage Workbench Redesign.

### `2026-12-16-design-grill-2/F-9` — Coverage Screener hierarchy & unclipped `Export`
- **Screen:** Coverage › Screener › Header and toolbar (`1024`, `1280`, `1440` px).
- **Problem:** Two stacked rows of boxed pills competed visually and clipped `Export`.
- **Chosen fix:** Row 1: clean `O-25` horizontal underline tabs (`border-b` hairline, 2 px `pastel-blue-ink` active underline) for the 5 view presets. Row 2: single-line toolbar with count + G-10 `<Segmented>` (`Issuers | Instruments`) left and quiet `Columns` (`DG2-F4`), `Display ▾` popover (`Sparklines`, `Pastel Shading`), and unclipped icon-led `Export` (`Download01`) right — zero clipping at `1024`, `1280`, `1440` px.
- **Sources & licences:** `21st.dev/@anubra266/components/tabs-component` (`unknown`, reference, `tabs.tsx`), `21st.dev/@balick/components/segmented-control` (`MIT`, `Segmented.tsx`), `@untitledui/icons` (`MIT`).
- **Rule:** Coverage Screener uses clean `O-25` underline preset tabs on Row 1 and a single-line Row 2 toolbar with count + G-10 `<Segmented>` left and quiet `Columns`, `Display ▾` (`Sparklines`, `Pastel Shading`), and unclipped icon-led `Export` right across `1024`, `1280`, and `1440` px.
- **Amends:** Reinforces `G-10`, `O-25`, and `DESIGN.md` § Coverage Workbench Redesign.

### `2026-12-16-design-grill-2/F-10` — Remove visible `"computed"` labels app-wide (provenance in Trace / Evidence only)
- **Screen:** Application-wide analyst UI (all Coverage lenses, KPI strip, tables, charts, cards, and Issuer Inspector drawer header/ratios).
- **Problem:** Repeating `"computed"`, `· computed`, `(computed)`, and `computed from stored RV history` labels cluttered reading surfaces with derivation machinery.
- **Chosen fix:** Remove every visible `"computed"` badge, suffix, and inline word from analyst-facing UI surfaces app-wide; keep all ruled arithmetic, `n >= 3` guards, formulas, exact operands, and `"computed"` / `"stated"` provenance strictly in the Trace drawer (`TraceDrawer`, `OLS fit Trace`, `Delta Trace`) and Evidence. Recommendation `"Proposed"` / `"proposed · to review"` badges and desk-RV attribution labels are unchanged.
- **Sources & licences:** Existing Coverage workbench & Trace drawer modules (no new dependency).
- **Rule:** Analyst-facing UI surfaces never draw `"computed"` badges, `· computed` suffixes, or per-row `"computed"` text; formulas, exact operands, and `"computed"` provenance live exclusively in the Trace drawer and Evidence.
- **Amends:** `AGENTS.md` (Delivery exceptions 2, 3, 6), `docs/rulings/2026-11-26-coverage-analytics.md`, `2026-11-30-redo-review.md`, and `2026-12-05-coverage-workbench-and-rv-book.md`.

### `2026-12-16-design-grill-2/F-11` — `Fundamental credit` 1–5 marker-dot strip & app-wide "Expand shows more information" rule
- **Screen:** Coverage › Monitor › `Fundamental credit` (`MonitorScorecardCard.tsx`) and every expandable card (`Expand ↗` → `Collapse ↙`) across Coverage (`WorkbenchBentoCard.tsx`) and Issuer Report (`Bento.tsx`, `ChartFrame.tsx`).
- **Problem:** Inverted blue fill bars grew wider for weaker scores, wrapped `"computed"` onto a second line, repeated full coverage counts on every row, and expanding cards across the app merely stretched identical content wider without adding information.
- **Chosen fix:** (1) On `Fundamental credit`: render each factor on one single row with a 1–5 horizontal marker-dot strip (`1 Strong` left → `5 Weak` right, band-coloured green/slate/amber/red) + right-aligned tabular figure + inline 32 px `MonitorTrace` icon (zero `"computed"` text); show coverage count once in each sector header (`n = N`) and per-row only when partial (`k < N`); style `Expand`/`Collapse` as a quiet 32 px ghost button (`:focus-visible`-only ring). (2) App-wide Expand rule: expanding any card (`Expand ↗` → `Collapse ↙`) throughout the app MUST reveal additional information or analytical detail (collapsed `Fundamental credit` shows 6 priority factors, expanded reveals all 17 + per-issuer range/breakdown; expanded Monitor, Credit Risk, and Report chart cards reveal additional comparison/breakdown detail alongside the wider visual).
- **Sources & licences:** Untitled UI React + `@untitledui/icons` (installed — `MIT`).
- **Rule:** `Fundamental credit` renders each factor on one row with a 1–5 band-coloured marker-dot strip, right-aligned figure, inline 32 px trace icon, sector-header coverage count (per-row only when partial), and quiet 32 px ghost `Expand`/`Collapse`; throughout the app, expanding any card must reveal additional information rather than merely stretching identical content wider.
- **Amends:** `DESIGN.md` § Coverage Workbench Redesign (`D253` expand rule extended app-wide).

## 3. Deferred & skipped items
- **Coverage 4-column KPI summary strip (`2026-12-16-coverage`, Deferred):** Layout deferred for a later session (only literal `"computed"` text removed under `design-grill-2/F-10`).
- **Session 2 Screenshot 6 (`2026-12-16-design-grill-2`, Skipped):** Skipped by owner as accidental tight crop.

## 4. What this record amends

| Earlier rule | Where | Amended to | Unchanged |
|---|---|---|---|
| Two-period comparisons use paired box | `DESIGN.md` § Choosing the form | Coverage Overlaid Trends uses chronological overlay line chart + in-card summary strip (`coverage/F-1`) | Non-Coverage single-issuer paired tiles |
| Admins & sign-in-off see caps/spend & send `X-Shown-Cap`; pathway depth dots; Signal spend bar | `2026-11-11-run-start-submit.md` (2026-12-07), `AGENTS.md`, `2026-12-07-last-items.md` §6, `2026-11-25-signal-ai-pass.md` | Zero UI prices/caps/cap bars for any role; no `X-Shown-Cap`; pathway cards show `Clock` + duration + labelled module count; Signal `"AI"` drops spend bar and uses non-monetary `statusNote` (`coverage/F-5`) | Backend caps, `_bind_cap`, holds, audit files, Signal CLI & monthly enforcement |
| Per-figure trace & repeated `"YoY"` in every cell; 11-col Library scroll + `Delivered` pills | `AGENTS.md`, `DESIGN.md`, `2026-11-30-redo-redesign.md` §1.2–1.3, `G-17`/`G-19` | Library index drops `"YoY"` per cell & per-cell trace icons; G-10 `<Segmented>` 2-view toggle (zero scroll); omit `Delivered` pill on normal rows; portalled `shadow-2` tooltips (`design-grill-2/F-1`–`F-3`) | Reports & Coverage keep trace icons; Library sorting, filtering, expand, sector grouping |
| `Secured lev` unlisted in direction table; `G-3` dots in Coverage tables | `DESIGN.md` § Colour as signal / § Redo review / § Coverage Workbench, `redo-redesign.md` §1.9.2 | Add `Secured debt / EBITDA` (`secured_leverage`) as `lower` is better (`C-D5-2`); remove `G-3` dots from Coverage tables, keeping opt-in `Pastel Shading` in Screener `Display` (`design-grill-2/F-7`, `F-8`) | Cash & negative-multiple neutral rules; non-table `RiskScoreGauges` |
| Coverage visible `"computed"` labels; Expand widens identical card | `AGENTS.md` (Delivery exceptions 2, 3, 6), `2026-11-26`, `2026-11-30`, `2026-12-05` rulings, `D253` | Zero visible `"computed"` labels on analyst UI (provenance in Trace/Evidence only); expanding any card app-wide reveals additional detail (`design-grill-2/F-10`, `F-11`) | All ruled calculations, `n >= 3` guards, `"Proposed"` & desk-RV labels, Trace provenance |
| `DESIGN.md` had no `## Taste rules` index | `DESIGN.md` | Adds `coverage/F-1`–`F-5` and `design-grill-2/F-1`–`F-11` to the existing `## Taste rules` (reconciled with ICS-10 rules) | Parsed token tables in `DESIGN.md` & `design-system.md` |
