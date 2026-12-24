> **Archived.** This document records the previous setup process. Do not run its instructions or use it as evidence of current approval.

# Coverage checklist

Used by the [go-live prompt](../WORK-PC-GO-LIVE-PROMPT.md). Each row is an outcome to prove and a
default method. Another method that proves the same outcome is allowed if the evidence cell says
which and why. Dropping a row needs the owner's approval first. Fill the evidence cell with:
passed, failed, blocked or dropped; date; browser; where the evidence is. **Who** is the automated
browser, a person, or the assistant. Rows with no gate are offline rows and run at no cost.
The checklist ends at gate 3: the owner signs it.

Rules for this surface: the [Coverage workbench and RV book ruling](../../rulings/2026-12-05-coverage-workbench-and-rv-book.md)
as amended by [last items](../../rulings/2026-12-07-last-items.md). Coverage reads saved values.
Opening or using a Coverage page never starts a refresh, a network call or a model call.

| # | Outcome to prove | Default method | Who | Gate | Evidence |
|---|---|---|---|---|---|
| C1 | The desk's real RV book is read as saved | Give the app a copy-free read of the desk's maintained workbook through the Admin market file setting (confirm the control on the running app; record the route in `ENVIRONMENT.md`). Pick ten rows across the `Loans` and `Index & Sector RV` sheets before looking at the app; each value, date and identifier on Coverage equals the saved cell. The workbook's hash is the same before and after | Assistant, then person for the ten rows | | |
| C2 | No identifier is changed and no row is invented | For the ten rows in C1, FIGI, Bloomberg ID and names match the workbook; a blank cell shows as missing, never as zero | Person | | |
| C3 | A workbook in a refused layout says so | A two-tab `Universe` workbook is refused with a message; a legacy multi-tab workbook is still read (D382) | Assistant | | |
| C4 | Sector tabs map to BICS by the Admin table | Change one mapping in a pilot store; the issuer moves; restore it | Automated browser | | |
| C5 | Every Coverage view works on populated data | All five lenses, filters, sorting, issuer drill-down and the inspector drawer in Chrome and Edge at 1024, 1280 and 1440 px wide | Automated browser | | |
| C6 | Every computed figure is labelled and reconciles | For one figure of each ruled kind shown, the `computed` label is visible and the trace drawer's operands reproduce the figure by hand | Person | | |
| C7 | Thin cohorts are withheld | A cohort below the ruled minimum shows no statistic and names the gap | Automated browser | | |
| C8 | The issuer name opens the latest completed report | Click a name with a report; a name without one is plain text reading "No report yet" (D362) | Automated browser | | |
| C9 | RV history is kept only when the Admin turns it on | `Retain RV history` off: no history rows written. On: one snapshot per workbook date. `Purge stored RV history` leaves the current book intact. Owner confirms the firm's Bloomberg data-retention policy before it is turned on for live use | Assistant, owner | 1 | |
| C10 | The Bloomberg runner check reports the truth and starts nothing | [Prove the Bloomberg Coverage check on Windows](#prove-the-bloomberg-coverage-check-on-windows) below | Automated browser | | |
| C11 | The scheduled whole-book refresh behaves as ruled | Where the source holds it: one witnessed day of four slots, a slot with the book open in Excel (the desk's file left unchanged), a start inside a slot's window, a run submitted during a slot and one controlled failure; the desk's file opens cleanly after each write ([last items](../../rulings/2026-12-07-last-items.md) section 2A and its `docs/TODO.md` item 26 row). Where the source does not hold it yet, record "arrives by change pack; re-check the item" | Assistant, owner present | 2 | |
| C12 | The owner's work-PC answers for the refresh are recorded | Can the refresh command restrict a refresh to rows and to columns; can the saved book be read while Excel has it open; where does the file live (D414). A "no" on restriction goes to the owner; nothing is built on the whole-book fallback without a ruling | Owner | 1 | |
| C13 | Portfolio and mandate views reconcile | Reference holdings and the four-state mandate limits against the owner's exports for one portfolio; a boundary case against the approved table | Person | | |
| C14 | Coverage looks right | Visual sign-off of every lens on the live service | Person | 3 | |
| C15 | The desk's updated RV sheet is read as ruled | Load the desk's real book by C1's route. It is read, not refused; the rating pair shows both agencies; the notices on index rows with Members 0, on a sheet with no Currency column, and on loans whose currency is blank or not USD match the sheet ([spec](../../superpowers/specs/2026-12-14-rv-sheet-update.md) rules V7 to V9); no notice reads `Conflicting figi: -`. In the source viewer of a run already made with that book, the `Loans` page text shows no cell from Peer 3Y DM rightwards on the header row or below, and shows the `Not shown here:` line. If no run has been made with that book yet, record that and re-check this half on the first run made with it. Where the source does not hold this yet, record "arrives by change pack; re-check the item" | Assistant, then person for the match with the sheet | | |

**Gate 3 sign-off:** owner, date, and any failed or blocked row accepted in writing.

## Prove the Bloomberg Coverage check on Windows

From `<ADAPTED>`, open a new PowerShell session. Use a short disposable local pilot root, leave
live integrations unset, and start the ordinary loopback service. Repeat each check in Chrome and
Edge at `http://127.0.0.1:8765/coverage?view=rv-book`.

1. Run with the variable absent. Focus **Check Bloomberg runner** and press Enter. The result must
   say "Bloomberg runner is not configured." Focus stays on the button.

   ```powershell
   $PilotRoot = '<SHORT-PILOT-ROOT>'
   Remove-Item Env:CREDIT_OS_SECTOR_RV_REFRESH_CMD -ErrorAction SilentlyContinue
   uv run --locked python -m react_frontend --root $PilotRoot
   ```

2. Stop the service with Ctrl+C. Set `$env:CREDIT_OS_SECTOR_RV_REFRESH_CMD = '['`, launch again
   and select the check. Expect the same unconfigured result. Stop the service.
3. Use a valid command that would create a marker file if it were ever started. Select the check.
   Expect "Bloomberg runner is configured" and the note that the next authorised run using the
   maintained workbook performs the refresh.

   ```powershell
   $ProofId = [guid]::NewGuid().ToString('N')
   $Marker = Join-Path $env:TEMP "cos2-rv-$ProofId.txt"
   $Python = (Resolve-Path '.venv\Scripts\python.exe').Path
   $Probe = 'import sys; from pathlib import Path; Path(sys.argv[1]).touch()'
   $env:CREDIT_OS_SECTOR_RV_REFRESH_CMD = ConvertTo-Json -Compress -InputObject @($Python, '-c', $Probe, $Marker)
   uv run --locked python -m react_frontend --root $PilotRoot
   ```

   The RV rows are the same before and after the click. The browser's network record shows one
   GET to `/connected/sector-rv/status` per click, answering only `{"configured":true}` or
   `{"configured":false}`. Stop the service and run `Test-Path -LiteralPath $Marker`; expect
   `False`. Remove the variable from the session before leaving it.
4. Start the synthetic service on a separate short, empty root:
   `uv run --locked python -m proof.serve --root "<EMPTY-SYNTHETIC-ROOT>" --port 8765`. Open the
   same address and select the check. Expect "Bloomberg runner status could not be checked" and
   HTTP 404.
5. Keep the source `head`, browser versions, one screenshot per status, the response codes and the
   marker result. The real licensed refresh is proved in the
   [Report checklist](REPORT.md#sector-rv-on-the-work-pc).
