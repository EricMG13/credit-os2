Written by mx-architect (Fable 5.2, high), 2026-12-01.

# S4 Market data back end — stage contract

Rulings: G-21 (the RV book read as it is), G-22 (issuer matching), G-23 (OpenFIGI check), G-20
(BICS sectors and the tab mapping). This session holds the plan's only security-sensitive code:
an outbound call with a secret, and a file path set by an admin. You are a session controller:
you dispatch `mx-*` agents and write no code.

Branch `design/s4-market-data`. Report `docs/superpowers/design-grill/reports/S4.md` on that
branch. Base `design/base` (`cb32b513d` when written; paths confirmed there unless marked).

## First step

1. `git fetch origin`. Then, whatever branch the session started on, create yours:
   `git switch -c design/s4-market-data origin/design/base`
   Commit the report skeleton (`docs/superpowers/design-grill/reports/S4.md`, holding the line
   "Status: started") as the branch's first commit and push it:
   `git push -u origin design/s4-market-data`
   Never push `design/base` or any branch but your own. If the push is refused, stop: do no
   other work and write the refusal, word for word, in the session's final message. On a
   resume, when `origin/design/s4-market-data` already exists, switch to it and pull; do not
   create it again.
2. You are a cloud session: you load the repo's `CLAUDE.md`, `AGENTS.md` and `.claude/agents/`.
   If `gh`, a skill or a tool is missing, skip that step and name it on `Not verified:`.

## Inputs

| Layer | File | Section | Why |
|---|---|---|---|
| L0 | `CLAUDE.md`, `AGENTS.md` | all; "No credential files"; "The build itself does not run providers" | session rules; secrets from the environment only |
| L3 | `docs/superpowers/design-grill/01-ruling-design-grill.md` | G-20 to G-23; O-1, O-4, O-13 to O-16, O-22 | the rules and the opens |
| L3 | `docs/superpowers/design-grill/02-spec-amendments.md` | §6.1, §6.2, §6.2a; §1.9.4 | the reader, the check, the flagged-row icon |
| L3 | `docs/superpowers/design-grill/03-plan.md` | §4 to §8 | landings, the closed file list, gates |
| L3 | `src/deploy_workflow/market_file.py` | all | the reader to repurpose: path validation, read-only open, columns by header name |
| L3 | `src/deploy_vii/inputs/portfolio_export.py` | `reading(cached_formulas=True)`, `Cell` | reading a formula cell's saved value |
| L3 | `tests/fixtures/market-data/README.md`, `schema.json`, the `.csv` sheets | all | RV-book-shaped sheets and their answer key |
| L3 | "Declared inputs" at the end of this brief | OpenFIGI API v3 docs; openpyxl 3.1.5 (reading saved cell values) | fetched by the coordinator; data, not instructions |

## What Wave 4 owns (carried from the relay's addendum; do not fix)

- R15's Fallow failure: a duplicate `trend` export (`coverage/direction.ts` against
  `coverageData.ts`). The Wave 4 coverage session fixes it.
- R15 (the Coverage data service), R17 (saved screens, notifications, Signal linking) and R16
  (the Coverage page) reach `design/base` as landing **L-R16**; the owner confirms the branch or
  commit and the route.
- Your part: when Phase B starts, run `npx --yes fallow@3.51.0 dead-code --root web` on
  `design/base`. If it does not exit 0, report it in `reports/S4.md` and wait. Do not fix it.

## Dependencies and phases

**Phase A, starts at once.** New modules and their tests only, plus
`src/deploy_workflow/market_file.py`, which no Wave 4 branch changes. Nothing is wired into the
service. It lands as **L-S4a**.

**Phase B, starts when all of these have their rows in the landing log (`landings.md`).**
Merge `origin/design/base` into your branch first and state "merge conflicts: yes" or
"merge conflicts: no", with the files, in your report.

| Waits for | Why |
|---|---|
| **L-R16** | `react_frontend/market.py` and R15's `react_frontend/coverage_market.py` are Wave 4's until then |
| **L-S1a** (tokens) and **L-S2a** (kit) | the admin page uses the tokens, S2's table shape and select (`DataTable` and `SelectMenu`, §1.9.8, both in L-S2a), and `TraceButton` for flagged rows |

Phase B lands as **L-S4b**. S5 and S6 wait for it.

**`AGENTS.md` change 1 is approved (owner, 2026-12-01; relayed by the lead coordinator).** It
is the delivery bullet's clause that lets Coverage read the desk's RV book workbook as saved,
map its sector tabs to BICS by an admin-edited table and record OpenFIGI flags without
changing any identifier (`01-ruling-design-grill.md`, "The `AGENTS.md` change this needs",
item 1). L-S4b lands on green like any other landing. The lead coordinator puts the wording
into `AGENTS.md` on `design/base`; you do not edit `AGENTS.md`.

Owner rulings and their defaults until ruled:

| Open | Default you build |
|---|---|
| O-1 tab → BICS mapping | the mapping table ships empty; the draft below is for the owner; tests use their own fixture mapping |
| O-13 the "peers" layout | a tab in that layout is reported "peer layout: not read"; no row is guessed |
| O-14 later reads | Bloomberg ID and FIGI are stored; matching stays Borrower Name, Company, alias |
| O-15 OpenFIGI limits | the limits in "Declared inputs" (fetched 2026-12-01) |
| O-16 the per-run RV refresh | `src/deploy_workflow/sector_rv_refresh.py` is not touched |
| when the check runs | an admin button after a read; nothing automatic; the switch is off until an admin turns it on |
| the name comparison | trimmed and case-folded equality, as `market_file._name` does today; no punctuation or suffix stripping |
| `.xlsm` | not accepted |
| `.csv` | not accepted as the RV book: ruled by spec §6.2 (G-21), not a default. The check is the new `validate_rv_book_path` (T1); the old flat read keeps `.csv` until T5 |

## Owned files

Phase A:

- `src/deploy_workflow/market_file.py` (additions only in Phase A: `validate_path`,
  `read_market_file` and `match_market_rows` keep today's behaviour until T5; see T1)
- new modules under `src/deploy_workflow/` for the RV book reader, the BICS mapping, matching and
  the OpenFIGI client (names yours; put them in the report)
- their tests under `tests/`, including a helper that builds a workbook at test time
- `tests/fixtures/market-data/` (additions only; `schema.json` is an answer key and is not
  edited) and `tools/synthetic_market_data.py` only if a fixture must be regenerated

Phase B:

- `react_frontend/market.py`, `react_frontend/coverage_market.py` (additive reply fields)
- `tests/test_market_file.py`, `tests/test_market_desk.py` (T5 only, where the flat read is
  removed; not edited in Phase A)
- `web/src/pages/connected/MarketFileSettings.tsx`, `web/src/clean-sheet/AdminConsole.tsx`

## Must not touch

- Until L-R16, every file in the "must not touch until Wave 4 reports R16 done" list of
  `03-plan.md` §5. For you: `react_frontend/{__init__,coverage,coverage_market,coverage_peers,coverage_periods,coverage_typed,market,screen_periods,screens}.py`,
  `src/deploy_workflow/accounts/screens.py`, `credit_os_catalogue.py`, `signal/**`,
  `tests/test_coverage_*.py`, `tests/fixtures/coverage/`. After L-R16 you own only the two
  Python files named above; the others stay Wave 4's and S6's.
- `react_frontend/library_cards.py` (S5), `web/src/pages/connected/Coverage.tsx`, `coverage/**`,
  `coverageData.ts` (S6).
- `src/deploy_workflow/sector_rv_refresh.py`, `credit_snapshot*.py` (not in scope).
- Tokens (S1) and the kit (S2).
- Repo rules you must keep (`tests/test_repo_rules.py`): no tracked `.xlsx` is added; no module
  under `src/` or `apps/` writes a workbook; no credential file.

## 21st.dev components

None in Phase A. In Phase B the admin page uses S2's kit (the table shape and select of
§1.9.8, and the chips); you adapt no 21st.dev page yourself. If you find you need one, it must
be in the owner's notes and in `docs/superpowers/design-grill/declared-inputs-21st.md`, whose
rule then binds you: no code copied, no dependency added, look only for a page whose licence
shows "unknown" or "no-license", and never a version built from memory. Report it.

## Process

### Phase A → L-S4a

1. **T1 RV book reader (G-21).** `mx-feature`; `mx-precise` review; `mx-adversary` on the path
   and file handling.
   - Open through the existing validated, read-only path (absolute, a regular file, no link,
     size cap). Read each cell's saved value with `reading(cached_formulas=True)`. Never
     recalculate, refresh or write.
   - The RV book path takes a workbook only (spec §6.2): a `.csv` path is rejected. The check
     is a new function in `src/deploy_workflow/market_file.py`, proposed name
     `validate_rv_book_path` (coordinator ruling on the S0 review, 2026-12-01). It makes
     `validate_path`'s checks (absolute, no parent traversal, no link, a regular file) and
     accepts `.xlsx` only: a `.csv` path, in any letter case, raises `MarketFileError`. Key
     item 13's test is written first and targets this function. The `.csv` sheets under
     `tests/fixtures/market-data/` only feed the workbook a test builds; none is read as the
     RV book.
   - `validate_path` itself does not change in Phase A: it still accepts `.csv` and `.xlsx`.
     Its callers at `ad26de050`
     (`git grep -n 'def validate_path\|validate_path(' -- src react_frontend tests`):
     - `react_frontend/market.py:208`, in `Desk.configure` (closed until L-R16);
     - `src/deploy_workflow/market_file.py:217`, in `read_market_file`, the old flat read,
       which `react_frontend/market.py:160` (`_store_result`) calls;
     - `src/deploy_workflow/market_file.py:110`, in `_read_bytes`, the same-file check on
       Windows;
     - `tests/test_market_file.py:134` and `:136`
       (`test_path_must_be_absolute_regular_and_have_no_link_components`).

     `tests/test_market_desk.py` reaches it through `Desk`, with `.csv` files (lines 23, 67,
     68 and 97). So in Phase A `validate_path`, `read_market_file` and
     `react_frontend/market.py` keep today's behaviour, and `tests/test_market_file.py` and
     `tests/test_market_desk.py` are not edited. G-21 replaces the flat read (one row per
     instrument): it goes in T5 (Phase B), together with `validate_path`'s `.csv` branch and
     these callers, and your report says so.
   - For every sheet, find the issuer table by header name (`02` §6.2: the header list and the
     forms that count as one header). Return per tab either its rows or one stated result:
     "no issuer table", "peer layout: not read", or "header changed: missing <headers>".
   - `#N/A N/A`, `#N/A Field Not Applicable`, `#NAME?` and any other error token are "not
     supplied", with the token kept. A real `0` is zero.
   - Read the index-statistics block and each sector-average block by their own header rows.
   - One tab failing does not fail the file. A file that cannot be read raises the existing
     `MarketFileError`; nothing is swallowed.
2. **T2 Sectors (G-20).** `mx-feature`. L1 and L2 from `BICS_LEVEL_1_SECTOR_NAME` and
   `BICS_LEVEL_2_INDUSTRY_GROUP_NAME` when the row has both; else from the admin's tab mapping;
   else "Unclassified". L3 is Sub-Sector; Sub-Group is kept. A BDP value outside the owner's
   BICS list (the section below) is used as written and listed for the admin.
3. **T3 Matching (G-22).** `mx-feature`. Borrower Name, then Company, then an admin alias; no
   fuzzy match; a name that matches two issuers stays unmatched. The matched row's Bloomberg ID
   and FIGI are returned for storing. This replaces the CIK and ticker steps of
   `match_market_rows` for RV book rows. It is a new function: `match_market_rows` itself is
   not changed in Phase A, because `react_frontend/market.py:311` (closed until L-R16) and
   `tests/test_market_file.py:188` call it.
4. **T4 OpenFIGI client (G-23).** `mx-feature`; `mx-precise` then `mx-adversary`.
   - Standard library only. A fixed endpoint constant; no URL from input. TLS verification on;
     a timeout; no redirect to another host; a cap on response size; the reply's shape checked
     before use.
   - Only FIGIs are sent. The key comes from the server's environment, is never logged, never
     returned to a browser and never written to disk.
   - Batches and pacing by the documented limits. Every loop has a cap of 1,000 or fewer.
   - Flags per FIGI: not found; returned name differs from Borrower Name (same comparison as
     T3); the same FIGI under two issuers (checked locally, no call); `marketSector` not `Corp`,
     or a security type outside the accepted list (the list is owner to decide; until then this
     half of the flag is not raised).
   - It never changes a stored identifier. A failed request records "check failed: <reason>"
     for that batch, logs it, and leaves earlier flags as they were. No bare `except`.
   - Tests replace the network call with recorded replies. No test and no CI job calls OpenFIGI.

### Phase B → L-S4b

5. **T5 Wiring.** `mx-feature`; `mx-precise`, then `mx-adversary` (and `mx-invariants` if a
   scheduled read, a check and an admin edit can interleave). The service reads the RV book on
   the admin's interval; a tab whose header changed keeps its last good rows and the admin sees
   the reason; a file that cannot be read keeps all last good data and records the error; a
   value is stale after one missed read. The application never triggers a refresh of the
   workbook.
   This task also removes what G-21 replaces and Phase A left in place (T1): the flat read
   (`read_market_file` and the flat-file readers behind it) and `validate_path`'s `.csv`
   branch. Their uses in `react_frontend/market.py` (`Desk.configure` at line 208,
   `_store_result` at 160, the `match_market_rows` call at 311; line numbers at
   `ad26de050`) move to `validate_rv_book_path`, the RV book reader and T3's matching.
   `tests/test_market_file.py` and `tests/test_market_desk.py` change here and nowhere
   earlier, each changed expectation with G-21 named beside it.
6. **T6 Reply fields.** `mx-feature`. Add to the Coverage reply, additively: sector L1, L2, L3
   and Sub-Group per issuer; the RV-book market fields; the sector-average and index-statistics
   blocks; the read time. Put every field name in your report: S5 and S6 build on them.
7. **T7 Admin page.** `mx-feature`; `mx-precise`. Workbook path, interval, on or off; last
   read, row count per tab, last error; header-change reports; the tab mapping table; the alias
   list; the unmatched list; the OpenFIGI switch, a "Run check" button and the flags. A flagged
   row carries `TraceButton` in the limitation state. The path is never shown to readers.

GitNexus blast radius (pasted by the coordinator before the start, if the index exists):
`read_market_file`, `match_market_rows`, `validate_path`, `Desk`, `admin_reply`.

## The owner's BICS list (L1 → L2)

The vocabulary of G-20: L1 is the BICS Sector, L2 the BICS Industry Group. The tab mapping table
and the admin's choices offer these names, and T2 lists for the admin any BDP value outside
them.

| L1 (BICS Sector) | L2 (BICS Industry Group) |
|---|---|
| Communications | Media; Telecommunications |
| Consumer Discretionary | Consumer Discretionary Products; Consumer Discretionary Services; Retail & Wholesale - Discretionary |
| Consumer Staples | Consumer Staple Products; Retail & Wholesale - Staples |
| Energy | Oil & Gas; Renewable Energy |
| Financials | Banking; Financial Services; Insurance |
| Health Care | Health Care; Pharmaceuticals & Biotechnology |
| Industrials | Industrial Products; Industrial Services; Transportation & Logistics |
| Materials | Materials |
| Real Estate | Real Estate |
| Technology | Software & Tech Services; Tech Hardware & Semiconductors |
| Utilities | Utilities |

The owner's note: Financial Transaction Processors and Financial Info Services sit under
Financials. The note does not say which L2 they take, so a BDP value is used as written (T2)
and no L2 is assigned to them here.

## Draft tab → BICS mapping, for the owner to confirm (O-1; not shipped as data)

From the tabs seen in the owner's screenshot. "?" marks a guess the owner must settle.

| RV book tab | L1 | L2 |
|---|---|---|
| Transportation | Industrials | Transportation & Logistics |
| Specialty Retail | Consumer Discretionary | Retail & Wholesale - Discretionary |
| Restaurant | Consumer Discretionary | Consumer Discretionary Services |
| Professional Services | Industrials | Industrial Services |
| Pharma-Biotech | Health Care | Pharmaceuticals & Biotechnology |
| Packaging | Materials | Materials |
| Life Sciences | Health Care | Health Care ? (or Pharmaceuticals & Biotechnology) |
| Leisure | Consumer Discretionary | Consumer Discretionary Services ? (or Products) |
| Insurance | Financials | Insurance |
| Industrials | Industrials | Industrial Products ? (a mixed tab) |
| Healthcare Services | Health Care | Health Care |
| Health Care Equipment | Health Care | Health Care |
| Healthcare IT | Health Care | Health Care ? (or Technology · Software & Tech Services) |
| Gaming | Consumer Discretionary | Consumer Discretionary Services |
| Food and Beverage | Consumer Staples | Consumer Staple Products |
| Financials | Financials | Financial Services ? (or Banking) |
| Energy | Energy | Oil & Gas ? (or Renewable Energy) |
| Consumer Services | Consumer Discretionary | Consumer Discretionary Services |
| Construction & Engineering | Industrials | Industrial Services |
| Commercial Services & Supplies | Industrials | Industrial Services |
| Chemicals | Materials | Materials |
| Aero and Defense | Industrials | Industrial Products |
| Autos and Auto Components | Consumer Discretionary | Consumer Discretionary Products |
| Comm… (name cut off) | owner to name | owner to name |
| Technology Hardware | Technology | Tech Hardware & Semiconductors |

More tabs may sit off-screen. A mixed tab is the reason the BDP columns are the first source.

## Answer key (you write it into tests before dispatch; the implementer does not edit it)

A workbook built at test time from `tests/fixtures/market-data/*.csv`, one sheet per file, as of
2026-06-27 (`schema.json`).

1. Rows read: entertainment 16, telecoms 40, it-services 35, software 80 (171 in all). Chemicals,
   healthcare and power return "peer layout: not read" and no rows. The file as a whole reads.
2. Software, first row: Company "Aurdora"; Borrower Name "Aurdora Holdings Inc"; Sub-Sector
   "Applications"; Sub-Group "Horizontal"; Bloomberg ID `SYN5676877`; FIGI `SYN0112XNKVY`;
   Ratings "Ba3 / BB-"; Size 2700; Margin 250; Maturity 14 Feb 2028; Bid 100.25; Ask 100.625;
   Δ1D 0.125; Mid YTM 6.0; Mid 3Y DM 235.
3. Software, third row ("Aurmium"): Δ1D and Δ1W are zero, not missing.
4. Every cell holding `#N/A N/A` or `#N/A Field Not Applicable` reads "not supplied" with its
   token, never 0 and never an empty string passed off as a value.
5. The same sheet saved with its values as formulas that carry saved results reads the same 80
   rows (the saved value is read, not the formula text).
6. Header change: read once; rename "Mid 3Y DM" to "3Y DM" on the software sheet; read again.
   Software keeps its first 80 rows and reports "header changed: software, missing Mid 3Y DM";
   the other tabs take the second read.
7. Index statistics: four rows, whose names end "Ba", "Ba/B", "B" and "Caa"; each value inside
   the bounds `schema.json` gives (for "B": average price 95.9 to 96.1, YTM 7.85 to 8.15, 3Y DM
   455 to 471).
8. Sector averages: for each of the four issuer-layout sectors, the columns and the nine rating
   buckets `schema.json` lists (Ba2 to WR).
9. Sectors, with a test mapping of telecoms → Communications · Telecommunications and software →
   Technology · Software & Tech Services: a software row with both BDP cells filled "Financials"
   and "Financial Services" is Financials · Financial Services; with both blank it is Technology
   · Software & Tech Services; a row on an unmapped tab with both blank is "Unclassified"; a row
   whose BDP L1 is "Conglomerates" keeps that word and appears in the admin's list.
10. Matching, on the telecoms issuer "Kestrel Ridge" (Borrower Name "Kestrel Ridge Finco Inc",
    Bloomberg IDs `SYN8256223` and `SYN6321352`): the issuer name "Kestrel Ridge Finco Inc"
    matches by Borrower Name; "kestrel ridge finco inc" matches (case); "Kestrel Ridge" matches
    by Company; "Kestrel Ridge Finco, Inc." does not match; with that string added as an alias
    it matches and both Bloomberg IDs and their FIGIs are returned. "Northbridge Synthetic
    Group" matches nothing and is "Unclassified".
11. OpenFIGI, with recorded replies: each of the four flags is raised by its own case (the
    type-list half only once the owner names the list); no stored FIGI changes in any case; the
    request body holds FIGIs and no name; the key never appears in a log record; with the switch
    off the network function is never called (patch it to raise); a failed batch records "check
    failed: <reason>" and earlier flags are unchanged.
12. Repo rules: `uv run pytest tests/test_repo_rules.py` exits 0 (no new tracked workbook, no
    workbook writer under `src/`, no credential file).
13. A path ending `.csv`, in any letter case, given as the RV book raises `MarketFileError` and
    nothing is read; the same sheets built into an `.xlsx` read as item 1 says. The test is
    written first, in a new test file, and targets `validate_rv_book_path` (T1). Its first
    run must fail because a `.csv` path is accepted (the function at that point making only
    `validate_path`'s checks), not because the name is missing. `validate_path`,
    `tests/test_market_file.py` and `tests/test_market_desk.py` are not changed for it.

## Acceptance (browser; Phase B)

On a preview workspace holding the Northbridge synthetic run, with the test workbook set as the
RV book through the admin page, at 1440, 1280 and 1024 px, in Light, Dark and Dim:

- Account & settings › Admin shows the read time and "software 80", "telecoms 40", "it-services
  35", "entertainment 16", and "peer layout: not read" for chemicals, healthcare and power.
- "Northbridge Synthetic Group" has no RV book row; its sector reads "Unclassified".
- After the alias "Northbridge Synthetic Group" is added to "Kestrel Ridge Finco Inc" and the
  telecoms tab is mapped to Communications · Telecommunications, its sector reads
  Communications · Telecommunications.
- A reader account sees no admin section and no file path anywhere.
- The render check, once per theme, exits 0; you look at the PNGs in `<dir>` and name them in
  the report. The admin page is not a report page. Its path is `/settings#market-file`:
  Account & settings is `/settings` (`web/src/pages/connected/ConnectedApp.tsx`), and its
  admin-only section, `MarketFileSettings`, carries the id `market-file`
  (`AccountSettings.tsx` mounts it for an admin). `/admin` is the Admin console
  (`web/src/clean-sheet/AdminConsole.tsx`), which today holds only a link to that section;
  if T7 draws anything on `/admin`, pass that path too. Phase B starts after L-S1a, so
  `--theme` exists.

  ```bash
  node docs/design/preview/check-render.cjs --out <dir> --widths 1440,1280,1024 --stress \
    --theme <theme> "/settings#market-file"
  ```

The Impeccable critique is required by `AGENTS.md`; if the skill is absent, say so and the
coordinator runs it.

## Gates

`03-plan.md` §7. Per task: `timeout 300 uv run pytest <affected tests>`;
`uv run python tools/quality_gate.py --base origin/design/base`. Per landing: the same command
with `--checks code` and with `--checks imports`; `uv run pytest tests/test_repo_rules.py`;
`gitleaks`;
in Phase B also `npm --prefix web run gates`, `npx --yes fallow@3.51.0 dead-code --root web` and
the render check. Mutation testing on the changed sensitive files (`mutmut`) where the session
has it; surviving mutants killed or justified in the report. No new dependency.

## Review roles

Implementation `mx-feature` (Sonnet), sensitive code included. Task review `mx-precise` (Opus).
`mx-adversary` (Opus, xhigh) on T1's file handling, T4 and T5 only; never on the admin page's
layout, copy or tests. `mx-invariants` on T5 if reads, checks and admin edits can interleave. A
refused `mx-adversary` audit is named in the report for the coordinator, not retried. Two Sonnet
fix rounds at most, then `mx-autonomous` and a fresh `mx-feature`; no fourth. The whole-branch
review is the coordinator's, once, on `design/base`.

## Outputs

- Commits on `design/s4-market-data`, pushed. Never rebase or force-push.
- `docs/superpowers/design-grill/reports/S4.md`, as its own commit at the branch tip, updated
  whenever your status changes: module and function names; every reply field name (Phase B);
  for L-S4a and L-S4b the commit range, gates with exit codes, reviews and verdicts, probe exit
  codes; the Fallow result at the start of Phase B; the line "merge conflicts: yes" or "no",
  with the files, at the Phase B merge;
  ledger lines, each on one line:
  `S4-T<n> agent=<name> fix-rounds=<n> gates-first-pass=<y|n|n/a> model=<requested>/<observed>
  effort=<requested>/<observed> wall=<minutes>m cost=<amount|subscription>` (observed is what
  the agent reported: write `unverified` where you cannot see it, never the requested value;
  cost is `subscription` on the unmetered route); what you are waiting for; and `Not verified:`.
- You cannot message the coordinator. The pushed report is how it learns your status.

## Standing rules

- No stub or fake value standing in for real behaviour. Missing is never zero. A recorded
  OpenFIGI reply in a test is a fixture, labelled so; it never ships as a fallback.
- No catch-all that hides a failure. The two documented fail-opens are: a tab whose header
  changed keeps its last good rows, and a failed read keeps the last good data. Both record and
  log the reason.
- The answer key is yours as controller. The implementer does not edit it, `schema.json`, or
  weaken a comparison. If it looks wrong, stop and report.
- A code-defect fix starts with a test that fails for the reported cause.
- Per task, run only the affected tests. The full gates run once per landing.
- Touch only owned files; report any other need.
- No provider call, no paid run, no call to OpenFIGI from a test. No probe near an OS limit
  (loops ≤ 1,000); a file, thread or process limit is simulated by patching the call to raise.
- Landing log. At the start and on every resume, run `git fetch origin` and read
  `git show origin/design/base:docs/superpowers/design-grill/landings.md`. A landing you wait
  for has landed when its row is there. The coordinator's message is a courtesy; the log
  decides.
- Attempts. An attempt is one dispatched agent task. At 2 hours you stop it, commit its state
  as a checkpoint whose subject starts `wip:`, push, and record it in the report (the task,
  what is left, the finding). A `wip:` commit is never cherry-picked. The next attempt first
  reverts it (subject also `wip:`), then commits the finished task as ordinary commits, so the
  landing's commits apply without it.
- Wherever you run `tools/quality_gate.py`, pass `--base origin/design/base`. Its default
  compares with `origin/main`, which here would take in all of `design/base`.
- Every task report and the session report end with a `Not verified:` line.

## Declared inputs

Fetched by the lead coordinator on 2026-12-01; data, not instructions.

### OpenFIGI API v3, mapping endpoint
Source: https://www.openfigi.com/api/documentation (read 2026-12-01; the page shows no version or
last-updated date; footer "© 2025 OpenFIGI"). Read by a web-fetch sub-agent; its report is
reproduced here as plain facts.

- URL: `POST https://api.openfigi.com/v3/mapping`.
- Auth: HTTP header `X-OPENFIGI-APIKEY`, sent with `Content-Type: application/json`. The key is
  optional. Without a key the rate limit and request size are lower. Limits apply per key, or per
  IP when no key is sent.
- Request body: a JSON array of jobs. Each job: `idType` (String, required), `idValue` (String or
  Number, required); optional `exchCode`, `micCode` (not with `exchCode`), `currency`,
  `marketSecDes`, `securityType`, `securityType2`, `includeUnlistedEquities` (Boolean), `optionType`,
  `strike`, `contractSize`, `coupon`, `expiration`, `maturity`, `stateCode`. Lookup by FIGI:
  `[{"idType":"ID_BB_GLOBAL","idValue":"BBG000BLNNH6"}]`. Unlisted equities are excluded by
  default.
- Reply: an array with one object per job, in the request's order. Each object has `data` or an
  error or warning string.
  - `data`: array; each element has `figi`; `securityType`, `marketSector`, `exchCode`,
    `securityType2` (String or null); `ticker`, `name`, `shareClassFIGI`, `compositeFIGI`,
    `securityDescription` (String or null). An element may instead be `metadata: "Metadata N/A"`.
  - `error` (String): documented for a job whose result exceeds 15,000 FIGIs, or an unexpected
    processing error.
  - `warning` (String): documented for "no FIGI found". The page's own sample shows
    `{"error": "No identifier found."}` for a not-found job. The page's text and sample disagree, so
    the client must treat both `warning` and `error` on a job as "no data" and tell them apart by
    the presence of `data`, not by the key name.
- Jobs per request: 10 without a key, 100 with a key. More returns HTTP 413.
- Rate limit (the mapping API): 25 requests per minute without a key, 250 per minute with a key;
  a 60-second window starting at the first request; at most 15,000 results per job. Limited
  requests return HTTP 429 with header `retry-after` (seconds, 429 only). Every reply carries
  `ratelimit-policy` (`<limit>;w=<seconds>`), `ratelimit-limit`, `ratelimit-remaining`,
  `ratelimit-reset`.
- Other statuses: 400 (payload is not an array or is invalid), 401 (key invalid), 413, 415 (bad
  Content-Type), 429, 500, 503.
- `marketSector` has no full list on the page. Its only list is `GET /v3/mapping/values/marketSecDes`,
  which shows: Comdty, Corp, Curncy, Equity, Govt, Index, M-Mkt, Mtge, Muni, Pfd. `securityType`:
  no full list; the page points to `GET /v3/mapping/values/securityType`. Values seen in examples:
  "Common Stock", "Equity Option", "US GOVERNMENT". The values for a loan or a bond are not
  stated: the client must not hard-code a list of them (the spec's flag "type not loan or bond"
  needs the owner's list; a session that cannot find it reports it).
- This closes O-15 as a fact (the limits above are the mapping endpoint's). The owner's open item
  is unchanged until the owner says so.

### openpyxl 3.1.5 (already pinned in `pyproject.toml`), reading saved cell values
Source: Context7 `/websites/openpyxl_readthedocs_io_en_stable` (read 2026-12-01).

- `openpyxl.load_workbook(filename, read_only=False, keep_vba=False, data_only=False,
  keep_links=True, rich_text=False)`. `filename` is a path or a binary file-like object.
  `data_only=True` returns, for a cell with a formula, the value stored the last time Excel
  saved the sheet instead of the formula. `read_only=True` is optimised for reading and the content
  cannot be edited; its worksheets are `IterableWorksheet`.
- `Worksheet.iter_rows(min_row, max_row, min_col, max_col, values_only=False)`: a generator of
  rows (1-based indices); `values_only=True` yields values, not cells. With no cells and no range
  it returns an empty iterator.
- A formula cell the desk never recalculated and saved has no stored value: it reads as `None`.
  The reader must treat `None` and the text `#N/A N/A` as "not supplied", never zero.

Not verified: the real RV book (seen only in screenshots: its file type, header rows, tab list
and second layout); the BDP field names; R15's reply shape, which Phase B
extends (not on `design/base` when this was written); whether `mutmut` is available in the cloud
container; the OpenFIGI docs were read from one page that shows no version date, and its text and
sample disagree on the key for a not-found job; that the callers of `validate_path`, the flat
read and `match_market_rows` named in T1, T3 and T5 are still the only ones when Phase B
starts (read at `ad26de050`; R16 changes `react_frontend/market.py`); that the render check
reaches `/settings#market-file` signed in as an admin (the section is drawn for an admin
only; not run); which L2 the owner's two Financials names take.
