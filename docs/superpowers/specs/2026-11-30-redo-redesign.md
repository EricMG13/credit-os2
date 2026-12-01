# Redo redesign: specification

Revision 1 · 2026-11-30 · base `origin/main` `98050ac9951cbc6f3f3285b8e4fba7b12bd1f91b` · rules in
[`docs/rulings/2026-11-30-redo-review.md`](../../rulings/2026-11-30-redo-review.md) (decisions
`D-1` to `D-51`, applied defaults `A-1` to `A-6`) · plan in
[`../plans/2026-11-30-redo-redesign.md`](../plans/2026-11-30-redo-redesign.md).

## Outcome

A portfolio manager or credit committee member who has not read the source documents opens
Coverage, screens and compares issuers on comparable periods and current market data, opens an
issuer's report, and reads the same fixed layout for every issuer and run: short figures in
finance notation, visuals where they are faster than text, and every explanation, gap and source
one click away in the source pane.

## Scope

In: the display rules (§1), the shell (§2), fixed module layouts and typed module output (§3),
the report pages (§4), Evidence (§5), Coverage with its market file (§6), Library (§7).

Out: paid runs (new typed output is proved on the no-cost proof handoffs and on readers for the
retained TransDigm handoffs); the Bloomberg API; phone layouts (desktop only, 1024 px and wider);
e-mail or Teams notifications; Signal's own screens beyond the links in §6.7; the Start run flow;
Deliverables; any workbook.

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

`YoY` is used only when the two periods are a year apart by the existing rule
(`kit/changes.ts` `yearApart`); `QoQ` only for consecutive quarters. A `pp` figure is used only
where a module wrote one and it is quoted.

### 1.3 Basis tag, source icon and pane (D-19, D-20, D-22, D-46)

- A figure's caption is `period · tag`, the tag one of Reported, Adjusted, Covenant, PF, RR, read
  from the module's written basis by a fixed table of phrases; an unread basis gives no tag and
  the note state. A pro forma figure the module states beside a figure is a second value on the
  same tile (`4.88x · PF 6.02x`).
- No basis, calculation or limitation sentence is drawn on a tile, row, chart or under a chart.
- Icon states, the first that applies: **gap** (the module states the value is missing or not
  calculable; red `#DC2626`, triangle), **limitation** (a written limitation, an adjustment or a
  mismatched basis; amber `#B45309`, diamond), **note** (a basis only; blue `#1D4ED8`, "i"),
  **source** (grey, the present icon). The label reads "Sources · 1 gap", "Sources · 2
  limitations". A count is drawn when above one. Colour is never the only signal.
- Pane order: findings, limitations, basis, source references. One legend in the pane.
- A missing value is `–`. A table or list whose rows are all without figures collapses to one
  line ("8 tests · no current ratio supplied") that opens the rows. Notes under a chart move to
  its pane. An empty card is not drawn.
- A module's limitations are a count in the module header ("3 limitations") opening the pane, and
  a list under Evidence › What's missing.
- The "Highlight source icons" switch is removed.

### 1.4 Spacing and type (D-24)

Tokens in `web/src/styles/clean-sheet.css`, recorded in `DESIGN.md`, used by every screen: 4 px
grid; row height 40 px (32 px compact); card padding 16 px; label to value 12 px; table column gap
16 px; cards 24 px apart; sections 40 px apart; body line height at least 1.5; text measure at
most 72 characters; body text at full contrast; figures in the text face with tabular numerals,
right-aligned in tables. No Geist Mono for figures; mono stays for hashes and codes on Evidence.

### 1.5 Colour (D-33, D-42, D-43)

| Meaning | Where | Colour |
|---|---|---|
| Qualitative opposites | pros and cons, supports and pressures, flow lanes, LME paths, view chips | blue `#1D4ED8` and red `#C2410C` |
| A number that moved | everywhere but models and Forecast | green `#15803D` better, red `#C2410C` worse, by `DESIGN.md`'s direction table; grey with "up"/"down" where no direction |
| A signed figure | models, Forecast, the assumptions grid | blue positive, red negative |
| Credit temperature | any credit metric below | amber tint for warm, red tint for hot, nothing otherwise |
| Gap, limitation, note | the source icon | §1.3 |

Credit temperature bands (defaults; an admin may edit them, §6.2):

| Metric | Warm | Hot |
|---|---|---|
| Gross or net leverage | 5.5x to under 7.0x | 7.0x and above |
| Interest cover (EBITDA / cash interest) | 2.0x to under 2.5x | under 2.0x |
| FCF / debt | 0% to under 5% | under 0% |
| Liquidity / (short-term debt + maturities in 12 months) | 1.0x to under 1.5x | under 1.0x |
| Covenant headroom | 5% to under 15% | under 5% |

Examples: leverage `6.53x` warm, `7.00x` hot, `5.49x` no tint; cover `2.00x` warm, `1.99x` hot,
`2.50x` no tint; a missing value no tint. The legend names the bands. A word or mark always
accompanies a colour.

### 1.6 Visuals (D-27, D-28)

A visual is used when it shows a trend, a comparison or a connection faster than the text;
otherwise the text is shaped (aligned figures, short labels, grouping). Components are taken or
adapted from the sources `DESIGN.md` lists. One draw-in when a figure first enters view, none
under reduced motion; hover dims what is not on the path. A donut is used only for the parts of
one whole in one period (segment, end market, geography, customer), with labels on the chart and
the total in the centre; never for a trend, a ranking or a comparison of issuers. The look is
approved by the owner on a mock-up of the TransDigm operating-model flow before it is applied
(plan gate M1).

## 2. Shell (D-46, D-47)

- A left panel: a 56 px rail of icons for Coverage, Library, Signal, Runs, in that order; it
  opens to 240 px with labels on hover or keyboard focus and can be pinned (kept per browser).
  At its foot: Account & settings, Help, the account menu (display density, sign out) and, for an
  admin, Admin. Coverage is the page the application opens on.
- A slim top bar: search (`⌘K`), Start run (the one primary action), Notifications with an unread
  count. No area links in the top bar.
- The report header: issuer, a run switcher (`Deep · Sep-24 ▾`: the issuer's runs with date,
  pathway and state, and "Compare with…", which opens Changes), the page tabs. No loose switch or
  "Earlier runs" link.
- Keyboard: the panel is one landmark, each item reachable by Tab, the open state announced; the
  skip link still reaches the content.

## 3. Fixed layouts and typed module output (D-15, D-34, D-38, D-41, D-44, D-49)

### 3.1 Layout

Each module has one template: an ordered list of named slots. A slot is filled from a typed
table or field of the module's handoff, or by a reader for an older handoff; a slot nothing fills
is drawn in place as `–` with the gap icon and the reason "not in this run". A handoff section no
slot uses is listed under the module's Records and under Evidence › Audit, never in the main
flow. Two runs of different shape show the same page apart from their gaps.

Every module page: header (name, state, limitations count, confidence), bottom line, the
module's slots (§4), section contents (D-21: fixed short labels per module, current section
marked), Records.

Prose (D-34, amended 2026-12-01 by
[`docs/rulings/2026-12-01-lead-less-prose.md`](../../rulings/2026-12-01-lead-less-prose.md)): each
paragraph with a lead is drawn as its lead, opening to the paragraph. With no lead, the Overview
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
3. **Coverage data.** One table per module, `| Field | Period | Value | Unit | Basis |`, the
   fields fixed below; a field the module cannot state is `Not supplied: <reason>`.

| Module | Fields |
|---|---|
| Financial foundation | revenue; EBITDA reported; EBITDA adjusted; EBITDA margin; capex; FCF; total debt; net debt; gross leverage; net leverage; secured leverage; interest cover; cash; undrawn committed facilities; fiscal year end; period kind and end date for each period |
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
   interest; tax; working capital; capex; FCF (replacing "cash proxy"); dividends; debt
   repayment; closing cash; closing debt.
5. **Split cells** (D-38): Security selection's comparables and instrument tables, Refinancing &
   LME's paths (`Path | Feasibility | Likelihood`, each of Low, Medium, High or Not assessed) and
   Legal & covenants' baskets (`Basket | Type | Floor | Share of EBITDA | Ratio test`) are typed
   columns, one fact per cell.

The selected-method revision that carries each change is recorded as `METHODOLOGY-REVIEW.md`
requires. CP-1's `FY2024 / 2024-09-30` Period cell stays as it is (acceptance and matching depend
on it); only its drawing changes.

## 4. Report pages

Each line is a slot; the form is fixed. Decision numbers are in the ruling.

**Overview.** The call (bottom line as a lead, opening; open where there is no lead, §3.1); credit gauges strip (gross leverage
with net and PF beneath; cover; the tightest covenant level on a scale, the current ratio `–`
when not supplied; liquidity), each with its YoY change, temperature tint and icon, and no
figure repeated elsewhere on the page; key findings as leads; "Against the view" and "What would
change it"; maturity wall; structure by rank; downside; forward path; dates to watch.

**Financial foundation.** Gauges; Margins and KPIs table (`Metric | FY23 | FY24 | Δ YoY`, margins
only; a dumbbell only when the change is at least a tenth of the axis range); earnings and debt;
cash conversion waterfall; debt stack; maturities; periods; prose as leads.

**Earnings changes.** Results table with YoY; bridge waterfall. **Earnings quality.** Leverage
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
`LTM A | FY25E | FY26E | FY27E | CAGR or Δ | trend`, rows P&L (§3.2 item 4, with growth and margin
rows), Cash flow, Balance sheet, Credit stats (gross and net leverage, cover, FCF / debt), thin
rules between groups, signed figures blue and red, credit stats with the temperature tint, one
case control and "Show all rows". Sources and uses waterfall for the selected year. What breaks:
the Downside reference lines. No list of notes under any chart.

**Legal & covenants.** Test ladder: one scale in x, each test a labelled line at its level, and
one mark for Financial foundation's reported net leverage labelled "reported net lev 4.88x · not
the tested ratio"; basket table (§3.2 item 5; capacity and usage `–` when not supplied, one note
for the table). **Refinancing & LME.** Need by year (maturities against committed resources);
paths grid (Feasibility across, Likelihood up, chips blue to red from consensual to coercive,
"Not assessed" in one row beneath). **Recovery & fulcrum.** Waterfall by class with the fulcrum
marked. **Security selection.** Comparables table (`Comparator | Rank | Moody's | S&P | Fitch |
Mat | Size | YTM | 3Y DM | Δ vs reference`, the issuer's instrument pinned first, peers then
benchmarks, Δ as a diverging bar) with a DM-against-maturity scatter; instrument matrix (terms
in a header line, Fundamental, RV and Structural chips in blue, red or grey with their words, the
final bucket a badge, rationale behind "Why"). **Ratings & triggers.** Agencies as columns;
trigger ladder (a status naming a past action is marked or set apart:
`docs/rulings/2026-12-01-unsettled-rating-status.md`). **Market-implied risk, Liquidity, Rates,
FX & hedging, Research questions, Source readiness, Evidence validation, Committee decision.**
Their present leads on the fixed template, under §1.

## 5. Evidence (D-44, D-45)

Four tabs. **Trust** (the page opens here): counts by severity; the five highest gaps as one
line each; source coverage as a timeline of documents by period and type, supplied against
required; checks passed of checks run. **Find a figure**: search any figure or statement of the
report by words or digits; a result gives module, period, document, page and line and opens the
pane. **What's missing**: a severity by module grid of counts that filters a table `Severity |
Gap | Module | Area | trace`, one row per gap, no group headers, with each module's limitations.
**Audit**, closed by default: handoffs, hashes, the run record, script checks, unused handoff
sections. A gap row without a title is reported among the run's checks, not drawn as a gap.

## 6. Coverage (D-3 to D-17)

### 6.1 Sources

1. Handoffs: the typed Coverage data tables (§3.2), with readers for older runs; an older run's
   absent field is "not in this run".
2. The market file (§6.2), labelled "Market data" with its read time.
3. Ratings entered at run start, dated, only where the market file has none for the issuer.

### 6.2 Market file and admin (D-5, D-6, D-8, D-43)

Admin only (Account & settings › Admin; no reader sees it): file path; interval (default 60
minutes, 15 to 1,440); on or off; last successful read, row count, last error; the read history;
the credit temperature bands. The reader accepts `.xlsx` or `.csv` with one row per instrument:
issuer name, ticker or CIK, instrument, seniority, currency, maturity, size, price, yield, DM,
spread, Moody's, S&P and Fitch ratings and each one's date. Required columns missing, or a file
that cannot be read, keeps the last good data and records the error. No fuzzy match of issuers:
CIK, then ticker, then exact name or alias (§6.7); unmatched rows are listed for the admin.
Values are drawn as the file gives them, under §1.2. A value is stale after one missed read;
stale values stay visible with a mark. The path is validated (absolute, a regular file, no
link), never shown to readers, and the file is opened read-only.

### 6.3 Page (D-7)

Top: saved-screen chips, "as of" time, search. Left: filters for rating (composite or one
agency, with NR), sector, tenor bucket, ranges for DM, spread and yield, ranges for net leverage,
interest cover and liquidity, trend (measure, YoY or QoQ, better, worse, no change), pathway and
report state, news in the last 7 days. Results, one control for the view:

- **Grid**: a row per issuer; default columns Issuer, Index rtg, Sector, 3Y DM, Net lev, Int
  cover, Liquidity, Δ Net lev YoY, News; sortable; a column chooser over every Coverage data
  field, the three agency columns and the market fields; temperature tint and, beside it, a mark
  for position against the group median (§6.5). An issuer with no figure for the period group
  shows `–`; there is no "issuers left out" text block.
- **Scatter**: any numeric field against DM, spread or yield; points labelled on hover; the
  fitted line (§6.5) off by default.
- **Trend**: small multiples of one measure over the issuers' reported periods.

A row opens a side panel: the issuer's figures against the group's quartiles, nearest peers
(D-14), the latest three Signal stories, Open report. The issuer's name opens its report.

### 6.4 Periods (D-2, D-10)

A period group is a kind (FY, LTM, quarter, half, nine months) and a calendar quarter of ending.
An issuer belongs through its Period table end date. Example: FY ending 2024-09-28 and FY ending
2024-09-30 are one group (FY, 2024 Q3); FY ending 2024-12-31 is another (FY, 2024 Q4); an LTM
ending 2024-09-30 is not in the FY group. The control offers the groups newest first as
`LTM · Q3-24 (7 issuers)`, opening on the newest group holding the most issuers. An issuer with
no end date is left out with "end date not stated". The header notes `ends Jul-24 to Sep-24`
when months differ.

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

A screen stores filters, columns, sort, view and period group, per account; shared screens are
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

A shelf: one row per issuer (issuer, ticker, sector; latest report as pathway, period, state;
runs; next event as date and short label; news count; Open). A row opens to its runs (all
pathways together) with Changes and Deliverables links. Sort by issuer, last updated, next
event; group by sector or pathway. No metric tiles; "View in Coverage" on each row. A preview
notice is drawn once at the top.

## Acceptance

For each slice of the plan: the tables above are the answer key, copied by hand into the tests;
the application is run on the candidate revision in a real browser against the preview
workspace (the synthetic Northbridge run and the retained TransDigm copy), the affected journey
is driven at 1440, 1280 and 1024 px, the visible result is asserted, the state is captured and
critiqued with Impeccable, and the same page is compared for both issuers (D-49). Fidelity:
every figure drawn is checked against the handoff value under §1.1 and §1.2, and the pane shows
the written value.

## Known limitations

- No completed live report has the typed output of §3.2; older runs show gaps where a reader
  cannot recover a field.
- The market file's column layout is this specification's; the desk's Bloomberg sheet must be
  built to it or mapped by the admin's header row.
- The retained TransDigm copy is a test assembly on FY2024 evidence with known inconsistencies.
