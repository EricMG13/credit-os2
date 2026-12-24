> **Archived.** This document records the previous setup process. Do not run its instructions or use it as evidence of current approval.

# Library checklist

Used by the [go-live prompt](../WORK-PC-GO-LIVE-PROMPT.md). Covers the listing, search, the
Evidence hub, history and the Run changes (CP-8) page. Each row is an outcome to prove and a
default method. Another method that proves the same outcome is allowed if the evidence cell says
which and why. Dropping a row needs the owner's approval first. Fill the evidence cell with:
passed, failed, blocked or dropped; date; browser; where the evidence is. **Who** is the automated
browser, a person, or the assistant. Rows with no gate are offline rows and run at no cost.
The checklist ends at gate 3: the owner signs it.

Run changes rules: [CP-8 history ruling](../../rulings/2026-11-30-cp8-history.md).

| # | Outcome to prove | Default method | Who | Gate | Evidence |
|---|---|---|---|---|---|
| L1 | The listing shows every admitted run and nothing else | Empty first launch; then the listing equals the admitted publications in the root, with issuer, pathway and date; quarantined or unpublished runs are absent | Automated browser | | |
| L2 | The issuer name opens the latest completed report | Click a name with a report; a name without one is plain text reading "No report yet" (D362) | Automated browser | | |
| L3 | Search finds what is there and only what the reader may see | Three search terms chosen from handoffs beforehand: each hit opens the right passage; a Reader sees nothing a Reader may not open | Automated browser | | |
| L4 | The Evidence hub is complete and linked | For one run: every source with its file name and hash; each excerpt opens; the original download's hash equals the intake hash; every tab opens | Automated browser, then person for one download | | |
| L5 | History and the calendar show the run's real record | History and Calendar for an issuer with two runs; each row opens its source row | Automated browser | | |
| L6 | Run changes obeys the history rule on fixtures | First run; same-issuer history across pathways; an ineligible issuer, case kind, date or custom module set; `--prior none`; an explicit prior; more than 25 eligible priors (latest 25 in order, overflow disclosed); pins stable on resume. Use the retained multi-run fixtures or the history tests | Assistant | | |
| L7 | Run changes works on the live rerun | After Report rows R7 and R10: the Changes page compares the Lite rerun with the Deep run of the same issuer, labels both pathways, and shows values, periods, assumptions, conclusions, sources and limitations for the immediate prior; three changed values checked against both handoffs | Person | 2 (through R10) | |
| L8 | Published reports survive a restart and a restore | Restart the service; reopen L4's run and one download. Repeat on the restored backup from Platform row P21 | Assistant | | |
| L9 | A signed-out visitor gets no report or source | Direct links to a report page and a source download after sign-out are refused | Automated browser | | |
| L10 | Direct links, Back and Forward, and keyboard use work | Deep links to a report page and a trace; Back and Forward; focus returns after closing a trace | Automated browser | | |
| L11 | The Library looks right | Visual sign-off of the listing, search, Evidence and Changes on the live service | Person | 3 | |
| L12 | The reader surfaces hold on this PC's setup | Clipboard copy from a trace, the installed fonts, forced-colours mode, desktop and narrow layouts, zero external browser requests in offline mode, and the legacy or static route and file-open tooling checked apart from the office app | Automated browser | | |

**Gate 3 sign-off:** owner, date, and any failed or blocked row accepted in writing.
