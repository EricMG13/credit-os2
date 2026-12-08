# To-do list

Open repository work, owner decisions and Work PC acceptance. Merge closes implementation.
Deployment and live evidence stay open until the checks for the relevant environment pass.

## Items only the work PC can close

The one list the [go-live prompt](work-pc/WORK-PC-GO-LIVE-PROMPT.md) reads at its open-items step
and writes results back to. Numbered rows point at the tables below, by section where a number
is used twice; `W` rows have no other entry. The detail of each stays in its own table or ruling.
The work PC fills the last column: done (with the evidence location), needs building, needs IT,
or needs owner decision.

| Ref | Item | Checklist | Result on the work PC |
|---|---|---|---|
| 7 | Entra registration, office address, trusted certificate and sign-in with real accounts from a colleague's PC | [Platform](work-pc/checklists/PLATFORM.md) P15–P18 | |
| 14 (sign-in) | IT's HTTPS reverse proxy with a fixed origin and request limits | Platform P15 | |
| 15 (sign-in) | The account store's Windows folder rule, run on the work PC | Platform P10 | |
| 25 | Session cookie on the dedicated HTTPS hostname | Platform P16, P18 | |
| Open decisions | Sign-in with no client secret; passcode rotation and wrong-attempt limit; the accounts folder | Platform P19 | |
| 13 | First live fetch by the hosted loop and first paid AI pass, each watched | [Signal](work-pc/checklists/SIGNAL.md) S6, S9 | |
| 14 (Credit Snapshot) | Bloomberg formulas in the Credit Snapshot workbook (parked; owner ruling first) | [Report](work-pc/checklists/REPORT.md) R21 | |
| 26 | Bloomberg refresh of the maintained RV workbook: witnessed refreshes and a controlled failure | Report R14; [Coverage](work-pc/checklists/COVERAGE.md) C11 | |
| W1 | Remove Brave and Tavily web search; replace with Copilot's native search if the Python service can call it, or an approved alternative. Tests on the work PC; patch back for repository review | Platform P7; Signal S10; Report R12, R13 | |
| W2 | Copilot Fusion as the default run model, with effort and a new speed setting; price confirmed and caps shown to bind; owner ruling names the configuration. Tests on the work PC; patch back for repository review | Platform P8; Report R6 | |
| W3 | The owner's work-PC answers for the RV refresh (D414, `docs/rulings/2026-12-07-last-items.md`) | Coverage C12 | |
| W4 | The desk's real RV book read as saved | Coverage C1, C2 | |
| W5 | Teams cards posted to a test channel in light and dark themes (#596 D3), no cost shown (D364), and audit items R1-009 and C2-025 | Signal S13, S14 | |
| W6 | Vendor email bridge bound, exporting and ingesting | Signal S11, S12 | |
| W7 | Windows limits on the external-PDF worker | Platform P13 | |
| W8 | The Bloomberg runner check on Coverage, in Chrome and Edge on Windows | Coverage C10 | |
| W9 | Four paid runs (Deep, one purpose pathway, Credit Screening, Lite rerun), USD 130 or less in total, excluding Signal AI (its own cap and gate 2), each submitted by a person | Report R7–R11; [Library](work-pc/checklists/LIBRARY.md) L7 | |
| W10 | Release built from a clean copy, copied to the shared folder, host running from it | Platform P23–P27 | |
| W11 | Module confidence scores on real runs. For the work PC's completed runs and W9's paid runs, list each module's score, band, `Source gate` and CRITICAL, MATERIAL and MINOR counts (`src/deploy_workflow/confidence.py`). On 2026-12-08, 274 of the 282 model-written handoffs stored on the development Mac scored Low or Insufficient Information. Most stated `partial` (score × 0.7) and one or more MATERIAL findings (each takes off 15 points and caps the score at 59). The module instructions define neither term. Confirm whether the same holds here; the remedy (a rubric in the instructions, or a ruling changing the formula) is an owner decision | Report R7–R11 | |
| #587–#596 | Pull requests open on 2026-12-08. Where one is not in the download: arrives by change pack; re-check the item | The rows each touches, named by the work PC | |

## Sign-in, accounts and landing page

Owner decisions, 2026-11-25:

- One computer runs the app. Colleagues open it from their own PCs at a web address on the
  office network and use the live app: reports, the library, Signal with posting, and paid runs
  (2026-11-26; this replaces "single machine, other users only have offline pages").
- Signal, the library and run start are one app in one process. Done: ericmg13/credit-os2#83,
  merged 2026-11-25.
- Sign-in uses Microsoft Entra ID with OpenID Connect. The authorization-code flow with PKCE is
  the one described in the note the owner attached.
- Token checking uses Microsoft's `msal` library, a new pinned dependency.
- Entra proves who the user is. A first sign-in makes a Reader; a passcode the owner sets
  makes the account an Analyst (Signal's writer) or an Admin (Signal's owner). Passcodes are
  stored as hashes only (`docs/rulings/2026-11-25-registration-passcodes.md`).
- Users with offline pages get Signal as a read-only snapshot of stories only. Threads and
  comments stay in the running service.

| # | Item | Where it can be done | Status |
|---|---|---|---|
| 1 | Landing page: one entry point for the library, run start and Signal, where sign-in is applied | This repository | Not started |
| 2 | Entra sign-in in the Python service with `msal`: identity checked server-side, a session cookie, and every API route and report or source download protected, not only the page controls | This repository, proved against a stand-in identity provider only | Merged in #119 and #129. Proven with the stand-in identity provider. Network activation remains open under item 7. |
| 3 | SQLite store for accounts, profile types, sessions and passcode hashes. No analytical data, no passwords | This repository | Merged in #108 and #119. Native Windows acceptance remains open under item 15. |
| 4 | Registration on first Entra sign-in: a first sign-in creates a Reader; a valid passcode makes the account an Analyst or an Admin | This repository | Merged in #129. Tested with the stand-in identity provider. |
| 5 | Replace Signal's display-name cookie (`deploy_workflow.signal.identity.current_user`) with the signed-in account, and move the owner's source and AI-cap powers into the browser | This repository | Merged in #131 and #133. Profile-gated run submission also merged in #135. |
| 6 | Read-only Signal snapshot for offline pages: stories only, no threads, comments or posting. May not be needed now that colleagues use the live app; owner to confirm | This repository | Not started |
| 7 | **Full deployment: Entra app registration limited to the organisation's own tenant, tenant and client ids, the network address, a certificate colleagues' browsers trust, any firewall rule, and a sign-in with real work accounts from a colleague's PC** | **Work PC only, with IT** | Not started |
| 8 | Security audit of the sign-in code with `cloudflare/security-audit-skill` once items 2 to 5 exist | This repository | Not started |
| 14 | Serve office users over the IT-managed HTTPS reverse proxy with a fixed public origin and request limits. | Repository implementation complete. Office IT owns deployment. | D-06 selected the proxy. The app and standalone Run Start listener bind to loopback. Offline proxy-origin, session and protected-route tests passed. Item 7 covers the trusted certificate and real tenant sign-in from a colleague’s PC. |
| 15 | Before sign-in can switch on (slice 3): the account store's folder check on Windows and for access-control lists, which slice 1 leaves unchecked (ruling R17 in #108); a person whose display name and bracketed name are both taken cannot register, and display names have no cap while Signal cuts user names at 60 characters (#108 pre-merge review L1, L2) | This repository; Windows check on the work PC | Done in #119 (folder rules in `store.open_db`: Linux POSIX ACL refused, Windows folder inside `%LOCALAPPDATA%`; display names first free of three candidates, at most 60 characters). Left: run the Windows rule on the work PC; macOS ACLs stay unchecked |
| 22 | **Before slice 3 ships:** `http_base` logs every request line with its query string at INFO, so `/auth/callback?code=…` would write the Entra authorization code to the log (#119 pre-merge review, Info A) | This repository | Merged in #129. The loopback regression checked access, parser and service errors. |
| 23 | Restrict the standalone Run Start listener to loopback before office rollout. | This repository | Complete. `tests/test_office_proxy_origin.py` checks refusal of network and wildcard addresses through the command and server entry points. |
| 24 | Slice 2's parked Low and Info items, in one batch after the last slice: a test for the order of the start-up checks; a simulated case-variant test that runs on CI's Ubuntu runner; `sessions.last_used_at` holds the sign-in time (rename, or say so before slice 5 shows it); a deleted store is re-created by the next request; `BEFORE ACCOUNTS` accepted as a display name; the store checks its own folder and file, not their ancestors; a quoted, escaped cookie value decodes to the same token; `_is_inside` can raise if `--root` vanishes mid-check, and the raw-spelling identity check has no test; small test tidy-ups (T1 I1–I3, T2 I1) (#119) | This repository | Merged in #147, with the other open sign-in Lows. Left: the store does not check its folder's ancestors (owner); display-name cuts can split a grapheme (no standard-library segmentation; a dependency would need a ruling) |
| 25 | Slice 3's session cookie: no other cookie name may contain `credit_os_session` (any second occurrence signs the request out), and its attributes must settle cookie tossing from another localhost port, which can overwrite the session with an attacker's own valid token (#119 security review I2, I5) | This repository | Offline guard implemented in slice 3. The flow cookie uses a distinct name, and the ordinary HTTP launcher refuses configured sign-in. The loopback proof runs the real flow with an explicit test provider. Real activation on a dedicated HTTPS hostname is work-PC rollout, outside this build. |

Items 2 to 5: draft spec `docs/superpowers/specs/2026-11-26-sign-in-and-accounts.md`.

Until item 7 is done on the work PC, sign-in is proved only against a stand-in identity
provider and must be labelled with that scope in VERIFICATION.md.

## Signal, after the one-process change

Left by ericmg13/credit-os2#83 (merged 2026-11-25). The approved background-fetch exception to audit R8 is already recorded in:
`docs/rulings/2026-11-25-signal-fetches-in-app-process.md` and the amendment to
`docs/rulings/2026-11-25-signal-ai-pass.md`.

| # | Item | Where it can be done | Status |
|---|---|---|---|
| 9 | Give analysts a persistent timestamped log for hosted Signal messages and errors. | This repository | Complete. The hosted process writes a rotating `signal.log` in the application logs directory. `tests/test_hosted_signal_log.py` covers the installed handler. Item 13 covers the first witnessed live fetch. |
| 10 | Drive hosted Signal in a real browser: feed, groups, threads, digests, settings, issuer pages, the Filings tab, the market card and logos | This repository | Not started |
| 11 | Verify GBP and CHF amounts, unavailable conversion rates and source traces in the issuer library. | This repository | Closed on `7ec20130b`. Five Chrome cases in `tests/test_reporting_currency_proof.py` passed with synthetic issuer handoffs, including the missing-rate limitation and the Evidence locator. |
| 27 | Previously reported Signal run-once failure with AI off and two stories in scope | This repository | Passed at 06e1c997 with locked web dependencies and a loopback app. Review related #150 changes during integration. |
| 12 | Independent review of the parts PR 83 listed as unreviewed: the logo service and the React wiring for issuers, filings, the market post and logos | This repository | Not started |
| 13 | First live fetch by the hosted loop, and the first paid AI pass, each watched | Work PC, owner present | Not started |

Owner actions before Signal's sources and AI are switched on (none is taken by the build):

- Approve feeds from `docs/design/2026-11-25-signal-source-list-draft.md`.
- Filings: set the SEC contact with `signal filings contact`, then approve each filing source.
- Market post: confirm ICE's terms for the ICE BofA spread series, then propose and approve it.
- AI pass: set the cap with `signal ai cap` (at most USD 25 a month) and start the application
  with `CREDIT_OS_SIGNAL_AI=1`.

## Credit Snapshot workbook

Owner, 2026-11-26: Bloomberg is not installed on this Mac, so cells fed by Bloomberg formulas
cannot be populated here, and formulas other than arithmetic stay unfilled. The spec
(`docs/superpowers/specs/2026-11-25-deliverables-credit-snapshot.md`, R4 and R9b) keys the
Bloomberg-fed cells on each instrument's FIGI, extracted from the RV book; that extraction, of
the FIGI and the Bloomberg ID, merged in #124. The current deployment acceptance uses the maintained RV workbook as an input under item 26.

| # | Item | Where it can be done | Status |
|---|---|---|---|
| 14 | **Bloomberg formulas in the Credit Snapshot workbook: the Bloomberg-fed cells (R4) filled by formulas keyed on each instrument's FIGI or Bloomberg ID cell** | Owner ruling, then Work PC if applicable | Parked. `AGENTS.md` permits the one Credit Snapshot workbook, and `docs/rulings/2026-12-03-credit-snapshot-redesign.md` is the ruling for its redesign; only the formulas stay work-PC work. The formulas must treat the placeholder word `FIGI` in a FIGI cell as blank (CS-R11). |

## Bloomberg refresh for Sector RV inputs

At Work PC setup and sync, remind the analyst to replace the development replay with the
maintained formula-bearing workbook and verify its Bloomberg connection before live use.
Run start should show that reminder when the test replay is selected for a live run and show
the Bloomberg reset and refresh status when the maintained book is selected.

| # | Item | Where it can be done | Status |
|---|---|---|---|
| 26 | Reset and refresh the maintained Sector RV input on each live run using the book. Record the refresh separately from the market observation date and withhold stale values when refresh fails. | CP-OS integration here, licensed Excel on the Work PC | Adapter implemented and verified offline with per-run snapshots and failed-refresh handling. RV-11 keeps the historical replay local. Work PC acceptance still requires two witnessed authenticated refreshes and a controlled failure with the maintained book. |

## Left by the 2026-11-26 High fixes

Left by ericmg13/credit-os2#114 (H3 CP-3C currency, H6 stated basis points; merged 2026-11-26).

| # | Item | Where it can be done | Status |
|---|---|---|---|
| 15 | Write the two `VERIFICATION.md` entries proposed in ericmg13/credit-os2#114's body (H3, and the H6 fidelity check) | This repository, by the coordinator | Recorded in VERIFICATION.md with the original #114 synthetic proof scope. |
| 16 | `tests/test_cp2_scorecard.py::test_a_heading_and_a_tag_for_one_register_count_as_two` fails on main at `ef005f64` ("expected a fault") and is not in `tests/known-failures.txt`. Find the cause and fix | This repository | Resolved by #122. The current test expects one register for a heading and its adjacent table-id tag. The 190-test CP-2 scorecard suite passed at 06e1c997. |
| 17 | Earnings-delta lead (`earningsDeltaData.ts`): a stated change outside the ruled `bp`/`bps`/`basis points` words, such as `+1 basis point`, `+50 bps YoY`, `+50 bps, reported` or `+50 basis pts`, is still drawn in percentage points, 100 times the change. Widening the words needs an owner ruling | Owner decision, then this repository | Complete under D-02. Widened stated basis-point recognition in `earningsDeltaData.ts` (`bp`/`bps`/`basis point`/`basis points`/`basis pt`/`basis pts`, case-insensitive, with trailing qualifiers) while preserving written wording verbatim; covered by synthetic fidelity and render tests in `earningsDeltaData.fidelity.test.ts` and `earningsDelta.test.tsx`. |
| 18 | CP-3C: a currency code in lower or mixed case on a due T3D.2 row (`eur`) is unread by `currency_of`, so it counts as foreign and `Maturities due` is not checked while `Funding gap` agrees. Decide whether `currency_of` should read such codes | Owner decision, then this repository | Decision needed |
| 19 | Small test and code tidy-ups from PR 114: the earnings-delta render test asserts with `toContain` rather than exact text; `digits.replaceAll(",", "")` is repeated four times in the `AMOUNT` branch | This repository | Complete under D-02. Deduplicated `digits.replaceAll(",", "")` via `parsedNumber` in `earningsDeltaData.ts` and tightened the basis-point render fidelity assertions in `earningsDelta.test.tsx` to exact `.toBe(...)` checks. |

## Copilot context, after the 1M change

Left by the reviews of branch `claude/copilot-1m-context-795226` (2026-11-26). All predate that
change or fall outside it.

| # | Item | Where it can be done | Status |
|---|---|---|---|
| 20 | Use the measured Opus prompt size in the Copilot context guard. | This repository | Complete under D-08. The Opus estimate is 2.39 bytes per token. Adapter and pricing regressions passed on `7ec20130b`. |
| 21 | Record reader spend and stop when a settled call exceeds its reserved amount. | This repository | Complete under D-09a. CP-OS keeps one upfront hold per call, records the total actual charge including a second model request, then stops on an overrun. The excess can occur on the settling call. |

## Open decisions

- Whether a sign-in with no client secret is allowed for a network address under the
  organisation's Entra settings. To be confirmed on the work PC.

- Passcode rotation and the limit on wrong attempts (left open by the passcode ruling): the sign-in
  spec proposes five wrong attempts an hour and that a new passcode does not change existing
  accounts. Owner to confirm.
- The account store's folder (`CREDIT_OS_ACCOUNTS_DIR`): a folder on the machine's own disk,
  not the shared folder. Owner to name it on the work PC.
