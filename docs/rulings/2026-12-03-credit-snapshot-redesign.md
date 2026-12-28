# Credit Snapshot workbook redesign: the firm's template at full width

by: user (decisions CS-1 to CS-12, as relayed by the coordinating session); the rulings CS-R1 to CS-R15 are the document author's (`mx-architect`) and are marked as such
date: 2026-12-03

This is a decision record. It does not lift the paid-run pause and carries no `lifts:` or
`configs:` line. No provider was called in writing it, and nothing it describes is built: the
build plan is `docs/superpowers/plans/2026-12-03-credit-snapshot-redesign.md`.

The owner approved two mock-ups on 2026-12-03, one of the `Snapshot` sheet and one of the `Model`
sheet (retained in the coordinating session's stage folder as `approved-snapshot.png` and
`approved-model.png`). The mock-ups are HTML drawings. Their figures are invented; what is
approved is structure, order, labels, styling and behaviour. Where this record and a mock-up
figure disagree, this record governs.

Revision 2 (2026-12-03) applies the coordinating session's rulings on the plan critique (H1 to H4,
M1 to M12 and the low findings) and records the owner's approval of CS-R6 and CS-R7 (decision
D44: "Approve CS-R6 and CS-R7 as drafted"). Rows and rules added after that approval are marked
"coordinator, revision 2"; they use only the four kinds of arithmetic CS-R6 allows.

The owner's own words are quoted in CS-8 and in the D44 line above only. Every other sentence is the recording session's
wording of a decision the coordinating session relayed.

The workbook stays the one generated workbook `AGENTS.md` permits, with its five sheets
(`Snapshot`, `Model`, `Inputs`, `Matrix`, `Sources`). `docs/TODO.md` item 14 says the workbook
exception "needs a durable product ruling before further workbook delivery work"; that line
predates the current `AGENTS.md` Excel bullet, which names the Credit Snapshot workbook as the one
permitted deliverable, and this record is the ruling for the redesign. The plan updates item 14's
status.

## Owner decisions (2026-12-03)

| # | Decision | Replaces |
| --- | --- | --- |
| CS-1 | **Layout A-prime for the Snapshot.** The firm template's skeleton at full width, one landscape page. Order: title band; Company profile beside Recommendation; KPI strip; Transaction summary and new issues (full width); Capital structure (full width); two halves (left: Business description, Investment thesis, Credit summary, Historical performance, Catalysts and near-term events, EBITDA adjustments; right: Scorecard strip, Financials, Balance sheet and credit metrics, a native Excel chart); Peers and relative value (full width). Reason: the earlier sheet was long and did not use the width. | R2's "layout and design are new" (ruling `2026-11-25-deliverables-and-recommendations.md` line 23; spec section 1); the 18 bands of `LAYOUTS[0]` (`credit_snapshot_workbook.py` lines 132 to 157) |
| CS-2 | **No yellow anywhere.** An analyst cell has no fill, a dotted blue bottom border and a grey italic placeholder. Forecast columns on the Model are tinted light blue `#F5F8FF`, not the template's yellow. | R4's "yellow FIGI input cells" (ruling line 25); spec section 2 legend ("analyst cell (yellow, blank)") and section 3 ("Pale yellow fill, the only yellow on the sheet"; "All yellow cells live here"); `ANALYST_FILL` and the `snap.ANALYST` look (`credit_snapshot_workbook.py` lines 79 and 250); both sheet notes that begin "Yellow cells are for the analyst" (lines 137 and 177) |
| CS-3 | **The firm's logo** (State Street Investment Management) is drawn in the title band of the Snapshot and the Model, left of the issuer name (decision D37). Issuer logos are still not drawn. | R10's "no third-party logo" (ruling line 33); spec section 2's "Dropped: the logo, 'State Street' labels" (line 76) |
| CS-4 | **"House EBITDA" is renamed "Adj. EBITDA"** everywhere. The measure is unchanged: Structuring EBITDA less unrealised add-backs. | The label in R9a and R10 (ruling lines 31 and 33); the row name in `credit_snapshot.py` lines 1966 and 1975 and `credit_snapshot_workbook.py` line 1986; the three answer keys |
| CS-5 | **"House multiple" is renamed "Multiple"** (decision D38). "Structuring multiple" is unchanged. | The label in R10 (ruling line 33) |
| CS-6 | **The Model follows the firm's Model template.** One header band of period groups (Quarterly, YTD and prior YTD, Historic, LTM, PF, Base, Downside), a frozen label column and two frozen header rows. Statement order: Income statement, Cash flow, Balance sheet, Credit metrics, Assumptions. EBIT and D&A are shown on the way to EBITDA. Subtotals bold, ratio rows italic, negatives in brackets, missing reads `–`. | Spec section 7's "Rows are data-driven, not a fixed template" and its block order (Operating KPIs first); the eight bands of `LAYOUTS[1]` (`credit_snapshot_workbook.py` lines 159 to 174) |
| CS-7 | **Unrealised add-backs** (decision D40, taken by the coordinating session; the owner did not object). Adjustments and Adj. EBITDA carry realised add-backs only. Unrealised add-backs and Structuring EBITDA appear below them as grey memo rows. | Spec section 3's "Stepped rows (reported, adjustments indented, house, structuring)" |
| CS-8 | **Credit metrics in every quarterly, YTD and prior-YTD column are on the trailing four quarters**, with an "LTM Adj. EBITDA" memo row as the base. Owner: "quarters have missing metrics figures despite there being enough quarters", "and YTD/PYTD". | The part-year rule of the app's history for this sheet only (`cpos_periods.PART_YEAR`: "a ratio to part-year earnings is not shown"); the Forecast page is unchanged |
| CS-9 | **FIGI slots** on every capital-structure, transaction and peer or relative-value row and on the issuer. Market fields (bid, ask, mid, 1M and YTD change, 3Y DM) are Bloomberg formulas keyed on the FIGI and are drawn in blue text `#1E40AF`. The formulas themselves are added on the work PC (`docs/TODO.md` item 14). A FIGI from the RV book fills its slot when present. | The 2026-11-26 line "Market fields ... are analyst cells" (ruling lines 217 to 218) as to their look; their content is unchanged until item 14 |
| CS-10 | **The Valuation KPI tile shows the score only** ("2"), no second line. | The Valuation tile's reading line (`credit_snapshot_formulas.py`, `_valuation_tile`) |
| CS-11 | **Template fields the mock-ups added must be present.** Company row; transaction FIGI and tranche size; a finance leases row in the capital structure; Financials rows gross profit with YoY and margin, Adj. EBITDA YoY, leases, other, FFO, net change in cash; a Balance sheet and credit metrics block; on the Model, cash-flow other, acquisitions, equity issued and dividends; balance-sheet revolver size and margin, an unsecured block, receivables, inventories and payables; KPIs SG&A and D&A to revenue, DSO, DSI, DPO and cash tax rate. | Spec section 7's "A line the issuer does not report is absent, not blank or zero", as ruled in CS-R1 |
| CS-12 | **xloop: no** for this work (decision D42). | n/a |

## Rulings by the document author (not the owner's)

Each is reversible in the build and is listed again under "For the owner" where it changes
financial meaning.

### CS-R1. Fixed template rows are always drawn; issuer-specific rows only when reported

The template's fixed rows are drawn for every issuer, in the template's order, and read `–` when
the run does not report them. Issuer-specific rows are drawn only when the run reports them:
segment revenue rows, add-back rows, debt facility rows and operating KPI rows.

Reason: the owner asked for the firm's fields (CS-11), and a portfolio manager reads the sheet by
position; a row that moves or disappears between issuers defeats that. This amends one sentence
of spec section 7 ("A line the issuer does not report is absent, not blank or zero") for fixed
rows only. `–` is text, never the number zero, so missing and zero stay distinct.

### CS-R2. How a missing figure is drawn

On the Snapshot and the Model, a missing figure in a numeric grid is the en dash `–` in the gap
ink, right-aligned, with no dashed box. Its reason ("not in handoff", "no row of this name", "a
quarter of the four is missing") is on `Sources` in the cell's `Reason` row, and in the cell
comment when the reason holds no module id, file name, hash or run code. A block that is wholly
absent keeps its one-sentence gap line in reader words. `Inputs` and `Matrix` are unchanged.

Reason: CS-6 ("missing reads `–`"), and the existing rule that a gap is explicit and never zero.

### CS-R3. Where a fixed row's figure comes from

A fixed row takes its figure from the first of these that applies, and from nothing else:

1. the row the handoff itself names for that quantity in Financial foundation's machine-readable
   forecast inputs (revenue, EBITDA, cash interest, cash taxes, working capital, capital
   expenditure, free cash flow, total debt, cash, undrawn revolver);
2. the method's fixed labels (`EBITDA (Reported)`, `EBITDA (Adjusted)`, `Net Cash from Operating
   Activities`, `Net Cash Change`, `Cash Interest Paid`, `Total Debt`, `Cash & Equivalents`, the
   six fixed calculation-register metrics, the net debt table);
3. a statement row whose label equals one of the row's ruled labels in the table below, ignoring
   case and spacing (the 2026-11-26 rule for free-label rows);
4. the app's own model (history and forecast values in the calculation JSON), by its key.

No synonym list beyond the table, no fuzzy match, no row picked by position. A second row
matching the same label is the gap `stated twice`, as today. A ruled label is matched only in the
statement its row belongs to: income-statement rows in the income statement, cash-flow rows in the
cash flow statement, balance-sheet rows in the balance sheet. (The retained TransDigm handoff has
a cash-flow movement row named `Inventories`; it must not fill the balance-sheet row.)

**Signs (coordinator, revision 2).** A cell keeps the sign the handoff wrote. Nothing is flipped
to fit the template; brackets are a number format and appear only where the written figure is
negative. Handoffs differ on whether an outflow is written negative, so every ratio that reads an
outflow takes that operand by magnitude (CS-R7).

| Fixed row | Ruled labels (step 3) |
| --- | --- |
| Cost of sales | `COGS`, `Cost of sales`, `Cost of goods sold` |
| Gross profit | `Gross profit` |
| Operating expenses | `Operating expenses`, `OPEX` |
| EBIT | `EBIT` |
| D&A | `D&A`, `Depreciation and amortisation`, `Depreciation and amortization` |
| Leases | `Leases`, `Lease payments` |
| Cash taxes | `Cash taxes paid`, `Cash Taxes Paid` (after step 1) |
| FFO | `FFO` |
| Acquisitions | `Acquisitions` |
| Debt issued (repaid) | `Debt issuance and repayment`, `Net debt issued (repaid)` |
| Equity issued (repurchased) | `Equity issuance and buyback`, `Net equity issued (repurchased)` |
| Dividends | `Dividends` |
| Secured debt | `Senior Secured Debt`, `Senior debt`, `Secured debt` |
| Unsecured debt | `Senior Unsecured Debt`, `Unsecured debt` |
| Finance leases | `Finance leases`, `Finance lease liabilities` |
| Net receivables | `Trade Receivables`, `Net receivables` |
| Inventories | `Inventories` |
| Payables | `Trade Payables`, `Payables` |
| SG&A (operand only) | `SGA`, `SG&A` |

"Other" rows (income statement, cash flow) have no ruled label and no residual is computed: they
read `–` unless the handoff has a row named exactly `Other`. Delivery never plugs a balancing
line.

Reason: the handoff's statement rows carry the issuer's own captions (the retained TransDigm
handoff writes `NET SALES`, `COST OF SALES`, `Trade accounts receivable—Net`). Mapping a caption
to a template line is a judgement about the issuer's accounts; delivery adds no analysis. The
labels above are the method's own line names (`REF_CP-1_STEPS.md`, steps 4 to 6) and the labels
the existing writer already matches.

The consequence is stated under "Data gaps": for most real handoffs, the rows of step 3 will read
`–` until Financial foundation names its row for each template line. That instruction change is
a separate piece of work for the owner to schedule (question Q2, with a count on the retained
handoff).

### CS-R4. Statement rows the template does not hold are kept

Every row of Financial foundation's income statement, cash flow statement and balance sheet that
no fixed row took is still drawn, once, as written, in an "As reported" block below Assumptions
on the Model, on the same period columns and outside the print area. This is today's `Source
financials` block, moved and renamed.

Reason: without it the redesign would stop showing figures the workbook shows today; values are
preserved across the delivery boundary (`AGENTS.md`). The mock-up does not draw this block, so
the owner may remove it (question Q5).

### CS-R5. Trailing-four-quarter metrics are written values, computed in the app

The trailing-four-quarter figures of CS-8 are values the app computes with exact decimal
arithmetic and writes into the cells, kind `computed`, each listed on `Sources` with the cells it
used. They are not Excel formulas.

Reasons. An Excel `SUM` over four cells silently skips a cell that reads `–` and returns a
three-quarter total as if it were twelve months; the app can refuse instead. Forecast and
historic cells are values by the owner's ruling of 2026-11-25 ("Values"), so the sheet stays one
kind. A formula cell holds no cached value, so the fidelity check and any program that does not
calculate would see it empty. The native chart must know at write time which periods hold
numbers.

The arithmetic (one new pure module, no workbook code in it):

- **Window.** For a quarter column ending on date E, the four quarter columns whose end dates are
  E and the three quarter ends before it, each a quarter of the Model's own quarterly group,
  consecutive by the period dates Financial foundation prints (or by fiscal year and quarter
  number when it dates none). For a YTD column, the window ending at the YTD's end date; for a
  prior-YTD column, the window ending at the prior YTD's end date.
- **Refusal.** If any of the four quarters is absent, is a gap, is in another unit, or the four
  are not consecutive, the result is `–` with the reason. Nothing is annualised, interpolated or
  scaled. A sum that cannot be added exactly is `–`.
- **Flows.** LTM Adj. EBITDA, and the trailing sums of cash interest, free cash flow, revenue,
  cost of sales and each other flow a ratio needs, are the exact sum of the four quarters.
- **Balances.** Debt, net debt, cash, receivables, inventories and payables are the column's own
  period-end figure, never summed.
- **Ratios.** Per the definitions table in CS-R7, rounded for display only; the written value
  is the division at 38 digits, rounded half-even to six decimals (the forward model's ratio
  context and the six decimals the recommendation levels already use).
- **Historic, LTM, PF and forecast columns are not recomputed.** They keep the figure the module
  or the app's model wrote. Where a fiscal-year or LTM column has no written ratio and the
  operands are on the sheet, CS-R7's single-column ratio applies.

### CS-R6. Which ruling covers the arithmetic: a fourth exception to "delivery adds no analysis"

Approved by the owner, 2026-12-03 (D44). In force.

None of the three existing exceptions in `AGENTS.md` covers CS-8 or the template's ratio rows:
the first is the proposed recommendation, the second is the Coverage page's five kinds of
arithmetic, the third is display notation and fixed layouts. This record is the ruling. The
exception, as approved:

> A fourth exception (`docs/rulings/2026-12-03-credit-snapshot-redesign.md`): the Credit Snapshot
> workbook's Model sheet may draw four kinds of ruled arithmetic on figures written on that sheet
> (the sum of four consecutive quarters, a ratio of two figures of one column, a change on the
> same period a year earlier, and a sum of the rows above a subtotal), each labelled computed and
> listed on Sources with the figures it used; a written figure is never replaced by a computed one.

The exception is confined to the Model sheet; every other sheet shows those cells by reference
(CS-R9). No figure is computed on the Snapshot.

`AGENTS.md` is 199 lines and `tests/test_repo_rules.py::test_instruction_files_thin` caps it at
200. The sentence is therefore folded into the delivery bullet in this shorter form, the bullet
re-wrapped so the file stays at 200 lines or fewer, with this record holding the full text:

> A fourth exception (`docs/rulings/2026-12-03-credit-snapshot-redesign.md`): the Credit
> Snapshot's Model sheet may draw four kinds of ruled arithmetic on its own figures (sum of four
> consecutive quarters, ratio within a column, change on a year earlier, subtotal), each labelled
> computed and listed on Sources; a written figure is never replaced.

It is added in the same pull request as the Model code (PR C), so the rule and the code land
together.

### CS-R7. Definitions of the computed rows

The table as first drafted was approved by the owner, 2026-12-03 (D44). The rows marked
"coordinator, revision 2" were added afterwards on the plan critique.

A computed cell is written only where the module wrote no figure for that row and column. Every
operand is a cell on the Model in the same unit; one missing operand makes the result `–`.

| Row | Definition | Columns |
| --- | --- | --- |
| YoY (revenue, segment, gross profit, Adj. EBITDA) | figure ÷ the figure of the same period one year earlier − 1; `–` when that column is not on the sheet or its figure is zero or negative | every column with a year-earlier column |
| Margin (gross profit, Adj. EBITDA) | figure ÷ revenue of the same column | every column |
| Adjustments | sum of the realised add-back rows above it | columns where every add-back is classified |
| Adj. EBITDA | as today's rule for the bridge period (Structuring EBITDA less unrealised add-backs, unclassified never assumed realised); `EBITDA (Reported)` in every column when the issuer states no adjusted EBITDA; otherwise `–` (CS-R8) | per CS-R8 |
| LTM Adj. EBITDA (memo) | CS-R5 window sum in quarterly, YTD and prior-YTD columns; the column's own Adj. EBITDA in fiscal-year, LTM, PF and forecast columns | every column |
| Senior secured leverage | Secured debt ÷ LTM Adj. EBITDA | every column |
| Total leverage | Total debt ÷ LTM Adj. EBITDA | every column |
| Net leverage | (Total debt − cash) ÷ LTM Adj. EBITDA; the written net debt where the module wrote it | every column |
| Interest cover | LTM Adj. EBITDA ÷ the magnitude of cash interest over the same window (the sum of four quarters; the column's own in annual columns) | every column |
| FCF to debt | free cash flow over the same window, with its written sign, ÷ total debt | every column |
| SG&A to revenue | SG&A ÷ revenue, same column | every column |
| D&A to revenue | D&A ÷ revenue, same column | every column |
| Capex to revenue | the magnitude of capital expenditure ÷ revenue, same column | every column |
| DSO, days | net receivables ÷ revenue over the window × 365 | every column |
| DSI, days | inventories ÷ the magnitude of cost of sales over the window × 365 | every column |
| DPO, days | payables ÷ the magnitude of cost of sales over the window × 365 | every column |
| LTM Structuring EBITDA (grey memo; coordinator, revision 2) | as LTM Adj. EBITDA, on the Structuring EBITDA row (`EBITDA (Adjusted)` as written; `EBITDA (Reported)` when the issuer states none) | every column |
| Total leverage, Net leverage, Interest cover on Structuring EBITDA (grey memo; coordinator, revision 2) | the three definitions above with LTM Structuring EBITDA as the base | every column |
| Total-debt Structuring multiple, Total-debt Multiple (grey memo; coordinator, revision 2) | Total debt ÷ Structuring EBITDA and ÷ Adj. EBITDA, LTM column only | LTM |
| Undrawn revolver, Liquidity (grey memo; coordinator, revision 2) | not computed: the app model's own figures where it holds them, `–` elsewhere | columns the model fills |
| Cash tax rate | **no definition is ruled.** Reads `–` unless the handoff writes a row named `Cash tax rate` | n/a |

"By magnitude" means the absolute value of the written figure: the same ratio results whether
the handoff writes an outflow as `-64.0` or `64.0`. A zero or negative denominator (after
magnitude, a zero one) gives `–` with the reason, as the forward model already rules.
Days use the period-end balance, not an average. The cash tax rate is left out because its
denominator (pre-tax profit, or EBITDA less interest) is a choice of method.

Three rules that keep the bases apart:

- The credit-metric rows are on Adj. EBITDA only. A ratio the module wrote on another EBITDA
  (Financial foundation's fixed metrics on reported EBITDA and on the issuer's adjusted EBITDA;
  the app model's forecast ratios on the EBITDA the forecast inputs name) is never placed on
  these rows unless that EBITDA is the Adj. EBITDA of that column under CS-R8.
- Those module-written ratios are not lost: they stay in the "As reported" block (CS-R4) under
  the module's own metric names.
- The row label names its base once, in the block's sub-line ("on Adj. EBITDA; quarterly, YTD
  and prior YTD on trailing four quarters").

### CS-R8. Adj. EBITDA by period

Adj. EBITDA for a column is known in three cases only:

1. the issuer states no adjusted EBITDA (no `EBITDA (Adjusted)` row): there are no add-backs, so
   Adj. EBITDA equals `EBITDA (Reported)` in every column that has it;
2. the column is the EBITDA bridge's period and every add-back is classified by Earnings quality
   (today's rule, unchanged);
3. the handoff carries a bridge row per period with add-back ids (the perioded bridge register
   the writer already reads) and every add-back of that column is classified.

In every other column the Adj. EBITDA row, the LTM Adj. EBITDA memo and the credit-metric rows
read `–`, with the reason `needs the add-back split for this period`. The Structuring EBITDA memo
row still shows `EBITDA (Adjusted)` as written.

Reason: R9a defines the measure; an unclassified add-back is never assumed realised (owner,
2026-11-25, "fine"). Substituting the issuer's adjusted EBITDA under the label "Adj. EBITDA" would
be a wrong figure.

Left there, an issuer that states adjusted EBITDA and whose handoff holds one bridge period would
show `–` in every quarterly credit metric, which is the owner's own complaint in CS-8. So
(coordinator, revision 2; option (b) of Q3) the Credit metrics section also carries grey memo rows
on Structuring EBITDA, which every period has: LTM Structuring EBITDA, Total leverage, Net
leverage and Interest cover, each labelled "on Structuring EBITDA" (CS-R7). The Adj. EBITDA rows
keep this ruling's `–`; the two bases are never mixed on one row.

### CS-R9. The Snapshot's Financials, Balance sheet and credit metrics, and KPI tiles reference the Model

Every figure in the Snapshot's Financials block and its Balance sheet and credit metrics block is
a formula `=Model!$<column>$<row>` mirroring one Model cell, with that cell's number format. The
leverage and cover KPI tiles mirror the Model's LTM column in the same way. The workbook has one
set of numbers (spec section 7, as built for Financials today and extended to the new block).

- The Snapshot's period columns are a selection of the Model's: the latest three fiscal years,
  prior YTD, YTD, LTM and PF. A column the Model lacks is not drawn; the LTM column carries the
  accent tint.
- The Liquidity tile mirrors the Model's Liquidity memo row (the app model's accessible
  liquidity, CS-R7) for the latest period; when that cell is `–` it mirrors the Cash row and its
  second line says "cash only".
- The capital structure's Structuring multiple and Multiple on the Total debt row mirror the
  Model's two memo rows (CS-R7). Nothing is computed on the Snapshot.
- The native chart reads Model cells directly, not the Snapshot's mirror formulas (CS-R12).

### CS-R10. What each new Snapshot field holds

| Field | Holds |
| --- | --- |
| Company | the issuer name, as in the title |
| Shareholders | each row of the ownership register as written, `Owner / class` then `Economic interest`, one line per row in one wrapped cell; nothing summarised |
| Ratings M / S / F | the issuer ratings entered at run start, by agency; an agency not entered is an analyst cell |
| Issuer FIGI | analyst cell |
| Recommendation tiles | unchanged formulas and dropdowns; the analyst name and date are analyst cells |
| Transaction rows | one per deal term entered at run start. Instrument, use of proceeds, maturity as entered; tranche size as entered with its currency code (`USD 814`), under the header "Tranche size, m" (no conversion to dollars); Guidance and OID show the entered talk range when entered, else analyst cells; Borrower, FIGI, Debt type, Expected ratings, Covenant score and Commit date are analyst cells |
| FIGI slots | a row the RV book matches (the existing exact join) shows the book's FIGI as a copied value; every other slot is an analyst cell with the placeholder |
| Capital structure rows | one per debt instrument in the handoff's order, then the fixed rows Finance leases, Total debt, Cash, Equity (implied), Enterprise value. Facility ratings, bid and ask are market cells (CS-R11). Outstanding is the principal as written |
| Structuring multiple, Multiple | on Total debt: mirrors of the Model's two memo rows (CS-R7, CS-R9). On Enterprise value: Excel formulas on the analyst's equity value or EV multiple, as today. **On each facility row: `–`** (cumulative leverage through a tranche needs a seniority order the handoff does not give as a number; question Q4) |
| Catalysts and near-term events | the events timeline rows (date or window, event, credit relevance) and then the monitoring trigger rows (trigger, threshold or signal), each as written. An event is not paired with a trigger: the two tables share no key |
| EBITDA adjustments | Reported EBITDA; each add-back, an unrealised one tagged; Structuring EBITDA; less unrealised add-backs; Adj. EBITDA. The mock-up's "pro forma" suffix is not drawn: the bridge is for the period Financial foundation states |
| Scorecard strip | 17 cells with a fixed short label under each; the basis stays in the cell comment |
| Peers and relative value | one table: the reference index row, the issuer's instruments, then each named peer. Name, FIGI, ratings, margin from the RV book where it has the row; mid, 1M change, YTD change and 3Y DM are market cells; Net leverage, EBITDA margin and "Position vs issuer" are `–` unless a peer module writes them under those names (gap G9) |

### CS-R11. Three kinds of cell an analyst or a terminal fills

| Kind | Look | Content |
| --- | --- | --- |
| Analyst cell | no fill; bottom border dotted, accent blue `#1D4ED8`; placeholder word in grey italic `#8E8E96` | blank on `Sources` (kind `analyst`). A placeholder word (`FIGI`, `bps`, `px`, `score`, `date`, `name`, `S&P`, `Fitch`) is written only in an analyst cell that no formula in the workbook reads; an analyst cell a formula reads (equity value, EV multiple, the `Inputs` levels and prices, the confirm cells) stays empty |
| Market cell | no fill; same dotted border; text `#1E40AF` | empty until the Bloomberg formulas of `docs/TODO.md` item 14 are added on the work PC. No formula, no cached or static market value is written here. Kind `analyst`, look `market` |
| Proposed value | the "proposed" tag, as today | unchanged |

A placeholder must not be read as data: the plan pins with a test that no formula references a
cell holding a placeholder word. The Bloomberg formulas of item 14 will key on FIGI cells, so
they must treat the word `FIGI` as blank; that is recorded in item 14. The yellow tests are
replaced by: no cell and no conditional format on any sheet is yellow; every analyst cell has the
dotted bottom border and no fill.

The RV book's own static columns (ratings, bid, ask, moves, 3Y DM) are still not copied into
market cells: they are a dated replay, and the 2026-11-26 ruling stands.

### CS-R12. The chart

One native Excel line chart on the Snapshot: net leverage and interest cover by period, oldest
first, then LTM, then PF. Its series reference Model cells. Only columns where both figures are
numbers are plotted; a `–` is text, and Excel plots text as zero, so a series never includes a
gap cell. Blank cells display as gaps. Series colours are DESIGN.md's series 1 (`#1D4ED8`) and
series 3; no yellow. When fewer than two columns qualify, no chart is drawn and the block shows
one gap line.

### CS-R13. The logo, without a new dependency

Pillow is not installed and openpyxl 3.1.5 needs it to read an image. No dependency is added.
The writer embeds the PNG's bytes directly through a small subclass of openpyxl's `Image` that
takes the bytes and the pixel size read from the PNG header with the standard library; a probe
confirmed the saved file carries the image part beside a chart. The asset is
`src/deploy_vii/assets/brand/ssim-logo-blue.png` (463 by 69 pixels, transparent, ink `#001AFF`),
recorded in that folder's `provenance.json` as an owner-supplied brand asset under D37. It is
drawn at 139 by 21 points on both sheets. The logo's blue is the firm's and is not a design
token; nothing else uses it.

### CS-R14. Print and panes

| Sheet | Setting |
| --- | --- |
| Snapshot | A3 landscape; margins 0.25 in; centred horizontally; fit to one page wide and one page tall. The writer estimates the print scale from its own column widths and row heights; if fitting one page tall would take the scale below 60%, it fits one page wide only and lets the height run (page breaks only between full-width blocks), and logs that. Print area: the layout's grid. Title band frozen (`A3`) and repeated as print titles. Gridlines off. |
| Model | A3 landscape; fit to one page wide, height free; print area from the title band to the last Assumptions row (the "As reported" block is outside it); print titles: the title band and two header rows, and the label column. Panes frozen below the two header rows and right of the label column; the title band above them is at most two short rows. Gridlines off. |

Reason: CS-1 asks for one landscape page; the content is taller than it is wide, so on A4 or
Letter a one-page fit would print at about half size. A3 keeps the estimated scale near 75% for a
typical issuer. The 60% floor stops an issuer with many facilities (the retained TransDigm
handoff has 18) from printing unreadably. The paper size is question Q6.

### CS-R15. Blocks of today's Snapshot that the approved layout does not hold

| Today's block | Where it goes |
| --- | --- |
| Equity value and EV multiple (analyst inputs the enterprise-value formulas read) | `Inputs`, as analyst cells; the formulas follow them |
| Capital structure totals: debt, cash, net debt, leverage and cover by period | the Model's Balance sheet and Credit metrics, shown on the Snapshot by reference (CS-R9); pro forma interest and cover go to the PF column (G2) |
| EBITDA measures | the Model's `EBITDA`, Structuring EBITDA and Adj. EBITDA rows |
| Corporate ratings (rating, outlook, as-of per agency) | Ratings M / S / F: rating and outlook as entered in one cell (`B2 stable`); the as-of date stays on `Sources` |
| Monitoring triggers | inside Catalysts and near-term events (CS-R10) |
| Relative value: loans, Relative value: bonds, Peers | the one Peers and relative value table; a loan section and a bond section appear only when the issuer has that type (R9b stands) |
| Assessments: Credit direction | the Credit score tile's second line ("17 factors · stable") |
| Assessments: Management, Sector outlook, Sponsor quality | `Inputs`, as a copied block, until the owner answers Q8 |
| Operating model | `Inputs`, as a copied block, until the owner answers Q8 |

Reason: the approved mock-up is the content the owner chose for the Snapshot, and delivery
selects and orders. The last two blocks have no place in it; they are kept on `Inputs` so the
workbook loses nothing it shows today (coordinator, revision 2). Whether they leave the workbook
is the owner's (question Q8).

## Styling (from the approved mock-ups and `DESIGN.md`)

Light palette only. Font Arial 9 (title 14, section heads 9 bold); the mock-ups are drawn in a
plain sans and Arial is present wherever Excel is.

| Element | Value |
| --- | --- |
| Accent: title rule, section-head underline, links, group heads | `#1D4ED8` |
| Section head | bold ink on white with a 1-pixel ink bottom rule; no filled band |
| Table header | grey `#6B6B74` text, hairline below |
| Hairline | `#E4E4E7` |
| Selected column (LTM on the Snapshot), recommendation tiles | `#EFF6FF` |
| Forecast columns (Base, Downside) | `#F5F8FF` |
| PF column | `#F4F4F5` |
| Market text | `#1E40AF` |
| Memo rows (unrealised add-backs, Structuring EBITDA, LTM Adj. EBITDA, revolver size and margin) | grey `#6B6B74` |
| Gap `–` | `#52525B` |
| Scorecard heat | unchanged: `#BFDBFE`, `#F4F4F5`, `#FDBA74` |
| 1M and YTD change | green and red text for positive and negative; no fill |
| Negative figures | brackets, by number format; the stored number stays negative |

## Data gaps: what the handoffs do not carry

Each is drawn as `–` with its reason on `Sources`, never derived beyond CS-R5 and CS-R7 and never
invented. Mock-up figures in these places are illustrative.

| # | Field | What exists | Gap |
| --- | --- | --- | --- |
| G1 | Quarterly, YTD and prior-YTD columns | Financial foundation prints a column per period it found (`Q3 2025`, `H1 2025`, `9M 2025`, `FY2024`); the app's history publishes up to 12 quarters, YTD, prior YTD, up to 8 fiscal years, LTM and prior LTM for 16 quantities | Present only when the sources hold interim periods. Neither existing fixture has an interim column (Northbridge: FY2025, FY2024; TransDigm: FY2024, FY2023), so no existing answer key exercises CS-8; the plan adds one |
| G2 | PF column | the `Pro forma interest and cover` table (its `Reported EBITDA` row) and `Post-balance-sheet adjustments` (pro forma net debt and net leverage per event, each standalone) | The app's history puts nothing in PF by rule (`cpos_periods.NO_PF`). The PF column holds pro forma interest and cover only; every other PF cell reads `–`. Post-balance-sheet events are not summed into a pro forma balance sheet |
| G3 | Base and Downside columns | the app's model: revenue, EBITDA, interest, capex, cash taxes and working capital combined, CFO, FCF, closing debt and cash, undrawn, liquidity, net debt, three ratios, FCF to debt; drivers: revenue growth, EBITDA margin, capex and tax-and-working-capital shares, interest rate, distributions, debt repayment, facility reference rates | No forecast of segments, cost of sales, gross profit, operating expenses, EBIT, D&A, add-backs, leases, FFO, acquisitions, equity, per-facility balances, receivables, inventories, payables, cost ratios or days. Cash taxes and working capital are one combined figure and are drawn on one row labelled as combined, not split. The model's EBITDA is the row the forecast inputs name, which is Adj. EBITDA only under CS-R8 |
| G4 | Template lines with no named source | fixed rows and ten named operands | Cost of sales, gross profit, operating expenses, EBIT, D&A, leases, other, FFO, acquisitions, debt issued, equity issued, dividends, secured and unsecured debt, finance leases, receivables, inventories, payables: filled only on an exact ruled label (CS-R3) |
| G5 | Segment revenue | the Segment schedule, one row per business unit and period, when the issuer discloses segments | Only the periods written; no forecast by segment |
| G6 | D&A | a statement row under the issuer's caption when stated | Read only under a ruled label; so are SG&A to revenue and D&A to revenue |
| G7 | Per-facility balances by period | the debt instrument table, at the latest balance-sheet date only | One column per facility holds a figure; earlier and forecast columns read `–` |
| G8 | Revolver size and margin | the instrument table's `Commitment` and `Coupon or Margin` | Read only when exactly one instrument's `Type` is `Revolver`, `Revolving credit facility` or `RCF`; margin as written text |
| G9 | Peer net leverage, EBITDA margin, position vs issuer | peer names (peer benchmark, deep research); the fixture's peer handoff holds the selection table only | No figure or position text per peer is read today; `–` |
| G10 | Transaction borrower, FIGI, debt type, expected ratings | deal terms entered at run start: instrument, currency, size, maturity, use of proceeds, talk spread, talk OID | Analyst cells |
| G11 | Adj. EBITDA outside the bridge period | one bridge period, classified by Earnings quality | CS-R8: the Adj. EBITDA metrics of an issuer with stated add-backs read `–` in quarterly columns; the Structuring EBITDA memo metrics fill them |
| G12 | Cumulative multiples per facility | `Ranking` as free text; a partial debt-stack chart table on reported EBITDA | `–` (question Q4) |
| G13 | Cash tax rate | none | no definition ruled (CS-R7) |
| G14 | Bid, ask, mid, 1M and YTD change, 3Y DM, facility ratings | static columns in the RV book, not read | market cells, empty until `docs/TODO.md` item 14 |

## Amends

- `2026-11-25-deliverables-and-recommendations.md`: R2 (the layout now follows the firm's
  template), R4 (no yellow; analyst and market cells per CS-R11), R9a (label "Adj. EBITDA"), R10
  (the firm's logo is drawn; labels "Adj. EBITDA" and "Multiple"); the 2026-11-26 lines on market
  fields (their look) and on the page ("one landscape page wide; its height follows the content"
  becomes CS-R14).
- `docs/superpowers/specs/2026-11-25-deliverables-credit-snapshot.md`: section 1 (R2, R4, R9a,
  R10), section 2 (the legend's analyst cell; "Dropped: the logo"), section 3 (the Snapshot row
  of the sheet table, the analyst-cell and EBITDA-bridge rows of the presentation table, the
  Inputs row's "yellow"), section 7 (columns stay; rows become the fixed template of CS-6 with
  CS-R1, CS-R3, CS-R4; "absent, not blank or zero" holds for issuer-specific rows only). The plan
  amends the spec in place and points to this record.
- `AGENTS.md`, the delivery bullet: the fourth exception of CS-R6 (approved, D44), in its short
  form, in PR C.
- `docs/TODO.md` item 14: status brought into step with `AGENTS.md` and this record; the formulas
  stay work-PC work.
- `Inputs` gains three blocks (CS-R15): the equity value and EV multiple inputs, the three
  assessments and the operating model. Its other blocks are unchanged.
- Not amended: the recommendation methodology, the 5×5 table, the valuation bands, `Matrix` and
  `Sources` contents, the reader rule (no module ids, file names, hashes or run
  codes off `Sources`), "nothing may require LibreOffice", and the Forecast page of the issuer
  library, which keeps its part-year rule.

## For the owner

Decided:

- **Q1.** Approved 2026-12-03 (D44): CS-R6 and CS-R7 as drafted.
- **Q7.** CS-7 (D40) stands as logged; the owner may revert it.

Open, none blocking. Each has a default the plan builds; the default is reversible.

- **Q2.** Most template rows will read `–` for real issuers because statement rows carry the
  issuer's captions (CS-R3, G4). Counted on the retained TransDigm handoff (109 statement rows):
  of the 20 template rows that depend on a ruled label, 4 find one in their own statement (Cost
  of sales, Gross profit, Cash taxes, Finance leases) and 16 read `–` (Operating expenses, EBIT,
  D&A, Leases, Other, FFO, Acquisitions, Debt issued, Equity issued, Dividends, Secured debt,
  Unsecured debt, Net receivables, Inventories, Payables, and SG&A as an operand). The handoff
  does state most of them under its own captions (`SELLING AND ADMINISTRATIVE EXPENSES`,
  `Trade accounts receivable—Net`, `Accounts payable`, `Depreciation and amortization expense`).
  Schedule a Financial foundation instruction change so the module names its row for each
  template line, as it already does for the ten forecast operands? It needs a proof run, which is
  a separate paid action. Recommended: yes, as the next piece of work.
- **Q3.** Quarterly credit metrics on Adj. EBITDA read `–` for an issuer that states adjusted
  EBITDA unless each quarter's add-backs are classified (CS-R8, G11). Built: (b), grey memo
  metrics on Structuring EBITDA in every column. Still open: (c), a bridge per period from
  Financial foundation and Earnings quality, with Q2.
- **Q4.** Structuring multiple and Multiple on each facility row need a seniority order. Built:
  `–` on facility rows, figures on Total debt and Enterprise value. Alternative: a numeric rank
  per instrument from Financial foundation, with Q2.
- **Q5.** The "As reported" block below the Model's template (CS-R4), which the mock-up does not
  show. Built: kept, outside the print area.
- **Q6.** Paper size for the one-page print. Built: A3. Alternative: US Tabloid.
- **Q8.** Operating model and three assessments have no place on the approved Snapshot (CS-R15).
  Built: kept on `Inputs`. Alternative: removed from the workbook.

Not verified: that Excel on Windows and on Mac renders the dotted bottom border, the data bars,
the chart with a series that skips gap columns, the embedded logo and the one-page fit as
described (no Excel, Numbers or LibreOffice is installed on the machine this was written on;
only openpyxl's own round trip of an image beside a chart was probed); the estimated 75% print
scale (arithmetic on the mock-up's proportions, not a print preview); peer benchmark,
deep-research and relative-value handoffs beyond the fixture's peer selection table (G9 rests on
the fixture and the writer's current readers, not on a reading of every peer register); whether
the owner's printers take A3; the wording of CS-1 to CS-12, which is the coordinating session's
relay of the owner's decisions except the two quotations in CS-8; the Q2 count beyond one
handoff (it is a label match on the one retained TransDigm file, folded for case and spacing, not
a run of the writer); that the short `AGENTS.md` sentence fits the 200-line cap once the bullet is
re-wrapped (not tried).
