# Design

Started 2026-11-24 (owner: redesign the frontend design language and system from scratch).
**Status: built (2026-11-25).** Every screen in `docs/design/screen-map.md` is rebuilt in this
language and merged on `claude/exciting-albattani-v1zoug`; what is left for the owner's own check
is listed in `VERIFICATION.md` (2026-11-25 entry). Product, personas and the insight map are in
`PRODUCT.md`.

This file is the design authority. It replaced `docs/design/design-system.md` (v0.8) and
`docs/design/brand-tokens.md` (removed). `design-system.md` stays as the token register only:
twelve test files and `web/scripts/kit-chrome.mjs` parse its tables, which carry the values below.
Where its remaining prose disagrees with this file, this file wins.

## Redo review (owner, 2026-11-30)

`docs/rulings/2026-11-30-redo-review.md` replaces the lines of this file listed in its table
"What it replaces", and
`docs/superpowers/specs/2026-11-30-redo-redesign.md` is the design in force for what it covers.
Until each screen is rebuilt under the plan, the lines below describe what is built, except the
Shell line and the depth rule in the Shape line under "Tokens": both are rules, not all built
yet. In short:

- **Shell:** a left panel that collapses and a slim top bar, not one top bar of areas.
- **Form:** a donut is allowed for the parts of one whole in one period; the "Not: Pie or donut"
  cell below stands for trends, rankings and comparisons.
- **Notation:** periods read `FY24`, `Q3-24`, `LTM Q3-24`, `Sep-24`; figures are rounded for
  display; changes read `YoY`, `QoQ`, `bps`. The written value is in the trace drawer.
- **Gaps and basis:** a missing value is `–`; explanation, limitation and basis are in the source
  pane, signalled by the icon's four states, not inline, with two exceptions (C-D3-5b): a tile's
  caption draws `period · basis tag` (§1.7); and a figure whose basis is a different measure is
  labelled inline, as such — Financial foundation's ladder first level "EBITDA (Reported)", or a
  figure tagged "Reported" or "Adjusted" (owner, 2026-12-01: "labelled as such"; C-D3-3).
- **Colour:** blue and red for qualitative opposites; in models and Forecast a positive figure is
  `pastel-blue-ink` and a negative figure red (O-25 revised, owner via lead coordinator, 2026-12-02); green and red for a number that moved elsewhere; a warm and a hot dot beside the
  figure (G-3), never a tint; red on the source icon for a gap.
- **Type and spacing:** figures in the text face with tabular numerals, not Geist Mono; the
  spacing standard of the specification's §1.4.
- **Motion:** one draw-in when a figure or tile first appears and a cross-fade when one view gives
  way to another, none under reduced motion, beside the live-run motion below.
  **Front page exception** (owner, D1057, D1060 and D1070;
  `docs/rulings/2026-12-14-front-page-and-invite-passcodes.md`): the signed-out front page at
  `/sign-in`, and no other page, has a dark ground whatever theme is chosen, a continuously moving
  dot field, scroll-driven changes between its diagrams, and a sweep of at most 1.1 s into the
  Workspace on sign-in. Under reduced motion, or where WebGL2 is not available, every figure is
  still and the sweep is skipped. The dot field is the project's own component; no package is
  added for it. The exception does not reach the Workspace, any signed-in page, a report or an export.

  The front page is its own build and cannot load the Workspace's theme file, so its colours sit in
  one file of its own, `web/src/front/theme.css`, and a test holds the file to this table both ways:

  | Token | Hex | Use |
  | :--- | :--- | :--- |
  | `--navy` | `#040713` | ground |
  | `--ink` | `#f3f7ff` | text |
  | `--soft` | `#b4c3e2` | secondary text |
  | `--dot` | `#73adff` | symbol and dots |
  | `--blue` | `#2563eb` | primary button |
  | `--scrollbar-thumb` | `#2b406f` | scroll bar |
  | `--focus` | `#8fbdff` | focus outline |
  | `--field-border` | `#5a6f9c` | field border |
  | `--field` | `#0a1330` | field ground |
  | `--alert` | `#ffb4b4` | message line |
  | `--blue-hover` | `#2f6bf0` | primary button on hover |
  | `--on-blue` | `#ffffff` | text on the primary button |

- **Layout:** each module page has fixed slots whatever its handoff holds.

The design grill (owner, 2026-12-01) amends that ruling and that specification:
`docs/superpowers/design-grill/01-ruling-design-grill.md` (G-1 to G-31), with the specification's
text changes in `docs/superpowers/design-grill/02-spec-amendments.md`. In this file it changes
"Component sources" (G-2), "Tokens" (G-27 themes and pastel set; G-18 small text), and the
Figures, Shape and Shell lines under "Tokens" (G-10, G-27, G-18).

## What carries over

Only the logo symbol (`web/public/symbol.svg`, `src/deploy_vii/assets/brand/`). Colours, type
families, radii, shadows, layouts, chart palette and component styling are all open.

## Why the current design fails (evidence)

- **One layout for every module.** `web/src/pages/connected/report/Modules.tsx` draws each of
  25 modules in one fixed order: findings, confidence, metric grid, figures, charts,
  limitations, records. Only CP-2A, CP-2E and CP-3 have a figure of their own.
- **One chart for every shape.** `pages/connected/visuals/charts.tsx` picks the chart from
  `descriptor.kind` alone; with no kind it is a trend or column chart. On CP-1, five of seven
  charts were the same blue three-period column chart (`.impeccable/critique/2026-11-16T05-13-06Z…`).
- **One container for every block.** Nearly every section uses the same `card` class
  (`pages/connected/layout.tsx`), so the page has no hierarchy.
- **Records swamp findings.** Thirteen tables follow Limitations on CP-1, about 32 screens.
- **No continuity.** Three font systems and three token sets across the connected app, the
  older static library and the HTML Model.

## Evidence base

Real module output reviewed for the information architecture (TransDigm, FY2024, as of
2024-09-30; outdated evidence, used for shape and scope only):

- `tests/fixtures/live_2026_11_15/earnings_update-CP-1-draft3-accepted.md` — a complete
  accepted CP-1 handoff.
- `tests/fixtures/tdg_sol_high_2026_11_13/` — CP-1 tables, CP-2G forecast JSON, CP-2A scenarios.
- `reviews/2026-11-12-module-output-adversarial/latest-run-tdg-proof-snapshot-opus-002.md` —
  section headings and quoted values for all 13 delivered modules of a Full run.
- No real handoff is retained for CP-1D, CP-2D, CP-2H, CP-3C, CP-3D, CP-4C or CP-L10; their
  screens are specified from the contract only and need proof on a real run.

The mockups mix figures from these runs to exercise the layout. They are illustrations of
form, not a delivered report.

## Information architecture

Unchanged at the top: Library → issuer report (Overview, Changes, Modules, Forecast, Evidence,
Calendar) and Run start → Run activity. Changed inside:

1. **Overview is the decision page.** The call (CP-6 stance, else CP-3, else CP-2), confidence
   and evidence clearance sit in the header; the bottom line is the largest text; each finding
   sits beside its own evidence visual; "what this run could not do" is a first-class block.
2. **Modules are grouped by the reader's question, not listed by code.** Five stages, also the
   run pipeline: Sources (CP-0) · Financials (CP-1, 1B, 1C, 1D, MODEL) · Credit (CP-1A, DR, 2,
   2A, 2D, 2E, 2G, 2H) · Structure and market (CP-3, 3C, 3D, 4, 4C) · Validation and decision
   (CP-5, 6, 8). The same pipeline component shows the live run on Run activity and the finished
   run on the report.
3. **Each module page leads with its own visual** (PRODUCT.md § Modules), then findings.
   Statements, registers and calculations sit behind one disclosure per module.
4. **Evidence keeps all machinery**; every other page has one trace control per paragraph, row
   or figure.

Module codes (CP-…) in this file and in `PRODUCT.md` are the documents' own references. The
interface draws none, anywhere a reader sees or hears, including Evidence, the trace drawer and the
PDF export: modules are shown by name, and a known module with no name reads "Unnamed module"
(owner, 2026-11-25: "remove module IDs" and "remove module IDs from evidence and trace drawer
too"). Only exact methodology codes are renamed; other "CP-…" words in module-written text
("CP-backed") are drawn as written. Codes remain in URLs, data keys and stored file names (the
"Recorded file hashes" list on Evidence › Record still shows `instructions/CP-*.md` as stored).

## Choosing the form

The form is chosen from the data's shape and the question, never from a default.

| Data shape | Question | Form | Not |
|---|---|---|---|
| One measure, two periods | Did it move, which way | Paired figure with delta, slope or dumbbell (Coverage Overlaid trends: overlay line chart, `2026-12-16-coverage/F-1`) | Column or line chart |
| One measure, three or more periods | What is the trend | Line; columns only for flows | Three-bar column chart per measure |
| Value against a limit | How much room | Bullet with the limit marked | Bare number |
| Reported and adjusted, or as-reported and pro forma | What is the real level | One axis, both marks, the gap labelled | Two separate tiles |
| Steps from A to B | What explains the difference | Waterfall | Table of add-backs alone |
| Amounts by date | When is the cliff | Wall on a true time axis | Category columns with equal spacing |
| Parts of a ranked whole | Who is ahead of whom | Proportional stack in rank order | Pie or donut |
| Few cases, several measures | Which case breaks | Small multiples on one scale | One grouped chart per measure |
| Issuer against peers | Where does it sit | Range strip with the issuer marked | Peer table alone |
| Dated events | What is coming | Timeline on one axis | Table sorted by date |
| Relationships | What depends on what | Node map with a table fallback | Prose |
| Module × status | Can it run, did it run | Matrix or pipeline | Paragraph |
| Missing, blocked, not supplied | What is not known | The designed gap state, in place | Zero, blank, or a hidden block |

Rules: label the basis once (reported, as defined, pro forma); direct-label series; a figure's
title is its plain subject ("Liquidity bridge", "Net leverage by case"), never a reading the page
assembles; the reading is the figure's text alternative and table view; every figure has a table
view and a trace control; a chart with fewer than three marks is a figure, not a chart; periods
the page cannot put in time order are drawn as stated, with no connecting line, and the page says
so.

- **Dates and periods always on the X-axis (owner standing rule, 2026-11-29):** Any chart displaying
  dates or periods (maturity years, fiscal/LTM/forecast periods, dated events) MUST always place
  those dates/periods chronologically on the horizontal X-axis (oldest on the left, matching
  [docs/design/design-system.md](docs/design/design-system.md); never vertically on the Y-axis).
  When a container is too narrow to fit all slots at readable label size (`>= 11.5 px`), expand the
  SVG width and scroll horizontally inside a keyboard-focusable named `scrollRegion`
  (`overflow-x-auto` inside a `min-w-0` parent).

## Component sources

The owner's references (2026-11-24) and what is taken from each. Everything is self-hosted to
satisfy the content security policy.

| Need | Source to adapt |
|---|---|
| Base controls, badges, inputs, tables, menus | Untitled UI React (already vendored under `web/src/components`), ui-sdk menu patterns |
| Application shell | shadcnblocks application shell (inset sidebar with secondary navigation; top navigation) |
| Stat rows, chart cards, chart groups | shadcnblocks dashboard, chart card, chart group |
| Overview composition | React Bits Pro bento grid; shadcnblocks bento |
| Module and run pipeline | React Bits Pro pipeline |
| Dates and run history | shadcnblocks timeline |
| The components named in the owner's design notes (G-2) and Research Notes references (R-G2) | The 21st.dev pages listed below. Re-style to tokens and read the licence. The Research Notes extension adds no packages. |

### 21st.dev pages (G-2)

G-2 of `docs/superpowers/design-grill/01-ruling-design-grill.md` adds 21st.dev to the sources,
limited to the components named in the owner's design notes. The notes are not in the
repository. The table is the union of their two committed copies, each URL once: the Pages table
of `docs/superpowers/design-grill/declared-inputs-21st.md` (fetched 2026-12-01; the licence is
the one the page showed) and the list in `docs/work-pc/design-grill-pack.md`
(work-PC pages, not fetched; licence not read). The original allowlist and the R-G2 additions
below define which 21st.dev pages may be used.

- Each component is re-styled to the tokens of this file; its licence is read before use; a new
  package needs a decision record.
- `@base-ui/react` and every other dependency a page lists is not added.
- The "For" column is the coordinator's reading for the fetched pages and the brief's grouping
  for the work-PC pages; each session's brief stays the authority for where a component is used. The
  rules of use are in those two files: no 21st.dev code is copied; a page whose licence shows
  "unknown" or "no-license", or could not be read, is used for its look only, and the PR body
  names the URL and the licence as shown; a work-PC page is read live and its licence checked
  before use.

| URL | For | Licence as shown |
|---|---|---|
| `https://21st.dev/@aadixc0de/components/keyboard-shortcuts` | S1 search (G-31) | mit |
| `https://21st.dev/@amankaushik481/components/treemap-chart` | S6 later chart | MIT |
| `https://21st.dev/@andrewlu0/components/filters` | S6 filters (G-24) | mit |
| `https://21st.dev/@anubra266/components/tabs-component` | S2 page tabs (G-10) | unknown |
| `https://21st.dev/@arihantcodes_1f7b8c4d/components/status-badge` | S3 status badge (G-17) | unknown |
| `https://21st.dev/@balick/components/segmented-control` | S2 card toggle (G-10) | MIT |
| `https://21st.dev/@designali-in/components/gauge/gauge` | S2 gauge (G-9) | not available (the page returned 404) |
| `https://21st.dev/@educalvolpz/components/ai-tool-call` | S2 findings icon (G-4) | mit |
| `https://21st.dev/@ephraimduncan/components/stats-cards-with-links` | S2 metric tile (G-15) | unknown |
| `https://21st.dev/@hero_ui/components/heroui-table` | S2 table shape (G-11, G-31) | mit |
| `https://21st.dev/@jolbol1/components/select` | S2 select (G-31) | mit |
| `https://21st.dev/@nyxbui/components/timeline` | S2 timeline (G-31) | mit |
| `https://21st.dev/@paceui/components/tanstack-charts-bump-ranking` | reference only | no-license |
| `https://21st.dev/@paceui/components/tanstack-charts-force-directed-network` | S6 later chart | MIT |
| `https://21st.dev/@paceui/components/tanstack-charts-parallel-coordinates` | S6 chart (G-24) | no-license |
| `https://21st.dev/@paceui/components/tanstack-charts-pinned-nested-chart-tooltip` | S6 tooltip (G-24) | no-license |
| `https://21st.dev/@ravikatiyar162/components/stats-widget` | reference | unknown |
| `https://21st.dev/@ruixen.ui/components/flexi-filter-table` | S5 filters | unknown |
| `https://21st.dev/@sean0205/components/navigation-menu` | S3 jump menu (G-31) | mit |
| `https://21st.dev/@sean0205/components/statistics-card-2` | reference | mit |
| `https://21st.dev/@sean0205/components/toggle-group-1/size` | S2 period/case chips (G-10, G-28) | mit |
| `https://21st.dev/@serafimcloud/components/badge-delta` | S2 delta badge (G-7) | mit |
| `https://21st.dev/@shadcnspace/components/apple-dock` | S2 source icon look (G-31) | unknown |
| `https://21st.dev/@shadcnspace/components/statistics-02` | reference | MIT |
| `https://21st.dev/@starc007/components/bump-chart` | reference | MIT |
| `https://21st.dev/@wensity/components/data-table` | reference | mit |
| `https://21st.dev/community/icons?icon=1912e0b9-9315-4d45-ac87-c1f564069654` | S2 diamond icon (G-8, G-18) | per set, not shown for this icon |
| `https://21st.dev/@vamsiy78/components/animated-beam` | Work PC: landing and login (the module pipeline) | not read |
| `https://21st.dev/@abushaidislam7/components/animated-beam-integration` | Work PC: landing and login | not read |
| `https://21st.dev/@wrapcoders/components/data-connector-showcase` | Work PC: landing and login | not read |
| `https://21st.dev/@designali-in/components/gradient-wave` | Work PC: landing and login | not read |
| `https://21st.dev/@carolinaraulino/components/grid-pulse` | Work PC: landing and login | not read |
| `https://21st.dev/@ravikatiyar162/components/floating-icons-hero-section` | Work PC: landing and login | not read |
| `https://21st.dev/@clevision/components/provably` | Work PC: landing and login | not read |
| `https://21st.dev/@jatin-yadav05/components/premium-verification-widget` | Work PC: landing and login (a how-it-works intro) | not read |
| `https://21st.dev/@preetsuthar17/components/messaging-people-list` | Work PC: Signal | not read |
| `https://21st.dev/@kokonutd/components/use-tags` | Work PC: Signal | not read |
| `https://21st.dev/@ephraimduncan/components/onboarding-05` | Work PC: Signal | not read |
| `https://21st.dev/@clevision/components/shadcn-studio-timeline-component-05` | Work PC: Signal | not read |
| `https://21st.dev/@sean0205/components/c-input-group-32` | Work PC: Signal | not read |
| `https://21st.dev/@serafimcloud/components/alert-badge` | Work PC: Signal | not read |
| `https://21st.dev/community/bookmarks/components?preview=%2F%40wrapcoders%2Fcomponents%2Fcreator-community-arc` | Work PC: Signal | not read |
| `https://21st.dev/@isaiahbjork/components/spark-table` | Work PC: marked "unclear" by the owner; used only if the stage 5 spec names a place for it | not read |

#### Research Notes references (R-G2)

Research Notes adapts these MIT pages from the original G-2 table for tool calls, controls, evidence
tables, the timeline and shortcut help. The approved galleries in the project instructions also
apply, including `shadcnstudio.com`, `shadcnuikit.com`, `shadcnblocks.com` and
`untitledui.com/react/components`. [R-G2](docs/rulings/ACTIVE-POLICY.md#other-revision-3-amendments)

- [ai-tool-call](https://21st.dev/@educalvolpz/components/ai-tool-call)
- [segmented-control](https://21st.dev/@balick/components/segmented-control)
- [toggle-group-1/size](https://21st.dev/@sean0205/components/toggle-group-1/size)
- [badge-delta](https://21st.dev/@serafimcloud/components/badge-delta)
- [heroui-table](https://21st.dev/@hero_ui/components/heroui-table)
- [timeline](https://21st.dev/@nyxbui/components/timeline)
- [keyboard-shortcuts](https://21st.dev/@aadixc0de/components/keyboard-shortcuts)

R-G2 authorizes up to four additional MIT-licensed 21st.dev AI Prompt Input or Chat Bubble
references. Record the exact URL, verified licence and upstream commit date here before using one.
Use these as visual references, re-style them to the project's tokens, copy zero code and add zero
npm packages. The following two references were verified for the composer and message list.

| 21st.dev page | Visual use | Upstream component revision (UTC) | Licence at revision |
| --- | --- | --- | --- |
| [Prompt Input with actions](https://21st.dev/@ibelick/components/prompt-input/with-actions) | Composer input and attachment/action placement | [2025-11-17](https://github.com/ibelick/prompt-kit/commit/cbff9b428ec491e411ad20bd5f57e000567a807f) | [MIT](https://github.com/ibelick/prompt-kit/blob/cbff9b428ec491e411ad20bd5f57e000567a807f/LICENCE.md) |
| [Chat Bubble](https://21st.dev/@jakobhoeg/components/chat-bubble) | User and model message hierarchy and message actions | [2025-01-10](https://github.com/jakobhoeg/shadcn-chat/commit/b2fefb8bcd140289b3a0033970057eef9216ee14) | [MIT](https://github.com/jakobhoeg/shadcn-chat/blob/b2fefb8bcd140289b3a0033970057eef9216ee14/LICENSE) |

## Direction (owner, 2026-11-24)

"B for overview and overall look and card shape and layout, but not in dark. C for modules and
forecast + colours." ("but not in dark" is amended by G-27: the app has Light, Dark and Dim
themes; see "Tokens".) Of the three candidates (A · Brief, B · Signal, C · Desk):

- **Look, shell, card shape, layout: B, in a light theme.** Top-bar shell with a centred command
  field; a 12-column bento where tile area encodes importance and each tile states one fact
  with one visual; the module pipeline drawn as a node graph.
- **Colour: C.** Neutral zinc ground, blue primary, plum secondary, orange signal. Owner,
  2026-11-25: accent changed from teal to blue.
- **Modules and Forecast: C's working patterns** inside B's shell and tile shape: a stats strip
  divided by hairlines, tabbed chart groups, tables with inline proportional bars, small-multiple
  strips, stepper tables, mono numerals.
- A is not used.

## Colour as signal in charts, tables and visuals (owner, 2026-11-26)

Owner, verbatim: "you may use colours other blue, white and black for charts, tables and visuals.
because colour is a signal and consider spark lines, heatmaps etc for the relevant parts on the
mock up. this applies across the app."

This lifts, for charts, tables and visuals across the app, the lines below that say no green or
teal is left, that orange is the only signal colour, and that there is one blue everywhere. The
interface chrome (shell, controls, links, focus) stays blue on zinc. What follows is the
recording session's proposal (the better/worse table below has the owner's approval; the share
of a limit used scale is defined but not built, because a share is outside Coverage's ruled
arithmetic), first drawn in `docs/design/mockups/coverage-analytics.html`; the
token tables and `docs/design/design-system.md` are unchanged until a build adopts it, because
tests parse them.

- **One scale per meaning, never reused.** Position in a cohort: sequential blue. Signed
  difference: diverging, blue for a decrease through white to orange for an increase. Amount:
  sequential amber. Share of a limit used: sequential green through amber to red.
- **Categories** (sector, issuer, seniority): blue `#1D4ED8`, orange `#EA580C`, teal `#0F766E`,
  purple `#7E22CE`, amber `#B45309`, rose `#BE123C`, green `#15803D`, slate `#475569`.
- Colour is never the only signal: a glyph, word, shape or direct label carries it too. Text on a
  tint holds 4.5:1.
- Sparklines belong in any table cell that has a period series; heat tints in any grid of one
  measure across two dimensions.
- **Better and worse** (owner, 2026-11-26: asked "May colour say better or worse where a
  measure's direction is clear?", answered "Yes, allow it"). Where the table below gives a
  direction, a difference or a position is coloured green `#15803D` for better and red-orange
  `#C2410C` for worse, with the word in the legend. Where it gives none, the mark is grey with its
  up or down glyph. The table is the recording session's wording; the owner approved it on 2026-11-26
  ("approved otherwise"). In data visuals this replaces "better is blue"; red for failures and invalid input stays `#DC2626`.

| Measure | Better when |
|---|---|
| Total debt / EBITDA, secured debt / EBITDA (Secured lev; `2026-12-16-design-grill-2/F-7`), net debt / EBITDA (zero or positive multiples only; C-D5-2 (c), owner, 2026-12-02) | lower |
| EBITDA / cash interest | higher |
| Undrawn committed facilities, committed resources | higher |
| Revenue, adjusted EBITDA | higher |
| Covenant and trigger headroom | higher |
| EBITDA margin (O-10, owner via lead coordinator, 2026-12-02) | higher |
| Added interest from a rate shock (O-10, owner via lead coordinator, 2026-12-02) | lower |
| Gross debt (S2 item A and C-D6, coordinator, 2026-12-02) | lower |
| Cash (owner, 2026-11-27, answering the colour session's question card: "Keep cash neutral", holding the 2026-11-16 rule that cash carries no judgement); debt maturing; yield; any measure not listed; a negative multiple | no direction: never coloured better or worse |

The delta badge (`tone()`) and Coverage's Trend filter (`changeTrend`) both follow this table.

The keys and fields each row covers, and the endpoint rule, are in the spec's §1.9.2
(`docs/superpowers/specs/2026-11-30-redo-redesign.md`, "The direction rule").

The analyst mark on the Library is the existing gray `sm` `Badge`: its outline is the badge's own
ring, "dashed" is a neutral dashed border that never takes the gap colours, and the note symbol is
the `MessageSquare01` icon.

## Tokens

Three themes (G-27; owner, 2026-12-01): Light, Dark and Dim. Dim is a warm mid-grey ground with
off-white text and muted pastels. The default is Light, at first paint too (owner, 2026-12-08: with no valid stored
choice the app is Light; a stored `system` follows `prefers-color-scheme`, Light or Dark). The switch is in the account menu (System,
Light, Dark, Dim). The choice is kept per browser in `localStorage` under `credit-os:theme`
(`system`, `light`, `dark` or `dim`; absent or unknown means `light`) and is applied as
`data-theme="light|dark|dim"` on `<html>` before the page first draws
(`web/public/assets/theme-init.js`). The printable report paper stays Light in every theme.

Implemented in `web/src/styles/theme.css` under the existing token names, so every screen takes
the values of the theme in force: Light in `@theme`, Dark and Dim in `:root[data-theme="dark"]`
and `:root[data-theme="dim"]`. The per-token register that tests parse is
`docs/design/design-system.md` (tables only; its prose describes the previous design and is
superseded by this file). Its "Theme values" table holds the Light, Dark and Dim value of every
themed token; the tables below give the Light values only. Every Dark and Dim value, every
pastel value, the depth values under "Shape", the bento sizes and the Light values of
`text-tertiary`, `text-small-strong` and `text-disabled` are **approved** (O-19, 2026-12-02), as
built. Dark and Dim chart series are raised to at least 3:1 against `surface-card` (WCAG 1.4.11);
Light is unchanged. The values live in the register's "Theme values" table.

| Role | Token | Light value |
|---|---|---|
| Page ground | `surface-canvas` | `#FAFAFA` |
| Tile surface | `surface-card` | `#FFFFFF` |
| Well, inset surface | `surface-subtle` | `#F4F4F5` |
| Selected, accent tint | `surface-selected`, `action-subtle` | `#EFF6FF` |
| Inverse | `surface-inverse` | `#0A0A0A` |
| Raised card | `surface-raised` | `#FFFFFF`: equal to the tile surface in Light, one step lighter than it in Dark and Dim |
| Hairline | `border-subtle`, `border-hairline` | `#E4E4E7` |
| Strong divider | `border-container` | `#D4D4D8` |
| Control edge | `border-control` | `#71717A` |
| Ink | `text-primary` | `#0A0A0A` |
| Secondary text | `text-secondary` | `#52525B` |
| Label text | `text-tertiary` | `#27272A` |
| Small text, 14 px and under, not disabled | `text-small-strong` | `#27272A` |
| Disabled | `text-disabled` | `#686872` |
| Connector | `connector` | `#A1A1AA` |
| Accent, link, focus | `action`, `text-link`, `focus` | blue `#1D4ED8` |
| Accent hover, pressed | `action-hover`, `action-pressed` | `#1E40AF`, `#1E3A8A` |
| Accent tint edge | `action-subtle-hover` | `#DBEAFE` |
| Focus on dark | `focus-inverse` | `#93C5FD` |
| Gap edge, gap text | `border-gap`, `gap-text` | `#8E8E96`, `#52525B` |

Blue scale (`brand-50` to `brand-950`): `#EFF6FF`, `#DBEAFE`, `#BFDBFE`, `#93C5FD`, `#60A5FA`,
`#3B82F6`, `#2563EB`, `#1D4ED8`, `#1E40AF`, `#1E3A8A`, `#172554`. The accent, link and focus
colour is step 700, hover 800, pressed 900, the tint 50. Owner, 2026-11-25: accent changed from
teal to blue; no step was adjusted from the starting scale.

**Pastel set** (G-27; specification §1.8, names and roles frozen in §1.9.1). One set across the
three themes, nine roles, each a fill and an ink: `pastel-<role>-fill` and `pastel-<role>-ink`.
The values per theme are in the register's "Theme values" table.

| Role | Means | Never means |
|---|---|---|
| `green` | better; OW; Attractive; High confidence; Passed | a category |
| `green-soft` | modest OW | — |
| `grey` | no direction; MW; Fair; a source-only icon; a Minor count | — |
| `red-soft` | modest UW | — |
| `red` | worse; UW; Expensive; hot; a gap; Low or "Needs work" confidence; Blocked; a Critical count | — |
| `amber` | warm; a limitation or adjustment; "Requires more work"; Unclear; Medium confidence; Restricted; a Material count | — |
| `blue` | the supporting side of a qualitative pair; a basis note; a positive signed figure in models and Forecast; links, the focus ring and the current-tab underline (O-25 revised) | a primary action |
| `violet`, `teal` | categories only (structure links, chart categories); approved (O-19, 2026-12-02) | better or worse |

- Five existing names are aliases, so old call sites follow the themes: `trace-gap` and
  `worse-mark` are `pastel-red-ink`, `trace-limitation` is `pastel-amber-ink`, `trace-note` is
  `pastel-blue-ink`, `better-mark` is `pastel-green-ink`. New code uses the pastel names.
- Every ink on its own fill, and every ink and text token on `surface-card`, `surface-raised`
  and `surface-subtle`, holds 4.5:1 in all three themes (`web/src/styles/theme.test.ts`).
- Signature blue (`action`, `#1D4ED8` in every theme) is for primary actions only (O-25 revised,
  owner via lead coordinator, 2026-12-02). Links, the focus ring, the current-tab underline and
  positive figures in models and Forecast use `pastel-blue-ink`; the focus ring keeps at least 3:1
  against every ground in each theme.

| Status | Text | Fill | Edge | Mark | Used for |
|---|---|---|---|---|---|
| Success | `#1E40AF` | `#EFF6FF` | `#BFDBFE` | `#1D4ED8` | Delivered, better |
| Warning (signal) | `#9A3412` | `#FFF7ED` | `#FED7AA` | `#EA580C` | Worse, pro forma, blocked, not tested |
| Error | `#991B1B` | `#FEF2F2` | `#FECACA` | `#DC2626` | A failed run, an invalid field, or a limit the service will refuse at run start; hover `#7F1D1D` |
| Info | `#334155` | `#E9EEF4` | `#CBD5E1` | `#475569` | Notes, the counter-argument surface |

| Chart series | Value | Use |
|---|---|---|
| 1 | `#1D4ED8` | Primary (current period, secured): the accent blue |
| 2 | `#341B55` | Secondary: plum |
| 3 | `#8E8E96` | Prior period |
| 4 | `#EA580C` | Signal: worse, pro forma, shortfall |
| 5 | `#6D4BB5` | Fifth series: violet, the lighter relation of series 2; long-dashed (12 4) |
| 6 | `#4F93F7` | Sixth series: light blue, the lighter relation of series 1 |
| Other | `#71717A` | Remainder |

Series 1 is the accent itself (6.70:1 on white). The first three series each reach 3:1 on white
and stay 2:1 apart in greyscale (`chart-lightness.test.ts`): 2.19 between 1 and 2, 2.06 between
1 and 3, 4.51 between 2 and 3. That fixes series 2 at a relative luminance of 0.028 or less.
Decisions the blue accent forced (2026-11-25):

- **Info is slate, not blue.** A navy-blue Info would read as the accent, so notes and the
  counter-argument surface are a cool grey with dark slate text. Its fill is a step deeper than
  the accent tint and the well, so the surface is told apart by lightness as well as hue.
- **Series 2 is plum, not navy.** Navy beside a blue primary differs in lightness only. Plum
  differs in hue from blue (1) and from grey (3). Series 5 and 6 are the lighter relations of 2
  and 1, as steel blue and light teal were before. Series 4 and 5 and series 5 and 6 differ in
  lightness as well as hue (1.78 and 2.06); series 3 and 4 are unchanged and differ mainly in hue
  (1.09). Series 1 and 5 are close in lightness, so a chart that draws both relies on the dash,
  marker and direct label. The November 27 ruling governs colour in data visuals.
- **Success and the accent are the same blue**, as they were the same teal: the Success shape
  (a filled circle) and its word carry the meaning.
- **One blue everywhere** (owner, 2026-11-25: "change the green used throughout to blue" and
  "change those greens to blue too"): the HTML Model, the Signal page and the Teams card
  positives use the same blue as the app. Chart series 5 is long-dashed (12 4).

Small text (14 px and under) is near-black (G-18; specification §1.4): it uses `text-primary` or
`text-small-strong`, unless it is disabled, and nothing is drawn below 12 px. `text-tertiary`
(labels, captions, column headers) has the value of `text-small-strong` in each theme, so
existing call sites follow. Tooltip supporting text is `#D4D4D8`.

- Delivered status uses blue. Where the approved direction table establishes better or worse,
  show the direction glyph and word with green `#15803D` for better or red-orange `#C2410C` for worse. Signal colour never
  appears without a word or icon. Red is kept for failures, invalid input and a refusal at run
  start, never for a finding.
- **Gaps (`OD-03`, 2026-11-28):** Hatched absence boxes and `"This page could not read..."` error
  scaffolds are retired for all clean-sheet screens in favor of consequential-limitation grammar:
  omit irrelevant unavailable panels, place concise inline limitations beside affected judgements,
  preserve true time-series gaps without interpolating or inventing values, and keep reader words
  only (no `"handoff"`, register, id or file name outside Evidence; a lead does not say `"the module"`,
  and a module-written word such as `"n.m."` or `"—"` is drawn as written). Legacy `web/src/styles/theme.css`
  and `docs/design/design-system.md` tokens remain quarantined strictly for not-yet-rebuilt screens
  (`S02`–`S59`) during screen-by-screen cutover; only `web/public/symbol.svg` carries over visually.
- **Type:** Geist 400/500/600 for text and headings; Geist Mono 400/500 with tabular numerals for
  figures, codes and axis labels. Ramp (size / line): display 44/48, h1 32/38, h2 24/30,
  h3 20/28, h4 18/26, lead 18/28, body 15/24, small 14/22, caption 12/16, metric 36/40,
  mono 13/20. Overview headline figures are h1 mono; only the bottom line is metric or display
  size (owner, 2026-11-25).
- **Figures:** every figure head reads title, Figure | Table switch, trace control last; a tile's
  caption sits under its title, never above it. A page longer than three screens names its parts
  once under its title (owner, 2026-11-25). The Figure | Table switch takes the segmented style
  (G-10; specification §1.7.4): 32 px tall, radius 8 px, the track `surface-subtle`, the current
  segment `surface-card` with a hairline, no dot. Under `ICS-10` (`docs/rulings/2026-12-14-interactive-html-credit-snapshot.md`), the standalone Credit Snapshot HTML deliverable keeps `Figure | Table` switches in Edit mode only and omits them in Reader mode and `@media print`; connected-app issuer library pages are unchanged.
- **Money units** (owner, 2026-11-26; `docs/rulings/2026-11-26-money-unit-symbols.md`): a money
  unit is drawn as the currency's en-US symbol, `$m`, `£m`, `€m`, `CA$m`, `¥m`, or its code where
  it has none (`CHFm`); a figure reads `$1,250m`, `CHF 300m` (a figure the page keeps as written
  keeps its digits ungrouped). Only where text is drawn (`moneyUnits.ts`): stored units stay
  `USD millions` / `US$m`. Module prose ("All amounts USD millions unless stated"), Evidence and the
  trace drawer keep the written unit; the Model page keeps `US$m`.
- **Shape:** 12-column grid, 16 px gap. Radius: tile 20 (`radius-lg`), 12 (`radius-md`), wells and
  controls 8 (`radius-sm`), chips 6 (`radius-xs`). One-pixel hairlines. Depth follows the theme
  (G-27; specification §1.8; values approved, O-19, 2026-12-02). Light: a card carries the hairline and
  a soft two-layer shadow, `shadow-card`
  (`0 1px 2px rgb(0 0 0 / 0.04), 0 4px 12px rgb(0 0 0 / 0.05)`); a clickable card lifts 1 px on
  hover with `shadow-card-hover`, and does not lift under reduced motion. Dark and Dim: no card
  carries a shadow; a raised card uses `surface-raised`, one step lighter than `surface-card`.
  Floating menus and tooltips use `shadow-2`. Buttons carry no shadow (G-18).
- **Shell** (specification §2; G-18): a left panel and a slim top bar. The panel is a 56 px rail
  with the logo symbol at its top (icon only), then icons for Coverage, Library, Signal, Runs, in
  that order. It opens to 240 px on hover or keyboard focus, showing "Credit OS" beside the logo
  and labels beside the icons, and can be pinned (kept per browser). At its foot: Account &
  settings, Help, the account menu (theme: System, Light, Dark, Dim; display density; sign out)
  and, for an admin, Admin. The current area has the blue accent tint. The top bar holds search
  (`⌘K`), Start run and Notifications with an unread count, and no area links. Start run is the
  one primary action, in the top bar on every screen except Run start and a read-only preview
  (owner, 2026-11-25). The panel is one landmark, each item reachable by Tab, its open state
  announced; the skip link still reaches the content.
- **Motion** (owner, 2026-11-25; amended 2026-12-11, "motion permitted", and 2026-12-12, D639 and D643; amended 2026-12-13, D819): loops are for live run
  state only: a slow dash along the path into a running module (and along delivered edges on a
  finished report), and a pulse on the Running mark. Script motion is allowed through Motion and
  Animate UI: layout and exit animations may use a spring bounded at 0.5 s (D819), settled within 500 ms;
  every other state change is a one-off transition of at most 200 ms (design-system.md §Motion).
  Numerals never animate; a container holding them may move or fade as a whole. Under reduced
  motion nothing moves or fades: the
  path is a solid accent line, the running node keeps a doubled accent outline, and the page states
  when the service last answered.
  The loop and 200 ms limits do not apply to the signed-out front page at `/sign-in`, which has its
  own rule: the Front page exception under Motion above.
- **Trace control:** one icon button, the same everywhere, per paragraph, row or figure: 32 px.
  Every other control is at least 32 px wide and tall. Under `ICS-10` (`docs/rulings/2026-12-14-interactive-html-credit-snapshot.md`), in both Snapshot delivery modes, trace controls and the `Trace key` legend sit in Edit mode and are omitted in Reader mode and `@media print`; connected-app issuer library pages are unchanged.
- **Desktop only** (owner, 2026-11-25: "no phone screen related work, app is only desktop"):
  supported widths are 1024 px and wider, checked at 1024, 1280, 1360 and 1440 (R-F10). The earlier phone rules
  (a 44 px touch area, the `max-[480px]` styles, the 390 and 768 widths) are superseded; phone
  styles already in code are left in place and not maintained.

## Migration

The current system is pinned by tests and gates that the implementation change must update
together: `web/src/styles/theme.css` and `theme.test.ts`; `chart-lightness.test.ts`;
`web/scripts/classes.mjs` and `kit-chrome.mjs`; the `*.designReference.test.tsx`,
`*.design.test.tsx` and `*finalAudit*.test.tsx` files; `tests/test_brand_tokens.py` for the
HTML Model. A presentation change needs a fidelity check recorded in VERIFICATION.md.

A screen is checked in a real browser before it is reported done:
`docs/design/preview/check-render.cjs` renders it with `--widths 1440,1360,1280,1024` and fails on
sideways scroll, unnamed scroll boxes, cut text, small targets, text under 12 px and overlapping
chart labels (`docs/design/preview/README.md`). It does not replace looking at the screenshots.

## Coverage Workbench Redesign (owner, 2026-12-05)

Coverage replaces the `G-24` 8+4 side-rail layout with a 5-lens horizontal 12-column Bento workbench (`docs/superpowers/specs/2026-12-05-coverage-workbench.md`, `docs/rulings/2026-12-05-coverage-workbench-and-rv-book.md`). Analytical charts enforce a `>= 460 px` inner plot-rectangle minimum (auto-stacking below floor; KPI microvisuals typed separately), `Expand ↗` renders on analytical chart cards `< 12 cols` when expansion only enlarges the card (`D253`), a card whose expansion reveals extra detail (`2026-12-16-design-grill-2/F-11`) shows Expand at any width, including a lone or stacked full-width card (decision `D1170`), all-unsupplied cards suppress cleanly (`G-5`), cohort median marks remain defaults while Coverage tables drop `G-3` temperature dots (`2026-12-16-design-grill-2/F-8`), Screener replaces fixed-threshold `Pastel Shading` and inline `Sparklines` with an opt-in off-by-default `Heatmap ▾` selector (`Off` | `Relative` | `Collective`, `n >= 3`, 5-step diverging pastel scale for directional measures and 4-step sequential blue for non-directional measures, excluding the four Desk RV columns, non-numeric columns, mixed-currency Size, and negative multiples), uses `Charts & Compare`-identical sliding-underline preset tabs without spurious refetches, and draws `Composite rating` as a single-line composite symbol plus latest stated agency date with per-agency details in the Issuer Inspector and a portalled hover tooltip (`docs/rulings/2026-12-21-coverage-screener-design-grill.md`), visible `"computed"` labels move exclusively into Trace drawers and Evidence (`2026-12-16-design-grill-2/F-10`), expanding any card must reveal additional information (`2026-12-16-design-grill-2/F-11`), and every lens must verify in real Chrome across 1024, 1280, 1360 and 1440 px in Light, Dim and Dark themes.

## Shaped Credit Narrative (owner, 2026-12-08)

Overview and all 21 Module pages present module-written credit prose as open, claim-first `ShapedNarrative` cards (`docs/rulings/2026-12-08-shaped-credit-narrative.md`, amending `D-34`, `D-49`, and `G-4`; superseding `2026-12-01-lead-less-prose.md`):

- **Claim-first partition (`splitClaim`):** Written `Lead:` lines, opening Markdown bold clauses (`6–180` plain chars), and opening sentences (`<= 220` plain chars, `>= 15` chars remaining, respecting parentheses, bold spans, and credit/corporate abbreviations) promote above the remaining supporting body with zero rewriting. Source references (`containsReference`) are checked before splitting so cited prose links quietly to Evidence without leaking file names, register IDs, or hashes.
- **3-line visual clamp guardrail:** Supporting prose uses `.cs-narrative-body` (`--cs-ink-secondary`, `68ch` measure, `--cs-body-leading`, `text-wrap: pretty`, with `h3`/`h4` `text-wrap: balance`) and clamps long bodies at 3 lines (`line-clamp-3`, or `line-clamp-2` on Tier 2 commentary previews) with an inline `More` / `Less` toggle (`aria-expanded`, `>= 32 px` hit target) measured via `ResizeObserver` (`> 220` / `150` plain chars when layout height is zero). Opening call and bottom-line leads stay open (`clamp={false}`).
- **Tiered module flow:** Tier 1 (`Key findings` and `Counter-case`) sits directly under `ModuleHeader` ahead of visual `<BentoGrid>` slots; Tier 2 (`Analytical commentary`) renders as a 2-column responsive Bento of `CommentaryGrid` preview cards expanding in place via `ProseTimeline` with per-paragraph trace controls.

## UI price and spending-cap omission

Omit all provider prices, monetary spending caps, cost estimates, holds, spend columns and spend
progress bars on every route except the `/admin` spend views. The omission applies to all exported
Snapshots and every role, including Admin and sign-in-off sessions. Preserve issuer and market
amounts such as `USD 1,250m` under D1474. [R-F5](docs/rulings/ACTIVE-POLICY.md#r-f5--working-routes-and-admin-spend)

The `/admin` Spend & Controls tab reads the dedicated USD projection from `/admin/api/spend`.
Spend reads and live cap edits require an authenticated Admin session. Non-Admin requests receive
`403`. Sign-in-off requests receive `403` with `auth_required`. `Hide USD` is on by default and
masks monetary values in KPIs, charts, tooltips, ARIA labels and cap editors. Reveal requires an
explicit per-tab opt-in. The backend enforces `RULED_CAPS_USD` hard ceilings and audits cap edits.
Signal AI CLI cap controls and on-disk spend audit records remain available.

Pathway selection cards use a leading clock icon, an explicit typical duration label (or
variable-time label for custom runs) and a plain labelled module count or scope in
`text-small-strong` with tabular numerals. The cards omit cap bars, cap text and unlabelled depth
dot meters. [Start run F-5](docs/rulings/2026-12-16-coverage-and-start-run-design-grill.md)

## Taste rules

The ledger of the `design-grill` skill. It is an index of rules already ruled and adds none: each
line restates in short the ruling or section it names, which alone holds the rule, its exceptions
and any amendment. Where a line and its source differ, the source wins. A line is added only by
the decision record that rules it, in the same pull request. The design-grill skill checks each
screen against this list, and a brief for UI work may cite it. Nothing else enforces it.

1. Signed-in screens use a 56 px collapsible left icon rail (app name shown only when expanded; logo icon at top) and a slim top bar holding one primary action (`Start run`, omitted on Run start and read-only previews), never one top bar of areas (`DESIGN.md` §Redo review, §Shell; `D-47`, `G-18`).
2. The application offers Light, Dark and Dim themes in the account menu with Light as the first-paint default (`system` follows `prefers-color-scheme`); printable report paper stays Light in every theme, and `/sign-in` alone uses a dark ground (`DESIGN.md` §Tokens, §Redo review; `G-27`, `D1057`, `D1060`).
3. Metric tiles carry no whole-tile tint and no "Warm" or "Hot" word; colour sits on the delta badge, with a small pastel dot beside a warm or hot figure and its band in a tooltip; Coverage tables draw plain tabular figures with no `G-3` temperature dots (rule 31) (`DESIGN.md` §Redo review; `G-3`, `G-15`; opt-in off-by-default Screener `Heatmap ▾` cohort-shading exception in `2026-12-21-coverage-screener-design-grill.md`, replacing fixed-threshold `Pastel Shading`).
4. Signature blue (`action`) is for primary actions only; links, focus rings, active-tab underlines and positive model/Forecast figures use `pastel-blue-ink`; qualitative opposites use blue and red; directional moves outside models and Forecast use green for better and red for worse only for measures in the approved direction table (cash and unlisted measures stay neutral grey; opt-in Screener cohort-rank heatmaps extend directional shading strictly to the enumerated Screener measures in `2026-12-21-coverage-screener-design-grill.md`, leaving `DeltaBadge`, `directionRule.ts`, and `changeTrend` unchanged); colour is never the only signal (`DESIGN.md` §Colour as signal, §Tokens; `D-33`, `D-42`, `O-25 revised`, `G-7`, `G-12`).
5. Zero yellow fills or borders appear anywhere in the Credit Snapshot; any amber comes from the `DESIGN.md` §Tokens palette (`DESIGN.md` §Tokens; `docs/superpowers/specs/2026-12-14-interactive-html-credit-snapshot-design.md` §3.1 "Anti-Patterns (Explicitly Forbidden): ... yellow fills", §3.2 "Zero yellow anywhere", §4.2 "without yellow", owner-approved `2026-12-14` per `docs/rulings/2026-12-14-interactive-html-credit-snapshot.md` Status; `ICS-2` binds Credit Snapshot to `DESIGN.md` tokens and supersedes `CS-2`).
6. In Light theme cards carry a 1 px hairline and soft two-layer shadow (`shadow-card`, lifting 1 px on clickable hover unless reduced motion); in Dark and Dim cards carry no shadow and raised cards use `surface-raised`; buttons carry no shadow (`DESIGN.md` §Shape; `G-18`, `G-27`, `O-19`).
7. Text and headings use Geist with tabular numerals in the text face (mono reserved for codes, coordinates, formulas and designated Credit Snapshot display/mono slots); small text (14 px and under, not disabled) uses near-black (`text-primary` or `text-small-strong`), nothing renders below 12 px, and zero `700` weight appears in Credit Snapshot (`DESIGN.md` §Redo review, §Tokens; `D-24`, `G-18`, `ICS-2`).
8. Outside Evidence and the trace drawer, periods use compact notation (never double dates), figures round for display (written values kept in the trace drawer), changes read `YoY`, `QoQ`, `bps` or `pp`, and money units draw as currency symbols (code where symbolless) except in prose, Evidence, trace drawer and Model `US$m` (`DESIGN.md` §Redo review, §Tokens; `D-1`, `D-18`, `2026-11-26-money-unit-symbols.md`).
9. Visual form follows data shape — never repeating one chart type across different shapes, permitting donuts only for single-period parts of one whole, placing dates/periods chronologically oldest-left on the horizontal X-axis (scrolling horizontally in a keyboard-focusable named region rather than rotating or crowding), prohibiting sparklines inside Credit Snapshot KPI tiles, and enforcing a `>= 460 px` inner plot width on Coverage analytical charts (`DESIGN.md` §Choosing the form, §Coverage Workbench Redesign; `D-28`, owner 2026-11-29 X-axis rule, `2026-12-05-coverage-workbench-and-rv-book.md`, `ICS-2`).
10. Toggles use three distinct styles: underlined page tabs with no pill counts or shadows (Credit Snapshot shell tabs keep quiet mono counts under `ICS-2`); a 32 px `radius-sm` segmented `Figure | Table` switch (`surface-subtle` track, hairline `surface-card` active segment, no dot); and one row of toggle-group period/case chips per card; underline tabs also serve Screener view presets and the Library column view uses the segmented switch (`2026-12-16-design-grill-2/F-2`, `F-9`; `DESIGN.md` §Figures; `G-10`, `G-18`, `G-28`).
11. Overview calls and module narrative render open ahead of visual grids as claim-first shaped cards with zero raw Markdown walls; long supporting bodies clamp at 3 lines (2 lines on Tier 2 previews) behind a `>= 32 px` `More` / `Less` toggle (`DESIGN.md` §Shaped Credit Narrative; `2026-12-08-shaped-credit-narrative.md` amending `D-34`, `D-49`, `G-4`).
12. Nothing collected, nothing drawn: all-unsupplied cards, hatched absence boxes and secondary-run Transaction Summary panels are omitted cleanly, while individual absent cells in fixed tables read `–` with gaps counted on the source icon and Evidence (`DESIGN.md` §Redo review, §Gaps, §Coverage Workbench Redesign; `G-5`, `D-22`, `OD-03`, `CS-R1`, `ICS-4`).
13. Source references, file names, digests, run codes, register IDs, limitation grids, caveat sentences and methodology module codes never appear on reading pages (living only on Evidence / Credit Snapshot Sources and in the trace drawer; modules render by reader name); a single 32 px 4-state trace icon carries gaps, limitations, basis notes and sources; the Library index table omits per-cell trace icons (rule 24) (`DESIGN.md` §Information architecture, §Redo review, §Trace control; `D-19`, `D-20`, `G-8`, owner 2026-11-25 module-ID rule).
14. Module pages use fixed slots in a width-filling dense bento grid with zero nested-card boxing (`items-start`, no stretched empty whitespace), and `Expand ↗` renders only on analytical chart cards narrower than 12 columns, never on tables (`DESIGN.md` §Redo review, §Coverage Workbench Redesign; `D-49`, `G-6`, `D253`, `ICS-2`).
15. Interactive controls are at least 32 px wide and tall, verified at desktop widths 1024 px, 1280 px, 1360 px and 1440 px with zero horizontal page scroll and zero clipped text. Motion is restricted to one-off `<= 200 ms` transitions (springs `<= 500 ms`), live-run loops and the `/sign-in` front-page exception. Numerals never animate and everything is still under reduced motion. (`DESIGN.md` §Tokens, §Motion, §Trace control, §Desktop only, D819, D1057, D1060.) [R-F10](docs/rulings/ACTIVE-POLICY.md#other-revision-3-amendments)
16. UI components are adapted only from approved sources listed in `DESIGN.md` §Component sources (self-hosted, re-styled to tokens, licence verified, decision record for any new package); Credit Snapshot uses the three-wave symbol mark in primary blue with no text wordmark and no issuer logo (`DESIGN.md` §Component sources, §What carries over; `G-2`, `ICS-2`).
17. Credit Snapshot Reader `<main>` renders as a non-interactive document matching `@media print` 1:1 (zero inline inputs, zero trace icons or trace key, zero `Figure | Table` or expand toggles, zero blank analyst-view placeholders): edited non-calculated text/terms render as clean static text (no input chrome, no inline `" · analyst entry"` suffix), edited model/valuation figures retain quiet `pastel-amber-ink` / `What-if` distinction per `ICS-7`, and whenever any analyst edit (text, table, or model) is active, Reader/print renders one quiet static caption (`text-text-secondary` / `text-pastel-amber-ink`, zero yellow/amber fill or border): `"Contains analyst edits layered over the immutable run baseline."` Edit mode pre-fills from app data and allows editing all non-calculated fields except those locked in §3 of `docs/rulings/2026-12-14-interactive-html-credit-snapshot.md` (17-factor Rubric `Level`; Capital Structure `Outstanding`, `Finance leases`, and `Cash` on Tab 1; `Cash` stays editable on Tab 2 Model) via quiet low-chrome controls (MIT-licensed vendored Untitled UI React reference in `web/src/components/base/` adapted to `DESIGN.md` tokens, zero new packages, `radius-sm`, `surface-subtle` hover tint, `border-control` + `focus-visible:outline-2 focus-visible:outline-offset-0 focus-visible:outline-focus focus-visible:outline-solid` focus ring on active edit, `>= 32 px` height), locking calculated, derived, and §3-locked figures as plain tabular text (`docs/rulings/2026-12-14-interactive-html-credit-snapshot.md` `ICS-10`, amending `ICS-2`, `ICS-5`, `ICS-6`, `ICS-7`, `ICS-9` and `DESIGN.md` §Trace control / §Figures for the Credit Snapshot deliverable; owner approved `2026-12-16`). The Connected Authoring Shell uses a per-request nonce CSP in the HTTP header and HTML meta tag with `connect-src 'self'` and zero `'unsafe-inline'`. Portable Save HTML uses `connect-src 'none'` without a nonce, session state or connected configuration. Read-only `Verify` sits in top shell chrome outside Reader `<main>` and is hidden in `@media print`. [R-ICS10](docs/rulings/ACTIVE-POLICY.md#r-ics10--credit-snapshot-authoring-and-save-html)
18. Changes use one `DeltaBadge` everywhere with `%` growth for money, `bps` for margins and rates, `x` for multiples, green for better and red-orange for worse per the direction table (including `Secured debt / EBITDA`), and neutral grey for cash, negative multiples, and unlisted measures (`G-7`, `O-10`, `C-D5-2`, `2026-12-16-design-grill-2/F-7`, `DESIGN.md` § Colour as signal).
19. Multi-issuer period comparisons on Coverage render on a single chronological X-axis multi-series overlay line chart across two or more periods — never falling back to stacked bordered text boxes — with distinct categorical lines, point markers, true breaks for missing periods, a synced multi-issuer hover comparison tooltip, an in-card hairline-divided issuer summary strip (colour swatch, start-to-latest values, directional `DeltaBadge`, standard 32 px trace icon), and no detached bottom `Trace <period>` links outside the card border (`2026-12-16-coverage/F-1`, `docs/rulings/2026-12-16-coverage-and-start-run-design-grill.md`).
20. Chart and workbench panel controls show/hide toggles use a compact content-sized 32 px icon button inside the card header row (`aria-expanded`, `radius-sm`, no shadow per `G-18`, active-count chip when collapsed), never a full-width stretched bordered button (`2026-12-16-coverage/F-2`, `docs/rulings/2026-12-16-coverage-and-start-run-design-grill.md`).
21. Indexed / `% change` multi-period comparisons use the chronological X-axis overlay line chart anchored at a dashed baseline (`0%` for `% change`, `100` for `Indexed (100)`), drop repeated zero-anchor prefixes from the summary strip, use uniform no-space `%` formatting (`docs/superpowers/specs/2026-11-30-redo-redesign.md` §1.2), preserve better/worse colour on directional measures (`DESIGN.md` direction table), place a G-10 segmented `Figure | Table` switch (`32 px` tall, `8 px` radius, `surface-subtle` track, `surface-card` active segment) in the card header, and put compact anchor notation in the card header subtitle (`2026-12-16-coverage/F-3`, `docs/rulings/2026-12-16-coverage-and-start-run-design-grill.md`).
22. Disabled buttons in the shared `Button` and `ButtonUtility` components replace `disabled:opacity-50` with `DESIGN.md` disabled tokens (`surface-subtle` fill, `before:` `border-subtle` 1 px edge with zero shift, `text-disabled` ink); on Start run › Documents, `Inspect documents` uses a leading inspect icon and transitions to an `action-subtle` blue-tinted ready state (theme-aware `border-success-edge` 1 px edge, `pastel-blue-ink` text and icon, no shadow per `G-18`) once documents are uploaded (`2026-12-16-coverage/F-4`, `docs/rulings/2026-12-16-coverage-and-start-run-design-grill.md`).
23. Omit provider-cost figures and spend indicators on every route except the `/admin` spend views. The omission applies to all exported Snapshots and every role, including Admin and sign-in-off sessions. The Admin Spend & Controls tab uses the dedicated authenticated `/admin/api/spend` projection under `RULED_CAPS_USD`, with `Hide USD` on by default. Non-Admin requests receive `403`. Sign-in-off requests receive `403` with `auth_required`. Pathway cards show a leading clock icon, typical duration or variable-time label, and a labelled module count or scope in `text-small-strong` with tabular numerals. [R-F5](docs/rulings/ACTIVE-POLICY.md#r-f5--working-routes-and-admin-spend)
24. Library index table metric cells keep the right-aligned tabular figure and directional `DeltaBadge` pill without repeating `"YoY"` in every cell (period basis stated once in the table header/subtitle) and omit per-cell source/trace icons (`2026-12-16-design-grill-2/F-1`, `docs/rulings/2026-12-16-coverage-and-start-run-design-grill.md`).
25. The Library table replaces horizontal panning buttons (`← Left` / `More columns →`) with a G-10 `<Segmented>` two-view toggle (`Credit metrics` | `Status & schedule`) fitting `1024`, `1280`, `1360`, and `1440` px with zero horizontal scroll (`2026-12-16-design-grill-2/F-2`, `docs/rulings/2026-12-16-coverage-and-start-run-design-grill.md`).
26. The Library table omits the redundant `Delivered` pill on normal delivered rows (showing status pills only for abnormal or non-delivered states), and all table tooltips portal out of overflow scroll containers with collision-aware positioning and `shadow-2` (`2026-12-16-design-grill-2/F-3`, `docs/rulings/2026-12-16-coverage-and-start-run-design-grill.md`).
27. Toolbar column choosers use a quiet 32 px trigger with a leading columns icon, plain label, compact numeric count pill, and trailing chevron — subtle hairline/ghost chrome with no heavy dark outline or raw parentheses (`2026-12-16-design-grill-2/F-4`, `docs/rulings/2026-12-16-coverage-and-start-run-design-grill.md`).
28. Active rounded pills, chips, tabs, and rail items use one clean `surface-selected` tint with a single theme-aware 1 px edge (`border-success-edge` / `border-action-subtle-hover`) and a `:focus-visible`-only ring — never a colliding straight vertical bar or double/heavy dark border over rounded corners (`2026-12-16-design-grill-2/F-5`, `docs/rulings/2026-12-16-coverage-and-start-run-design-grill.md`).
29. Multi-issuer pickers on Coverage open a compact bounded `280–340 px` floating popover (`surface-card`, `border-subtle`, `shadow-2`) with a crisp `ChevronDown` trigger (`:focus-visible`-only ring), inline search, `Select all` / `Clear` actions, and removable selected chips (`2026-12-16-design-grill-2/F-6`, `docs/rulings/2026-12-16-coverage-and-start-run-design-grill.md`).
30. `Secured debt / EBITDA` (`Secured lev`) follows the lower-is-better colour table (zero-or-positive multiples only); Library sector group headers render as tinted `surface-subtle` full-width bars with sticky left labels, and metric cells never clip behind sticky `Issuer` (`2026-12-16-design-grill-2/F-7`, `docs/rulings/2026-12-16-coverage-and-start-run-design-grill.md`).
31. Coverage tables draw plain tabular figures without `G-3` credit-temperature dots; Screener drops inline sparklines and fixed-threshold `Pastel Shading`, offering instead an opt-in off-by-default `Heatmap ▾` selector (`Off` | `Relative` | `Collective`, `n >= 3`) using the 5-step pastel diverging scale for directional numeric columns and 4-step sequential blue for non-directional numeric columns, strictly excluding the four Desk RV columns, non-numeric columns, mixed-currency Size, and negative multiples, paired with an inline swatch legend and cell rank tooltips with zero visible `"computed"` text (`2026-12-16-design-grill-2/F-8`; amended by `2026-12-21-coverage-screener/F-3`, `docs/rulings/2026-12-21-coverage-screener-design-grill.md`).
32. Coverage Screener uses `Charts & Compare`-identical `O-25` sliding-underline preset tabs on Row 1 (single bottom hairline from `tabs.tsx`, `SPRING` motion underline, no redundant query refetch or `"Updating view…"` banner flash mid-slide, and non-colliding `:focus-visible` outline) and a single-line Row 2 toolbar with count + G-10 `<Segmented>` (`Issuers | Instruments`) left and quiet 32 px `Columns`, `Heatmap ▾` (`Off` | `Relative` | `Collective`), and unclipped icon-led `Export` right across `1024`, `1280`, `1360`, and `1440` px (`2026-12-16-design-grill-2/F-9`; amended by `2026-12-21-coverage-screener/F-1`, `F-3`, `docs/rulings/2026-12-21-coverage-screener-design-grill.md`).
33. Use plain `Cited`, `Derived` and `Analyst` provenance pills only in the Research Notes composer and sources, Admin observability and health panels, Forecast and Coverage calculation badges, and Deliverable tiles. Give each pill a hit target of at least 32 px. Findings passages keep Rule 13's single trace control. Keep the literal `computed` label, related suffixes and per-row text, formulas and exact operands exclusively in the Trace drawer and Evidence. [R-F10](docs/rulings/ACTIVE-POLICY.md#other-revision-3-amendments) · [Coverage design F-10](docs/rulings/2026-12-16-coverage-and-start-run-design-grill.md)
34. `Fundamental credit` renders each factor on one single row using a 1–5 band-coloured marker-dot strip (`1 Strong` left → `5 Weak` right), right-aligned tabular figure, inline 32 px trace icon, sector-header coverage count (per-row only when partial), and quiet 32 px ghost `Expand`/`Collapse`; throughout the app, expanding any card (`Expand ↗` → `Collapse ↙`) must reveal additional information or detail rather than merely stretching identical content wider (`2026-12-16-design-grill-2/F-11`, `docs/rulings/2026-12-16-coverage-and-start-run-design-grill.md`).
35. Coverage Screener's `Composite rating` column draws on a single line only the composite rating symbol (`font-medium`) and the latest stated agency rating date formatted as `DD Mon YYYY` (omitted with screen-reader `"date not stated"` when no agency states a date — never substituting `runAsOf`); inline agency names, agency-native symbols, and watch marks are omitted from the Screener cell and kept in the Issuer Inspector drawer and a portalled `shadow-2` hover/focus tooltip (`2026-12-21-coverage-screener/F-2`, `docs/rulings/2026-12-21-coverage-screener-design-grill.md`).
