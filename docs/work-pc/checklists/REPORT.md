> **Archived.** This document records the previous setup process. Do not run its instructions or use it as evidence of current approval.

# Report checklist: a case from intake to publication

Used by the [go-live prompt](../WORK-PC-GO-LIVE-PROMPT.md). Covers Run Start, CP-OS, Copilot,
in-run research (CP-DR), the Bloomberg RV refresh, the issuer report pages and Deliverables. Each
row is an outcome to prove and a default method. Another method that proves the same outcome is
allowed if the evidence cell says which and why. Dropping a row needs the owner's approval first.
Fill the evidence cell with: passed, failed, blocked or dropped; date; browser; where the
evidence is. **Who** is the automated browser, a person, or the assistant. Rows with no gate are
offline rows and run at no cost. The checklist ends at gate 3: the owner signs it.

Money rule for every row: the assistant and the automated browser stop at the summary. A person
signed in with any role (no role sees a price or cap, F-5) approves the summary and presses Submit, after gate 2
([Submit ruling](../../rulings/2026-11-11-run-start-submit.md)).

| # | Outcome to prove | Default method | Who | Gate | Evidence |
|---|---|---|---|---|---|
| R1 | Run Start takes real files | Windows file chooser, folder upload and drag and drop with corpus files; duplicate, empty, unsupported, unreadable and misdated inputs each get a clear reason; source hashes shown | Automated browser; person for the native chooser | | |
| R2 | Cancelling or failing approval never queues a run | Cancel at the summary and at the confirmation; Run activity shows nothing new and no spend | Automated browser | | |
| R3 | Every pathway prepares in the ruled order with the ruled cap | Prepare Lite, Full, Deep, the five purpose pathways, Credit Screening and one Custom selection without `--live`; module order, gates and caps match [AGENTS.md](../../../AGENTS.md) and the rulings it cites; no provider call recorded | Assistant | | |
| R4 | Run states are truthful | Queued, running, completed, stopped, refused, capped, interrupted and resumed, with duplicate refusal and restart recovery, on the bundled synthetic cases; no call or charge repeated; the turn-limit and `context_limit` stop reasons shown as such; after compaction or output-limit truncation the run resumes with no dropped tool turn and no repeated charge (#589) | Assistant | | |
| R5 | Public filings are fetched at Run Start as ruled | With the SEC contact set: a known registrant, later filings excluded, agreement exhibits treated as such, fallback to upload when the fetch fails, zero spend before Submit ([filings ruling](../../rulings/2026-11-30-public-filings-at-run-start.md)) | Assistant, owner present | 2 | |
| R6 | The Copilot seat works under the launch account | Preflight with the approved runtime ([Copilot setup](../../COPILOT.md)); advertised models and efforts recorded; Fusion offered as default (Platform row P8); review-only behaviour when the seat is absent; `COPILOT_CLI_PATH` set, and `COPILOT_GITHUB_TOKEN` or `COPILOT_USE_GH_LOGIN` chosen by the owner (names only); whether the seat offers the Opus 1M long-context tier and whether its prices match the hold rates, recorded (#589) | Assistant | 2 | |
| R7 | The Deep run completes within its cap | Gate 2, a person submits; retained requests and responses, tool calls, model and effort, spend at or under USD 50, accepted handoffs, published pages reconciled | Person submits; assistant reconciles | 2 | |
| R8 | One purpose pathway completes within its cap | As R7 on a different issuer, USD 20 | Person submits; assistant reconciles | 2 | |
| R9 | Credit Screening completes within its cap | As R7 on a different issuer, USD 10 | Person submits; assistant reconciles | 2 | |
| R10 | The Lite rerun completes within its cap and feeds Run changes | The Deep issuer again with its 2026 documents added, USD 20; result checked in the [Library checklist](LIBRARY.md) row L7 | Person submits; assistant reconciles | 2 | |
| R11 | The four paid runs total USD 130 or less, excluding Signal AI (its own cap and gate 2) | Sum of recorded spend from R7 to R10 | Assistant | | |
| R12 | In-run research searches through the approved replacement only | On R7: the summary's stated destinations equal the requests actually made; queries, sources and the date cutoff retained; a query carrying a file name or a source figure is flagged; no Brave or Tavily request ([CP-DR ruling](../../rulings/2026-11-29-cpdr-host-web-search-and-pdf.md)) | Assistant | 2 | |
| R13 | Issuer news (CP-NEWS) works with the replacement | Where the pathway holds it: the sealed news pack, and vendor links shown only on Evidence and in the trace drawer ([CP-NEWS ruling](../../rulings/2026-12-05-cpnews-issuer-news-module.md)) | Assistant | 2 | |
| R14 | The Bloomberg RV refresh runs per run and tells the truth | [Sector RV on the work PC](#sector-rv-on-the-work-pc) below | Assistant, owner present | 2 | |
| R15 | The report pages are populated from the run's own handoffs | Overview, Changes, Modules, Forecast and Evidence for R7: three values chosen beforehand, each with period, unit and limitation, match the handoff exactly; rounded figures show the written value in the trace drawer | Person | | |
| R16 | Source references stay where they belong | Source references, file names and hashes appear only on Evidence and in the trace drawer; one trace control per paragraph, row or figure | Automated browser | | |
| R17 | True zero, missing, and mixed units are kept apart | One true zero beside a missing value; two periods with differently stated units; reported leverage beside a covenant test, marked as not the tested ratio | Person | | |
| R18 | Deliverables shows tiles and the Thesis composer only | No other file's contents shown; blocked exports give a reason | Automated browser | | |
| R19 | The Credit Snapshot opens in the browser and matches | Open the interactive HTML Credit Snapshot in a browser tab; its Model figures match the handoffs; Edit mode changes and Save HTML reopen offline in Reader mode; no Excel workbook is generated anywhere ([ICS ruling](../../rulings/2026-12-14-interactive-html-credit-snapshot.md)) | Person | | |
| R20 | Purpose reports print | Each supported purpose report through the browser's print dialog; pagination checked | Person | | |
| R21 | Bloomberg formulas in the Credit Snapshot | Retired by the owner, 2026-12-14: the workbook is replaced by the interactive HTML Credit Snapshot ([open list](../../TODO.md), item 14; ICS ruling). Nothing to test; build nothing | Owner | | |
| R22 | Charts, the HTML Model and calculation JSON download intact | Download each for R7 and compare with their inputs | Assistant | | |
| R23 | The report looks right | Visual sign-off of every report page and Deliverables for R7 on the live service, with Impeccable run on the rendered Windows candidate | Person | 3 | |
| R24 | No role sees a cost while the server cap still binds | Sign in as each role (Reader, Analyst, Admin and local-user); open Run Start, the summary, the resume preview, the run page, run detail and the report record: no cap, estimate, meter, spend, USD or `X-Shown-Cap` header anywhere; the prepared run record still carries the server cap. Stop at the summary: the automated browser never submits | Automated browser | | |
| R25 | Launcher pathway cards show typical time and module count | A clock icon with the typical time ("~N min" or "~H h M min") appears on a card only once 5 whole-pathway runs of that pathway have finished, else "Not yet timed"; Custom shows "Time varies"; each card shows its module count; no depth bar, price or cap is drawn | Automated browser | | |
| R26 | Registered model tools work offline | For each module, `list_sources`, `read_pages`, `calculate`, `write_handoff` and the host search tools each proven offline; one `calculate` result checked against a hand-calculated Decimal value; record which the real seat later dispatches | Assistant | | |
| R27 | Pathway routing is proved on the bundled fixtures | Run the bundled synthetic Full with and without an executed agreement, and the Custom Structural priority walkthrough; Relative Value, Covenant & Refinancing, Distressed & Restructuring, Earnings Update and Portfolio Decision each checked for module order, dependencies, scoped legal phase and gates against the rulings; where the canned launcher cannot execute a pathway or module, use the existing bounded fixture suite and say so | Assistant | | |
| R28 | Research and fetch tools respect their limits | `search_source`, `read_handoff`, `edit_handoff`, the guarded public fetch and SEC lookup tools, and host `web_search`, `sec_efts_search`, `signal_search`, `write_research_plan` where offered: source scope, paging and cursors, missing values, a rejected and a repaired output consumed by the downstream module, a denied private query, unsafe or unavailable destinations, and a dated fetched excerpt; record which were tested only offline | Assistant | | |

**Gate 3 sign-off:** owner, date, and any failed or blocked row accepted in writing.

## Sector RV on the work PC

Replace the development replay with the desk's maintained, formula-bearing RV workbook before any
live run uses it. The historical replay is for offline proof only and stays local.

**The refresh command.** Read `src/deploy_workflow/sector_rv_refresh.py` and its callers in
`<ADAPTED>`. Reuse the refresh wrapper `RBOT-HTML-main` already has, if it has one. Set
`CREDIT_OS_SECTOR_RV_REFRESH_CMD` for the launch account to the executable or a JSON argument
array. The service appends its own arguments (at the time of writing `--input`, `--output`,
`--run-id` and `--as-of`; confirm in the source, which may also pass a row list under D378) and
runs it with a bounded timeout. The wrapper must use the licensed, signed-in Excel and Bloomberg
session, reset and refresh the formulas for that call, wait for the required cells to resolve,
save the staged output, and report truthful JSON: `ok`, `reset_confirmed`, a current UTC
`refreshed_at`, and a safe failure reason when it fails. Confirm the launch account can reach
that desktop session after a restart. If there is no real wrapper or licensed session, report
the gap and the exact prerequisite; do not simulate a refresh.

**What to prove (row R14).** Two consecutive witnessed refreshes, each with its own
`sector-rv-refresh.json` receipt and snapshot hash, with Bloomberg usage rising by about the
requested cells. One dated instrument observation and its limitation followed through the
modules that use it and into the report. Refresh time recorded separately from the observation
date. A quote dated after the run's cutoff is withheld; if any consumer accepts it, record a
fidelity failure and stop using that path live until it is repaired. One controlled failed
refresh with a stale cache: dependent figures are withheld and the analyst sees why. Resume keeps
the pinned inputs. Acceptance wording: [open list](../../TODO.md) item 26 and
[last items](../../rulings/2026-12-07-last-items.md) section 3. The Coverage page's runner check
is in the [Coverage checklist](COVERAGE.md#prove-the-bloomberg-coverage-check-on-windows).
