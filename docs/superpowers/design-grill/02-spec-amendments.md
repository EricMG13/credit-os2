Written by mx-architect (Fable 5.2, high), 2026-12-01, revising the Opus 5.5 fallback draft.
Revised on 2026-12-02 by mx-architect (Fable 5.2): the coordinator rulings of 2026-12-02 that
change spec text ("Coordinator rulings of 2026-12-02 applied", in the last section).
Revised again on 2026-12-02 by mx-architect (Opus 5.5, xhigh: Fable's fallback while its
capacity is limited until 2026-12-02 07:00): §1.9.8's additive `rowCount` and
`rowIndex(row)` (S5 Q12), with the spec edited identically; then the cash conversion
waterfall's first row (C-D3-3) in §4 Financial foundation, here and in the spec.
Revised again on 2026-12-02 by mx-architect (Opus 5.5, xhigh), docs pass D-5: §1.9.8's
additive `help` (S6-Q11) and §6.3's panel selector (S6-Q12), here and in the spec; C-D5-1.
Revised again on 2026-12-02 by mx-architect (Fable 5.2, high), docs pass D-6: §1.9.2's
direction rule (C-D5-2 (c), owner), here and in the spec; revised the same day on the
coordinator's C-D6 (cover takes the endpoint rule; every `tone()` key is in the table).
Revised on 2026-12-03 by mx-architect (Fable 5.2, high), end-batch docs pass E6: the "proposed"
markers outside §1.9 removed and the built values recorded (C-R13, O-19), §4 Overview's Net
leverage tile (S2-Q1), here and in the spec.

# Spec amendments: `2026-11-30-redo-redesign.md` revision 2

Source of rules: `01-ruling-design-grill.md` (G-1 to G-31). Base text:
`docs/superpowers/specs/2026-11-30-redo-redesign.md` at `origin/design/base` `cb32b513d`. That
copy already holds the lead-less prose amendment to §3.1 and the unsettled-rating amendment to
§4; both stay. Each block below says where it goes and gives the exact text. Values marked
**proposed** were this document's defaults where no ruling spoke. O-19 is ruled and closed:
they are approved as built (`01`; C-O19, and the owner's "Approve as built", 2026-12-02), sizes
as well as words (C-R13). The markers outside §1.9 are removed and the built values are
recorded in the last section (E6). A marker inside §1.9 stands only because that text is
frozen; its value is the built one. Colours are token names; a hex appears only where `DESIGN.md`
or the spec already has it.

The spec as it stands is these blocks plus the last section, "Corrections at S0". §1.9 below is
edited in place and matches the spec word for word.

Owner opens (O-n) are listed in `01-ruling-design-grill.md`. Where a rule depends on one that is
not ruled, the text says "owner to decide"; where one is ruled and its text is brought in, it
says "ruled".

Each shared contract has one owning session and named dependants. The table is `03-plan.md`
§5a. The contracts are pinned in §1.9 so that sessions running at the same time can build
against them. A dependant imports the owner's component or token and never draws its own.

## 0. Header and Scope

Replace the revision line with:

> Revision 2 · 2026-12-01 · base `design/base` (`cb32b513d` when written; it holds redo batch
> tip `9e5ee278e`) · rules in `docs/rulings/2026-11-30-redo-review.md` (D-1 to D-51, A-1 to A-6)
> as amended by `../design-grill/01-ruling-design-grill.md` (G-1 to G-31) · plan in
> `../design-grill/03-plan.md`.

In **Scope › In**, add: "the shared component kit and themes (§1.7, §1.8, §1.9); the RV book reader
and the OpenFIGI check (§6.2, §6.2a); the Thesis composer and distribution (§8, later phase,
work PC); landing, login and Signal screens (§9, later phase, spec to follow)".

In **Scope › Out**, delete "Deliverables; any workbook" and "Signal's own screens beyond the
links in §6.7". Replace "the Bloomberg API" with "the Bloomberg API; any refresh of the RV book
by the application".

## §1.2 Numbers — Changes

After the `changeText` table, add:

> A change is drawn only as the delta badge (§1.7.2). No inline bar, no "up", "down", "better"
> or "worse" word is drawn beside a change. In a table a change has its own column holding the
> badge. A forecast year is compared with the last actual period the module writes and names
> it, `vs <label>` (`vs FY2025`; `–1.96x vs LTM` where a module writes LTM). Money changes are
> growth in %; the amount stays in the pane.

## §1.3 Basis tag, source icon and pane

Replace the "Icon states" bullet with:

> - Icon states, the first that applies: **gap** (a value the module states is missing or not
>   calculable; `pastel-red-ink` triangle), **limitation** (a written limitation, an adjustment or
>   a mismatched basis; `pastel-amber-ink` diamond, the 21st.dev diamond icon
>   `https://21st.dev/community/icons?icon=1912e0b9-9315-4d45-ac87-c1f564069654`), **note** (a
>   basis only; `pastel-blue-ink` "i"), **source** (`pastel-grey-ink`, the present icon). The
>   icon sits in a 32 px target with the apple-dock tile look (§1.7.10). Its label reads
>   "Sources · 1 gap", "Sources · 2 limitations". A count is drawn when above one (unchanged).
>   Colour is never the only signal: the shape and the label carry it.

Replace the "A missing value is `–`" bullet with:

> - A missing value is `–` with the row's icon in the gap state. A table whose rows are all
>   without figures collapses to one line that opens the rows. If nothing was collected for a
>   card or section, it is not drawn (G-5); its gaps are counted on the module's source icon and
>   listed in Evidence › What's missing. No caveat sentence, "Synthetic data: …" row, basis line
>   or footnote is drawn on a card, row, chart or under a chart; each is in the pane.

Add:

> - The pane groups caveats by figure: one entry per figure (its name), then each distinct
>   reason once, followed by the periods it covers ("Distributions — the period history does not
>   carry this line: FY25, LTM FY25, Prior LTM; no year to date: PYTD, YTD"). It never repeats a
>   reason per period.
> - A module's limitations are its source icon's count and a list under Evidence › What's
>   missing. Overview draws one link, "N limitations", opening What's missing.

## §1.4 Spacing and type

Append:

> - Small text (14 px and under) is near-black: it uses `text-primary` or a new
>   `text-small-strong` token whose value is S1's, approved as built (G-18; O-19, ruled). Nothing
>   below 12 px.
> - Row heights: report tables 40 px (32 px compact); Library rows 36 px (G-19); Coverage grid
>   rows 32 px (G-24).
> - Module bento (G-6), as built (O-19, C-R13): a 12-column grid, 16 px gap (`--bento-gap`); one
>   cell is 3 columns at 1280 px and wider and 4 columns below 1280 px; row minimum 136 px
>   (`--bento-row`), rows grow with content; card padding 16 px; `grid-auto-flow: row dense`.

## §1.5 Colour

Replace the table with:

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

Replace the sentence "Examples: … The legend names the bands. A word or mark always accompanies a
colour." with:

> Examples: leverage `6.53x` warm dot, `7.00x` hot dot, `5.49x` no dot; cover `2.00x` warm,
> `1.99x` hot, `2.50x` none; a missing value none. The dot's tooltip names the band
> ("5.5x–7.0x warm band"); its accessible name is "warm: 5.5x to 7.0x band". The tile carries no
> tint and no word (G-3). The bands stay and an admin may edit them.

Ruled (O-10; coordinator, 2026-12-02, under the owner's `/goal`): `DESIGN.md`'s
direction table gains "EBITDA margin: higher is better" and "added interest: lower is better"
(S1, L-S1b).

Ruled (O-25; coordinator, 2026-12-02, under the owner's `/goal`, holding G-27):
saturated `action` blue is only on primary actions. Links, the focus ring, the current-tab
underline and positive figures use `pastel-blue-ink`. S1 checks that the focus ring keeps at
least 3:1 against every ground in each theme.

## §1.6 Visuals

Replace "Components are taken or adapted from the sources `DESIGN.md` lists." with:

> Components are taken or adapted from the sources `DESIGN.md` lists, which include 21st.dev for
> the components named in the owner's design notes only (G-2). Each is re-styled to the tokens
> of §1.8; its licence is read before use; a new package needs a decision record. Charts and
> tables in a bento card may have an expand button that widens the card to the full row; the
> state is not kept.

## §1.7 Shared components (new)

### 1.7.1 Metric tile (G-15, G-3)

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

### 1.7.2 Delta badge (G-7)

Adapted from `https://21st.dev/@serafimcloud/components/badge-delta`.

- Text: the `changeText` output (`+7.1% YoY`, `+22bps YoY`, `–0.95x YoY`, `–1.96x vs LTM`).
- Arrow: up for a rise, down for a fall, drawn before the text. Zero change: grey; whether an
  arrow is drawn is owner to decide.
- Colour: §1.5 "A number that moved".
- Size (as built, O-19): height 20 px; padding 0 6 px; radius 6 px (`radius-xs`); text 12/16 medium
  tabular; arrow 12 px.
- Props: §1.9.2.
- Accessible name: "fell 0.95x year on year, better" (word from the direction table, or none).

### 1.7.3 Confidence gauge (G-9)

Adapted from `https://21st.dev/@designali-in/components/gauge/gauge` (MIT, per the relay).

- Ring 64 px across; stroke 6 px; track `pastel-grey-fill`; arc in the status ink
  (§1.5).
- The published score inside (18/26, semibold, tabular); the module's status word beside it
  (14/22, medium), 8 px gap.
- Placeholder bands ≥75 High, 50–74 Medium, <50 Low apply only when the module writes no word.
- A second marker, if any, is in the tooltip.
- Placement: the module header, right; one bento cell on Overview.

### 1.7.4 Toggles (G-10)

- **Page tabs** (`https://21st.dev/@anubra266/components/tabs-component`): 40 px tall; label 14/22
  medium; 12 px padding; current tab `text-primary` with a 2 px underline (colour
  `pastel-blue-ink`, O-25); others `text-secondary`. No count, no dot, no shadow, no fill.
- **Card view switch** (`https://21st.dev/@balick/components/segmented-control`): Figure | Table
  in the card's top-right corner, before the source icon; 32 px tall (the target minimum);
  radius 8 px; track `surface-subtle`; current segment `surface-card` with a hairline. No dot.
- **Period and case chips** (`https://21st.dev/@sean0205/components/toggle-group-1/size`): one row
  per card; 32 px tall; 12 px padding; radius 6 px; selected `surface-selected` with
  `text-primary` and a `border-container` edge. Forward model's controls merge into one bar.

### 1.7.5 Status badge and chips (G-12, G-17)

Adapted from `https://21st.dev/@arihantcodes_1f7b8c4d/components/status-badge`. A pastel pill:
fill `pastel-*-fill`, text `pastel-*-ink`, 24 px tall, 14/22 text, a 6 px dot before
the word. The word is always drawn. Roles in §1.5.

### 1.7.6 Tables (G-11, G-31)

The HeroUI table shape (`https://21st.dev/@hero_ui/components/heroui-table`): header 40 px on
`surface-subtle`, rows 40 px with a hairline, figures right-aligned and tabular, text left, one
fact per cell, the source icon last. No bars inside cells.

### 1.7.7 Period chips (G-28)

A chip group `FY · LTM · Quarter` (§1.7.4 chips) on Financial foundation, Earnings changes and
Forward model. On Forward model it offers FY only: its periods are fiscal years (C-S7-3).
Forward credit model (CP-2G) gets this as one instruction sentence (flows on the fiscal-year
column; balances may sit at a quarter end), carried in `cpos_launch_prompts.FORECAST_BLOCK`
and not in the sha-pinned method files under `docs/reuse/selected-methods/` (C-R17). It
offers only the period kinds the run holds; a group with one option is drawn
(as built, O-19; §1.9.5; C-S3-6). Changes follow the chip: `YoY` for FY and LTM, `QoQ` for Quarter. No
separate YoY/QoQ toggle and no module count beside it.

### 1.7.8 Findings (G-4)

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

### 1.7.9 Bento grid (G-6)

CSS grid, no library. The sizes, spans, expand rule and API are pinned in §1.9.7 and are not
repeated here.

### 1.7.10 Search, select, icons, jump menu (G-31)

- Search: `https://21st.dev/@aadixc0de/components/keyboard-shortcuts` look for the `⌘K` field.
- Selects: `https://21st.dev/@jolbol1/components/select`.
- Evidence and source icons: the tile look of `https://21st.dev/@shadcnspace/components/apple-dock`;
  any hover motion is off under reduced motion.
- Issuer report jump menu: `https://21st.dev/@sean0205/components/navigation-menu`.

## §1.8 Themes and tokens (new, G-27)

- Themes: Light, Dark, Dim. Default follows the system; a switch in the account menu; the choice
  is kept per browser. Dim: a warm mid-grey ground, off-white text, muted pastels.
- One pastel set across themes, each role a fill and an ink:
  `pastel-green`, `pastel-green-soft`, `pastel-grey`, `pastel-red-soft`, `pastel-red`,
  `pastel-amber`, `pastel-blue`, and two category-only roles, `pastel-violet` and `pastel-teal`
  (each `-fill` and `-ink`; names and roles are frozen in §1.9.1). Light ink values start from the
  existing hexes (better `#15803D`, worse `#C2410C`, limitation `#B45309`, note `#1D4ED8`, gap
  `#DC2626`); light fills start from `DESIGN.md`'s status fills where one exists (`#FEF2F2`,
  `#FFF7ED`, `#E9EEF4`). Dark and Dim values are S1's, approved as built and open
  to change at the end-of-run Impeccable critique (O-19, ruled).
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

## §1.9 Frozen contracts (new; owner ruling on parallel sessions, 2026-12-01)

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

### 1.9.1 Tokens and themes (owner: S1)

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

### 1.9.2 Delta badge (owner: S2)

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

### 1.9.3 Metric tile (owner: S2)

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

### 1.9.4 Source icon (owner: S2)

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

### 1.9.5 Chips: period, case and status (owner: S2)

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

### 1.9.6 Empty rule (owner: S2; G-5)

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

### 1.9.7 Bento grid (owner: S2; G-6, G-24)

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
  /** Allowed only on `chart` and `table`. Widens the card to the full row. Not kept on reload. */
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

### 1.9.8 Table shape and select (owner: S2; landing L-S2a; G-11, G-19, G-31)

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

### 1.9.9 Gap reader rows (owner: S3; landing L-S3a; G-16, G-5, G-8)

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

## §2 Shell

Replace the first bullet's opening with:

> - A left panel: a 56 px rail with the logo symbol at its top (icon only), then icons for
>   Coverage, Library, Signal, Runs. It opens to 240 px on hover or keyboard focus, showing
>   "Credit OS" beside the logo and labels beside the icons, and can be pinned.

Replace "the account menu (display density, sign out)" with "the account menu (theme: System,
Light, Dark, Dim; display density; sign out)".

Replace "the page tabs" in the report header bullet with "the page tabs (§1.7.4: no counts) and
a jump menu for the current page's sections (§1.7.10)".

## §3.1 Layout

Replace "a slot nothing fills is drawn in place as `–` with the gap icon and the reason "not in
this run"" with:

> a slot nothing fills is not drawn; its gap is counted on the module's source icon and listed in
> Evidence › What's missing with the reason "not in this run"

In the **Prose** paragraph, keep the text as amended by the lead-less prose ruling and add
after its first sentence:

> Bottom line and Key findings are the exception: they are always open and follow §1.7.8.

Replace "Every module page: header (name, state, limitations count, confidence), bottom line, the
module's slots (§4), …" with:

> Every module page: header (name, state, source icon with the module's gap and limitation
> counts, confidence gauge §1.7.3), Bottom line and Key findings (§1.7.8), the module's slots
> (§4) as a bento grid (§1.7.9), the jump menu, Records.

## §3.2 What modules write

In item 2 (**Gap severity**), append:

> One gap reader serves every count and list: the module's source icon, the Clearance card,
> Evidence › Trust and What's missing. A count is the number of rows that reader returns for a
> severity. A count the module writes (for example in "Confidence inputs") is never drawn as the
> count; a written count that disagrees is not drawn on any page and is kept in Evidence › Audit
> only (O-6, owner, 2026-12-01). The reader reads every table that any of these lists reads on
> `design/base` when the fix starts (the union), so no gap listed today drops out.

In item 3's table, Financial foundation row, add: "working capital; enterprise value; enterprise value date; equity value; each class's share of EV (% of EV) (EV, equity and % of EV each with the basis the module states, book or market value; EV and equity only as a source states them; one set at the latest End date, C-S7-1; O-9, ruled: Financial foundation writes all three and S7 adds them to the CP-1 contract in L-S7b)".

Add item 6:

> 6. **Periods** (G-29). Financial foundation, Earnings changes and Forward credit model write
>    quarterly and LTM columns where the sources hold them, each column with its kind and end
>    date in the Period table; a period kind the sources do not hold is not written, so
>    Forward credit model (CP-2G) writes FY columns only: its flow base comes from Financial
>    foundation (CP-1), which never heads a statement column with LTM, and its period chips
>    offer only FY (§1.7.7; C-S7-3, C-D4-1).

In item 4, after "working capital", add: "(the cash conversion bridge runs EBITDA, cash interest,
cash taxes, working capital, other operating items as written, operating cash flow, capex, FCF;
no unexplained residual is drawn)".

## §4 Report pages

**Overview.** Replace the first paragraph's list with:

> The call (Bottom line, §1.7.8); the confidence gauge cell; credit tiles (§1.7.1: gross leverage;
> net leverage as its own tile, the written pro forma on that tile as its `proForma` (frozen
> `MetricTile`, §1.9.3; S2-Q1); cover; tightest covenant; liquidity); Key findings; the Clearance card
> (Evidence validation, two cells); "Against the view" and "What would change it"; maturity wall;
> structure; downside (amounts by §1.2: `–$5m`); forward path; dates to watch; one link
> "N limitations". No "What this run could not do" block.

**Financial foundation.** Replace "Gauges; Margins and KPIs table (… a dumbbell only when …);
earnings and debt; cash conversion waterfall; debt stack; maturities; periods; prose as leads."
with:

> Period chips (§1.7.7); tiles; Margins and KPIs table (`Metric | FY23 | FY24 | Δ YoY`, the last
> column a delta badge, no bar); earnings and debt (dumbbell; its right column the delta badge);
> cash conversion waterfall (§3.2 item 4); maturities. No Periods card. The cash conversion
> waterfall's table has one fixed first row, "EBITDA", in every run: when every period shares
> a basis it reads "EBITDA (<basis>)" with no tags, and otherwise each figure carries its
> basis as a small word tag (Reported or Adjusted), so no cell is blank or `–` for the other
> basis and `–` keeps its one meaning, a gap; the chart names each period's first bar by its
> basis (C-D3-3). The capital structure ladder
> (G-13) is the page's one debt-stack drawing, in place of the earlier debt stack item (C-R14): a stacked bar and a table `Class | Amount | Cum. lev | % EV`, rows Cash
> (drawn negative), Secured, Unsecured, Subordinated, Net debt, Equity, EV. It reads the module's
> debt stack and the EV, equity and % of EV the module writes. EV and equity are written only as
> a source states them, each with its basis (book or market value) and the enterprise value
> date. Each class's share of EV may be worked out by the module (module analysis, not delivery)
> from a stated EV and the facility's stated amount, both named in Basis. One set is written, at
> the latest End date (C-S7-1). The ladder's EV and Equity rows and its % EV column show
> the latest End date, named, whatever period chip is selected; the debt-stack classes
> follow the chip where the module writes that period (C-R18). A debt-stack class the
> module writes in some periods but not the selected one is drawn, with that period's cell
> `–` and the gap icon (§1.9.6 item 4, C-R16); a class written in no period is not drawn
> (C-S7-5, C-D4-3). Amounts and cumulative leverage are drawn as written; the page
> does not reconcile them and computes nothing. A capital-structure row the module writes as Not
> supplied is not drawn (G-13); its gap stays in the trace and in Evidence (C-S7-5, in place of
> the empty rule until written, for these rows) (O-9, ruled).

**Earnings changes.** Prepend "Period chips (§1.7.7);" and replace "Results table with YoY" with
"Results table with a delta badge column".

**Forward credit model and Forecast.** Replace "one case control and "Show all rows"" with "one
control bar (§1.7.4) holding the case chips, the period chips and "Show all rows"". Replace
"`LTM A | FY25E | FY26E | FY27E | CAGR or Δ | trend`" with
"`<base>A | FY25E | FY26E | FY27E | CAGR or Δ | trend` (`<base>` the base period as written,
`FY2025` or the run's own base, C-S2-13; C-D4-2)". Append:
"Credit-stat tiles compare each forecast year with the last actual period the module writes, named in the badge (`vs FY2025`; `0.29x · –1.96x vs LTM` where a module writes LTM).
The link "Open the forecast" is a secondary button. "Chart tables from this run" is not on
Forecast; it is under Evidence › Audit."

**Legal & covenants.** Replace the Legal entities and Intercreditor maps with:

> **Structure card** (G-13), a full row. Left: the entity chain, holdings → borrower →
> guarantors, top to bottom, entities as text (no white boxes), each link a pastel, labelled
> connector (Ownership, Guarantee, Payment rank; each distinct connector word the module writes
> keeps one pastel role, with its word; as built (O-19) the roles blue, violet, teal and amber are assigned in that order over the module's connector words sorted alphabetically (`web/src/pages/connected/report/leads/cp4.tsx`, `CONNECTOR_ROLES`), none of which means better or
> worse here). The card draws Legal & covenants' own items, as written: the legal entities, the
> intercreditor terms and the module's capital-structure section, drawn as its written table in
> a fixed layout with nothing added (C-R15). It draws no class ladder:
> Legal & covenants writes none, and the debt stack and its cumulative leverage are Financial
> foundation's ("Chart data: debt stack"). The ladder is drawn on Financial foundation's page.
> The card carries two links: one to the ladder there, and one to Evidence validation's "Map:
> support and contradiction", whose map it does not draw (`AGENTS.md`: text written for
> another module is drawn nowhere; it wins over G-13's ladder as over its map). Delivery adds
> no analysis: the page computes nothing, and no `AGENTS.md` exception is made (O-9, ruled).

**Rates, FX & hedging** (new line, replacing it in "Their present leads on the fixed template"):

> Rate shock: grouped bars per shock (before hedges, after hedges, each labelled with its
> amount), with the change after hedges as a delta badge (`changeText` on the two amounts;
> text `–37.5% vs before hedges`, as built, O-19; colour by §1.5, O-10). A shock whose
> after-hedge figure is missing draws only its before bar, with the gap icon. Hedged and unhedged
> split: one 100% bar, two pastel roles, each segment labelled with amount and share. Hedge terms:
> an always-open table `Instrument | Covered | Rate/strike | Maturity`, with the module-written
> Notional column added (O-11, ruled). All-in cover and currency share are not drawn when not
> collected.

**Security selection.** Add before the comparables table:

> **Recommendation by instrument** (G-11): a table (§1.7.6) `Instrument | Rank | Price | Yield |
> RV | Recommendation | ⓘ`. One value per cell. Price to 2 dp; yield to 2 dp with `%`. No bars,
> no "rounded" text. Header caption "Prices as of <date>" (`31 Mar 2025`). A missing price is
> `–` and the row's icon is in the gap state. Rank short forms: First lien `1L`, Senior unsecured
> `SU`, Second lien `2L`, Subordinated `Sub` (as built, O-19); any other rank as written. RV and
> Recommendation are chips (§1.7.5, §1.5). "Strong OW" is green as OW is and "Strong UW" red as
> UW is; a module word not on the scale, "Neutral" for one, is an outline chip that keeps its
> word (O-8, ruled, owner, 2026-12-02; §1.9.5).

**Evidence validation.** Add:

> **Clearance card** (G-17), two cells. Left: the status as a status badge (§1.7.5;
> roles Passed `pastel-green`, Restricted `pastel-amber`, Blocked `pastel-red`, as built, O-19;
> a status word outside the module's own set is drawn as written, in outline). Right: chips
> "Critical n", "Material n", "Minor n" (roles red, amber, grey, as built, O-19), counted by §3.2
> item 2's reader; each opens the pane on its gaps. A fourth chip, "Scope limit n", grey, is
> drawn too; all four chips are always drawn, a zero drawn as 0 (O-7, ruled).

## §5 Evidence

Append to **What's missing**: "It also holds the limitations grid that was Overview's "What this
run could not do", one row per module limitation."

Append to **Audit**: "and the chart tables from this run (moved from Forecast)."

In **Trust**, replace "counts by severity" with "counts by severity, from §3.2 item 2's reader".

## §6.1 Sources

Replace item 2 with: "2. The RV book (§6.2), labelled "RV book" with its read time."

## §6.2 RV book reader and admin (replaces the market file layout)

> Admin only (Account & settings › Admin): workbook path; interval (default 60 minutes, 15 to
> 1,440); on or off; last successful read, row count per tab, last error; read history; the
> credit temperature bands; the tab → BICS mapping table; the alias list; the unmatched list;
> header-change reports; the OpenFIGI switch and flags (§6.2a).
>
> The source is the desk's RV book `.xlsx`, saved by the desk after it refreshes its formulas
> (whether `.xlsm` is also accepted is owner to decide; the real file's type is not verified).
> The application opens it read-only, reads each cell's saved value, and never recalculates,
> refreshes or writes it. A formula cell with no saved value is not supplied.
>
> Each sheet is searched for an issuer table by header name. Header names are matched
> case-insensitively after spaces are collapsed, and these forms are one header: `Bloomberg` and
> `Bloomberg ID`; `Rating` and `Ratings`; `Size` and `Size ($Mn)`; `Δ1D` and `Δ 1D` (likewise
> 1W, 1M, 3M, 6M, 1YR, YTD). The headers are: Company, Borrower Name, Core Business Description,
> Sub-Sector, Sub-Group, Public/Private, Bloomberg, FIGI, Loan Type, Ranking, Rating, Size,
> Margin, Maturity, Bid, Ask, Δ1D, Δ1W, Δ1M, Δ3M, Δ6M, Δ1YR, ΔYTD, Mid YTM, Mid 3Y DM, and the
> optional `BICS_LEVEL_1_SECTOR_NAME` and `BICS_LEVEL_2_INDUSTRY_GROUP_NAME`. All 25
> issuer-layout headers are required; the two BICS columns are optional. A tab in the second ("peers") layout is not read; it reads "peer
> layout: not read" (O-13, ruled).
>
> `#N/A N/A`, `#N/A Field Not Applicable`, `#NAME?` and any other error token are not supplied,
> never zero; the token is kept for the admin. A real `0` is zero.
>
> A tab read at the last good read whose header row no longer matches keeps its last good rows,
> and the admin sees "header changed: <tab>, missing <headers>". A file that cannot be read keeps
> all last good data and records the error. A value is stale after one missed read.
>
> Sectors (G-20): L1 = `BICS_LEVEL_1_SECTOR_NAME`, L2 = `BICS_LEVEL_2_INDUSTRY_GROUP_NAME`, as
> written. Where both are blank, L1/L2 come from the admin's tab mapping table. Where neither
> gives a value, the issuer is "Unclassified". A BDP value outside the owner's BICS list is used
> as written and listed for the admin. L3 = Sub-Sector. Sub-Group is kept for peer matching.
> For an issuer the RV book does not hold, L1 and L2 read "Unclassified" and L3 is the run's
> own catalogue sector, labelled as the run's (O-22, ruled).
>
> The index-statistics block and the sector-average blocks are read by their own header rows
> (the shapes in `tests/fixtures/market-data/index-statistics.csv` and
> `*-ratings-average.csv`) and feed Coverage's side panels.
>
> Matching (G-22): Borrower Name exact, then Company exact, then an admin alias. No fuzzy match.
> The matched row's Bloomberg ID and FIGI are stored with the issuer. Later reads match the
> stored FIGI first, then Borrower Name, Company and alias (O-14, ruled). Unmatched rows are
> "Unclassified" and listed for the admin.
>
> The path is validated (absolute, a regular file, no link) and never shown to readers.

## §6.2a OpenFIGI check (new, G-23)

> An admin switch, off until an admin turns it on. When on, after each successful RV book read
> (whether it starts on its own or by an admin button is owner to decide) the server sends the
> FIGIs that are new or changed since the last check, in batches, to OpenFIGI's documented
> endpoint, with the API key from the server's environment. Only FIGIs are sent; no name, desk
> field or issuer detail leaves the server. Requests keep to the documented rate and batch limits
> for that endpoint (the controller fetches the current docs; O-15).
>
> Flags, per FIGI: not found; the returned name differs from Borrower Name (the comparison rule
> is owner to decide; no fuzzy match); the same FIGI stored under two issuers (checked locally);
> marketSector is not Corp or the security type is not a loan or bond type (the accepted type
> list is owner to decide). A flag never changes a stored identifier. A flagged row's source icon
> is in the limitation state with the flag in the pane. A failed request records "check failed:
> <reason>" for that batch, logs it, and leaves earlier flags as they were.

## §6.3 Page (replaces the layout, G-24)

> A 12-column bento with 32 px rows. It is built from the R16 Coverage page, which landed
> through PR 308 (`c3c1c967d` on `main`; L-R16, `e4e01d467` on `design/base`; O-4 ruled, owner,
> 2026-12-01); what R16 settled and G-24 does not change stays.
>
> - **Top strip** (12 columns): saved screens; "RV book · read hh:mm" (with the stale mark);
>   period group; search; filter chips (`https://21st.dev/@andrewlu0/components/filters`) for
>   rating, sector L1/L2, tenor bucket, DM, spread and yield ranges, net leverage, cover, trend,
>   pathway or state, news.
> - **Main** (8 columns): the issuer grid. Default columns Issuer, L1/L2, Rating, 3Y DM, Δ DM 1M,
>   YTM, Net lev, Total lev, Senior lev headed "Secured lev" (§7, O-18; each leverage with a delta badge), Cover, News. Sort,
>   column chooser, pinned header, 32 px rows.
> - **Side** (4 columns, stacked): scatter against DM; RV-book sector averages; index stats; the
>   selected issuer's quartiles and peers. Each panel can expand to 12 columns and has a
>   compact/detailed depth toggle. Trend is a panel.
> - The legend is in header tooltips. No paragraph of legend text, and no warm or hot words.
>   A tooltip still names what a colour or mark means, so colour is never the only signal.
> - Kept from R16's rulings: the Issuer column stays pinned when the grid scrolls sideways, and
>   a focused cell is never hidden under it; position against the group median uses hollow marks
>   (△ above, ▽ below, ○ at the median), and an arrow inside a delta badge means change only;
>   a missing figure has one reason on grid and panel ("no figure in this period group" where
>   the issuer states the field in another group, the typed-state words only where it states it
>   in none); the reply's `newsError` is drawn, never read as "not linked"; a peer is labelled
>   "closest net leverage" only when the issuer has a net leverage figure.
> - Charts: `https://21st.dev/@paceui/components/tanstack-charts-pinned-nested-chart-tooltip`,
>   `https://21st.dev/@paceui/components/tanstack-charts-parallel-coordinates`. Force network and
>   treemap are later.
> - RV-book market metrics live here and in the L3 drill-down, not in Library.
>
> §6.4 to §6.7 stand.

## §7 Library (replaces the shelf, G-19)

> A table (§1.7.6) with 36 px rows, a sticky header and rows virtualised so hundreds of issuers
> stay responsive. Rows group by Sector L1, each group collapsible with its count. Columns:
> Issuer, Sector L1, Sector L2, Report (pathway, period, state), Total lev, Senior lev, Net lev,
> Int cover (each with a YoY delta badge), Rating, Next event, Open. No liquidity column. "Senior lev" reads Financial foundation's "secured leverage" and is headed "Secured lev",
> the measure the module wrote, here and in Coverage; Rating is the index rating as written
> (O-18, ruled). Sort by any
> column; a missing figure is `–` and sorts last in both directions. Filters: sector, pathway,
> rating, period; search. A row expands to its runs, with Changes and Deliverables links. Each
> row has "View in Coverage". No issuer-count pill and no State filter.

## §8 Deliverables: Thesis composer and distribution (new, later phase, G-25, G-26)

> **Thesis composer** (Deliverables tab). The analyst writes: the recommendation (§1.5 scale,
> plus "Requires more work"), a thesis of 3 to 5 sentences, up to 6 strengths and up to 6
> weaknesses (each `label | line`), and an optional historical-performance note. Module findings
> are offered as suggestions the analyst may copy; none is inserted unasked. Financials, Balance
> sheet and Credit metrics are filled read-only from the run. The preview follows the SSIM
> layout (owner's reference
> `~/Desktop/Enterprise data/credit snapshot/Screenshot 2026-11-13 at 10.43.56.png`). Export:
> Excel, stamped with run ID, author and date. No Credit Snapshot PDF file is written (R3 of
> the 2026-11-25 ruling stands; owner, 2026-12-02): a PDF is the purpose report opened in the
> print dialog. Each save is a new version on the run; earlier versions stay readable.
>
> **Distribution.** Primary: an `.eml` draft marked unsent (`X-Unsent: 1`), carrying the exports
> as attachments and recipients chosen from the application's users, downloaded for the user to
> open in Outlook. Fallback: an in-app share (a notification and a Deliverables entry; reads
> logged). Every send is logged on the run (who, when, recipients, version). Graph-created drafts
> are later, after IT registers an application.
>
> The Excel export is the Credit Snapshot workbook, written by the one module the repository
> allows to write a workbook (`src/deploy_workflow/credit_snapshot_workbook.py`). No second
> workbook is generated.

The owner approved the `AGENTS.md` wording on 2026-12-02 (O-21, `01-ruling-design-grill.md`;
in `AGENTS.md` since `248a3dc7c`): the Deliverables page is tiles and the Thesis composer, with
the analyst's own thesis text and a preview of the Credit Snapshot filled from the run; other
files' contents are not shown; the Thesis export is the Credit Snapshot workbook, not a second
workbook. R3 of `docs/rulings/2026-11-25-deliverables-and-recommendations.md` stands: no Credit
Snapshot PDF file. Two questions filed under O-8 stay with the owner for the work-PC phase:
whether the composer offers that ruling's proposed recommendation (R5, R6) as a suggestion,
and whether G-25 replaces its R1, R2, R3 and R5.

## §9 Landing, login and Signal (new, later phase, G-30)

> To be specified. Inputs: the 21st.dev components listed in G-30. The work-PC prompt is staged so
> each stage proves function before visuals.

## Acceptance (append)

> Each session's answer key is written by hand in its brief from the tracked synthetic handoffs
> (`proof/handoffs/*.md`) and, where named, from the evidence run (O-5). Pages are checked in a
> real browser at 1440, 1280 and 1024 px with `docs/design/preview/check-render.cjs`, in Light,
> Dark and Dim (S1 adds the theme option to that script), and compared with the retained
> TransDigm copy for layout parity. The Impeccable critique of the rendered state stays
> required; a cloud session that lacks the skill says so, and the lead coordinator runs it on
> `design/base` before the step is recorded done.

## Known limitations (replace the market-file line)

> The RV book was seen only in screenshots; its real header rows, tab list and second layout are
> not verified. The BICS columns are added by the desk on the work PC.

## Appendix: `DESIGN.md` lines S1 changes

- "Component sources": add a 21st.dev row naming the allowed component URLs (the notes' list) and
  the rule "re-style to tokens, read the licence, decision record for any new package".
- "Tokens": replace "Light theme only." with the three themes and the pastel set (§1.8). The
  "Direction" section's quoted "but not in dark" stays as history; add "amended by G-27" beside it.
- "Shape": replace "Cards carry no shadow (`shadow-1` is empty)" with the depth rule (§1.8).
- "Shell": replace "one top bar — symbol, product name, areas" with the rail rule (§2).
- "Figures": "every figure head reads title, Figure | Table switch, trace control last" stays; the
  switch takes the segmented style (§1.7.4).
- Text tokens: small text near-black (§1.4).
- "Redo review" summary: add a line pointing to
  `docs/superpowers/design-grill/01-ruling-design-grill.md`.

## Corrections at S0 (2026-12-01)

Changes made to the spec after revision 2 was applied, under the coordinator's rulings on the S0
known issues and the owner's rulings of 2026-12-01. The blocks above are as first written,
except §1.9 and the blocks named under "Owner rulings of 2026-12-02 applied" and "Coordinator
rulings of 2026-12-02 applied" below. Each
line gives the text now in the spec, or names what was dropped and the ruling
that replaces it. "Rev 1" is the spec before revision 2.

Placed:

- **§4 Legal & covenants, Structure card.** The spec held no "Legal entities and Intercreditor
  maps" text to replace, so the block is a new paragraph after the basket table. It opens
  "**Legal & covenants, Structure card** (G-13), a full row, in place of the Legal entities and
  Intercreditor maps the page draws today." and runs on from "Left:" as the block reads, with
  both O-9 holds. "**Refinancing & LME.**" starts the next paragraph.
- **§3.2 item 3, Financial foundation row.** The O-9 hold is in the cell: "working capital;
  enterprise value; equity value (which module writes EV and equity, on book or market value,
  and whether it also writes each class's share of EV, is owner to decide, O-9)".

Kept:

- **Three paragraphs no block quotes** stay in the spec because they carry interim rules: §1.5's
  O-10 hold, §1.5's O-25 hold, and §8's closing paragraph (O-8, O-21).

Restored (rev 1 rules that no G-ruling amends):

- **§2, first bullet.** "… Coverage, Library, Signal, Runs, in that order." and "… and can be
  pinned (kept per browser)."
- **§3.1.** "… the jump menu (§1.7.10; D-21: fixed short labels per module, current section
  marked), Records."
- **§4 Overview.** "The call (Bottom line, §1.7.8; open where there is no lead, §3.1, O-20);".
- **§4 Overview, tiles and structure** (round 2). "credit tiles (§1.7.1: gross leverage with net
  and PF beneath; cover; the tightest covenant level on a scale, the current ratio `–` when not
  supplied; liquidity), with no figure repeated elsewhere on the page" and "structure by rank".
  A `–` inside a drawn element is not G-5's empty card.
- **§4 Financial foundation** (round 2). "Margins and KPIs table (`Metric | FY23 | FY24 | Δ YoY`,
  margins only, the last column a delta badge, no bar)". G-7 changes how the change is drawn,
  not what the table holds.
- **§6.2, admin.** "Admin only (Account & settings › Admin; no reader sees it): …".
- **§6.2, values.** After "A real `0` is zero.": "Values are drawn as the RV book gives them,
  under §1.2."
- **§6.2, stale values.** "A value is stale after one missed read; stale values stay visible with
  a mark."
- **§6.3, top strip.** The filter chips are for "rating (composite or one agency, with NR),
  sector L1/L2, tenor bucket, DM, spread and yield ranges, ranges for net leverage, cover and
  liquidity, trend (measure, YoY or QoQ, better, worse, no change), pathway or state, news in
  the last 7 days".
- **§6.3, main.** "the issuer grid, a row per issuer"; after the default columns: "Sort, pinned
  header, 32 px rows, and a column chooser over every Coverage data field, the three agency
  columns and the RV-book market fields. A credit metric in a band carries the temperature dot
  (§1.5; G-3). An issuer with no figure for the period group shows `–`; there is no "issuers
  left out" text block (issuers with no end date are the top strip's count, §6.4)."
- **§6.3, side.** "a scatter of any numeric field against DM, spread or yield (DM first), points
  labelled on hover, the fitted line (§6.5) off by default; RV-book sector averages; index
  stats; the selected issuer's panel (its figures against the group's quartiles, nearest peers
  by D-14, the latest three Signal stories, "Open report"). The "Open <issuer> panel" button
  in the pinned Issuer cell selects the issuer and fills that panel (pressed while selected; no
  row tint; S6-Q12); the issuer's name opens its report." and "Trend is a panel: small
  multiples of one measure over the issuers' reported periods."
- **§7.** "Next event (date and short label)"; "A row expands to its runs (all pathways
  together), with Changes and Deliverables links."; and, at the end, "A preview notice is drawn
  once at the top." A preview still exists: `LibraryIndex.tsx` on `design/base` draws the
  preview's reason.

Dropped (a G-ruling replaces each):

- **§6.2, `.csv`.** Rev 1's reader took `.xlsx` or `.csv`. G-21 reads the RV book workbook as it
  is, so the spec now says: "A `.csv` file is not accepted: G-21 replaces the flat file of one
  row per instrument, and the RV book is a workbook of tabs. The `.csv` sheets under
  `tests/fixtures/market-data/` are fixtures a test builds a workbook from."
- **§6.3.** The one control for Grid, Scatter or Trend and the left filter rail (G-24: all are
  on the page at once; chips replace the rail); the default columns Index rtg, Sector,
  Liquidity and Δ Net lev YoY (G-24's defaults; each stays in the column chooser); the
  temperature tint (G-3: the dot); the "as of" time (G-24: "RV book · read hh:mm").
- **§6.6, view** (round 2). "A screen stores filters, sort, chosen columns and period group, per
  account (G-24 has no views to store)". Rev 1 also stored a "view"; G-24 draws the grid and the
  panels at once.
- **§7.** The ticker, runs and news-count columns, sorting by "last updated" and grouping by
  pathway (G-19's column list, "sort by any column" and Sector L1 groups); "No metric tiles"
  (G-19 replaces D-48 and adds the leverage and cover columns).

Contradictions resolved in favour of the G-ruling:

- **§1.3, limitations.** The two bullets are one, in the second one's place: "A module's
  limitations are the count on its source icon in the module header, which opens the pane, and
  a list under Evidence › What's missing (G-8). Overview draws one link, "N limitations",
  opening What's missing."
- **§4 Forward credit model.** "credit stats with the temperature dot (§1.5; G-3)".
- **§4 Security selection, comparables.** "Δ as a delta badge in its own column, no bar: G-7,
  G-11".
- **Scope › In and §6.1 item 3.** "Coverage with the RV book (§6)"; "only where the RV book has
  none for the issuer" (G-21).
- **§1.4 and §1.9.1, token files.** On `design/base` the spacing tokens (`--cs-*`) are in
  `clean-sheet.css` and the colour, radius, type and shadow tokens in `theme.css`. §1.4 opens:
  "Spacing tokens (`--cs-*`) in `web/src/styles/clean-sheet.css` and type tokens (`--text-*`)
  in `web/src/styles/theme.css`, which also holds the colour, radius and shadow tokens
  (§1.9.1); all are recorded in `DESIGN.md` and used by every screen: …". §1.9.1 adds: "The
  spacing tokens of §1.4 (`--cs-*`) stay in `web/src/styles/clean-sheet.css`."
- **§1.8, light inks.** §1.9.1 aliases `worse-mark` and `trace-gap` to one `pastel-red-ink`, so
  §1.8 reads: "Light ink values start from the existing hexes, one per ink as §1.9.1 aliases
  them: `pastel-green-ink` `#15803D` (better), `pastel-amber-ink` `#B45309` (limitation),
  `pastel-blue-ink` `#1D4ED8` (note), and one `pastel-red-ink` for both worse and gap,
  **proposed** `#C2410C` (today's worse mark; today's gap red `#DC2626` is under 4.5:1 on
  `#FEF2F2` and on `surface-subtle`)."

Frozen contracts (§1.9 above is edited in place):

- **§1.9.8 Table shape and select** (owner S2, landing L-S2a): new.
- **§1.9.9 Gap reader rows** (owner S3, landing L-S3a): new.
- **§1.9 opening** lists the nine contracts and their owners; **§1.9.4**'s last bullet points to
  §1.9.9.
- **§1.9.7, the grid's export name** (owner, 2026-12-02, card answer "Rename the new one
  BentoGrid"; after S0): `BentoGrid`, not `Bento`. `report/overview/Tile.tsx` already exports a
  `Bento` to 19 files, and Fallow fails CI on a duplicate export name. Tile's `Bento` stays until
  its last importer moves to the kit. Nothing else in §1.9.7 changes.
- **§1.9.8, row count and index** (coordinator, 2026-12-02, under the owner's `/goal`; S5
  Q12; after S0): `DataTableProps` gains the optional `rowCount` and `rowIndex(row)`, drawn
  as `aria-rowcount` and `aria-rowindex`, and one bullet says so. An additive amendment,
  recorded identically here and in the spec. Nothing else in §1.9 changes.

Owner rulings of 2026-12-01 applied:

- **§3.2 item 2 (O-6).** "… is never drawn as the count; a written count that disagrees is not
  drawn on any page and is kept in Evidence › Audit only (O-6, owner, 2026-12-01). … Its rows
  are frozen in §1.9.9."
- **§6.4 and §6.3, issuers with no end date (O-32; round 2).** §6.4: "An issuer with no end date
  belongs to no group. Such issuers are one count in the top strip (§6.3; **proposed** words
  "N with no end date"), which opens a list naming each one; no paragraph is drawn (owner,
  2026-12-01)." §6.3's top strip gains "the count of issuers with no end date (§6.4);" after
  the period group. This replaces rev 1's "is left out with "end date not stated"" and R16's
  drawing nothing.
- **§3.2 item 4 and §4 Financial foundation, the bridge's basis (G-29; round 2).** §3.2 item 4:
  "the cash conversion bridge starts from Adjusted EBITDA, or in a year with no Adjusted EBITDA
  from Reported EBITDA, labelled as such, and then runs cash interest, cash taxes, working
  capital, other operating items as written, operating cash flow, capex, FCF; no unexplained
  residual is drawn; G-29's reconciliation check does not run for a year with no Adjusted
  EBITDA; owner, 2026-12-01". §4: "cash conversion waterfall (§3.2 item 4: it starts from
  Adjusted EBITDA, or from Reported EBITDA, labelled as such, in a year with no Adjusted
  EBITDA)".

Owner rulings of 2026-12-02 applied (after S0; the two blocks and §1.9.5 are edited in place,
and the spec holds the same text):

- **§1.9.5, recommendation words (O-8).** The comment on `recommendationRole` and the
  Recommendation bullet name what S2 built and the owner approved: OW and Strong OW `green`,
  modest OW `green-soft`, MW `grey`, modest UW `red-soft`, UW and Strong UW `red`, "Requires
  more work" `amber`; any other word, "Neutral" included, returns `null` and is an outline chip
  that keeps its word. Read from `web/src/components/kit/StatusChip.tsx` at
  `origin/design/s2-display-kit` `706ab04bf`.
- **§4 Security selection (O-8).** "the mapping of module words not on the scale (for example
  "Neutral") is owner to decide (O-8)" is replaced by the ruling.
- **§6.3 opening (O-4).** "as the Wave 4 session finishes R16 (O-4)" is replaced by where R16
  landed: PR 308, `c3c1c967d` on `main`; L-R16, `e4e01d467` on `design/base`.
- **§8's closing paragraph is unchanged**: the Thesis-composer questions filed under O-8 are
  not answered by the ruling and stay with the owner (O-21).

Coordinator rulings of 2026-12-02 applied (the lead coordinator's rulings under the owner's
`/goal` of that day, as revised the same day after a contradiction check; text in
`01-ruling-design-grill.md`; the blocks above are edited in place and the spec holds the same
text; §1.9 is not changed, except §1.9.8's additive `help`, S6-Q11 below):

- **§1.2 Changes, §1.7.1 and §4 Forward credit model and Forecast (C-S2-13).** A forecast year
  is compared with the last actual period the module writes and the badge names it (`vs
  FY2025`; `vs LTM` where a module writes LTM). §1.7.2's example list is unchanged.
- **§1.5 (O-10).** The O-10 hold is replaced: the direction table gains "EBITDA margin: higher
  is better" and "added interest: lower is better" (S1, L-S1b). §4 Rates, FX & hedging still
  cites "§1.5, O-10" for the hedge-benefit badge's colour.
- **§1.5, §1.7.4 and §1.8 (O-25, C-O25 as revised).** The O-25 hold is replaced: `action` is
  only on primary actions; links, the focus ring, the current-tab underline and positive
  figures use `pastel-blue-ink`; the focus ring keeps 3:1. The signed-figure row's blue ink
  is no longer marked proposed; its red ink still is.
- **§1.7.8 (O-20, C-S2-18 as revised).** The lead-less prose ruling holds, and "Read more"
  applies only to a paragraph with a `Lead:` line. With more than three key findings, every
  one is drawn in full and none is hidden behind a disclosure.
- **§3.2 item 3 and §4 Legal & covenants, Structure card (O-9, C-O9 as revised).** Financial
  foundation writes EV, equity and % of EV with their basis; the page computes nothing; the
  card draws no support map and carries one link to Evidence validation's "Map: support and
  contradiction". Both O-9 holds are gone from the cell and the card.
- **§4 Evidence validation, Clearance card (O-7).** A fourth chip, "Scope limit n", grey; all
  four always drawn.
- **§6.2 Matching (O-14).** Later reads match the stored FIGI first.
- **§6.3 and §7 (O-18, C-O18 as revised).** "Senior lev" is drawn in Library and Coverage,
  reads "secured leverage" and is headed "Secured lev"; Library's Rating is the index rating
  as written.
- **§8 (O-21; owner, 2026-12-02, relayed by the lead coordinator).** Two places contradicted
  `AGENTS.md` as approved (`248a3dc7c`) and are changed, here and in the spec: the export is
  Excel only, with no Credit Snapshot PDF file (R3 stands), and the closing paragraph records
  the approval in place of the hold. The rest of the composer and distribution text is as
  written. The two O-8 questions stay with the owner. The coordinator's C-O21 was withdrawn
  before the owner ruled.
- **§4 Legal & covenants, Structure card, and §4 Financial foundation (C-R2, C-R10).** The
  Structure card draws Legal & covenants' own items (legal entities, intercreditor terms, its
  capital-structure section) and no class ladder, and carries two links: one to the ladder on
  Financial foundation's page and one to Evidence validation's map. The whole ladder (Cash,
  Secured, Unsecured, Subordinated, Net debt, cumulative leverage, Equity, EV, % of EV) is
  in Financial foundation's paragraph, read from that module's debt stack and the EV, equity
  and % of EV it writes. §3.2 item 3 is unchanged.
- **§4 Financial foundation and §3.2 item 3 (C-R14, C-S7-5).** The ladder is the page's one
  debt-stack drawing; the earlier "debt stack" item is gone from the list. A capital-structure
  row written Not supplied is not drawn, and its gap stays in the trace and Evidence; this
  replaces "empty rule until written" for those rows. The Financial foundation row of §3.2
  item 3 gains "enterprise value date".
- **§4 Financial foundation, §3.2 item 3, the Structure card and §1.7.7 (C-S7-1, C-R15,
  C-S7-3).** EV and equity are written only as a source states them, with basis and
  enterprise value date; the share of EV may be worked out by the module from a stated EV and
  the facility's stated amount, both named in Basis; one set at the latest End date. The
  Structure card draws CP-4's capital-structure section as its written table, nothing added.
  On Forward model the period chips offer FY only.
- **§4 Rates, FX & hedging (O-11).** The hedge terms table adds the module-written Notional
  column. Its place is S3's fixed-layout choice and follows the module's column order (C-R12).
- **§6.2 headers (O-13).** A tab in the peers layout is not read and reads "peer layout: not
  read"; all 25 issuer-layout headers are required (C-R11).
- **§6.2 sectors (O-22).** An issuer the RV book does not hold: L1 and L2 "Unclassified", L3
  the run's own catalogue sector, labelled as the run's.
- **Markers dropped under O-19** (S1's theme values and S6's words, approved as built): §1.4's
  `text-small-strong` value; §1.8's `pastel-red-ink` `#C2410C` (spec only; the block above
  never carried that sentence), Dark and Dim values, and Depth; §6.4's "N with no end date"
  (spec only; it is quoted with its marker in the O-32 entry above, as first applied).
- **Markers kept.** O-19 as ruled names S1's theme values, S2's and S6's words and S5's
  rules. No marker on a size or on a word of S3's is dropped: §1.4's bento grid, §1.5's
  `pastel-red-ink` for a negative figure, §1.7.1's dot, §1.7.2's badge size, §1.7.3's stroke,
  §1.7.5's chip height, §1.7.7's chips, §4's structure-link roles, rank short forms,
  hedge-benefit text and Clearance roles, and every marker inside §1.9, which is not edited.
  C-R13 (coordinator, 2026-12-02): O-19 covers sizes as well as words. These markers are
  left in place and removed in the end-batch docs pass, which records the final built values
  after the Impeccable critique; until then the built value is the rule.
- **§4 Financial foundation, the cash conversion waterfall's first row (C-D3-3).** One
  sentence after "No Periods card.", here and in the spec: one fixed "EBITDA" row in every
  run, the basis as a word tag on each figure when bases differ, `–` only for a gap. It
  supersedes S3-T15's table drawing (`01`). §1.9 is not changed.
- **§1.9.8 (S6-Q11; additive, listed with C-D3-1 for the owner).** `DataTableColumn` gains
  the optional `help`: `DataTable` draws it as a tooltip trigger on the heading and as the
  heading's accessible description; the heading stays the sort control; a column without
  `help` is unchanged. Built by S2 in L-S2b. Here and in the spec, identically (D-5).
- **§6.3 Side (S6-Q12).** The side text's row-selection sentence is replaced: the
  "Open <issuer> panel" button in the pinned Issuer cell selects the issuer and fills that
  panel (pressed while selected; no row tint); the issuer's name opens its report. The line
  under "Restored" above gives the text now in the spec.
- **§1.9.2 (C-D5-2 (c), owner, 2026-12-02; C-D6, coordinator).** The direction rule is added
  after the bullets: one table of measures, the better direction, the endpoint rule, every
  `tone()` key and Coverage's fields, followed by `tone()` and `changeTrend` alike. `tone()`
  gains three keys and judges a zero leverage endpoint; Coverage's `verdict`, `changeTrend`
  and `trend_word` give a negative cover endpoint no direction; the props and the badge do
  not change. Built as T15 after L-S3b and L-S6b. Here and in the spec, identically (D-6).
  It replaces C-D5-1's "a case where the two disagree is reported" for the measures in the
  table.
- **C-D5-1 (S6-Q14 revised).** No spec text changes: Coverage's delta badge takes its tone
  from `signal.ts`'s `tone(key, change, current, prior)` through a column-to-key lookup and
  its text from `changeText`, as §1.9.2 says. §1.9.2 is unchanged.

End-batch docs pass D-4, with the rulings on its points C-D4-1 to C-D4-3 (2026-12-02; the
blocks above are edited in place and the spec holds the same text; §1.9 is not changed):

- **§1.5, the Recommendation row (D-1b).** It names the set §1.9.5 names, in §1.9.5's words
  with the column's `pastel-` token names: Strong OW and Strong UW added, and "Neutral" an
  outline chip that keeps its word.
- **§1.7.7 (C-R17).** One sentence: CP-2G's instruction sentence is carried in
  `cpos_launch_prompts.FORECAST_BLOCK`, not in the sha-pinned method files.
- **§4 Financial foundation (C-R18).** One sentence: the ladder's EV and Equity rows and its
  % EV column show the latest End date, named, whatever period chip is selected; the
  debt-stack classes follow the chip where the module writes that period.
- **C-R14 and C-R15.** Already in §4 Financial foundation and the Structure card (D-2e,
  D-2f); no change. C-R13's final values wait for L-S2a (S2's sizes).
- **§3.2 item 6 (C-D4-1).** One clause: a period kind the sources do not hold is not
  written, so Forward credit model writes FY columns only and its chips offer only FY
  (C-S7-3).
- **§4 Forward credit model and Forecast (C-D4-2).** The model's header example starts
  with `<base>A`, the base period as written (C-S2-13), in place of the stale `LTM A`.
- **§4 Financial foundation (C-D4-3).** One sentence after C-R18's: a debt-stack class
  written in some periods but not the selected one is drawn, that period's cell `–` with
  the gap icon; a class written in no period is not drawn.

End-batch docs pass E6 (2026-12-03; the blocks above are edited in place and the spec holds
the same text; §1.9 is not changed). Paths are under `web/src/` unless given in full:

- **Markers removed (C-R13; O-19 closed: C-O19, and the owner's "Approve as built",
  2026-12-02).** Each value was read from the code on `design/base` `c5396e305`:
  - §1.4 bento: 12 columns, `--bento-gap` 16 px, `--bento-row` 136 px, a cell 3 columns from
    1280 px and 4 below, card padding 16 px (`components/kit/Bento.tsx`; `styles/theme.css`
    lines 367 to 369). The row's breakdown (label, value, caption and gaps) is removed: it
    summed to 134 px and is not how `components/kit/MetricTile.tsx` is built (8 px gaps, a
    32 px source target in row 1). The token is the rule.
  - §1.5 signed figure: negative in `pastel-red-ink` (`pages/connected/visuals/ForecastGrid.tsx`
    draws `text-worse-mark`, which `styles/theme.css` line 135 aliases to `pastel-red-ink`).
  - §1.7.1 dot: 8 px, 8 px gap (`components/kit/MetricTile.tsx`, `size-2`, `gap-2`).
  - §1.7.2 badge: height 20 px, padding 0 6 px, radius 6 px, text 12/16 medium tabular, arrow
    12 px (`components/kit/DeltaBadge.tsx`: `h-5 px-1.5 rounded-ds-xs text-caption`, `size-3`).
  - §1.7.3 gauge: ring 64 px, stroke 6 px (`components/kit/ConfidenceGauge.tsx`, `SIZE`,
    `STROKE`).
  - §1.7.5 status chip: 24 px tall, 14/22 text, 6 px dot (`components/kit/StatusChip.tsx`:
    `h-6 text-small`, `size-1.5`).
  - §1.7.7: a group with one option is drawn (`components/kit/ToggleChips.tsx` returns
    nothing only for no option; C-S3-6).
  - §4 Legal & covenants, connector roles: each distinct connector word keeps one role, taken
    in the order blue, violet, teal, amber (`pages/connected/report/leads/cp4.tsx`,
    `CONNECTOR_ROLES`). Amber is a fourth role the earlier text did not name.
  - §4 Rates, FX & hedging: the badge text `–37.5% vs before hedges`
    (`pages/connected/report/MacroSensitivity.tsx`, `hedgeChange`; key
    `pages/connected/report/answerKey.G14.test.tsx`).
  - §4 Security selection: `2L` and `Sub` (`pages/connected/report/leads/instrumentRows.ts`,
    `SHORT_RANK`).
  - §4 Evidence validation: Passed green, Restricted amber, Blocked red; Critical red,
    Material amber, Minor and Scope limit grey (`pages/connected/report/leads/validation.tsx`,
    `STATUS_ROLE`, `SEVERITY_ROLE`; `validationData.ts`, `shapeOf`). A status word outside
    the module's own set is an outline chip.
  - Module card sizes (owner, "Approve as built"): metric 3 of 12 columns, list, chart and
    prose 6, prose two rows tall, table 12; below 1280 px metric 4, list, chart and prose 8
    (`components/kit/Bento.tsx`, `SIZE_CLASS`). §1.9.7 states these and is unchanged.
- **Markers that stay.** Those inside §1.9 (frozen text), and the three quoted in "Corrections at
  S0" above (the `#C2410C` red ink, "N with no end date" and "its red ink still is"), which record the text as first applied. Their values are the built ones: `pastel-red-ink` `#c2410c` in `web/src/styles/theme.css`, and "N with no end date" in `web/src/pages/connected/Coverage.tsx` (about line 335).
- **§4 Overview (S2-Q1).** "gross leverage with net and PF beneath" becomes gross leverage, then
  net leverage as its own tile with the written pro forma as that tile's `proForma` (frozen
  `MetricTile`, §1.9.3; no §1.9 change). As built in
  `pages/connected/report/overview/OverviewCreditGauges.tsx`.
- **Confirmed, no change.** §1.5's Recommendation row (D-1b) matches `RECOMMENDATION` in
  `components/kit/StatusChip.tsx`. C-R14, C-R15, C-R17, C-R18 and C-D4-3 are in the page text
  since D-4; CP-2G's sentence is in `src/deploy_workflow/owners/cpos_launch_prompts.py`
  `FORECAST_BLOCK` (the line marked G-28).
- **Left for the owner, text unchanged.** The amber connector role above (also for the
  Impeccable critique); the "Undrawn facilities" tile that `OverviewCreditGauges.tsx` draws and
  §4 Overview does not list; §1.7.2's "whether an arrow is drawn is owner to decide" for a zero
  change, where `DeltaBadge.tsx` draws none; the `DESIGN.md` direction-table rows and "Total" →
  "Gross leverage", which this pass does not edit.
- **Built token values (O-19).** Read from `web/src/styles/theme.css`: Light from the `@theme`
  block (lines 1 to 354) and `:root` (lines 363 to 370), Dark from lines 376 to 482, Dim from
  lines 484 to 590. Hexes are as the file writes them. The table lists the tokens this document names; the Dark and Dim blocks of `theme.css` also override other `--color-*` tokens (success, warning, error, info, the `scale-*` steps, focus), which stay in `theme.css` and are not repeated here.

| Token | Light | Dark | Dim |
|---|---|---|---|
| `surface-canvas` | `#fafafa` | `#0b0b0d` | `#34322f` |
| `surface-card` | `#ffffff` | `#141417` | `#403d39` |
| `surface-subtle` | `#f4f4f5` | `#202026` | `#48453f` |
| `surface-selected` | `#eff6ff` | `#14213d` | `#3a4358` |
| `surface-raised` | `#ffffff` | `#1b1b20` | `#4a4742` |
| `surface-inverse` | `#0a0a0a` | `#2a2a31` | `#24221f` |
| `text-primary` | `#0a0a0a` | `#f4f4f5` | `#f6f3ed` |
| `text-secondary` | `#52525b` | `#b8b8c2` | `#d6d2c8` |
| `text-tertiary` | `#27272a` | `#e4e4e7` | `#ebe7de` |
| `text-small-strong` | `#27272a` | `#e4e4e7` | `#ebe7de` |
| `text-disabled` | `#686872` | `#8c8c97` | `#c2bcb1` |
| `border-hairline` | `#e4e4e7` | `#2a2a31` | `#57534e` |
| `border-container` | `#d4d4d8` | `#3a3a43` | `#67625b` |
| `border-control` | `#71717a` | `#8c8c97` | `#a8a399` |
| `action` | `#1d4ed8` | `#1d4ed8` | `#1d4ed8` |
| `action-hover` | `#1e40af` | `#2563eb` | `#2563eb` |
| `action-pressed` | `#1e3a8a` | `#1e40af` | `#1e40af` |
| `action-subtle` | `#eff6ff` | `#172554` | `#2e3b5c` |
| `action-subtle-hover` | `#dbeafe` | `#1e3a8a` | `#3c4d78` |
| `action-disabled` | `#e4e4e7` | `#2a2a31` | `#57534e` |
| `pastel-green-fill` | `#f0fdf4` | `#11291a` | `#3a4a3b` |
| `pastel-green-ink` | `#15803d` | `#6ee7a0` | `#b5e6b8` |
| `pastel-green-soft-fill` | `#f7fee7` | `#1c2711` | `#444a33` |
| `pastel-green-soft-ink` | `#4d7c0f` | `#bef264` | `#d3e79a` |
| `pastel-grey-fill` | `#e9eef4` | `#26282f` | `#4a4c50` |
| `pastel-grey-ink` | `#475569` | `#b9c0cc` | `#d0d4db` |
| `pastel-red-soft-fill` | `#fff1f2` | `#2e1520` | `#554046` |
| `pastel-red-soft-ink` | `#be123c` | `#fda4af` | `#fbc0c8` |
| `pastel-red-fill` | `#fef2f2` | `#2f1612` | `#574037` |
| `pastel-red-ink` | `#c2410c` | `#ff9a85` | `#fcc0aa` |
| `pastel-amber-fill` | `#fff7ed` | `#2b2009` | `#554625` |
| `pastel-amber-ink` | `#b45309` | `#fbbf24` | `#f6d27a` |
| `pastel-blue-fill` | `#eff6ff` | `#15233f` | `#37455f` |
| `pastel-blue-ink` | `#1d4ed8` | `#8db4ff` | `#b3caff` |
| `pastel-violet-fill` | `#f5f3ff` | `#241b3f` | `#473f5f` |
| `pastel-violet-ink` | `#6d28d9` | `#c4b5fd` | `#d9cffc` |
| `pastel-teal-fill` | `#f0fdfa` | `#102a28` | `#37504b` |
| `pastel-teal-ink` | `#0f766e` | `#5eead4` | `#a8ebe0` |
| `chart-1` | `#1d4ed8` | `#9cbbff` | `#d1dfff` |
| `chart-2` | `#341b55` | `#8341cf` | `#a372dc` |
| `chart-3` | `#8e8e96` | `#8e8e94` | `#aeaeb3` |
| `chart-4` | `#ea580c` | `#f36d1f` | `#f79e6a` |
| `chart-5` | `#6d4bb5` | `#9677dd` | `#b49fe7` |
| `chart-6` | `#4f93f7` | `#68a9f7` | `#8fbff9` |
| `chart-other` | `#71717a` | `#808088` | `#9d9da3` |
| `--depth-card` (`shadow-card`) | `0 1px 2px rgb(0 0 0 / 0.04), 0 4px 12px rgb(0 0 0 / 0.05)` | `none` | `none` |
| `--depth-card-hover` (`shadow-card-hover`) | `0 1px 2px rgb(0 0 0 / 0.06), 0 6px 16px rgb(0 0 0 / 0.08)` | `none` | `none` |
| `--radius-ds-xs` | `6px` | same | same |
| `--radius-ds-sm` | `8px` | same | same |
| `--radius-ds-md` | `12px` | same | same |
| `--radius-ds-lg` | `20px` | same | same |
| `--radius-ds-full` | `999px` | same | same |
| `--bento-gap` | `16px` | same | same |
| `--bento-row` | `136px` | same | same |
| `--bento-row-terminal` | `32px` | same | same |

Token names in the first column are the `--color-<name>` custom properties of `theme.css`
(for example `surface-card` is `--color-surface-card`); the `--` rows are written as in the file.

Not verified: 21st.dev component source code and props (the S1 to S7 pages were fetched on
2026-12-01, `declared-inputs-21st.md`; none showed source code or props; the gauge page
returned 404 and the work-PC pages were not fetched) and the licences shown there as
"unknown" or "no-license"; the OpenFIGI endpoint, header name and limits against a live
request (they were fetched on 2026-12-01 into S4's Declared inputs,
`briefs/S4-market-data.md` (removed by O-23; in git history at `515dcb155`), from one page that shows no version date; no request was made);
the BDP field names; the RV book's real file type, header rows and tab list; the
proposed px values on a rendered page; that the existing contrast test can hold three themes
without restructuring; R16's final layout (not finished when this was written). For the S0
corrections: no code was run against §1.9.8 or §1.9.9 (that `DataTable` can be built on `Table`
with a sticky header, a pinned column and full rows is not proved); the contrast figures in
§1.8 were computed by the WCAG formula, not by `theme.test.ts`; that no tracked run holds a
limitation two modules share (§1.9.9's key was not exercised on one). For the §1.9.7 change of
2026-12-02: the owner's card answer was copied from the lead coordinator's record and not seen;
when it was written, S2's branch still exported the kit grid as `Bento` (the rename is S2's,
told by message), so no code was run against the new name. For the O-8 and O-4 edits of
2026-12-02: the mapping was read from S2's branch, which is not on `design/base`, and S2's
chip tests were not run; §1.5's Recommendation row, which names OW and UW only, was not
changed (D-4 changed it later, D-1b). For the coordinator rulings of 2026-12-02: the owner's `/goal` was copied from the lead
coordinator's rulings file and not seen; no code or rendered page was checked against the new
text; that "secured leverage" is the measure G-19 and G-24 call "Senior lev"; the focus
ring's 3:1 in any theme; in Light `pastel-blue-ink` and `action` are both `#1D4ED8` (§1.8), so
what O-25 changes on a Light page was not looked at. For §8: the owner's words on O-21 were
relayed by the lead coordinator and not seen; `AGENTS.md` was read at `248a3dc7c`. For C-R2 and
the O-11, O-13, O-22 and O-19 sync: which capital-structure figures Legal & covenants itself
writes was not read from its handoff or method; S4's build (the required headers, the
peer-layout text) and S1's values were not read; which markers O-19 covers is this writer's
reading of the ruling's three named groups. For C-R10 and C-R11: CP-4's and CP-1's handoffs
("Chart data: debt stack", the capital-structure section) and S4's report of the 25 required
headers were not read; the count of 25 matches the headers listed in §6.2 less the two BICS
columns. For C-R14 and C-S7-5: the proof CP-1's capital-structure rows (all Not supplied, as the
ruling gives them) were not read. For §1.9.8's row count and index: S5's question and S2's
build were not read; no code was run against the two props; whether
`react-aria-components`' `Table` already sets `aria-rowcount` or `aria-rowindex` itself was
not checked. For C-D3-3's sentence: S3-T15's build and the 2026-11-30 redo-review ruling it
cites were not read, and no page was rendered. For D-4: no page was rendered and no code was
read against its three sentences; `cpos_launch_prompts.FORECAST_BLOCK` was not read. For
C-D4-1 to C-D4-3: applied as ruled; no handoff, build or rendered page was checked against
them (that CP-1 never heads a statement column with LTM is taken from C-S7-3, not read). For
E6: no page was rendered and no test was run against the recorded values; the signed-figure
red ink was read in `ForecastGrid.tsx` only, not in the models or the assumptions grid; the
owner's "Approve as built" was read from the coordinator's files, not seen; the token table
was read from `theme.css` by line range and not compared with `theme.test.ts`.
