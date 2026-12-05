# Redo redesign: specification

Revision 2 · 2026-12-01 · base `design/base` (`cb32b513d` when written; it holds redo batch
tip `9e5ee278e`) · rules in `docs/rulings/2026-11-30-redo-review.md` (D-1 to D-51, A-1 to A-6)
as amended by `../design-grill/01-ruling-design-grill.md` (G-1 to G-31) · plan in
`../design-grill/03-plan.md`.

## Outcome

A portfolio manager or credit committee member who has not read the source documents opens
Coverage, screens and compares issuers on comparable periods and current market data, opens an
issuer's report, and reads the same fixed layout for every issuer and run: short figures in
finance notation, visuals where they are faster than text, and every explanation, gap and source
one click away in the source pane.

## Scope

In: the display rules (§1), the shell (§2), fixed module layouts and typed module output (§3),
the report pages (§4), Evidence (§5), Coverage with the RV book (§6), Library (§7); the shared
component kit and themes (§1.7, §1.8, §1.9); the RV book reader and the OpenFIGI check (§6.2,
§6.2a); the Thesis composer and distribution (§8, later phase, work PC); landing, login and
Signal screens (§9, later phase, spec to follow).

Out: paid runs (new typed output is proved on the no-cost proof handoffs and on readers for the
retained TransDigm handoffs); the Bloomberg API; any refresh of the RV book by the application;
phone layouts (desktop only, 1024 px and wider); e-mail or Teams notifications; the Start run
flow.

Unchanged: module prose is never rewritten or summarised by delivery; Evidence and the trace
drawer keep every value, period, unit and source reference as written; missing is never zero; no
model call reads, ranks or explains on any page; expected values in tests are written by hand
from this specification, not by the production code.

## 1. Display rules (every screen)

### 1.1 Period labels (D-1, D-2, A-4)

One formatter, `periodLabel`, beside `web/src/utils/periodOrder.ts` and reusing its parser. It
changes what is drawn, not what is stored or matched. It takes the written label and, where
known, the period's kind and end date (Financial foundation's Period table, the model's history
and forecast columns).

| Written | Kind and end, where known | Drawn |
|---|---|---|
| `FY2024 / 2024-09-30` | fiscal year | `FY24` |
| `FY2024` | fiscal year | `FY24` |
| `FY2025E` | forecast year | `FY25E` |
| `FY2026 / 2026-07-31` | fiscal year | `FY26` |
| `Q3 2025` | quarter | `Q3-25` |
| `2024-06-29` | Period table: third quarter of FY2024 | `Q3-24` |
| `2024-06-29` | not in the Period table, a flow | `Jun-24` |
| `2024-09-30` | a balance (cash, debt, a covenant test date) | `Sep-24` |
| `H1 2025` | half year | `H1-25` |
| `9M 2025`, `Nine months ended 2024-06-29` | nine months | `9M-25`, `9M-24` |
| `LTM Q3 2025` | trailing twelve months | `LTM Q3-25` |
| `LTM FY2024` | trailing twelve months at year end | `LTM FY24` |
| `LTM to 2026-09-30` | quarter not known | `LTM Sep-26` |
| `YTD (9M 2025)`, `PYTD (9M 2024)` | | `YTD 9M-25`, `PYTD 9M-24` |
| `PF LTM`, `Prior LTM` | | `PF LTM`, `Prior LTM` |
| `FY2030 onward`, `Thereafter (FY2030 onward)` | maturities | `FY30+` |
| `Thereafter` | maturities, year not stated | `Thereafter` |
| `2026-Q3` | a calendar quarter (an event date) | `Q3-26` |
| a label the parser cannot read | | the written label, unchanged |

- A range reads `FY23 → FY24`. A forecast span reads `FY25E–FY27E`; the start and end dates are
  in the pane.
- Where two issuers are shown together and a fiscal label hides different end months, the end
  month follows the label: `Q3-24 · Jun-24`.
- "As of" dates in a header read `30 Sep 2024`. An event date on the Calendar keeps day, month
  and year.
- Not changed: module prose and module table cells quoted in the pane, Evidence, the trace
  drawer, downloads, the Credit Snapshot workbook, stored keys, and every comparison of periods
  in code.

### 1.2 Numbers (D-18, A-1, A-2, A-3)

One formatter, `displayNumber`, working on the written decimal text (never a float), half-up.

| Written | Unit | Drawn |
|---|---|---|
| `6.5345` | x | `6.53x` |
| `6.525` | x | `6.53x` |
| `47.805619` | % | `47.8%` |
| `0.0755627009646302250803858520900321543` | fraction | `7.6%` |
| `0.0004` | fraction | `<0.1%` |
| `0` | % | `0.0%` |
| `463.996` | US$m | `$464m` |
| `15857.572` | US$m | `$15,858m` |
| `-421` | US$m | `($421m)` in a table or grid, `–$421m` elsewhere |
| `-0.00347606…` | fraction | `(0.3%)` in a table, `–0.3%` elsewhere |
| not stated | any | `–` |

Changes (`changeText`):

| Measure | From → to | Drawn |
|---|---|---|
| a multiple | `6.27x → 6.53x` | `+0.26x YoY` |
| a percentage (margin, rate) | `47.805619% → 48.022670%` | `+22bps YoY` |
| a percentage | `51.6% → 52.6%` | `+100bps YoY` |
| money | `$6,585m → $7,940m` | `+20.6% YoY` (growth; the amount is in the pane) |
| quarter on the quarter before | | `QoQ` |
| periods not a year or a quarter apart | | `vs FY22` |
| no prior period | | no change is drawn |

A change is drawn only as the delta badge (§1.7.2). No inline bar, no "up", "down", "better"
or "worse" word is drawn beside a change. In a table a change has its own column holding the
badge. A forecast year is compared with the last actual period the module writes and names
it, `vs <label>` (`vs FY2025`; `–1.96x vs LTM` where a module writes LTM). Money changes are
growth in %; the amount stays in the pane.

`YoY` is used only when the two periods are a year apart by the existing rule
(`kit/changes.ts` `yearApart`); `QoQ` only for consecutive quarters. A `pp` figure is used only
where a module wrote one and it is quoted.

### 1.3 Basis tag, source icon and pane (D-19, D-20, D-22, D-46)

- A figure's caption is `period · tag`, the tag one of Reported, Adjusted, Covenant, PF, RR, read
  from the module's written basis by a fixed table of phrases; an unread basis gives no tag and
  the note state. A pro forma figure the module states beside a figure is a second value on the
  same tile (`4.88x · PF 6.02x`).
- No basis, calculation or limitation sentence is drawn on a tile, row, chart or under a chart.
- Icon states, the first that applies: **gap** (a value the module states is missing or not
  calculable; `pastel-red-ink` triangle), **limitation** (a written limitation, an adjustment or
  a mismatched basis; `pastel-amber-ink` diamond, the 21st.dev diamond icon
  `https://21st.dev/community/icons?icon=1912e0b9-9315-4d45-ac87-c1f564069654`), **note** (a
  basis only; `pastel-blue-ink` "i"), **source** (`pastel-grey-ink`, the present icon). The
  icon sits in a 32 px target with the apple-dock tile look (§1.7.10). Its label reads
  "Sources · 1 gap", "Sources · 2 limitations". A count is drawn when above one (unchanged).
  Colour is never the only signal: the shape and the label carry it.
- Pane order: findings, limitations, basis, source references. One legend in the pane.
- A missing value is `–` with the row's icon in the gap state. A table whose rows are all
  without figures collapses to one line that opens the rows. If nothing was collected for a
  card or section, it is not drawn (G-5); its gaps are counted on the module's source icon and
  listed in Evidence › What's missing. No caveat sentence, "Synthetic data: …" row, basis line
  or footnote is drawn on a card, row, chart or under a chart; each is in the pane.
- The "Highlight source icons" switch is removed.
- The pane groups caveats by figure: one entry per figure (its name), then each distinct
  reason once, followed by the periods it covers ("Distributions — the period history does not
  carry this line: FY25, LTM FY25, Prior LTM; no year to date: PYTD, YTD"). It never repeats a
  reason per period.
- A module's limitations are the count on its source icon in the module header, which opens the
  pane, and a list under Evidence › What's missing (G-8). Overview draws one link,
  "N limitations", opening What's missing.

### 1.4 Spacing and type (D-24)

Spacing tokens (`--cs-*`) in `web/src/styles/clean-sheet.css` and type tokens (`--text-*`) in
`web/src/styles/theme.css`, which also holds the colour, radius and shadow tokens (§1.9.1); all
are recorded in `DESIGN.md` and used by every screen: 4 px grid; row height 40 px (32 px
compact); card padding 16 px; label to value 12 px; table column gap 16 px; cards 24 px apart;
sections 40 px apart; body line height at least 1.5; text measure at most 72 characters; body
text at full contrast; figures in the text face with tabular numerals, right-aligned in tables.
No Geist Mono for figures; mono stays for hashes and codes on Evidence.

- Small text (14 px and under) is near-black: it uses `text-primary` or a new
  `text-small-strong` token whose value is S1's, approved as built (G-18; O-19, ruled). Nothing
  below 12 px.
- Row heights: report tables 40 px (32 px compact); Library rows 36 px (G-19); Coverage grid
  rows 32 px (G-24).
- Module bento (G-6), as built (O-19, C-R13): a 12-column grid, 16 px gap (`--bento-gap`); one
  cell is 3 columns at 1280 px and wider and 4 columns below 1280 px; row minimum 136 px
  (`--bento-row`), rows grow with content; card padding 16 px; `grid-auto-flow: row dense`.

### 1.5 Colour (D-33, D-42, D-43)

| Meaning | Where | Colour role (tokens, §1.8) |
|---|---|---|
| Qualitative opposites | pros and cons, supports and pressures, flow lanes, LME paths | `pastel-blue` and `pastel-red` |
| A number that moved | the delta badge, everywhere but models and Forecast | `pastel-green` better, `pastel-red` worse, by `DESIGN.md`'s direction table; `pastel-grey` where it gives no direction |
| A signed figure | models, Forecast, the assumptions grid | blue positive, red negative (meaning unchanged); positive in `pastel-blue-ink` (O-25, ruled, below) and negative in `pastel-red-ink` (as built, O-19), because signature blue is for primary actions only |
| Credit temperature | a dot beside the figure, never a tint | `pastel-amber-ink` dot warm, `pastel-red-ink` dot hot, none otherwise |
| Recommendation | chips that keep the word | OW and Strong OW `pastel-green`, modest OW `pastel-green-soft`, MW `pastel-grey`, modest UW `pastel-red-soft`, UW and Strong UW `pastel-red`, "Requires more work" `pastel-amber`. "Neutral" is not on the scale: `recommendationRole` returns `null` for it, as for any other word, and the chip is drawn in outline with its word (O-8, ruled, owner, 2026-12-02; §1.9.5) |
| Relative value | chips that keep the word | Attractive `pastel-green`, Fair `pastel-grey`, Unclear `pastel-amber`, Expensive `pastel-red` |
| Confidence | the gauge ring | High `pastel-green-ink`, Medium `pastel-amber-ink`, Low or "Needs work" `pastel-red-ink` |
| Gap, limitation, note | the source icon | §1.3 |
| Primary action | Start run and one primary button per view | signature blue `action` (`#1D4ED8`), saturated; used for nothing else |

Credit temperature bands (defaults; an admin may edit them, §6.2):

| Metric | Warm | Hot |
|---|---|---|
| Gross or net leverage | 5.5x to under 7.0x | 7.0x and above |
| Interest cover (EBITDA / cash interest) | 2.0x to under 2.5x | under 2.0x |
| FCF / debt | 0% to under 5% | under 0% |
| Liquidity / (short-term debt + maturities in 12 months) | 1.0x to under 1.5x | under 1.0x |
| Covenant headroom | 5% to under 15% | under 5% |

Examples: leverage `6.53x` warm dot, `7.00x` hot dot, `5.49x` no dot; cover `2.00x` warm,
`1.99x` hot, `2.50x` none; a missing value none. The dot's tooltip names the band
("5.5x–7.0x warm band"); its accessible name is "warm: 5.5x to 7.0x band". The tile carries no
tint and no word (G-3). The bands stay and an admin may edit them.

Ruled (O-10; coordinator, 2026-12-02, under the owner's `/goal`): `DESIGN.md`'s
direction table gains "EBITDA margin: higher is better" and "added interest: lower is better"
(S1, L-S1b).

Ruled (O-25; coordinator, 2026-12-02, under the owner's `/goal`, holding G-27):
saturated `action` blue is only on primary actions. Links, the focus ring, the current-tab
underline and positive figures use `pastel-blue-ink`. S1 checks that the focus ring keeps at
least 3:1 against every ground in each theme.

### 1.6 Visuals (D-27, D-28)

A visual is used when it shows a trend, a comparison or a connection faster than the text;
otherwise the text is shaped (aligned figures, short labels, grouping). Components are taken or
adapted from the sources `DESIGN.md` lists, which include 21st.dev for
the components named in the owner's design notes only (G-2). Each is re-styled to the tokens
of §1.8; its licence is read before use; a new package needs a decision record. Chart cards
only (owner's decision of 2026-12-05) may have an expand button that widens the card to the
full row; the state is not kept. One draw-in when a figure first enters view, none
under reduced motion; hover dims what is not on the path. A donut is used only for the parts of
one whole in one period (segment, end market, geography, customer), with labels on the chart and
the total in the centre; never for a trend, a ranking or a comparison of issuers. The look is
approved by the owner on a mock-up of the TransDigm operating-model flow before it is applied
(plan gate M1).

### 1.7 Shared components (new)

#### 1.7.1 Metric tile (G-15, G-3)

Adapted from `https://21st.dev/@ephraimduncan/components/stats-cards-with-links`.

- Row 1: label (14/22, medium, near-black) left; source icon right (32 px target).
- Row 2: value (32/38, `h1`, text face, tabular numerals); a pro forma value follows as
  `· PF 6.02x` (14/22); the temperature dot (8 px, 8 px gap) sits after the value.
- Row 3: caption `period · basis tag` (14/22) and the delta badge (§1.7.2), 8 px apart.
- Padding 16 px; radius 20 px (`radius-lg`); depth by theme (§1.8).
- Comparator: actuals against the period a year earlier (`YoY`), or the quarter before for a
  quarter (`QoQ`); a forecast year against the last actual period the module writes, named in
  the badge (`vs FY2025`; `vs LTM` where a module writes LTM). No prior, no badge.
- No figure: the tile is not drawn. Never drawn: a "Better" pill, a "from X in FY23" line, a basis
  sentence, a band word, a tint.
- Props: §1.9.3.

#### 1.7.2 Delta badge (G-7)

Adapted from `https://21st.dev/@serafimcloud/components/badge-delta`.

- Text: the `changeText` output (`+7.1% YoY`, `+22bps YoY`, `–0.95x YoY`, `–1.96x vs LTM`).
- Arrow: up for a rise, down for a fall, drawn before the text. Zero change: grey; whether an
  arrow is drawn is owner to decide.
- Colour: §1.5 "A number that moved".
- Size (as built, O-19): height 20 px; padding 0 6 px; radius 6 px (`radius-xs`); text 12/16 medium
  tabular; arrow 12 px.
- Props: §1.9.2.
- Accessible name: "fell 0.95x year on year, better" (word from the direction table, or none).

#### 1.7.3 Confidence gauge (G-9)

Adapted from `https://21st.dev/@designali-in/components/gauge/gauge` (MIT, per the relay).

- Ring 64 px across; stroke 6 px; track `pastel-grey-fill`; arc in the status ink
  (§1.5).
- The published score inside (18/26, semibold, tabular); the module's status word beside it
  (14/22, medium), 8 px gap.
- Placeholder bands ≥75 High, 50–74 Medium, <50 Low apply only when the module writes no word.
- A second marker, if any, is in the tooltip.
- Placement: the module header, right; one bento cell on Overview.

#### 1.7.4 Toggles (G-10)

- **Page tabs** (`https://21st.dev/@anubra266/components/tabs-component`): 40 px tall; label 14/22
  medium; 12 px padding; current tab `text-primary` with a 2 px underline (colour
  `pastel-blue-ink`, O-25); others `text-secondary`. No count, no dot, no shadow, no fill.
- **Card view switch** (`https://21st.dev/@balick/components/segmented-control`): Figure | Table
  in the card's top-right corner, before the source icon; 32 px tall (the target minimum);
  radius 8 px; track `surface-subtle`; current segment `surface-card` with a hairline. No dot.
- **Period and case chips** (`https://21st.dev/@sean0205/components/toggle-group-1/size`): one row
  per card; 32 px tall; 12 px padding; radius 6 px; selected `surface-selected` with
  `text-primary` and a `border-container` edge. Forward model's controls merge into one bar.

#### 1.7.5 Status badge and chips (G-12, G-17)

Adapted from `https://21st.dev/@arihantcodes_1f7b8c4d/components/status-badge`. A pastel pill:
fill `pastel-*-fill`, text `pastel-*-ink`, 24 px tall, 14/22 text, a 6 px dot before
the word. The word is always drawn. Roles in §1.5.

#### 1.7.6 Tables (G-11, G-31)

The HeroUI table shape (`https://21st.dev/@hero_ui/components/heroui-table`): header 40 px on
`surface-subtle`, rows 40 px with a hairline, figures right-aligned and tabular, text left, one
fact per cell, the source icon last. No bars inside cells.

#### 1.7.7 Period chips (G-28)

A chip group `FY · LTM · Quarter` (§1.7.4 chips) on Financial foundation, Earnings changes and
Forward model. On Forward model it offers FY only: its periods are fiscal years (C-S7-3).
Forward credit model (CP-2G) gets this as one instruction sentence (flows on the fiscal-year
column; balances may sit at a quarter end), carried in `cpos_launch_prompts.FORECAST_BLOCK`
and not in the sha-pinned method files under `docs/reuse/selected-methods/` (C-R17). It
offers only the period kinds the run holds; a group with one option is drawn
(as built, O-19; §1.9.5; C-S3-6). Changes follow the chip: `YoY` for FY and LTM, `QoQ` for Quarter. No
separate YoY/QoQ toggle and no module count beside it.

#### 1.7.8 Findings (G-4)

Adapted from `https://21st.dev/@educalvolpz/components/ai-tool-call`. Bottom line and Key
findings are always open: a numbered list of 1–3 leads, each with its source icon. "Read more"
opens the full paragraphs in place; it applies only to a paragraph with a `Lead:` line. G-4
says a paragraph with no `Lead:` line shows its first sentence; the lead-less prose ruling of
the same day draws a lead-less call open in full and forbids truncating module prose. The
lead-less prose ruling holds (O-20; coordinator, 2026-12-02, under the owner's `/goal`):
a lead-less Bottom line or Key finding is drawn in full and never truncated. Where a module
writes more than three key findings, every one is drawn in full; none is hidden behind a
disclosure (C-S2-18, same authority). Other prose
sections keep §3.1's rule. Long collapsed text may use
`https://21st.dev/@nyxbui/components/timeline`. Delivery writes no lead and no sentence of its
own.

#### 1.7.9 Bento grid (G-6)

CSS grid, no library. The sizes, spans, expand rule and API are pinned in §1.9.7 and are not
repeated here.

#### 1.7.10 Search, select, icons, jump menu (G-31)

- Search: `https://21st.dev/@aadixc0de/components/keyboard-shortcuts` look for the `⌘K` field.
- Selects: `https://21st.dev/@jolbol1/components/select`.
- Evidence and source icons: the tile look of `https://21st.dev/@shadcnspace/components/apple-dock`;
  any hover motion is off under reduced motion.
- Issuer report jump menu: `https://21st.dev/@sean0205/components/navigation-menu`.

### 1.8 Themes and tokens (new, G-27)

- Themes: Light, Dark, Dim. Default follows the system; a switch in the account menu; the choice
  is kept per browser. Dim: a warm mid-grey ground, off-white text, muted pastels.
- One pastel set across themes, each role a fill and an ink:
  `pastel-green`, `pastel-green-soft`, `pastel-grey`, `pastel-red-soft`, `pastel-red`,
  `pastel-amber`, `pastel-blue`, and two category-only roles, `pastel-violet` and `pastel-teal`
  (each `-fill` and `-ink`; names and roles are frozen in §1.9.1). Light ink values start from the
  existing hexes, one per ink as §1.9.1 aliases them: `pastel-green-ink` `#15803D` (better),
  `pastel-amber-ink` `#B45309` (limitation), `pastel-blue-ink` `#1D4ED8` (note), and one
  `pastel-red-ink` for both worse and gap, `#C2410C` (today's worse mark; today's
  gap red `#DC2626` is under 4.5:1 on `#FEF2F2` and on `surface-subtle`). Light fills start from
  `DESIGN.md`'s status fills where one exists (`#FEF2F2`, `#FFF7ED`, `#E9EEF4`). Dark and Dim
  values are S1's, approved as built and open to change at the end-of-run Impeccable critique
  (O-19, ruled).
- Every ink on its fill, and every text token on every surface, meets 4.5:1 in all three themes,
  checked by `web/src/styles/theme.test.ts`. Whether the 8 px dots must also meet 3:1 against the
  card (WCAG 1.4.11) is owner to decide.
- Depth (S1's values, approved as built, O-19): Light `shadow-card` = `0 1px 2px rgb(0 0 0 / 0.04), 0 4px 12px rgb(0 0 0 / 0.05)`
  plus the hairline; a clickable card lifts 1 px with `shadow-card-hover` on hover (no lift under
  reduced motion). Dark and Dim: no shadow; a raised card uses `surface-raised`, one step lighter
  than `surface-card`.
- Signature blue (`action`) is for primary actions only. Links, the focus ring, the current-tab
  underline and positive figures use `pastel-blue-ink`; the focus ring keeps at least 3:1
  against every ground in each theme (O-25, ruled, §1.5).

### 1.9 Frozen contracts (new; owner ruling on parallel sessions, 2026-12-01)

All seven cloud sessions start together (`03-plan.md` §4). A session that depends on another
session's component builds against the names and props below without waiting for the code. The
owning session implements each contract exactly as written. No session stubs, fakes or copies
another session's output. A contract changes only by an edit to this section, made by the lead
coordinator on the owner's word, and announced to every dependant.

What is frozen: file paths, export names, prop names and types, token names and roles, and the
rules. What is not frozen: colour values, px values marked **proposed**, and internal markup.

The contracts: tokens and themes (§1.9.1, S1); the delta badge, metric tile, source icon,
chips, empty rule, bento grid, and table shape and select (§1.9.2 to §1.9.8, S2); gap reader
rows (§1.9.9, S3).

#### 1.9.1 Tokens and themes (owner: S1)

File `web/src/styles/theme.css`; register `docs/design/design-system.md`. Tokens are CSS custom
properties in the existing `--color-<name>` form, so the utilities are `bg-<name>`,
`text-<name>` and `border-<name>`. The spacing tokens of §1.4 (`--cs-*`) stay in
`web/src/styles/clean-sheet.css`.

Pastel roles. Each has a fill and an ink: `--color-pastel-<role>-fill` and
`--color-pastel-<role>-ink`.

| Role | Means | Never means |
|---|---|---|
| `green` | better; OW; Attractive; High confidence; Passed | a category |
| `green-soft` | modest OW | — |
| `grey` | no direction; MW; Fair; a source-only icon; a Minor count | — |
| `red-soft` | modest UW | — |
| `red` | worse; UW; Expensive; hot; a gap; Low or "Needs work" confidence; Blocked; a Critical count | — |
| `amber` | warm; a limitation or adjustment; "Requires more work"; Unclear; Medium confidence; Restricted; a Material count | — |
| `blue` | the supporting side of a qualitative pair; a basis note; a positive signed figure in models and Forecast | a primary action |
| `violet`, `teal` | categories only (structure links, chart categories); **proposed**, owner approves on the S1 mock-up | better or worse |

Other new tokens:

| Token | Utility | Role |
|---|---|---|
| `--color-surface-raised` | `bg-surface-raised` | a raised card in Dark and Dim; equals `surface-card` in Light |
| `--color-text-small-strong` | `text-text-small-strong` | any text of 14 px or under that is not disabled |
| `--shadow-card` | `shadow-card` | a card at rest (Light: two layers; Dark and Dim: none) |
| `--shadow-card-hover` | `shadow-card-hover` | a clickable card on hover |
| `--bento-gap` | — | bento gap, 16 px |
| `--bento-row` | — | module bento row minimum, **proposed** 136 px |
| `--bento-row-terminal` | — | Coverage bento row unit, 32 px (G-24) |

Rules:

- Every token name already in `theme.css` at `cb32b513d` stays (for example `surface-canvas`,
  `surface-card`, `surface-subtle`, `surface-selected`, `text-primary`, `text-secondary`,
  `text-tertiary`, `text-disabled`, `text-link`, `border-subtle`, `border-hairline`,
  `border-container`, `border-control`, `action`, `action-hover`, `action-subtle`, the radius and
  type tokens). Each takes a value per theme.
- These existing names become aliases, so old call sites follow the themes: `trace-gap` →
  `pastel-red-ink`; `trace-limitation` → `pastel-amber-ink`; `trace-note` → `pastel-blue-ink`;
  `better-mark` → `pastel-green-ink`; `worse-mark` → `pastel-red-ink`. New code uses the pastel
  names.
- Theme selection: `<html data-theme="light|dark|dim">`. The stored choice is
  `localStorage["credit-os:theme"]`, one of `system`, `light`, `dark`, `dim`; absent means
  `system`. `system` resolves to `light` or `dark` by `prefers-color-scheme`; Dim is chosen only
  by the user.
- `docs/design/preview/check-render.cjs` and `screenshot.cjs` take `--theme light|dark|dim`.
- Contrast, checked by `web/src/styles/theme.test.ts` in all three themes: every `-ink` on its
  own `-fill`, and every `-ink` and text token on `surface-card`, `surface-raised` and
  `surface-subtle`, at 4.5:1.
- No hex, `rgb()` or `oklch()` colour is written outside `theme.css`. A session that needs a
  token that does not exist reports it; it never adds one.

#### 1.9.2 Delta badge (owner: S2)

File `web/src/components/kit/DeltaBadge.tsx`.

```ts
export type DeltaTone = "better" | "worse" | "flat" | "none"; // the union `tone()` returns in pages/connected/signal.ts

export interface DeltaBadgeProps {
  /** `changeText(change, unit, comparison)` output, e.g. "+7.1% YoY". The badge formats nothing. */
  text: string;
  /** 1 a rise, -1 a fall, 0 no change. Sets the arrow. */
  sign: -1 | 0 | 1;
  /** `tone(key, change, current, prior)` output. Sets the colour role. */
  tone: DeltaTone;
  /** The sentence a screen reader hears, e.g. "fell 0.95x year on year, better". */
  label: string;
}

export function DeltaBadge(props: DeltaBadgeProps): ReactElement;
```

- Colour: `better` → `pastel-green`; `worse` → `pastel-red`; `flat` and `none` → `pastel-grey`.
- Arrow: up for `1`, down for `-1`. For `0` no arrow is drawn (**proposed**; owner to decide).
- The caller computes nothing new: `text` comes from `changeText`, `tone` from `tone`. When
  `changeText` returns `null` (no prior period) the caller renders no badge.
- Money is growth in %, a margin or rate in bps, a multiple in x. That is `changeText`'s job,
  and no session changes `changeText`, `tone`, `displayNumber`, `periodLabel` or `basisTag`. A
  need to change one is reported, not done.

**The direction rule** (amended on the owner's word, 2026-12-02: C-D5-2 (c), with the
coordinator's C-D6 on the owner's delegation; built as T15, after L-S3b and L-S6b). `tone()`
and Coverage's `changeTrend` (`coverage/direction.ts`, D-12) follow one table, so a delta badge
and Coverage's Trend filter never disagree on the same measure and figures. Every `tone()` key
is in it. `DESIGN.md`'s direction table states the rows for readers, except net debt, liquidity
and free cash flow, which `tone()` has held since the freeze and that table does not list. A
row changes there and here together, on the owner's word. This is the only change to `tone`
since the freeze, and the bullet above still holds for every session.

| Measure | Better when | Endpoint rule | `tone()` key | Coverage field |
|---|---|---|---|---|
| Total debt / EBITDA | lower | zero or above | `leverage` | `cp-1/leverage/total-debt-ebitda`; CP-1 "gross leverage" |
| Net debt / EBITDA | lower | zero or above | `net_leverage` | `cp-1/leverage/net-debt-ebitda`; CP-1 "net leverage" |
| EBITDA / cash interest | higher | zero or above | `coverage`, `interestCover` | `cp-1/interest-cover/ebitda-cash-interest`; CP-1 "interest cover" |
| Undrawn committed facilities | higher | none | `undrawn` | `cp-1/liquidity/undrawn-committed-facilities`; CP-1 "undrawn committed facilities" |
| Committed resources | higher | none | `committed_resources` (new) | `cp-3c/refinancing-need/committed-resources` |
| Revenue | higher | none | `revenue` | `cp-1/revenue-and-ebitda/revenue`; CP-1 "revenue" |
| Adjusted EBITDA | higher | none | `adjusted_ebitda` | `cp-1/revenue-and-ebitda/adjusted-ebitda`; CP-1 "EBITDA adjusted" |
| Covenant headroom | higher | none | `covenant_headroom` (new) | CP-4 "tightest test headroom" |
| Trigger headroom | higher | none | `trigger_headroom` (new) | CP-2H "notches to next trigger" |
| EBITDA margin | higher | none | `ebitda_margin` | none |
| Added interest from a rate shock | lower | none | `added_interest` | none |
| Gross debt | lower | none | `gross_debt` | none |
| Net debt | lower | none | `netDebt`, `net_debt` | none |
| Liquidity | higher | none | `liquidity` | none |
| Free cash flow | higher | none | `freeCashFlow`, `free_cash_flow` | none |

- Fields. A quoted Coverage field is a typed field (`<module>/coverage-data/<name as a slug>`)
  and has its direction only in the module named: the same name written by another module
  (CP-2 levels, CP-2A stressed figures) has none. Cash, debt maturing, yield and every
  other measure, key or field have no direction.
- "None" in the last column means the badge passes no key for any Coverage field of that
  measure and Trend gives it no direction, so Coverage's "EBITDA margin", "net debt", "total
  debt" and "FCF" have none in the badge and in Trend alike. A Coverage field is mapped only
  where the table names it.
- Endpoint rule. The endpoints are the two figures the change runs between. The three multiples
  (the two leverage rows and EBITDA / cash interest) have a direction only when both endpoints
  are read and neither is below zero. A zero endpoint is judged: leverage from `0.50x` to
  `0.00x` is better and from `0.00x` to `0.50x` worse. A negative endpoint at either end, or
  one that cannot be read, gives no direction: leverage from `–0.50x` to `1.50x`, and cover
  from `–0.70x` to `–0.20x`, which EBITDA of –70 gives when cash interest goes from 100 to
  350, so the rise is not an improvement. No other row reads its endpoints.
  `tone(key, change)` called with neither endpoint reads the row's direction alone; a caller
  that draws the change of one of the three multiples passes both.
- Verdict. With a direction and a change that can be read, a move the better way is `better`,
  the other way `worse`, and no change is `flat` ("no change" in `changeTrend`). With no
  direction, or a change that cannot be read, `tone()` returns `none`, and `changeTrend` words
  the move "up", "down" or "no change" with no colour. The two agree when both say better, both
  say worse, or neither does.
- Coverage's badge passes the key in its field's row, and no key for a field with no row.
- What changes: `tone()` gains the three keys marked new and judges a zero leverage endpoint
  (it returned `none`). Coverage's `changeTrend`, its `verdict` and the saved-screen reader
  (`react_frontend/screens.py` `trend_word`) give EBITDA / cash interest with a negative
  endpoint no direction (they judged it by the sign of the change); nothing else in them
  changes.

#### 1.9.3 Metric tile (owner: S2)

File `web/src/components/kit/MetricTile.tsx` (the older static library keeps its own
`LibraryMetricTile`; the names do not collide).

```ts
export interface MetricTileProps {
  label: string;
  /** `displayNumber` output, e.g. "2.80x". `null` means no figure: the tile renders nothing. */
  value: string | null;
  /** A second value on the tile, e.g. "PF 6.02x". */
  proForma?: string;
  /** `periodLabel` output, e.g. "FY24". */
  period: string;
  /** `basisTag` output, or `null` when the basis is unread. */
  basis?: string | null;
  /** Omitted or `null` when there is no prior period. */
  delta?: DeltaBadgeProps | null;
  /** The band text is the tooltip, e.g. "5.5x–7.0x warm band". */
  temperature?: { level: "warm" | "hot"; band: string } | null;
  /** The tile's source icon: a `TraceControl` or `TraceButton` element (§1.9.4). */
  source: ReactNode;
  /** Makes the whole tile a link (hover lift). */
  href?: string;
}

export function MetricTile(props: MetricTileProps): ReactElement | null;
```

Layout is §1.7.1. The tile never draws a tint, a band word, a "Better" pill, a "from X" line or
a basis sentence.

#### 1.9.4 Source icon (owner: S2)

The API is the one already in `web/src/pages/library/parts/` at `cb32b513d`. It is frozen as it
stands; S2 changes the look and the pane, not a signature.

```ts
// TraceParts.tsx
export type TraceState = "gap" | "limitation" | "note" | "source";
export function traceState(trace: Partial<SourcedTrace>): { state: TraceState; count: number };

// TraceControl.tsx
export function TraceControl(props: { trace?: string | null; label: string }): ReactElement;
export function TraceButton(props: {
  label: string;
  open: () => void;
  status?: { state: TraceState; count: number };
  children?: ReactNode;
  labelWithState?: boolean;
}): ReactElement;
```

- State priority, first that applies: gap, limitation, note, source.
- Look: gap a `pastel-red-ink` triangle; limitation a `pastel-amber-ink` diamond (the 21st.dev
  glyph); note a `pastel-blue-ink` "i"; source `pastel-grey-ink`. A 32 px target.
- The count is drawn when above one. The accessible name carries the state and count
  ("Sources · 2 limitations").
- A row with a run trace uses `TraceControl`. A row with none (an admin list, a Library or
  Coverage cell flagged by a check) uses `TraceButton` with its own `status` and `open`.
- A module's gap and limitation counts come from S3's gap reader (§1.9.9; its function names
  are in S3's report), never from a count the module wrote. S7's period-kind reader
  (`web/src/utils/periodKinds.ts`) and S5's row-windowing hook are named the same way, in their
  owners' reports.

#### 1.9.5 Chips: period, case and status (owner: S2)

Files `web/src/components/kit/ToggleChips.tsx`, `PeriodChips.tsx`, `StatusChip.tsx`.

```ts
// ToggleChips.tsx — one row of chips, one selected (period, case)
export interface ToggleChipsProps<T extends string> {
  /** The group's accessible name, e.g. "Case". */
  label: string;
  options: readonly { value: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
}
export function ToggleChips<T extends string>(props: ToggleChipsProps<T>): ReactElement | null;

// PeriodChips.tsx
export type PeriodKind = "FY" | "LTM" | "Quarter";
export interface PeriodChipsProps {
  /** Only the kinds the run holds, in the order FY, LTM, Quarter. */
  kinds: readonly PeriodKind[];
  value: PeriodKind;
  onChange: (kind: PeriodKind) => void;
}
export function PeriodChips(props: PeriodChipsProps): ReactElement | null;
/** FY and LTM compare year on year; Quarter compares with the quarter before. */
export function comparatorFor(kind: PeriodKind): "YoY" | "QoQ";

// StatusChip.tsx — a pastel pill that always keeps its word
export type PastelRole =
  | "green" | "green-soft" | "grey" | "red-soft" | "red" | "amber" | "blue" | "violet" | "teal";
export interface StatusChipProps {
  /** `null` draws an outline chip with no fill, for a word not on a ruled scale. */
  role: PastelRole | null;
  children: string;
  /** Drawn after the word, e.g. "Material 1". */
  count?: number;
  /** Makes the chip a button, e.g. to open the pane on its gaps. */
  onPress?: () => void;
}
export function StatusChip(props: StatusChipProps): ReactElement;
/**
 * G-12; O-8 ruled (owner, 2026-12-02). Matching ignores case. A word not on the scale,
 * "Neutral" included, returns `null`: an outline chip that keeps its word.
 */
export function recommendationRole(word: string): PastelRole | null;
export function relativeValueRole(word: string): PastelRole | null;
```

- `ToggleChips` and `PeriodChips` return `null` when given no option. With one option the group
  is drawn with that chip selected (**proposed**; owner to decide).
- There is no separate YoY/QoQ control: the caller passes `comparatorFor(kind)` on.
- Recommendation (O-8 ruled, owner, 2026-12-02: "as S2 built it"): OW and Strong OW `green`,
  modest OW `green-soft`, MW `grey`, modest UW `red-soft`, UW and Strong UW `red`, "Requires
  more work" `amber`. "Neutral" is not on the scale: `recommendationRole` returns `null` for it,
  as for any other word, and the chip is drawn in outline with its word. Relative value:
  Attractive `green`, Fair `grey`, Unclear `amber`, Expensive `red`.
- The card's Figure | Table switch stays `Segmented` in `web/src/components/kit/Segmented.tsx`
  with its present props; S2 restyles it.

#### 1.9.6 Empty rule (owner: S2; G-5)

1. "Nothing collected" means every value a card or section would draw is absent or a stated gap
   ("Not supplied: …").
2. A card or section with nothing collected is not rendered: no heading, no frame, no `–`, no
   placeholder text, no "no data" card.
3. Its gap is counted on the module's source icon and listed in Evidence › What's missing, with
   the reason as written, or "not in this run" where the handoff has no such section.
4. A card with at least one figure is rendered. A missing value inside it is `–` with that
   row's icon in the gap state.
5. In code the rule has three forms and no other: a slot reader returns `null`; `MetricTile`
   with `value: null` returns `null`; `BentoCard` whose `children` is `null`, `undefined` or
   `false` returns `null`.
6. The grid closes the space (§1.9.7). A session never draws its own empty card.
7. A page with no rows at all (an empty Library, a Coverage screen that matches nothing) keeps
   its page-level empty state. That is a page state, not a card.

#### 1.9.7 Bento grid (owner: S2; G-6, G-24)

File `web/src/components/kit/Bento.tsx`. CSS grid, no library. The grid's export is `BentoGrid`
(owner, 2026-12-02): `web/src/pages/connected/report/overview/Tile.tsx` already exports a
`Bento`, imported by 19 files, and that one stays until its last importer moves to the kit. The
file name and the names `BentoSize`, `BentoProps`, `BentoCard` and `BentoCardProps` are as
before.

```ts
export type BentoSize = "metric" | "list" | "chart" | "table" | "prose";

export interface BentoProps {
  /** "module": rows of at least `--bento-row`. "terminal": `--bento-row-terminal` units (Coverage). */
  density?: "module" | "terminal"; // default "module"
  /** The region's accessible name, when the grid is a landmark. */
  label?: string;
  children: ReactNode;
}
export function BentoGrid(props: BentoProps): ReactElement;

export interface BentoCardProps {
  size: BentoSize;
  /** The card's name; the expand button reads "Expand <title>" and "Collapse <title>". */
  title: string;
  /** Allowed only on `chart` (owner's decision of 2026-12-05). Widens the card to the full row.
   * Not kept on reload. */
  expandable?: boolean;
  /** Columns of 12, overriding `size`. For the Coverage layout only: 4, 8 or 12. */
  span?: 4 | 8 | 12;
  /** Row units in the "terminal" density. */
  rows?: number;
  children: ReactNode;
}
export function BentoCard(props: BentoCardProps): ReactElement | null;
```

- The grid has 12 columns, `gap: var(--bento-gap)`, `grid-auto-flow: row dense`.
- One cell is 3 columns at 1280 px and wider and 4 columns below 1280 px (**proposed**).
- Spans: `metric` 1 cell; `list` and `chart` 2 cells wide; `table` the full row; `prose` 2 cells
  wide and 2 rows tall. A wide chart is a `chart` with `expandable`, or a `table`-sized card.
- Source order is the slot order of §4. Dense packing may lift a later card into a gap; focus
  order follows the source order.
- `BentoCard` applies the empty rule (§1.9.6) and the depth tokens (`shadow-card`, hairline).

#### 1.9.8 Table shape and select (owner: S2; landing L-S2a; G-11, G-19, G-31)

New files `web/src/components/application/table/data-table.tsx` and
`web/src/components/base/select/select-menu.tsx`, beside the existing `Table` (`table.tsx`) and
`Select` (`select.tsx`), which use `react-aria-components` (already pinned; no new package).
`DataTable` and `SelectMenu` are typed fronts for those two components and draw through them;
neither is a second table or select. `Table`, its parts and `Select` keep their present
signatures, because pages S2 does not own call them (Signal settings, Calendar, the older
static library); S2 changes their look to §1.7.6 and §1.7.10. A table or select that S3, S4, S5
or S6 adds or rebuilds uses the two exports below; no session draws a table shell or a select
of its own.

```ts
// data-table.tsx
export interface DataTableColumn<Row> {
  /** Stable id. The sort state names a column by it. */
  key: string;
  /** The heading text. */
  header: string;
  /** Optional (S6 Q11): help for the heading, drawn as a tooltip and as its accessible description. */
  help?: string;
  /** "end" right-aligns the heading and its cells. Default "start"; `numeric` implies "end". */
  align?: "start" | "end";
  /** A figure column: tabular numerals, right-aligned (§1.4). */
  numeric?: boolean;
  /** The heading is a sort control and shows the sort direction. */
  sortable?: boolean;
  /** Keeps the column in view when the table scrolls sideways (Coverage's Issuer column, §6.3). */
  pinned?: boolean;
  /** The cell. `null`, `undefined` or "" is a missing figure and is drawn `–` (§1.2). */
  cell: (row: Row) => ReactNode;
}

export interface DataTableSort {
  column: string;
  direction: "ascending" | "descending";
}

export interface DataTableProps<Row> {
  /** The table's accessible name. */
  label: string;
  columns: readonly DataTableColumn<Row>[];
  /** Drawn in the order given. The table never sorts, filters, groups or windows rows. */
  rows: readonly Row[];
  /** A stable id per row. */
  rowId: (row: Row) => string;
  /** The sorted column and its direction; `null` or omitted when no column is sorted. */
  sort?: DataTableSort | null;
  /** Called when a sortable heading is pressed. The caller reorders `rows`. */
  onSortChange?: (sort: DataTableSort) => void;
  /** A data row's height in px (§1.4): 40 report (default), 36 Library, 32 compact or Coverage. */
  rowHeight?: 40 | 36 | 32;
  /** The header row stays at the top of the scroll box, which the caller then owns. */
  stickyHeader?: boolean;
  /**
   * A row for which this returns an element is drawn as one cell across every column, and
   * `cell` is not called for it: a group header, or the open part of an expanded row. A full
   * row is as tall as its content, not `rowHeight`.
   */
  fullRow?: (row: Row) => ReactNode;
  /** Optional (S5 Q12): the whole table's row count, drawn as `aria-rowcount`. */
  rowCount?: number;
  /** Optional (S5 Q12): the row's place in the whole table, drawn as its `aria-rowindex`. */
  rowIndex?: (row: Row) => number;
}

export function DataTable<Row>(props: DataTableProps<Row>): ReactElement | null;

// select-menu.tsx
export interface SelectMenuOption<T extends string> {
  value: T;
  label: string;
}

export interface SelectMenuProps<T extends string> {
  /** The field's name: always the accessible name, drawn above the control unless `labelHidden`. */
  label: string;
  labelHidden?: boolean;
  options: readonly SelectMenuOption<T>[];
  /** `null` when nothing is chosen; the control then reads "Select", as `Select` does today. */
  value: T | null;
  onChange: (value: T) => void;
  disabled?: boolean;
}

export function SelectMenu<T extends string>(props: SelectMenuProps<T>): ReactElement | null;
```

- Look: §1.7.6 for the table, §1.7.10 for the select. The table formats nothing: a figure cell
  holds `displayNumber` output and a change cell holds a `DeltaBadge`; one fact per cell; the
  source icon is the caller's last column. `Table.Cell` draws a missing child as "n.a." today;
  `DataTable` draws `–`.
- Sorting: pressing a sortable heading calls `onSortChange` with that column, ascending first
  and descending on the next press. The table never reorders rows. Where a caller sorts, a row
  whose figure in that column is missing sorts last in both directions (G-19 for Library;
  **proposed** for every other sortable table).
- Scroll: by default `DataTable` draws its own sideways scroll box, named by `label` and
  focusable. With `stickyHeader` it draws none: the header sticks to the caller's scroll box,
  which the caller names and makes focusable (`check-render.cjs` fails otherwise). A `pinned`
  column stays in view in both cases, and a focused cell is never hidden under it (§6.3).
- Expandable row: the caller owns which rows are open. It draws the control in a cell (a button
  carrying `aria-expanded`) and adds the open part to `rows` as a full row beneath its parent.
  A collapsible group header is a full row in the same way. The place and words of the control
  are **proposed** by the session that draws it (O-19).
- Empty rule (§1.9.6): with no rows `DataTable` returns `null`; it never draws a "no data" row.
  `BentoCard` cannot see inside a `DataTable` element, so a card whose table would have no rows
  is dropped by its slot reader returning `null` (§1.9.6 item 5); the table is not a fourth
  form of the rule. A page with no rows draws its page-level state (item 7). `SelectMenu`
  returns `null` when given no option (**proposed**, as the chips of §1.9.5 do).
- `labelHidden` is **proposed**: no ruling fixes where a select's label is drawn; the accessible
  name is always `label`.
- S5's Library table composes S2's `application/table` through `DataTable` from L-S5b: S5's
  model orders, filters and groups the rows; its windowing hook passes only the rows in view and
  keeps the space for the rest outside the table, in the scroll box it owns (`stickyHeader`);
  group headers and open rows are full rows. Before L-S2a it copies nothing from this
  contract's component.
- Row count and index (additive amendment, S5 Q12; coordinator, 2026-12-02, under the owner's
  `/goal`): `rowCount` and `rowIndex(row)` are optional. `DataTable` draws `rowCount` as the
  table's `aria-rowcount` and `rowIndex(row)` as each row's `aria-rowindex`, as the caller
  gives them; it computes neither. A caller that passes neither is unchanged.
- Header help (additive amendment, S6 Q11; coordinator, 2026-12-02, under the owner's
  `/goal`): `help` is optional. `DataTable` draws it as a tooltip trigger on the heading and
  as the heading's accessible description; the heading stays the sort control. A column
  without `help` is unchanged. Built by S2 in L-S2b; Coverage's header legend (§6.3) uses it.
- Dependants: S3, S4 (the admin page), S5, S6, WP.

#### 1.9.9 Gap reader rows (owner: S3; landing L-S3a; G-16, G-5, G-8)

File `web/src/pages/connected/report/gapReader.ts` (new, beside `EvidenceGaps.tsx`). One reader
returns every gap, limitation and unfilled slot of a run as rows of one shape. The row is frozen
here; the reader's function names and arguments are in S3's report.

```ts
export type GapReaderKind = "register-gap" | "limitation" | "unfilled-slot";

/** The four words of §3.2 item 2. */
export type GapReaderSeverity = "Critical" | "Material" | "Minor" | "Scope limit";

export interface GapReaderRow {
  kind: GapReaderKind;
  /** The module whose handoff holds the row, as the run's output entry names it. */
  module: string;
  /** A register gap's severity by §3.2 item 2 (no word read: "Minor"); else `null`. */
  severity: GapReaderSeverity | null;
  /** The words a list draws, as written (below). */
  reason: string;
  /** Rows with one key are one row (below). */
  dedupKey: string;
}
```

- `module` is a code for matching: a page draws the module's name, never the code.
- `register-gap`: one titled row of a module's gap register, or of any other table or passage
  that a gap list reads on `design/base` when the fix starts (§3.2 item 2). `reason` is the
  gap's title as written. A gap row without a title gives no row; it is reported among the
  run's checks (§5).
- `limitation`: one limitation a module wrote under its Limitations heading, read as
  `runLimitations` reads it on `design/base` (a `Lead:` line belongs to its paragraph and is not
  a second row; a method note is not a limitation; an earlier-format handoff's summary
  limitation is one). `reason` is the limitation as written.
- `unfilled-slot`: one template slot nothing fills (§3.1, §1.9.6), produced by S2's helper in
  `report/leads/kit/` (its name is in S2's report). `reason` is the slot's label, a colon and
  the reason as written, or "not in this run" where the handoff has no such section (the form
  is **proposed**). The reader takes these rows as an argument and returns them among its own;
  it does not look for unfilled slots itself.
- `severity` is `null` for a limitation and an unfilled slot because no ruling gives either a
  severity (**proposed**); they are in no severity count.
- `dedupKey`: the reader returns one row per key, the first in the run's module order. For a
  register gap and a limitation the reader builds the key from the module, the kind and the
  written words. For an unfilled slot S2's helper builds it as the module, `unfilled-slot` and
  the slot's name, joined by `|`. The key carries the module, so a limitation two modules both
  write is two rows and each module's icon counts its own (**proposed**; `runLimitations` on
  `design/base` keeps such a limitation once for the run).
- Counts and lists. Each is computed from the reader's rows and from nothing else; no page reads
  a gap table, a Limitations section or a module-written count by another path:
  - a count by severity (the Clearance card's chips, Evidence › Trust, the What's missing grid)
    is the number of `register-gap` rows with that severity;
  - a module's source icon counts its `register-gap` and `unfilled-slot` rows as gaps and its
    `limitation` rows as limitations, and takes its state by §1.9.4's priority;
  - Overview's "N limitations" is the number of `limitation` rows of the run;
  - What's missing lists every row, and its limitations grid lists the `limitation` rows.
- A count the module wrote is never drawn as the count. A written count that disagrees is not
  drawn on any page; it is kept in Evidence › Audit only (O-6, owner, 2026-12-01).
- A figure's own icon keeps `traceState` (§1.9.4). This contract covers the counts and lists of a
  module and of a run.
- S3's reader may carry further fields its lists need (area, the written severity words, the
  trace). They are named in S3's report and are not frozen here.
- Until L-S3a is on its branch, S2's helper returns this shape and exports no type of its own
  (Fallow fails on a duplicate export name); from then on it imports `GapReaderRow`.
- Dependants: S2 (the source icon's counts, Overview's link, the unfilled-slot helper), S3's own
  Clearance card, Trust and What's missing.

## 2. Shell (D-46, D-47)

- A left panel: a 56 px rail with the logo symbol at its top (icon only), then icons for
  Coverage, Library, Signal, Runs, in that order. It opens to 240 px on hover or keyboard focus,
  showing "Credit OS" beside the logo and labels beside the icons, and can be pinned (kept per
  browser).
  At its foot: Account & settings, Help, the account menu (theme: System, Light, Dark, Dim;
  display density; sign out) and, for an
  admin, Admin. Coverage is the page the application opens on.
- A slim top bar: search (`⌘K`), Start run (the one primary action), Notifications with an unread
  count. No area links in the top bar.
- The report header: issuer, a run switcher (`Deep · Sep-24 ▾`: the issuer's runs with date,
  pathway and state, and "Compare with…", which opens Changes), the page tabs (§1.7.4: no
  counts) and a jump menu for the current page's sections (§1.7.10). No loose switch or
  "Earlier runs" link.
- Keyboard: the panel is one landmark, each item reachable by Tab, the open state announced; the
  skip link still reaches the content.

## 3. Fixed layouts and typed module output (D-15, D-34, D-38, D-41, D-44, D-49)

### 3.1 Layout

Each module has one template: an ordered list of named slots. A slot is filled from a typed
table or field of the module's handoff, or by a reader for an older handoff; a slot nothing fills
is not drawn; its gap is counted on the module's source icon and listed in
Evidence › What's missing with the reason "not in this run". A handoff section no
slot uses is listed under the module's Records and under Evidence › Audit, never in the main
flow. Two runs of different shape show the same page apart from their gaps.

Every module page: header (name, state, source icon with the module's gap and limitation
counts, confidence gauge §1.7.3), Bottom line and Key findings (§1.7.8), the module's slots
(§4) as a bento grid (§1.7.9), the jump menu (§1.7.10; D-21: fixed short labels per module,
current section marked), Records.

Prose (D-34, amended 2026-12-01 by
[`docs/rulings/2026-12-01-lead-less-prose.md`](../../rulings/2026-12-01-lead-less-prose.md)): each
paragraph with a lead is drawn as its lead, opening to the paragraph. Bottom line and Key
findings are the exception: they are always open and follow §1.7.8. With no lead, the Overview
call is drawn open, and so is any other paragraph that repeats no figure shown on the page. A
paragraph with no lead that does repeat one sits behind its section heading as the control (the
ruling states the comparison). A module page's opening Bottom line paragraph with no lead is the
module's call and is drawn open (ruling item 5, a controller application of the owner's ruling).
Delivery writes no lead of its own.

### 3.2 What modules write (acceptance-checked; proved on the proof handoffs)

1. **Lead.** Every prose paragraph under Findings begins with a line `Lead: …` of at most 15
   words, a claim with its figure where it has one. CP-8's `Cross-run trajectory & summary` is
   exempt (`docs/rulings/2026-12-01-cp8-trajectory-lead-exemption.md`).
2. **Gap severity.** Every row of a gap register has `Severity`, one of `Critical`, `Material`,
   `Minor`, `Scope limit`, and a non-empty title. For older runs the reader maps written words by
   the first that matches, case-insensitive: "critical" → Critical; "material", "high" →
   Material; "scope", "use limitation", "use restriction", "boundary", "decision limitation" →
   Scope limit; "minor", "low", "medium" → Minor; none → Minor, with the written words in the
   pane.
   One gap reader serves every count and list: the module's source icon, the Clearance card,
   Evidence › Trust and What's missing. A count is the number of rows that reader returns for a
   severity. A count the module writes (for example in "Confidence inputs") is never drawn as the
   count; a written count that disagrees is not drawn on any page and is kept in Evidence › Audit
   only (O-6, owner, 2026-12-01). The reader reads every table that any of these lists reads on
   `design/base` when the fix starts (the union), so no gap listed today drops out. Its rows are
   frozen in §1.9.9.
3. **Coverage data.** One table per module, `| Field | Period | Value | Unit | Basis |`, the
   fields fixed below; a field the module cannot state is `Not supplied: <reason>`.

| Module | Fields |
|---|---|
| Financial foundation | revenue; EBITDA reported; EBITDA adjusted; EBITDA margin; capex; FCF; total debt; net debt; gross leverage; net leverage; secured leverage; interest cover; cash; undrawn committed facilities; fiscal year end; period kind and end date for each period; working capital; enterprise value; enterprise value date; equity value; each class's share of EV (% of EV) (EV, equity and % of EV each with the basis the module states, book or market value; EV and equity only as a source states them; one set at the latest End date, C-S7-1; O-9, ruled: Financial foundation writes all three and S7 adds them to the CP-1 contract in L-S7b) |
| Earnings changes | revenue growth YoY; EBITDA growth YoY; margin change |
| Earnings quality | add-backs as a share of EBITDA; quality-adjusted EBITDA; quality-adjusted leverage |
| Business & governance | sponsor; ownership type; segment count; largest segment's share of revenue |
| Fundamental credit | the scorecard level of each dimension, as written |
| Downside | stressed leverage, cover and FCF / debt, per case |
| Liquidity | runway in months; FCF / debt; cash conversion |
| Forward credit model | net leverage and cover for the next two forecast years, base and downside |
| Ratings & triggers | each agency's rating, outlook and date; notches to the next trigger |
| Legal & covenants | tightest test, its level and headroom; restricted-payment and debt basket capacity; MFN; each named blocker yes or no |
| Refinancing & LME | maturities in the next 24 months; maturities over liquidity; LME likelihood as written |
| Recovery & fulcrum | recovery by class; fulcrum class |
| Security selection | per instrument: rank, coupon or margin, maturity, size, price, yield, DM, spread, each agency's rating |

4. **Forecast lines** (Forward credit model's inputs block, per case and year, each optional
   with a reason): revenue by business unit; revenue; cost of sales or the issuer's own cost
   line; gross profit; operating expenses; EBITDA; add-backs; adjusted EBITDA; D&A; EBIT; cash
   interest; tax; working capital (the cash conversion bridge starts from Adjusted EBITDA, or in
   a year with no Adjusted EBITDA from Reported EBITDA, labelled as such, and then runs cash
   interest, cash taxes, working capital, other operating items as written, operating cash flow,
   capex, FCF; no unexplained residual is drawn; G-29's reconciliation check does not run for a
   year with no Adjusted EBITDA; owner, 2026-12-01); capex; FCF (replacing "cash proxy");
   dividends; debt repayment; closing cash; closing debt.
5. **Split cells** (D-38): Security selection's comparables and instrument tables, Refinancing &
   LME's paths (`Path | Feasibility | Likelihood`, each of Low, Medium, High or Not assessed) and
   Legal & covenants' baskets (`Basket | Type | Floor | Share of EBITDA | Ratio test`) are typed
   columns, one fact per cell.
6. **Periods** (G-29). Financial foundation, Earnings changes and Forward credit model write
   quarterly and LTM columns where the sources hold them, each column with its kind and end
   date in the Period table; a period kind the sources do not hold is not written, so
   Forward credit model (CP-2G) writes FY columns only: its flow base comes from Financial
   foundation (CP-1), which never heads a statement column with LTM, and its period chips
   offer only FY (§1.7.7; C-S7-3, C-D4-1).

The selected-method revision that carries each change is recorded as `METHODOLOGY-REVIEW.md`
requires. CP-1's `FY2024 / 2024-09-30` Period cell stays as it is (acceptance and matching depend
on it); only its drawing changes.

## 4. Report pages

Each line is a slot; the form is fixed. Decision numbers are in the ruling.

**Overview.** The call (Bottom line, §1.7.8; open where there is no lead, §3.1, O-20); the
confidence gauge cell; credit tiles (§1.7.1: gross leverage; net leverage as its own tile, the written pro forma on
that tile as its `proForma` (frozen `MetricTile`, §1.9.3; S2-Q1); cover; the
tightest covenant level on a scale, the current ratio `–` when not supplied; liquidity), with no
figure repeated elsewhere on the page; Key findings; the Clearance card (Evidence validation,
two cells); "Against the view" and "What would change it"; maturity wall; structure by rank;
downside (amounts by §1.2: `–$5m`); forward path; dates to watch; one link "N limitations". No
"What this run could not do" block.

**Financial foundation.** Period chips (§1.7.7); tiles; Margins and KPIs table (`Metric | FY23 |
FY24 | Δ YoY`, margins only, the last column a delta badge, no bar); earnings and debt (dumbbell;
its right column the delta badge); cash conversion waterfall (§3.2 item 4: it starts from
Adjusted EBITDA, or from Reported EBITDA, labelled as such, in a year with no Adjusted EBITDA);
maturities. No Periods card. The cash conversion waterfall's table has one fixed first row,
"EBITDA", in every run: when every period shares a basis it reads "EBITDA (<basis>)" with no
tags, and otherwise each figure carries its basis as a small word tag (Reported or Adjusted),
so no cell is blank or `–` for the other basis and `–` keeps its one meaning, a gap; the chart
names each period's first bar by its basis (C-D3-3). The capital structure ladder
(G-13) is the page's one debt-stack drawing, in place of the earlier debt stack item (C-R14): a stacked bar and a table `Class | Amount | Cum. lev | % EV`, rows Cash
(drawn negative), Secured, Unsecured, Subordinated, Net debt, Equity, EV. It reads the module's
debt stack and the EV, equity and % of EV the module writes. EV and equity are written only as
a source states them, each with its basis (book or market value) and the enterprise value
date. Each class's share of EV may be worked out by the module (module analysis, not delivery)
from a stated EV and the facility's stated amount, both named in Basis. One set is written, at
the latest End date (C-S7-1). The ladder's EV and Equity rows and its % EV column show
the latest End date, named, whatever period chip is selected; the debt-stack classes
follow the chip where the module writes that period (C-R18). A debt-stack class the
module writes in some periods but not the selected one is drawn, with that period's cell
`–` and the gap icon (§1.9.6 item 4, C-R16); a class written in no period is not drawn
(C-S7-5, C-D4-3). Amounts and cumulative leverage are drawn as written; the page
does not reconcile them and computes nothing. A capital-structure row the module writes as Not
supplied is not drawn (G-13); its gap stays in the trace and in Evidence (C-S7-5, in place of
the empty rule until written, for these rows) (O-9, ruled).

**Earnings changes.** Period chips (§1.7.7); Results table with a delta badge column; bridge
waterfall. **Earnings quality.** Leverage
ladder (`EBITDA basis | EBITDA | Leverage | vs reported`, bars from zero, the debt once in the
head, the alternative case a toggle); add-back table by support. **Peer benchmark.** Range strip
with the issuer marked; peers table.

**Business & governance.** Revenue mix: a donut by segment and a donut by end market for the
latest year, total and YoY in the head, growth by segment as bars; corporate and debt structure
chart (holders → parent → borrower → guarantor and non-guarantor subsidiaries, each debt
instrument beside its issuer with its amount, links marked Ownership, Guarantee, Security);
capital-allocation timeline (last 24 months to scale, earlier events behind a break, icon by
kind, size by amount, labels `SEI · $171m · May-24`, an LTM totals strip, the list under Table);
operating model flow (two lanes).

**Fundamental credit.** Ranked strengths and weaknesses (mirrored, `#1`–`#3`, Why and Credit
effect on separate lines, one linked figure chip each, blue and red edges with the words);
credit-risk transmission flow; outlook by horizon (12–24m, 3–5y, Downside, Management levers).

**Downside.** Scenario table (a column per case; rows Assumptions, Basis · confidence, Net
leverage with PF, Cover, FCF / debt); panels by measure with one severity scale (grey, light red,
dark red), dashed lines for the covenant level and the module's break points, each bar labelled
with its distance to the nearest line (`13.05x · +5.55x over 7.50x`), PF as a hollow mark; stress
flow (two lanes). Case names in title case.

**Forward credit model and Forecast.** One assumptions grid (`FY25E | FY26E | FY27E`; drivers
grouped Growth and margin, Cash uses, Financing, units in the row label; the base value, another
case beneath only where it differs; a case control Base, Upside, Downside, All). The model:
`<base>A | FY25E | FY26E | FY27E | CAGR or Δ | trend` (`<base>` the base period as written,
`FY2025` or the run's own base, C-S2-13; C-D4-2), rows P&L (§3.2 item 4, with growth and margin
rows), Cash flow, Balance sheet, Credit stats (gross and net leverage, cover, FCF / debt), thin
rules between groups, signed figures blue and red, credit stats with the temperature dot (§1.5;
G-3), one control bar (§1.7.4) holding the case chips, the period chips and "Show all rows".
Sources and uses waterfall for the selected year. What breaks:
the Downside reference lines. No list of notes under any chart. Credit-stat tiles compare
each forecast year with the last actual period the module writes, named in the badge (`vs FY2025`; `0.29x · –1.96x vs LTM` where a module writes LTM). The link "Open the forecast"
is a secondary button. "Chart tables from this run" is not on Forecast; it is under
Evidence › Audit.

**Legal & covenants.** Test ladder: one scale in x, each test a labelled line at its level, and
one mark for Financial foundation's reported net leverage labelled "reported net lev 4.88x · not
the tested ratio"; basket table (§3.2 item 5; capacity and usage `–` when not supplied, one note
for the table).

**Legal & covenants, Structure card** (G-13), a full row, in place of the Legal entities and
Intercreditor maps the page draws today. Left: the entity chain, holdings → borrower →
guarantors, top to bottom, entities as text (no white boxes), each link a pastel, labelled
connector (Ownership, Guarantee, Payment rank; each distinct connector word the module writes
keeps one pastel role, with its word; as built (O-19) the roles blue, violet, teal and amber are assigned in that order over the module's connector words sorted alphabetically (`web/src/pages/connected/report/leads/cp4.tsx`, `CONNECTOR_ROLES`), none of which means better or
worse here). The card draws Legal & covenants' own items, as written: the legal entities, the
intercreditor terms and the module's capital-structure section, drawn as its written table in
a fixed layout with nothing added (C-R15). It draws no class ladder:
Legal & covenants writes none, and the debt stack and its cumulative leverage are Financial
foundation's ("Chart data: debt stack"). The ladder is drawn on Financial foundation's page.
The card carries two links: one to the ladder there, and one to Evidence validation's "Map:
support and contradiction", whose map it does not draw (`AGENTS.md`: text written for
another module is drawn nowhere; it wins over G-13's ladder as over its map). Delivery adds
no analysis: the page computes nothing, and no `AGENTS.md` exception is made (O-9, ruled).

**Refinancing & LME.** Need by year (maturities against committed resources);
paths grid (Feasibility across, Likelihood up, chips blue to red from consensual to coercive,
"Not assessed" in one row beneath). **Recovery & fulcrum.** Waterfall by class with the fulcrum
marked. **Security selection.**
**Recommendation by instrument** (G-11): a table (§1.7.6) `Instrument | Rank | Price | Yield |
RV | Recommendation | ⓘ`. One value per cell. Price to 2 dp; yield to 2 dp with `%`. No bars,
no "rounded" text. Header caption "Prices as of <date>" (`31 Mar 2025`). A missing price is
`–` and the row's icon is in the gap state. Rank short forms: First lien `1L`, Senior unsecured
`SU`, Second lien `2L`, Subordinated `Sub` (as built, O-19); any other rank as written. RV and
Recommendation are chips (§1.7.5, §1.5). "Strong OW" is green as OW is and "Strong UW" red as
UW is; a module word not on the scale, "Neutral" for one, is an outline chip that keeps its
word (O-8, ruled, owner, 2026-12-02; §1.9.5).
Comparables table (`Comparator | Rank | Moody's | S&P | Fitch |
Mat | Size | YTM | 3Y DM | Δ vs reference`, the issuer's instrument pinned first, peers then
benchmarks, Δ as a delta badge in its own column, no bar: G-7, G-11) with a DM-against-maturity
scatter; instrument matrix (terms
in a header line, Fundamental, RV and Structural chips in blue, red or grey with their words, the
final bucket a badge, rationale behind "Why"). **Ratings & triggers.** Agencies as columns;
trigger ladder (a status naming a past action is marked or set apart:
`docs/rulings/2026-12-01-unsettled-rating-status.md`). **Market-implied risk, Liquidity,
Research questions, Source readiness, Evidence validation, Committee decision.**
Their present leads on the fixed template, under §1.

**Rates, FX & hedging.** Rate shock: grouped bars per shock (before hedges, after hedges, each labelled with its
amount), with the change after hedges as a delta badge (`changeText` on the two amounts;
text `–37.5% vs before hedges`, as built, O-19; colour by §1.5, O-10). A shock whose
after-hedge figure is missing draws only its before bar, with the gap icon. Hedged and unhedged
split: one 100% bar, two pastel roles, each segment labelled with amount and share. Hedge terms:
an always-open table `Instrument | Covered | Rate/strike | Maturity`, with the module-written
Notional column added (O-11, ruled). All-in cover and currency share are not drawn when not
collected.

**Evidence validation.** **Clearance card** (G-17), two cells. Left: the status as a status badge (§1.7.5;
roles Passed `pastel-green`, Restricted `pastel-amber`, Blocked `pastel-red`, as built, O-19;
a status word outside the module's own set is drawn as written, in outline). Right: chips
"Critical n", "Material n", "Minor n" (roles red, amber, grey, as built, O-19), counted by §3.2
item 2's reader; each opens the pane on its gaps. A fourth chip, "Scope limit n", grey, is
drawn too; all four chips are always drawn, a zero drawn as 0 (O-7, ruled).

## 5. Evidence (D-44, D-45)

Four tabs. **Trust** (the page opens here): counts by severity, from §3.2 item 2's reader; the
five highest gaps as one
line each; source coverage as a timeline of documents by period and type, supplied against
required; checks passed of checks run. **Find a figure**: search any figure or statement of the
report by words or digits; a result gives module, period, document, page and line and opens the
pane. **What's missing**: a severity by module grid of counts that filters a table `Severity |
Gap | Module | Area | trace`, one row per gap, no group headers, with each module's limitations.
It also holds the limitations grid that was Overview's "What this run could not do", one row per
module limitation.
**Audit**, closed by default: handoffs, hashes, the run record, script checks, unused handoff
sections and the chart tables from this run (moved from Forecast). A gap row without a title is
reported among the run's checks, not drawn as a gap.

## 6. Coverage (D-3 to D-17)

### 6.1 Sources

1. Handoffs: the typed Coverage data tables (§3.2), with readers for older runs; an older run's
   absent field is "not in this run".
2. The RV book (§6.2), labelled "RV book" with its read time.
3. Ratings entered at run start, dated, only where the RV book has none for the issuer.

### 6.2 RV book reader and admin (D-5, D-6, D-8, D-43)

Admin only (Account & settings › Admin; no reader sees it): workbook path; interval (default 60
minutes, 15 to 1,440); on or off; last successful read, row count per tab, last error; read
history; the credit temperature bands; the tab → BICS mapping table; the alias list; the
unmatched list; header-change reports; the OpenFIGI switch and flags (§6.2a).

The source is the desk's RV book `.xlsx`, saved by the desk after it refreshes its formulas
(whether `.xlsm` is also accepted is owner to decide; the real file's type is not verified).
The application opens it read-only, reads each cell's saved value, and never recalculates,
refreshes or writes it. A formula cell with no saved value is not supplied. A `.csv` file is not
accepted: G-21 replaces the flat file of one row per instrument, and the RV book is a workbook
of tabs. The `.csv` sheets under `tests/fixtures/market-data/` are fixtures a test builds a
workbook from.

Each sheet is searched for an issuer table by header name. Header names are matched
case-insensitively after spaces are collapsed, and these forms are one header: `Bloomberg` and
`Bloomberg ID`; `Rating` and `Ratings`; `Size` and `Size ($Mn)`; `Δ1D` and `Δ 1D` (likewise
1W, 1M, 3M, 6M, 1YR, YTD). The headers are: Company, Borrower Name, Core Business Description,
Sub-Sector, Sub-Group, Public/Private, Bloomberg, FIGI, Loan Type, Ranking, Rating, Size,
Margin, Maturity, Bid, Ask, Δ1D, Δ1W, Δ1M, Δ3M, Δ6M, Δ1YR, ΔYTD, Mid YTM, Mid 3Y DM, and the
optional `BICS_LEVEL_1_SECTOR_NAME` and `BICS_LEVEL_2_INDUSTRY_GROUP_NAME`. All 25
issuer-layout headers are required; the two BICS columns are optional. A tab in the second ("peers") layout is not read; it reads "peer
layout: not read" (O-13, ruled).

`#N/A N/A`, `#N/A Field Not Applicable`, `#NAME?` and any other error token are not supplied,
never zero; the token is kept for the admin. A real `0` is zero. Values are drawn as the RV book
gives them, under §1.2.

A tab read at the last good read whose header row no longer matches keeps its last good rows,
and the admin sees "header changed: <tab>, missing <headers>". A file that cannot be read keeps
all last good data and records the error. A value is stale after one missed read; stale values
stay visible with a mark.

Sectors (G-20): L1 = `BICS_LEVEL_1_SECTOR_NAME`, L2 = `BICS_LEVEL_2_INDUSTRY_GROUP_NAME`, as
written. Where both are blank, L1/L2 come from the admin's tab mapping table. Where neither
gives a value, the issuer is "Unclassified". A BDP value outside the owner's BICS list is used
as written and listed for the admin. L3 = Sub-Sector. Sub-Group is kept for peer matching.
For an issuer the RV book does not hold, L1 and L2 read "Unclassified" and L3 is the run's
own catalogue sector, labelled as the run's (O-22, ruled).

The index-statistics block and the sector-average blocks are read by their own header rows
(the shapes in `tests/fixtures/market-data/index-statistics.csv` and
`*-ratings-average.csv`) and feed Coverage's side panels.

Matching (G-22): Borrower Name exact, then Company exact, then an admin alias. No fuzzy match.
The matched row's Bloomberg ID and FIGI are stored with the issuer. Later reads match the
stored FIGI first, then Borrower Name, Company and alias (O-14, ruled). Unmatched rows are
"Unclassified" and listed for the admin.

The path is validated (absolute, a regular file, no link) and never shown to readers.

### 6.2a OpenFIGI check (new, G-23)

An admin switch, off until an admin turns it on. When on, after each successful RV book read
(whether it starts on its own or by an admin button is owner to decide) the server sends the
FIGIs that are new or changed since the last check, in batches, to OpenFIGI's documented
endpoint, with the API key from the server's environment. Only FIGIs are sent; no name, desk
field or issuer detail leaves the server. Requests keep to the documented rate and batch limits
for that endpoint (the controller fetches the current docs; O-15).

Flags, per FIGI: not found; the returned name differs from Borrower Name (the comparison rule
is owner to decide; no fuzzy match); the same FIGI stored under two issuers (checked locally);
marketSector is not Corp or the security type is not a loan or bond type (the accepted type
list is owner to decide). A flag never changes a stored identifier. A flagged row's source icon
is in the limitation state with the flag in the pane. A failed request records "check failed:
<reason>" for that batch, logs it, and leaves earlier flags as they were.

### 6.3 Page (D-7)

A 12-column bento with 32 px rows. It is built from the R16 Coverage page, which landed
through PR 308 (`c3c1c967d` on `main`; L-R16, `e4e01d467` on `design/base`; O-4 ruled, owner,
2026-12-01); what R16 settled and G-24 does not change stays.

- **Top strip** (12 columns): saved screens; "RV book · read hh:mm" (with the stale mark);
  period group; the count of issuers with no end date (§6.4); search; filter chips
  (`https://21st.dev/@andrewlu0/components/filters`) for
  rating (composite or one agency, with NR), sector L1/L2, tenor bucket, DM, spread and yield
  ranges, ranges for net leverage, cover and liquidity, trend (measure, YoY or QoQ, better,
  worse, no change), pathway or state, news in the last 7 days.
- **Main** (8 columns): the issuer grid, a row per issuer. Default columns Issuer, L1/L2, Rating,
  3Y DM, Δ DM 1M, YTM, Net lev, Total lev, Senior lev headed "Secured lev" (§7, O-18; each leverage with a delta badge), Cover,
  News. Sort, pinned header, 32 px rows, and a column chooser over every Coverage data field,
  the three agency columns and the RV-book market fields. A credit metric in a band carries the
  temperature dot (§1.5; G-3). An issuer with no figure for the period group shows `–`; there
  is no "issuers left out" text block (issuers with no end date are the top strip's count,
  §6.4).
- **Side** (4 columns, stacked): a scatter of any numeric field against DM, spread or yield (DM
  first), points labelled on hover, the fitted line (§6.5) off by default; RV-book sector
  averages; index stats; the selected issuer's panel (its figures against the group's
  quartiles, nearest peers by D-14, the latest three Signal stories, "Open report"). The
  "Open <issuer> panel" button in the pinned Issuer cell selects the issuer and fills that
  panel (pressed while selected; no row tint; S6-Q12); the issuer's name opens its report.
  Each panel can expand to 12 columns and has a compact/detailed depth toggle. Trend is a
  panel: small multiples of one measure over the issuers' reported periods.
- The legend is in header tooltips. No paragraph of legend text, and no warm or hot words.
  A tooltip still names what a colour or mark means, so colour is never the only signal.
- Kept from R16's rulings: the Issuer column stays pinned when the grid scrolls sideways, and
  a focused cell is never hidden under it; position against the group median uses hollow marks
  (△ above, ▽ below, ○ at the median), and an arrow inside a delta badge means change only;
  a missing figure has one reason on grid and panel ("no figure in this period group" where
  the issuer states the field in another group, the typed-state words only where it states it
  in none); the reply's `newsError` is drawn, never read as "not linked"; a peer is labelled
  "closest net leverage" only when the issuer has a net leverage figure.
- Charts: `https://21st.dev/@paceui/components/tanstack-charts-pinned-nested-chart-tooltip`,
  `https://21st.dev/@paceui/components/tanstack-charts-parallel-coordinates`. Force network and
  treemap are later.
- RV-book market metrics live here and in the L3 drill-down, not in Library.

§6.4 to §6.7 stand.

### 6.4 Periods (D-2, D-10)

A period group is a kind (FY, LTM, quarter, half, nine months) and a calendar quarter of ending.
An issuer belongs through its Period table end date. Example: FY ending 2024-09-28 and FY ending
2024-09-30 are one group (FY, 2024 Q3); FY ending 2024-12-31 is another (FY, 2024 Q4); an LTM
ending 2024-09-30 is not in the FY group. The control offers the groups newest first as
`LTM · Q3-24 (7 issuers)`, opening on the newest group holding the most issuers. An issuer with
no end date belongs to no group. Such issuers are one count in the top strip (§6.3; the
words "N with no end date", approved as built, O-19), which opens a list naming each one; no paragraph is drawn (owner,
2026-12-01). The header notes `ends Jul-24 to Sep-24` when months differ.

### 6.5 Computed, each labelled "computed" with its inputs (D-9, D-11, D-13, D-14)

- **Composite rating**, on the scale AAA … D with Moody's mapped by the standard table: middle
  of three, lower of two, the one. Examples: `Ba2 / BB- / BB` → `BB`; `B1 / B` → `B`; `Caa1`
  alone → `CCC+`; none → `NR`.
- **Group median and quartiles** as `2026-11-26-coverage-analytics.md` rule 2 defines, over the
  filtered issuers of one period group; fewer than three gives none.
- **Market groups**: DM, spread and yield are compared only among instruments of the same
  seniority, tenor bucket (A-5), composite rating bucket (A-6), currency and measure; the
  tooltip reads `+62bps vs median of 7 (1L · 3–5y · B), computed`.
- **Fitted line**: ordinary least squares of y on x over the plotted issuers, five or more.
  Example, x net leverage and y DM in bps: (1, 100), (2, 300), (3, 200), (4, 400), (5, 500) gives
  slope 90, intercept 30, R² 0.81 and distances −20, +90, −100, +10, +20 bps, worded "20bps
  below line", "90bps above line". Four points draw no line.
- **Trend**: the difference of one measure between two periods a year or a quarter apart (rule
  1), worded better, worse or no change by the direction table.
- **Peers** (D-14): named by Peer benchmark and present in Coverage; else same sector, same
  rating bucket, smallest absolute difference in net leverage in the same period group.

Never drawn: a score, a weight, the words cheap, rich, attractive, improving or deteriorating, a
recommendation.

### 6.6 Saved screens and notifications (D-16)

A screen stores filters, sort, chosen columns and period group, per account (G-24 has no views
to store); shared screens are
read-only to others; an admin may mark one a desk default. A screen may notify its owner in the
Notifications drawer when an issuer enters or leaves it (after a market read or a publication),
when a chosen figure crosses a chosen level, or when an issuer in it has a new Signal story.
Nothing is sent outside the application.

### 6.7 Signal (D-17)

A Signal issuer and a Library issuer are linked by CIK, then ticker, then exact name or alias;
an admin sees the unmatched and may link or unlink in settings. Coverage's News column is the
count of the issuer's stories in the last 7 days with a mark when one is a rating action or a
filing, the latest headline and date in the tooltip; the side panel lists three and links to the
issuer's Signal channel. Signal stays live-mode only.

## 7. Library (D-48)

A table (§1.7.6) with 36 px rows, a sticky header and rows virtualised so hundreds of issuers
stay responsive. Rows group by Sector L1, each group collapsible with its count. Columns:
Issuer, Sector L1, Sector L2, Report (pathway, period, state), Total lev, Senior lev, Net lev,
Int cover (each with a YoY delta badge), Rating, Next event (date and short label), Open. No
liquidity column. "Senior lev" reads Financial foundation's "secured leverage" and is headed "Secured lev",
the measure the module wrote, here and in Coverage; Rating is the index rating as written
(O-18, ruled). Sort by any column; a missing figure is `–` and sorts last in both directions. Filters:
sector, pathway, rating, period; search. A row expands to its runs (all pathways together), with
Changes and Deliverables links. Each row has "View in Coverage". No issuer-count pill and no
State filter. A preview notice is drawn once at the top.

## 8. Deliverables: Thesis composer and distribution (new, later phase, G-25, G-26)

**Thesis composer** (Deliverables tab). The analyst writes: the recommendation (§1.5 scale,
plus "Requires more work"), a thesis of 3 to 5 sentences, up to 6 strengths and up to 6
weaknesses (each `label | line`), and an optional historical-performance note. Module findings
are offered as suggestions the analyst may copy; none is inserted unasked. Financials, Balance
sheet and Credit metrics are filled read-only from the run. The preview follows the SSIM
layout (owner's reference
`~/Desktop/Enterprise data/credit snapshot/Screenshot 2026-11-13 at 10.43.56.png`). Export:
Excel, stamped with run ID, author and date. No Credit Snapshot PDF file is written (R3 of
the 2026-11-25 ruling stands; owner, 2026-12-02): a PDF is the purpose report opened in the
print dialog. Each save is a new version on the run; earlier versions stay readable.

**Distribution.** Primary: an `.eml` draft marked unsent (`X-Unsent: 1`), carrying the exports
as attachments and recipients chosen from the application's users, downloaded for the user to
open in Outlook. Fallback: an in-app share (a notification and a Deliverables entry; reads
logged). Every send is logged on the run (who, when, recipients, version). Graph-created drafts
are later, after IT registers an application.

The Excel export is the Credit Snapshot workbook, written by the one module the repository
allows to write a workbook (`src/deploy_workflow/credit_snapshot_workbook.py`). No second
workbook is generated.

The owner approved the `AGENTS.md` wording on 2026-12-02 (O-21, `01-ruling-design-grill.md`;
in `AGENTS.md` since `248a3dc7c`): the Deliverables page is tiles and the Thesis composer, with
the analyst's own thesis text and a preview of the Credit Snapshot filled from the run; other
files' contents are not shown; the Thesis export is the Credit Snapshot workbook, not a second
workbook. R3 of `docs/rulings/2026-11-25-deliverables-and-recommendations.md` stands: no Credit
Snapshot PDF file. Two questions filed under O-8 stay with the owner for the work-PC phase:
whether the composer offers that ruling's proposed recommendation (R5, R6) as a suggestion,
and whether G-25 replaces its R1, R2, R3 and R5.

## 9. Landing, login and Signal (new, later phase, G-30)

To be specified. Inputs: the 21st.dev components listed in G-30. The work-PC prompt is staged so
each stage proves function before visuals.

## Acceptance

For each slice of the plan: the tables above are the answer key, copied by hand into the tests;
the application is run on the candidate revision in a real browser against the preview
workspace (the synthetic Northbridge run and the retained TransDigm copy), the affected journey
is driven at 1440, 1280 and 1024 px, the visible result is asserted, the state is captured and
critiqued with Impeccable, and the same page is compared for both issuers (D-49). Fidelity:
every figure drawn is checked against the handoff value under §1.1 and §1.2, and the pane shows
the written value.

Each session's answer key is written by hand in its brief from the tracked synthetic handoffs
(`proof/handoffs/*.md`) and, where named, from the evidence run (O-5). Pages are checked in a
real browser at 1440, 1280 and 1024 px with `docs/design/preview/check-render.cjs`, in Light,
Dark and Dim (S1 adds the theme option to that script), and compared with the retained
TransDigm copy for layout parity. The Impeccable critique of the rendered state stays
required; a cloud session that lacks the skill says so, and the lead coordinator runs it on
`design/base` before the step is recorded done.

## Known limitations

- No completed live report has the typed output of §3.2; older runs show gaps where a reader
  cannot recover a field.
- The RV book was seen only in screenshots; its real header rows, tab list and second layout are
  not verified. The BICS columns are added by the desk on the work PC.
- The retained TransDigm copy is a test assembly on FY2024 evidence with known inconsistencies.
