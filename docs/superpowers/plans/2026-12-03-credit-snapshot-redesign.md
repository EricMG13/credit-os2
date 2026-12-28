# Credit Snapshot workbook redesign: build plan

Revision 2 · 2026-12-03 · for
[`../../rulings/2026-12-03-credit-snapshot-redesign.md`](../../rulings/2026-12-03-credit-snapshot-redesign.md)
revision 2 (decisions CS-1 to CS-12, rulings CS-R1 to CS-R15, gaps G1 to G14) · base
`origin/main` `930f567249b07567f03f48ef0c69762736ffe98c`.

Revision 2 applies the coordinator's rulings on the plan critique (H1 to H4, M1 to M12, the low
findings) and the owner's approval of CS-R6 and CS-R7 (D44). Nothing here is built. The plan
writes no module instruction and runs no provider.

## 1. How the work is run

- **Coordinator:** the session that opened this plan. It writes each task's brief into
  `.superpowers/sdd/credit-snapshot-redesign/`, dispatches `mx-*` agents, reviews each diff,
  writes the shared records at merge, and writes no code. `/advisor` ran once on revision 1; it
  runs again only if the plan changes beyond these rulings. xloop is off (CS-12).
- **Ceiling.** Subscription routes only. No metered API route and no paid issuer run is part of
  this plan.
- **One session, four stacked PRs.** Every code task touches `credit_snapshot_workbook.py` or a
  file another task reads, so no task is its own sub-session. Tasks run in the order given, one
  writer at a time.
- **Merge order.** PR A (records) merges on its own. **PR B, PR C and PR D merge together**, on
  the owner's instruction, after the owner's Excel check of the combined candidate on the work PC
  (section 8, tier 2). No intermediate state of the workbook reaches `main`.
- **Agents.** `mx-scaffold` where the task row says the brief carries the complete change;
  `mx-feature` otherwise. Task review by `mx-precise`. `mx-adversary` only on the tasks marked
  **money** (C1, C3, D2). A re-review of a small fix goes to `mx-feature`.
- **Fix limits.** Two Sonnet fix rounds per task (only a round fixing a High or Medium finding
  counts); a third goes to `mx-autonomous` for a root cause and smallest fix plan, then a fresh
  `mx-feature`; no fourth, the open findings go to the owner.
- **Every brief and reviewer prompt states:** no stub or fake value standing in for real
  behaviour; no catch-all hiding a failure unless documented and logged; the task's answer key,
  which the implementer does not edit, and its comparison, which the implementer does not weaken;
  the report ends with a `Not verified:` line. A fix for a defect starts with a test that fails
  for the reported cause.
- **Tests.** While working, each task runs the fast files and the `-k` selections its row names,
  each run under five minutes: `timeout 300 uv run pytest ...` (on this Mac there is no `timeout`
  binary: use the Bash tool's 300000 ms timeout). Four snapshot test files are marked `slow` at
  this base (`test_credit_snapshot.py`, `_formulas.py`, `_workbook.py`, `_fidelity.py`); a task
  never runs one whole. **Once per PR** the coordinator runs each of the four in full, one file
  per command in parallel, and records each exit code in the PR body.
- **Gate** for every code task: `uv run python tools/quality_gate.py` exits 0.
  `tests/test_repo_rules.py` runs in every PR.
- **References.** Briefs cite code by the string to find (a constant, a function name, a quoted
  phrase), never by line number; the writer is edited often.

## 2. Pre-flight

Done (facts, with how each was checked):

| Check | Result |
| --- | --- |
| Pillow | Not installed (`import PIL` fails in the project environment); not in `pyproject.toml`. No dependency is added (CS-R13) |
| Logo without Pillow | A subclass of `openpyxl.drawing.image.Image` that stores the PNG bytes and the size from the PNG header saved a workbook holding `xl/media/image1.png` byte-identical to the input, beside a `LineChart`. openpyxl 3.1.5's writer reads only `path`, `_data()`, `_id`, `anchor`, `width`, `height`, `format`. Without Pillow, openpyxl drops images when it loads a file, so tests read the saved package with `zipfile` |
| A renderer on this machine | No Excel, Numbers or LibreOffice in `/Applications`. Playwright 1.62.1 is a dev dependency of `web/` |
| One writer rule | `tests/test_repo_rules.py` fails on an openpyxl `Workbook`, a `.save` after `load_workbook`, an `xlsxwriter` import or a write-mode `ZipFile` outside the one writer. New modules are pure and construct no workbook; `load_workbook` without `.save` is allowed |
| `AGENTS.md` | 199 lines; `test_instruction_files_thin` caps it at 200 |
| `VERIFICATION.md` | 979 lines against a cap of 1,000 |
| Existing answer keys | keyed by `(sheet, block, row, column)` through `Sources`; they hold no Model cells; periods in both fixtures are fiscal years only (G1) |
| Size of gap G4 on a real handoff | On the retained TransDigm Financial foundation handoff, 4 of the 20 label-dependent template rows find a ruled label in their own statement; 16 read `–` (the ruling's Q2 lists them). A cash-flow row named `Inventories` exists there and must not fill the balance-sheet row |

Still to do by the coordinator, recorded in the task briefs:

1. **Owner questions.** Q2 goes to the owner with the count above; it blocks nothing. Q3 to Q6
   and Q8 are built at the defaults the ruling lists; section 9 says what a different answer
   changes.
2. **Prior art** (owner rule, 2026-11-25). Search this repository, the owner's other
   repositories (the predecessor's `cp_model_v3/workbook.py` is read-only and may hold a Model
   template renderer worth adapting) and public GitHub for (a) an openpyxl-to-HTML sheet preview
   and (b) a fixed-template statement writer. Queries carry no issuer or firm detail. Record
   queries, findings and the decision in the briefs of B4 and C4. Read a candidate's licence
   before copying.
3. **Library documentation** into the briefs of B3, C4, D4 and D5 (the implementers have no MCP
   tools): openpyxl 3.1.5 `chart` (`LineChart`, `Reference`, `Series`, a series reference over
   non-adjacent cells, `dispBlanksAs`), `worksheet.add_image` and anchors, `print_area`,
   `print_title_rows` and `print_title_cols`, `page_setup.paperSize`, `page_margins`,
   `print_options.horizontalCentered`, `row_breaks`, `Side(style="dotted")`. A call that compiles
   is not evidence it exists in 3.1.5.
4. **GitNexus**, if `gitnexus status` shows an index for this path: `impact` on `workbook_bytes`,
   `_Book`, `LAYOUTS`, `_LOOKS`, `gather`, `_bridge_totals`, `extend`; the blast radius goes into
   the briefs. `detect_changes` before each commit.

## 3. Components and their contracts

The boundary rule: reading and arithmetic are pure and know no cell address; the writer alone
knows where a cell lands and is the only module that touches openpyxl. No figure is computed on
the Snapshot: every figure there is a copied cell or a mirror of a Model cell.

| Component | File | Contract |
| --- | --- | --- |
| Gather | `src/deploy_workflow/credit_snapshot.py` (exists) | `gather(run) -> Snapshot`: blocks of `SnapshotCell(sheet, block, row, column, kind, text, provenance)`. Unchanged shape. Knows no layout, no style, no period arithmetic |
| Template | `src/deploy_workflow/credit_snapshot_template.py` (new) | Data only. The Model's sections and fixed rows in order, each with a key, a label, a style (`plain`, `subtotal`, `ratio`, `memo`, `indent`), the statement it belongs to, and its source rule from CS-R3 (operand name, fixed label, ruled labels, model key, or computed id from CS-R7). The Snapshot's Financials row list, its Balance sheet and credit metrics row list and its period selection (CS-R9), each row naming the Model row it mirrors. The scorecard short labels. The analyst placeholders. No functions beyond lookups, no I/O, no openpyxl |
| Trailing arithmetic (**money**) | `src/deploy_workflow/credit_snapshot_trailing.py` (new) | Pure, `Decimal` only, never `float`. `window(quarters, end) -> four quarters or a reason`; `trailing_sum(values) -> Decimal or a reason`; `ratio(numerator, denominator) -> Decimal or a reason`; `magnitude(value)`; `change(figure, year_earlier) -> Decimal or a reason`; `days(balance, flow) -> Decimal or a reason`. A reason is a reader-words string from a closed tuple. Never raises on data, never returns a partial sum, never annualises (CS-R5). Reuses `cp2g`'s exact and ratio contexts |
| Model projection (**money**) | `src/deploy_workflow/credit_snapshot_model.py` (new) | Pure. `project(found_model_blocks, axis, named_operands, classifications) -> blocks`: turns today's Model blocks (the cells the writer's existing readers already produce) into the template's blocks. For each fixed row and column: the first source of CS-R3, matched only in the row's own statement; else a computed cell per CS-R7 through the trailing module; else a gap with its reason. Signs are kept as written; ratios take outflow operands by magnitude. Emits issuer-specific rows only when cells exist, and the "As reported" block of every statement row no fixed row took (CS-R4). A written figure is never replaced by a computed one: a gap the app's history wrote for a part-year ratio is a gap, not a written figure, and the trailing figure is computed over it (CS-8). Every computed cell records the cells it used. Constructs no workbook |
| Formulas | `src/deploy_workflow/credit_snapshot_formulas.py` (exists) | Still names cells by `(sheet, block, row, column)` and leaves addresses to the writer. Gains the mirror formulas of CS-R9 and the tiles of CS-10. Adds no arithmetic on figures: the Enterprise-value formulas on analyst inputs are today's, moved |
| Writer | `src/deploy_workflow/credit_snapshot_workbook.py` (exists) | Layout, looks, logo, chart, print. Calls its existing Model readers, then `project`, then lays out. No source selection and no arithmetic on figures |
| Preview (dev tool) | `tools/credit_snapshot_preview.py` (new) | Reads a saved workbook with `load_workbook` and the package with `zipfile`; writes one HTML file per reader sheet. Not imported by `src/`; imports nothing from `credit_snapshot*` |

`credit_snapshot_model.py` receives the writer's blocks as an argument so it does not import the
writer (no cycle). The writer's Model readers are not moved or rewritten by this plan.

## 4. Answer keys

Each PR starts with a key task (suffix 0). The key author is a different dispatch from every
implementer of that PR and never runs the production code to obtain an expected value. Expected
values are written by hand from the handoff text, the ruling's tables and the approved mock-ups,
with the workings added to `tests/fixtures/credit_snapshot/expected_workings.md`; arithmetic is
shown in fractions. The key tests are committed failing (or erroring on a missing module) before
the implementers start. **Every edit to a test file or a fixture belongs to a key task**,
renames included; an implementer's task lists `src/` and `tools/` files only. An implementer who
believes a key is wrong reports BLOCKED with the reason; the coordinator rules.

Existing tests that pin a superseded rule (yellow fill, the frozen blue banner, the old band
order, "House EBITDA") are replaced in the key task of the PR that supersedes the rule, each
replacement citing the CS number. No test is deleted without a replacement that pins the new
rule.

## 5. PR A: records (docs only; one batched `mx-feature` review)

PR A carries the ruling and this plan themselves, plus:

| Task | Agent | Files | Change | Check |
| --- | --- | --- | --- | --- |
| A1 | `mx-scaffold` | `docs/superpowers/specs/2026-11-25-deliverables-credit-snapshot.md` | Amend in place. **The brief carries the exact replacement text for every passage** (written by the coordinator from the ruling), each ending "(amended 2026-12-03, CS-n)": section 1 rows R2, R4, R9a, R10; section 2 legend and the "Dropped" sentence; section 3's Snapshot row, analyst-cell row, EBITDA-bridge row and Inputs row; section 7's rows paragraph and the "absent, not blank or zero" sentence; a pointer to the ruling at the top | links resolve; `uv run pytest tests/test_repo_rules.py -q` |
| A2 | `mx-scaffold` | `docs/rulings/2026-11-25-deliverables-and-recommendations.md` | One line under "Amends" naming the rules the new record amends, with its path. No rule text is rewritten | same |
| A3 | `mx-scaffold` | `docs/TODO.md`, `METHODOLOGY-REVIEW.md` | `docs/TODO.md` item 14: status brought into step with `AGENTS.md`, plus the note that the formulas treat the word `FIGI` as blank (CS-R11). `METHODOLOGY-REVIEW.md`: "House EBITDA" becomes "Adj. EBITDA". `AGENTS.md` is not touched here (it changes in PR C) | same |

Not verified for PR A: no test applies to prose; the review reads each amended line against the
ruling.

## 6. PR B: look, labels, logo, preview (layout unchanged)

After PR B the workbook has today's blocks in today's order with the new look, and the preview
tool exists.

| Task | Agent | Files | Change | Answer key | Tests to run |
| --- | --- | --- | --- | --- | --- |
| B0 key | `mx-feature` (key author) | `tests/fixtures/credit_snapshot/expected_cells*.json`, `expected_workings.md`, `tests/test_credit_snapshot_look.py` (new, fast), `tests/test_credit_snapshot_preview.py` (new, fast), and in the existing test files: every `House EBITDA` string (`test_credit_snapshot.py`, `test_credit_snapshot_reading.py` `BRIDGE_ROWS`, `test_credit_snapshot_workbook.py`), the yellow helpers and tests (`yellow_rgb`, `is_yellow`, `test_no_conditional_format_colour_is_yellow`, `test_yellow_fill_is_the_analyst_cells_and_nothing_else`, `test_with_no_scorecard_the_credit_score_is_a_yellow_cell_the_analyst_fills`, `test_each_proposal_has_a_yellow_confirm_cell_and_a_proposed_tag`, `test_the_investment_thesis_is_a_blank_yellow_analyst_cell`), and `test_snapshot_sheet_is_a_one_page_wide_landscape_page_with_a_frozen_title_band` | Keys: the row `House EBITDA` becomes `Adj. EBITDA` in the three files (values untouched). New tests, each citing its CS number: no cell fill and no conditional-format colour on any sheet is yellow; every `analyst` cell has no fill and a dotted bottom border in `1D4ED8`; a placeholder word appears only in the cells CS-R11 lists and no formula text references such a cell; a market cell's font colour is `1E40AF` and its value is empty; fonts are Arial; the title band has no fill. **Image tests read the saved bytes with `zipfile`, not `load_workbook`:** exactly one `xl/media/*.png` whose sha256 equals the asset's entry in `provenance.json`; the drawing relationship files of the Snapshot and the Model each point to it; each drawing's anchor is in the title band left of the issuer name's cell; no other sheet's drawing references an image. Preview tests: section 6's B4 row | written from the ruling's CS-R11, CS-R13 and Styling tables | `timeout 300 uv run pytest tests/test_credit_snapshot_look.py tests/test_credit_snapshot_preview.py -q` (fails before B1 to B4) |
| B1 | `mx-scaffold` | `src/deploy_workflow/credit_snapshot.py`, `src/deploy_workflow/credit_snapshot_workbook.py` | Rename the row label `"House EBITDA"` to `"Adj. EBITDA"` at its three occurrences in `src/` (two in `_bridge_totals`, one in `_model_bridge_cells`). The arithmetic is not touched. No "House multiple" string exists in code (checked by search) | B0's three key files | `timeout 300 uv run pytest tests/test_credit_snapshot_reading.py -q`; `timeout 300 uv run pytest tests/test_credit_snapshot.py -k "bridge or unrealised or house or adj" -q` |
| B2 | `mx-feature` | `credit_snapshot_workbook.py` (`ANALYST_FILL`, the colour constants beside it, `_font`, `_LOOKS`, the two layout notes beginning "Yellow cells are for the analyst", the title band in `_sheet` and `_set_up`, the docstring sentence "Analyst cells are blank, pale yellow"), `credit_snapshot_template.py` (new: placeholders only at this stage) | Remove `ANALYST_FILL`. Looks per the ruling's Styling table and CS-R11: analyst look (no fill, dotted `1D4ED8` bottom border, placeholder in `8E8E96` italic where CS-R11 allows one), a new `market` look, section heads as ink text with a bottom rule instead of filled bands, hairline `E4E4E7`, Arial. Title band: white, issuer name and sub-line, a `1D4ED8` bottom rule; the note line drops the word "Yellow". `Sources` rows keep kind `analyst` with empty text for a cell holding a placeholder | `tests/test_credit_snapshot_look.py`; the three key files | `timeout 300 uv run pytest tests/test_credit_snapshot_look.py -q`; `timeout 300 uv run pytest tests/test_credit_snapshot_workbook.py -k "analyst or thesis or heat or title or landscape" -q`; `timeout 300 uv run pytest tests/test_credit_snapshot_fidelity.py -k "yellow or analyst" -q` |
| B3 | `mx-scaffold` | `src/deploy_vii/assets/brand/ssim-logo-blue.png` (copied from the stage folder's `inputs/`), `src/deploy_vii/assets/brand/provenance.json`, `credit_snapshot_workbook.py` | Add the asset and its provenance entry (source, sha256, bytes, "owner-supplied brand asset; D37"). In the writer: read the bytes with `importlib.resources`; check the 8-byte PNG signature and raise on anything else; width and height from `struct.unpack(">II", data[16:24])`; a subclass of openpyxl's `Image` whose `__init__` sets `ref`, the bytes, `width`, `height`, `format = "png"` and whose `_data()` returns the bytes; `add_image` at the title band's first cell on Snapshot and Model at 139 by 21 points; the issuer name starts right of it. Confirm the build backend ships the PNG in the wheel (the existing brand PNG is the pattern) | B0's image tests | `timeout 300 uv run pytest tests/test_credit_snapshot_look.py -k image -q` |
| B4 | `mx-feature` | `tools/credit_snapshot_preview.py` (new) | Section 8's tool, to B0's tests. The tests build their sample through `workbook_bytes` on a small snapshot: merged ranges become `colspan` and `rowspan`; a fill, a dotted bottom border, an italic font and a bracketed negative survive; a `=Model!$C$7` mirror shows the Model cell's value; any other formula shows the marker `ƒ` and never a guessed value; an unknown number format raises; the logo is extracted from the package and placed at its anchor | `tests/test_credit_snapshot_preview.py` | `timeout 300 uv run pytest tests/test_credit_snapshot_preview.py -q` |

PR B visual check: section 8, tier 1, on the `full` and `tdg_cp1` cases.

## 7. PR C: the Model sheet (CS-6, CS-7, CS-8, CS-11)

Not blocked: the owner approved CS-R6 and CS-R7 (D44).

| Task | Agent | Files | Change | Answer key | Tests to run |
| --- | --- | --- | --- | --- | --- |
| C0 key | `mx-feature` (key author) | `tests/fixtures/credit_snapshot/handoffs/CP-1-interim.md`, `CP-1-interim-adjusted.md`, `CP-1D-interim.md` (new synthetic fixtures, each opening with the SYNTHETIC comment the others carry), `tests/fixtures/credit_snapshot/model_template_rows.json` (the ordered row list of the Model and of the Snapshot's two mirrored blocks, transcribed from the approved mock-ups and the ruling), `expected_model_interim.json`, `expected_model_interim_adjusted.json`, `expected_workings.md` (new section), `tests/credit_snapshot_case.py` (two cases), `tests/test_credit_snapshot_trailing.py`, `tests/test_credit_snapshot_model.py` (both new, fast), the Model assertions of the existing test files | Fixture `interim`: Northbridge, no `EBITDA (Adjusted)` row (CS-R8 case 1), statement columns `Q1 2024` to `Q4 2025`, `9M 2025`, `9M 2024`, `FY2023` to `FY2025`, period dates stated; rows under ruled labels for `COGS`, `Gross profit`, `D&A`, `EBIT`, `Trade Receivables`, `Trade Payables`, none for inventories in the balance sheet **and a cash-flow row named `Inventories`** (DSI must stay a gap); one row under an issuer caption no rule matches (must land in "As reported"); two segments; a revolver and two other instruments; one quarter's cash interest written `–` (cover refuses for the four windows that include it). **Signs:** capital expenditure written negative and cash interest written positive, with the expected cells keeping each sign as written and the expected ratios identical to the magnitude definitions (H2). **Part-year gap:** the case carries a calculation JSON whose history gives a quarter column's leverage as missing with the part-year reason; the expected Model cell is the computed trailing figure, kind `computed` (M8). Fixture `interim-adjusted`: the same with an `EBITDA (Adjusted)` row and a one-period bridge classified by the Earnings quality fixture: quarterly credit metrics on Adj. EBITDA are gaps with CS-R8's reason, the bridge period's are figures, and **the grey memo rows on Structuring EBITDA (LTM Structuring EBITDA, Total leverage, Net leverage, Interest cover) hold computed figures in every quarterly, YTD and prior-YTD column** (H1). Both expected files also hold the memo rows Total-debt Structuring multiple and Total-debt Multiple in the LTM column (H3) and Undrawn revolver and Liquidity from the calculation JSON, `–` elsewhere (M4). Expected files list every Model cell of the template: kind, value, and for a computed cell the cells used. Trailing-module tests: the cases above plus refusals (three quarters, a non-consecutive four, mixed units, zero denominators, an inexact sum) and `hypothesis` property tests: four quarters of one year sum to that year; permuting a window does not change the sum; flipping the sign of an outflow operand does not change a ratio defined by magnitude; no input yields a float; any missing input yields a reason. Projection tests: the two expected files; the row order equals `model_template_rows.json`; a written figure beats a computed one; a label matches only in its own statement; no "As reported" cell repeats a row a fixed row took; a second row matching one ruled label gives `stated twice`. Workbook assertion for the state after PR C: every figure cell of the Snapshot's Financials block is still a `=Model!` formula whose target exists (M6) | written from the fixtures by hand, never from the code | both new test files fail on import before C1 to C3 |
| C1 **money** | `mx-feature`; review `mx-precise` and `mx-adversary` | `src/deploy_workflow/credit_snapshot_trailing.py` | The trailing module of section 3, exactly CS-R5 and the CS-R7 definitions, magnitude included. The reason strings are a closed tuple in the module | `tests/test_credit_snapshot_trailing.py`, `expected_workings.md` | `timeout 300 uv run pytest tests/test_credit_snapshot_trailing.py -q` |
| C2 | `mx-scaffold` | `src/deploy_workflow/credit_snapshot_template.py` | The rows as data, in the order of `model_template_rows.json` (the brief points to that file; the implementer does not edit it). Model sections: Income statement (segment rows with YoY, Revenue, YoY, Cost of sales, Gross profit, Margin, Operating expenses, EBIT, D&A, EBITDA, realised add-back rows, Adjustments, Adj. EBITDA, Margin, YoY, memo: unrealised add-back rows, Structuring EBITDA); Cash flow (Adj. EBITDA, Cash interest, Leases, Cash taxes, Other, FFO, Change in working capital, CFO, Capex and intangibles, FCF, Acquisitions, Debt issued (repaid), Equity issued (repurchased), Dividends, Net cash flow); Balance sheet (Cash, memo Undrawn revolver, memo Liquidity, memo Revolver size, memo Revolver margin, facility rows, Finance leases, Secured debt, Unsecured debt, Total debt, Net debt, Net receivables, Inventories, Payables); Credit metrics (memo LTM Adj. EBITDA, Senior secured leverage, Total leverage, Net leverage, Interest cover, FCF to debt, SG&A to revenue, D&A to revenue, DSO, DSI, DPO, Cash tax rate, Capex to revenue; then the grey memo group "on Structuring EBITDA": LTM Structuring EBITDA, Total leverage, Net leverage, Interest cover; then memo Total-debt Structuring multiple and Total-debt Multiple); Assumptions (the drivers the app's model holds). In forecast columns the combined cash-taxes-and-working-capital figure sits on one row labelled as combined (G3). Also the Snapshot's Financials rows and Balance sheet and credit metrics rows, each naming the Model row it mirrors, and the Snapshot's period selection (M5) | the order test in `tests/test_credit_snapshot_model.py` against `model_template_rows.json` | `timeout 300 uv run pytest tests/test_credit_snapshot_model.py -k template -q` |
| C3 **money** | `mx-feature`; review `mx-precise` and `mx-adversary` | `src/deploy_workflow/credit_snapshot_model.py` | `project` of section 3. Named operands come from the existing forecast-inputs reader in `owners/cpos_forecast.py`; no second parser. Source order CS-R3 with statement scoping; signs as written; Adj. EBITDA per CS-R8 using the classifications the snapshot already carries; the Structuring memo metrics in every column; base separation per CS-R7's three rules; the two multiple memo rows; Undrawn revolver and Liquidity from the app model only; G2, G7, G8. Each gap carries its reason; each computed cell its operands | the two expected Model files | `timeout 300 uv run pytest tests/test_credit_snapshot_model.py -q` |
| C4 | `mx-feature` | `credit_snapshot_workbook.py` (`LAYOUTS` Model entry, `_model_layout`, `_set_up`, the Model path of `_sheet` and `_render`, `_link_financials_to_model`) | The Model sheet from the projected blocks: title band with logo; header row 1 the period groups (Quarterly, YTD, Historic, LTM, PF, Base, Downside), each a merged accent-ruled head over its columns, a group with no column not drawn; header row 2 the period labels in the compact notation the 2026-11-30 display ruling allows, the label as written kept on `Sources`; unit in the corner cell; label column frozen with the two header rows; styles by row style; brackets by number format where the stored number is negative; `–` per CS-R2; forecast columns `F5F8FF`, PF `F4F4F5`; the unrealised tag as text in the label; a legend row under the grid; print per CS-R14; the "As reported" block below, outside the print area. The existing Snapshot Financials block keeps resolving its `=Model!` mirrors until PR D replaces it | the expected Model files through `Sources`; C0's assertions for group heads and spans, freeze cell, print area, print titles, paper size, row fonts by style, fills by column group, no figure cell holding text other than `–`, and the M6 mirror assertion | `timeout 300 uv run pytest tests/test_credit_snapshot_workbook.py -k model -q`; `timeout 300 uv run pytest tests/test_credit_snapshot_fidelity.py -k "model or mirror" -q` |
| C5 | `mx-scaffold` | `AGENTS.md` | The short form of the fourth exception, verbatim from CS-R6, folded into the delivery bullet after the third exception; the bullet re-wrapped so the file is 200 lines or fewer. The brief carries the bullet's full replacement text. If it cannot fit, report BLOCKED; do not shorten another rule | `uv run pytest tests/test_repo_rules.py -k "instruction_files_thin or repo" -q` | same |

After C4 the `(sheet, block, row, column)` names of Model cells change (template blocks replace
`Financials`, `Source financials`, `Segment data`, `EBITDA adjustments`, `Debt instruments` on the
Model). C0 updates the Model assertions of the existing tests and lists each renamed block in
`expected_workings.md`.

PR C visual check: section 8, tier 1, on `interim`, `interim-adjusted` and `tdg_cp1`.

## 8. The visual check (no LibreOffice)

Two tiers; the record states which tier produced each statement.

**Tier 1, automated, every PR from B on.**

1. Build the case's workbook with `workbook_bytes` into the session scratch directory (never into
   the repository: `tests/test_repo_rules.py` pins the tracked `.xlsx` files).
2. `uv run python tools/credit_snapshot_preview.py <workbook> <out-dir>` writes `Snapshot.html`,
   `Model.html` and `Inputs.html`: one HTML table per sheet from the saved file's own cells, with
   column widths and row heights, merged ranges, fonts, fills, borders, alignment and number
   formats; mirror formulas resolved to the Model cell's value; other formulas shown as `ƒ`; the
   logo extracted from the package and placed at its anchor; a chart drawn as a labelled box
   listing its series references and the values they resolve to (not a rendered chart);
   conditional formats listed below the table, not applied. The page states at the top "Preview
   of stored cells; not rendered by Excel".
3. Screenshot each page at full page size with Playwright from `web/` (Chromium, device scale 2).
4. The reviewer opens each screenshot beside the approved mock-up and checks, block by block:
   order and side (CS-1, CS-6), labels, the looks of CS-R11, no yellow, brackets and `–`, column
   tints, the logo. Then applies the Impeccable critique to the rendered state.
5. The Deliverables page of the running app is opened in a real browser on the candidate revision
   and the Credit Snapshot tile downloads the file; its sha256 equals the workbook built in step
   1 for the same run (the page shows no contents, so this is the only browser assertion).

Scope label for the record: "cell grid as stored, drawn by the repository's preview tool; charts,
conditional formats, dropdowns, print scaling and Excel's own rendering not exercised".

**Tier 2, Excel itself, by the owner, once, on the combined candidate of PR B, C and D, before
any of the three merges.** No machine available to this plan has Excel. The PR D body carries the
steps: open on the work PC; Snapshot print preview shows one A3 landscape page (or the logged
fallback); the logo shows on both sheets and is sharp; analyst cells show the dotted blue
underline; the chart shows two lines with no point at zero for a `–` period; data bars and
recommendation chips colour; dropdowns list; a typed FIGI replaces the placeholder; the Model's
panes freeze as CS-R14 says and its forecast columns are tinted. Until the owner reports it,
completion is pending and all three PRs say so.

## 9. PR D: the Snapshot sheet (CS-1, CS-9, CS-10, CS-11)

| Task | Agent | Files | Change | Answer key | Tests to run |
| --- | --- | --- | --- | --- | --- |
| D0 key | `mx-feature` (key author) | `expected_cells*.json`, `expected_workings.md`, `tests/fixtures/credit_snapshot/expected_layout.json` (new), `tests/test_credit_snapshot_layout.py` (new, fast), the Snapshot and Inputs assertions of the existing workbook and formula tests | Keys for the blocks CS-R10 and CS-R15 change: Company; Shareholders as one cell of lines; Ratings M / S / F; Issuer FIGI; transaction rows (tranche size with its currency code, guidance and OID from the entered talk range, the analyst cells); capital-structure fixed rows; Catalysts order (events, then triggers); the EBITDA adjustments order of CS-7; the one Peers and relative value table. **FIGI slots (M11):** in the `full` case, each row the RV worksheet fixture joins shows that FIGI as a copied cell traced to the worksheet, and each row it does not join (including the fixture row whose FIGI reads `#N/A N/A`) is an analyst cell with the placeholder; in `no_scorecard`, with no worksheet, every slot is an analyst cell. **`Inputs` (M10):** the equity value and EV multiple analyst cells, the three assessments and the operating model as copied blocks, in `expected_cells*.json` under sheet `Inputs` and in `expected_layout.json`'s `Inputs` order. `expected_layout.json`: for each case, the Snapshot's blocks in reading order with their side (`full`, `left`, `right`) and which blocks stack in each half, from CS-1; the Snapshot's Financials rows, its Balance sheet and credit metrics rows and its period columns, equal to `model_template_rows.json` (M5); the `Inputs` band order; print settings (CS-R14). Layout tests assert geometry relative to the grid (a `left` block ends at or before the midpoint column, a `right` block starts after it, a `full` block spans the grid, reading order by top row), never absolute addresses. Chart tests, read from the package with `zipfile` where openpyxl does not reload them: one chart on the Snapshot; each series reference resolves only to numeric Model cells; categories match; blanks display as gaps; no chart and a gap line when fewer than two columns qualify. Mirror tests: every figure cell of Financials, of Balance sheet and credit metrics, the Total-debt Structuring multiple and Multiple, and the leverage, cover and liquidity tiles is `=Model!$col$row`, and the target's `Sources` row names the row and period `expected_layout.json` gives; **no Snapshot cell is kind `computed` except those `gather` already computes today** (H3). Tile tests: the Valuation tile has one value cell and no reading line; the Liquidity tile's second line says which row it mirrors. Scale tests: the estimate formula of D5 on two hand-made sheets, one above and one below the floor | by hand from the fixtures, the ruling and the approved Snapshot mock-up | new tests fail before D1 to D5 |
| D1 | `mx-feature` | `src/deploy_workflow/credit_snapshot.py` (`_BLOCKS`, `_header`, `_ratings`, `_new_issue`, `_peers`, `_capital_structure`, the blocks CS-R15 moves) | The block changes of CS-R10 and CS-R15 at the gather level: Operating model, the three assessments and the equity inputs move to sheet `Inputs`. `_new_issue` adds the entered talk OID and joins nothing: low and high stay two entered cells; the writer draws the range. No figure is computed here | `expected_cells*.json` | `timeout 300 uv run pytest tests/test_credit_snapshot_reading.py -q`; `timeout 300 uv run pytest tests/test_credit_snapshot.py -k "header or rating or issue or peer or capital or operating or assessment" -q` |
| D2 **money** | `mx-feature`; review `mx-precise` and `mx-adversary` | `src/deploy_workflow/credit_snapshot_formulas.py` (`key_figures`, `_tiles`, `_valuation_tile`, `capital_structure`, `_enterprise_value`, `relative_value`), `credit_snapshot_workbook.py` (`_link_financials_to_model`) | Mirror formulas onto the Model's template cells for Financials, Balance sheet and credit metrics, the two Total-debt multiples and the leverage, cover and liquidity tiles (CS-R9). Valuation tile: score only (CS-10). Enterprise-value formulas unchanged in text except for the address of the analyst inputs, now on `Inputs`; facility rows' multiples `–` (Q4 default). `% EV` and the proposal formulas are unchanged in meaning; every formula family keeps its exact-text test. No formula reads a placeholder cell. No new arithmetic | `expected_cells*.json`, D0's mirror and tile tests, the hand-evaluation rule of 2026-11-26 for any changed formula text | `timeout 300 uv run pytest tests/test_credit_snapshot_layout.py -k "mirror or tile" -q`; `timeout 300 uv run pytest tests/test_credit_snapshot_formulas.py -k "tile or key_figure or enterprise or capital or mirror" -q` |
| D3 | `mx-feature` | `credit_snapshot_workbook.py` (`LAYOUTS` Snapshot and Inputs entries, `_Layout`, `_bands`, `_render` and the block renderers it calls) | Layout A-prime on a fixed grid of 48 equal columns (halves 24 and 24): the order of CS-1; the KPI strip as six tiles; the scorecard strip with short labels; facing strengths and weaknesses; the tables of CS-R10 with their headers; the LTM column tinted; market and analyst looks from PR B. A block's place is fixed whatever its handoff's shape; a block with no content shows its one gap line in place. **`Inputs`:** its existing bands, then the equity inputs, the assessments and the operating model, in `expected_layout.json`'s order | `expected_layout.json`, the three existing key files | `timeout 300 uv run pytest tests/test_credit_snapshot_layout.py -q`; `timeout 300 uv run pytest tests/test_credit_snapshot_workbook.py -k "snapshot or inputs or band or strip" -q` |
| D4 | `mx-feature` | `credit_snapshot_workbook.py` | The chart of CS-R12 in the right half below the Balance sheet block: `LineChart`, two series referencing Model cells, columns filtered to those where both cells are numbers at write time, a non-adjacent reference when a gap column splits them, `dispBlanksAs = "gap"`, series colours from DESIGN.md, no title beyond the block head. Fewer than two qualifying columns: no chart, one gap line | D0's chart tests | `timeout 300 uv run pytest tests/test_credit_snapshot_layout.py -k chart -q` |
| D5 | `mx-feature` | `credit_snapshot_workbook.py` (`_set_up`) | Print per CS-R14. Scale estimate: width in points = sum over columns of `(width × 7 + 5) × 0.75`; height = sum of row heights in points; printable A3 landscape with 0.25 in margins = 1154.6 by 805.9 points; scale = min(printable width ÷ width, printable height ÷ height, 1). At or above 0.60: `fitToWidth = 1`, `fitToHeight = 1`. Below: `fitToHeight = 0`, a row break before each full-width block that would straddle a page, and one warning logged with the estimate. Paper size, margins, horizontal centring, print area, print titles, frozen title band | D0's print and scale tests | `timeout 300 uv run pytest tests/test_credit_snapshot_layout.py -k "print or scale" -q` |

The `-k` expressions for existing files select by the words in today's test names; the coordinator
confirms each selects at least one test (`--collect-only -q`) when writing the brief and adjusts
the words, never the scope.

What a different owner answer changes:

| Answer | Change |
| --- | --- |
| Q3 (c) | not in this plan (needs the module change of Q2) |
| Q4 (b) | not in this plan (needs the module change of Q2) |
| Q5 "remove" | C3 and C4 drop the "As reported" block; C0's "no figure lost" test is replaced by a list of the rows no longer drawn, for the fidelity record |
| Q6 "Tabloid" | D5 and C4 use paper size 3 and its printable area (1188 by 756 points with the same margins); D0's expected values change |
| Q8 "remove" | D0 moves the two blocks from `Inputs` to `absent_blocks`; D1 and D3 drop them |

PR D visual check: section 8 tier 1 on `full`, `no_scorecard`, `tdg_cp1` and `interim`, then
tier 2 on the combined candidate.

## 10. Fidelity record and ledger (coordinator, at merge only)

`AGENTS.md` requires a fidelity check for a presentation change, recorded in `VERIFICATION.md`
with its scope. Because B, C and D merge together, one entry covers the three, written at the
merge with the tasks' ledger lines and the trim of the oldest entries in the same commit (the
file is at 979 of 1,000 lines; nothing is appended before merge):

- base and candidate revisions;
- the cases checked and what each is (synthetic Northbridge; synthetic interim; the retained
  TransDigm Financial foundation handoff, scope its foundation blocks only);
- the comparison: every copied, gap, computed and entered cell of the answer keys equal to the
  workbook through `Sources`, read with the test file's own readers; counts of cells compared;
- **scope of the Model check:** the three existing keys hold no Model cells; the Model is checked
  against the two new interim keys only, and on the retained handoff by its `Sources` rows and
  the count of template rows reading `–` (expected 16 of 20 label-dependent rows);
- the computed cells checked against the hand workings;
- the visual check's tier, its scope label from section 8, the screenshot paths, and the owner's
  tier-2 result;
- gaps and what was not exercised.

Each task's ledger line is `agent=<name> fix-rounds=<n> gates-first-pass=<y|n|n/a>`; `y` only when
the task's named tests ran and exited 0 first time. A PR without its lines is not ready to merge.

## 11. Finish order for each code PR

1. `uv run python tools/quality_gate.py`, the PR's targeted tests, `tests/test_repo_rules.py`,
   and the four slow snapshot files in full, one per command, exit codes in the PR body.
2. Coordinator: `confidence-review`, `rewrite-tournament` (post-edit mode, the non-trivial
   changed functions) and `/sweep refactoring discover changed-update` on the branch diff; fixes
   to `mx-feature`.
3. Visual check tier 1 (section 8) and the scoped pre-merge checklist in the PR description.
4. Pre-merge review: `mx-architect` running `adversarial-reviewer` on the PR diff, in a fresh
   agent.
5. `/code-review` on the PR; PR C and PR D touch money arithmetic, so also `/security-review`.
   Neither adds a round: act only on a High or Medium finding.
6. PR B, C and D: the owner's tier-2 check on the combined candidate, then merge of the three on
   the owner's instruction. PR A: one batched `mx-feature` review, `/code-review`, merge on the
   owner's instruction.

## 12. Risks across tasks

- **A wrong figure under a familiar label.** CS-R3's statement scoping and CS-R7's base rules are
  the guard; the reviewers of C3 probe them first: a caption near a ruled label must not match; a
  cash-flow row must not fill a balance-sheet row; a ratio on another EBITDA must not reach an
  Adj. EBITDA row.
- **Signs.** A flipped or double-flipped outflow changes cover and days silently. C0 pins one
  outflow written each way.
- **Partial windows.** The trailing module must refuse, never shrink.
- **Text plotted as zero.** D4 must never hand the chart a `–`.
- **Placeholders read as data.** B0's test that no formula references a placeholder cell stays
  in force through PR D, where formulas move.
- **Stacked PRs and moving names.** C4 renames Model blocks the Snapshot's mirrors point at; C0's
  M6 assertion keeps them resolving until D2.
- **Size.** The answer-key JSON is large. If a PR's changed lines pass the 800-line guide, the
  coordinator splits it along task lines rather than trimming a key.
- **An emptier sheet for real issuers.** 16 of 20 label-dependent rows read `–` on the retained
  handoff. That is the honest state until Q2's module change; the owner has the count.

Not verified: openpyxl 3.1.5 behaviour beyond the one probe (image subclass beside a `LineChart`,
`paperSize`, `print_area`): the non-adjacent chart reference, `print_title_cols`, row breaks and
dotted borders are to be confirmed from fetched documentation and by the owner's Excel check;
that the preview tool's drawing matches Excel (it does not try to); that the short `AGENTS.md`
sentence fits 200 lines once re-wrapped (C5 reports BLOCKED if not); the `-k` expressions for
existing test files, written from a sample of today's test names and to be confirmed with
`--collect-only`; the run time of each slow file in full; the prior-art searches and GitNexus
impact, which are the coordinator's and not yet run; the predecessor repository's Model renderer,
not read; the G4 count beyond the one retained handoff.
