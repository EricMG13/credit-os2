> **Archived.** This document records the previous setup process. Do not run its instructions or use it as evidence of current approval.

# Signal checklist

Used by the [go-live prompt](../WORK-PC-GO-LIVE-PROMPT.md). Each row is an outcome to prove and a
default method. Another method that proves the same outcome is allowed if the evidence cell says
which and why. Dropping a row needs the owner's approval first. Fill the evidence cell with:
passed, failed, blocked or dropped; date; browser; where the evidence is. **Who** is the automated
browser, a person, or the assistant. Rows with no gate are offline rows and run at no cost.
The checklist ends at gate 3: the owner signs it.

| # | Outcome to prove | Default method | Who | Gate | Evidence |
|---|---|---|---|---|---|
| S1 | Every Signal page works on real data shapes | Feed, groups, threads, digests, settings, issuer pages, the Filings tab, the market card and logos, in Chrome and Edge, empty and populated, on a pilot store | Automated browser | | |
| S2 | Importing the same feed file twice adds nothing the second time | `python -m deploy_workflow.signal --root "<PILOT-ROOT>" import --source <ID> "<LOCAL-RSS-OR-ATOM-FILE>"` twice; counts compared | Assistant | | |
| S3 | Roles hold in Signal | Reader cannot post or moderate; Analyst posts and comments; Admin manages sources; the AI cap is set only from the command line (`signal ai cap`), and Settings > AI shows state and notice, no spend or cap figure | Automated browser | | |
| S16 | Groups, posts, comments, moderation and source lifecycle work | On a disposable store: create a group, post, comment, moderate (hide and restore), add, disable and remove a source, and change settings and digests; a disabled user's session is refused; diagnostics persist across a restart; AI off and cap-reached cases use fakes | Automated browser, assistant | | |
| S4 | Hosted Signal runs locally without sign-in only on loopback | `--local-user` with a disposable `--accounts-dir` ([offline Signal ruling](../../rulings/2026-11-28-offline-local-work-pc-signal.md)); never behind the office proxy | Assistant | | |
| S5 | Messages and errors are in a log an analyst can find | `signal.log` in the application logs folder has timestamped lines for S2 | Assistant | | |
| S6 | RSS feeds are live | Owner approves the feed list; first fetch by the hosted loop witnessed; freshness and status shown on the page and in `signal.log` | Assistant, owner present | 2 | |
| S7 | SEC filings are live | Owner sets the contact with `signal filings contact` and approves each filing source; one known filer's filing appears with its source time | Assistant, owner present | 2 | |
| S8 | FRED and ICE market data are live | Owner confirms the licence terms ([market sources](../../rulings/2026-12-02-free-market-sources.md), [ICE series](../../rulings/2026-12-02-ice-bofa-series-kept.md)); the market card shows the approved series with dates and attribution | Assistant, owner present | 2 | |
| S9 | Signal AI is live within its cap | Owner sets the cap with `signal ai cap` ([Signal AI ruling](../../rulings/2026-11-25-signal-ai-pass.md)) and starts the service with `CREDIT_OS_SIGNAL_AI=1`; first pass witnessed; retained AI lines, digest and spend reconciled; opening a page causes no model call | Assistant, owner present | 2 | |
| S10 | Signal AI briefings still search after the web-search replacement | One briefing prepared with the replacement from Platform row P7; queries and sources retained | Assistant | 2 | |
| S11 | The vendor email bridge is live | [Vendor email bridge setup](#vendor-email-bridge-setup) below; one approved email from each bound domain ingested; one excluded email leaves no trace | Assistant, owner present | 2 | |
| S12 | Vendor content obeys its policy flags | A source with `--shared-excerpt 0 --ai 0` shows no shared excerpt and reaches no model | Assistant | | |
| S13 | Teams cards arrive and say only what is allowed | With the owner in the test channel and `CREDIT_OS_TEAMS_WEBHOOK` and `CREDIT_OS_TEAMS_LINK` set by name: started, report ready, stopped and weekday summary cards, each posted in the Teams light and dark themes (owner step D3 of #596), the result recorded in VERIFICATION.md; no cost on any card; link opens from a colleague's PC ([Teams ruling](../../rulings/2026-11-16-teams-run-cards.md), [last items](../../rulings/2026-12-07-last-items.md) D364) | Person | 2 | |
| S14 | Teams audit items R1-009 and C2-025 are re-checked | [Open proof list](../../audit/2026-11-16-final/output/7-send-off/work-pc-known-unverified.md): the sender count when Run changes is planned but a run stops first; the Run Start analyst-name help with Teams off | Assistant | | |
| S15 | Signal looks right | Visual sign-off of every page in S1 on the live service | Person | 3 | |

**Gate 3 sign-off:** owner, date, and any failed or blocked row accepted in writing.

## Vendor email bridge setup

Admin only, under the launch account, default off.

1. **Bind the allowlisted sender domains.** Each registration creates `vendor-email://<domain>`
   with shared excerpts and AI both off. Allowlisted: `creditsightsmail.com`, `spglobal.com`,
   `moodys.com`, `fitchsolutions.com`, `fitchratings.com`, `bloomberg.net`, `rbccm.com`,
   `morganstanley.com`, `ubs.com`, `bnpparibas.com` and `mail.marquee.gs.com`. Use the source ID
   the registration prints. Set a policy flag to `1` only after the firm's and the vendor's
   entitlement for that use is confirmed.

   ```powershell
   uv run --locked python -m deploy_workflow.signal --root "<ROOT>" sources add-vendor-email --domain "<domain>" --name "<label>" --by "<owner>"
   uv run --locked python -m deploy_workflow.signal --root "<ROOT>" sources set-policy <ID> --shared-excerpt 0 --ai 0
   ```

2. **Export from Outlook.** A PowerShell, Outlook COM or Power Automate export writes UTF-8
   `import_envelope/1` JSON (`schema`, `exporter_version`, `exported_at_utc`, an allowlisted
   `mailbox_folder`, and the base64 RFC 5322 message in `raw_eml_b64`). Write each envelope to a
   temporary file, then rename it into `<drop_dir>/incoming/<domain>/`. `<drop_dir>/.claiming/` is
   the watcher's. Restrict `<drop_dir>` and everything under it to the current user; symlinks
   and junctions are refused.
3. **Limits and exclusions.** An envelope is at most 2 MiB of JSON and 1,500,000 bytes of decoded
   message. Mail from `SyndTrak`; payloads containing `MNPI`, `Debtdomain`, `Private investor`,
   `desk is private` or case-sensitive `LOR`; non-allowlisted inline forwards or nested
   `message/rfc822`; unattested bare `.eml` files; and binary `.msg` files are excluded and
   deleted at once, with no stored copy and no content row. Prove one exclusion (row S11).
4. **Backfill and ingest.**

   ```powershell
   uv run --locked python -m deploy_workflow.signal --root "<ROOT>" ingest --email-drop-dir "<drop_dir>"
   uv run --locked python -m deploy_workflow.signal --root "<ROOT>" import-email --source <ID> "<file>"
   ```

Rules: [vendor email ruling](../../rulings/2026-12-05-vendor-email-corpus-and-signal-briefings.md).
