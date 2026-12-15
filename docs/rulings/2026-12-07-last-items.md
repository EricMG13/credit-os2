# Ruling: last items

**Status:** approved by the owner 2026-12-07 ("Approve and start" on the spec, plan and this ruling as a whole). Section 4's defaults stand as written unless the owner overrides
them. Section 5 holds a coordinator assumption the owner may revisit and the previous
revision's seven readings as the owner settled them (D412, D413, five defaults standing).
**Date:** 2026-12-07. **By:** owner (D352–D366, D377–D379, D386, D388, D389, D399–D401, D406,
D408–D410, D412, D413, D421, D424, the schedule ruling, the history ruling), coordinator (D381–D384, D411,
D414, D415, D422, D425, the B4.1 review ruling); drafted by the coordinator's architect.
**Spec:** `docs/superpowers/specs/2026-12-07-last-items.md`.
**Plan:** `docs/superpowers/plans/2026-12-07-last-items.md`.

This record lifts no paid-run pause, changes no pathway cap figure, authorises no provider call
and no merge. The Credit Snapshot stays the only workbook the app composes; under D399 the app
also puts Excel's own refreshed save of the desk's RV Book back in the desk's file (section 3).

Amended 2026-12-14 by `2026-12-14-rv-sheet-update.md`: D356's required Rating header, the reading of a
`Loans` Currency column (D401) and which `Loans` rows are loans.

## 1. Decisions

| ID | By | Decision |
|---|---|---|
| D352 | owner | Every issuer carries one issuer-level Bloomberg ticker (free text, optional) and a list of loan ids (Bloomberg loan id, FIGI) picked from the RV Book match. |
| D353 | owner | Sponsors are a list of names (no type, no stake), replacing the single sponsor text. |
| D354 | owner | BICS level 1 and level 2 selects are always shown from the full BICS list, pre-filled from the RV match when present, and saved as separate fields. |
| D355 | owner | The equity ticker is always shown and optional for every issuer. The "listed equity" gate and the refusal of a ticker on an unlisted issuer are removed. |
| D356 | owner | The RV Book layout `Loans` + `Index & Sector RV` replaces `Universe` + `Index Statistics` outright; the earlier two-tab layout is no longer read. |
| D357 | — | Not in the coordinator's record. No rule here relies on it. |
| D358 | owner | Per run, the app refreshes and analyses only the issuer's loans and the peer loans the relative-value modules use. Coverage reads saved values. Relaxed by the schedule ruling: the whole book is refreshed only by the scheduled refreshes, never by a run or a request. |
| D359 | owner | Peers are chosen automatically. The analyst may instead pick specific loans. |
| D360 | owner | CP-1C's rule 3 (no size, rating, sector or business-mix universe criteria) governs CP-1C's public-peer search only, not the choice of market peers for relative value. |
| D361 | owner | Starting peer rule: same BICS level 2 (falling back to level 1), Moody's within one notch, maturity within two years, at most 30 peer loans per run, no daily Bloomberg cap. Refined by D377. |
| D362 | owner | In the Library and on Coverage the issuer name opens the latest completed report. Coverage keeps the inspector drawer on a row click that is not on the name. With no report the name is plain text with "No report yet". |
| D363 | owner | Caps stay enforced and recorded by the service. A non-admin's summary shows modules and pathway and no figure. Admins see all costs. A capped stop reads "stopped at run limit". |
| D364 | owner | Cost is removed from every Teams card. Colours follow `DESIGN.md` (accent `#1D4ED8`, red `#DC2626`, amber `#B45309`). The layout is kept. Verified by a post to a test channel. |
| D365 | owner | Work starts on main and is rebased onto the open launcher and Coverage PRs as they land. |
| D366 | owner | xloop: no. |
| D368 | owner | One scheduled whole-book refresh a day at an Admin-set time. Superseded the same day by the schedule ruling; kept for the record. |
| Schedule ruling | owner, 2026-12-07 (no ID in the coordinator's inputs) | The app refreshes every Bloomberg formula of the RV Book at 09:00, 13:00, 17:00 and 21:00 UK time (Europe/London, following summer time). The per-run refresh of the issuer's and peers' loans continues beside it. Detail: section 2A. |
| D386 | owner | The 09:00 refresh covers every field. The 13:00, 17:00 and 21:00 refreshes cover only the market fields (Bid, Ask, the changes from one day to year to date, Mid YTM, Mid 3Y DM). Static fields (size, ratings, maturity, margin, base rate, sector, industry, names) refresh only at 09:00. The exact split is confirmed on the Work PC. Amended by D411; kept by D412. |
| History ruling | owner, 2026-12-07 (no ID in the coordinator's inputs) | The 17:00 UK refresh is that day's historic price in Coverage's daily history. |
| D388 | owner | If the 17:00 refresh fails or the app is off, the nearest successful refresh that day is stored, labelled with its actual time. History retention is on for this book. Generalised by D408. |
| D389 | owner | The schedule runs Monday to Friday and skips US loan-market holidays (the SIFMA calendar, which an Admin can edit). UK bank holidays still run. |
| D399 | owner | A scheduled refresh writes its values back into the desk's RV Book file in place: the desk and the app share one sheet. The app keeps its own history. |
| D400 | owner | The app does not use cell B2 of `Loans` to date anything. It stamps each refresh with its own UK time. B2 is shown only as the sheet's label. |
| D401 | owner | The whole book is treated as US dollars. There is no currency column and no base-rate table. |
| D406 | owner | When the RV Book is open in Excel at a slot, the app checks again every 10 minutes until the slot's window ends. If the book is still open it refreshes into the app's own store, so Coverage stays current, leaves the desk's file untouched and notifies the Admin. |
| D408 | owner | Generalises D388. When the 17:00 refresh is missed or fails, the day's historic price is the nearest successful refresh at or after 17:00 that day, else the latest before it, always labelled with its time. With 17:00 missed and 13:00 and 21:00 both successful, 21:00 is stored. |
| D409 | owner | In the Credit Snapshot a peer loan's Mid is (Bid + Ask) / 2, labelled computed, with Bid and Ask in its trace. A ruled exception to "delivery adds no analysis" (section 3, the ninth). |
| D410 | owner | The Credit Snapshot shows the top 10 ranked relative-value peer loans. The full list, up to 30, is on the report's relative-value view. CP-1C's equity peers keep a separate valuation peer block in the Snapshot. Amended by D413: there is no list on a report view. |
| D411 | coordinator | A missed 21:00 refresh may run until midnight UK time. If the 09:00 refresh is missed, the day's first refresh that runs covers every field. |
| D412 | owner | D386 is kept. Only the day's first refresh that runs covers every field (with D411's catch-up for a missed 09:00); every later refresh that day covers the market fields only, also after a refresh held only in the app's store. Coverage takes static fields from the app's own store, from the latest every-field refresh, never from the older desk file. Replaces the reading Q-D7 (section 5). |
| D413 | owner | No report peer list. The Credit Snapshot shows the top 10 ranked relative-value peer loans (D410). The full selected set, up to 30, is available only on the run's Evidence page and in the trace drawer, which already draw source material. There is no tenth delivery exception; D410's valuation peer block is kept. Replaces the reading Q-V1 (section 5). |
| D377 | owner, approved 2026-12-07 | The peer rule: D361's limits, never relaxed, with filters PA-1..PA-10 adopted; ranked by sector step, notch, maturity, size, id; PA-11..PA-17 declined. Section 2. |
| D378 | owner, approved 2026-12-07 | The refresher is handed the full workbook and a row list and recalculates only those rows; the run pins a CSV extract of them. No reduced workbook is built. |
| D379 | owner, approved 2026-12-07 | The service binds the ruled pathway cap itself; a custom run's cap is estimate-based, at most USD 50. An analyst approves modules only. Admins see and may approve the figure. |
| D380 | — | Replaced by D384. |
| D381 | coordinator | The equity ticker reuses the stored key `ticker`; no `equity_ticker` field is added. |
| D382 | coordinator | A workbook in the two-tab layout is refused with a message, not passed to the legacy reader. Legacy multi-tab books are still read. A legacy formula-bearing book is not refreshed, per run or on the schedule, and its stale values are withheld from a run. |
| D383 | coordinator | The task that builds the refresh row list and command line (plan B3.1) is reviewed by `mx-adversary` as well as `mx-precise`: workbook data reaching a subprocess is a trust boundary. |
| D384 | coordinator, on the owner's correction of 2026-12-07 | CP-1C is equity valuation: public peers used to estimate enterprise value. The RV Book's main use is loan relative value and market data. In the Credit Snapshot the peer rows and their FIGI, ratings, margin, mid, one-month and year-to-date change and 3Y DM cells come from the run's RV peer set (D377), not from the peers CP-1C names. CP-1C may add RV rows marked Public as extra peer candidates beside its existing sources, never as its only source. Refined by D409 (Mid) and D410 (how many rows; the valuation block). |
| B4.1 review ruling | coordinator (no ID in the inputs) | Scheduling across restarts is ordering code: the schedule task (plan B4.1) is reviewed by `mx-adversary` as well as `mx-precise`. |
| D414 | coordinator | The per-run and scheduled refresh tasks (plan B3, B4) are not briefed until the owner's Work PC answers are recorded: whether the refresh command can restrict a refresh to rows and to columns, whether the saved book can be read while Excel has it open, and where the file lives. If the command cannot restrict a refresh, a whole-book fallback goes to the owner (section 6; outlined in plan §2A). |
| D415 | coordinator | The write-back task (plan B4.5) is reviewed by `mx-adversary` as well as `mx-precise`, with mutation testing: it replaces a file the app does not own. |
| D421 | owner | Spec F19: the run's Evidence page lists a pinned `.csv` by file name only and draws no rows. The run's Evidence page gains a download link for the pinned relative-value peer extract (the file as saved; its rows are not drawn in the app). No new delivery exception. Implemented with B3.2 (plan B3b). |
| D422 | coordinator | C-a runs as a normal PR in the coordinator's sequence, not a sub-session; whichever of C-a and B4.2 lands second ports `CoverageWorkbench.shell.test.tsx`. |
| D424 | owner | On the launcher, where analysts no longer see USD caps (D363), each pathway card shows its typical run time (the median wall-clock duration of past completed runs of that pathway, e.g. "~25 min") and a 1–5 depth bar placed relative to the other pathways by module count. With too few runs the card shows the module count instead of a time. Cost stays recorded; admins still see USD. Implemented with C4a (plan C-b1). |
| D425 | coordinator | A median is shown only from 5 or more completed runs of that pathway (else the module count). Custom shows the depth bar from its selected module count and the words "time varies". Admins see the time and depth indicator and the USD figure. The reply carries no cost for non-admins (AK-C8 unaffected). |
| D390–D393 | — | The earlier draft's questions on the refresh output, cell B2, currency and the Credit Snapshot. Settled by D399, D400, D401 and D384. |

Coordinator's assumptions, stated to the owner and not objected to: the app does not read the
sheet's filter-dependent Group Relative Value table; header detection for the refresh handles a
header that is not on the first row; the RV work ships as several pull requests.

## 2. Peer rule (D377, owner-approved 2026-12-07)

The rule in full is spec §4.2. D361's own limits (level 2 then level 1, one notch, two years,
30 loans, no daily cap for runs) are kept and never relaxed.

| ID | Item | Owner |
|---|---|---|
| PA-1 | Same seniority group as the issuer's loan (first lien never with second lien) | Approved |
| PA-2 | A peer must state `Mid 3Y DM` | Approved |
| PA-3 | One loan per peer issuer (largest size, then seniority, then id), so 30 loans are 30 issuers | Approved |
| PA-4 | One anchor loan per run: the issuer's representative loan | Approved |
| PA-5 | Same base rate when both loans state one | Approved |
| PA-6 | Exclude a bid under 80, only when the issuer's own bid is 80 or more | Approved |
| PA-7 | Exclude a loan with no bid or no ask | Approved |
| PA-8 | Fall back to level 1 when fewer than three peer issuers; fewer than three after that reads "Insufficient peers", nothing padded | Approved |
| PA-9 | When more than 30 qualify: order by ladder step, notch distance, maturity distance, size, id | Approved |
| PA-10 | "Sector" is the sheet's `Industry` (level 1) and `Sector` (level 2) columns | Approved |
| PA-11 | Weighted distance score | Declined |
| PA-12 | Rating bucket hard filter (Ba, B, Caa never mixed) | Declined |
| PA-13 | Widening past D361's limits when peers are short | Declined |
| PA-14 | Maturity band of 1.5 years | Declined |
| PA-15 | Size band, price band, public/private tie-break | Declined |
| PA-16 | Sub-group as a finer first step | Declined |
| PA-17 | Zero-change stale test, new-issue age, default or amend-and-extend status, cov-lite and sponsor flags | Declined |

Analyst override (D359). Under Automatic the analyst may add loans: they are taken first,
unfiltered, and the rule fills the rest up to 30. Picked loans replace the automatic set
entirely. Only the limit of 30 applies to added and picked loans. Under D384 and D410 the
first ten loans chosen here, in selection order, are the peer rows of the Credit Snapshot. The
full set is available only on the run's Evidence page and in the trace drawer (D413).

## 2A. Scheduled whole-book refresh (schedule ruling, D386, D388, D389, D399, D400, D406, D408, D411, D412)

The rules in full are spec §3A. In short:

| Matter | Rule |
|---|---|
| Setting | An Admin switches the schedule on in Market file settings. Off by default. The four times are fixed. Switching it on also switches history retention on, and retention cannot be switched off while the schedule is on. |
| Days | Monday to Friday in UK time, except the dates on the US holiday list. The list starts as SIFMA's published full-close dates and an Admin can replace it. UK bank holidays run. When the list has run out the app says so and runs every weekday. |
| Times | 09:00, 13:00, 17:00 and 21:00 UK time, following summer time. If the UK time zone data cannot be loaded nothing runs and the app says so. |
| A missed slot | If the app was off at a slot's time it runs that slot once when it next starts, provided the next slot's time has not come; the 21:00 slot may run until midnight UK time (D411). A slot whose time has passed is never made up, and no slot runs twice. |
| What each slot refreshes | On an ordinary day, 09:00: every Bloomberg formula; 13:00, 17:00, 21:00: the market fields of every loan and the index rows (D386). If the 09:00 refresh is missed, the day's first refresh that runs covers every field (D411). Only that first refresh does: every later refresh that day covers the market fields only, also when the first was held only in the app's store (D412). Coverage's static fields are those of the latest every-field refresh in the app's own store, never the older ones in the desk's file. After a market-fields refresh the app checks that the command changed no static field. |
| Never twice | The slot's attempt is recorded before the Work PC command is called. A restart, a second app process, a clock set back or switching the schedule off and on does not cause a second call. A failed or interrupted slot is not retried; the next slot is the retry. Checking whether the book is open calls nothing and is not an attempt. |
| The desk's file | The refreshed values go back into the desk's RV Book file. The app replaces the file only when the refreshed workbook is the same workbook (same sheets, same formulas, same typed cells), the desk has not saved the file since the refresh began, and the file is not open in Excel. It keeps one copy of the file as it was before each replacement. If anything fails the desk's file is left exactly as it was. |
| When the book is open in Excel (D406) | The app checks at the slot's time and every 10 minutes after it, calling nothing. Once the book is closed the slot runs and the desk's file is updated. If the book is still open at the last check of the slot's window (12:50, 16:50, 20:50 or 23:50), the slot runs then on the book as last saved: the refreshed values go into the app's own store, so Coverage is current; the desk's file is not touched; the Admin is told. Until the desk next saves the book, Coverage shows those refreshed values rather than the older ones in the file. A book opened while a refresh is running is handled the same way (a reading: section 5, Q-D10). |
| Dates | Nothing is dated from cell B2. A refresh is dated by the app's UK date and time. B2 is shown to Admins as the sheet's label. |
| History | One stored snapshot per UK day: the 17:00 slot's refresh. If that slot did not succeed, the nearest successful refresh at or after 17:00, which is the 21:00 slot's; failing that the latest before it, the 13:00 slot's and then the 09:00 slot's (D408). A refresh held only in the app's store counts. Every value is shown with the actual time of its refresh, and one that is not the 17:00 refresh is marked so. |
| Record | Every attempt is kept with its date, slot, times, outcome, reason, file hashes and Bloomberg cell counts, and shown to Admins with the state of today's four slots. |
| Failure and notice | Coverage keeps the last good values when a slot fails. Admins see that a slot failed, or that the desk's file was not updated because the book was open: D406's notice, a mark on Coverage and an entry in Market file settings (section 5, Q-D9). Other roles see no refresh state. |
| What Coverage shows | The Coverage Workbench's RV Book status, which today says only "RV Book loaded", reads "RV Book · refreshed `<date and time>` UK time · read `<time>`" for every role, with "stale" added when the app's read of the file has lapsed or failed. |

## 3. Amendments to existing authority

Each leaves every unmentioned rule intact.

| Authority | Amendment | Unchanged |
|---|---|---|
| `docs/rulings/2026-11-11-run-start-submit.md` | Adds: "Amendment 2026-12-07 (cost display by role, D363, D379): the approved summary shown to an account that is not an Admin states the pathway and the modules and no cost figure. The explicit paid action is still Submit on an approved summary. The pathway's cap, the custom estimate, the per-call hold and the run record's cap are computed, enforced and recorded by the service as before. Admins see every figure." | Submit-on-an-approved-summary; every cap figure; the configurations; the web-search statements |
| `docs/rulings/2026-11-15-pathway-tiers-and-caps.md` | D379. The page-shows-the-cap-it-submits check (`X-Shown-Cap`) applies to Admin accounts only. For other accounts the service binds the cap itself: the pathway's ruled cap at Submit, or the estimate-based cap the latest summary issued for a custom selection (at most USD 50); a cap that changed since the summary refuses Submit without stating a figure. | Cap figures; hard cap per pathway; the check for Admins |
| `AGENTS.md`, credential and paid-execution bullet (lines 97–99) | After "an analyst choosing Submit on a summary they approved" adds: "(a summary shown to a non-Admin states modules and pathway and no cost figure; the service enforces and records the cap)". | The cap list; "The build itself does not run providers" |
| `docs/rulings/2026-12-05-coverage-workbench-and-rv-book.md` §3.1 and the `AGENTS.md` sixth exception | "standardized 2-tab (`Universe` + `Index Statistics`)" becomes "`Loans` + `Index & Sector RV`" (`loans_v3`). The two-tab layout is no longer read; a workbook in it is refused with a message (D382). The filter-dependent Group Relative Value table is not read. A market store or history row written under the two-tab layout stays readable. Every row of a `Loans` book is in US dollars (D401). | Legacy multi-tab reading; exact matching (G-22); the `bloomberg_industry` and `bics` namespaces; every §1 calculation |
| Same ruling and exception, "as saved" and "initiates zero network refreshes" | Schedule ruling, D399, D406, D412. Adds to the sixth exception: "at 09:00, 13:00, 17:00 and 21:00 UK time on US business days the app may refresh that workbook's Bloomberg values through the Work PC refresh command and put Excel's refreshed save back in the desk's file, or, when that file is open in Excel, hold the refreshed values in its own store". After such a store-only refresh Coverage shows the refreshed values until the desk next saves the book. Static fields that refresh are shown from the latest every-field refresh in that store, not from the desk's file (D412). No Coverage request starts a refresh or a provider call. | Coverage reads values, computes only the enumerated arithmetic, and changes no identifier |
| Same ruling and exception, snapshot history | D388, D400, D408. For a `Loans` book with the schedule on, retention is on; a day's snapshot is a scheduled refresh chosen in D408's order, dated by the app's UK date and time, not by a date in the workbook. "Admin-controlled" still holds: an Admin switches the schedule on and may purge. | Daily, deduplicated history; history never backfilled before a later dated snapshot; history of other layouts |
| `AGENTS.md`, the one-generated-workbook bullet | Adds: "Putting Excel's own refreshed save of the desk's RV Book back in the desk's file (D399) is not a generated workbook: the app composes and re-serialises nothing." | Exactly one generated workbook, the Credit Snapshot; no workbook export as a completion requirement |
| `docs/rulings/2026-12-03-credit-snapshot-redesign.md`, CS-R10 and CS-R11 | D384, D409, D410, D413. In "Peers and relative value", "then each named peer" becomes "then the first ten loans of the run's relative-value peer set, in selection order"; when the set is larger, one line states how many are shown and that the full set is on the run's Evidence page. For those rows FIGI, ratings, margin, one-month change, year-to-date change and 3Y DM are copied from the run's extract as written and Mid is computed (the ninth exception, below); a cell the extract does not hold stays the analyst's. The peers CP-1C and CP-DR name are listed, as main lists them, in a separate block "Valuation peers" below the table. A run with no extract is drawn as before. | The reference index row; the issuer's instrument rows; gap G9 (`–` for net leverage, EBITDA margin, position); market cells elsewhere |
| Same ruling, CS-R6 ("No figure is computed on the Snapshot", line 197) and the mirror list ("Nothing is computed on the Snapshot", line 300) | D409. Each gains "except a relative-value peer loan's Mid (ninth exception, `docs/rulings/2026-12-07-last-items.md`)". | The Model sheet's four kinds of arithmetic; every other Snapshot figure shown by reference |
| `AGENTS.md`, the delivery bullet, after the eighth exception | D409. Adds, in short form: "A ninth exception (`docs/rulings/2026-12-07-last-items.md`, D409): on the Credit Snapshot a relative-value peer loan's Mid may be drawn as (Bid + Ask) / 2 from the run's RV extract, exact, labelled computed and listed on Sources with both figures; a loan missing either keeps the analyst's cell." Full text below this table. | The eight exceptions; "delivery adds no analysis" everywhere else |
| Same ruling and exception, §1.5 (`D-13`) | The comparator's representative-tranche rule, self-exclusion and three-issuer minimum are also used to choose a run's market peers (section 2). | `D-13`'s five dimensions and estimators on Coverage |
| `docs/TODO.md` item 26 | The per-run refresh covers only the rows the run requests (D378). Work PC acceptance: two witnessed refreshes with a row list and one controlled failure, with Bloomberg usage rising by about the requested cells; and for the schedule one witnessed day of four slots, a slot with the book open in Excel through its window (the store-only refresh, the desk's file unchanged), a start inside a slot's window, a run submitted during a slot, and one controlled failure, with the desk's file opening cleanly after each write. | Refresh recorded separately from the observation date; stale values withheld when a refresh fails |
| CP-1C method, rule 3 (`src/deploy_vii/methods/cp1c.md:20`) | Scope recorded here (D360, D384): rule 3 binds CP-1C's public-peer universe only. The method text is not edited in this work, so no model instruction changes; the Public-rows candidate feed is a follow-up with its own plan (spec §4.6). | CP-1C's universe rule and every other recorded omission |
| `docs/design/teams-cards/README.md` | The cap leaves the list of what is sent to Microsoft. | Everything else sent; Teams' own font and button colour |

`AGENTS.md` is 200 lines, at the cap `tests/test_repo_rules.py::test_instruction_files_thin`
enforces. Every `AGENTS.md` amendment above is folded into an existing line, or its bullet is
re-wrapped, so the file gains no line (as CS-R6 did). This record holds the full text.

Where each amendment is written. This record is the authority for every row above. So that a
reader of an amended file finds it, each file is also edited in the pull request that makes its
amendment true, never before: `AGENTS.md` and the run-start ruling take the wording quoted
above; the Credit Snapshot ruling takes the CS-R6, CS-R10 and CS-R11 wording; the pathway-caps
ruling and the three amended places of the coverage ruling (§3.1; "as saved" with the history
rule; §1.5) each take one dated line pointing to this section; `docs/TODO.md` and the Teams
README take their text. The CP-1C method is not edited. The plan names the task for each.

The ninth exception in full (D409). On the Credit Snapshot, for a peer row taken from the run's
relative-value extract, delivery may draw Mid as (Bid + Ask) / 2 when the extract line states
both as numbers. The arithmetic is exact and the result is not rounded. The cell is labelled
computed and its Sources line names the extract line with Bid and Ask as written. A line
missing either figure, or holding an error token in either, keeps the analyst's cell: never 0,
never one side alone. A Mid the extract itself states is copied, not computed. The exception
covers those peer rows only: not the reference index row, the issuer's own instruments, Coverage
or the issuer report.

No tenth exception is made (D413). The list of every relative-value peer loan that the previous
revision proposed for the issuer report's Securities page is withdrawn. The full selected set is
available only where source material is already drawn: the run's Evidence page and the trace
drawer.

## 4. Defaults that stand unless the owner overrides

| ID | Question | Applied |
|---|---|---|
| Q-R1 | Keep reading legacy multi-tab books? | Yes (D382) |
| Q-R2 | Apply the admin's tab-to-BICS table to `Desk Sector` values under the new layout? | No |
| Q-R3 | Are the sheet's `Industry` and `Sector` the BICS level 1 and level 2 names? | Treated as written; launcher pre-fill only when the pair is in the BICS list |
| Q-L1 | "Issuer trading" valuation now needs an equity ticker entered. Accept? | Yes |
| Q-C1 | With sign-in off, show cost figures? | Yes, as today |
| Q-C2 | Is the Signal AI monthly spend view within D363? | No |
| Q-T1 | Amber `#B45309` is a category colour in `DESIGN.md`; the Warning status mark is `#EA580C`. Use `#B45309`? | Yes |
| Q-T2 | Keep the pill word "Capped"? | Yes |
| Q-T3 | Keep the navy header band `#000533`, which is not a `DESIGN.md` token? | Yes |

Q-F1 and Q-F2 of the first draft are settled by D378 and D384. Q-D1, Q-D2, Q-R4 and Q-S1 of
the second are settled by D399, D400, D401 and D384. Q-D3 to Q-D6, Q-S2 and Q-S3 of the third
are settled by D406, D411 (Q-D4 and Q-D5), D408, D409 and D410.

## 5. A coordinator assumption and the previous revision's readings, as settled

**Coordinator assumption, which the owner may revisit: a run's refresh and a scheduled refresh
are not coordinated.** No lock is built between them. If a run's refresh collides with a
scheduled one on the Work PC, the run's refresh fails and the RV Book's values are withheld from
that run, as for any failed refresh; or the scheduled slot fails and Coverage keeps its last
good values. Neither stores a wrong value. With four slots in working hours a collision is
likely. The Work PC acceptance includes one, and a one-at-a-time lock is the follow-up if the
owner asks for it.

Applying D406 and D408–D411 left seven readings in the previous revision. The owner settled
them on 2026-12-07, as relayed by the coordinator: two are replaced (D412, D413) and five stand.

| ID | Reading in the previous revision | Why it was a question; the alternative | Outcome |
|---|---|---|---|
| Q-D7 | After a refresh that was not written to the desk's file (the book was open, or the refresh failed), the next refresh that day covers every field, not only the market fields. | Every refresh starts from the desk's file, which did not receive the static fields. On a day the desk keeps the book open, all four refreshes cover every field, about four times an ordinary day's Bloomberg requests for static fields. The alternative keeps the later refreshes to market fields and lets static fields in Coverage fall back to the file's older values. | Replaced by D412 (owner, 2026-12-07): D386 is kept. Only the day's first refresh that runs covers every field; every later one covers the market fields only, also after a store-only refresh. Coverage takes static fields from the app's own store, never from the older desk file. |
| Q-D8 | With the book open, a slot's one refresh runs at the last 10-minute check of its window: 12:50, 16:50, 20:50 or 23:50. | D406 as worded. On a day the book stays open, Coverage is refreshed up to 3 hours 50 minutes after each slot's time, and the day's historic price is the 17:00 slot's refresh taken at 20:50. The alternative is a shorter wait. | default stands (owner, 2026-12-07) |
| Q-D9 | "Notify the Admin" is a mark on Coverage for Admins and an entry in Market file settings. No Teams message or email is sent. | D406 names no channel. | default stands (owner, 2026-12-07) |
| Q-D10 | A book opened in Excel while a refresh is running: the finished refresh is kept in the app's store and the desk's file is not touched, as under D406. | D406 speaks of a book open at the slot. Revision 3 failed such a slot and discarded its refresh. | default stands (owner, 2026-12-07) |
| Q-V1 | "The report's relative-value view" is the issuer report's Securities page, where the relative-value section is drawn. The peer list is added under it, and needs the tenth exception of section 3. | Main has no view listing relative-value peer loans. Until this is confirmed the task is not briefed, and the full list is shown only in the run's review summary. | Replaced by D413 (owner, 2026-12-07): no report peer list and no tenth exception. The Credit Snapshot shows the top 10 ranked peers; the full selected set is available only on the run's Evidence page and in the trace drawer. |
| Q-V2 | The "Valuation peers" block of the Credit Snapshot holds the peer names CP-1C and CP-DR give, as main lists them, and no other cell. | D410 says the block is kept, not what it shows beyond the peers. | default stands (owner, 2026-12-07) |
| Q-S4 | Only peer rows get a computed Mid. The issuer's own loan rows keep the analyst's Mid cell. | D409 names the peer Mid. | default stands (owner, 2026-12-07) |

Other assumptions, applied without a question: SIFMA early-close days are not skipped; a failed
slot is not retried; a scheduled refresh may take up to 1,800 seconds until the Work PC runs are
timed; the index rows refresh in every slot; the candidate feed from RV rows marked Public to
CP-1C is a follow-up, not part of this work. Three come from applying D412: a first refresh that
ran and failed is still the day's first, so the later ones that day cover the market fields only
and Coverage's static fields stay those of the last successful every-field refresh, which may be
an earlier day's; "static fields" are the fields that refresh (Bloomberg formulas outside the
market fields), so a value the desk typed is still read from the desk's file; and a save by the
desk is still read whole, so until the next scheduled refresh Coverage shows that save.

## 6. What stays with the owner

Any override of sections 4 and 5; the Work PC acceptance of the per-run
and scheduled refresh and the Teams test-channel post; any live run; every merge. Also the
whole-book fallback of D414: if the Work PC command cannot restrict a refresh to rows or to
columns, every refresh would cover the whole book, which replaces D378 and D386 and relaxes
D358. Nothing is built on that fallback without the owner's ruling.

Not verified: this record was written from the coordinator's relay of the owner's answers, not
from the owner's own words, so each D-line and each "Approved" should be read against what the
owner said; the schedule ruling, the history ruling and the B4.1 review ruling have no ID in
the inputs; section 2A's detail (the last check of a window, the store-only refresh and what Coverage
shows after it, how Coverage's static fields are taken from the store under D412, the previous copy, D408 read by slot)
is the architect's reading; D402–D405 and D407 are not in the inputs and no rule here relies on
them; D411, D414 and D415 are recorded as the coordinator's on the coordinator's word; D412 and D413 are
recorded as the owner's on the coordinator's relay; that the full peer set can be read on the
Evidence page and in the trace drawer (D413) is not confirmed: read at `origin/main`
`799803503`, not run, the run's Evidence page and the Evidence Hub list a pinned source as a
file and do not draw its rows, and the trace drawer shows a citation's quote or excerpt (spec
F19); the owner answered with D421 (a download link for the pinned extract on the run's
Evidence page, built in plan B3.2), and the link itself was not run; the "stale" word on the Workbench status is the
architect's reading of the re-host, not an owner decision; the amended rulings' wording at the
places section 3 points to was located, not re-read in full; `AGENTS.md`'s line count was read, its test was not run; the real workbook, where it lives
and SIFMA's dates were not available; no code was run.

## 7. Coordinator rulings during the build (2026-12-08)

- D435: the launcher card keeps "N base modules" (AK-C18 reads it so).
- D440: C-b1a ships as C-b1a1 (typical time and depth, additive) and C-b1a2 (the cost gate with its replies, page and rule text).
- D442: the gate module `accounts/cost_visibility.py` and its unit tests ship in C-b1a1, unused until C-b1a2 wires them.
- D443: only whole runs are timed: a resumed run, or a run whose modules differ from its preset, does not count toward the typical time; a median under 30 seconds shows no time.
