# Interactive HTML Credit Snapshot — Design Specification

**Date:** 2026-12-14  
**Base commit:** `46b8fb5d01e49bae0dbb9f25e50f8fe758a2cd9a` (`origin/main`)  
**Branch:** `interactive_credit_snapshot_html`  
**Status:** Design approved by owner (Hybrid v4 Unslopped + Impeccable); spec ready for owner review before implementation planning.

---

## 1. Purpose, Outcome, and Governing Rulings

### 1.1 Outcome

Replace the generated Excel (`.xlsx`) Credit Snapshot deliverable in `EricMG13/credit-os2` with a visually refined, self-contained, offline-capable **interactive HTML Credit Snapshot** served from the Deliverables tab (`/connected/deliverables/<folder>/credit-snapshot.html`).

The deliverable meets the exact analytical and committee-summary goal of the original firm Credit Snapshot while retiring `.xlsx` workbook generation completely:

- **One standalone `.html` file** — runs identically from the connected app (`http://...`) and when saved/emailed and opened directly from disk (`file://`) with zero external network calls and zero new runtime dependencies.
- **Branded, asymmetric executive layout (Hybrid v4)** — Credit OS light design language (`DESIGN.md` + `2026-11-30-redo-review.md` tokens, Cobalt Blue `#1D4ED8` accent, self-hosted Geist + Schibsted Grotesk + Geist Mono) paired with **Symbol B** (`web/public/symbol.svg`, Cobalt Blue three-wave mark, no text wordmark or issuer logo).
- **Zero sparklines** inside KPI cards — pure typographic authority (label, tabular headline figure, explicit comparison line).
- **Excel-grade Base and Downside cash-flow model** — full multi-period financial grid (`Quarterly` toggleable with trailing-4Q ratios, `YTD/PYTD`, `Historic`, `LTM`, `PF`, `Base case`, `Downside case`) with a live Formula Bar (`fx`), arrow/Tab navigation, double-click/Enter inline cell overrides, Excel multi-cell paste (`Ctrl/Cmd+V`), collapsible groups, and **Figma/Blender-style `cursor-ew-resize` horizontal pointer-drag assumption scrubbers** for both Base and Downside cases that highlight affected cells and update Base-vs-Downside charts and Snapshot KPIs in real time.
- **Analyst workbench & Save HTML round-trip** — analysts edit investment thesis, portfolio confirmations/overrides, missing FIGIs/ratings/market inputs, EV multiple / equity value, and Base/Downside assumptions, then click **Save HTML** to download a frozen standalone `.html` file that opens in clean Reader mode offline (with a discrete toggle back to Edit mode).
- **Full `.xlsx` retirement** — `credit_snapshot_workbook.py` and `credit_snapshot_formulas.py` are deleted, returning the repository to zero generated Excel workbooks (`WORKBOOK_WRITERS_ALLOWED = frozenset()` in `tests/test_repo_rules.py`).

### 1.2 Relationship to Existing Rulings

A companion ruling file `docs/rulings/2026-12-14-interactive-html-credit-snapshot.md` lands with the implementation to record the owner's superseding decisions cleanly.

| Existing Authority | Disposition | Exact Scope |
| --- | --- | --- |
| `AGENTS.md` Excel bullet (lines 27–31) | **Amended** | Zero generated workbooks (`WORKBOOK_WRITERS_ALLOWED = frozenset()`); D399 RV Book Excel save-back remains explicitly non-generated. `AGENTS.md` stays `<= 200` lines. |
| `AGENTS.md` Deliverables bullet (lines 40–42, 81) | **Amended** | Credit Snapshot deliverable tile opens the standalone interactive HTML report (`/connected/deliverables/<folder>/credit-snapshot.html`); Deliverables page stays tiles-only (no file contents rendered inline). |
| `2026-11-25-deliverables-and-recommendations.md` | **Preserved (methodology) / Superseded (format)** | Credit Score roll-up (12-factor minimum, Liquidity/Maturity-5 floor at 4), 5×5 matrix, valuation bands, limit cap at `3 · MW`, `proposed` label until analyst confirms, exact handoff fidelity, missing-vs-zero (`–`), and zero module codes/paths off Sources are **preserved verbatim**. Excel workbook mechanics are **superseded** by standalone HTML. |
| `2026-12-03-credit-snapshot-redesign.md` | **Preserved (data & labels) / Superseded (Excel layout)** | **Preserved:** CS-4 (`Adj. EBITDA`), CS-5 (`Multiple`), CS-6/CS-7/CS-8 & CS-R1..CS-R8 (fixed vs issuer-specific Model rows, unrealised add-backs & Structuring EBITDA memo rows, exact 38-digit trailing-4Q metrics in Q/YTD/PYTD, signs kept as written, outflow ratios by magnitude, combined `Cash taxes and working capital` in forecast, `As reported` block), CS-10 (Valuation KPI tile score only). **Superseded:** CS-1 Excel A-prime 48-col grid, CS-2 Excel dotted borders, CS-3 `ssim-logo-blue.png` wordmark logo (replaced by Symbol B), CS-R12 native Excel chart, CS-R14 A3 Excel print setup. |
| `2026-12-07-last-items.md` (D384, D409, D410, D413) | **Preserved verbatim** | Relative-value peers come from the run's RV peer set (top 10 ranked in selection order, with notice pointing to Evidence when > 10); peer `Mid = (Bid + Ask) / 2` exact & labelled `computed` with operands in trace (missing either stays analyst input, never `0`); CP-1C/CP-DR public equity peers render in a separate **Valuation peers** block. |
| `2026-12-12-qa-root-cause.md` (D666, D667) | **Preserved verbatim** | `recommendation_review.py` contradiction check remains active on the Deliverables tile (`/connected/deliverables/<folder>/recommendation-review.json`) and inside the HTML Snapshot Recommendations deck (`Proposed · to review` badge displaying both conflicting figures in the trace drawer). |
| Owner 2026-12-14 decisions | **New authority** | Standalone interactive HTML report; Hybrid v4 Unslopped + Impeccable design; Symbol B (Cobalt Blue three-wave mark, no text wordmark); zero sparklines; conditional Transaction Summary (omitted cleanly when no active primary/A&E deal); full Base & Downside interactive cash-flow model with Excel-like controls and cursor-drag scrubbers adapted from `EricMG13/Credit-Operating-System`; mandatory Unslop + Impeccable passes. |

---

## 2. Prior-Art Search Log

Mandatory GitHub prior-art search conducted before designing new modules (`AGENTS.md` / `GEMINI.md`):

| Scope | Queries Run | Key Findings | Licence | Decision |
| --- | --- | --- | --- | --- |
| **Current repo (`EricMG13/credit-os2`, `origin/main` `46b8fb5d0`)** | Inspected `src/deploy_workflow/credit_snapshot*.py`, `recommendation*.py`, `react_frontend/deliverables.py`, `web/vite.config.ts`, `src/deploy_vii/assets/shell.html` | `credit_snapshot.py`, `credit_snapshot_model.py`, `credit_snapshot_template.py`, `credit_snapshot_trailing.py`, `recommendation.py`, and `recommendation_review.py` already implement all verified handoff extraction, CS-8 trailing-4Q decimal arithmetic, and D666 checks. `web/vite.config.ts` already emits classic IIFE JS + single CSS bundles for `file://`. `src/deploy_vii/assets/shell.html` establishes the exact offline standalone `<meta>` CSP. | Internal repo | **Reuse verbatim** for all Python data reading, Model projection, trailing-4Q arithmetic, recommendation rules, and Vite IIFE bundling pattern. Extract pure non-openpyxl Model-axis / assembly logic from `credit_snapshot_workbook.py` into `credit_snapshot_payload.py`. |
| **Owner's other repos (`gh repo list EricMG13`)** | Inspected `EricMG13/Credit-Operating-System` (`apps/web/src/components/model/{ModelSheet.tsx,AssumptionsPanel.tsx}`, `apps/web/src/lib/model/{rows.ts,assumptions.ts,model.ts}`) | Contains proven Excel-grade interactive financial grid (`ModelSheet.tsx`: Formula Bar `fx`, cell selection/coordinates, inline edit, arrow/Tab navigation, multi-cell TSV paste, collapsible parent rows, scenario tabs) and `AssumptionsPanel.tsx` (`ScrubberField` horizontal pointer-drag scrubbers with `setPointerCapture`, 3px drag threshold vs click-to-type, `cursor-ew-resize`, `onScrub` grid cell highlighting, double-click / `✕` reset, no-op default baseline). | Owner's repo | **Adapt** the `ModelSheet` and `AssumptionsPanel` interaction architecture and scrubber mechanics into `web/src/snapshot/` styled strictly to Credit OS `DESIGN.md` light tokens and wired to real verified `credit-os2` run figures (zero synthetic stubs). |
| **Public GitHub (`gh search repos`)** | `vite single file html inline bundle`, `standalone interactive financial report html` | Inspected `richardtallent/vite-plugin-singlefile` (MIT), `beret21/reportme` (MIT), `democra-ai/claude-workflow-viz` (MIT). | MIT | **Build minimal assembler, zero new dependencies:** `web/vite.config.ts` already produces one IIFE `.js` and one `.css` file; a ~120-line Python assembler (`credit_snapshot_html.py`) inlines them plus base64 `.woff2` fonts and escaped JSON cleanly without adding any npm or Python package. |

---

## 3. Visual Design Contract (Hybrid v4 Unslopped + Impeccable)

The approved interactive reference prototype is retained in gitignored `.superpowers/brainstorm/74491-1797279601/content/snapshot-mockup-v4-unslopped.html` (verified 0 findings by `impeccable detect` and explicitly approved by the owner).

### 3.1 Unslop 5-Line Direction Anchor

- **Purpose:** Institutional credit committee summary and interactive Base/Downside financial workbench for portfolio managers who have not read the issuer filings.
- **Tone:** Crisp Swiss financial paper — understated, authoritative, scannable in 60 seconds, zero promotional chrome or SaaS dashboard clutter.
- **Visual System:** Credit OS light paper (`#FAFAFA` canvas, `#FFFFFF` cards, `#F4F4F5` wells, `#0A0A0A` ink, `#52525B` secondary ink, `#1D4ED8` Cobalt Blue accent, `DESIGN.md` pastel semantic pair tokens), Geist + Schibsted Grotesk + Geist Mono fonts, 4px spacing scale.
- **Signature Craft:** Zero sparklines; hairline-divided Recommendations strip; asymmetric 7+5 hero charts (Base-vs-Downside Leverage beside interactive Adj. EBITDA Bridge Waterfall); Excel-grade multi-period Model sheet with live Formula Bar (`fx`) and Figma/Blender `cursor-ew-resize` horizontal pointer-drag scrubbers.
- **Anti-Patterns (Explicitly Forbidden):** Nested cards inside cards, uppercase tracked eyebrow kickers, bold `700` body/table overuse, italic ratio rows, unicode arrows/triangles (`▲▼▸▾↔`) instead of 16px/1.5-stroke line icons, colored pill bloat on tabs, sparklines/progress dots in KPI cards, yellow fills, `< 12px` text, `< 32px` interactive targets.

### 3.2 Hard Craft-Floor & Styling Invariants

| Dimension | Contract |
| --- | --- |
| **Brand Mark** | **Symbol B** (`web/public/symbol.svg` three-wave path) rendered at `28px` inside a clean brand container in Cobalt Blue `#1D4ED8`. **No text wordmark (`SSIM` / `State Street`), no issuer logo.** |
| **Theme & Print** | Light theme default matching printable credit committee paper (`#FAFAFA` canvas, `#FFFFFF` cards, `#E4E4E7` 1px hairlines). Dedicated `@media print` sheet hides interactive workbench controls (scrubber rail, mode toggle, edit placeholders, Save/Print buttons), expands key tables cleanly, and keeps landscape page breaks between full-width sections. |
| **Typography** | Self-hosted `Geist` (400/500/600), `Schibsted Grotesk` (600 for display title), `Geist Mono` (400/500 for codes, coordinates, tickers, formulas). Weights capped at `400`/`500` (`600` reserved strictly for primary display title and top-level KPI numerals; **zero `700`**). All figures use `font-variant-numeric: tabular-nums`. Sentence case everywhere (no `text-transform: uppercase` tracked labels). Minimum text size `>= 12px` across every label, badge, table header, tooltip, and footnote. |
| **Icons** | Crisp 16px, `1.5px`-stroke inline SVG icons (from `@untitledui/icons` / matching line geometry). Zero unicode arrows/triangles (`▲▼▸▾↔`) in UI controls, section toggles, or strengths/weaknesses lists. |
| **Colour Semantics (`DESIGN.md` + `2026-11-30`)** | Cobalt Blue `#1D4ED8` for primary actions and series 1; `pastel-blue-ink` (`#1D4ED8` / `#1E40AF`) for links, active tab underline, focus ring, positive model figures, and supporting qualitative side (Strengths); Red `#DC2626` / `pastel-red-ink` for negative model figures, Weaknesses, breaches, errors, and gap trace state; Green `#15803D` (`pastel-green-ink`) and Red-Orange `#C2410C` / Red `#DC2626` for better/worse directional moves where `DESIGN.md`'s approved direction table gives a clear direction (Cash neutral); Amber `#B45309` (`pastel-amber-ink`) for limitations, `Proposed · to review`, and modified/overridden assumption markers; Slate `#52525B` for neutral/memo/gap (`–`). Zero yellow anywhere. |
| **Containers & Layout** | Desktop-only (`1024px`, `1280px`, `1440px`), max content width `1400px` centered, `16px` / `20px` 4px-grid gutters. **Zero nested cards:** Recommendations use a single hairline-divided horizontal strip; Catalysts use a ruled timeline list; Issuer Assessments use a flat 4-column hairline row. Interactive controls `>= 32px` height/width; themed browser surfaces (`::selection`, `caret-color`, custom scrollbars, `2px` Cobalt Blue `:focus-visible` rings). |
| **Chart Rules (`DESIGN.md`)** | Dates and periods always chronologically on the horizontal X-axis (oldest left, newest/forecast right; horizontal `scrollRegion` if slots would fall below `11.5px` label size). Every analytical chart offers a segmented `Figure | Table` toggle (`32px` tall, `8px` radius) and a `32px` 4-state trace icon button. Donuts permitted strictly for parts of one whole in a single period (Segment / Geography mix). Direct labels, no redundant legends where direct labels suffice. |
| **Motion (`DESIGN.md` D819)** | No continuous loops. One-off UI transitions `<= 200ms`; Trace Drawer slide/fade `<= 200ms` (or spring settled `<= 500ms`). Numerals never animate. Complete stillness under `prefers-reduced-motion: reduce`. |

---

## 4. Information Architecture & Interactive UX

### 4.1 Sticky Header & Navigation

- **Top Band:** Symbol B (`28px`, `#1D4ED8`) · Issuer Legal Name (`Schibsted Grotesk` 600, `24px`) · metadata line (`As of <YYYY-MM-DD>` · `<Pathway Title>` · `<Run Kind>` · `Currency / Reporting Unit`, e.g., `$m`) · right-aligned workbench controls:
  - Segmented `Edit | Reader` mode toggle (starts in `Edit` when generated by the app; starts in `Reader` when opened from a saved finalized HTML file, with discrete switch back to `Edit`).
  - `Print` button (invokes `window.print()`).
  - Primary `Save HTML` button (`#1D4ED8`) with subtle dirty-state indicator when analyst edits exist.
- **Tab Bar (4 Tabs, clean underline indicator, quiet mono counts — no pill badges):**
  1. `Snapshot` — Executive credit summary & live charts.
  2. `Model and forecast` — Full interactive Base & Downside Excel-grade model + cursor-drag scrubber rail.
  3. `Valuation and matrix` — Interactive 5×5 Credit Score × Valuation Matrix, Reference Portfolio Limits & Headroom, Relative Value, and 17-factor Rubric explorer.
  4. `Sources` — Complete auditable lineage, verbatim written values, basis lines, limitations, gaps, and handoff SHA-256 digests.

### 4.2 Tab 1 — Snapshot (Executive Credit Summary)

Sections flow vertically in deliberate reading order with clear typographic hierarchy and zero nested-card boxing:

1. **Portfolio Recommendations Strip (Full Width, Hairline-Divided):**
   - One column per stored reference portfolio (e.g., `CLO`, `Indexed Loans`, `Indexed HY`) plus optional analyst-added custom portfolio slot in Edit mode.
   - Each slot shows: Portfolio name & as-of date · Proposed recommendation chip (`1 · Strong OW` .. `5 · Strong UW` or `n/a` / `–`) with explicit badge (`Proposed`, `Proposed · to review` when D666 finds a contradiction, `Held to 3 · MW` when a portfolio limit breaches, or `Confirmed` once analyst confirms) · Analyst View dropdown (`Strong OW`, `Modest OW`, `MW`, `Modest UW`, `Strong UW`, `Pass`) & Confirm toggle in Edit mode · Current holding weight (`0.85%` or `Not held`) & headroom indicator.
   - Right-hand compact **Analyst Sign-Off** cell inside the strip: Analyst Name input + Review Date input (clean quiet text in Reader mode).
   - Trace control opens full derivation (Credit Score, Valuation score, 5×5 lookup, limit hits, and both conflicting D666 figures if flagged).
2. **Issuer Profile & Qualitative Assessments (Full Width, Flat Split):**
   - Left: Company Legal Name, Sector (BICS L1/L2), Country, Sponsor(s), Ownership / Shareholders (each ownership register row verbatim, never summarized), Corporate Ratings (`Moody's`, `S&P`, `Fitch` — run-start values shown, absent agencies editable analyst inputs in Edit mode, `–` in Reader mode), Issuer FIGI (editable input if absent).
   - Right (Flat 4-column hairline row): The 4 qualitative scorecard assessments (`Credit direction`, `Management`, `Sector outlook`, `Sponsor quality`), each with its trace button linking to its exact Basis line.
3. **6-KPI Typographic Strip (Full Width, Zero Sparklines):**
   - Six clean cells separated by 1px hairlines (no sparklines, no progress bars, no dot counters):
     1. **Credit Score** (e.g., `3 · Fair` · subline: `17/17 factors · Stable`; notes floor if Liquidity/Maturity = 5).
     2. **Valuation** (CS-10: score only, e.g., `2` or `–`, no extra reading line).
     3. **LTM Adj. EBITDA** (headline tabular figure in money symbol notation e.g. `$412m`, subline: `Margin 24.8% · +6.2% YoY`, live-synced if Model overridden; falls back to `–` with trace reason under CS-R8, noting Structuring EBITDA in subline if available).
     4. **LTM Net Leverage** (headline e.g. `4.60x`, subline: `PF 4.95x · Base Y3 3.70x` — **updates live** when Base/Downside scrubbers or Model cells change!).
     5. **LTM Interest Cover** (headline e.g. `3.15x`, subline: `Base Y3 3.85x · Downside Y3 2.45x` — live-synced from Model).
     6. **Accessible Liquidity** (headline e.g. `$385m`, subline: `Cash $145m · Undrawn $240m`, or `Cash only` per CS-R9 when undrawn unavailable).
4. **Investment Thesis & Catalysts (7 + 5 Asymmetric Row):**
   - Left (`7 cols`): **Investment Thesis** — in Edit mode, clean multi-line auto-sizing textarea for the analyst's own thesis (no AI fabrication, persisted on Save HTML); in Reader mode, crisp editorial prose (or quiet `"No analyst thesis recorded."` if left blank).
   - Right (`5 cols`): **Catalysts & Near-Term Events** — ruled vertical timeline combining dated near-term events (date/window, event, credit relevance) and monitoring triggers (trigger, threshold/signal) without fabricating pairings between the two tables (CS-R10).
5. **Hero Visual Pair (7 + 5 Asymmetric Row, Both with `Figure | Table` Switch & Trace Control):**
   - Left (`7 cols`): **Base vs Downside Net Leverage & Interest Cover** (Recharts `ComposedChart` / dual-series line chart, chronological periods on X-axis: Historic → LTM → PF → Forecast Y1–Y3; Base solid Cobalt Blue `#1D4ED8`, Downside dashed Signal Orange `#EA580C`, optional toggle between `Net leverage (x)` and `FCF & Interest cover`). **Reacts instantaneously** as the analyst drags scrubbers or overrides cells on Tab 2. **CS-R8 basis discipline:** plots `Adj. EBITDA`-based metrics when forecast `Adj. EBITDA` is resolved under CS-R8; when an issuer with stated add-backs leaves forecast `Adj. EBITDA` as `–` while `Structuring EBITDA` forecast series exist, the chart plots the Structuring series **explicitly labelled inline** (`"Base vs downside net leverage (on Structuring EBITDA)"` per `DESIGN.md` C-D3-3) without ever mixing the two bases on one row. (If fewer than two numeric periods exist, displays concise consequential gap state instead of a zero-filled chart.)
   - Right (`5 cols`): **Adj. EBITDA Bridge Waterfall** (Recharts stacked/floating waterfall bar chart: `Reported EBITDA` → each realised add-back step → `Adj. EBITDA` → muted dashed ghost step for unrealised add-backs → `Structuring EBITDA` memo; exact `Figure | Table` toggle). Omitted cleanly with concise limitation line if issuer states no bridge.
6. **Business Profile, Mix & Debt Maturity Wall (5 + 7 Asymmetric Row):**
   - Left (`5 cols`): **Business Description** (claim-first prose with 3-line clamp + `More/Less` if long) paired with **Single-Period Segment / Geographic Revenue Mix** Donut chart (`DESIGN.md` permits donut strictly for single-period parts of one whole; suppressed cleanly if segment/geo mix unavailable).
   - Right (`7 cols`): **Debt Maturity Wall** (chronological maturity years on horizontal X-axis, stacked bars by seniority/instrument type using `DESIGN.md` category palette, `Figure | Table` toggle, horizontal `scrollRegion` if narrow).
7. **17-Factor Risk Rubric Heat Strip & Credit Summary (Full Width):**
   - **17-Factor Risk Rubric Heat Strip:** Horizontal 17-cell interactive strip using exact `SCORECARD_SHORT_LABELS` (`Scale`, `Position`, ..., `Policy`), colour-coded by level 1–5 (`pastel-blue` → `neutral` → `pastel-amber/red` without yellow; `–` for Not scored). Clicking any factor opens its exact level, rationale, and Basis line in the Trace Drawer.
   - **Credit Summary (Strengths vs Weaknesses):** Mirrored 2-column hairline split — Strengths (Cobalt/pastel blue line-icon marker) vs Weaknesses (Red line-icon marker), followed by a compact **Recent Performance** prose lead.
8. **Conditional Transaction Summary & New Issues (Full Width — Conditional):**
   - **Rendered ONLY when the run's context/handoffs carry an active primary or A&E transaction (`deal_terms` non-empty).**
   - On secondary coverage runs with no active deal, this block is **cleanly omitted** (zero empty placeholder card or gap banner, per owner decision).
   - When present: displays Instrument, Borrower (analyst cell), FIGI (analyst/RV cell), Debt type (analyst cell), Tranche size (`<CCY> <amount>m`, no FX conversion), Maturity, Use of proceeds, Guidance (`low–high bps`), OID (`low–high`), Expected ratings, Covenant score, Commit date.
9. **Capital Structure & Implied Valuation (Full Width, 11+ Columns):**
   - Full-width financial table: one row per debt instrument in handoff order, followed by `Finance leases`, `Total debt`, `Cash`, `Net debt`, `Equity (implied)`, `Enterprise value`.
   - Columns: Instrument · Currency · Coupon / Margin · Spread (bps) · Maturity · Outstanding · `Structuring multiple` · `Multiple` · Inline `% EV` proportional bar · FIGI (editable if absent) · Facility ratings · Bid / Ask (editable analyst/market slots in Edit mode; `–` when absent) · Proposed recommendation / Status.
   - **Interactive EV / Equity Value Control Strip** directly above/below the totals: analyst enters either **EV Multiple (`x`)** (computes `Enterprise Value = Multiple × LTM Adj. EBITDA` and `Implied Equity = EV - Net Debt`) OR **Equity Value (`$m`)** (computes `Enterprise Value = Equity + Net Debt` and `Implied Multiple = EV / LTM Adj. EBITDA`). Entering one clears/updates the other deterministically; `% EV` inline bars recalculate live. Per CS-R10, per-facility cumulative multiples stay `–` unless seniority rank is explicitly stated in handoffs.
10. **Peers & Relative Value + Valuation Peers (Full Width — Conditional by Instrument Type):**
    - **Relative Value (Loans and/or High Yield, shown only when issuer has that asset type):**
      - Left/Top: **3Y DM vs Maturity Scatter** (Recharts `ScatterChart`, Maturity chronologically on X-axis, 3Y DM bps on Y-axis, issuer instruments highlighted in Cobalt Blue vs peer cohort in slate/plum, `Figure | Table` toggle; omitted if < 2 plotted points).
      - Table: Reference Index row, Issuer instruments, then **top 10 ranked RV peer loans** in selection order (D384/D410; when > 10 peers were selected, a quiet caption notes `"Showing top 10 of N selected peers; full set on Evidence."`). Peer `Mid = (Bid + Ask) / 2` computed exact and tagged `computed` (D409) with Bid & Ask in trace; missing either stays editable analyst input (never `0`). Net leverage, EBITDA margin, Position vs issuer show `–` unless peer handoff supplies them (G9).
    - **Valuation Peers (D410 / D413):** Separate compact table below listing CP-1C / CP-DR public equity valuation peers as named by those modules.

---

### 4.3 Tab 2 — Model and Forecast (Excel-Grade Interactive Model + Cursor-Drag Scrubbers)

Adapted from `EricMG13/Credit-Operating-System` (`ModelSheet.tsx` + `AssumptionsPanel.tsx`), re-styled strictly to Credit OS `DESIGN.md` light tokens and backed by real verified `credit-os2` handoff + model data.

#### 4.3.1 Period Groups & Column Architecture

All periods from `credit_snapshot_model.project(...)` are grouped chronologically under a two-row frozen column header band:

| Group | Columns | Default Visibility | Data Rules |
| --- | --- | --- | --- |
| `Quarterly` | Up to 12 quarters (oldest → newest) | Toggleable (`Show quarters` switch; collapsed by default if > 4 quarters to keep initial viewport uncluttered, or expanded with 1 click) | CS-8 / CS-R5 exact trailing-4Q ratios (`LTM Adj. EBITDA` memo + leverage/cover/FCF-to-debt). |
| `YTD / PYTD` | Prior YTD, Current YTD (when reported) | Visible when present | CS-8 trailing-4Q ratios ending at YTD/PYTD end date. |
| `Historic` | Fiscal years (oldest → newest) | Visible | Reported + CS-R7 single-column ratios. |
| `LTM` | Latest Twelve Months | Visible (subtle `#EFF6FF` accent tint) | Bridge period & headline KPI anchor. |
| `PF` | Pro Forma LTM (when present) | Visible (`#F4F4F5` subtle tint) | Pro forma interest/cover per G2; non-PF cells `–`. |
| `Base case` | Forecast Y1..Yn (e.g. FY25E–FY27E) | Visible (subtle `surface-selected` light-blue tint) | Initialized verbatim from `forecast_exact.json` / `model_files`; live-driven by Base scrubbers & cell overrides. |
| `Downside case` | Forecast Y1..Yn (e.g. FY25D–FY27D) | Visible (or toggle `Base + Downside` / `Base only` / `Downside only` via view pills; default `Base + Downside` side by side) | Initialized verbatim from Downside run forecast; live-driven by Downside scrubbers & cell overrides. |

#### 4.3.2 Statement Sections & Row Behaviour

Exact template order from `credit_snapshot_template.MODEL_SECTIONS`:
1. **Income statement:** Collapsible Segment revenue rows (when reported, each with YoY) · `Revenue` · `YoY` · `Cost of sales` · `Gross profit` (`YoY`, `Margin`) · `Operating expenses` · `EBIT` · `D&A` · `EBITDA` · Collapsible Realised add-backs · `Adjustments` · `Adj. EBITDA` (`Margin`, `YoY`) · Grey memo rows: Unrealised / unclassified add-backs, `Structuring EBITDA`.
2. **Cash flow:** `Adj. EBITDA` · `Cash interest` · `Leases` · `Cash taxes` · `Other` · `FFO` · `Change in working capital` · `Cash taxes and working capital, combined` (forecast columns, G3) · `CFO` · `Capex and intangibles` · `FCF` · `Acquisitions` · `Debt issued (repaid)` · `Equity issued (repurchased)` · `Dividends` · `Net cash flow`.
3. **Balance sheet:** `Cash` · Grey memos: `Undrawn revolver`, `Liquidity`, `Revolver size`, `Revolver margin` · Collapsible per-facility debt rows · `Finance leases` · `Secured debt` · `Unsecured debt` · `Total debt` · `Net debt` · `Net receivables` · `Inventories` · `Payables`.
4. **Credit metrics:** Grey memo `LTM Adj. EBITDA` · `Senior secured leverage` · `Total leverage` · `Net leverage` · `Interest cover` · `FCF to debt` · `SG&A to revenue` · `D&A to revenue` · `DSO, days` · `DSI, days` · `DPO, days` · `Cash tax rate` · `Capex to revenue` · Issuer Operating KPIs · Grey memos: `LTM Structuring EBITDA`, `Total leverage on Structuring EBITDA`, `Net leverage on Structuring EBITDA`, `Interest cover on Structuring EBITDA`, `Total-debt Structuring multiple`, `Total-debt Multiple`.
5. **Assumptions:** Driver rows held by the run's model (Revenue growth, EBITDA margin, Capex % revenue, Cash tax & WC % EBITDA/revenue, Effective interest rate, Distributions, Debt repayment, Facility reference rates) — synchronized bidirectionally with the right-hand Scrubber Panel!
6. **As reported (Collapsible disclosure below Assumptions, hidden in print):** Every unplaced statement/register/app row preserved verbatim (CS-R4) so zero reported figures are lost across delivery.

Formatting rules:
- Subtotals use `font-weight: 500` + subtle top/bottom hairline (never heavy black fill or `700`).
- Ratio rows use clean upright `font-style: normal` (no italic, per Unslop pass), tabular numerals, muted secondary ink.
- Negatives render in accounting brackets `(124.5)` while keeping exact signed values underneath.
- Positive signed forecast/model figures optionally highlight in `pastel-blue-ink` and negative in `pastel-red-ink` per `DESIGN.md` O-25 revised.
- Missing figures render as `–` (en dash, never `0`), with gap reason in the Formula Bar and Trace Drawer.

#### 4.3.3 Excel-Grade Grid Controls & Formula Bar (`fx`)

- **Top Toolbar:** Scenario view filter (`Base + Downside` · `Base only` · `Downside only`), `Show quarters` toggle, `Assumptions rail` collapse/expand toggle, `Reset all overrides` button (shown with count when modified), and Scenario Summary Bar (live mini readout of Y3 Net Leverage, Y3 FCF, Min Liquidity for Base vs Downside).
- **Sticky Formula Bar (`fx`):**
  - Left: Cell coordinate badge in Geist Mono (e.g., `I14` — column letter + row number).
  - Center: `fx` icon + human-readable formula expression (e.g. `= Total debt (I34) / LTM Adj. EBITDA (I41)`) or exact source lineage (`Copied · Financial foundation · Income statement`) or `Manual override` amber badge when analyst-edited.
  - Right: Direct editable formula/value input (in Edit mode) + `Reset cell` button (when cell is overridden) + Trace icon button (opens exact cell provenance in Trace Drawer).
- **Keyboard & Pointer Editing (Edit Mode):**
  - Click any cell to select; Arrow keys / `Tab` / `Shift+Tab` / `Enter` move selection across cells.
  - Double-click or press `Enter` / start typing a number on any editable forecast cell (or any analyst-overridable cell) to enter inline editing; `Enter` commits, `Escape` cancels, `Delete`/`Backspace` on an overridden cell reverts it to the baseline/computed value.
  - **Multi-cell Excel paste (`Ctrl/Cmd+V`):** Parses tab-separated (`\t`) and newline-separated (`\n`) clipboard matrices pasted from Excel/Sheets starting at the active cell, validating numeric tokens (accepting commas, parentheses for negatives, `%`, `x`), applying overrides across unlocked editable cells, and skipping read-only computed/locked cells with a concise toast summary (`"Pasted N values; skipped M read-only cells"`).
  - Overridden cells display a subtle top-right amber corner triangle (`4px`) and `Manual override` tag in the Formula Bar so run-verified figures and analyst edits are never confused.

#### 4.3.4 Forecast Assumptions Scrubber Panel (Cursor-Drag Controls)

Right-hand collapsible docked rail (`320px` wide at 1440px, `292px` at 1280px, collapsible drawer at 1024px so the grid retains full breathing room):

- **Case Switcher:** Segmented control `Base` | `Downside` — edits the selected case's drivers independently (with a quick `"Copy Base → Downside"` / `"Reset case"` action).
- **Period Scope Switcher:** `All` (uniform shift across all forecast years) | `Y1` | `Y2` | `Y3` (per-year fine control, dynamically matching the run's forecast horizon `Y1..Yn`).
- **Interactive Scrubber Fields (`ScrubberField`, adapted from `AssumptionsPanel.tsx`):**
  - **Pointer-drag interaction:** `cursor: ew-resize`, `touch-action: none`, `setPointerCapture`. Dragging horizontally beyond a **`3px` threshold** smoothly adjusts the parameter in crisp steps (`PX_PER_STEP = 4`; holding `Shift` enables 5× coarse step, holding `Alt` enables 0.2× fine step). Clicking without dragging `< 3px` focuses the inline numeric `<input>` for direct keyboard entry.
  - **Live grid highlighting:** While dragging or hovering a scrubber, the panel emits `activeRowKeys` matching the affected grid rows & columns (`row:col`), lighting up those cells in the Model sheet with a crisp Cobalt Blue tint (`#EFF6FF`) and thin accent ring so the analyst visually watches the driver flow through the model.
  - **Reset affordance:** Double-clicking the scrubber label or clicking its quiet `✕` icon resets that driver back to its exact `0` / `1.00×` / run baseline no-op.
  - **Driver Controls (grouped cleanly into Operating, Cash Flow, and Balance Sheet / Financing):**
    1. *Operating:* Revenue growth (`pp` delta, step `0.5 pp`, range `-25` to `+25 pp`), EBITDA margin (`pp` delta, step `0.25 pp`, range `-15` to `+15 pp`; labelled `"Adj. EBITDA margin"` when forecast EBITDA resolves to Adj. EBITDA under CS-R8, else `"Structuring EBITDA margin"` or `"Reported EBITDA margin"` matching `model.forecastEngine.ebitdaBasis`, never mixing bases).
    2. *Cash flow:* Capex % of revenue (`pp` delta, step `0.25 pp`, range `-10` to `+15 pp`), Cash taxes & working capital % of EBITDA/revenue (`pp` delta, step `0.5 pp`, range `-20` to `+20 pp`), Effective interest rate (`bps` delta, step `25 bps`, range `-300` to `+500 bps`), Annual cash distributions / dividends (`$m` delta, step `5`, range `-500` to `+500`), Acquisitions / asset disposals (`$m` delta, step `5`).
    3. *Debt & Liquidity:* Voluntary debt repayment / issuance (`$m` delta, step `10`), Revolver draw / cash sweep toggle (automatic cash sweep vs fixed debt schedule when forecast cash drops below minimum buffer).
  - **No-Op Baseline Guarantee (Hard Invariant):** When all scrubbers sit at default (`0 pp` / `0 bps` / `$0`) and zero manual cell overrides exist, `modelEngine.ts` returns the **exact server-verified baseline figures verbatim** (matching `credit_snapshot_model.project` and `forecast_exact.json` to the last displayed digit — zero floating-point drift on untouched cells). Any account absent in the run's baseline stays `–` and its scrubber is visibly disabled with tooltip `"Not supplied in this run's forecast"` rather than inventing a base figure.

---

### 4.4 Tab 3 — Valuation and Matrix

1. **Interactive 5×5 Credit Score × Valuation Matrix:**
   - Full `5 × 5` methodology grid (`Strong`..`Stressed` × `1 Very attractive`..`5 Very unattractive`) displaying `1 · Strong OW` through `5 · Strong UW`.
   - Current run's Credit Score row and each eligible instrument's Valuation column are highlighted; clicking any matrix cell previews what recommendation that combination produces (non-destructive explorer, with `"Reset preview"`).
   - Displays exact Credit Score rule summary (`>= 12` scored factors required; Liquidity or Maturity profile = 5 caps Credit Score at `4 · Weak`; half-up rounding to weaker score) and Valuation band edges (`+100 / +40 / -40 / -100 bps` vs rating-bucket median, minimum 5 distinct names per bucket).
2. **Portfolio Reference Limits & Headroom Table:**
   - One section per reference portfolio (`CLO`, `Indexed Loans`, `Indexed HY`) showing stored as-of date, issuer weight, eligible asset types, rating-bucket medians (with name counts and `< 5 names` flags), every mandate limit parameter, headroom / outcome (`Within limit`, `Breached — held to 3 · MW`, `Not read`), and price floor thresholds.
3. **Full 17-Factor Risk Rubric Explorer:**
   - Complete table of all 17 scorecard factors (Factor, Level 1–5, Basis / Rationale, Source trace control) plus the 4 qualitative assessments.

### 4.5 Tab 4 — Sources & Slide-Over Trace Drawer

- **Strict Provenance Isolation (`AGENTS.md` / `DESIGN.md`):**
  - Every prose paragraph, KPI tile, chart card, table row, and Model cell on Tabs 1–3 carries a quiet `32px` 4-state trace icon button:
    - `source` (grey) — normal sourced / verified item.
    - `note` (blue) — carries a basis note, display rounding, or computed derivation.
    - `limitation` (amber) — carries a limitation, analyst override, or D666 `to review` contradiction.
    - `gap` (red) — missing or refused value (`–`).
  - Clicking any trace button slides open the **Right-Hand Trace Drawer (`420px`)** displaying:
    - Reader-word module name (NEVER `CP-*` methodology codes!).
    - Section heading, 1-based physical line number, verbatim `written` handoff text (before display rounding or reference stripping), exact `Basis:` line, computed operands (if `computed`), D666 conflicting figures (if flagged), or explicit gap reason (if `gap`).
    - Link to jump directly to the corresponding row on Tab 4 (`Sources`).
- **Tab 4 (`Sources`)** holds:
  - Searchable, filterable provenance register (filter by Tab/Section, Kind: `copied` / `computed` / `entered at run start` / `analyst` / `gap`, or text search).
  - Recorded Handoff & Source File SHA-256 Digest Table (file names and SHA-256 digests live **strictly here** and nowhere on Tabs 1–3).
  - Run Metadata & Limitations Register (run ID, pathway, as-of date, model execution modes, withheld market data notices, D666 review summary).

---

## 5. Technical Architecture & Data Contracts

### 5.1 End-to-End Pipeline

```
Verified Run Folder (layout.engine / "runs" / folder)
  │
  ▼  credit_snapshot.load_run() + credit_snapshot.gather()      [EXISTING, UNCHANGED]
Snapshot + recommendation_review.review_run()                   [EXISTING, UNCHANGED]
  │
  ▼  credit_snapshot_payload.build_payload(snapshot, review)    [NEW, PURE PYTHON]
     ├── calls credit_snapshot_model.project(...)               [EXISTING, UNCHANGED]
     ├── calls credit_snapshot_trailing exact metrics           [EXISTING, UNCHANGED]
     ├── computes initial proposals via recommendation.py       [EXISTING, UNCHANGED]
     ├── extracts Base + Downside forecast baselines            [FROM snapshot.model_files]
     └── builds reader-safe view + isolated sources/traceMap
  │
  ▼  credit_snapshot_html.render_html(payload, assets_dir=...)  [NEW, PURE PYTHON]
     ├── reads pre-built web/dist/snapshot-assets/snapshot.{js,css}
     ├── strips theme.css url("/fonts/...") rules; base64-inlines 6 used .woff2 fonts (no 700 Bold)
     ├── embeds inline Symbol B SVG path + favicon
     ├── safely escapes JSON into <script id="credit-snapshot-data">
     └── injects empty <script id="credit-snapshot-analyst">{}</script>
  │
  ▼  react_frontend/deliverables.py                             [UPDATED ROUTE + CACHE]
     GET /connected/deliverables/<folder>/credit-snapshot.html[?download=1]
```

### 5.2 Versioned JSON Payload Schema (`credit-snapshot-html/1`)

`credit_snapshot_payload.build_payload(snapshot, review=None)` returns a strictly typed JSON-serializable `dict` validated against these top-level keys:

| Key | Contents | Reader-Safe? |
| --- | --- | --- |
| `schema` | `"credit-snapshot-html/1"` | Meta |
| `meta` | `issuer`, `issuerSlug`, `asOf`, `pathwayTitle`, `runKind`, `reportingCurrency`, `currencySymbol`, `unitLabel`, `hasActiveDeal`, `generatedNote` | Yes (no `run_id`, no `CP-*`, no paths) |
| `header` | Profile fields (`company`, `sector`, `country`, `sponsors`, `shareholders[]`, `ratings{moodys,sp,fitch}`, `issuerFigi`), `assessments[4]` | Yes |
| `recommendations` | `portfolios[]` (each: `key`, `name`, `asOf`, `state`, `message`, `eligible[]`, `weight`, `weightNote`, `proposedCode`, `proposedName`, `heldToMw`, `breachedLimits[]`, `notReadLimits[]`, `medians[]`, `ratingLimits[]`, `priceFloors[]`, `traceId`), `d666Review{label, ran, contradictions[]}`, `creditScore{score, scoreName, scoredCount, totalFactors, mean, floored, floorReason, gaps[]}`, `matrixRules{table[5][5], recommendationNames[5], scoreNames[5], bandEdges, minScored, floorFactors, floorLevel, minNames}` | Yes |
| `kpis` | Six KPI cards (`creditScore`, `valuation`, `ltmAdjEbitda`, `ltmNetLeverage`, `ltmInterestCover`, `liquidity`) — each with exact numeric value, display string, unit, subline parts, `modelRef` (for live sync from Tab 2), and `traceId` | Yes |
| `narrative` | `businessDescription`, `creditSummary{strengths[], weaknesses[]}`, `recentPerformance`, `catalysts{events[], triggers[]}`, `segmentMix[]`, `geoMix[]` | Yes (cleaned via `drawn_text` / `reader_text`; zero references/codes) |
| `ebitdaBridge` | `period`, `unit`, `reported`, `realisedAddBacks[]`, `adjustmentsTotal`, `adjEbitda`, `unrealisedAddBacks[]`, `unclassifiedAddBacks[]`, `structuringEbitda`, `gapReason`, `traceId` | Yes |
| `transaction` | `null` when no active deal; otherwise `{rows[], traceId}` with run-start deal terms + analyst slot definitions | Yes |
| `capitalStructure` | `unit`, `ltmAdjEbitda`, `ltmStructuringEbitda`, `instruments[]`, `financeLeases`, `totalDebt`, `cash`, `netDebt`, `maturityWall[]` (chronological buckets by year + instrument seniority), `traceId` | Yes |
| `relativeValue` | `hasLoans`, `hasBonds`, `indexRow`, `issuerRows[]`, `peerRows[]` (top 10 ranked RV peers, D410, with computed `mid`, D409), `totalSelectedPeers`, `valuationPeers[]` (CP-1C/CP-DR public peers, D413), `marketGap`, `traceId` | Yes |
| `scorecard` | `factors[17]` (`factor`, `shortLabel`, `level`, `basis`, `traceId`), `assessments[4]` | Yes |
| `model` | `unit`, `periods[]` (`id`, `label`, `compactLabel`, `group`: `quarterly\|ytd\|historic\|ltm\|pf\|base\|downside`, `endDate`, `yearIndex`), `sections[]` (exact `MODEL_SECTIONS` + `As reported`), each row carrying `{id, label, display, style, groupParentId, editable, formatKind, unit, cells: Record<periodId, ModelCell>}`, plus `forecastEngine` (`ebitdaBasis`: `"adj_ebitda" \| "structuring_ebitda" \| "reported_ebitda"`, baseline Base & Downside driver inputs, and starting closing debt/cash/undrawn anchors extracted from `snapshot.model_files` / projected model so scrubbers recalculate deterministically with exact zero-delta baseline match) | Yes |
| `sources` | **Strictly isolated provenance store:** `runId`, `pathwayCode`, `traceById: Record<traceId, TraceEntry>` (`state`, `kind`, `moduleName`, `section`, `line`, `written`, `basis`, `operands[]`, `reason`, `d666Figures[]`), `register[]` (full flat provenance table rows), `handoffDigests[]` (`moduleName`, `fileName`, `sha256`), `sourceDigests[]`, `limitations[]` | **Sources / Trace Drawer ONLY** |

### 5.3 Standalone Frontend Bundle (`web/src/snapshot/`)

- **Dedicated Vite Config (`web/vite.snapshot.config.ts`) & HTML Entry (`web/snapshot.html`):**
  - Builds a classic IIFE single JS (`web/dist/snapshot-assets/snapshot.js`) and single CSS (`web/dist/snapshot-assets/snapshot.css`), `assetsInlineLimit: 0`, `cssCodeSplit: false`, `modulePreload: false`.
  - Runs as the third build step inside `web/scripts/build.mjs` (never touching `web/dist/connected-assets/` or `web/dist/assets/`, preserving `web/scripts/bundle-split.test.mjs` untouched).
  - Registered in `web/knip.json` (`entry`), `web/.fallowrc.json` (`entry`), `web/tsconfig.json` (`include`), `web/scripts/source-provenance.mjs` (`sourceFiles`), `web/scripts/classes.test.mjs`, and `web/scripts/open-from-disk.mjs` (`snapshot-assets/snapshot.css` checked strictly against `web/src/snapshot/`). All `web/src/snapshot/**` files use strictly `theme.css` CSS custom properties / Tailwind utilities with zero hex literals or raw `rgb()`/`rgba()` colour functions (`web/src/styles/theme.test.ts`).
  - Validated in `tools/package_react_windows.py` (`build_web` checks `snapshot-assets/snapshot.js` and `snapshot-assets/snapshot.css` exist) and `tests/test_package_react_windows.py`.
- **Zero New Dependencies:** Uses only already-installed `react` 19, `react-dom` 19, `recharts` 3.10, `@untitledui/icons`, `tailwindcss` 4, `tailwind-merge`.
- **Module Breakdown (`web/src/snapshot/`):**
  - `types.ts` — strict TypeScript types for `SnapshotPayload`, `AnalystState`, `ModelState`, `TraceEntry`.
  - `engines/recommendationEngine.ts` — pure deterministic port of `recommendation.py` (exact integer/scaled arithmetic for Credit Score roll-up, 12-factor rule, Liquidity/Maturity-5 cap at 4, valuation bands `+100/+40/-40/-100 bps`, 5×5 matrix lookup, limit breach hold to `3 · MW`, capital structure EV Multiple ↔ Equity Value solver). Tested against Python `recommendation.py` golden parity fixtures!
  - `engines/modelEngine.ts` — pure deterministic Base + Downside cash-flow recalculation engine:
    - Holds immutable `baseline` cells from `payload.model`.
    - Layer 1: Applies `AssumptionsState` (separate `base` and `downside` per-year delta vectors) ONLY when non-zero; when delta is `0`, passes through the exact baseline figure bit-for-bit.
    - Recalculates downstream forecast rows chronologically `Y1 → Yn`: `Revenue` → `Adj. EBITDA` → `Cash interest` (from prior closing debt + rate delta) → `Cash taxes & WC` → `CFO` → `Capex` → `FCF` → `Net cash flow` → `Closing cash`, `Closing debt`, `Net debt`, `Liquidity` → `Net leverage`, `Total leverage`, `Senior secured leverage`, `Interest cover`, `FCF to debt`.
    - Layer 2: Applies cell-level `manualOverrides` (`"rowId:periodId" -> number`), then re-runs dependent formula rows (e.g., overriding `Revenue` or `Adj. EBITDA` updates Margins, `FCF`, `Net debt`, and `Net leverage` automatically while keeping the overridden cell marked `Manual override`).
    - Exposes `getCellFormula(rowId, periodId)` for the Formula Bar (`fx`) and `getAffectedKeys(driverId, caseId, scope)` for live scrubber grid highlighting.
  - `engines/saveFinalizedHtml.ts` — captures pristine pre-mount `document.documentElement.outerHTML` before `createRoot().render()`, parses via `DOMParser`, injects validated `AnalystState` (`schema: "credit-snapshot-analyst/1"`, `initialMode: "reader"`) via XSS-safe JSON escaping (`<`→`\u003c`, `>`→`\u003e`, `&`→`\u0026`, `\u2028`, `\u2029`), verifies `<div id="root">` is empty, and downloads `<slug>-credit-snapshot-<asOf>.html` via `Blob` URL.
  - `components/` — `HeaderBar.tsx`, `RecommendationsStrip.tsx`, `KpiStrip.tsx`, `LeverageChart.tsx`, `EbitdaBridgeChart.tsx`, `MixDonutChart.tsx`, `MaturityWallChart.tsx`, `RiskRubricStrip.tsx`, `CapitalStructureTable.tsx`, `RelativeValueSection.tsx`, `ModelSheet.tsx`, `FormulaBar.tsx`, `AssumptionsScrubberRail.tsx`, `ValuationMatrixTab.tsx`, `SourcesTab.tsx`, `TraceDrawer.tsx`, `TraceButton.tsx`.

### 5.4 Security, XSS Escaping & Offline CSP

- **JSON Script Tag Escaping (Python & TypeScript):** Both `credit_snapshot_html.py` and `saveFinalizedHtml.ts` serialize JSON with mandatory escaping of `<`, `>`, `&`, `\u2028`, `\u2029` (preventing `</script>` breakouts and HTML comment edge cases even on adversarial issuer names, thesis text, or handoff notes).
- **Zero `dangerouslySetInnerHTML`:** All prose, tables, analyst thesis text, and trace contents render strictly through React text nodes. Inline SVGs are static constant JSX paths (Symbol B and UI icons).
- **Offline `<meta>` CSP (matching `src/deploy_vii/assets/shell.html`):**
  ```html
  <meta http-equiv="Content-Security-Policy"
        content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; font-src data:; img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'">
  ```
- **HTTP Response Headers (`react_frontend/deliverables.py`):**
  - `Content-Type: text/html; charset=utf-8`
  - `Content-Disposition: inline; filename="credit-snapshot-<issuer_id>-<as_of>.html"` (or `attachment; filename="..."` when `?download=1` is passed)
  - `Content-Security-Policy: default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; font-src data:; img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`
  - `X-Frame-Options: DENY`
  - `X-Content-Type-Options: nosniff`
  - `Cache-Control: no-store`

### 5.5 HTTP Routes, Deliverables UI & Full `.xlsx` Retirement

1. **`react_frontend/deliverables.py` & `react_frontend/__init__.py`:**
   - Replace `SNAPSHOT = re.compile(r"/connected/deliverables/([^/]+)/credit-snapshot\.xlsx")` with `SNAPSHOT = re.compile(r"/connected/deliverables/([^/]+)/credit-snapshot\.html")`.
   - Keep `REVIEW = re.compile(r"/connected/deliverables/([^/]+)/recommendation-review\.json")` unchanged.
   - Keep singleflight build cache (`MAX_CACHED_REPORTS = 16`, `MAX_CONCURRENT_BUILDS = 2`, `_run_fingerprint`), admission checks (`artifacts.admitted`), and plain-folder checks unchanged; swap `_build_and_store` to call `credit_snapshot_html.html_bytes(credit_snapshot_payload.build_payload(credit_snapshot.gather(run), review))`.
   - Support `?download=1` query parameter to switch `Content-Disposition` from `inline` to `attachment` (sanitized filename `credit-snapshot-<issuer_id>-<as_of>.html` or `credit-snapshot.html`).
   - Old `/connected/deliverables/<folder>/credit-snapshot.xlsx` route is retired (returns 404).
2. **`web/src/pages/connected/ReportLibrary.tsx` (Deliverables Tab) & `OverviewCockpit.tsx`:**
   - Preserve the tiles-only rule and `<CreditSnapshotReview review={review} />` badge.
   - Update the `data-deliverable-id="credit-snapshot"` tile `href` to `/connected/deliverables/${encodeURIComponent(folder)}/credit-snapshot.html` with `target="_blank" rel="noopener noreferrer"`, caption `"Interactive credit report and cash-flow model filled from this run"`, action label `"Open interactive report"` with quiet mono badge `HTML`.
   - Update `web/src/pages/connected/report/overview/OverviewCockpit.tsx` `ResourcesRail` Credit Snapshot tag from `"XLSX"` to `"HTML"`.
3. **Full `.xlsx` Retirement & Repo Rules Cleanup:**
   - Delete `src/deploy_workflow/credit_snapshot_workbook.py` and `src/deploy_workflow/credit_snapshot_formulas.py`.
   - Preserve `_DEBT_RECONCILIATION_NOTE` and `_DEBT_FIXED_RATE_NOTE` in `credit_snapshot_payload.py` and update the cross-reference comment in `web/src/pages/connected/report/CapitalStructureView.tsx`.
   - Replace the obsolete `.xlsx` dump in `tools/credit_snapshot_preview.py` with a concise CLI (`uv run python tools/credit_snapshot_preview.py <run_dir> <out.html>`) that builds and writes a run folder's standalone Credit Snapshot HTML to disk for offline inspection and CI proof.
   - Update `tools/stress_test.py` (and `tests/test_stress_test.py`) from `/connected/deliverables/<run>/credit-snapshot.xlsx` (`_validate_xlsx`) to `/connected/deliverables/<run>/credit-snapshot.html` (`_validate_snapshot_html`, asserting valid HTML + `credit-snapshot-data` JSON script).
   - Update `.importlinter` Layer 3: replace `credit_snapshot_formulas : credit_snapshot_workbook` with `credit_snapshot_payload : credit_snapshot_html`.
   - Update `tests/test_repo_rules.py`: set `WORKBOOK_WRITERS_ALLOWED: frozenset[str] = frozenset()` so no module under `src/` or `apps/` may write an Excel workbook.
   - Update `AGENTS.md` (keeping `<= 200` lines), add `docs/rulings/2026-12-14-interactive-html-credit-snapshot.md`, and update `docs/TODO.md` item 14.
   - Audit and migrate `tests/test_credit_snapshot*.py` plus every downstream consumer test (`tests/test_audit_s9_run_kind.py`, `tests/test_audit_s10_delivery.py`, `tests/test_audit_s10_rounding.py`, `tests/test_audit_s10_scope_limits.py`, `tests/test_qa_s7_workbook_tag.py`, `tests/test_drawn_instrument_names.py`, `tests/test_react_frontend.py`, `tests/quality_loop/test_d_dlv1_001.py`, `tests/quality_loop/test_f_dlv1_002.py`, `tests/quality_loop/test_f_dlv1_007.py`, `tests/quality_loop/test_f_dlv1_008.py`, `tests/quality_loop/test_f_dlv1_008_asset_type.py`, `tests/quality_loop/test_snapshot_fix_edges.py`, `web/src/pages/connected/export/ReportExportPreview.test.tsx`): keep all reader, model, trailing-4Q, rounding, run-kind, D666 tag, drawn-name, filename-sanitization, and fidelity answer-key assertions (migrated to assert against `credit_snapshot_payload`, `credit_snapshot_html`, and `/credit-snapshot.html`), removing only strictly openpyxl-specific cell-coordinate / A3-Excel-print assertions.

---

## 6. Verification, Independent Answer Keys & Mandatory Quality Passes

No slice or feature is complete until every gate below runs and exits 0 on the candidate SHA:

1. **Python Quality Gate & Targeted Suite:**
   - `uv run python tools/quality_gate.py --base origin/main` (ruff check, ruff format, complexity `<= 15`, strict mypy, `lint-imports`).
   - `uv run pytest` on `tests/test_repo_rules.py`, `tests/test_credit_snapshot*.py`, `tests/test_deliverables*.py`, `tests/test_package_react_windows.py` — including:
     - **Independent Fidelity Answer Keys:** Northbridge and TransDigm fixtures plus an interim-quarter fixture asserting exact values, units, signs, CS-8 trailing-4Q metrics, D409 computed peer Mid, D410 top-10 cap + Valuation peers separation, D666 `Proposed · to review` propagation, and zero `CP-*` / file-name / hash leakage outside `sources`.
     - **XSS & Escaping Adversarial Tests:** Injecting `</script><script>alert(1)</script>`, `<!--`, `\u2028`, control characters into issuer names, notes, and thesis fields — asserting safe escaping and intact JSON parsing.
     - **Recommendation Parity Tests:** Python `recommendation.py` oracle vs TypeScript `recommendationEngine.ts` across all 25 matrix cells, `< 12` factors, Liquidity=5 / Maturity=5 floor, exact half rounding (`2.5 -> 3`), `< 5` peer names, and limit breach cap at `3 · MW`.
2. **Frontend Gates (`web/`):**
   - `npm --prefix web run gates` (`eslint --max-warnings=0`, `prettier --check`, `tsc --noEmit`, `vitest run --coverage`, `npm audit --omit=dev`, `knip`, `duplication`, `build`, `test:scripts`, `test:file:gates`).
   - Vitest unit + property (`fast-check`) tests covering `recommendationEngine.ts`, `modelEngine.ts` (zero-delta no-op baseline invariance, Base/Downside independence, manual override + Excel TSV paste, missing-account non-fabrication), and `saveFinalizedHtml.ts` (round-trip re-hydration & XSS escaping).
3. **Real-Browser Acceptance Proof (`browser` / Playwright on Candidate Build):**
   - Serve the live connected app on the candidate build, navigate to Deliverables on a real fixture run, verify `<CreditSnapshotReview>` badge, open `/connected/deliverables/<folder>/credit-snapshot.html`, and test at **`1440px`, `1280px`, and `1024px`** with `docs/design/preview/check-render.cjs` (0 sideways scroll, 0 cut text, 0 `< 12px` text, 0 `< 32px` targets, 0 overlapping chart labels, 0 console errors, 0 external network requests).
   - Interactive E2E assertions in real Chrome:
     - Switch all 4 tabs (`Snapshot`, `Model and forecast`, `Valuation and matrix`, `Sources`) + open/close Trace Drawer on KPI, chart, rubric factor, and Model cell.
     - Toggle `Figure | Table` on hero charts.
     - Enter EV Multiple & Equity Value and confirm live `% EV` recalculation.
     - Drag a Base scrubber horizontally (`pointerdown → pointermove > 3px → pointerup`), verify live grid cell highlight, live Model recalculation, and live Snapshot KPI + Leverage Chart update; switch to Downside and confirm Base remains isolated.
     - Double-click a Model cell to type a manual override, verify `fx` Formula Bar shows `Manual override` and `Reset cell` reverts it; paste a 2×2 TSV block and verify cell updates.
     - Click **Save HTML**, write the downloaded `.html` file to a temp path, open it directly via **`file://`**, verify it boots in clean `Reader` mode with zero network/console errors, displays saved thesis, confirmed recommendation, and scrubbed forecast numbers intact, and switches cleanly back to `Edit` mode.
     - Verify `@media print` renders cleanly with interactive controls hidden.
4. **Mandatory Unslop + Impeccable Passes on Rendered Candidate Build:**
   - Run `impeccable detect` on the built snapshot HTML/CSS/TSX (must exit 0, zero findings).
   - Run **Unslop** audit across all 9 checks + **Impeccable** (`critique`, `audit`, `polish`) against actual candidate screenshots across all 4 tabs at `1440px` and `1024px`, fixing every confirmed visual, typographic, contrast, alignment, or spacing defect before pre-merge review.
5. **Pre-Merge Discipline (`AGENTS.md` / `GEMINI.md`):**
   - `confidence-review` and `rewrite-tournament` (post-edit mode on nontrivial changed functions) on the branch diff.
   - Whole-branch pre-merge review (`adversarial-reviewer` / combined PR review set per `2026-11-27-dev-coordinator.md`).
   - Update `VERIFICATION.md` (`< 1,000` lines) with tested candidate SHA, base SHA, commands, browser/viewport proof, and `Not verified:` scope. Merge only on explicit owner instruction.

---

## 7. Known Limitations & Out-of-Scope Boundaries

- **Handoff Statement Captions (G4 / Q2 from `2026-12-03`):** Template lines depending on ruled statement labels (e.g., `EBIT`, `D&A`, `Net receivables`) remain `–` unless the issuer handoff uses a ruled label or names the operand in forecast inputs. Updating `CP-1` LLM prompts to emit additional mappings is separate future work and out of scope here.
- **No Live Bloomberg Terminal Formulas:** Offline HTML cannot call `BDP()`/`BDH()`. Static market fields from the run's pinned RV extract populate peer rows per D384/D409; absent market fields (Bid, Ask, FIGI, Facility ratings) remain clean editable analyst slots in Edit mode.
- **No Server-Side Persistence of Analyst Edits:** Analyst edits live in the downloaded standalone HTML file (`Save HTML`) rather than mutating the immutable completed run folder on the server.
- **No Paid Issuer LLM Calls:** All building, testing, and browser verification run strictly offline on retained fixtures.
- **Desktop Only (`>= 1024px`):** Consistent with `DESIGN.md`, phone viewports (`< 1024px`) are out of scope.
