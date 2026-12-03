# Desk public peers

Spec revision 4, 3 December 2026. Revision 2 records the owner's decisions D-03 to D-08 as
recommended; revision 3 records the owner's acceptance of C-SEARCH-PRIVATE as drafted; revision 4
applies the coordinator's rulings on the `/advisor` findings (listed below). Nothing
else changed from revision 1. Written by `mx-architect` (Fable 5.2) from the coordinator's
brief (`brief-architect-spec-plan.md`, written in an earlier folder,
`.superpowers/sdd/cpdr-peers-rv-yahoo/`, which is on no branch; this run's briefs are in
`.superpowers/sdd/desk-peers/`) and two coordinator
messages of the same day about search. Base: `origin/main` `86ac2e524`. Plan:
`docs/superpowers/plans/2026-12-03-desk-public-peers.md` (revision 4). No code, test, ruling or
record was changed in writing it. The ruling is plan step S0.

What revision 4 changed, by `/advisor` finding (the findings and the coordinator's rulings are in
`.superpowers/sdd/desk-peers/`):

- **H1.** C5 says which record file a resume's `prepare` is given. Example 7b is new.
- **H2.** C1's symbol table: S1 always checks `US`, `LN`, `FP` and `NO` as well as the book's
  codes. C2's layout: the complete file text is frozen at S0 (plan S0 and F0a).
- **M3.** C7's cost paragraph names the third outcome: billed and reported.
- **M4.** The search rules (C7's constants and the 2026-11-29 dated note) are written after S2,
  in the plan's PR-0b. The Rulings section says which parts wait.
- **M6.** D-09 names the User-Agent strings.
- **L2, L3.** This header: the plan's revision and the brief folder.
- **Hedge.** The owner-watched first live fetch moves to PR-1's finish (Proof scope).
- H1's key, H2's fixture text and call shapes, M1, M2, M5, M7, L1 and L4 to L7 changed the plan
  only.

Closest precedent: `docs/superpowers/specs/2026-12-02-free-market-sources.md` and its ruling
(files written at run start by the live application, origin records `public-sources/2`).

## Intended analyst outcome

An analyst starting a run gets the issuer's public peers without research having to find them.

- The peer list is the public companies in the issuer's group in the desk's RV book. Code picks
  it. No model chooses a peer.
- Each peer's figures come from Yahoo Finance, fetched by code before Submit and stored in the run
  as one source file, "Public peers". Every figure carries its currency, unit, period end, basis,
  retrieval time and address. Every missing figure is a gap in words.
- Peer benchmark (CP-1C) takes the peer set and the figures from that file. It still decides which
  peers are comparable and works out every statistic.
- Research (CP-DR) keeps its research questions and stops discovering peers.
- Where Yahoo gives no figure, research may look that one figure up for the named peer: SEC EDGAR
  for a US peer, the company's investor-relations pages for a non-US peer (last slice).
- Research searches the web with GitHub Copilot's own built-in search. The Brave/Tavily search
  client and its key are retired.

## Decisions

Reply by ID. "Explain D-04" is read-only.

### Decided by the owner (2026-12-03, chat, as quoted to the drafting agent by the coordinator)

- **D-01 Outcome.** "review cp-dr - proving to be over complicated for the use and failing to find
  peers for most issuers. might be overly strict on qualified peers." "all the data it need should
  be on yahoo finance, so search does not even need to read fillings". "over complicating again. we
  need public peers, we have data Yahoo, the RV book is already grouped and has public/private and
  descriptions, and EDGAR or search IR for public no-US."
- **D-02 Bloomberg column.** "yes Bloomberg is the equity ticker, go ahead with /dev". The RV
  book's Bloomberg column holds the company's equity ticker (for example `VOD LN`). The CP-3
  schema reference calls Bloomberg and FIGI "exact instrument identifiers"; for this column the
  owner's word governs and S0 records it.
- **D-SEARCH Search.** "check github co-pilot setting regarding this. i think this
  overcomplicated. the work pc VS code and co-pilot can do search already, why am i adding
  external dependencies." Then: "use copilot built-in search, drop brave/tavily". Research sees
  Copilot's built-in web search beside its own tools. Every other built-in tool stays hidden, the
  built-in web fetch included. The Brave/Tavily client and the `CREDIT_OS_SEARCH_API_KEY` and
  `CREDIT_OS_SEARCH_PROVIDER` variables are retired. The project's `fetch_page` and its retention
  stay, so a page can be cited only once it has been fetched and retained. Capability C7.

### Decided by the owner as recommended (2026-12-03, chat: "Approve D-03 to D-08 as recommended")

In each item below, the recommendation is the owner's decision. The analysis and the alternatives
are kept for the record. For D-03, plan step S1 still lists the distinct Public/Private values in
the stored book (counts only), so the coordinator can confirm the rule matches the real data. If no
cell reads `Public`, the coordinator reports that to the owner before P2 is dispatched. For D-05(a),
S0 quotes this approval as the owner's acceptance of the aggregator and terms risk.

- **D-03 Which Public/Private values mean public.** Nothing reads this column today and the values
  in the owner's book are not known to the build. Recommendation: a row is public only when the
  cell reads `Public` (spaces trimmed, letter case ignored). Anything else is not public: blank,
  `Private`, an error token. Needed before P2 is dispatched. Plan step S1 lists the distinct values
  in the stored book (counts only) so the owner can answer from the real data.
- **D-04 Group, fallback and cap.** Recommendation:
  - The group is the issuer's Sub-Group on the issuer's own sector tab.
  - When that gives fewer than three public peers with a Yahoo symbol, the group widens to the
    issuer's Sub-Sector on the same tab: the Sub-Group's peers first, then the rest.
  - At most 10 peers, in the book's own row order. A peer left out by the cap is named in the file.
  - The alternative is a group that spans every tab. It is not recommended: the same Sub-Group
    word on two sector tabs would mix sectors.
- **D-05 Yahoo Finance as the default figure source.** Three parts.
  - (a) Risk. Yahoo is an aggregator and its data addresses are not a documented public service.
    S0 reads Yahoo's terms of use on the day and quotes what they say about automated access and
    about storing its data. The run keeps each Yahoo answer beside the origin record (an origin
    record is only valid while its answers are kept). Recommendation: accept the risk as the owner
    did for the ICE BofA series, recorded in the owner's words in the S0 ruling. If the owner does
    not accept it, the peer build stops after S0. Search (C7) does not depend on it.
  - (b) Citation label. Recommendation: in the file and on Evidence the source reads
    "Yahoo Finance (aggregator, not the company's filing)". Peer benchmark cites the file with
    Source type `Other` and a limitation, as the 2026-11-17 amendment already rules for Yahoo pages.
  - (c) EBITDA. The EBITDA written is Yahoo's own figure, labelled so. It is not the issuer's
    adjusted EBITDA and Peer benchmark must say so wherever it compares the two.
- **D-06 Runs with a past as-of date.** Yahoo's series give each figure the date its period ended,
  not the date it was published. Recommendation: write only figures whose period ended on or
  before the as-of date, and state in the file that a period ending shortly before the as-of date
  may not have been public on it. The alternative, refusing the fetch when the as-of date is more
  than a set number of days in the past, leaves older cases with no peers.
- **D-07 Filling figures Yahoo does not have.** Recommendation: one fallback, in the run, by
  Research, for named peers and named measures only: its existing SEC tools for a US peer, the
  company's investor-relations pages for a non-US peer. It is the last slice (P7), so everything
  else can ship without it. This departs from the coordinator's R-E, which put the US half at run
  start in code. Reasons:
  - SEC filing data has no EBITDA line, so code could not fill the measure most often missing
    without computing it.
  - Total debt and interest expense each have several possible SEC tags, so code would need a
    ranked tag table and one request per tag.
  - Each SEC answer must be kept with the file, and an origin record holds at most 30 answers.
  - Research already has the SEC lookup, page retention and a check that every typed figure is
    inside a quote copied from the retained page.
  - Alternatives: R-E as briefed (run-start SEC fill for US peers, about one more slice), or no
    fallback (gaps stay gaps and Peer benchmark states them).
- **D-08 Precedent M&A discovery (TDR.7).** The owner's words are about peers. The coordinator's
  R-D also removes TDR.7, the table where Research records precedent transactions for private
  issuers. That is a reduction in method scope the owner has not been asked about. Recommendation:
  remove it with the pack. Precedents the analyst types on the start page stay. If the owner wants
  discovery kept, TDR.7 and its checks stay as they are and only TDR.4 to TDR.6 go.

Two more would be raised only if a spike fails; the plan names the stop conditions:

- **D-09 (only if S1 fails).** Yahoo answers the plain request only with a cookie and crumb, or
  only to a full desktop-browser User-Agent string and not to the fetch's default,
  `Mozilla/5.0 (compatible; signal-feed/1.0)`. Either changes what is sent to Yahoo and is the
  owner's call. HTTP 429 is not D-09 (plan S1).
- **D-10 (only if S2 fails).** The built-in search cannot be shown to the research session alone,
  or the application cannot see its queries and result addresses, or a search is billed and the
  application cannot see the charge. See C7.

### Choices applied by the coordinator or this spec (reversible; redirect by ID)

- **C-01 Where and when (R-A).** Selection and the Yahoo fetch happen before Submit, in the live
  application, by one analyst action on the Documents step. No module fetches peer figures. The
  standalone run-start service, synthetic mode and the preview have no desk: they say "no desk:
  no public peers" and offer no action. The alternative, fetching silently when the review is
  asked for, would put up to ten outside requests inside the review.
- **C-02 Selection is by code (R-B).** One entry per Borrower Name, the issuer left out, the
  book's row order, nothing guessed. Peer benchmark may leave a peer out with a reason.
- **C-03 New peer source (R-C).** The value `desk_public`, label "Public peers from the RV book
  (default)", is the default. `cp_dr_public` stays a readable value, so earlier runs, CP-8 history
  and the catalogue still load. The page no longer offers it and maps a carried `cp_dr_public` to
  `desk_public`. The shared context model (`deploy_vii/context.py`) gains the value and refuses
  typed peers under it, as it does for `none`. The start form's template
  (`cases/context/research-minimal.json`) changes to `desk_public`, so the service's default and
  the page's agree.
- **C-04 Research stops discovering peers (R-D).** TDR.4 to TDR.6 are cut through the existing
  register-scope file, so the archived method file is not edited. The peer prompt blocks, the
  `require_peers` switch and `peer_targets` go.
- **C-05 Path B is out of scope.** The owner-core path (`owners/cpdr.py::_peer_pack`,
  `research/peers.py`, `research/peer_basis.py`, `owners/cp1c.py` PeerSheet and `_pack_sheet`,
  `deploy_vii/methods/cpdr.md`, `deploy_vii/bindings/cpdr.py`, `methodology.json`) is not the
  analyst path. It is left as it is, with one forced change: `owners/cp1c.PUBLIC_GAPS` gains a
  `desk_public` entry so that path states a gap, not "not applicable", for the new value.
- **C-06 The carrier to the launcher** is the origin record, passed as `--origins`, exactly as the
  free-market-sources spec defines it. That carrier is not on `main` at this base (see Checked
  against `main`, 1). Whichever plan reaches it first builds it. The other reuses it.
- **C-07 Provider label.** The origin record's provider is `Public peers` (as `Reference rates`
  names a file kind that spans several publishers). Each figure row names its own source.
- **C-08 Coverage's nearest-peer panel is untouched.** It reads Peer benchmark's T4.1, which keeps
  its shape.
- **C-09 Symbol table.** The Bloomberg exchange code to Yahoo suffix table is fixed in code and
  frozen in the S0 ruling. A code not in the table leaves that peer out, by name, with the reason.
  No admin screen in this build.
- **C-SEARCH-PRIVATE (coordinator, applied, reversible; accepted by the owner 2026-12-03, chat:
  "accept C-SEARCH-PRIVATE as drafted").** Built-in search stays on for private
  cases. The prompt tells the model to put no file name and no figure from the run's files in a
  query. Flag from the drafting agent: the 2026-11-29 ruling, item 3, made full research on private
  cases conditional on a "hard pre-flight leak blocker" that screens every outbound search. That
  blocker cannot screen a built-in tool's query, so for search this replaces a hard control with an
  instruction. The setting can be reversed; a query already sent cannot be recalled. Approval of
  this spec is the owner's acceptance of that trade-off and S0 quotes it. The alternative is one
  line: no built-in search on private cases.

## Checked against `main` at `86ac2e524`

Corrections and findings a builder must know.

1. **Only part of free-market-sources is on `main`.** Present: the `public-sources/2` schema and
   the `Written` record (`public_origin.py`), `public_sources.record` with kept answers, the as-of
   and missing-answer refusals in `submissions._summarise`, `kept_for_run`, the resume copy, and
   Evidence drawing a written origin. Absent: any writer of a written file, any non-SEC desk, the
   `--origins` argument and the launcher's reading of origin records. This build cannot assume a
   rate-file writer to copy.
2. **`signal.fetch` sends five headers, not three.** `_follow` sends `Host`, `User-Agent`,
   `Accept`, `Accept-Encoding: identity` and `Connection: close`, and follows redirects to any
   public https host unless the caller pins the host (`public_sources._only`). The "exactly three
   headers" clause of 2026-11-13 describes the research module's fetch (`research/webfetch`), a
   different client. S0 states what the run-start fetch sends, and S1 proves Yahoo answers it.
3. **Which of the owner's complaints apply to Path A.**
   - The quote rules the owner called too strict (`cp1c.AMOUNT` with no thousands separator,
     `research/peer_basis.py`, `research/peers.py`) are Path B. They never ran on the analyst path.
   - Path A's check on a located figure is `weblookup._tdr6_row_issues`: the row cites a retained
     page, its quote is in that page's text, and the amount is inside the quote exactly as
     written. It already accepts `$`, `bn`, `m`, thousands separators and "year ended" wording,
     because the amount is compared as text inside the quote.
   - What does make Path A fail is the design, not the quote rule. Research must discover the
     peers itself, plan them (`require_peers`, `peer_targets`), and fetch and quote a page for
     every figure. `PEER_PACK_BLOCK` asks for nine measures per peer plus TDR.7, inside one budget
     of 40 pages shared with its research questions. That is the over-complication the owner
     describes, and it is what this build removes.
4. **The nine-against-five mismatch is in the method text.** `PEER_PACK_BLOCK` and
   `weblookup._TDR6_OPERANDS` name nine measures. The archived method (SKILL.md line 182) names
   five. `method_scripts_cp1c` reads the extra four for its enterprise-value cross-checks. The
   block goes, so the mismatch goes with it.
5. **A trap in the cut.** `model/handoff.py` sets `require_peers = "TDR.6" in head`, where `head`
   is the instruction text before the method block. Today only `PEER_PACK_BLOCK` puts "TDR.6"
   there. The register-scope section is sent inside the method block, so the cut does not trip
   the switch. The fallback instruction of C6 names TDR.6 in the head and would. The switch is
   therefore removed with the blocks (C4), before any later text can turn the peer gate on.
6. **The Credit Snapshot would show a false gap.** `credit_snapshot._peers` reads CP-1C's T4.1 and
   then CP-DR's TDR.4, and turns an unreadable TDR.4 into a gap cell. A new run's research handoff
   has no TDR.4. That must read as "nothing to add", while an older run's TDR.4 still reads.
7. **Resume across this change is already refused.** `submissions._verify_plan_parity` compares
   every module's instruction hash. A run started before this build cannot be resumed after it,
   as after any instruction change. "Readable" for an earlier run therefore means: its context
   loads, the Library and Evidence draw it, CP-8 reads its handoffs, and the Snapshot reads its
   TDR.4.
8. **The run's own RV workbook is a different file.** A run may carry a Sector RV workbook as a
   source (`sector_rv_refresh`). The peer list comes from the desk's stored RV book
   (`react_frontend.market.Desk`), which `.importlinter` keeps out of `owners` and `research`.
   `run_start` sits in the same layer as `rv_book` and `rv_matching` and may import them, but
   `deploy_workflow` never imports `react_frontend`, so the live application hands the stored
   rows to the run-start code through a port.
9. **Search.** `copilot_adapter.py:1180` passes `available_tools=["custom:*"]` and
   `reject_permission` refuses every permission request, so every Copilot built-in is hidden.
   Three things depend on the host seeing each search today (`model/handoff.py`, `web_search`):
   the leak blocker screens the query, the result addresses are recorded so `fetch_page` may fetch
   them (`weblookup._provenance_problem`), and the query is counted by the depth and bear-case
   gate (`research/plan.py`, `record_search`). C7 says what happens to each.

## Scope

In scope:
- Peer selection from the desk's stored RV book, by code.
- Yahoo figures fetched at run start and written as one source file with its origin record.
- The start page: the peer-source control, the Documents-step action, the review.
- The launcher: research stops discovering peers; Peer benchmark reads the file; one new check.
- The Credit Snapshot peer cells for new and older runs.
- Research's search through Copilot's built-in tool; the Brave/Tavily client retired.
- The fallback for missing figures (last slice, subject to D-07).

Out of scope:
- Path B (C-05).
- Coverage's nearest-peer panel (C-08).
- Private peers. A private row in the group is counted in the file and not listed.
- An admin screen for the symbol table or the public values.
- Any change to how Peer benchmark decides comparability or computes statistics.
- Yahoo's page endpoints, its quote summary endpoint, any cookie or crumb, any new package.
- OpenAI's hosted search under the `web-search` ruling (`web_search_run`, provider `openai`). It
  is a different path from the Brave/Tavily client and is untouched.
- A paid run. Nothing here calls a model provider.

**No external dependency for the figures.** The Yahoo fetch uses the fetch code already in the
repository (`deploy_workflow.signal.fetch`) and the standard library, and a host that is already
on the research allowlist as a subdomain of `finance.yahoo.com`. It adds no package, no key and no
account. It does call an outside service, which can change or refuse without notice. The
limitations say so.

## The capabilities

### C1. Peer selection from the RV book

**Contract.** Pure code in `run_start/public_peers.py`. Input: the stored book's rows, the admin's
alias table and tab mapping, the book's read time and stale mark, the issuer's name, and the as-of
date. Output: the peer list, the group line, and the rows left out with reasons. No network.

- **The port.** The live application gives the run-start service a callable that returns the
  desk's current stored book (rows, aliases, tab mapping, read time, stale mark) or nothing. The
  service holds it as it holds `public` and `standing`. With no desk the status reads
  "no desk: no public peers".
- **Finding the issuer.** `rv_matching.match_issuers` on the one issuer, by its name as typed on
  the page: Borrower Name, then Company, then the admin's aliases. There is no fuzzy match. An
  unmatched issuer returns the reason in `rv_matching`'s own words (`no RV book row`,
  `matches two issuers`) and no peer list. The panel says to add an alias in Market settings or
  choose another peer source.
- **The group (D-04).** The issuer's rows must give exactly one Sub-Group, compared trimmed and
  case-folded. If they give none or more than one, the Sub-Sector is tried on the same rule. If
  that fails too there is no list and the reason is stated.
- **A peer** is a Borrower Name other than the issuer's, on the issuer's tab, in the group, whose
  rows are public (D-03). One entry per Borrower Name. The description is the first Core Business
  Description written on its rows.
- **Left out, by name and reason:**
  - its rows disagree on Public/Private;
  - no Bloomberg ticker on any row;
  - its rows give more than one Bloomberg ticker;
  - the ticker is not `<ticker> <exchange code>` (a trailing ` Equity` is dropped first);
  - the exchange code is not in the symbol table;
  - it is past the cap of 10.
- **Fallback.** Fewer than three usable peers in the Sub-Group widens the group to the Sub-Sector.
  Order: Sub-Group peers first, then the others, each in book order. The group line says which
  group was used and why.
- **Private rows** in the group are counted in one sentence and not named.
- **Symbol table (C-09), proposed, frozen at S0.** Bloomberg ticker to Yahoo symbol: `/` becomes
  `-`, a trailing `/` is dropped, then the suffix for the exchange code is added.

  | Bloomberg exchange code | Yahoo suffix |
  | :--- | :--- |
  | `US`, `UN`, `UW`, `UQ`, `UR`, `UA`, `UP` | none |
  | `LN` | `.L` |
  | `GR`, `GY` | `.DE` |
  | `FP` | `.PA` |
  | `NA` | `.AS` |
  | `IM` | `.MI` |
  | `SM` | `.MC` |
  | `SW`, `SE` | `.SW` |
  | `SS` | `.ST` |
  | `DC` | `.CO` |
  | `NO` | `.OL` |
  | `FH` | `.HE` |
  | `BB` | `.BR` |
  | `CN`, `CT` | `.TO` |
  | `AU`, `AT` | `.AX` |

  This table is written from general knowledge and is not verified. S1 checks one live symbol for
  each code that occurs in the owner's book, and always for `US`, `LN`, `FP` and `NO`, which
  examples 1 and 2 use. S0 freezes only the rows that were checked.
  Markets whose symbols need more than a suffix (for example Hong Kong's zero-padded numbers) are
  not in the table in this build.

### C2. Yahoo figures and the "Public peers" file

**Contract.** One analyst action fetches the figures and stores `Public peers <as-of>.md` in the
draft, with a `written` origin record (provider `Public peers`) and each answer's bytes kept beside
it, through the existing `submissions.add_file` and `public_sources.record`. The browser sends the
issuer's name and the as-of date. It never sends a symbol or an address.

- **Host and request.** One pinned host on `finance.yahoo.com` (proposed
  `query2.finance.yahoo.com`, the fundamentals time-series address), `https`, GET, no cookie, no
  body. A redirect to any other host is refused. Each address is built in code from the symbol,
  a fixed list of series names and the as-of date. S1 pins the exact address, series names, answer
  shape and the User-Agent Yahoo accepts, and S0 records them. One request at a time. At most
  three requests per peer, so at most 30 answers, the origin record's limit.
- **What Yahoo sees.** The peers' symbols, the machine's network address and the five headers of
  finding 2. Not the issuer's name, no document and no figure. The peer set does point to the
  issuer's group. The panel and the review say this.
- **Measures (proposed, pinned at S1).** The file's labels and keys:

  | Label in the file | Key | Kind |
  | :--- | :--- | :--- |
  | Revenue | `revenue` | flow |
  | EBITDA (Yahoo's definition) | `ebitda` | flow |
  | Total debt | `debt` | balance |
  | Interest expense | `interest` | flow |
  | Operating cash flow | `operating_cash_flow` | flow |
  | Change in working capital | `working_capital_change` | flow |
  | Cash and cash equivalents | `cash` | balance |
  | Market capitalisation | `market_cap` | market |
  | Enterprise value | `enterprise_value` | market |

  Yahoo has no FFO line. The file gives operating cash flow and the change in working capital as
  Yahoo labels them. Peer benchmark states FFO from them by its own method, or states a gap.
- **Which observation (D-06).** For each measure and each basis Yahoo gives (fiscal year,
  trailing twelve months, quarter-end for balance and market lines), the latest observation dated
  on or before the as-of date. One row per basis that has one. Nothing dated after the as-of date
  is written.
- **Values.** The number in Yahoo's answer, written in plain decimal notation with no exponent,
  read as text or `Decimal`, never through a float. No rounding, no conversion, no scaling. The
  Unit cell is `units` (single currency units, the word `method_scripts.scale_of` already reads).
  The currency is the one Yahoo states for that series. A zero Yahoo states is written `0`.
- **Gaps, in words, never blank and never `0`:**
  - `Gap: Yahoo Finance's answer holds no <label> dated on or before <as-of>`.
  - `Gap: Yahoo Finance has no data for <symbol> (HTTP 404)`.
  - `Gap: could not be fetched (<reason>)`.
  - If no peer's answer is received, no file is stored and the panel says why.
- **Layout (a contract; the coordinator lands the hand-written file in F0).** The block below
  is a sketch with placeholders. The complete text of example 4's file, byte for byte, is frozen
  at S0 after S1 (plan S0), and F0a copies it.

  ```
  # Public peers for a run as of 2026-12-01

  Issuer: Meridian Towers Holdings. Group: Sub-Group "Towers" on the Telecoms tab of the RV book
  (read 2026-12-01 06:00 UTC). Fetched 2026-12-02 04:00 UTC.

  The peer list was drawn by code from the RV book: the public companies in the issuer's group.
  The figures are Yahoo Finance's, an aggregator, not the companies' filings. EBITDA is Yahoo's
  definition, not the issuer's adjusted EBITDA. Each figure's date is its period end; Yahoo does
  not say when it was published, so a period ending shortly before 2026-12-01 may not have been
  public on that date. Values are copied from Yahoo's answers and arranged into these tables.

  ## Peers

  | Peer | Bloomberg | Yahoo symbol | Group | Description |
  | :--- | :--- | :--- | :--- | :--- |
  | Alder Tower Corp | ALDR US | ALDR | Sub-Group: Towers | <as the book writes it> |

  ## Figures

  | Peer | Measure | Basis | Period end | Value | Currency | Unit | Source | Retrieved | Address |
  | :--- | :--- | :--- | :--- | ---: | :--- | :--- | :--- | :--- | :--- |
  | Alder Tower Corp | Revenue | Fiscal year | 2025-12-31 | 1840000000 | USD | units | Yahoo Finance | 2026-12-02T04:00:05Z | <address> |
  | Elm Wireless Infrastructure | Interest expense | | | Gap: Yahoo Finance's answer holds no Interest expense dated on or before 2026-12-01 | | | Yahoo Finance | 2026-12-02T04:00:11Z | <address> |

  ## Not included

  <one line per public company left out, with its reason; one sentence counting private companies>

  ## Attribution

  <the S0 ruling's text for Yahoo Finance>
  ```

- **One parser.** `deploy_workflow/public_peers.py` (bottom layer, beside `public_origin`) owns
  the layout: it renders the file from selected peers and read figures, and parses it back. The
  run-start writer, the launcher and the Peer benchmark check all use it. The writer must produce
  the F0 file's bytes from the F0 answers.
- **Draft checks at the review** (beside `refuse_written_for_other_as_of`, called from the same
  place in `_summarise`, and repeated by `kept_for_run` at Submit):
  - the existing refusal when the file was written for another as-of date;
  - the existing refusal when a kept answer is missing;
  - new: a refusal when the file's Issuer line is not the draft's issuer (compared with
    `issuer_key`). It names the file and says to remove it and add it again.

### C3. Start page

- **Peer source control.** Choices: "Public peers from the RV book (default)" (`desk_public`),
  "I'll name the peers", "I'll give peer figures", "No peers". "Research finds public peers" is
  gone. A draft carried from an earlier run that held `cp_dr_public` opens on the new default.
- **Documents step, "Public peers" panel.** Shown when the peer source is `desk_public`.
  - With a desk: the group line, the peer list with symbols, the companies left out with reasons,
    the book's read time and stale mark, and what Yahoo will see. One action: "Fetch figures and
    add the file". Afterwards: the file's name, its as-of date, the count of figures and gaps, and
    a way to remove it.
  - Unmatched issuer: `rv_matching`'s reason and the two ways forward.
  - No desk: "no desk: no public peers".
- **Review.** The file is named among the files read, with "written from Yahoo Finance answers
  for as-of <date>". When the peer source is `desk_public`, Peer benchmark is in the run and no
  held peers file is in the draft, the review shows the existing "no peer set" item with the new
  remedy: "Add public peers on the Documents step, or choose another peer source." It is an item
  the analyst approves, not a refusal.

API (names proposed; the contract is what each takes and returns):
- `GET /api/public-peers/status`: whether a desk is held, and the book's read time and stale mark.
- `GET /api/public-peers/preview?issuer=<name>&as_of=<date>`: the selection of C1. No network.
- `POST /api/submissions/<id>/public-peers` with the issuer's name and the as-of date: the fetch
  of C2. Returns the stored name and the counts, or a refusal in words.

### C4. Research stops discovering peers

- `CPOS_REGISTER_SCOPE.md`, section CP-DR: "do not write TDR.4 ...; TDR.5 ...; TDR.6 ..." in the
  file's standing wording. The archived method file is not edited. The scope file's hash changes
  in `METHODOLOGY-REVIEW.md`'s appendix and `manifest.json`. `METHODOLOGY-REVIEW.md` also gains a
  dated entry recording the reduction: the peer pack is no longer requested, and where the review
  says Peer benchmark receives Research's peer pack by default, the entry says what replaced it.
- `PEER_PACK_BLOCK`, `CPDR_PRIVATE_PEERS_BLOCK` and `PEER_READER_BLOCK` are removed, with their
  wiring. `require_peers` and the "TDR.6 in head" test are removed (finding 5). `peer_targets` and
  `is_peer_discovery` are no longer asked for or required in the research plan.
- TDR.7 follows D-08. If removed: its prompt text and the `weblookup` TDR.7 row checks go, and
  `method_scripts_cp1c._tdr7_uses_tier2` has nothing to read.
- A new run with `cp_dr_public` in its context (a hand-made context file) is treated as having no
  peer set. The existing expectations item says so. Nothing is refused.

### C5. Peer benchmark reads the file

- **How the launcher finds the file (C-06).** The run-start side passes
  `--origins <engine>/public_sources/<run id>.json` when that file exists. The review's
  `prepare` is given the draft's record file the same way. A resume's `prepare` is given the
  record file of the run being resumed, because the record is copied to the new run id only
  after that `prepare` and its plan-parity check. The launcher reads it with
  `public_origin.read_file`, keeps the `written` record whose provider is `Public peers` and whose
  name is a pinned source with the same SHA-256, and stores name and hash in the request
  (`HandoffPlan`, so `workflow.json`). A launch without `--origins` has none. The key is the
  origin record, never a file name: the same file uploaded by hand is an ordinary source.
- **Instructions.** When the peer source is `desk_public`, Peer benchmark is in the run and the
  launcher holds a peers file, Peer benchmark is told:
  - the file's name and SHA-256;
  - the peer set is the companies in it, chosen by the desk's code;
  - it takes each figure from the file, keeping value, currency, unit and period end, and cites
    the file in Basis and Source;
  - the figures are an aggregator's, EBITDA is Yahoo's definition, and each needs the limitation;
  - it owns inclusion, comparability, normalisation and every statistic, and may leave a peer out
    with its reason;
  - it names no peer that is not in the file and types no peer figure that is not in the file
    (or, after P7, in the research handoff's located figures);
  - it blocks the benchmark for want of peers only when the file holds no usable peer.
- **Check (`method_scripts_cp1c`).** The file's text reaches the check as an extra upstream entry
  under the reserved key `public-peers`, present only when the launcher holds a peers file.
  - Every peer entity in T4.1 that is not the borrower must be a peer named in the file. One that
    is not disagrees, naming it.
  - The file's figures replace TDR.4 and TDR.6 as the outside operands of the existing
    enterprise-value cross-checks, matched by peer, measure, period end and unit as those checks
    already match. A figure Peer benchmark states for a peer, measure and period the file also
    states must equal the file's value after the scale the row states. Otherwise it disagrees,
    naming both values.
  - The readers of TDR.4 (peer names) and TDR.5 (definitions) find no table in a new run and add
    nothing. An older run's tables still read.
  - A run with no peers file gets no new outcome.
- **Credit Snapshot.** Peer cells come from T4.1. A research handoff with no TDR.4 adds nothing
  and raises no gap. An older run's TDR.4 is still read (finding 6).
- **Expectations rule `cp1c-no-peer-source`.** It fires when the peer source is `none`, when it
  is `desk_public` and the launcher holds no peers file, or when it is `cp_dr_public`.

### C6. Filling figures Yahoo does not have (last slice; D-07)

- The launcher reads the file's gap rows and tells Research which peers and which measures are
  missing, with a fixed id for each peer. Only when Research and Peer benchmark are both in the
  run and the lookup tools are offered.
- **Which measures.** Only the five the existing row check knows by the file's own key:
  `revenue`, `ebitda`, `debt`, `interest`, `cash`. The row check finds a row by its
  `<peer>.<measure>` first cell and knows no key for operating cash flow or the change in working
  capital, so a row for either would pass unchecked. Those two, market capitalisation and
  enterprise value are not asked for and stay gaps.
- Research writes one table, TDR.6, with rows for those peers and measures only. A US peer: its
  existing SEC tools. A non-US peer: the company's investor-relations pages, found by search where
  search is available (C7), else only on hosts named for the case.
- **The scope line.** The register scope still lists TDR.6 as not written (C4), so it is never
  required. The fallback instruction says in words that it overrides that line for the rows it
  names. The scope file is not edited again.
- The existing row check stays as it is: the row cites a retained page, the quote is in the page,
  and the amount is inside the quote as written. That check already accepts ordinary report text
  (finding 3). Added: a TDR.6 row for a peer or measure that was not asked for is sent back,
  whatever its measure is called.
- Peer benchmark reads those rows through the existing `_tdr6_operands` reader.
- When search is not available, the review says: "Web search is not available in this run.
  Missing figures for non-US peers are looked up only on the hosts named for this case."

### C7. Search through Copilot's built-in tool (D-SEARCH)

- **Sessions.** The research module's session is opened with the built-in web search added to its
  custom tools. Every other module's session stays `["custom:*"]`. No other built-in is exposed
  to any module, the built-in web fetch included.
- **Permissions.** Every permission request is still refused, except the one kind (if any) the
  built-in search raises, for the research module only. S2 finds out whether it raises one.
- **Retired.** `research/websearch.py` (`WebSearchClient`, Brave, Tavily), the project's own
  `web_search` tool, `CREDIT_OS_SEARCH_API_KEY` and `CREDIT_OS_SEARCH_PROVIDER` (their redaction
  entry stays, so a key left in an environment is still never echoed), and the review's provider
  wording.
- **Kept.** `fetch_page`, `read_pages`, `search_source`, `sec_efts_search`, `signal_search` and
  page retention. A page is citable only after `fetch_page` has fetched and retained it. A search
  result is not evidence.
- **Instruction text.** Wherever Research's instructions name `web_search`, they name the built-in
  tool by the name S2 pins. No instruction names a tool the session does not offer.
- **The review's boundary sentence.** Today the review says, for a private case, that file names
  and private figures "are blocked before any request". With built-in search that is true of page
  fetches and SEC lookups and no longer true of a search. The review must not say a search is
  blocked before it leaves, for a public or a private case. Proposed text, frozen in the plan's
  PR-0b once S2's facts are recorded:
  "Searches go through GitHub Copilot's web search and cannot be screened before they leave. The
  research module is told to put no file name and no figure from this run's files in a search,
  and a search that does is recorded. Page fetches and SEC lookups are still screened before any
  request. No uploaded document is sent."
- **Cost.** S2 records whether a built-in search adds billed usage and whether the session's
  usage events report it. The run's hold and cap must cover whatever a search costs. If a search
  is billed and the events do not show the charge, the build of C7 stops and D-10 goes to the
  owner. If a search is billed, the events show the charge and the existing hold does not cover
  the price, the build of C7 waits until the ruling freezes the price and an example for the
  hold joins the answer key (plan S2). A change to a pathway's cap is the owner's.
- **What the host must still see (finding 9).** From the session's events, for each built-in
  search: the query and the result addresses. With them:
  - the result addresses are recorded as discovered, so `fetch_page` may fetch them, as today;
  - the query is counted by the depth and bear-case gate, as today;
  - the query is screened after the fact with `check_outgoing_query`. A match is recorded as an
    event with the query's hash and no text, and named in the run's gaps. It cannot be blocked.
  If S2 shows the events do not carry them, the build of C7 stops and D-10 goes to the owner: the
  provenance rule and the depth gate are owner rulings (2026-11-29, items 2 and 4) and cannot be
  kept without them.
- **Accepted trade-offs, to be written into the ruling.**
  - Queries go to GitHub and Bing, not to a provider the project chose.
  - The leak blocker cannot stop a built-in query (C-SEARCH-PRIVATE).
  - Results arrive without retention and without a date check; only `fetch_page` makes a page
    citable.
  - Whether search works depends on the organisation's or user's "Copilot can search the web"
    policy and on the Copilot CLI version.
- **Saying when search is unavailable.** The review states which search the run will use. If S2
  shows the SDK can report the session's tools without sending a model request, the review says
  plainly when built-in search is not available and why (policy off, or CLI too old). If it
  cannot, the review says availability is known only when the run opens the session, and the run
  records it then: an event, a line in the run's record, and a gap in the research handoff.

## How each capability keeps the invariants

| Invariant | Selection and file (C1, C2) | Launcher (C4, C5) | Fallback (C6) | Search (C7) |
| :--- | :--- | :--- | :--- | :--- |
| Delivery adds no analysis | A source file; delivery draws it on Evidence only | Peer benchmark writes; the check checks; delivery copies | Research writes located figures | No delivery change |
| Missing versus zero | Gaps in words; a stated zero is `0` | A gap row is never read as a figure | A figure not found stays a gap | n/a |
| Exact amounts, currency, dates | Values as text; currency and period end from the answer | Equality with the file after stated scale | Amount inside the quote | n/a |
| Paid runs fetch no new host for peers | Fetched before Submit by an analyst action | The launcher reads a pinned file | Existing lookup tools and budgets | Built-in search only for Research |
| Inputs pinned for resume | Sealed file pinned by SHA-256; record and answers copied; nothing fetched again | Peers file name and hash in the request | Retained pages pinned as today | n/a |
| Provenance on Evidence | Written origin: each answer's address, hash and time | The Basis cites the file | Retained page and quote | Only fetched pages are cited |

## Acceptance examples

Expected values are written by hand. The coordinator lands the fixtures first (plan F0), read-only
to tasks. No test reaches the network. The Yahoo answers used in examples 1 to 6 are synthetic
files in the shape S1 pins, labelled synthetic. One real recorded answer from S1 is kept as a
shape check, with its expected values copied from it by hand.

**The synthetic RV book** (one tab, `Telecoms`; rows in this order; other columns blank):

| Borrower Name | Sub-Sector | Sub-Group | Public/Private | Bloomberg |
| :--- | :--- | :--- | :--- | :--- |
| Meridian Towers Holdings (two rows) | Infrastructure | Towers | Private | |
| Alder Tower Corp | Infrastructure | Towers | Public | `ALDR US` |
| Birch Masts plc | Infrastructure | Towers | Public | `BRCH LN` |
| Cedar Cell Sites SA | Infrastructure | Towers | Public | `CDR FP` |
| Dune Towers GmbH | Infrastructure | Towers | Private | |
| Elm Wireless Infrastructure (two rows) | Infrastructure | Towers | Public | `ELMW US` |
| Juniper Fibre Co | Infrastructure | Fibre | Private | |
| Fjord Fibre AS | Infrastructure | Fibre | Public | `FJRD NO` |
| Gorse Fibre Networks | Infrastructure | Fibre | Public | `GRSE XX` |
| Heath Datacentres Inc | Infrastructure | Fibre | Public | |
| Kestrel Mobile | Operators | Mobile | Private | |
| Operator 01 to Operator 12 (twelve rows) | Operators | Mobile | Public | `OP01 US` to `OP12 US` |

1. **Selection in a Sub-Group (C1).** Issuer "Meridian Towers Holdings".
   - Peers, in order: Alder Tower Corp (`ALDR`), Birch Masts plc (`BRCH.L`), Cedar Cell Sites SA
     (`CDR.PA`), Elm Wireless Infrastructure (`ELMW`).
   - Group line: Sub-Group "Towers". One private company is counted and not named. Nothing is
     left out. Elm appears once.
   - Issuer "meridian towers holdings " (other case, trailing space) gives the same list.
   - Issuer "Meridian Towers" (no such name, no alias) gives no list and the reason
     `no RV book row`.
2. **Fallback to the Sub-Sector (C1).** Issuer "Juniper Fibre Co".
   - The Sub-Group "Fibre" has one usable public peer, fewer than three.
   - Peers, in order: Fjord Fibre AS (`FJRD.OL`), Alder Tower Corp, Birch Masts plc, Cedar Cell
     Sites SA, Elm Wireless Infrastructure.
   - Left out: Gorse Fibre Networks (exchange code `XX` is not in the symbol table); Heath
     Datacentres Inc (no Bloomberg ticker).
   - Group line: Sub-Sector "Infrastructure", because the Sub-Group "Fibre" has 1 public peer with
     a symbol. Two private companies are counted and not named.
3. **The cap (C1).** Issuer "Kestrel Mobile". Peers: Operator 01 to Operator 10. Left out:
   Operator 11 and Operator 12, over the cap of 10. No private company is counted.
4. **Figures and gaps (C2).** Issuer "Meridian Towers Holdings", as-of 2026-12-01, synthetic
   answers. Every row's Unit is `units`. "none" means the answer holds no observation.

   | Measure | Alder (USD) | Birch (GBP) | Cedar | Elm (USD) |
   | :--- | :--- | :--- | :--- | :--- |
   | Revenue | FY 2025-12-31 `1840000000`; TTM 2026-09-30 `1912000000` | FY 2026-03-31 `655000000` | HTTP 404 | FY 2025-12-31 `912400000` |
   | EBITDA | FY 2025-12-31 `1104000000`; TTM 2026-09-30 `1150000000` | FY 2026-03-31 `371000000` | HTTP 404 | none |
   | Total debt | 2025-12-31 `6210000000` | 2026-03-31 `2480000000` | HTTP 404 | 2025-12-31 `3105000000` |
   | Interest expense | FY 2025-12-31 `298000000` | none | HTTP 404 | none |
   | Operating cash flow | FY 2025-12-31 `812000000` | FY 2026-03-31 `301000000` | HTTP 404 | FY 2025-12-31 `355200000` |
   | Change in working capital | FY 2025-12-31 `-21000000` | FY 2026-03-31 `0` | HTTP 404 | FY 2025-12-31 `-4100000` |
   | Cash and cash equivalents | 2025-12-31 `143000000` | 2026-03-31 `88000000` | HTTP 404 | 2025-12-31 `60300000` |
   | Market capitalisation | 2026-09-30 `9870000000`; an observation dated 2026-12-02 is not written | none | HTTP 404 | none |
   | Enterprise value | 2026-09-30 `16064000000` | none | HTTP 404 | none |

   - The stored file equals the F0 hand-written file byte for byte.
   - Each "none" cell reads `Gap: Yahoo Finance's answer holds no <label> dated on or before
     2026-12-01`.
   - Each Cedar row reads `Gap: Yahoo Finance has no data for CDR.PA (HTTP 404)`. Cedar is a
     non-US peer and stays a worded gap.
   - Birch's change in working capital is `0`, not a gap. Alder's is `-21000000`, sign kept.
   - No cell is empty where a value or a gap is due, and no gap reads `0`.
   - The origin record has provider `Public peers`, as-of `2026-12-01` and three answers (Alder,
     Birch, Elm), each on the pinned host. The 404 is not an answer.
   - Recorded requests: one per peer, in list order, none to any other host. A fake that
     redirects to `consent.yahoo.com` gives `Gap: could not be fetched (...)` and no request to
     that host.
   - If S1 pins more than one request per peer, the S0 ruling restates the request and answer
     counts above before F0 lands. No other expected value here depends on that.
5. **A past as-of date (C2, D-06).** The same answers, which also hold Alder FY 2024-12-31
   revenue `1705000000` and Birch FY 2025-03-31 revenue `610000000`, with as-of 2025-06-30.
   - Alder's revenue row is FY 2024-12-31 `1705000000`. No trailing-twelve-months row is written.
   - Birch's revenue row is FY 2025-03-31 `610000000`.
   - Elm's revenue reads `Gap: Yahoo Finance's answer holds no Revenue dated on or before
     2025-06-30`.
6. **Draft checks (C2, C3).** With the example 4 file in the draft:
   - changing the as-of date to 2026-11-20 refuses the review, naming the file;
   - changing the issuer to "Juniper Fibre Co" refuses the review, naming the file and both names;
   - removing the file with the peer source still `desk_public` gives the "no peer set" item with
     the new remedy, and no refusal.
7. **Research and Peer benchmark instructions (C4, C5).** Prepared offline with the example 4
   file and its origin record, peer source `desk_public`, a pathway holding CP-DR and CP-1C.
   - CP-DR's instructions before the method block hold none of "Peer pack:", "Private issuer
     peer discovery" and, if D-08 removes it, "TDR.7". The archived method's own PEER PACK section
     is still sent, unedited. The register scope names TDR.4, TDR.5 and TDR.6 as not written, and
     the handoff check does not require them. Its plan is accepted with no `peer_targets`.
   - CP-1C's instructions name `Public peers 2026-12-01.md` and its SHA-256.
   - The same file with no origin record: CP-1C's instructions name no peers file and the
     expectations show the "no peer set" item.
   - Peer source `cp_dr_public`: no peer block for either module, and the "no peer set" item.

   7b. **Resume (C5).** A resume of the example 4 run prepares with the same CP-1C instruction
   hash and the same peers file name and SHA-256 as the run's first `prepare`, and the plan-parity
   check passes.
8. **Peer benchmark check (C5).** A canned CP-1C handoff whose T4.1 lists the four peers and
   whose tables state Alder's revenue as `1,840.0` in USD millions for FY 2025-12-31.
   - The check agrees.
   - With a fifth T4.1 entity "Zephyr Towers", it disagrees, naming "Zephyr Towers".
   - With Alder's revenue stated as `1,850.0`, it disagrees, naming `1,850.0` and `1840000000`.
   - With no peers file in the run, it gives no new outcome.
9. **Credit Snapshot (C5).** A new run's research handoff with no TDR.4 and a CP-1C T4.1 naming
   the four peers: the peer cells are those four names and no cell reads "could not be read". The
   existing fixture `CP-DR.md` (an older run) still gives its TDR.4 names.
10. **Fallback (C6).** F0 records one real SEC company-concept answer for a public US registrant
    of the coordinator's choice and copies one interest-expense value from it by hand. A canned
    peers file names that registrant with an interest-expense gap.
    - Research's instructions name that peer and "Interest expense" and no other.
    - A canned TDR.6 row citing the retained answer, with a verbatim quote holding the value, is
      accepted, and the Peer benchmark reader returns the value.
    - The same row with one digit of the amount changed is sent back.
    - A row for a peer not in the file is sent back.
    - If D-07 is ruled the other way (run-start SEC fill), this example is replaced by: the file's
      row for that measure holds the SEC value with Source "SEC EDGAR".
11. **Search (C7).** With the fake SDK client:
    - the research module's session is opened with its custom tools and the one built-in search
      name S2 pins, and nothing else; CP-1's session is opened with `["custom:*"]`;
    - a permission request of any other kind is refused for every module;
    - with `CREDIT_OS_SEARCH_API_KEY` set, no request goes to a Brave or Tavily host, and the
      review's search line names GitHub Copilot's built-in search;
    - an event carrying a built-in search with one result address makes that address fetchable by
      `fetch_page` and counts the query for the depth gate; an address that no search returned and
      that is not allowlisted is still refused;
    - a private case's instructions hold the sentence about file names and figures, and a query
      that matches a file name is recorded as an event with a hash and no text;
    - the review's search text, for a public and for a private case, is the boundary sentence of
      C7 and does not hold "blocked before any request" about a search;
    - every search tool an instruction names is the built-in one, by the name S2 pins; the
      retired project tool is named nowhere;
    - a session that reports the tool absent gives the "search unavailable" line of C7.
12. **Evidence.** After a run holding the example 4 file, Evidence shows under it: provider
    `Public peers`, the as-of date, the fetch time, and each answer's address and SHA-256. No
    other page draws any of this.

Proof scope: no paid run. Examples use synthetic or retained data and are labelled with that
scope. No live Yahoo answer, live SEC answer or live search is part of acceptance, except the
owner-watched spikes S1 and S2 and one owner-watched first live fetch at PR-1's finish, before
PR-1 merges, each recorded in `VERIFICATION.md` with its scope.

## Analyst-visible journeys for browser proof

Each runs in a real browser on the candidate revision, at 1440, 1280 and 1024 px, with an
Impeccable critique, against the examples above.

1. **Start page, peer source and panel.** The new default and its label; the panel for Meridian
   (example 1), for an unmatched name, and with no desk; the fetch action against the fake
   connector giving example 4's counts; removing the file.
2. **Review.** The file named among the files read; the as-of and issuer refusals of example 6;
   the "no peer set" item; the search line of C7; the non-US fallback line of C6.
3. **Peer benchmark lead.** A canned run whose CP-1C handoff was written from the example 4 file:
   the peer range charts and the peer register draw the four peers, the source control on a
   figure opens the trace drawer naming the peers file, and no Yahoo wording appears outside the
   drawer and Evidence.
4. **Evidence.** Example 12.
5. **Credit Snapshot preview.** Example 9's peer cells on the Deliverables page.

## Rulings

**New, plan step S0 (frozen before any build slice):**
`docs/rulings/2026-12-03-desk-public-peers.md`, holding:
- D-01, D-02 and D-SEARCH in the owner's words, and D-03 to D-08 as the owner answers them;
- C-01 to C-09 and C-SEARCH-PRIVATE;
- the host, the exact address shape, the series names, the five headers and the User-Agent, as S1
  proved them;
- what Yahoo's terms say, read on the day, and the owner's acceptance of the risk (D-05);
- the symbol table rows that were checked;
- the attribution and limitation texts as constants, copied by the builders without rewording;
- no new dependency.

The search parts wait for S2 (plan PR-0b): the new ruling's search section, which holds C7's
constants (the boundary sentence, the "search unavailable" line and the built-in tool's name),
and the dated note on `2026-11-29-cpdr-host-web-search-and-pdf.md`. Until PR-0b lands, the new
ruling says its search section is pending S2.

**Amended by a dated note in each, written at S0 (the last row at PR-0b):**

| Ruling | What changes |
| :--- | :--- |
| `2026-11-13-cpdr-web-lookup.md` | "cp-dr needs to look online for peer data" no longer describes peer discovery. The Yahoo clause's three headers describe the research module's fetch only; the run-start fetch is described in the new ruling. The 2026-11-17 rule that a Yahoo page is cited with Source type `Other` and a limitation extends to the peers file. |
| `2026-11-13-appendix-and-routing-scope.md` | The scope file now cuts TDR.4 to TDR.6 for CP-DR under the new ruling. TDR.2 stays for its own gap rows, no longer for the peer pack's. |
| `2026-11-25-layer-1-in-all-assessment-pathways.md` (lines 82 to 87, 138 to 139) | Peers come from the desk's file by default, not from CP-DR's peer pack. |
| `2026-11-15-pathway-tiers-and-caps.md` (line 138) | The same. |
| `2026-11-15-method-script-checks.md` (lines 266 to 270) | "CP-DR's peer pack carries no multiple" becomes history; the outside operands are the peers file's. |
| `2026-11-26-coverage-analytics.md` ("A second source: the RV book") | Notes a third use of the desk's RV book: choosing public peers at run start. Coverage itself is unchanged. |
| `2026-11-30-redo-review.md` (D-5, D-6, D-8; D-14) | D-5/6/8: the stored book is also read at run start for peer selection. D-14 is unchanged and says so. |
| `2026-12-02-free-market-sources.md` (O-1, O-2, O-5, R-1) | R-1's provider table gains `Public peers` and its host. O-1, O-2 and O-5 apply to it as written. |
| `2026-11-29-cpdr-host-web-search-and-pdf.md` | Item 1: host search through Brave or Tavily is replaced by Copilot's built-in search (D-SEARCH), with the trade-offs of C7. Item 2: result addresses are recorded from session events. Item 3: the blocker still screens `fetch_page` and the SEC tools; for built-in search it becomes detection after the fact and an instruction (C-SEARCH-PRIVATE). Item 4: the gate counts built-in queries from events. |

`AGENTS.md` needs no change: nothing in it names the peer pack or the search provider.

## Known limitations

- Yahoo Finance is an aggregator. Its data addresses are undocumented and can change, slow or
  refuse without notice. When they do, the figures are gaps and the analyst can name peers or give
  figures instead.
- A figure's date is its period end. Yahoo does not say when it was published (D-06).
- EBITDA is Yahoo's definition, not the issuer's adjusted EBITDA. Yahoo has no FFO line.
- Yahoo's history is short: about four fiscal years, and the latest trailing twelve months. An
  as-of date further back has gaps.
- Figures are in each peer's reporting currency and in single units. Nothing is converted.
- Private peers are excluded. An issuer whose group has no public company gets no desk peers.
- The peer list is only as good as the RV book's grouping, its Public/Private column and its
  Bloomberg column. A stale book is used as it stands, with its read time and stale mark shown.
- The issuer is found by exact name, Company or admin alias. A new issuer the book spells
  differently needs an alias first.
- The symbol table covers the listed exchange codes only.
- The fetch exists only in the live application.
- With built-in search, queries cannot be blocked before they leave, results are undated, and
  availability depends on a policy the application does not control.
- No paid run proves that Peer benchmark uses the file well. That needs a new run, a separate
  explicit action by an analyst.
- A run started before this build cannot be resumed after it (finding 7).

## Not verified

- That Yahoo's fundamentals time-series address answers the plain five-header request from the run
  machine, its series names, its answer shape, how it answers an unknown symbol, and how many
  series one request may carry. All are S1's to prove; every Yahoo detail above is proposed.
- Yahoo's terms of use. Not read for this revision.
- The symbol table, written from general knowledge.
- The Public/Private values and the exchange codes in the owner's RV book, and whether a Borrower
  Name's rows always share one Bloomberg ticker and one Sub-Group.
- Whether the Copilot SDK (pinned at 1.0.28, not installed in this session) accepts a built-in
  tool name beside `custom:*`, what that name is, whether the built-in search raises a permission
  request, whether session events carry its query and result addresses, whether the SDK can report
  a session's tools without a model request, whether a built-in search is billed and reported in
  the session's usage events, and whether the web-search policy applies to SDK sessions. All are
  S2's to prove. The coordinator's two facts about the adapter were checked in
  the code; the rest were not.
- The owner's quotes. They reached the drafting agent through the coordinator's brief and
  messages, not from the owner directly.
- Whether the free-market-sources plan's `--origins` step is in flight on another branch.
- That a retained SEC company-concept answer's page text can be quoted verbatim by the existing
  row check (example 10 tests it).
- That nothing re-runs the method checks on an older run's stored handoffs.
- That `inbox/runs.py` `command` is the only place the launch argv is built.
- Which tests that read the start form's template depend on its `cp_dr_public` value.
- No search of GitHub for similar code was made: `gh` is absent in this session. `yfinance` is
  known from general knowledge only; it adds packages and uses a cookie and crumb, which this
  build excludes.
