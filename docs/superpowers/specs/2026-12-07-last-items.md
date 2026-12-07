# Last items: launcher fields, RV v3, refresh, issuer click-through, cost visibility, Teams cards

**Status:** revision 8, 2026-12-07 (revision 7 re-based on `799803503`: the file:line citations into files that changed since `8bd79fb4c`, the open-PR notes, F19 and S-X1; no decision changed. Revision 7 was revision 6 with `/advisor`'s re-check applied: the order that lands the consumer lines of §2.2 and the run-page hiding of §6.3, AK-C16, and T-12's fallback). Ruling: `docs/rulings/2026-12-07-last-items.md`. Plan and
file lists per task: `docs/superpowers/plans/2026-12-07-last-items.md`.
**Base:** `origin/main` `799803503` (#570, #571 and #572 merged; #572 carried #508, #509, #557–#559 and #562; no PR is open). Every file:line below into a file that changed since `8bd79fb4c` was re-read at `799803503`; the others are as read at `8bd79fb4c`, and their files did not change.
**Decisions.** Owner: D352–D366 (D357 is absent from the coordinator's inputs), D386, D388, D389,
D399–D401, D406, D408–D410, D412 and D413 (both as relayed), and two rulings of 2026-12-07 with
no ID in the inputs: the four-slot schedule ("schedule ruling", replacing D368's once a day) and
the 17:00 history rule ("history ruling"). Owner-approved, as relayed: D377–D379. Coordinator:
D381–D384, D411, D414, D415 and the B4.1 review ruling (plan). Superseded: D380, D390–D393 (the earlier Q-D1,
Q-D2, Q-R4, Q-S1), revision 3's Q-D3..Q-D6, Q-S2, Q-S3 (answered by D406, D411, D408, D409, D410)
and revision 4's Q-D7 and Q-V1 (replaced by D412 and D413). xloop: no (D366).

| ID | Decision | Where |
|---|---|---|
| Schedule ruling | The app refreshes every Bloomberg formula of the RV Book at 09:00, 13:00, 17:00 and 21:00 Europe/London. Relaxes D358; the per-run selective refresh continues beside it. | §3A |
| D386 | 09:00 refreshes every field; 13:00, 17:00 and 21:00 only the market fields (Bid, Ask, Δ1D–ΔYTD, Mid YTM, Mid 3Y DM). Exact split confirmed on the Work PC. | §3A T-5 |
| D389 | Monday to Friday; US loan-market holidays (SIFMA list, Admin-editable) are skipped; UK bank holidays run. | §3A T-2 |
| D399 | A scheduled refresh writes its values back into the desk's RV Book file in place; the app keeps its own history. | §3A T-9 |
| History ruling, D388, D408 | The 17:00 refresh is the day's historic price; if it fails or is missed, the nearest successful refresh at or after 17:00 that day, else the latest before it, always labelled with its actual time. Retention is on for this book. | §3A T-11 |
| D400 | The app dates nothing from `Loans!B2`: each refresh is stamped with the app's own UK time; B2 is shown as the sheet's label only. | §2.1 R4; §3A T-10 |
| D401 | The whole book is USD: no currency column, no base-rate table. | §2.1 R10 |
| D406 | RV Book open in Excel at a slot: check again every 10 minutes until the slot's window ends; if still open, refresh into the app's own store, leave the desk's file untouched and notify the Admin. | §3A T-6, T-9, T-10, T-12 |
| D411 | A missed 21:00 slot may run until midnight UK time. If 09:00 is missed, the day's first slot that runs refreshes every field. | §3A T-4, T-5 |
| D412 | D386 is kept: only the day's first refresh that runs covers every field (with D411's catch-up); every later refresh that day is market fields only, also after a store-only refresh. Coverage takes static fields from the app's own store (the latest full-field refresh), never from the older desk file. Replaces revision 4's S-D6. | §3A T-5, T-10 |
| D409 | Credit Snapshot peer Mid = (Bid + Ask) / 2, labelled computed, Bid and Ask in the trace: a ruled delivery exception (ruling §3, the ninth). | §3.4A |
| D410 | The Credit Snapshot shows the top 10 ranked RV peer loans; CP-1C's equity peers keep a separate valuation peer block in the Snapshot. Its full list on a report view is withdrawn by D413. | §3.4A |
| D413 | No report peer list. The full selected set, up to 30, is available only on the run's Evidence page and in the trace drawer, which already draw source material; no tenth delivery exception. | §3.4A |
| D377 | Peer rule: D361's limits, filters PA-1..PA-10, order by sector step, notch, maturity, size, id. PA-11..PA-17 declined. | §4 |
| D378 | Refresher input is the full workbook plus a row list; only those rows are recalculated; the run pins a CSV extract. | §3 |
| D379 | The service binds the ruled pathway cap (custom: estimate-based, at most USD 50). An analyst approves modules only; Admins see and may approve the figure. | §6.3 C5 |
| D384 | Credit Snapshot's peer rows and their FIGI, ratings, margin, 1M, YTD and 3Y DM cells come from the run's RV peer set (D377), not CP-1C's named peers (Mid: D409; how many rows: D410). CP-1C is equity valuation from public peers; it may add RV rows marked Public as extra candidates, never as its only source. Replaces D380. | §3.4A; §4.6 |
| D381 | The equity ticker reuses the stored key `ticker`. | §1.2 |
| D382 | A v2 book is refused with a message; legacy multi-tab books are still read; a legacy formula-bearing book is not refreshed, per run or on the schedule. | §2.1 R7, R9; §3.1; §3A T-6 |
| D383 | Task B3.1 is reviewed by `mx-adversary` as well as `mx-precise`: its row list comes from workbook data and reaches a subprocess. | §3.3, plan |
| D414 | Tasks B3 and B4 are not briefed until the owner's Work PC answers are recorded: whether the command can restrict a refresh to rows and to columns, whether a book open in Excel can be read, and where the file lives. A whole-book fallback is outlined in the plan. | plan §2A |
| D415 | Task B4.5 (write-back) is reviewed by `mx-adversary` as well as `mx-precise`, with mutation testing. | §3A T-9, plan |

Conventions. `S-*` are spec decisions open to the coordinator's overrule. `Q-*` are owner
questions (§8; earlier ones are in ruling §4 with their defaults). `AK-*` are answer-key
examples: the implementer writes tests that assert them and edits no expected value.

Facts that differ from the coordinator's inputs:

| # | Finding | Where |
|---|---|---|
| F1 | The "first non-empty row is the header" assumption is also in Credit Snapshot. | `credit_snapshot.py:3137`, `:3156-3158`, `:3241-3246` |
| F2 | Submit is bound to the displayed cap by an `X-Shown-Cap` header. | `run_start/service.py:365-404` |
| F3 | Cost figures reach non-admins through the API today. | §6.2 |
| F4 | `#B45309` is a category colour in `DESIGN.md` (`:259`); the Warning status mark is `#EA580C` (`:364`). | ruling Q-T1 |
| F5 | `_TINT_ALPHA` is keyed by colour tuple; equal blues give a duplicate key and the running tint changes from 18 to 22. | `inbox/teams.py:246-257` |
| F6 | The market store validates stored `tab_kind` and `schema_version` against the parser's constants. | `react_frontend/market.py:1045`, `:1058` |
| F7 | Headers are compared casefolded, so `Market Value ($bn)` already matches; only the form without brackets needs an alias. | `portfolio_export.py:262` |
| F8 | `tests/test_approved_summary_limits.py` and `tests/test_custom_estimate.py` are on main already. | plan |
| F9 | `Contract` is `extra="forbid", strict=True` and hashes its dump; a renamed or retyped `Identity` field refuses every existing context file. | `contracts.py:217-221` |
| F10 | Predates this work, for the owner: the coverage ruling §3.1 says the refresher handles a leading `Date` banner row; main takes the first non-empty row. | `sector_rv_refresh.py:491-505` |
| F11 | A run pins its refreshed snapshot under the workbook's own source name. `_pages` reads a workbook by its bytes and a CSV only by a `.csv` name, so an extract needs its own `.csv` source names. | `owners/cpos_launch.py:963-982`; `model/handoff.py:769-800` |
| F12 | On main Credit Snapshot reads no RV row for a peer: its peer rows are CP-1C's and CP-DR's named peers, their market cells are the analyst's, and its RV reader keeps nine columns, `Ratings` not among them. D384 changes this (§3.4A). | `credit_snapshot.py:1481-1544`; `sector_rv_refresh.py:47-57` |
| F13 | The `Loans` sheet has no `Currency` and no `Asset Class` column. Proposals need an asset class; the `D-13` grain and stored history deltas need a currency. Settled by R10 (D401). | `coverage_engine/live_market.py:334-335`, `:432-437`; `analytics.py:261-269`, `:291`; `market_history.py:345` |
| F14 | `dynamic_benchmark` and `bid_ask_spread` have no caller in `src/` or `react_frontend/` at this base. | `analytics.py:154`, `:282` |
| F15 | Coverage is the Workbench only: `Coverage.tsx` is a 6-line wrapper, and the grid, the bento and the "RV book · read" strip are deleted (#570). The Workbench's one RV Book status reads "RV Book loaded" or "RV Book not loaded"; it draws no read time, workbook date, stale or failed state. | `workbench/ScopeBar.tsx:226-228`; `coverage_engine/query_engine.py:693-698` |
| F16 | History is keyed by the workbook's stated date. An undated read is stored under its UTC read date as `read_time`, which no point-in-time cutoff accepts. Under D400 a v3 book states no date, so the schedule needs a dated source of its own. | `react_frontend/market_history.py:58`, `:222-227` |
| F17 | No module of `src/` or `react_frontend/` uses `zoneinfo`. `tzdata` is locked only through `python-dateutil` and is not a declared dependency; Windows has no zone database of its own. | `uv.lock:896-901`, `:1045`; `pyproject.toml:6-12` |
| F18 | `AGENTS.md` is 200 lines and a repo test caps its length, so an amendment to it must add no line. | `tests/test_repo_rules.py:214-216` |
| F19 | Read at `799803503`, not run: the run's Evidence page lists each pinned source as a file (name, type, the citations that name it, the modules that read it, hash) and offers no control to open one; the Evidence Hub (on the base since #572) lists the same files across runs, each linking to its run's Evidence page; the trace drawer shows a citation's quote or excerpt and its cited pages as text. None draws a file's rows. So a pinned selection extract would be listed as a `.csv` file, and D413's "available on the run's Evidence page and in the trace drawer" holds for the file, not for its up to 30 rows. The owner answered with D421: the run's Evidence page gains a download link for the pinned extract, the file as saved; its rows are still not drawn in the app (§3.4A, AK-F16; plan B3.2). | `credit_os/evidence.py:705-757`; `react_frontend/library_evidence.py:59-102`; `report/EvidenceSources.tsx:438-455`; `sourceFiles.ts:24-27`, `:66-73`; `report/traceCitations.ts:174-180`; `report/Evidence.t21.test.tsx:58-77` |

## 1. Launcher fields (D352–D355, D381) — PRs A-a, A-b

### 1.1 What the analyst sees

Issuer details on the run start page (`start/ContextStep.tsx:278-385`):

| Field | Control | Rule |
|---|---|---|
| Borrower, Parent, Country | text, unchanged | `plain.ts:243-246` |
| Sector | removed | Replaced by the two selects. |
| Sector level 1 | select, always shown | The 11 BICS level 1 names of `bics_sectors.BICS` (`:20-36`), in that order, plus "Choose level 1". |
| Sector level 2 | select, always shown | The level 2 names under the chosen level 1; disabled until level 1 is chosen. |
| Sponsors | list box, one per line | Same control as "Other names in the filings" (`plain.ts:250`). Names only. An earlier run's single sponsor is its first line. |
| Equity ticker | text, always shown, optional | The "listed equity" checkbox (`ContextStep.tsx:361-382`) is removed. |
| Bloomberg ticker | text, always shown, optional | Free text, issuer level (`NBRG US Equity`, `NORTHB Corp`). |
| Issuer's loans in the RV Book | checklist | One row per matched RV Book row: loan type, ranking, maturity, Bloomberg loan id, FIGI. All ticked on a unique match; the analyst may untick. No match: "No RV Book match. No loans to pick." No free-text entry. |

Pre-fill (D354). On `matchState` `unique` or `stale` the selects are filled from
`classification.bicsL1`/`bicsL2`, else `l1`/`l2`, only when the pair is in the BICS list
(`bics_sectors._in_list`); otherwise the page says "RV Book sector `<l1> / <l2>` is not in the
BICS list. Choose a sector." The "Suggested from RV Book — editable" badge and stale hint
(`:331-340`) stay. An earlier run's free-text sector is tried against the list (level 2 name,
then level 1); with no match the selects are blank and "Earlier run: `<text>`" is shown.

### 1.2 Contract: `Identity` (`src/deploy_vii/context.py:102-125`)

Because of F9 no field is renamed, retyped or removed. New fields are optional and left out of
the dump when unset (the `issue_classification` pattern, `:117-125`), so an existing context
file loads, dumps byte-identically and keeps its `content_hash`.

| Field | Type, default | Rule |
|---|---|---|
| `sector` | `str`, existing | Still the one sector current readers use (`credit_snapshot.py:996-997`, `:1152`; `credit_os_catalogue.py:437`). When `sector_l1` is set it equals `sector_l2 or sector_l1`. |
| `sector_l1` | `str = ""` | `""` or a BICS level 1 name. |
| `sector_l2` | `str = ""` | `""` or a level 2 name under `sector_l1`; refused when `sector_l1` is `""`. |
| `sponsor` | `str`, existing | Legacy. `""` when `sponsors` is not empty. |
| `sponsors` | `tuple[str, ...] = ()` | No empty item (`:599-602`). |
| `ticker` | `str`, existing | D381: the equity ticker's stored key; the label reads "Equity ticker". |
| `listed_equity` | `bool`, existing | Kept so files load. The launcher writes `ticker != ""`. |
| `bloomberg_ticker` | `str = ""` | Free text. |
| `loan_ids` | `tuple[LoanId, ...] = ()` | `LoanId(Contract)`: `bloomberg_id`, `figi`, as written in the RV Book, at least one non-empty; no two items equal. |

`Identity.sponsor_names()` returns `sponsors` when not empty, else `(sponsor,)` when it has
text, else `()`. No reader of `identity.sponsor` exists in `src/` or `react_frontend/`.
Validation removed (D355): `context.py:603-604`. **S-L2:** `:707-708` (`issuer_trading` needs
`listed_equity`) stays and now means "issuer trading needs an equity ticker" (ruling Q-L1).
Invariant: every new field is inside the context bytes the summary digest covers
(`folder_digest`, `run_start/submissions.py:1147`), so editing one invalidates an approved summary.

### 1.3 Service and goldens

- `GET /connected/context` (`react_frontend/__init__.py:397-401`) gains
  `"bics": {"l1": [...], "l2ByL1": {...}}` from `bics_sectors.BICS`; the page holds no copy.
- `GET /connected/market/match` (`market_match.py:24-37`) gains `"loans"`: per matched row
  `{bloombergId, figi, loanType, ranking, maturity, size}` as written
  (`coverage_market.value_token`), `[]` when unmatched. Role check unchanged (`:153-157`).
- The 21 request goldens under `start/requests.golden/` (all changed by #571) are answer keys. Their only permitted
  change: `"sponsor": "<text>"` becomes `"sponsor": ""` plus `"sponsors": ["<text>"]`, and
  `listed_equity` follows `ticker`.

### 1.4 Answer key

| ID | Example | Expected |
|---|---|---|
| AK-L1 | Every context JSON under `cases/` (`cases/context/primary-full.json`, `cases/context/research-minimal.json`, `cases/cpdr-context-cutoff/context.json`) and the 21 web request goldens, as on `799803503`, loaded and dumped | Bytes identical; `content_hash()` equal to the value the coordinator records in plan pre-flight step 2 and so in brief A1 (the expected values are recorded there, not here) |
| AK-L2 | `sector_l1="Industrials"`, `sector_l2="Industrial Services"`, `sector="Industrial Services"` | Valid. With `sector="Industrials"`: refused at `identity.sector` |
| AK-L3 | `sector_l1="Industrials"`, `sector_l2="Media"` | Refused at `identity.sector_l2` |
| AK-L4 | `sector_l1=""`, `sector_l2="Media"` | Refused at `identity.sector_l2` |
| AK-L5 | `ticker="NBH"`, `listed_equity=false` | Valid (refused on main) |
| AK-L6 | `sponsors=["Harbour Peak Capital","Calder Partners"]`, `sponsor=""` | Valid; `sponsor_names()` returns both in order. With `sponsor` also set: refused at `identity.sponsor` |
| AK-L7 | Legacy file, `sponsor="Harbour Peak Capital"`, no `sponsors` | `sponsor_names() == ("Harbour Peak Capital",)`; dump has no `sponsors` key |
| AK-L8 | Launcher, `matchState: "unavailable"` | Level 1 lists exactly: Communications, Consumer Discretionary, Consumer Staples, Energy, Financials, Health Care, Industrials, Materials, Real Estate, Technology, Utilities |
| AK-L9 | Level 1 = Technology | Level 2 lists exactly: Software & Tech Services, Tech Hardware & Semiconductors |
| AK-L10 | Match returns `BL4471234`/`BBG00NB1TLB1` and `BL4471235`/`BBG00NB1TLB2`; the second is unticked | Request carries `loan_ids: [{"bloomberg_id":"BL4471234","figi":"BBG00NB1TLB1"}]` |
| AK-L11 | Equity ticker box | Present with the case kind Private; no checkbox on the page |
| AK-L12 | Summary approved, then Bloomberg ticker edited | Submit is refused as a changed summary |

## 2. RV Book v3 layout (D356, D382, D400, D401) — PRs B1a, B1b

The desk workbook has two sheets: `Loans` (date in B2, header on row 5, about 1,560 loans) and
`Index & Sector RV` (an Index Statistics block, view settings and a filter-dependent Group
Relative Value table).

### 2.1 Parser rules (`src/deploy_workflow/rv_book.py`)

| # | Rule |
|---|---|
| R1 | Detection: a sheet whose title, stripped and casefolded, is `loans`. Schema `loans_v3`, tab kind `loans` (`TAB_KIND_LOANS`). More than one such sheet: `MarketFileError`. |
| R2 | The header is found by the existing search (`_headers`, `:486-493`); no row number is assumed. |
| R3 | Required `Loans` headers: Company, Borrower Name, Bloomberg, FIGI, Ranking, Rating, Maturity and one of `PRICING_HEADERS`. `Sub-Sector` is not required. A missing required header refuses the book (`:748-750`). |
| R4 | D400. A `loans_v3` book states no date to the app. The banner rule (`_banner_date`, `:661-671`) is not applied to `Loans`: `workbook_as_of_date` is None and `date_source` is `read_time` unless the read carries a refresh stamp (§3A T-10). Cell B2, when it holds text or a date, is kept as written in the notice "Sheet label (Loans!B2): `<text>`" and used for nothing else. Legacy books keep their date rule. |
| R5 | On `Index & Sector RV` only index tables are kept (`_v2_headers(explicit_index=True)`, `:693-704`). The Group table is not read; the read carries the notice "Group Relative Value table not read: it depends on the sheet's filters". No index table: `MarketFileError`. |
| R6 | Every other sheet is ignored with a notice (`:738-745`). |
| R7 | D382. A workbook with `Universe` and no `Loans` is refused: "RV book uses the Universe layout, which is no longer read. Save it in the Loans layout." With both, `Loans` is read and `Universe` ignored with a notice. Never a fall-through to the legacy parser. |
| R8 | F6: `two_tab_v2` and `universe` stay in `SCHEMA_VERSIONS` and `TAB_KINDS` as stored labels with no producer. The schema cutover rule (`:794`) covers `loans_v3`. |
| R9 | D382. Legacy pre-v2 multi-tab workbooks are still read. |
| R10 | F13, D401. A `loans` row with a Loan Type is asset class `loan`, the rule the legacy issuer tab has (`live_market.py:436-437`). Where a `loans_v3` sheet has no `Currency` header the parser supplies `Currency` = `USD` on every `Loans` row and every Index Statistics row, and the read carries the notice "Currency: USD for every row (ruled for the whole book; the sheet has no Currency column)". There is no base-rate table. |

| Written header | Canonical | Kind |
|---|---|---|
| `Desk Sector` | `Desk Group` (**S-R2**: fills `sector_taxonomy`'s `desk_group`, `:62`) | text |
| `Market Value $bn` | `Market Value ($Bn)` (F7) | number |
| `Bucket` | new index column | text |
| `Base Rate`, `Moody's Bucket`, `BBG Key` | new row columns | text |
| `OID` | new row column | number |

`Industry` and `Sector` keep their `bloomberg_industry` namespace. The admin tab map is keyed by
tab title and does not apply to `Desk Sector` values; a v3 row with no `Industry` is
Unclassified (ruling Q-R2). The app does not read the Group table and adds no Coverage
calculation: comparisons use the ruled ones (coverage ruling §1.3, §1.5) and the Index
Statistics rows feed `IndexBenchmark` as today.

### 2.2 Every RV Book consumer

From the coordinator's inventory (`04-rv-consumers.md`), re-read at `8bd79fb4c`; the rows whose files changed since (`cpos_launch.py`, `live_market.py`, `live_builder.py`, `adapter.ts`) were re-read at `799803503`. "No change" names the test that shows it.

| Consumer | Under v3 and the extract |
|---|---|
| `sector_rv_refresh.py` | Header search §3.2; row-list contract §3.3; instructions to CP-0, CP-3, CP-6 §3.4. |
| `cpos_launch._sector_rv_check` (`:914`) | Builds the selection (§4) before the refresh and passes the row request. |
| `cpos_launch._apply_sector_rv` (`:963`) | Pins the two extract CSVs in place of a v3 workbook (§3.4). `_pages` needs no change: a `.csv` name is read as text pages (`model/handoff.py:791-800`), and `.csv` is a source suffix (`cpos_launch.py:445-455`). The refusal at `:986-995` is unchanged. |
| `cpos_launch._resume_sector_rv` (`:860`) | Verifies the extract files of a `/2` receipt and re-pins them; a `/1` receipt resumes as today (§3.4). |
| Receipt write (`cpos_launch.py:2025-2026`) | Writes `/2`. |
| `run_expectations._sector_rv_items` (`:882-943`) | Item ids unchanged. The `sector-rv-refreshed` and `sector-rv-replay-fixture` texts gain the selection line of §4.4. Pending, failed and refused items: no change, verified by the existing run-expectations tests. |
| `run_start/submissions.py` | `_rv_readiness` (`:968`, called at `:1007` and `:1757`) adds the selection preview for the banner; `:2067` inspection uses the header search; `:1961`, `:2996` (receipt present) and `:2827` (`refresh_rv=False`): no change, verified by the run-start RV tests. |
| `market_file.validate_rv_book_path` | No change (`.xlsx` only); verified by its tests; reused by §3A. |
| `preparation.MAX_CELLS` (150,000) | No change. About 1,560 × 32 = 49,920 cells; AK-R11. |
| `credit_snapshot.py` RV reads | Header search (§3.2). Issuer rows (`_market`, `_joined_rows`) read the selection CSV (§3.4). Peer rows and their market cells read the selection CSV's first ten peer rows, Mid computed (D384, D409, D410, §3.4A). |
| `market_match.py` | `eligible` (`:107`) gains `TAB_KIND_LOANS`; reply gains `loans` (§1.3) and the loans route (§4.3). |
| `rv_matching.py`, `bics_sectors.py` | No change; verified by `tests/test_market_match_answer_key.py` on a v3 fixture (AK-R10). |
| `sector_taxonomy.py` (`:33-64`) | No change; `Industry`/`Sector`/`Sub-Group` as written, `Desk Sector` as desk group; AK-R2. |
| `react_frontend/market.py` | Stores and reloads `loans_v3`/`loans`; a v2 store still loads (R8, AK-R9). The schedule's tables, the refresh stamp on a read and the retention rule: §3A. |
| `coverage_market.py` | Reads Rating, Ranking, Loan Type, Size with its header unit, Maturity, Mid YTM, Mid 3Y DM (`:192-288`), all present through the aliases; `Ratings` splits on ` / ` (`:138-151`). Helpers move in B2.1. Verified by `tests/test_coverage_market.py` on the v3 fixture. |
| `market_history.py` | A v3 snapshot is stored; v2 history stays readable (matching is by FIGI or Bloomberg id). The dated source `refresh_time`, the day's snapshot and its time label: §3A T-11. |
| `coverage_portfolios.py`, `coverage_engine/profiles.py` | No change (they import `rv_book.is_error` and `number_in_bounds` only); verified by their tests. |
| `coverage_engine/live_market.py` | R10 at `:436-437`. `currency` is `USD` through R10 (`:334`); `assetClass` is None without that column (`:335`). #572, now merged, changed only `portfolio_data` in this file (`:487-505`), which reads no sheet layout; the cited lines are as at `8bd79fb4c`. |
| `coverage_engine/analytics.py` | Bid–Ask: `Bid` and `Ask` are v3 columns; no change (AK-R12). `D-13`: seniority, tenor, rating, measure and, through R10, currency are present; no change. F14. |
| `coverage_engine/query_engine.py` | Emits `tabKind: "loans"` (`:742`); size currency from the `Size ($Mn)` header (`_size_currency`, `:744`) is USD as today. |
| `coverage_engine/service_projections.py` | Trace source reads `RV Book · Loans · row <line>` (`:151`); history points unchanged. |
| `coverage_engine/{live_builder,service,snapshot_store}.py` | No RV layout dependency found; verified by their tests on the v3 fixture. |
| `src/deploy_workflow/coverage_vocabulary.py` (`:390`) | The new row columns join it in the PR that adds them to the parser: `tests/test_coverage_vocabulary.py:236-241` requires every `rv_book._ROW_COLUMNS` header, with the numbers equal to `_NUMERIC` (so `OID` is a number there). |
| Workbench status (`workbench/ScopeBar.tsx:226-228`) and meta (`coverage_engine/service.py:222-240`) | Gain the refresh time, the read time and the stale state (§3A T-12). `Coverage.tsx` is a wrapper and is not edited. |
| Workbench RV views (`workbench/RvHistoryPanel.tsx`, `ScatterAndCurveView.tsx`, `MonitorMoversCard.tsx:121`) | They read the reply, not the sheet. `dateSource` (`workbenchTypes.ts:362`) gains `refresh_time` (§3A T-11); otherwise no change, verified by the Workbench tests (`workbench/*.test.tsx`). The bento, its answer keys and `coverage/rvReply*` are deleted on main. |
| `libraryTable/adapter.ts` (`:154-162`) | No change: it compares `sectorReason` with `rv_matching.NO_ROW` ("no RV book row", `rv_matching.py:42`), which is unchanged; verified by `runSector.key.test.tsx` and `adapter.key.test.ts`. |

The v2 answer keys (`tests/test_rv_book_v2_answer_key.py` and the v2 fixtures in
`test_market_history_answer_key.py`, `test_market_match_answer_key.py`,
`test_market_match_sector_limit.py`, `test_pr458_low_findings.py`) are retired or ported on the
coordinator's written instruction: v2 parse cases become refusal cases, consumer fixtures swap
constants only.

An order every plan split keeps: the two consumer lines a `Loans` book needs,
`market_match.py:107` (`eligible`) and `live_market.py:436-437` (R10's asset class), land in the
PR that lands R7's refusal or before it, never after. No merged revision refuses the two-tab
layout while it reads a `Loans` book's loans with no asset class (AK-R13).

### 2.3 Answer key

Fixture `rv_v3_min.xlsx`, built in the test from literals: `Loans` with `Date` in A2 and
`2026-12-04` in B2, header on row 5 in the owner's column order, three loans on rows 6–8;
`Index & Sector RV` with a 4-row Index Statistics block and a Group table below it.

| ID | Example | Expected |
|---|---|---|
| AK-R1 | Parse the fixture | `schema_version == "loans_v3"`; one row tab `Loans`, kind `loans`, 3 rows, first `line == 6`; `workbook_as_of_date is None`, `date_source == "read_time"`; the notices include "Sheet label (Loans!B2): 2026-12-04" |
| AK-R2 | Row 6: `Ratings` `B2 / B`, `Size ($Mn)` `1,000`, `Base Rate` `SOFR`, `OID` `99.5`, `Desk Sector` `Industrials`, `BBG Key` `BL4471234` | Under `Rating`, `Size` (Decimal 1000), `Base Rate`, `OID` (Decimal 99.5), `Desk Group`, `BBG Key`, as written |
| AK-R3 | Index rows Ba `I38940US`, Ba/B, B, Caa; `Market Value $bn` 412.6; `3Y DM` 318 | One index block, 4 rows; row 1 `Index ID == "I38940US"`, `Bucket == "Ba"`, `Market Value ($Bn) == 412.6`, `3Y DM == 318` |
| AK-R4 | Group table on the same sheet | `sector_averages == ()` for every tab; R5's notice once |
| AK-R5 | Header moved to row 9 | Same rows; first `line` is 10 |
| AK-R6 | Workbook with `Universe` only | `MarketFileError` with R7's text |
| AK-R7 | `Loans` without a `FIGI` header | `MarketFileError` naming `FIGI` |
| AK-R8 | Legacy fixture of `tests/test_rv_book_answer_key.py` | Unchanged; `schema_version == "legacy_multitab_v1"` |
| AK-R9 | Store row with `schema_version='two_tab_v2'`, `tab_kind='universe'` | Loads without `MarketStoreCorrupt`; the next v3 read replaces it with no carried-forward rows |
| AK-R10 | Launcher match for a borrower on the fixture | `matchState: "unique"`; `loans` has that borrower's rows |
| AK-R11 | A `Loans` sheet of 1,560 rows × 32 columns built in the test | Parsed; 1,560 rows; no cell-cap refusal |
| AK-R12 | Row 6 Bid `99.25`, Ask `99.75` | `bid_ask_spread` equals 0.5 |
| AK-R13 | Row 6, Loan Type `TLB`, no `Asset Class` and no `Currency` header; then two stored snapshots of row 6 with Bid `99.25` and `99.75` | Recommendation instrument is a loan (None on main for a non-legacy tab); the row's `Currency` is `USD` and R10's notice appears once; `stored_delta` for Bid is `0.50` with currency `USD`, not "Currency missing or mismatched between snapshots" |

## 3. Per-run selective refresh (D358, D378, D382, D383, D384) — PRs B3a–B3d

### 3.1 What is seen, and scope

| Item | Rule |
|---|---|
| Run start banner (`start/SectorRvBanner.tsx`) | Formula-bearing v3 workbook: "Refresh runs on Submit for `<n>` issuer loans, `<m>` peer loans and the index rows. The rest of the book is not refreshed." |
| Review summary; run record | The selection (§4.4); rows requested, Bloomberg cells requested and cells the refresher reports. |
| D382 scope | Selective refresh applies to v3 workbooks. A legacy formula-bearing workbook is not refreshed per run: its receipt is `failed` with "legacy layout: a whole-book refresh is not run. Save the book in the Loans layout", and its stale values are withheld by the failed path (`owners/cpos_launch.py:983-995`). Legacy static replays behave as today. |
| D378 input | The refresher is handed the workbook unchanged plus a row list; the app builds no reduced workbook. The bound rests on the Work PC command honouring the list, which the app checks afterwards (§3.3) and the owner witnesses (§3.6). |

### 3.2 Header search (fixes F1, F10)

`sector_rv_refresh.first_rows` (`:491-505`) is replaced by one helper returning, per sheet, the
first row in sheet order whose cells `market_index` accepts or `repeat_refusal` refuses.
`_rv_header_rows`, `_refused_sheets`, `_known_not_rv` (`:508-521`, `:636-648`) and Credit
Snapshot (`credit_snapshot.py:3137`, `:3156-3158` and `market_sheet`'s start row, `:3241-3246`) use it. A header on
row 1 gives today's answer. A code fix: it starts with a test that fails on main for a row-5
header. A run started before this fix with a Loans-layout workbook in its sources is refused on
resume by the existing check (`cpos_launch.py:898-902`): its receipt does not name the workbook.

### 3.3 Refresher contract (`sector_rv_refresh.py`)

| Part | Rule |
|---|---|
| Request | `RefreshRequest` (`:164-171`) gains `scope` (`"rows"`, `"market"` or `"book"`), `rows` (sheet title to 1-based row numbers), `columns` (sheet title to 1-based column numbers; absent means every column of the listed rows) and `bdp_cells`: the count of Bloomberg formula cells (`BLOOMBERG_FORMULA_RX`, `:68`; shared formulas counted per cell) inside the request, or in the whole book for `"book"`. A run always sends `"rows"` with no columns. `"market"` and `"book"` are built only by §3A. |
| Rows requested | The issuer's loans, the peer loans of §4 and the Index Statistics rows; never more than `len(issuer loans) + 30 + len(index rows)`. |
| Command line | `WorkPcCommandRefresher.refresh` (`:297-336`) adds `--rows <path>` for scopes `"rows"` and `"market"`: a JSON file the app writes in the staging folder it created, `{"schema":"sector-rv-rows/1","scope":"rows","sheets":[{"sheet":"Loans","rows":[...]},{"sheet":"Index & Sector RV","rows":[...]}],"bdp_cells":<n>}`. Under `"market"` a sheet entry may also carry `"columns":[...]`. `"book"` passes no file. |
| Trust boundary (D383) | Nothing read from a workbook reaches the argument list: `argv` gains only `--rows` and a path inside the app's own staging folder. Sheet titles travel as JSON strings inside the file. Row and column numbers are integers from the parser, rows from 1 to 1,048,576 and columns from 1 to 16,384. `shell=False` stays. |
| Reply | The command's JSON (`_parse_command_output`, `:339-382`) carries `bdp_cells_refreshed`, a non-negative integer. Missing or not an integer: failed receipt, "refresher did not report its Bloomberg cell count". Greater than `bdp_cells`: "refresher refreshed more Bloomberg cells than requested". |
| Check: requested cells | Every Bloomberg formula cell in the request has a cached value; a fatal token fails the receipt; a benign gap is listed in `unresolved_cells` (today's rules of `_verify_output_content` and `_scan_refreshed_spans`, `:719-817`, on the requested cells and the header rows). |
| Check: outside the request | Every Bloomberg formula cell outside the requested rows, and under `"market"` outside the requested columns, holds the cached value it had in the input. Any difference: failed, "refresher changed Bloomberg cells outside the request". Tokens there are not scanned. |
| Check: at least one value | "no market data values resolved" (`:815-816`) counts requested cells only. |
| Receipt | Schema `sector-rv-refresh/2` adds per workbook `rows_requested`, `bdp_cells_requested`, `bdp_cells_refreshed`, `selection` (§4.4) and `extract` (`selection_sha256`, `index_sha256`). `load_receipt_document` (`:1108-1131`) still reads `/1`, so an existing run folder resumes; no historical run folder is rewritten. |

### 3.4 What the run pins and the modules read

For a v3 workbook whose receipt is `refreshed` or `replay_fixture`, `_apply_sector_rv` removes
the workbook's key from the pinned sources and covers and adds two (F11):
`<stem>.rv-selection.csv` and `<stem>.rv-index.csv`, each pinned at `inputs/<sha256>` with its
sha256, cover pages from `_pages`. A name that clashes with another pinned source refuses the
launch. The refreshed workbook is not kept in the run folder. `failed` withholds the workbook as
today. `not_applicable` (prepared offline, no refresh) is unchanged: the workbook stays pinned
and a later live resume is refused (`cpos_launch.py:847-851`).

| Part | Rule |
|---|---|
| Selection CSV | The `Loans` header as written, preceded by `RV Role` (`issuer`, `peer`, `added` or `picked`) and `RV Source` (`Loans!<row>`); then the issuer's rows and the peer rows in selection order. Values are the workbook's cached values as written: no rounding, no unit change, a missing cell stays empty, an error token stays the token. |
| Index CSV | The Index Statistics header and rows as written. |
| Hashes | The receipt holds the original workbook's, the refreshed workbook's and both CSVs' sha256. Excel stays an input format; a CSV is not a generated workbook. |
| Resume | For a `/2` receipt `_resume_sector_rv` verifies both extract files against the receipt (missing or changed: the existing tamper refusals, naming the extract) and re-pins them. The selection is read from the receipt, never recomputed. |
| Instructions | To CP-0, CP-3 and CP-6 (`TOLD`, `:45`; `_refreshed_instruction`, `:949-973`; `_replay_instruction`, `:985-991`): name the extract, the counts of issuer and peer rows, the ladder step (§4) and that rows outside the selection were not refreshed and are not supplied. D400: the receipt's `refreshed_at` is the extract's time; B2 is cited as no date. |
| Credit Snapshot, issuer rows | The issuer's own rows (`_market`, `_joined_rows`) are read from the selection CSV: a row label is the extract's record number, the trace names the extract and its sha256, and `RV Source` on that line gives the workbook row. Peer rows: §3.4A. |

### 3.4A Credit Snapshot peer rows (D384, D409, D410, D413) — PR B3d

D384 replaces D380. The peer rows of "Peers and relative value" are the run's RV peer loans, the
first ten in selection order (D410), not CP-1C's or CP-DR's named peers (F12), which move to a
block of their own. This amends CS-R10, for these rows CS-R11, and for the peer Mid the "nothing
is computed on the Snapshot" lines (`docs/rulings/2026-12-03-credit-snapshot-redesign.md:197`,
`:300`; ruling §3, the ninth exception). The full selected set, up to 30 loans, is drawn
on no report page: it is available only on the run's Evidence page and in the trace drawer,
which already draw source material (D413). No delivery exception is added. Read at
`799803503` (F19), those two surfaces list the extract as a file and do not draw its rows. The
owner answered with D421: the run's Evidence page gains a download link for the pinned extract
(the file as saved; its rows are not drawn in the app), implemented in B3.2 (PR B3b) in
`web/src/pages/connected/report/EvidenceSources.tsx` and
`src/deploy_workflow/credit_os/evidence.py`. The trace drawer is unchanged. Answer key AK-F16
(§3.4 table).

| Part | Rule |
|---|---|
| Selection extract | A pinned source whose header row holds `RV Role` and `RV Source`. `market_sheet` (`credit_snapshot.py:3236-3262`) keeps, beside the nine `MARKET_COLUMNS`, the cells of `RV Role`, `Ratings`, `Bid`, `Ask`, `Δ1M`, `ΔYTD`, `Mid 3Y DM` and `Mid` when the header has them (folded as `market_index` folds; `Δ 1M` reads as `Δ1M`). `_market` still copies the nine columns only. |
| `_Run.rv_peers()`, new | None when the run pins no selection extract. Otherwise its rows whose `RV Role` is `peer`, `added` or `picked`, in extract order, which is selection order: added loans first, then the rule's order (§4.2 step 7, §4.3). |
| `_named_peers` (`:1547-1575`) | With `rv_peers()` not None it returns the first ten of those rows (D410; one named constant), one peer per loan: the name is `Company` as written, else `Borrower Name`; the trace is the extract line (`_At(RV_MODULE, sheet.section, row.line)`). With None, main's behaviour, unchanged, and no Valuation peers block, so a run folder with a `/1` receipt delivers as before. |
| `_peers` (`:1481-1490`) | "Peer `<n>`", "Peer issuer" from that list. When the extract holds more than ten peer rows, one further `computed` cell, row "Shown": "10 of `<n>` relative value peer loans; the full set is on the run's Evidence page". An extract with no peer row gives the one gap line "no relative value peers selected". |
| `_peer_market` (`:1527-1544`) | For RV peer `<n>`: FIGI from `FIGI` (when `pe.FIGI` matches), Ratings from `Ratings`, Margin from `Margin`, 1M change from `Δ1M`, YTD change from `ΔYTD`, 3Y DM from `Mid 3Y DM`. A cell holding text that is not an error token (`pe.TOKEN`) is `mk.copied` at the extract line, as written. An empty cell, a token or an absent column stays `mk.analyst`, never 0. `_PEER_GAPS` and the issuer's joined rows (`_joined_instrument_cells`) are unchanged. |
| Mid (D409) | One pure function, the only place this arithmetic is written. A `Mid` cell the extract states as a number is copied as written: a written figure is never replaced. Otherwise, when `Bid` and `Ask` of the same line are both plain decimal numbers, Mid is `(Bid + Ask) / 2` in exact `Decimal`, not rounded, written as plain decimal text with no exponent and no trailing zeros; the cell is `computed`, traced to the extract line, with `basis` "Bid `<as written>`; Ask `<as written>`" so `Sources` lists both (`_Maker.computed`, `:858-859`, takes no location or basis, so the cell is built as `copied` builds its computed variant, `:837-840`). Either operand empty, a token or not a number: `mk.analyst`, never 0 and never one side alone. Peer rows only: the index row and the issuer's instrument rows keep main's cells (ruling Q-S4). The test includes a `hypothesis` property: `2 × Mid == Bid + Ask`. |
| Valuation peers (D410), new block | Drawn only when `rv_peers()` is not None. Main's named-peer list, unchanged: CP-1C T4.1 `Entity Name`, then CP-DR TDR.4 `name`, names not merged, each `mk.copied` at its register line as "Valuation peer `<n>`", "Peer issuer", with main's gap line for a table that cannot be read. Neither module in the run: the block is not drawn. It holds no market cell and no gap column (ruling Q-V2). |
| Writers | The peers table (`credit_snapshot_workbook._peers`, `:2208-2235`; `credit_snapshot_formulas._peer_rows`, `:1418-1430`) takes its rows from the Peers block as today; a copied or computed cell in a market column keeps that kind's look and its `Sources` line. The Valuation peers block is drawn directly below that table, a title row and one row per name (**S-V2**; its cells are fixed in the brief from plan pre-flight step 9), and nothing else on the sheet moves. A presentation change: fidelity check in `VERIFICATION.md`. |

Fixture: a finished run whose pinned sources hold `Desk RV.rv-selection.csv`, built in the test
from literals: line 1 the header of §3.4, lines 2–3 `issuer`, line 4 `added`, lines 5–6 `peer`.

| ID | Example | Expected |
|---|---|---|
| AK-S1 | Line 4: Company `Fir Group`, FIGI `BBG00FRGTLB1`, Ratings `B2 / B`, Margin `375`, Bid `99`, Ask `99.5`, Δ1M `-0.25`, ΔYTD `1.5`, Mid 3Y DM `352` | "Peer 1", "Peer issuer" is `Fir Group`; FIGI, Ratings, Margin, 1M change, YTD change and 3Y DM are copied cells holding exactly those texts, traced to the extract's line 4; Mid is a computed cell `99.25`, traced to line 4, whose `Sources` line names Bid `99` and Ask `99.5`; three peer rows, in extract order |
| AK-S2 | The same run with a CP-1C handoff whose T4.1 names `Hexagon plc` | "Valuation peer 1" is `Hexagon plc`, copied and traced to T4.1's line; no cell of Peers or Peers and relative value holds `Hexagon plc` |
| AK-S3 | Line 5: Δ1M empty, Mid 3Y DM `#N/A N/A`, Bid `98.5`, Ask empty. Line 6: Bid `99.25`, Ask `99.75` | "Peer 2" 1M change, 3Y DM and Mid are analyst cells; none holds `0` or `98.5`. "Peer 3" Mid is computed `99.5` |
| AK-S4 | A run folder with a `sector-rv-refresh/1` receipt, no extract, and CP-1C T4.1 peers | The cells of both blocks equal main's for that folder; no Valuation peers block |
| AK-S5 | An extract with `issuer` lines only | Peers is the one gap line "no relative value peers selected"; no "Peer" row |
| AK-S6 | An extract with 12 peer lines (lines 4–15) | "Peer 1" to "Peer 10" are lines 4–13 in order; no "Peer 11"; the Shown cell reads "10 of 12 relative value peer loans; the full set is on the run's Evidence page" |

### 3.5 Coverage starts no refresh

A repository rule test asserts: no module under `react_frontend/coverage_engine/`, nor
`market.py`, `market_history.py`, `coverage_market.py`, imports `subprocess` or names
`default_refresher`, `prepare_sources`, `refresh_workbook` or `WorkPcCommandRefresher`;
`react_frontend/market_refresh.py` (§3A) is the only module of `react_frontend/` that does, and
the only place a `"market"` or `"book"` scope is built; its run entry is referenced only by
`Desk._run`, so no request can start a refresh; `react_frontend/market_writeback.py` is imported
only by `market_refresh.py`. `react_frontend/__init__.py:1328` keeps calling
`is_refresh_configured` only. The existing workbook-writer rule
(`test_only_allowed_modules_write_workbooks`, `tests/test_repo_rules.py:305-314`) scans
`tracked("src", "apps")` only and would not see the two new modules: the rule test extends that
scan to `react_frontend/`, where no module may be a workbook writer (T-9 moves bytes only).

### 3.6 Offline proof and Work PC acceptance

| Offline, in this repository | Work PC, owner (`docs/TODO.md` item 26) |
|---|---|
| Fake refresher (`SectorRvRefresher`, `:260-261`) honouring and violating the row list; every rule of §3.3; receipts `/1` and `/2`; the extract's bytes; resume | Two witnessed authenticated refreshes of the maintained book with a row list, and one controlled failure |
| `--rows` in the command line built for a v3 workbook; no workbook text in `argv` | Bloomberg usage rises by about `bdp_cells_requested`, not by the whole book |
| Scope label on every such test: deterministic, synthetic workbook | Whether Excel requests every BDP cell on open regardless of the list |

### 3.7 Answer key

Fixture `rv_v3_formulas.xlsx`: `Loans` header row 5, 40 loans on rows 6–45, each with 12
Bloomberg formula cells (the 11 market columns of §3A T-5 and `Size ($Mn)`); 4 index rows each
with 11. Issuer loans rows 6–7; peers rows 10, 14, 21.

| ID | Example | Expected |
|---|---|---|
| AK-F1 | Build the request | `scope == "rows"`; `rows == {"Loans": (6,7,10,14,21), "Index & Sector RV": (<the 4 index rows>)}`; `bdp_cells == 5×12 + 4×11 == 104` |
| AK-F2 | Command line for that request; then with the index sheet titled `Index --output x` | Contains `--rows`; the rows file equals AK-F1. The title is in the rows file only, in no `argv` item |
| AK-F3 | Fake refreshes exactly the request, replies `bdp_cells_refreshed: 104` | Receipt `refreshed`, `rows_requested == 9`, `bdp_cells_requested == 104`, `bdp_cells_refreshed == 104` |
| AK-F4 | Fake also changes a Bloomberg cell's cached value on row 30 | `failed`, "refresher changed Bloomberg cells outside the request"; nothing pinned |
| AK-F5 | Reply `bdp_cells_refreshed: 480` | `failed`, "refresher refreshed more Bloomberg cells than requested" |
| AK-F6 | Reply without the field | `failed`, "refresher did not report its Bloomberg cell count" |
| AK-F7 | Row 30 holds `#N/A Requesting Data...` in input and output | Not a failure |
| AK-F8 | Pinned sources after AK-F3 for `Desk RV.xlsx` | No `Desk RV.xlsx` key; keys `Desk RV.rv-selection.csv` and `Desk RV.rv-index.csv`, each at `inputs/<its sha256>`. Selection CSV: 6 lines, rows 6, 7 (`issuer`), 10, 14, 21 (`peer`), `RV Source` `Loans!6` … `Loans!21`, each cell equal to the refreshed workbook's cached text |
| AK-F9 | Sheet with a `Date` banner on row 2 and the RV header on row 5 | `inspect_sources` reports an RV sheet with header row 5 (fails on main); a row-1 header still reports 1 |
| AK-F10 | Legacy formula-bearing workbook | `failed` with D382's text; the refresher is not called |
| AK-F11 | Run folder with a `sector-rv-refresh/1` receipt | Resumes; the receipt file is not rewritten |
| AK-F12 | Rule test of §3.5 | Passes on the branch |
| AK-F13 | Resume of AK-F8's folder; then with one byte of the selection CSV changed | First: the same two keys pinned, the refresher not called, selection equal to the receipt's. Second: launch refused naming the extract |
| AK-F14 | Static v3 workbook (no formulas) | Receipt `replay_fixture`; the two CSVs pinned as in AK-F8; the refresher not called |
| AK-F15 | Run expectations for AK-F3 | Item `sector-rv-refreshed` states "2 issuer loans; 3 peer loans" and the step |
| AK-F16 | The run of AK-F8 with a pinned extract; the same run's Evidence page; a run with no extract | The run's Evidence page offers exactly one download link for the extract; the downloaded bytes' sha256 equals the sha256 the receipt and the pin record for the file; the rows are not drawn. A run with no extract offers none (D421) |

## 3A. Scheduled whole-book refresh (schedule ruling, D386, D388, D389, D399, D406, D408, D411, D412) — PRs B4a–B4d

The schedule ruling replaces D368's once a day: four times a day the app refreshes the Admin's
RV Book and writes the values back into that file (D399), or holds them in its own store when
the file is open in Excel (D406). A run's selective refresh (§3) continues beside it. Nothing
else refreshes the whole book.

| # | Rule |
|---|---|
| T-1 Setting | Admin console, Market file settings (`MarketFileSettings.tsx`): "Scheduled Bloomberg refresh", on or off. The four times are fixed, not settings. Admin action `{"action":"scheduled_refresh","enabled":<bool>}` to `POST /connected/admin/market` (`market.py:261-284`), Admin only (`:300-301`), stored in a new single-row table of `_engine/market.sqlite`; the four-key options body (`parse_options`, `:126-147`) is unchanged. Off by default. Switching it on sets `retain_history = 1` in the same transaction (D388; the flag is off by default and read when a book is stored, `:1880-1885`, `:2753-2755`); while it is on, switching retention off is refused: "Switch the scheduled refresh off first." Purge stays an Admin action. |
| T-2 Days (D389) | A scheduled day is a Europe/London calendar date that is Monday to Friday and not in the US holiday list. The list is a table of dates with names, replaced whole by `{"action":"refresh_holidays","days":[{"day":"YYYY-MM-DD","name":"<text>"}]}` (Admin only; at most 200 entries). It ships with SIFMA's published full-close dates for 2026 and 2027, fetched by the coordinator into the brief; none is written from memory. UK bank holidays are not in it, so they run. When the list holds no date on or after today the status says "US holiday list ends `<date>`: the schedule runs every weekday until it is updated". |
| T-3 Clock | `zoneinfo.ZoneInfo("Europe/London")` applied to the app's UTC clock, so the slots follow GMT and BST; the host's zone is not used. F17: `tzdata` becomes a declared dependency (already locked). If the zone cannot be loaded nothing runs and the status says "Europe/London time zone data is not available"; there is no fallback to host time or UTC. |
| T-4 Slots and windows | Slots 09:00, 13:00, 17:00, 21:00. A slot's window runs from its time to the next slot's time; the 21:00 window ends at 24:00 (D411). The slot due is the one whose window holds the London time now, on a scheduled day, with no attempt row for (London date, slot). So a start at 14:10 runs the 13:00 slot once, a start at 08:00 runs nothing until 09:00, and a slot whose window has passed is never made up. An attempt's date is its slot's London date, also when it finishes after midnight. |
| T-5 Scope (D386, D411, D412) | `scope="book"`, every Bloomberg cell, for the day's first refresh that runs: no attempt row of that London date exists. Every later slot that day is `scope="market"`, whatever became of the first (written, store-only, failed or interrupted; D412): every data row of `Loans`, restricted to the columns whose canonical header is Bid, Ask, Δ1D, Δ1W, Δ1M, Δ3M, Δ6M, Δ1YR, ΔYTD, Mid YTM or Mid 3Y DM (one named constant), plus every Index Statistics row with all its columns (S-D5: index figures are market data). So on an ordinary day 09:00 is `book` and the other slots `market` (D386), with §3.3's outside-the-request check proving the static columns unchanged; when 09:00 was missed, or ended `not run` (T-6), the day's first slot that runs is `book` (D411). There is no second `book` refresh in a day. The static fields Coverage shows after a `market` refresh: T-10. The split is confirmed on the Work PC. |
| T-6 Can run; the open book (D406) | Enabled; market reads enabled with a path (`Options`); the command configured (`is_refresh_configured`); the file is a `loans_v3` book holding Bloomberg formulas and no external-link part (`xl/externalLinks/`: a save made from the staging folder could rewrite such links). Otherwise no attempt row is written, nothing is invoked and the status gives the reason. The book is open when `~$<file name>` lies beside it or opening it for update is refused. That check invokes nothing and writes no attempt row; it is made on the first pass on which the slot is due and then on the first pass at or after each 10-minute mark from the slot's time. Closed: the slot runs (T-7 to T-10). Open before the window's last mark (12:50, 16:50, 20:50, 23:50): the slot waits, `waiting_reason` "RV Book is open in Excel; next check `<HH:MM>`". Open at or after the last mark: the slot runs **store-only**: T-7 and T-8 on the file's last saved bytes, no T-9, then T-10 (ruling Q-D8). If those bytes cannot be read, no attempt row is written and the slot ends `not run` with that reason. |
| T-7 Once per slot | The attempt row (primary key: London date and slot; status `started`) is inserted and committed under `BEGIN IMMEDIATE` before the command is invoked. A second process, a restart, a clock set back or an off-and-on finds the row and invokes nothing. A row left `started` by a crash is shown as `interrupted`. A failed or interrupted slot is not retried, because it may have used Bloomberg; the next slot is the retry. |
| T-8 What runs | New `react_frontend/market_refresh.py`, on its own thread, entered from the desk's worker loop (`Desk._run`, every 10 s, `:2796-2815`): reads the Admin file's bytes (`validate_rv_book_path`, the xlsx bounds) and calls `sector_rv_refresh.refresh_workbook` with T-5's scope, `run_id="sched-<London date>-<HHMM>"`, `as_of=<London date>`, the same command (`default_refresher`) and its own timeout (S-D2). The command is handed a staged copy and never opens the desk's file (`sector_rv_refresh.py:873-878`). Verification: main's whole-book rules (`_verify_output_content`) plus §3.3's reply and outside-the-request rules. |
| T-9 Write-back (D399) | New `react_frontend/market_writeback.py`, the only code that writes the desk's file. In order: (1) same workbook: the output has the input's sheet titles in order, and every formula cell's formula text and every non-formula cell's value equal the input's; (2) the desk's file still has the sha256 read in T-8, else `failed`, "RV Book was saved during the refresh; the desk's save is kept"; (3) the bytes about to be replaced are saved as `_engine/market-refresh/previous.xlsx` (one kept; links refused as `_refuse_links`, `:1304`); (4) the command's output bytes, never re-serialised, are written to a new file in the desk file's folder (`O_EXCL`, as `run_inputs.py:542`) and moved over the desk's file with `os.replace`; a refusal removes the new file; when T-6's check then finds the book open the attempt ends store-only, "RV Book was opened during the refresh; the desk's file was not updated" (D406 as read in ruling Q-D10), otherwise it is `failed`, "RV Book could not be replaced; the desk's file is unchanged"; (5) the desk's file is read back and its sha256 must equal the output's, else `previous.xlsx` is put back the same way and the attempt is `failed`. Any failure leaves the desk's file byte-identical to before the attempt and stores nothing. On success the attempt is `refreshed` and records `written_sha256`. A store-only attempt is `refreshed` with no `written_sha256` and `desk_file` `open`; the desk's file is byte-identical to before it. |
| T-10 What is stored (D400, D406, D412) | After a successful write-back, or a store-only refresh, the job stores the book parsed from the command's output bytes, as a read of the Admin path through the read protocol's commit (`_commit_read`, `:2703-2734`), carrying a refresh stamp: the attempt's London date, UTC finish time, slot. A stamped read has `workbook_as_of_date` = that date and the new `date_source` `refresh_time` (F16), a third `rv_book.DATE_SOURCES` label (`rv_book.py:44-46`) which the store validates on load (`market.py:1060`). Static fields (D412): a `market` refresh's output carries the desk file's static cells, which a store-only or failed `book` refresh never reached, so Coverage takes them from the store. **S-D6:** "static fields" are the cells a full-field refresh refreshes, the Bloomberg formula cells outside T-5's market columns; a value the desk typed has no source but the desk's file. At each successful `book` refresh, written or store-only, the store keeps the value of each such cell of every `Loans` row, by the row's FIGI, else its Bloomberg id, and by canonical header, with that refresh's stamp: one set, replaced whole by the next `book` success, unchanged by a failure, a `market` refresh or a desk save, and dropped when the Admin path changes; an id two rows carry is not kept. Before a `market` commit, each cell of the parsed `Loans` rows that is outside the market columns and holds a Bloomberg formula in the output takes the kept value for its row and header. Everything else stays as read: the market columns, the Index Statistics rows, a typed cell, and a row or header the kept set does not hold. The read carries the notice "Static fields: full-field refresh of `<d Mon HH:MM>` UK time", followed, when `Loans` rows are not in the kept set, by "; loans not in it, read from the desk's file: `<n>`"; with no kept set it is "No full-field refresh is stored: static fields are the desk file's". An interval read (`_read_book`, `:2657-2670`) hashes the bytes it parses. Equal to the latest `refreshed` attempt's `written_sha256`, or to its `original_sha256` when it was store-only: the desk has not saved since, so the stored refreshed book is kept with its stamp, not replaced by a parse of the file (which main's interval read would do, `:2633-2655`, `:2729-2732`), and its read time advances so `_file_stale` (`:1173-1181`) does not call it stale. Any other bytes are the desk's own save: stored undated and as read, as R4. The re-read interval (`:141`, `:2645-2655`) is unchanged. |
| T-11 History (D388, D408) | `record_snapshot` (`market_history.py:224-266`) takes the stamp: the day is the attempt's London date, the source `refresh_time`, `read_at` the actual finish time, and a new nullable `rv_snapshots.refresh_slot` the slot. Only the job's own commit passes a stamp; a store-only refresh counts as a success. The day's snapshot is the successful refresh of the slot that comes first in the order 17:00, 21:00, 13:00, 09:00: the 17:00 slot's refresh whenever in its window it ran (history ruling), else the nearest at or after 17:00, else the latest before it (D408; a slot starts inside its window, so slot order is start order). So a success replaces the day's snapshot, and its time label even when the values are equal, exactly when its slot comes earlier in that order than the stored snapshot's. A `read_time` snapshot never replaces a dated one (the clause at `:251` names `workbook_cell` only and is widened to both dated sources); "never backfilled before a later dated snapshot" (`:246-247`, `:252-253`) is unchanged. Every value read from a `refresh_time` snapshot carries its time: the trace drawer shows "refreshed `<HH:MM>` UK time" (with the date when it finished after midnight), and a point or delta resting on a slot other than 17:00 has the badge "Not the 17:00 refresh: refreshed `<HH:MM>` UK time". |
| T-12 Record, failure, display | Attempt row: London date, slot, scope, `started_at`, `finished_at`, status (`started`, `refreshed`, `failed`), `desk_file` (`written`, `open`), reason (`sanitize_text`), original, snapshot and written sha256, Bloomberg cells requested and refreshed, unresolved count, adapter name. The latest 400 rows are kept. The admin status (`_rv_admin_status`, `:1256-1301`) gains `scheduled_refresh`: `enabled`, `can_run`, `waiting_reason`, today's four slots each with its state (`upcoming`, `waiting`, `refreshed`, `stored only`, `failed`, `interrupted`, `not run`, `skipped: <holiday name or weekend>`), the latest 20 attempts, the holiday list and the sheet label of R4. One log line per attempt. A failure changes no stored book or history row. The Workbench's RV Book status (`workbench/ScopeBar.tsx:226-228`, F15) reads "RV Book · refreshed `<d Mon HH:MM>` UK time · read `<time>`" for every role, the refresh part left out for an undated read, " · stale" added while the desk calls the stored book stale (`Snapshot.stale`, `market.py:98`), and "RV Book not loaded" with no book, as today. `GET /connected/coverage/meta` (`coverage_engine/service.py:222-240`) gains `rvBook` (`readAt`, `refreshedAt`, `stale`) and, for Admin accounts only (`principal.account.profile_type`), `scheduledRefresh` (`status`, `slot`, `date`). `readAt` and `refreshedAt` are held in the snapshot payload beside `rvLoaded` (`live_builder.py:651`; a stored read changes the snapshot key, `:211`); `stale` and `scheduledRefresh` are read from the desk when the request is answered, because a failed slot or a lapsed interval stores no book and so makes no new Coverage revision. If the desk cannot be read there (`CoverageService` holds none; the desk is `LiveDeps.market_desk`, `live_builder.py:40-46`), both are held in the payload as well and the snapshot key (`:209-222`) gains the desk's stale flag and the latest attempt's London date, slot and status, so that such a slot or lapse does make a new revision; `scheduledRefresh` is still removed for a non-Admin when the reply is built (plan §2 step 4 records which applies). The legacy market reply (`coverage_market.market_reply`, `:524-579`, still served at `/connected/coverage`) has no page reading it at this base and is not changed. An Admin whose latest slot is `failed` or `interrupted` sees the mark "Scheduled refresh failed `<slot>`", and one whose latest slot is `stored only` the mark "RV Book was open in Excel at `<slot>`: Coverage is refreshed, the desk's file is not", each linking to Market file settings. That mark and the status entry are D406's notice to the Admin; no message leaves the app (ruling Q-D9). |

**S-D2:** the scheduled timeout defaults to 1,800 s for both scopes until the Work PC runs are
timed; the per-run 180 s (`DEFAULT_TIMEOUT_S`, `:41`) is unchanged. Not designed here: a run's
refresh overlapping a scheduled one (separate processes on one Work PC). With four slots in
working hours this is likely; it ends in a failed, withheld receipt or a failed slot, never a
stored wrong value, and the Work PC acceptance includes it. No lock is built: ruling §5 records
this as a coordinator assumption the owner may revisit.

| Offline, in this repository | Work PC, owner |
|---|---|
| The due rule as a pure function of UTC clock, setting, holiday list and attempts, in GMT and BST, with a `hypothesis` property (any sequence of clock readings across a DST change gives at most one due slot per London date and slot); once per slot across two desks on one store and across a restart; the scope rule; the static-field rule; the open-book checks and the store-only refresh; the fake refresher's success and failure in both scopes; write-back in a temporary folder with the lock file, a changed file and a refused replace simulated; the day's snapshot rule; status and reply by role; the store upgrade | One witnessed day of four slots on the maintained book: Bloomberg usage rising by about the book's cells at 09:00 and the market cells after; static cells unchanged after 13:00; the desk's file opening in Excel after each write-back with its formulas, formats, filters and view settings intact |
| Scope label: deterministic, synthetic workbook, simulated file locks | A slot with the book open in Excel through its window: whether the saved file can then be read, the store-only refresh, the desk's file unchanged; a start inside a window; a controlled failure; a run submitted during a slot; where the file lives (local disk, share or synced folder); both durations against S-D2 |

Answer key. Times are UTC clock readings; December is GMT. Schedule on; holiday list
`2026-12-25` Christmas Day and `2027-01-01` New Year's Day; the book of §3.7's fixture (524
Bloomberg cells, 484 of them in the `market` scope). For a row about a 13:00, 17:00 or 21:00 slot
a `book` refresh was written at 09:00 that day, unless the row says otherwise.

| ID | Example | Expected |
|---|---|---|
| AK-D1 | Tuesday 2026-12-08 08:59:50, no attempts; then Tuesday 2027-06-15 07:59:59 and 08:00:00 | Nothing due; at 09:00:00 the 09:00 slot is due, scope `book`, one attempt row (`2026-12-08`, `09:00`). In June: not due, then the 09:00 slot is due (BST) |
| AK-D2 | App started 2026-12-08 14:10, no rows; then 17:00 that day | The 13:00 slot runs once, scope `book`, `bdp_cells == 524` (D411); no 09:00 row is created. The 17:00 slot is scope `market`, `bdp_cells == 484` |
| AK-D3 | App started 2026-12-08 08:00, the 21:00 slot of 2026-12-07 never ran; app started 2026-12-08 23:30 with no 21:00 row; 2026-12-09 00:00:00 with that slot never started | Nothing runs before 09:00 and there is no row for (`2026-12-07`, `21:00`); the 21:00 slot runs once (D411), its attempt and stamp dated `2026-12-08` even if it finishes after midnight; nothing due |
| AK-D4 | 09:00 on Saturday 2026-12-12; on 2026-12-25; on Monday 2026-12-28, a UK bank holiday | Not due; not due, state `skipped: Christmas Day`; due |
| AK-D5 | Two `Desk` objects on one store at 09:00:05; a restart at 09:20 with the row still `started`; a row for 13:00 of any status and the clock set back to 13:05 | The fake is invoked exactly once; after the restart it is not invoked and the slot shows `interrupted`; not due |
| AK-D6 | 13:00 slot; `~$Desk RV.xlsx` exists until 13:35; on another day it is still there at 16:50 | The checks at 13:00, 13:10, 13:20 and 13:30 write no row and invoke nothing, `waiting_reason` beginning "RV Book is open in Excel"; one invocation at 13:40, with write-back. Other day: nothing before 16:50; then one invocation, attempt `refreshed` with no `written_sha256` and `desk_file == "open"`, the desk's file byte-identical, the stored book holding the refreshed values dated that day with `refresh_time`, slot state `stored only`; the 17:00 slot is due at 17:00. If that 13:00 refresh is still running at 17:00 (T-7 and S-D2 allow up to 1,800 s), the 17:00 slot waits until the running refresh ends, then runs once; it never runs concurrently with it (coordinator reading, not an owner ruling) |
| AK-D7 | The fake succeeds at 17:00 and replies `bdp_cells_refreshed: 484` | Attempt `refreshed`; the desk file's sha256 equals the output's; `previous.xlsx` holds the earlier bytes; the stored book is dated 2026-12-08 with `date_source == "refresh_time"` |
| AK-D8 | In a `market` slot the fake changes a `Size ($Mn)` Bloomberg cell; in another its output holds a typed value where the input has a formula | `failed`, "refresher changed Bloomberg cells outside the request"; `failed` at T-9 step 1. The desk's file is byte-identical in both |
| AK-D9 | The desk's file is rewritten with other bytes while the fake runs | `failed`, "RV Book was saved during the refresh; the desk's save is kept"; the file holds the desk's bytes |
| AK-D10 | `os.replace` patched to raise `PermissionError`, with `~$Desk RV.xlsx` appearing during the refresh; then with no lock file and the file opening for update | First: attempt `refreshed`, store-only, "RV Book was opened during the refresh; the desk's file was not updated", the refresh stored. Second: `failed`, "RV Book could not be replaced; the desk's file is unchanged", nothing stored. In both the desk's file is byte-identical and no new file is left in its folder |
| AK-D11 | Successes finishing 09:00:40, 13:00:50, 17:00:45, 21:00:35 on one day | One `rv_snapshots` row for the day throughout; its `refresh_slot` after each is `09:00`, `13:00`, `17:00`, `17:00` |
| AK-D12 | The 17:00 slot fails; successes finish 13:00:50 and 21:00:35. Another day: 17:00 and 21:00 both fail, 09:00 and 13:00 succeed | `refresh_slot` is `13:00` after the first success and `21:00` after the second (D408): the day's snapshot is the 21:00 refresh, `read_at` 21:00:35, badge "Not the 17:00 refresh: refreshed 21:00 UK time". Other day: the 13:00 refresh, with its badge |
| AK-D13 | The 17:00 slot waits for the open book and finishes 18:30:20; the 21:00 slot succeeds | The day's snapshot is the 17:00 slot's, `read_at` 18:30:20; the 21:00 success does not replace it |
| AK-D14 | An interval read at 17:20 of the file as written at 17:00; then the desk saves other bytes and it is read again | First: the stored book keeps 2026-12-08 and `refresh_time`. Second: undated, `read_time`; the day's `rv_snapshots` row is unchanged |
| AK-D15 | Retention off, then the schedule switched on; then `retain_history` off is posted; then an Analyst posts `scheduled_refresh` or `refresh_holidays` | `retain_history` is 1; the second post is 400 with T-1's text; the Analyst's is 403 and the stored setting and list are unchanged |
| AK-D16 | The 17:00 slot fails, "Bloomberg session not available"; then AK-D6's store-only slot | Admin meta reply `scheduledRefresh.status == "failed"`; Analyst and Reader meta replies have no `scheduledRefresh` key; stored rows and `book_read_at` unchanged. Then: Admin `status == "stored_only"`, still no key for Analyst or Reader |
| AK-D17 | A store written on `799803503` | Opens; options, stored book and history intact; schedule off; `refresh_slot` is NULL on its snapshots; no full-field set is kept |
| AK-D18 | The zone load patched to raise; a file holding `xl/externalLinks/externalLink1.xml`; a legacy formula-bearing book | Nothing due in each; reasons "Europe/London time zone data is not available", "the RV Book links to other workbooks", "the RV Book is not in the Loans layout" |
| AK-D19 | Workbench status for the stored book of AK-D7; for an undated read; for that read once its interval has lapsed; with no book | "RV Book · refreshed 8 Dec 17:00 UK time · read `<time>`"; "RV Book · read `<time>`"; the same with " · stale"; "RV Book not loaded" |
| AK-D20 | After AK-D6's store-only refresh: an interval read of the unchanged desk file; then the desk saves other bytes and it is read again | First: the stored book still holds the refreshed values, dated, `refresh_time`, and is not stale. Second: the desk's save is stored undated, `read_time`; the day's `rv_snapshots` row is unchanged |
| AK-D21 | Row 6's `Size ($Mn)` cell is a Bloomberg formula holding `1,000` in the desk's file. On 2026-12-08 the 09:00 slot runs store-only at 12:50 and its output holds `1,250` there. At 13:00 the book is closed and the fake's output holds Bid `99.5` on row 6 and `1,000` in the Size cell, as the file does. Then an interval read of the file as written at 13:00. Another day: the 09:00 slot fails, the 13:00 slot succeeds, and the kept set is the previous scheduled day's, holding `1,250` | The 13:00 slot is scope `market`, `bdp_cells == 484`, and is written back; no second `book` attempt exists (D412). The stored row 6 has `Size` Decimal 1250 and Bid 99.5, dated 2026-12-08, with the notice "Static fields: full-field refresh of 8 Dec 12:50 UK time"; the desk's file holds `1,000` and `99.5`. After the interval read `Size` is still 1250. Other day: scope `market`, `bdp_cells == 484`; `Size` is 1250 and the notice names the previous day's refresh |
| AK-D22 | Books built in the test from literals. A kept set from a `book` output: row 6 (FIGI `BBG00NB1TLB1`) `Size ($Mn)` a formula holding `1,250`, `Desk Sector` typed `Industrials`; row 7 (FIGI `BBG00NB1TLB2`) Size a formula holding `750`. A `market` output: row 6 Size a formula holding `1,000`, `Desk Sector` typed `Energy`, Bid `99.5`; row 7 Size typed `800`; a row 46 whose FIGI the kept set does not hold; the index rows. Then the same output with no kept set | Row 6: `Size` 1250, `Desk Group` `Energy`, Bid 99.5. Row 7: `Size` 800. Row 46 and every index row as read; the notice ends "; loans not in it, read from the desk's file: 1". No kept set: every cell as read, with the notice "No full-field refresh is stored: static fields are the desk file's" |

## 4. Peer selection (D359–D361, D377) — PRs B2a–B2c

### 4.1 Prior art and reuse

Repurposed: the `D-13` comparator (coverage ruling §1.5; `coverage_engine/analytics.py:218-329`):
one representative tranche per peer issuer by largest Size, then seniority rank, then stable
tranche id (`_tranche_order`, `:272-275`), self excluded, at least three peer issuers. Seniority
grouping and the Moody's half of `Ratings` come from `coverage_market.py:64-151`. These pure
helpers move to `src/deploy_workflow/rv_dimensions.py` and Coverage imports them from there
(`src/` does not import `react_frontend/`). The issuer's rows: `identity.loan_ids`, else
`rv_matching.match_issuers`. Out of scope: `research/peers.py` (D360).

### 4.2 The rule (D377, owner-approved 2026-12-07)

Inputs: the run workbook's `Loans` rows as saved (before refresh), the issuer's rows, the run's
as-of date. Arithmetic is exact `Decimal` or dates. Selection is made once, before the refresh,
pinned in the receipt, and never repeated after the refresh or on resume. The review summary's
preview is the same function on the same pinned bytes.

| Step | Rule |
|---|---|
| 1 Anchor (PA-4) | The issuer's representative tranche by the `D-13` order. No issuer row, or an anchor without a Moody's rating on the scale, a readable maturity or a level 1 sector: no automatic peers, with the reason stated. The analyst may still add or pick loans. |
| 2 Candidates | Every `Loans` row that is not the issuer's, has a durable identity (a FIGI, or a Bloomberg id carried by one Borrower Name only), a Moody's rating on the scale and a readable maturity. |
| 3 D361's limits, never relaxed | Moody's notch distance from the anchor at most 1 (`COMBINED_SCALE["Moody's"]` positions); maturity within two calendar years of the anchor's, both ends inclusive. |
| 4 Filters | Same seniority group (PA-1); `Mid 3Y DM` stated as a number (PA-2); same `Base Rate` when both rows state one (PA-5); Bid at least 80 when the anchor's Bid is at least 80 (PA-6); Bid and Ask both stated (PA-7). |
| 5 One tranche per peer issuer (PA-3) | By Borrower Name: the `D-13` representative among that issuer's passing rows. |
| 6 Ladder (PA-8, PA-10) | "Sector" is the sheet's `Industry` (level 1) and `Sector` (level 2) as written. Step 1: same level 2 as the anchor. Fewer than 3 peer issuers: step 2 adds those with the same level 1. Still fewer than 3: "Insufficient peers: `<n>` peer issuers found, three are needed"; the automatic list is empty and nothing is padded. |
| 7 Order and limit (PA-9) | By ladder step, notch distance, maturity distance in days, Size descending, Bloomberg id. The first 30. When more qualify: "`<k>` qualifying issuers not selected (limit 30)". |
| 8 No daily cap | On Bloomberg cells for runs (D361). The per-run bound is §3.3's. |

Declined (D377): PA-11 to PA-17, itemised in ruling §2.

### 4.3 Analyst override (D359)

Run start, "Relative value peers", shown when the documents include a v3 RV workbook.
**Automatic** (default) has "Add loans"; **Pick loans** replaces the automatic set. Both open
one search over the desk RV Book (company or borrower text; results show company, loan type,
ranking, rating, maturity, Bloomberg id).

- Automatic with added loans: the added loans come first, in the order added, with no filter;
  the rule fills the rest up to 30 in total. The ladder and the three-issuer minimum apply to
  the automatic part only.
- Pick loans: only the picked loans; no filter, ladder or minimum; at most 30.
- Contract: the run context gains an optional section `market_peers`, left out of the dump
  when absent: `mode: "auto" | "picked"`, `loans: tuple[LoanId, ...]` (the added loans in
  `auto`, the whole set in `picked`; at most 30; none equal to an issuer loan). Absent means
  `auto` with none. A listed loan that is not in the run's workbook is shown in the review
  summary as "not in the run's RV workbook" and is not refreshed; it is not dropped silently.
- Service: `GET /connected/market/loans?q=<text>` returns at most 50 rows of the desk book,
  with the match route's role check and query bounds (`market_match.py:128-161`).

### 4.4 What is shown

Review summary, under Sector relative value: "`<n>` issuer loans; `<m>` peer loans: same level
2 sector (`<name>`)", or "same level 1 sector (`<name>`)", or "picked by the analyst", or the
insufficient-peers line, with "`<a>` added by the analyst" when any; an expandable list of the
peers (company, loan type, rating, maturity, Bloomberg id); the not-selected count when the
limit applied. The receipt's `selection` holds the anchor's id, the mode, the step, each peer's
ids and role, and the count of excluded candidates by reason. Tests include `hypothesis`
properties: the order is total and stable; no peer shares the issuer's Borrower Name; never
more than 30; never two tranches of one issuer in the automatic part.

### 4.5 Answer key (final for D377)

Anchor: Northbridge Holdings LLC, 1L, `B2 / B`, maturity 2031-06-30, Industry `Industrials`,
Sector `Industrial Services`, Base Rate `SOFR`, Size 1,000, Bid 99.25, Ask 99.75, 3Y DM 340.
Unless stated a candidate is 1L, SOFR, Industrial Services, Bid 99, Ask 99.5, 3Y DM stated.

| Candidate | Differs by | Expected |
|---|---|---|
| Alder Industrial | `B1`, 2030-03-31 | Selected, step 1 |
| Birch Services | `B3`, 2033-06-30 (exactly +2 years) | Selected, step 1 |
| Cedar Logistics | 2033-07-01 | Excluded: maturity |
| Dunmore | `Ba3` (2 notches) | Excluded: rating |
| Elm Co | 2L | Excluded: seniority |
| Fir Group | two tranches, Size 500 and 750, both `B2`, 2031-12-31 | The 750 tranche selected, step 1 |
| Gale | Sector `Industrial Products` | Not selected while step 1 gives 3 issuers |
| Hale | 3Y DM blank | Excluded: no measure |
| Ivy | Bid 78.5 | Excluded: bid under 80 |
| Juno | Base Rate `EURIBOR` | Excluded: base rate |
| Northbridge second tranche | issuer's own | Excluded: own |

| ID | Example | Expected |
|---|---|---|
| AK-P1 | The table above | Peers in order: Fir Group (750), Alder Industrial, Birch Services; step "same level 2 sector (Industrial Services)" |
| AK-P2 | Remove Birch Services | Fir Group (750), Alder Industrial, Gale; step "same level 1 sector (Industrials)" |
| AK-P3 | Remove Birch Services and Gale | Peer list empty; "Insufficient peers: 2 peer issuers found, three are needed" |
| AK-P4 | 40 issuers qualify at step 1 | 30 selected; "10 qualifying issuers not selected (limit 30)" |
| AK-P5 | Anchor `Ratings` is `NR / B` | No automatic peers; the reason names the missing Moody's rating |
| AK-P6 | `mode = "picked"`, loans Elm Co and Ivy | Peers are exactly Elm Co and Ivy, role `picked`; no filter applied |
| AK-P7 | A listed loan absent from the run's workbook | In the summary as "not in the run's RV workbook"; not in the row request |
| AK-P8 | `market_peers` with 31 loans | Refused at `market_peers.loans` |
| AK-P9 | The same inputs twice, rows shuffled | Identical selection and order |
| AK-P10 | `mode = "auto"`, loans Elm Co | Peers in order: Elm Co (`added`), Fir Group (750), Alder Industrial, Birch Services (`peer`) |
| AK-P11 | AK-P3's inputs with Elm Co added | Peers: Elm Co (`added`) only, with the insufficient-peers line |

### 4.6 CP-1C and RV rows marked Public (D384): follow-up task F1, not in these PRs

CP-1C is equity valuation from public peers (EV). Parked, not built here: candidates reach CP-1C
through the CP-DR peer pack (`CandidatePeer`, `research/peers.py:96-123`), so it alters a model
instruction and can only be proved with a retained live response. Its contract when built:

| # | Rule |
|---|---|
| P-1 | Offered: the `Company` names of the run's selection-extract rows whose `Public/Private` cell, folded, reads `public`, the issuer excluded (S-P1: the extract, at most 30 rows, not the whole book). Names only. |
| P-2 | They join CP-DR's candidate search beside its existing sources, marked as from the RV Book. Each still needs its own cited evidence (`CandidatePeer.citation`) and located figures; no EV, EBITDA or ratio is read from an RV row. |
| P-3 | Never the only source: when CP-DR's own sources and the run context name no candidate, RV names alone make no universe and CP-1C stays limitation-only (`cp1c.md:14`). |
| P-4 | Rule 3 (`cp1c.md:20`) and the analyst's comparability judgment are unchanged. The method text gains one sentence when F1 lands. |

## 5. Issuer-name click-through (D362) — PR C-a

| Where | Rule |
|---|---|
| Library | The issuer name in the Issuer cell (`libraryTable/columns.tsx:107-119`) links to the issuer's latest completed report, the target the Open column uses (`LibraryTable.tsx:130-146`, `reportPath(group.linked.id)`). With no report the name is plain text followed by "No report yet". The Open column and "View in Coverage" stay. Both files are as merged by #572; its Completeness column (`columns.tsx:149-159`) is beside this cell and draws no name. |
| Library, Evidence Hub tab (on the base since #572) | `libraryTable/EvidenceHubTab.tsx:49-51` draws an issuer name in each document row, beside an "Open Evidence" link to that run's Evidence page. Its rows are documents and the name is not the row label, so it is not a site of this section and is not edited (**S-X1**: D362 names "the Library", so the coordinator may overrule). |
| Coverage Workbench (`workbench/ScreenerPreview.tsx:249-258`) | The issuer name, today a button that opens the inspector, becomes a link to `/report/<runFolder>`. A click anywhere else on the row opens the inspector drawer; a click on the name does not. So the drawer stays reachable by keyboard, the issuer cell also holds an icon button named "Open details for `<issuer>`". With no report the name is plain text with "No report yet" and the row and icon button still open the drawer. The drawer's "Open full report →" (`IssuerInspector.tsx:315`, `:398`) stays. |
| Other Workbench sites | The same link wherever a Workbench table or list draws an issuer name as its row label: `CoverageWorkbench.tsx:169` (Monitor summary), `DownsideRecoveryRow.tsx:94`, `MaturityCovenantsCards.tsx:181`, `QualitativeLens.tsx:119` and `:202`. A chart point (`ScatterAndCurveView.tsx:119`) is not a row label and keeps opening the inspector. The folder is the row's `runFolder` (`workbenchTypes.ts:161`; `live_builder.py:465`). The Workbench is the only Coverage: the legacy grid is deleted on main. |
| Component | One shared `IssuerNameLink` (name, report folder or none) for both pages. It refuses `.` and `..` as a folder (as `IssuerInspector.tsx:314-315`) and encodes the folder. It shows no file name, hash, run code or id. No service change. |

| ID | Example | Expected |
|---|---|---|
| AK-X1 | Library row "Northbridge Holdings", latest completed run folder `northbridge-2026-11-30-full` | The name is a link with `href="/report/northbridge-2026-11-30-full"` |
| AK-X2 | Library row with no completed report | Name is text, not a link; "No report yet" in the cell |
| AK-X3 | Workbench Screener, same issuer | Same `href`; clicking it does not open the drawer |
| AK-X4 | Click the row's Sector cell | The inspector drawer opens for that issuer |
| AK-X5 | Keyboard only: Tab to "Open details for Northbridge Holdings", Enter | The drawer opens |
| AK-X6 | Workbench row with no report | Text plus "No report yet"; row click still opens the drawer |
| AK-X7 | Run folder `..` | No link is drawn |
| AK-X8 | Screener in instruments mode, two tranches of one issuer | Both names link to the same report |

## 6. Cost visibility by role (D363, D379) — PRs C-b1, C-b2, C-c

### 6.1 What each role sees

| Surface | Admin | Analyst, Reader |
|---|---|---|
| Run start, pathway choice | Pathway caps as today | Pathway names and modules; no figure |
| Run start, custom selection | Estimate table and meter | The chosen modules; no estimate, no meter |
| Review summary | Cap row, tile, estimate | Modules and pathway; no figure. Submit is enabled without a displayed cap |
| Run page | Spend block: spent, settled, reserved, cap | Module progress only |
| A capped run | Today's wording | "Stopped at run limit" |
| Report record | Cap usage item | Not drawn |
| Admin console and rail link | Shown | Link not drawn; `/admin` shows the page-not-available state |
| Teams cards | No cost for anyone (§7) | |

With sign-in off there are no roles and figures are shown as today (**S-C1**, ruling Q-C1).

### 6.1A Launcher run time and depth (D424, D425) — PR C-b1, task C4a

Where the launcher no longer shows a cap to an analyst, each pathway card shows how long the pathway usually takes and how deep it is.

- **Source of durations.** `Record.started_at` and `Record.ended_at` (`inbox/runs.py:66-67`, ISO text, read by `runs.load_all`, `:255`), as `inbox/activity.py:123-127` already parses them. A run counts when its `status` is `finished` (`runs.Status`, `:32`; `capped`, `failed`, `rejected`, `interrupted` and `queued` runs do not) and both stamps parse; its duration is `ended_at - started_at`. Runs are grouped by `Record.pathway`. No new recording is needed: `run_start/service.py:253-254` already returns both stamps. The context reply (`GET /connected/context`, `react_frontend/__init__.py`) gains, per pathway, `typical_minutes` (integer or null) and `depth` (1–5); it carries no cost field.
- **Typical time.** Median of the pathway's durations, the mean of the two middle values for an even count, rounded to the nearest minute; shown as "~N min" under 60 minutes and "~H h M min" from 60. Shown only from 5 or more completed runs of that pathway (D425); otherwise `typical_minutes` is null and the card shows its module count ("9 modules").
- **Depth bar.** Over the pathways other than Custom, with N the number of pathways and `fewer` the number of pathways with strictly fewer modules (`deploy_vii.contracts.PATHWAY_MODULES`): `level = 1 + floor(5 * fewer / N)`. Pathways with equal module counts share a level. Custom uses the same rule with `fewer` counted among the N pathways' module counts against its selected module count, and shows the words "time varies" in place of a time.
- **Roles.** Every role sees the time, the module count and the depth bar; only an Admin also sees the USD figure (§6.1). Page: `start/PurposeStep.tsx` (`:32-33`, `:148-162`).

### 6.2 Inventory of cost surfaces

| # | Where (service; each carries figures to every signed-in role today) | Fields |
|---|---|---|
| 1 | `GET /connected/context`, `react_frontend/__init__.py:397-398` | `submission_caps_usd` |
| 2 | Review summary reply, `run_start/submissions.py:1783-1784`, `:1530-1557`; also `:1154`, `:2711`, `:3077-3080` | `cap`, `estimate` (per-module `usd`, total, `hold`, `cap`) |
| 3 | Submit and resume replies, `run_start/service.py:93`, `:257`, `:780` | `cap` |
| 4 | Shown-cap check, `run_start/service.py:365-404` | `X-Shown-Cap`; refusal text "cap of USD `<n>`" |
| 5 | Run detail, `react_frontend/run_activity.py:56-61`, `:501` | `cap`, `spent`, `settled_spent`, `held` |
| 6 | Run reasons and events, `run_activity.py:405`, `:430`, `:488`, `:508`; texts from `inbox/scheduler.py:735`, `owners/cpos_launch.py:1490`, `:1648`, `:1659`, `:1687-1688`, `:2401`, `:3390`, `inbox/startup.py:109-111` | "USD `<n>`" in free text |
| 7 | Library index, `library_index.py:941`, `:959` | `cap_usd` |
| 8 | Evidence record, `credit_os/evidence.py:768` | `cap` |
| 9 | Signal AI view, `signal/ai_view.py:253` | `spend` (the monthly AI budget, not a run cost; ruling Q-C2) |
| 10 | Teams cards, `inbox/teams.py:439-443`, `:486`, `:504` | §7 |

Page: `start/PurposeStep.tsx:32-33`, `:148-162`; `start/CustomEstimate.tsx:21-105`;
`start/ReviewStep.tsx:89`, `:93-117`, `:164-168`; `start/intake.ts:127-172`, `:475-530`;
`runFigures.ts:27-72` (`spendFigure`, `spendParts`), called only by `RunProgress.tsx:523` (drawn by
`SpendBlock`, `runProgressParts.tsx:620`) and `report/Record.tsx:126` (`CapUsageItem`, `:177-217`),
its other importers taking dates, stamps and module counts only; `report/Record.tsx:117-138`;
`clean-sheet/AdminConsole.tsx:79`, `:109`; `shell/NavigationRail.tsx:33`, `:52`, `:215`. Not a
role surface: the operator's terminal output (`owners/cpos_launch.py:3539-3540`, `:3589`, `:4090`).

### 6.3 Rules

| # | Rule |
|---|---|
| C1 The service is the control | A response built for an account whose `profile_type` is not `admin` (`accounts/store.py:25`, `:81`) carries no cost figure: none of the fields of rows 1–8 and no amount in free text. Hiding in the page is in addition, never instead. Where the page reads a removed field as a failure, the page change lands in the PR that removes the field: without `spent`, `spendFigure` returns "Cap usage is unavailable; the budget journal could not be read" (`runFigures.ts:29-34`), which the run page and the report record draw. So from the PR that gates the run detail neither draws the spend block or the Cap usage item for a non-admin, decided by the account's role and not by the missing field (AK-C16); for an Admin that note still means the journal could not be read. |
| C2 One gate | One function decides "may see costs" from the request's account and one removes the cost fields from a reply. Every route calls them. A route that forgets is caught by AK-C8. |
| C3 Free text | For a non-admin a capped stop reads "Stopped at run limit"; a changed-cap refusal reads "The run limit changed since this summary. Review the run again."; any other reason has `USD <amount>` removed by one sanitiser. The stored reason is not changed. |
| C4 Caps still enforced and recorded | `PATHWAY_CAP_USD`, the custom estimate, the per-call hold, `cap_of` (`inbox/runs.py:117`) and the run record's `cap` are untouched. |
| C5 Submit binding (D379, F2) | An Admin sees and approves the figure: `X-Shown-Cap` works as today. For a non-admin the service requires no header and ignores one: a preset run launches at its pathway's ruled cap; a custom run at the estimate-based cap the latest summary issued (`submissions.issued_cap`, at most USD 50). The analyst approves modules and pathway only. A pathway cap that changed between summary and Submit refuses Submit with C3's text. The page gates Submit on a displayed cap only when the context reply carries `submission_caps_usd` (`ReviewStep.tsx:164-168` disables Submit without one today): for a non-admin, Submit is enabled once the checks are complete and no `X-Shown-Cap` is sent. That page change lands in the same PR as the service change, so no merged revision leaves an analyst unable to Submit. |
| C6 Static artefacts | If the library index or evidence record is served as a file every role can fetch, the cost field leaves the file and Admins read it from a role-gated route. |
| C7 Admin area | The rail link is drawn for Admins only. Every admin route refuses a non-admin with 403; an ungated one found at pre-flight is a defect fixed here. |
| C8 Fail closed | An account that cannot be resolved is a non-admin. No catch-all returns figures on an error. |

### 6.4 Answer key

Fixture run: Full pathway, cap as ruled, settled 7.31 and held 1.07 (spent 8.38). "Analyst"
also stands for Reader on every read route.

| ID | Example | Expected |
|---|---|---|
| AK-C1 | `GET /connected/context` | Analyst: no `submission_caps_usd`. Admin: the key with main's values |
| AK-C2 | Review summary, Full pathway | Analyst: no `cap`, no `estimate`; `modules` and pathway present. Admin: `cap` as on main |
| AK-C3 | Review summary, custom selection | Analyst: no `estimate`, no `cap`. Admin: both as on main |
| AK-C4 | Run detail of the fixture run | Analyst: no `cap`, `spent`, `settled_spent`, `held`; `held_reason`, `modules`, `events` present. Admin: `spent "8.38"`, `settled_spent "7.31"`, `held "1.07"` in main's format |
| AK-C5 | Analyst Submit of an approved Full summary with no `X-Shown-Cap` | 200; the run record's `cap` equals the Full cap; the reply has no `cap` |
| AK-C6 | Admin Submit with no `X-Shown-Cap` | 400, as on main |
| AK-C7 | The fixture run ends capped | Analyst: "Stopped at run limit". Admin: main's wording |
| AK-C8 | Leak scan: as Analyst and as Reader, call every JSON route in the route table against the fixture, the routes #572 put on the base included: the Library reply and the Evidence Hub route `/connected/library/evidence` (`react_frontend/__init__.py:700-724`; `library_evidence.py:17`) and the Signal companion routes under `/connected/signal` (`signal_companions.py:26`) | No body contains `7.31`, `1.07`, `8.38`, `cap_usd`, `submission_caps_usd`, or a key named `cap`, `spent`, `settled_spent`, `estimate` or `hold`. The string `USD` is scanned for only in cost fields and free text (reasons, events, messages); currency fields such as `Currency: USD` on Coverage rows (R10) and the size currency (`query_engine.py:54`) are exempt, so they do not fail the scan |
| AK-C9 | Reason stored as "the run's cap is now USD 25, not the one the summary showed; review the run again" | Analyst sees "The run limit changed since this summary. Review the run again." |
| AK-C10 | Navigation rail | Admin: Admin link. Analyst, Reader: none |
| AK-C11 | An admin route called by an Analyst | 403 |
| AK-C12 | Run page in a browser as Analyst | No "USD" on the page; module progress shown. As Admin: the spend block as on main |
| AK-C13 | The run journal and record after AK-C5 | Identical in content to an Admin-submitted run of the same summary, apart from ids and times |
| AK-C14 | Analyst Submit of an approved custom summary whose issued cap is 37 | 200; the run record's `cap` is 37 |
| AK-C15 | Run start in a browser as Analyst, on the PR that lands the service gate: checks complete, summary approved | Submit is enabled; the request carries no `X-Shown-Cap` and returns 200; the review step shows no "USD", no cap tile and no "Unavailable" |
| AK-C16 | Run page and report record of the fixture run in a browser as Analyst, on the PR that lands the run-detail gate; then as Admin; then as Admin on a run whose `spent` is null | Analyst: no spend block and no "Cap usage" item; neither page holds "Spend against the cap", "Cap usage is unavailable", "Cap is unavailable", "Recorded cap", `7.31`, `1.07` or `8.38`; module progress and elapsed time are shown. Admin: both as on main. Admin, `spent` null: "Cap usage is unavailable; the budget journal could not be read", as on main |
| AK-C17 | Fixture: 5 finished Lite runs lasting 20, 22, 25, 30 and 41 minutes (plus a capped and a failed Lite run of 90 minutes, not counted); context reply as Analyst, then as Admin | Lite `typical_minutes` 25 and the card reads "~25 min"; Admin the same plus the USD figure; the Analyst reply holds no cost key (AK-C8 still passes) |
| AK-C18 | The same fixture with 4 finished Lite runs (20, 22, 25, 30) | `typical_minutes` null; the card reads "9 modules" and no time |
| AK-C19 | Pathways with 4, 9, 9, 20 and 24 modules (N = 5), and Custom with 12 selected modules | Depth levels 1, 2, 2, 4, 5 (`fewer` 0, 1, 1, 3, 4); Custom: `fewer` 3, level 4, the words "time varies" and no time |

## 7. Teams cards (D364) — PR D

The four cards (run started, report ready, run stopped, run summary; `docs/design/teams-cards/`)
keep their layout. No card shows a cost: the "Spending cap" fact leaves the run-started and
run-stopped cards (`inbox/teams.py:486`, `:504`); `_cap` (`:439-443`) and the `money`
icon (`teams_brand.py:288`, `:328`; `tools/teams_brand_images.mjs:65`) are removed. A capped
stop reads "Stopped at run limit before it finished." (`:92`). The pill keeps "Capped".

| Use | Today | New |
|---|---|---|
| Running and finished: stripe, progress bar, callout rule | `_BLUE (0,26,255)`; `_DONE (29,78,216)` | one `_BLUE (29,78,216)`, `#1D4ED8` |
| Failed | `(165,76,72)` | `(220,38,38)`, `#DC2626` |
| Capped, interrupted | `(224,168,0)` | `(180,83,9)`, `#B45309` |
| Queued, rejected | `(127,132,141)` | unchanged |

F5: `_DONE` is removed, `_TONE["finished"]` is `_BLUE`, and `_TINT_ALPHA` keeps one blue entry
at 18 (both blue callouts use it today, `:497`). Amber stays 30, red 22, grey 22. Brand images
(`tools/teams_brand_images.mjs:43-47`, `:74`, `:93`) are regenerated into `teams_brand.py`:

| Palette row | Text, fill, edge, mark |
|---|---|
| `success`, `action` | `#1E40AF`, `#EFF6FF`, `#BFDBFE`, `#1D4ED8` (`DESIGN.md:363`) |
| `error` | `#991B1B`, `#FEF2F2`, `#FECACA`, `#DC2626` (`DESIGN.md:365`) |
| `warning` | `#9A3412`, `#FFF7ED`, `#FED7AA`, mark `#B45309` (**S-T1**: D364's amber as the mark with the Warning row's text, fill and edge) |
| `neutral`; band background `#000533` | unchanged |
| Lockup tile and band symbol (`#001aff`) | `#1D4ED8` |

Teams' own font and primary-button colour cannot be changed; the README keeps saying so, and
its "what is sent to Microsoft" sentence (lines 25–26) drops "the cap". Acceptance. Offline: the
answer key. Owner, Work PC: one post of each card to a test channel, seen in the Teams light and
dark themes, recorded in `VERIFICATION.md` with date and revision. The webhook address comes
from the launching environment only; the build posts nothing.

| ID | Example | Expected |
|---|---|---|
| AK-T1 | `started_card` and `stopped_card` for a run with a cap | No element with `altText` "Spending cap"; no text containing "USD"; the meta line holds documents and modules only |
| AK-T2 | The stripe image of each state, decoded from its data URI | running and finished `(29,78,216,255)`; failed `(220,38,38,255)`; capped and interrupted `(180,83,9,255)`; queued and rejected `(127,132,141,255)` |
| AK-T3 | The report-ready and running callout tints | Alpha 18 |
| AK-T4 | Each card with image `url` values blanked, against main's card for the same record | Identical apart from the removed cap item and the capped sentence |
| AK-T5 | The capped card's callout | "Stopped at run limit before it finished. No report has been published." |
| AK-T6 | `docs/design/teams-cards/*.json` and README | No "Spending cap", no "USD", no "cap" in the sent-to-Microsoft sentence |
| AK-T7 | `teams_brand.py` | Byte-equal to the output of `tools/teams_brand_images.mjs` at the PR's revision; no `money` entry. A consistency check only: it shows the file is the tool's output, not that a colour is right. AK-T2 is the key for the colours |
| AK-T8 | `ICONS` | No key `money`; a lookup of it in `teams.py` fails the type check |

## 8. Open questions for the owner

None is open. Earlier questions (Q-R1..R3, Q-L1, Q-C1, Q-C2, Q-T1..T3) are in ruling §4 with
their defaults. Settled: Q-D1, Q-D2, Q-R4 and Q-S1 by D399, D400, D401 and D384; revision 3's
Q-D3 by D406, Q-D4 and Q-D5 by D411, Q-D6 by D408, Q-S2 by D409 and Q-S3 by D410. Revision 4's
seven readings are settled too (ruling §5): Q-D7 is replaced by D412 (§3A T-5, T-10) and Q-V1 by
D413 (no report peer list, no tenth exception); Q-D8 (store-only at the window's last mark),
Q-D9 (the Admin notice is in the app only), Q-D10 (a book opened during a refresh), Q-V2 (the
Valuation peers block holds names only) and Q-S4 (no computed Mid on the issuer's own rows)
stand as applied (owner, 2026-12-07). F19, on what D413 rests on, was taken to the owner
and answered with D421 (a download link for the pinned extract on the run's Evidence page; plan B3.2).

Assumptions stated, not asked: those of ruling §5, with S-D5 (§3A T-5), S-D6 (§3A T-10), S-V2
(§3.4A), S-P1 (§4.6) and S-X1 (§5).

Not verified: the real desk workbook (only the owner's screenshot description: the label beside
B2, the header texts, which columns hold Bloomberg formulas, whether it has external links);
where the file lives and whether `os.replace` onto it behaves as on a local disk; that Excel's
save of the staged copy keeps everything the desk relies on; whether the Work PC command can
restrict a refresh to rows or columns, and how long each scope takes; SIFMA's dates (not
fetched); that `tzdata` installs on the Work PC; `pe.FIGI` and `pe.TOKEN` against AK-S1 and
AK-S3; how `credit_snapshot_workbook.py:1329-1341` draws a copied cell in a market column and whether
`_peer_rows`' loan and bond blocks are both still drawn; `_extract_observation_dates` on a v3
sheet; that a module reads a CSV page of the extract as well as it read the workbook's sheet
page (`_pages` was read, not run); `run_expectations.py:882-943` beyond its item ids and texts;
the test names cited as "verified by" in §2.2 (their files existed at `8bd79fb4c` and none
changed up to `799803503`; none was run);
how the meta route reaches the desk for `stale` and `scheduledRefresh` and whether the desk can
be read while that request is answered (T-12's fallback), how the run page and the report record
learn the account's role (C1, AK-C16), and where the page draws
a history point's badge beyond `MonitorMoversCard.tsx:121` (T-11, T-12); whether a new vocabulary
field changes any generated web file; the run's Evidence page, the Evidence Hub and the trace
drawer on a real run with a pinned `.csv` source (F19 is from reading the code and the page's
tests at `799803503`, not from a run), and whether the trace drawer shows more of such a file
than a citation's quote or excerpt (D413 rests on it); that no PR is open (the coordinator's
word: `gh pr list` was refused in the architect's session; that #572 merged, carrying the W6
stack, is from `git log`); which routes "the route table" of AK-C8 holds and whether the Signal
companion routes are in it; that the files this revision did not re-read are unchanged beyond
what `git diff --name-only 8bd79fb4c 799803503` lists; that `IssuerGroup.linked` and the
Workbench `runFolder` are the latest completed run; what `_file_stale` does with a book it calls stale, and how an interval read keeps the stored
book while advancing its read time; whether a book open in Excel can be read on the Work PC;
whether the commit of a scheduled read can tell a Bloomberg formula cell from a
typed one, and how the store keeps the full-field set (T-10 was written without re-reading
`_commit_read`); the Snapshot writer's cells
below the peers table and how a `computed` cell gets its `Sources` line; the exact bound of
`within_cap`; everything plan §2 leaves to pre-flight (steps 3, 4, 8 and 9); no code was run
and no test executed for this document.
