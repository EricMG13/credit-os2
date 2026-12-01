Written by mx-architect (Fable 5.2, high), 2026-12-01, revising the Opus 5.5 fallback draft.

# Spec amendments: `2026-11-30-redo-redesign.md` revision 2

Source of rules: `01-ruling-design-grill.md` (G-1 to G-31). Base text:
`docs/superpowers/specs/2026-11-30-redo-redesign.md` at `origin/design/base` `cb32b513d`. That
copy already holds the lead-less prose amendment to §3.1 and the unsettled-rating amendment to
§4; both stay. Each block below says where it goes and gives the exact text. Values marked
**proposed** are not in any ruling; they are this document's defaults, for the owner to approve
on the S1 and S3 mock-ups (O-19). Colours are token names; a hex appears only where `DESIGN.md`
or the spec already has it.

Owner opens (O-n) are listed in `01-ruling-design-grill.md`. Where a rule depends on one, the text
says "owner to decide".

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
> badge. A forecast year is compared with the last actual period and reads `vs <label>`
> (`–1.96x vs LTM`). Money changes are growth in %; the amount stays in the pane.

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
>   `text-small-strong` token whose value S1 proposes and the owner approves (G-18). Nothing
>   below 12 px.
> - Row heights: report tables 40 px (32 px compact); Library rows 36 px (G-19); Coverage grid
>   rows 32 px (G-24).
> - Module bento (G-6), **proposed**: a 12-column grid, 16 px gap; one cell is 3 columns at
>   1280 px and wider and 4 columns below 1280 px; row minimum 136 px (16 px padding, 22 px label,
>   12 px gap, 38 px value, 8 px gap, 22 px caption, 16 px padding), rows grow with content;
>   `grid-auto-flow: row dense`.

## §1.5 Colour

Replace the table with:

| Meaning | Where | Colour role (tokens, §1.8) |
|---|---|---|
| Qualitative opposites | pros and cons, supports and pressures, flow lanes, LME paths | `pastel-blue` and `pastel-red` |
| A number that moved | the delta badge, everywhere but models and Forecast | `pastel-green` better, `pastel-red` worse, by `DESIGN.md`'s direction table; `pastel-grey` where it gives no direction |
| A signed figure | models, Forecast, the assumptions grid | blue positive, red negative (meaning unchanged); **proposed** inks `pastel-blue-ink` and `pastel-red-ink`, because signature blue is for primary actions only (O-25) |
| Credit temperature | a dot beside the figure, never a tint | `pastel-amber-ink` dot warm, `pastel-red-ink` dot hot, none otherwise |
| Recommendation | chips that keep the word | OW `pastel-green`, modest OW `pastel-green-soft`, MW `pastel-grey`, modest UW `pastel-red-soft`, UW `pastel-red`; "Requires more work" `pastel-amber` |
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

Owner to decide (O-10): whether the direction table gains "EBITDA margin: higher better" and
"added interest from a rate shock: lower better". Until then both stay grey.

Owner to decide (O-25): whether links, the focus ring and the current-tab underline keep
signature blue. Until then they keep it, and S1 changes none of them.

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
  `· PF 6.02x` (14/22); the temperature dot (8 px **proposed**, 8 px gap) sits after the value.
- Row 3: caption `period · basis tag` (14/22) and the delta badge (§1.7.2), 8 px apart.
- Padding 16 px; radius 20 px (`radius-lg`); depth by theme (§1.8).
- Comparator: actuals against the period a year earlier (`YoY`), or the quarter before for a
  quarter (`QoQ`); a forecast year against the last actual period (`vs LTM`). No prior, no badge.
- No figure: the tile is not drawn. Never drawn: a "Better" pill, a "from X in FY23" line, a basis
  sentence, a band word, a tint.
- Props: §1.9.3.

### 1.7.2 Delta badge (G-7)

Adapted from `https://21st.dev/@serafimcloud/components/badge-delta`.

- Text: the `changeText` output (`+7.1% YoY`, `+22bps YoY`, `–0.95x YoY`, `–1.96x vs LTM`).
- Arrow: up for a rise, down for a fall, drawn before the text. Zero change: grey; whether an
  arrow is drawn is owner to decide.
- Colour: §1.5 "A number that moved".
- **Proposed** size: height 20 px; padding 0 6 px; radius 6 px (`radius-xs`); text 12/16 medium
  tabular; arrow 12 px.
- Props: §1.9.2.
- Accessible name: "fell 0.95x year on year, better" (word from the direction table, or none).

### 1.7.3 Confidence gauge (G-9)

Adapted from `https://21st.dev/@designali-in/components/gauge/gauge` (MIT, per the relay).

- Ring 64 px across; **proposed** stroke 6 px; track `pastel-grey-fill`; arc in the status ink
  (§1.5).
- The published score inside (18/26, semibold, tabular); the module's status word beside it
  (14/22, medium), 8 px gap.
- Placeholder bands ≥75 High, 50–74 Medium, <50 Low apply only when the module writes no word.
- A second marker, if any, is in the tooltip.
- Placement: the module header, right; one bento cell on Overview.

### 1.7.4 Toggles (G-10)

- **Page tabs** (`https://21st.dev/@anubra266/components/tabs-component`): 40 px tall; label 14/22
  medium; 12 px padding; current tab `text-primary` with a 2 px underline (**proposed** colour
  `action`, O-25); others `text-secondary`. No count, no dot, no shadow, no fill.
- **Card view switch** (`https://21st.dev/@balick/components/segmented-control`): Figure | Table
  in the card's top-right corner, before the source icon; 32 px tall (the target minimum);
  radius 8 px; track `surface-subtle`; current segment `surface-card` with a hairline. No dot.
- **Period and case chips** (`https://21st.dev/@sean0205/components/toggle-group-1/size`): one row
  per card; 32 px tall; 12 px padding; radius 6 px; selected `surface-selected` with
  `text-primary` and a `border-container` edge. Forward model's controls merge into one bar.

### 1.7.5 Status badge and chips (G-12, G-17)

Adapted from `https://21st.dev/@arihantcodes_1f7b8c4d/components/status-badge`. A pastel pill:
fill `pastel-*-fill`, text `pastel-*-ink`, 24 px tall **proposed**, 14/22 text, a 6 px dot before
the word. The word is always drawn. Roles in §1.5.

### 1.7.6 Tables (G-11, G-31)

The HeroUI table shape (`https://21st.dev/@hero_ui/components/heroui-table`): header 40 px on
`surface-subtle`, rows 40 px with a hairline, figures right-aligned and tabular, text left, one
fact per cell, the source icon last. No bars inside cells.

### 1.7.7 Period chips (G-28)

A chip group `FY · LTM · Quarter` (§1.7.4 chips) on Financial foundation, Earnings changes and
Forward model. It offers only the period kinds the run holds; a group with one option is drawn
(**proposed**, §1.9.5; owner to decide). Changes follow the chip: `YoY` for FY and LTM, `QoQ` for Quarter. No
separate YoY/QoQ toggle and no module count beside it.

### 1.7.8 Findings (G-4)

Adapted from `https://21st.dev/@educalvolpz/components/ai-tool-call`. Bottom line and Key
findings are always open: a numbered list of 1–3 leads, each with its source icon. "Read more"
opens the full paragraphs in place. G-4 says a paragraph with no `Lead:` line shows its first
sentence. The lead-less prose ruling of the same day draws a lead-less call open in full and
forbids truncating module prose. Which holds is owner to decide (O-20); until then a lead-less
Bottom line or Key finding is drawn as `design/base` draws it today. Where a module writes more
than three key findings, whether the rest sit behind "Read more" is owner to decide. Other prose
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
  `#FFF7ED`, `#E9EEF4`). Dark and Dim values: S1 proposes, the owner approves.
- Every ink on its fill, and every text token on every surface, meets 4.5:1 in all three themes,
  checked by `web/src/styles/theme.test.ts`. Whether the 8 px dots must also meet 3:1 against the
  card (WCAG 1.4.11) is owner to decide.
- Depth, **proposed**: Light `shadow-card` = `0 1px 2px rgb(0 0 0 / 0.04), 0 4px 12px rgb(0 0 0 / 0.05)`
  plus the hairline; a clickable card lifts 1 px with `shadow-card-hover` on hover (no lift under
  reduced motion). Dark and Dim: no shadow; a raised card uses `surface-raised`, one step lighter
  than `surface-card`.
- Signature blue (`action`) is for primary actions only.

## §1.9 Frozen contracts (new; owner ruling on parallel sessions, 2026-12-01)

All seven cloud sessions start together (`03-plan.md` §4). A session that depends on another
session's component builds against the names and props below without waiting for the code. The
owning session implements each contract exactly as written. No session stubs, fakes or copies
another session's output. A contract changes only by an edit to this section, made by the lead
coordinator on the owner's word, and announced to every dependant.

What is frozen: file paths, export names, prop names and types, token names and roles, and the
rules. What is not frozen: colour values, px values marked **proposed**, and internal markup.

### 1.9.1 Tokens and themes (owner: S1)

File `web/src/styles/theme.css`; register `docs/design/design-system.md`. Tokens are CSS custom
properties in the existing `--color-<name>` form, so the utilities are `bg-<name>`,
`text-<name>` and `border-<name>`.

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
- A module's gap and limitation counts come from S3's gap reader (its export names are in S3's
  report), never from a count the module wrote. S7's period-kind reader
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
/** G-12. Matching ignores case. A word not on the scale returns `null` (O-8). */
export function recommendationRole(word: string): PastelRole | null;
export function relativeValueRole(word: string): PastelRole | null;
```

- `ToggleChips` and `PeriodChips` return `null` when given no option. With one option the group
  is drawn with that chip selected (**proposed**; owner to decide).
- There is no separate YoY/QoQ control: the caller passes `comparatorFor(kind)` on.
- Recommendation: OW `green`, modest OW `green-soft`, MW `grey`, modest UW `red-soft`, UW `red`,
  "Requires more work" `amber`. Relative value: Attractive `green`, Fair `grey`, Unclear `amber`,
  Expensive `red`.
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

File `web/src/components/kit/Bento.tsx`. CSS grid, no library.

```ts
export type BentoSize = "metric" | "list" | "chart" | "table" | "prose";

export interface BentoProps {
  /** "module": rows of at least `--bento-row`. "terminal": `--bento-row-terminal` units (Coverage). */
  density?: "module" | "terminal"; // default "module"
  /** The region's accessible name, when the grid is a landmark. */
  label?: string;
  children: ReactNode;
}
export function Bento(props: BentoProps): ReactElement;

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
> count; how a disagreeing written count is shown is owner to decide (O-6). The reader reads
> every table that any of these lists reads on `design/base` when the fix starts (the union), so no gap
> listed today drops out.

In item 3's table, Financial foundation row, add: "working capital; enterprise value; equity
value" (which module writes EV and equity, on what basis, and whether it also writes each
class's share of EV, is owner to decide, O-9).

Add item 6:

> 6. **Periods** (G-29). Financial foundation, Earnings changes and Forward credit model write
>    quarterly and LTM columns where the sources hold them, each column with its kind and end
>    date in the Period table; a period kind the sources do not hold is not written.

In item 4, after "working capital", add: "(the cash conversion bridge runs EBITDA, cash interest,
cash taxes, working capital, other operating items as written, operating cash flow, capex, FCF;
no unexplained residual is drawn)".

## §4 Report pages

**Overview.** Replace the first paragraph's list with:

> The call (Bottom line, §1.7.8); the confidence gauge cell; credit tiles (§1.7.1: gross leverage
> with net and PF beneath, cover, tightest covenant, liquidity); Key findings; the Clearance card
> (Evidence validation, two cells); "Against the view" and "What would change it"; maturity wall;
> structure; downside (amounts by §1.2: `–$5m`); forward path; dates to watch; one link
> "N limitations". No "What this run could not do" block.

**Financial foundation.** Replace "Gauges; Margins and KPIs table (… a dumbbell only when …);
earnings and debt; cash conversion waterfall; debt stack; maturities; periods; prose as leads."
with:

> Period chips (§1.7.7); tiles; Margins and KPIs table (`Metric | FY23 | FY24 | Δ YoY`, the last
> column a delta badge, no bar); earnings and debt (dumbbell; its right column the delta badge);
> cash conversion waterfall (§3.2 item 4); debt stack; maturities. No Periods card.

**Earnings changes.** Prepend "Period chips (§1.7.7);" and replace "Results table with YoY" with
"Results table with a delta badge column".

**Forward credit model and Forecast.** Replace "one case control and "Show all rows"" with "one
control bar (§1.7.4) holding the case chips, the period chips and "Show all rows"". Append:
"Credit-stat tiles compare each forecast year with the last actual (`0.29x · –1.96x vs LTM`).
The link "Open the forecast" is a secondary button. "Chart tables from this run" is not on
Forecast; it is under Evidence › Audit."

**Legal & covenants.** Replace the Legal entities and Intercreditor maps with:

> **Structure card** (G-13), a full row. Left: the entity chain, holdings → borrower →
> guarantors, top to bottom, entities as text (no white boxes), each link a pastel, labelled
> connector (Ownership, Guarantee, Payment rank; three distinct pastel roles, each with its
> word; **proposed** `pastel-blue`, `pastel-violet` and `pastel-teal`, none of which means better
> or worse). Right: the capital structure ladder, a stacked bar and a table `Class | Amount | Cum.
> lev | % EV`, rows Cash (drawn negative), Secured, Unsecured, Subordinated, Net debt, Equity, EV.
> EV, Equity and `% EV` are not drawn until the module writes EV and equity. Delivery adds no
> analysis, so `% EV` is drawn only when the module writes it, unless the owner approves it as a
> ruled computation labelled computed (O-9). Amounts and cumulative leverage are drawn as the
> module wrote them; the page does not reconcile them. Which support map joins the card is owner
> to decide (O-9).

**Rates, FX & hedging** (new line, replacing it in "Their present leads on the fixed template"):

> Rate shock: grouped bars per shock (before hedges, after hedges, each labelled with its
> amount), with the change after hedges as a delta badge (`changeText` on the two amounts;
> **proposed** text `–37.5% vs before hedges`; colour by §1.5, O-10). A shock whose
> after-hedge figure is missing draws only its before bar, with the gap icon. Hedged and unhedged
> split: one 100% bar, two pastel roles, each segment labelled with amount and share. Hedge terms:
> an always-open table `Instrument | Covered | Rate/strike | Maturity` (a Notional column is
> owner to decide, O-11). All-in cover and currency share are not drawn when not collected.

**Security selection.** Add before the comparables table:

> **Recommendation by instrument** (G-11): a table (§1.7.6) `Instrument | Rank | Price | Yield |
> RV | Recommendation | ⓘ`. One value per cell. Price to 2 dp; yield to 2 dp with `%`. No bars,
> no "rounded" text. Header caption "Prices as of <date>" (`31 Mar 2025`). A missing price is
> `–` and the row's icon is in the gap state. Rank short forms: First lien `1L`, Senior unsecured
> `SU`; **proposed** Second lien `2L`, Subordinated `Sub`; any other rank as written. RV and
> Recommendation are chips (§1.7.5, §1.5); the mapping of module words not on the scale (for
> example "Neutral") is owner to decide (O-8).

**Evidence validation.** Add:

> **Clearance card** (G-17), two cells. Left: the status as a status badge (§1.7.5; **proposed**
> roles Passed `pastel-green`, Restricted `pastel-amber`, Blocked `pastel-red`). Right: chips
> "Critical n", "Material n", "Minor n" (**proposed** roles red, amber, grey), counted by §3.2
> item 2's reader; each opens the pane on its gaps. A Scope limit chip is owner to decide (O-7).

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
> optional `BICS_LEVEL_1_SECTOR_NAME` and `BICS_LEVEL_2_INDUSTRY_GROUP_NAME`. Which of them are
> required, and how the second ("peers") layout is read, is owner to decide (O-13).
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
> What an issuer the RV book does not hold shows as L3 (nothing, or the run's own catalogue
> sector) is owner to decide (O-22).
>
> The index-statistics block and the sector-average blocks are read by their own header rows
> (the shapes in `tests/fixtures/market-data/index-statistics.csv` and
> `*-ratings-average.csv`) and feed Coverage's side panels.
>
> Matching (G-22): Borrower Name exact, then Company exact, then an admin alias. No fuzzy match.
> The matched row's Bloomberg ID and FIGI are stored with the issuer. Whether later reads match
> the stored FIGI first is owner to decide (O-14). Unmatched rows are "Unclassified" and listed
> for the admin.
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

> A 12-column bento with 32 px rows. It is built from the Coverage page as the Wave 4 session
> finishes R16 (O-4); what R16 settled and G-24 does not change stays.
>
> - **Top strip** (12 columns): saved screens; "RV book · read hh:mm" (with the stale mark);
>   period group; search; filter chips (`https://21st.dev/@andrewlu0/components/filters`) for
>   rating, sector L1/L2, tenor bucket, DM, spread and yield ranges, net leverage, cover, trend,
>   pathway or state, news.
> - **Main** (8 columns): the issuer grid. Default columns Issuer, L1/L2, Rating, 3Y DM, Δ DM 1M,
>   YTM, Net lev, Total lev, Senior lev (each leverage with a delta badge), Cover, News. Sort,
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
> Int cover (each with a YoY delta badge), Rating, Next event, Open. No liquidity column. Which
> field "Senior lev" reads and which rating is shown is owner to decide (O-18). Sort by any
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
> Excel and PDF, each stamped with run ID, author and date. Each save is a new version on the run;
> earlier versions stay readable.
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

Whether this replaces R1, R2, R3 and R5 of
`docs/rulings/2026-11-25-deliverables-and-recommendations.md` is owner to decide (O-8). §8 is not
built until the owner approves the `AGENTS.md` wording in `01-ruling-design-grill.md` (O-21): today
`AGENTS.md` makes the Deliverables page tiles only, with no contents shown, and R3 dropped the
Credit Snapshot PDF.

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

Not verified: every 21st.dev URL and licence (none opened); the OpenFIGI endpoint, header name
and limits; the BDP field names; the RV book's real file type, header rows and tab list; the
proposed px values on a rendered page; that the existing contrast test can hold three themes
without restructuring; R16's final layout (not finished when this was written).
