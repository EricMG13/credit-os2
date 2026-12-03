# Desk public peers

Spec revision 10, 3 December 2026. Revision 10 applies Codex's review of revision 9 (DP9-01
and DP9-02, listed below) and changes nothing else. Revision 9 applied Codex's review of revision 8 (DP8-01 to
DP8-07, listed below) and recorded owner decisions D95, D96 and D97. Revision 8 recorded two owner decisions of 2026-12-03: D88
(Bloomberg replaces Yahoo Finance as the source of the peer figures; it supersedes D-05 and
D-09) and PL-9 (PR #346, host mode, lands on `main` first). Earlier revisions: 2 recorded
D-03 to D-08 as recommended; 3 the owner's acceptance of C-SEARCH-PRIVATE; 4 the `/advisor`
findings; 5, 6 and 7 the three cross-vendor reviews (Codex, xloop rounds 1 to 3) and owner
decision D83 (the split). Written by `mx-architect` (Fable 5.2) from the coordinator's brief
(`.superpowers/sdd/desk-peers/brief-architect-rev8.md`; revision 9 from the coordinator's
dispositions, `.superpowers/sdd/desk-peers/xloop-rev8-dispositions.md`; revision 10 from
`.superpowers/sdd/desk-peers/brief-architect-rev10.md` and
`.superpowers/sdd/desk-peers/xloop-rev9-dispositions.md`). Base: `origin/main`
`86ac2e524`. Plan:
`docs/superpowers/plans/2026-12-03-desk-public-peers.md` (revision 10). No code, test, ruling or
record was changed in writing it. The ruling is plan step S0; its first sitting is committed
(`59417cdf5`, written for Yahoo) and its second sitting rewrites it for this revision.

## Scope of this approval (D83, D88)

Owner decision D83 (2026-12-03, chat, as quoted to the drafting agent by the coordinator):
"D83 split as recommended". Owner decision D88 (2026-12-03, chat, as quoted the same way):
"D88 Bloomberg".

- **In this approval:** C1 to C5; examples 1 to 9 and 12; journeys 1, 3, 4 and 5, and journey
  2 less its search line and its fallback line; the peer ruling (plan S0); the spikes S1 (now
  a Bloomberg field check on the work PC) and S2. S2 is run and its findings are recorded,
  because the follow-on plan needs them; it gates no build here.
- **Deferred to the follow-on plan (D83); not approved for build:** C6 (the fallback) and C7
  (search) as build contracts, examples 10 and 11, journey 2's search and fallback lines, the
  search ruling and the dated note on the 2026-11-29 ruling. Their text is kept below, marked,
  as that plan's starting point.
- **The owner's decisions stand,** except D-05 and D-09, which D88 supersedes. D-07, D-SEARCH
  and C-SEARCH-PRIVATE are decided as written; D83 defers their build, not the decisions.
- **Until the follow-on plan lands,** Research keeps the search it has today, unchanged. A
  figure the RV book does not hold stays a worded gap for every peer, US or not, and Peer
  benchmark states it.

What revision 10 changed, by Codex finding (review of revision 9, the second round on the
design D88 brought; record:
`~/.agents/xloop-runs/desk-peers-rev9-r2-codex/claudex-zfwsg4_i/result.json`, verdict REVISE;
both findings accepted by the coordinator,
`.superpowers/sdd/desk-peers/xloop-rev9-dispositions.md`):

- **DP9-01** (High). C2: the currency override passes for a market field only on a row that can tell an honoured override from an ignored one, within the ruled 0.5% relative tolerance (plan S1, step 6).
- **DP9-02** (Medium). C2 and example 12: Evidence builds the book's provenance only from bytes verified against the source row's pinned hash; otherwise the field is absent and the source issue is reported. Example 12 gains a replacement file.

What revision 9 changed, by Codex finding (review of revision 8, the first round on the design
D88 brought; record: the one `result.json` under
`~/.agents/xloop-runs/desk-peers-rev8-r1-codex/`, verdict REVISE; each finding's evidence was
read at the cited line and held, so none is rejected; the coordinator's rulings are in
`.superpowers/sdd/desk-peers/xloop-rev8-dispositions.md`):

- **DP8-01** (High). C2: the currency override is established for each market field on its own, against a value independently identified in the requested currency (plan S1).
- **DP8-02** (High). C2: the peers write has its own placement mode, which refuses under the upload lock when any reserved name is held. Example 6b gains two interleavings.
- **DP8-03** (High). C2: a peer-money cell is read from its stored number whatever its percentage style. Examples 4 and 4a gain a percent-styled cell.
- **DP8-04** (Medium). C2 and example 12: the book's provenance is its own optional field on the source row, drawn on Evidence for used and unused sources.
- **DP8-05** (Medium). C5: a reserved name is validated in every mode; the desk-file instructions and the check apply only under `desk_public` with Peer benchmark in the run. Example 8 gains one case.
- **DP8-06** (Medium). D-11: no row of a reference code meeting the whole pass condition, for any reason, is the stop (plan S1).
- **DP8-07** (Medium). C2: a reversible encoding for workbook text in the file's cells. Example 4's book gains a description that needs it.
- **D95, D96, D97 (owner, 2026-12-03).** Recorded under Decisions: D95 decides C-12's period, D97 decides C-13, D96 the licence question. No owner decision on this design is open; D-11 arises only if S1 stops.

What revision 8 changed, by decision:

- **D88 (owner).** The peer figures are Bloomberg's, read from the desk's stored RV book:
  cached values of BDP formulas the desk refreshes in licensed Excel on the work PC. The
  application makes no outside request for them, generates no workbook and writes no formula.
  Yahoo is dropped entirely: no host, request, header, User-Agent, terms clause, symbol table
  or kept answer. Changed: Intended outcome, D-04's wording, D-05 (superseded), D-06
  (restated), D-09 (withdrawn), C-01, C-06, C-07 and C-09 (the last three withdrawn), findings
  1, 2 and 8, new finding 10, Scope, C1 (no symbol table), C2 (rewritten), C3 (the panel and
  the action), C5 (how the launcher finds the file; the labels), the invariants table,
  examples 1, 2, 4, 5, 6, 6b, 7, 7c, 8 and 12, the journeys, Rulings, Known limitations and
  Not verified.
- **New choices of this spec (reversible; redirect by ID):** C-10 (the stored desk book
  carries the figure columns), C-11 (the file is a pinned source with its provenance inside;
  no origin record), C-12 (one fiscal-year period per peer; the proposed columns and formulas)
  and C-13 (a stale tab withholds every figure).
- **D-11 (new, raised only if S1 stops).** A required Bloomberg field does not resolve, or
  the licence or the refresh path is not available.
- **PL-9 (owner).** Recorded in the plan: P5 is dispatched only after PR #346 is on `main`
  and `main` is merged into the run branch.
- **What went with the network fetch.** The pinned host, the headers, the redirect rule, the
  request and answer caps, the kept answers, the origin record with its fingerprint in the
  queued record, the `--origins` carrier, and the fetch-in-flight rules of DP-01, DP5-01,
  DP5-02 and DP6-01. What an instant local write still needs is kept: the file is placed
  without replacing, and the write is refused while the draft holds a file of that name.

Revisions 4 to 7 below are history. Where they name Yahoo, a fetch, an origin record, kept
answers, a fingerprint or `--origins`, D88 and C-11 supersede them.

What revision 7 changed:

- **D83.** The scope statement above; C6, C7, examples 10 and 11 and the search ruling are
  marked deferred; C5's two mentions of the fallback are forward notes only; D-10 applies to
  S2's recorded outcome only.
- **DP6-01** (Codex, xloop round 3 on revision 6, High; its evidence was read at the cited
  line at the base and held). C2: "Other writers on the draft". The peers file is placed
  without replacing, and its publication is made under the records lock and refused while a
  carry runs. Example 6b gains three cases.
- **DP6-02 to DP6-07** (Codex, round 3) are about C6 and C7. They change nothing here and are
  recorded in the plan ("Carried to the follow-on plan").

What revision 6 changed, by Codex finding (xloop round 2 on revision 5; each finding's evidence
was read at the cited line at the base and held, so none is rejected; the coordinator's rulings
are in `.superpowers/sdd/desk-peers/xloop-r2-dispositions.md`):

- **DP5-01.** C2: a fetch is refused while the draft holds a peers file, and one fetch runs at a
  time. Example 6b gains the refused second fetch.
- **DP5-02.** C2, C5: the approved origin's fingerprint, or `none`, is carried in the queued
  record and checked wherever the record is then stored; `--origins` is passed whenever the
  approval holds one. Example 7c gains two cases.
- **DP5-03.** C5: the peers entry is resolved once and given to the acceptance check, the
  retained method-check record and the task a resume rebuilds. Example 8 runs one wrong figure
  through all three.
- **DP5-04.** C5: T4.2 and T4.7 join the check, and the borrower exception is the pinned issuer
  only. Example 8 gains three cases.
- **DP5-05.** C5: a figure whose basis cannot be resolved is `disagreed` and sent back. Example 8
  asserts the handoff decision.
- **DP5-06.** C6: a fallback row carries its period start and end, and a claim is resolved only
  by a fact of its basis. Example 10 gains one case.
- **DP5-07.** C7: what the review said about search is bound into the approval. Example 11 gains
  one case.
- **DP5-08.** C7: at most N built-in searches in one exchange, denied by the host's hook; D-10
  gains the bound. Example 11 gains the boundary case.
- **DP5-09.** C7: the runtime's own folder is checked for a kept query and cleared. Example 11
  gains one conditional case.
- **DP5-10.** Rulings: the search rules are their own ruling document.
- **DP5-11.** C1: the stale mark is the desk's combined rule. Example 2 gains one case.
- **Low.** Not verified: the prior-art search's result replaces "no search was made".

What revision 5 changed, by Codex finding (each finding's evidence was read at the cited line at
the base and held; the coordinator's rulings are in
`.superpowers/sdd/desk-peers/xloop-r1-dispositions.md`):

- **DP-01.** C2: the file, its origin and its answers are published together, and the approval
  binds the peers origin; Submit's check is given the issuer. Example 6b is new.
- **DP-02.** C5: review, launch and resume read the origin with its answers verified, and an
  approved origin that no longer verifies refuses the launch or resume. Example 7c is new.
- **DP-03.** C5: Peer benchmark is told not to discover peers, with a file and without one.
  Example 7 freezes its complete instructions.
- **DP-04.** C5's match rule: peer, measure, basis, currency and exact period end, compared
  across declared scales; two candidates are unverified. Example 8 gains three cases.
- **DP-05.** C5's membership check covers T4.1, T4.3 to T4.5 and T4.8, and a figure stated where
  the file has a gap or no row disagrees. Example 8 gains two cases.
- **DP-06.** C7: the built-in search inside the exchange and its hold; D-10 gains the budget
  boundary. Example 11 gains the adapter-level case.
- **DP-07.** C7: a flagged query is screened before anything is stored and is kept as a hash
  everywhere. Example 11's flagged-query bullet names the four places and the resume.
- **DP-08.** C6: every fallback row cites a retained page and is checked against it, with the
  filing-date cutoff for an SEC fact. Example 10 gains four cases.
- **DP-09.** C1: exactly one tab for the issuer, and that tab's own read time and stale mark.
  Examples 1 and 2 gain one case each.
- **DP-10.** Changed the plan only (the D-09 path).
- **DP-11.** C6: without search a non-US peer's missing figure stays a gap; the review's sentence
  is replaced. Example 10 gains the launch-argument case.
- **Lows** (the prior-art result, P4 before P5, the keys and owned files) changed the plan only.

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

Closest precedent: the 2026-11-30 redo-review ruling, under which Coverage reads the desk's RV
book workbook as saved (`rv_book`, cached values, nothing recalculated or written).

## Intended analyst outcome

An analyst starting a run gets the issuer's public peers without research having to find them.

- The peer list is the public companies in the issuer's group in the desk's RV book. Code picks
  it. No model chooses a peer.
- Each peer's figures are Bloomberg's, as the desk's RV book held them at its last read: the
  cached values of Bloomberg formulas on the same rows that carry the peer's ticker. Code
  writes them into the run as one source file, "Public peers", before Submit. Every figure
  carries its currency, unit, period end, basis, and the tab, row and column it was read from.
  Every missing figure is a gap in words.
- Peer benchmark (CP-1C) takes the peer set and the figures from that file. It still decides which
  peers are comparable and works out every statistic.
- Research (CP-DR) keeps its research questions and stops discovering peers.
- Where the book holds no figure, research may look that one figure up for the named peer: SEC
  EDGAR for a US peer, the company's investor-relations pages for a non-US peer (last slice;
  deferred to the follow-on plan, D83).
- Research searches the web with GitHub Copilot's own built-in search. The Brave/Tavily search
  client and its key are retired. (Deferred to the follow-on plan, D83. Until then Research's
  search is unchanged.)

## Decisions

Reply by ID. "Explain D-04" is read-only.

### Decided by the owner (2026-12-03, chat, as quoted to the drafting agent by the coordinator)

- **D-01 Outcome.** "review cp-dr - proving to be over complicated for the use and failing to find
  peers for most issuers. might be overly strict on qualified peers." "all the data it need should
  be on yahoo finance, so search does not even need to read fillings". "over complicating again. we
  need public peers, we have data Yahoo, the RV book is already grouped and has public/private and
  descriptions, and EDGAR or search IR for public no-US." The outcome stands. The source the
  owner named here, Yahoo, is replaced by D88.
- **D-02 Bloomberg column.** "yes Bloomberg is the equity ticker, go ahead with /dev". The RV
  book's Bloomberg column holds the company's equity ticker (for example `VOD LN`). The CP-3
  schema reference calls Bloomberg and FIGI "exact instrument identifiers"; for this column the
  owner's word governs and S0 records it.
- **D88 Bloomberg.** "D88 Bloomberg", accepting the coordinator's recommendation: "Bloomberg:
  peer figures from BDP formulas refreshed on the work PC (tickers already in the RV book);
  re-plan C2, replace S1 with a field check". The reason, as the coordinator recorded it:
  Yahoo's Terms of Service (read 2026-12-03, "Last updated: 1 November 2026",
  legal.yahoo.com/us/en/yahoo/terms/otos/index.html) bar collecting data "using any automated
  means … for any purpose without our express, prior permission", commercial use, and building
  a database from its content. D88 supersedes D-05 and D-09. Yahoo is dropped entirely.
- **D95 The period (was C-12's choice).** "D95 fiscal year, D97 write with withheld gaps". One
  fiscal-year period per peer (`FUND_PER=Y`); every fundamental on a row shares the Peer
  Period End beside it.
- **D96 The licence.** "Confirmed allowed now; record it in the ruling". Sending the Public
  peers file, with its Bloomberg figures, to a module's model provider in a paid run, and Peer
  benchmark carrying those figures into the issuer library, is within the desk's Bloomberg
  licence, on the owner's word. S0's ruling records it. It does not hold back PR-1's merge.
- **D97 A stale tab (was C-13).** The same quote as D95. A stale tab still writes the file,
  with the peer list and every figure a worded "withheld" gap.
- **D-SEARCH Search.** "check github co-pilot setting regarding this. i think this
  overcomplicated. the work pc VS code and co-pilot can do search already, why am i adding
  external dependencies." Then: "use copilot built-in search, drop brave/tavily". Research sees
  Copilot's built-in web search beside its own tools. Every other built-in tool stays hidden, the
  built-in web fetch included. The Brave/Tavily client and the `CREDIT_OS_SEARCH_API_KEY` and
  `CREDIT_OS_SEARCH_PROVIDER` variables are retired. The project's `fetch_page` and its retention
  stay, so a page can be cited only once it has been fetched and retained. Capability C7. The
  decision stands; its build is deferred to the follow-on plan (D83).
- **D83 The split.** "D83 split as recommended". Approved now: the spikes (S0, S1, S2), PR-0
  and PR-1, which is the desk peers (C1 to C5). Search (C7) and the fallback (C6) are planned
  again after S2's facts are recorded, under their own spec and plan revision, Codex review
  and approval card. D83 also settles D82 (plan, "Ceiling").

### Decided by the owner as recommended (2026-12-03, chat: "Approve D-03 to D-08 as recommended")

In each item below, the recommendation is the owner's decision, except D-05, which D88
supersedes. For D-03, plan step S1 still lists the distinct Public/Private values in the book
(counts only), so the coordinator can confirm the rule matches the real data. If no cell reads
`Public`, the coordinator reports that to the owner before P2 is dispatched.

- **D-03 Which Public/Private values mean public.** A row is public only when the cell reads
  `Public` (spaces trimmed, letter case ignored). Anything else is not public: blank,
  `Private`, an error token.
- **D-04 Group, fallback and cap.**
  - The group is the issuer's Sub-Group on the issuer's own sector tab.
  - When that gives fewer than three public peers with a Bloomberg ticker, the group widens to
    the issuer's Sub-Sector on the same tab: the Sub-Group's peers first, then the rest. (The
    owner approved this as "with a Yahoo symbol"; under D88 the ticker itself is what the
    figures are keyed on, so the count is of peers with a ticker.)
  - At most 10 peers, in the book's own row order. A peer left out by the cap is named in the file.
  - The alternative, a group that spans every tab, is not taken: the same Sub-Group word on two
    sector tabs would mix sectors.
- **D-05 Yahoo Finance as the default figure source. Superseded by D88.** Its three parts are
  restated for the new source:
  - (a) Risk. The figures come under the desk's own Bloomberg licence, through the Excel
    add-in the desk already uses for this workbook. No terms of an outside website are relied
    on. The file carries a limitation line: internal desk use under the desk's Bloomberg
    licence, not for redistribution outside the run.
  - (b) Citation label. In the file and on Evidence the source reads "Bloomberg (desk RV
    book)". Peer benchmark cites the file with the source type S0 freezes (proposed `Other`,
    as the 2026-11-17 amendment rules for a figure that is not from the company's filing) and
    the limitation.
  - (c) EBITDA. The EBITDA written is Bloomberg's field definition, labelled so. It is not the
    issuer's adjusted EBITDA and Peer benchmark must say so wherever it compares the two.
- **D-06 Runs with a past as-of date (restated for D88).** A BDP formula returns the latest
  figure at the time Excel refreshed it, not a figure for a chosen date. A figure is written
  only when its own date in the book (its period end, or its market date) is on or before the
  run's as-of date. Otherwise it is a worded gap. So a run with an as-of date in the past
  mostly gets gaps, and the file says a period ending shortly before the as-of date may not
  have been public on it. No history formula (BDH) is used in this build.
- **D-07 Filling figures the book does not have.** One fallback, in the run, by Research, for
  named peers and named measures only: its existing SEC tools for a US peer, the company's
  investor-relations pages for a non-US peer. It is the last slice (P7). Under D83 its build
  is deferred to the follow-on plan. The owner approved it as "figures Yahoo does not have";
  the follow-on plan restates it for the book. The reasons recorded in revision 7 stand (SEC
  filing data has no EBITDA line; several possible tags per measure; Research already has the
  SEC lookup, page retention and the quote check).
- **D-08 Precedent M&A discovery (TDR.7).** Removed with the peer pack. Precedents the analyst
  types on the start page stay.

Two more would be raised only if a spike stops; the plan names the stop conditions:

- **D-09 (withdrawn).** It covered Yahoo answering only with a cookie or a browser User-Agent.
  D88 removes the request it was about. The ID is not reused.
- **D-10 (only if S2 fails).** The built-in search cannot be shown to the research session alone,
  or the application cannot see its queries and result addresses, or a search is billed and the
  application cannot see the charge, or a model request a search causes cannot be covered by the
  run's hold before it is sent, or the host cannot bound the number of searches in one exchange
  before they are sent. See C7. Under D83 it applies to S2's recorded outcome only: no build
  slice of this approval waits on it, and a stop is reported to the owner for the follow-on
  plan.
- **D-11 (only if S1 stops).** On the work PC, one of the four reference exchange codes `US`,
  `LN`, `FP` and `NO` has no row that holds revenue, EBITDA, a currency and a period end
  together, whatever the cause, after one fresh refresh (plan S1); or the
  Bloomberg licence or the Excel refresh path is not available to the desk for this workbook.
  P2 to P5 stop until the owner rules.

### Choices applied by the coordinator or this spec (reversible; redirect by ID)

- **C-01 Where and when (R-A).** Selection and the write of the file happen before Submit, in
  the live application, by one analyst action on the Documents step. The action reads the
  stored book and makes no outside request. No module fetches peer figures. The standalone
  run-start service, synthetic mode and the preview have no desk: they say "no desk: no public
  peers" and offer no action.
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
- **C-06 (withdrawn, C-11).** The `--origins` carrier is not built by this plan. The launcher
  finds the file among the run's pinned sources.
- **C-07 (withdrawn, C-11).** There is no origin record and so no provider label for it. The
  file's own Source column names the source.
- **C-08 Coverage's nearest-peer panel is untouched.** It reads Peer benchmark's T4.1, which keeps
  its shape.
- **C-09 (withdrawn, D88).** The Bloomberg-to-Yahoo symbol table is gone. A peer's ticker is
  used as the book writes it; whether Bloomberg knows it shows in the figure cells.
- **C-10 Which workbook carries the figures (this spec).** The desk's stored RV book, the one
  C1 already selects from (`react_frontend.market.Desk`), on the same rows that carry the
  Bloomberg ticker. It is not the run's own Sector RV workbook (finding 8). Reasons: selection
  and figures come from one read; the stored book is at hand on the Documents step, before
  Submit, where the run's own workbook is refreshed only at launch; and it needs no second
  workbook path or reader. The alternative is the run's Sector RV source, read at launch from
  the refreshed copy; it would move the file's writing after Submit, where the review cannot
  show it.
- **C-11 The file is a pinned source with its provenance inside (this spec).** No origin
  record is written for it. The existing `written` record cannot describe it: it requires
  between 1 and 30 kept answers, each with an `https` address on a host listed for the
  provider (finding 1), and a book read has neither. Changing that rule, or adding a record
  kind, would touch the record schema, the kept-answers checks, the carry, Submit's
  `kept_for_run` and Evidence, to carry facts the file already states. The file is recognised
  by its reserved name and its layout (C2). Cost, stated plainly: a file a person writes by
  hand in that layout and uploads under that name is read as the peers file, with the
  provenance it claims. The alternative is a new record kind `book` (name, SHA-256, tab, read
  time, as-of) with the launcher carrier of revision 7.
- **C-12 One period per peer, and the proposed columns (this spec; the period is decided by
  the owner, D95).** Twelve columns on the
  book's issuer rows: nine measures, the currency, the period end and the market date (C2).
  The fundamentals are asked for the latest fiscal year, so every flow and balance on a row
  refers to the one period end beside it. The alternative, one line: trailing-twelve-months
  fields for the flows, with the period end of the latest reported period. Every field
  mnemonic and formula is proposed and unverified until S1.
- **C-13 A stale tab withholds every figure (this spec; decided by the owner, D97).** When the issuer's tab is stale by
  the desk's own rule, the file is still written with the peer list, and every figure reads
  as a worded gap that says the figures are withheld. This is the rule TODO item 26 states
  for the Sector RV input ("withhold stale values when refresh fails"), applied to the desk
  book. The alternative is to refuse the action.
- **C-SEARCH-PRIVATE (coordinator, applied, reversible; accepted by the owner 2026-12-03, chat:
  "accept C-SEARCH-PRIVATE as drafted").** Built-in search stays on for private
  cases. The prompt tells the model to put no file name and no figure from the run's files in a
  query. Flag from the drafting agent: the 2026-11-29 ruling, item 3, made full research on private
  cases conditional on a "hard pre-flight leak blocker" that screens every outbound search. That
  blocker cannot screen a built-in tool's query, so for search this replaces a hard control with an
  instruction. The setting can be reversed; a query already sent cannot be recalled. Approval of
  this spec is the owner's acceptance of that trade-off and the search ruling (plan PR-0b)
  quotes it. The alternative is one
  line: no built-in search on private cases.

## Checked against `main` at `86ac2e524`

Corrections and findings a builder must know.

1. **The `written` origin record does not fit a book read (C-11).** `public_origin.py`:
   `WRITTEN_HOSTS` (lines 57 to 62) lists the hosts of each provider; `_written_ok` (lines 171
   to 189) needs a provider with hosts, between 1 and `MAX_ANSWERS` (30, line 63) answers, and
   every answer's address on one of those hosts over `https`; `_written` (lines 210 to 224)
   refuses a row with no answer; `_answers_held` (lines 319 to 324) holds a written record
   only while every answer's bytes are kept. A file written from the stored book has no
   answer and no address. Also unchanged from revision 7: no writer of a written file, no
   `--origins` argument and no launcher reading of origin records is on `main`.
2. **The book's reader takes only the columns it lists.** `rv_book.py`: `ISSUER_HEADERS`
   (lines 30 to 56) are all required; `_issuer_rows` (lines 466 to 475) keeps only the columns
   in `_TABLE_NAMES` (line 111); `_header_problem` (lines 455 to 463) fails a tab whose listed
   header is missing or repeated. So a figure column is not read today, and it cannot simply
   join `ISSUER_HEADERS`: every tab without it would stop reading. `_value` (lines 304 to 315)
   already gives what C2 needs for a cell: blank is not supplied, an Excel or Bloomberg error
   keeps its text as a token (`is_error`, lines 255 to 259), a numeric column is read as a
   `Decimal` from the cell's stored text, never through a float. `_workbook_rows` (line 511)
   reads each cell's saved value (`reading(cached_formulas=True)`). The store keeps each row's
   cells by name (`react_frontend/market.py`, `_tab_values`, lines 608 to 621), so a new name
   needs no new table.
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
8. **The stored desk book and the run's Sector RV workbook are two inputs (C-10).** Nothing in
   the code ties them, even when both are copies of the desk's one maintained workbook.
   - The stored desk book is the workbook at the path an admin sets in Market settings
     (`react_frontend/market.py`, `Options.path`, line 71). The live application reads it on
     an interval (`Desk._read_book`, line 1761, calling `rv_book.read_rv_book`), as saved,
     read-only, and keeps the last good rows of each tab in its own store. C1 selects from it.
     `.importlinter` keeps `react_frontend` out of `owners` and `research`; `run_start` sits
     in the same layer as `rv_book` and `rv_matching` and may import them, but
     `deploy_workflow` never imports `react_frontend`, so the live application hands the
     stored rows to the run-start code through a port.
   - The Sector RV refresh input is an `.xlsx` source pinned to one run
     (`sector_rv_refresh.py`). At launch, after Submit, `owners/cpos_launch.py`
     `_sector_rv_check` (line 753, called at line 1842) finds a source with Bloomberg formulas
     (`inspect_sources`, line 588), has the work PC's command refresh a staged copy
     (`refresh_workbook`, line 786; the command is named by `CREDIT_OS_SECTOR_RV_REFRESH_CMD`,
     line 38) and keeps the verified snapshot for that run with a receipt. The module never
     writes a workbook (its docstring, lines 1 to 6). `run_expectations.py`
     `_sector_rv_pending_item` (line 838) tells the analyst a refresh is pending.
   - The peer-figure columns go on the stored desk book.
9. **Search.** `copilot_adapter.py:1180` passes `available_tools=["custom:*"]` and
   `reject_permission` refuses every permission request, so every Copilot built-in is hidden.
   Three things depend on the host seeing each search today (`model/handoff.py`, `web_search`):
   the leak blocker screens the query, the result addresses are recorded so `fetch_page` may fetch
   them (`weblookup._provenance_problem`), and the query is counted by the depth and bear-case
   gate (`research/plan.py`, `record_search`). C7 says what happens to each.
10. **The desk's stale mark is about the application's read, not Excel's refresh.**
    `_file_stale` (`react_frontend/market.py`, lines 762 to 770) is true when the stored read
    is older than the interval, when the latest attempt failed, or when the path changed;
    `tab_stale` (lines 825 to 834) adds a tab kept from an earlier read. Neither knows when
    Excel last refreshed the Bloomberg formulas: a workbook saved a month ago and read a
    minute ago is not stale. So the time of the Bloomberg refresh is not known to the
    application. What it does know, and what C2 relies on: each figure's own date in the book
    (its period end or its market date), each cell's error token when a refresh failed, and
    the tab's read time and stale mark.

## Scope

In scope:
- Peer selection from the desk's stored RV book, by code.
- Reading twelve optional peer-figure columns of that book, as saved.
- Bloomberg figures written at run start, from the stored book, as one source file.
- The start page: the peer-source control, the Documents-step action, the review.
- The launcher: research stops discovering peers; Peer benchmark reads the file; one new check.
- The Credit Snapshot peer cells for new and older runs.
- One work-PC task in `docs/TODO.md`: adding the columns to the maintained workbook.
- Research's search through Copilot's built-in tool; the Brave/Tavily client retired (deferred
  to the follow-on plan, D83).
- The fallback for missing figures (last slice, subject to D-07; deferred to the follow-on
  plan, D83).

Out of scope:
- Path B (C-05).
- Coverage's nearest-peer panel (C-08).
- Private peers. A private row in the group is counted in the file and not listed.
- An admin screen for the public values or the figure columns.
- Any change to how Peer benchmark decides comparability or computes statistics.
- Any outside request for peer figures, any Bloomberg API or terminal connection from the
  application, any history formula (BDH), any new package.
- Generating a workbook or writing a formula. The desk adds the columns in Excel. Excel is an
  input format (`AGENTS.md`).
- Having the application refresh the desk book. It is read as saved. The per-run refresh of
  `sector_rv_refresh` is for the run's own Sector RV source and is not changed.
- LibreOffice. Formula values are the ones Excel saved.
- OpenAI's hosted search under the `web-search` ruling (`web_search_run`, provider `openai`). It
  is a different path from the Brave/Tavily client and is untouched.
- A paid run. Nothing here calls a model provider.

**No external dependency and no outside request for the figures.** The figures are read from
the stored book with the reader already in the repository (`rv_book`). The build adds no
package, no key, no account and no host.

## The capabilities

### C1. Peer selection from the RV book

**Contract.** Pure code in `run_start/public_peers.py`. Input: the stored book's rows, the admin's
alias table and tab mapping, each tab's own read time and stale mark, the issuer's name, and the
as-of date. Output: the peer list, the group line, the chosen tab's read time and stale mark, and
the rows left out with reasons. No network.

- **The port.** The live application gives the run-start service a callable that returns the
  desk's current stored book (rows, aliases, tab mapping, read time, stale mark) or nothing. The
  service holds it as it holds `public` and `standing`. With no desk the status reads
  "no desk: no public peers".
- **Finding the issuer.** `rv_matching.match_issuers` on the one issuer, by its name as typed on
  the page: Borrower Name, then Company, then the admin's aliases. There is no fuzzy match. An
  unmatched issuer returns the reason in `rv_matching`'s own words (`no RV book row`,
  `matches two issuers`) and no peer list. The panel says to add an alias in Market settings or
  choose another peer source.
- **One tab.** `rv_matching` widens a match to every row of the Borrower Name across the whole
  book, so the issuer's rows can sit on more than one tab. The issuer's rows must all be on one
  tab. When they are on several, no rule selects one: there is no list, and the reason says so
  in words, naming the tabs (the sentence is an S0 constant).
- **Read time and stale mark.** A tab can keep rows from an earlier read while the book's read is
  fresh (`rv_book.merge_last_good`). The preview, the group line and the stored file carry the
  chosen tab's own `rows_read_at`, not the book's read time, and the desk's existing stale mark
  for that tab (`react_frontend.market.tab_stale`: the file is stale, or the tab's rows are
  `kept`). The port hands that mark over for each tab; it is not worked out again here. So a tab
  read successfully (`kept` false) under an expired book or a failed whole-book read is stale.
  The selection uses a stale tab as it stands and shows the mark; the figures of a stale tab
  are withheld (C2, C-13).
- **The group (D-04).** The issuer's rows must give exactly one Sub-Group, compared trimmed and
  case-folded. If they give none or more than one, the Sub-Sector is tried on the same rule. If
  that fails too there is no list and the reason is stated.
- **A peer** is a Borrower Name other than the issuer's, on the issuer's tab, in the group, whose
  rows are public (D-03). One entry per Borrower Name. The description is the first Core Business
  Description written on its rows.
- **Left out, by name and reason:**
  - its rows disagree on Public/Private;
  - no Bloomberg ticker on any row;
  - its rows give more than one Bloomberg ticker (a trailing ` Equity` is dropped before the
    comparison);
  - it is past the cap of 10.
- **The ticker is used as the book writes it.** There is no symbol table and no check of its
  form (C-09 withdrawn). A ticker Bloomberg does not know shows as error tokens in that
  peer's figure cells, which are gaps.
- **Fallback.** Fewer than three usable peers in the Sub-Group widens the group to the Sub-Sector.
  Order: Sub-Group peers first, then the others, each in book order. The group line says which
  group was used and why.
- **Private rows** in the group are counted in one sentence and not named.

### C2. Bloomberg figures and the "Public peers" file

**Contract.** One analyst action writes `Public peers <as-of>.md` into the draft, from the
stored book's last read, through the existing `submissions.add_file`. The browser sends the
issuer's name and the as-of date. It sends no ticker and no figure. No outside request is
made, no workbook is opened by the action (the stored rows are used), and no origin record is
written (C-11).

- **Where the figures live (C-10, finding 8).** On the desk's maintained, formula-bearing RV
  workbook, in twelve columns on the issuer table, on the same rows that carry the Bloomberg
  ticker. The desk refreshes the formulas in licensed Excel on the work PC and saves. The
  application reads the saved values and never the formulas. Adding the columns is a work-PC
  task for the desk (`docs/TODO.md`, plan S0), not something the build does.
- **Columns, fields and formulas (C-12). Every mnemonic and formula below is proposed and
  unverified:** written from general knowledge, not from Bloomberg's field definitions. S1
  proves them on the work PC and S0 freezes what S1 proved. In the formulas `$G2` stands for
  the row's Bloomberg cell and `$X2` for its Peer Currency cell; the real letters are the
  workbook's.

  | Header in the book | Key | Kind | Field (proposed, unverified) | Formula (proposed, unverified) |
  | :--- | :--- | :--- | :--- | :--- |
  | Peer Currency | | text | `EQY_FUND_CRNCY` | `=BDP($G2&" Equity","EQY_FUND_CRNCY")` |
  | Peer Period End | | date | `LATEST_PERIOD_END_DT_FULL_RECORD` | `=BDP($G2&" Equity","LATEST_PERIOD_END_DT_FULL_RECORD","FUND_PER=Y")` |
  | Peer Market Date | | date | `LAST_UPDATE_DT` | `=BDP($G2&" Equity","LAST_UPDATE_DT")` |
  | Peer Revenue | `revenue` | flow | `SALES_REV_TURN` | `=BDP($G2&" Equity","SALES_REV_TURN","FUND_PER=Y")` |
  | Peer EBITDA | `ebitda` | flow | `EBITDA` | `=BDP($G2&" Equity","EBITDA","FUND_PER=Y")` |
  | Peer Total Debt | `debt` | balance | `SHORT_AND_LONG_TERM_DEBT` | `=BDP($G2&" Equity","SHORT_AND_LONG_TERM_DEBT","FUND_PER=Y")` |
  | Peer Interest Expense | `interest` | flow | `IS_INT_EXPENSE` | `=BDP($G2&" Equity","IS_INT_EXPENSE","FUND_PER=Y")` |
  | Peer Operating Cash Flow | `operating_cash_flow` | flow | `CF_CASH_FROM_OPER` | `=BDP($G2&" Equity","CF_CASH_FROM_OPER","FUND_PER=Y")` |
  | Peer Change in Working Capital | `working_capital_change` | flow | `CF_CHNG_NON_CASH_WORK_CAP` | `=BDP($G2&" Equity","CF_CHNG_NON_CASH_WORK_CAP","FUND_PER=Y")` |
  | Peer Cash | `cash` | balance | `BS_CASH_NEAR_CASH_ITEM` | `=BDP($G2&" Equity","BS_CASH_NEAR_CASH_ITEM","FUND_PER=Y")` |
  | Peer Market Cap | `market_cap` | market | `CUR_MKT_CAP` | `=BDP($G2&" Equity","CUR_MKT_CAP","EQY_FUND_CRNCY="&$X2)` |
  | Peer Enterprise Value | `enterprise_value` | market | `CURR_ENTP_VAL` | `=BDP($G2&" Equity","CURR_ENTP_VAL","EQY_FUND_CRNCY="&$X2)` |

  - The formulas assume the Bloomberg cell holds the ticker without ` Equity` (D-02's
    `VOD LN`). S1 counts the cells that already end in ` Equity`; if any do, S0 freezes a
    formula that suits both.
  - `FUND_PER=Y` asks for the latest fiscal year, so the seven fundamentals on a row refer to
    the Peer Period End on that row (C-12).
  - The currency override on the two market fields is there so one currency cell governs
    every figure on the row. Whether Bloomberg honours it, and in which currency and scale
    each field then answers, is S1's to establish. S1 checks each of the two fields on its
    own, on a row whose quote currency is not the requested one, against a value independently
    identified in the requested currency on the work PC; a difference from the plain field
    proves nothing about the currency. The tolerance is 0.5% relative (coordinator's ruling,
    2026-12-03): `x` is inside the band around the independent value `V` when
    `|x - V| <= 0.005 * |V|`. A row decides only if its cells are nonzero and its plain
    (unconverted) value lies outside the band around `V`, so that an ignored override could
    not pass; on such a row the field passes only if the overridden value lies inside the
    band. A row that cannot decide is passed over for another; a field with no deciding row
    is not established. Until it is established for a field, that
    measure is a standing gap in this build and the file says so.
  - Peer Market Date is the weakest proposal of the twelve: the field that dates a current
    market capitalisation is not known to the drafting agent. Without a proven market date
    the two market measures are standing gaps.
  - Bloomberg has no FFO line here. The file gives operating cash flow and the change in
    working capital as Bloomberg defines them. Peer benchmark states FFO from them by its own
    method, or states a gap.
- **What the reader takes (`rv_book`, finding 2).** The twelve headers are optional columns of
  the issuer table, matched as the reader matches its other headers.
  - A tab without them reads exactly as it does today. They never make a tab's header
    "changed", and they are not part of the test for an issuer table.
  - The nine measure cells are read by a peer-money path: the cell's saved numeric text,
    bounded as the reader bounds a number, straight to a `Decimal`, a blank as not supplied, an
    Excel or Bloomberg error as its token, any other text as its token. A percentage style on
    the cell changes nothing: `_number` (`rv_book.py`, lines 286 to 295) shows a
    percent-formatted cell through `percent_text`, so a stored `0.25` would be read as `25`;
    the peer-money path does not call it. The reader's existing percentage columns keep their
    treatment. The two date cells are read as the Maturity column is. The
    currency cell is read as text.
  - A header that appears twice on one issuer table is not read on that tab, and the tab's
    notes say so. The other columns are read.
  - The stored book keeps the new cells under their names. A book stored before this build
    has none until the desk's next read.
- **Labels and keys in the file:**

  | Label in the file | Key | Kind | Basis word |
  | :--- | :--- | :--- | :--- |
  | Revenue | `revenue` | flow | Fiscal year |
  | EBITDA (Bloomberg's definition) | `ebitda` | flow | Fiscal year |
  | Total debt | `debt` | balance | Fiscal year end |
  | Interest expense | `interest` | flow | Fiscal year |
  | Operating cash flow | `operating_cash_flow` | flow | Fiscal year |
  | Change in working capital | `working_capital_change` | flow | Fiscal year |
  | Cash and cash equivalents | `cash` | balance | Fiscal year end |
  | Market capitalisation | `market_cap` | market | Market |
  | Enterprise value | `enterprise_value` | market | Market |

- **A peer with several rows.** A Borrower Name can have one row per instrument, each with
  the same ticker and so the same formulas. For each column, the peer's value is the one its
  rows agree on: the supplied values, compared exactly, must be one value, and a row whose
  cell is blank is passed over. If two rows supply different values, or one a value and
  another an error token, the figure is a gap that names the rows. The row cited is the first
  that supplies the value.
- **Which figure is written (D-06, C-13).** For each peer and each of the nine measures, in
  this order; the first rule that applies decides:
  1. the issuer's tab is stale: a gap, withheld;
  2. the tab has no column for the measure, or S0 froze the measure as a standing gap: a gap;
  3. the measure's cell is blank, an error token or not a number: a gap, naming the token
     where there is one;
  4. the peer's Peer Currency is not three capital letters as written: a gap;
  5. the figure's date is missing or unreadable: a gap. The date is Peer Period End for a
     flow or a balance and Peer Market Date for a market measure;
  6. that date is after the run's as-of date: a gap, naming both dates;
  7. otherwise the figure is written, with that date as its period end.
- **Values.** The number as the workbook's cell stores it, written in plain decimal notation
  with no exponent, as text or `Decimal`, never through a float. No rounding, no conversion, no
  scaling. The Unit cell is one fixed word for the scale Bloomberg answers in, proposed
  `millions`, frozen at S0 from the field definitions S1 records and written as a word
  `method_scripts.scale_of` reads. The currency is the row's Peer Currency. A zero the book
  holds is written `0`.
- **Gaps, in words, never blank and never `0`.** The sentences are S0 constants; proposed:
  - `Gap: withheld. The RV book's <tab> tab is stale (rows read <time>)`.
  - `Gap: the RV book's <tab> tab has no <header> column`.
  - `Gap: not available in this build (<reason frozen at S0>)`.
  - `Gap: the RV book's <header> cell is blank`.
  - `Gap: Bloomberg returned <token>`.
  - `Gap: the RV book's <header> cell is not a number`.
  - `Gap: the RV book's rows for this peer disagree on <header>`.
  - `Gap: the RV book gives no currency for this peer`.
  - `Gap: the RV book gives no <Peer Period End or Peer Market Date> for this peer`.
  - `Gap: the RV book's figure is dated <date>, after <as-of>`.
  A file whose every figure is a gap is still written when there is a peer list: the gaps say
  why. With no peer list there is no action and no file.
- **Layout (a contract; the coordinator lands the hand-written file in F0).** The block below
  is a sketch with placeholders. The complete text of example 4's file, byte for byte, is frozen
  at S0 after S1 (plan S0), and F0a copies it. The file holds no clock time of its own: it is
  the same bytes for the same book read, issuer and as-of date.

  ```
  # Public peers for a run as of 2026-12-01

  Issuer: Meridian Towers Holdings. Group: Sub-Group "Towers" on the Telecoms tab of the RV book
  (rows read 2026-12-01 06:00 UTC).

  The peer list was drawn by code from the RV book: the public companies in the issuer's group.
  The figures are Bloomberg's, as the desk's RV book held them when it was read; they are not
  the companies' filings. EBITDA is Bloomberg's field definition, not the issuer's adjusted
  EBITDA. Each figure's date is its period end or its market date; the book does not say when a
  figure was published, so a period ending shortly before 2026-12-01 may not have been public
  on that date. Values are copied from the book's cells and arranged into these tables.

  ## Peers

  | Peer | Bloomberg | Group | Description |
  | :--- | :--- | :--- | :--- |
  | Alder Tower Corp | ALDR US | Sub-Group: Towers | <as the book writes it> |

  ## Figures

  | Peer | Measure | Basis | Period end | Value | Currency | Unit | Source | Book row | Book column |
  | :--- | :--- | :--- | :--- | ---: | :--- | :--- | :--- | :--- | :--- |
  | Alder Tower Corp | Revenue | Fiscal year | 2025-12-31 | 1840 | USD | millions | Bloomberg (desk RV book) | Telecoms, row 4 | Peer Revenue |
  | Elm Wireless Infrastructure | Interest expense | | | Gap: the RV book's Peer Interest Expense cell is blank | | | Bloomberg (desk RV book) | Telecoms, rows 8 and 9 | Peer Interest Expense |

  ## Not included

  <one line per public company left out, with its reason; one sentence counting private companies>

  ## Attribution

  <the S0 ruling's text: Bloomberg, internal desk use under the desk's Bloomberg licence, not
  for redistribution outside the run>
  ```

  The Book row cell is the tab and the sheet row number the reader recorded. The Book column
  cell is the header as the workbook writes it.
- **Cell encoding (part of the layout contract, frozen at S0 before F0a).** Workbook text
  written into a table cell or a structured line is encoded, in this order: `\` becomes
  `\\`, `|` becomes `\|`, and a line break (the line-feed character) becomes `\n`. The parser
  reverses it and recovers the original text exactly. So a description such as
  `Towers | fibre` adds no column and a line break ends no row.
- **One parser, and how the file is recognised (C-11).** `deploy_workflow/public_peers.py`
  (bottom layer) owns the layout: it renders the file from the selected peers and the read
  cells, and parses it back. The run-start writer, the review, the launcher, the Peer
  benchmark check and Evidence all use it. The writer must produce the F0 file's bytes from
  the F0 book rows.
  - The reserved name is `Public peers <YYYY-MM-DD>.md`.
  - A file under a reserved name that parses completely is the peers file, wherever it came
    from. One that does not parse is refused, never read as an ordinary document and never
    passed over: the review names it and says to remove it and add it again, and a launch or
    a resume that holds one among its pinned sources is refused in words. A draft or a run
    holds at most one file under a reserved name; a second is refused the same way.
  - A file under any other name is an ordinary document, whatever it holds.
- **On Evidence.** The book's provenance, parsed from the file, travels on the file's source
  row as its own optional field, not as `origin`: the renderer sends every `origin` with a
  `kind` to the written-from-answers view (`EvidenceSources.tsx`, lines 510 to 516), which
  needs a fetch time and answers a book read does not have. Evidence draws the field for a
  used and for an unused source (example 12).
  - **Only from the pinned bytes.** The field is built from the run's stored bytes for that
    source only after they are verified against the hash the workflow pins for the source
    row: the bytes are read once, and the buffer that was hashed is the buffer that is
    parsed. If the bytes are absent, cannot be read, or hash to anything else, or the pin
    holds no hash, the row carries no book-provenance field and Evidence reports the source
    issue in words, naming the file by its name in the run. A sheet row, a column header or
    an attribution text is never shown under a hash it was not read from. The publication
    check that clears a mismatched source's download link and sets its warning
    (`react_frontend/sources.py`, `verified`) is unchanged and does not stand in for this.
- **The write is one local step.** Selection, the figure rows and the file's bytes are worked
  out from the stored rows the port returns, and the file is placed. Nothing waits on a
  network, so revision 7's rules for a fetch in flight are gone. Two remain:
  - **No replacement.** The write is refused while the draft holds any file under a reserved
    name: "Remove the Public peers file first." There is no replacement path. A refused write
    leaves the stored file as it was.
  - **Placed in its own mode.** With `replace=False`, `submissions._place` refuses only
    when the target name itself exists (`os.path.lexists(target)`, line 583 at the base), so
    two writes for different as-of dates, or a carry of another date's file landing after
    the check above, would both be placed. The generated peers write therefore gets its own
    placement mode in `_place`: inside the one `_LOCK` section it refuses when the draft
    holds any file under a reserved name, and only then renames. The write is refused with
    the same sentence, the other writer's file is as that writer left it, and no part of
    the peers file is left. Ordinary uploads and carries keep their semantics. An upload that lands after the peers file
    is placed replaces it, as an upload replaces any stored name today; it is then whatever
    it parses as, by the rule above.
- **The approval binds the file as it binds every document.** The review lists the peers file
  among the files read, and the existing approval covers the draft's documents. A peers file
  added, removed or replaced after the review does not match at Submit: "the documents or
  answers changed after approval; review the summary again". Submit never launches with desk
  peers the review did not show. This plan adds nothing to the approval digest; P3's first
  step is to read that the digest covers each document's bytes, the issuer and the as-of
  date, and to stop and report if it does not (plan P3).
- **Draft checks at the review** (in `submissions._summarise`, on the parsed file):
  - a refusal when the file was written for another as-of date than the draft's;
  - a refusal when the file's Issuer line is not the draft's issuer (compared with
    `issuer_key`). It names the file and says to remove it and add it again;
  - the refusal above for a reserved name that does not parse, or a second one.

### C3. Start page

- **Peer source control.** Choices: "Public peers from the RV book (default)" (`desk_public`),
  "I'll name the peers", "I'll give peer figures", "No peers". "Research finds public peers" is
  gone. A draft carried from an earlier run that held `cp_dr_public` opens on the new default.
- **Documents step, "Public peers" panel.** Shown when the peer source is `desk_public`.
  - With a desk: the group line, the peer list with tickers, the companies left out with reasons,
    and the issuer's tab's read time and stale mark. A stale tab is said in words: the
    figures will be withheld until the book is read again. One action: "Add the Public peers
    file". Afterwards: the file's name, its as-of date, the count of figures and gaps, and
    a way to remove it.
  - Unmatched issuer: `rv_matching`'s reason and the two ways forward.
  - No desk: "no desk: no public peers".
- **Review.** The file is named among the files read, with "written from the RV book's <tab>
  tab, rows read <time>, for as-of <date>". When the peer source is `desk_public`, Peer
  benchmark is in the run and no peers file is in the draft, the review shows the existing
  "no peer set" item with the new remedy: "Add public peers on the Documents step, or choose
  another peer source." It is an item the analyst approves, not a refusal.

API (names proposed; the contract is what each takes and returns):
- `GET /api/public-peers/status`: whether a desk is held, and the book's read time and stale mark.
- `GET /api/public-peers/preview?issuer=<name>&as_of=<date>`: the selection of C1, with the
  chosen tab's read time and stale mark. No network.
- `POST /api/submissions/<id>/public-peers` with the issuer's name and the as-of date: the write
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

- **How the launcher finds the file (C-11).** Among the run's pinned sources, by the reserved
  name and the one parser (C2, "how the file is recognised"). It stores the file's name and
  SHA-256 in the request (`HandoffPlan`, so `workflow.json`). The review's `prepare`, a fresh
  launch's and a resume's all read the same pinned sources they read today, so they find the
  same file; no new argument is passed and `prepare` takes nothing new.
- **Refused, not passed over.** A pinned source under a reserved name that does not parse, a
  second such file, or a peers file whose Issuer line or as-of date is not the run's, refuses
  the launch or the resume in words (S0 constants). It does not go on as a run with no peers
  file. A launch made by hand outside the start page meets the same check.
- **The mode decides the rest.** That validation runs whatever the peer source is. The
  instructions below and the `public-peers` check entry apply only when the peer source is
  `desk_public` and Peer benchmark is in the run. A valid file held under "I'll name the
  peers" or "I'll give peer figures" changes nothing for Peer benchmark: no instruction names
  it, no membership or figure check reads it, and the analyst's own peers are not rejected.
- **Instructions.** When the peer source is `desk_public`, Peer benchmark is in the run and the
  launcher holds a peers file, Peer benchmark is told:
  - the file's name and SHA-256;
  - the peer set is the companies in it, chosen by the desk's code;
  - it takes each figure from the file, keeping value, currency, unit and period end, and cites
    the file in Basis and Source;
  - the figures are Bloomberg's as the desk's RV book held them, EBITDA is Bloomberg's field
    definition, and each needs the limitation;
  - it owns inclusion, comparability, normalisation and every statistic, and may leave a peer out
    with its reason;
  - it names no peer that is not in the file and types no peer figure that is not in the file
    (a forward note only, not part of this approval: once the follow-on plan's fallback lands,
    a figure in the research handoff's located figures is allowed too);
  - it blocks the benchmark for want of peers only when the file holds no usable peer;
  - it does not discover peers: these instructions override the method's Web Scrape Discovery
    Protocol, which the archived method block still carries and which starts whenever no peer
    list is given.
- **No file held.** When the peer source is `desk_public`, Peer benchmark is in the run and the
  launcher holds no peers file, Peer benchmark is told: there is no peer set; do not discover
  peers (the same override of the method's discovery protocol); state the gap. Both override
  texts are S0 constants. Under "I'll name the peers" and "I'll give peer figures" nothing
  changes.
- **Check (`method_scripts_cp1c`).** The file's text reaches the check as an extra upstream entry
  under the reserved key `public-peers`, present only when the peer source is `desk_public`,
  Peer benchmark is in the run and the launcher holds a peers file.
  - One resolver. The entry is resolved once, from the run's pinned sources by the name and
    SHA-256 in the request, by one function. The acceptance check (live and replay), the
    retained method-check record that Evidence draws (`owners/cpos.py`) and the task a resume
    rebuilds to check the accepted handoffs again (`submissions.py`, `_module_task_inputs`)
    all get it from that function. It is not a module handoff: the request's `handoffs` and the
    rule that each handoff's SHA-256 is listed do not gain it.
  - Every peer entity that is not the borrower, in T4.1, in T4.2 (its Peer Entity cells, in one
    column with the value and period or in its own) and in each public-peer register the
    statistics and delivery read (T4.3, T4.4, T4.5 and T4.8), must be a peer named in the file.
    One that is not disagrees, naming it and the register. A T4.7 outlier row for a public-peer
    metric must name a peer in the file too. T4.9 (precedent M&A) is not a public-peer register
    and keeps its rules, as does a T4.7 row whose metric is T4.9's.
  - The borrower is the pinned issuer only. An entity is the borrower when its name, less a
    `(borrower)` mark, is the run's issuer, or when the cell is the word "borrower" alone. The
    existing helper (`_is_borrower`) also accepts any label that contains "borrower"; this check
    does not use that half, so "Zephyr Towers (borrower)" is checked as a peer.
  - The file's figures replace TDR.4 and TDR.6 as the outside operands of the existing
    enterprise-value cross-checks. A file row matches a stated figure on peer, measure, basis,
    currency and exact period end. The existing lookup takes the first operand whose period and
    unit fit, carries no basis and needs equal scales; that is not enough here. Values are
    compared across the scale each side declares, with `Decimal`, never a float: `1,840,000`
    in USD thousands equals `1840` in USD millions. T4.2's raw peer observations (its peer
    value and period cells) are stated figures under these rules.
  - A stated figure with one matching file row must equal it. Otherwise it disagrees, naming
    both values.
  - A stated figure that two file rows could match (the row states no basis and the file holds
    two bases for that measure and period end) is `disagreed`, the checker's existing status
    that sends a handoff back (`method_scripts.SENT_BACK`), naming both candidates and asking
    for the basis or a gap. It is never `not checked`, which raises no issue and would let the
    figure reach delivery and the statistics. The writer of C2 gives one basis per measure, so
    this arises only for a file that reached the run another way (C-11); the rule stays
    because the check reads the layout, not the writer.
  - A raw peer figure stated where the file's row is a gap, or where the file has no row for
    that peer, measure, currency and period end, disagrees, naming the gap or the missing row,
    unless an accepted fallback row of C6 supplies it (a forward note only: C6 is deferred,
    D83, so in this approval nothing supplies it and the figure disagrees). Borrower rows,
    precedents the analyst
    entered and derived metrics keep their existing rules.
  - The readers of TDR.4 (peer names) and TDR.5 (definitions) find no table in a new run and add
    nothing. An older run's tables still read.
  - A run with no peers file gets no new outcome.
- **Credit Snapshot.** Peer cells come from T4.1. A research handoff with no TDR.4 adds nothing
  and raises no gap. An older run's TDR.4 is still read (finding 6).
- **Expectations rule `cp1c-no-peer-source`.** It fires when the peer source is `none`, when it
  is `desk_public` and the launcher holds no peers file, or when it is `cp_dr_public`.

### C6. Filling figures the book does not have (last slice; D-07)

**Deferred to the follow-on plan (D83); not approved for build.** The text below and example
10 are kept as that plan's starting point, to be read with Codex's DP6-06 and DP6-07 (plan,
"Carried to the follow-on plan").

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
  search is available (C7). Where it is not, that figure stays a gap and Research is told so:
  Start Run passes no case hosts (`runs.command` passes no `--web-host`) and none is added.
- **The scope line.** The register scope still lists TDR.6 as not written (C4), so it is never
  required. The fallback instruction says in words that it overrides that line for the rows it
  names. The scope file is not edited again.
- The existing row check stays: the row cites a retained page, the quote is in the page,
  and the amount is inside the quote as written. That check already accepts ordinary report text
  (finding 3). Added: a TDR.6 row for a peer or measure that was not asked for is sent back,
  whatever its measure is called.
- **Every fallback row is tied to its page.** Today a row that cites no page is passed without a
  quote check and its amount can still be read. Added:
  - a fallback row that cites no retained page is sent back, whether or not it was asked for;
  - the row's peer, measure, amount, currency, scale and period are checked against the cited
    quote, or against the cited fact when the page is an SEC company-concept answer. One that
    differs sends the row back, naming it;
  - for an SEC company-concept fact, the fact's own filing date must be on or before the as-of
    date. A fact filed after it is refused even when its period ended earlier;
  - a row for a flow measure (`revenue`, `ebitda`, `interest`) states its period start as well
    as its period end, and both are checked against the quote, or against the SEC fact's own
    `start` and `end`. A row for a balance measure (`debt`, `cash`) states the end only. A flow
    row with no start is sent back.
- **A claim is resolved by a fact of its basis.** Today the reader carries a period end and no
  start, so a quarter's fact and a full year's with the same concept, currency and end date
  cannot be told apart. The reader carries the start and end with each operand, and a
  fiscal-year claim is resolved only by an operand that spans a fiscal year. The span that
  counts as one, and the column's name, are S0 constants; 52- and 53-week years count. Amounts
  stay exact until they are compared.
- Peer benchmark reads those rows through the existing `_tdr6_operands` reader, and only the rows
  that check accepted. The same accepted rows are used in live validation, in replay and by
  Peer benchmark's check.
- When search is not available, the review says: "Web search is not available in this run.
  Missing figures for non-US peers stay gaps."

### C7. Search through Copilot's built-in tool (D-SEARCH)

**Deferred to the follow-on plan (D83); not approved for build.** The text below and example
11 are kept as that plan's starting point, to be read with Codex's DP6-02 to DP6-05 (plan,
"Carried to the follow-on plan"). S2 still runs under this approval and records its facts.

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
- **Inside the exchange.** Today the parser reads every `tool.execution_start` as a call the
  host must answer (`model/copilot.py`, `parse_events`), the adapter needs a waiting handler for
  each parsed call, and a call that held more than one model request is settled as ended. So a
  built-in search's start must be read as seen by the host and not answered by it, a custom
  `fetch_page` in the same turn must still be answered, and every model request in the exchange
  must be covered by the run's hold before it is sent. S2 records the ordered events that show
  whether this can be kept (plan S2). If it cannot, the build of C7 stops and D-10 goes to the
  owner.
- **A bound on searches.** One recorded turn does not bound a later exchange: the hold is placed
  before the exchange, and the adapter sees further usage only after the runtime has sent it.
  The adapter therefore registers the SDK's `on_pre_tool_use` hook and denies a built-in search
  after the N-th in one exchange. The hold placed before the exchange is sized for N searches
  and the model requests they can cause, a denied search's continuation included. N is a
  constant of the search ruling, set after S2. S2 establishes that the deny takes effect before
  the search is sent and what the continuation costs. If the bound cannot be enforced before
  the exchange is dispatched, the build of C7 stops and D-10 goes to the owner.
- **What the host must still see (finding 9).** From the session's events, for each built-in
  search: the query and the result addresses. With them:
  - the result addresses are recorded as discovered, so `fetch_page` may fetch them, as today;
  - the query is counted by the depth and bear-case gate, as today;
  - the query is screened after the fact with `check_outgoing_query`, on the event as it
    arrives and before anything is stored. A match is recorded as an
    event with the query's hash and no text, and named in the run's gaps. It cannot be blocked.
  - a flagged query's text is stored nowhere. The depth state keeps its hash and whether it
    counted for the bear case, which is all the duplicate check and the gate need. The
    adapter's stored raw reply and the normalized response hold the hash in its place. The same
    holds after a resume.
  - the SDK's runtime has state of its own. Each exchange runs with its own `.copilot-home`
    folder, which teardown does not remove today (`copilot_adapter.py`, `_open` and `_drop`).
    S2 sends a neutral canary query and looks for it after teardown, in that folder and in any
    other place the runtime writes. If it is kept in that folder, the adapter removes the
    folder at teardown. If the runtime keeps it anywhere the adapter cannot clear, built-in
    search on private cases goes to the owner before it is enabled.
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
- **Bound into the approval.** What the review said about search is one of three states:
  available, unavailable, or known only when the session opens. The approval digest covers
  that state and the queued record carries it. If the state has changed by Submit, Submit is
  refused as changed and the summary is reviewed again. A run queued as unavailable opens the
  research session with `["custom:*"]` only, whatever the policy is at launch. A run queued in
  the third state may use search, and records what it found at open as above. A resume's
  approval binds its own review's state the same way.

## How each capability keeps the invariants

| Invariant | Selection and file (C1, C2) | Launcher (C4, C5) | Fallback (C6) | Search (C7) |
| :--- | :--- | :--- | :--- | :--- |
| Delivery adds no analysis | A source file; delivery draws it on Evidence only | Peer benchmark writes; the check checks; delivery copies | Research writes located figures | No delivery change |
| Missing versus zero | Gaps in words; a zero the book holds is `0`; a blank or an error token is never a number | A gap row is never read as a figure | A figure not found stays a gap | n/a |
| Exact amounts, currency, dates | The cell's stored text; the row's own currency and dates | Equality with the file after stated scale | Amount inside the quote | n/a |
| No outside request for peers | The stored book only; written before Submit by an analyst action | The launcher reads a pinned file | Existing lookup tools and budgets | Built-in search only for Research |
| Inputs pinned for resume | The file is a pinned source, by SHA-256; the book is not read again | Peers file name and hash in the request | Retained pages pinned as today | n/a |
| Provenance on Evidence | The file's own lines: source, tab, read time, and each figure's row and column | The Basis cites the file | Retained page and quote | Only fetched pages are cited |
| Excel is an input format | The book is read as saved; no workbook or formula is written | n/a | n/a | n/a |

The Fallback and Search columns describe deferred work (D83).

## Acceptance examples

Expected values are written by hand. The coordinator lands the fixtures first (plan F0), read-only
to tasks. No test reaches the network and none needs Bloomberg, Excel or LibreOffice. The book
rows used in examples 1 to 6 and 12 are synthetic, labelled synthetic: they carry the cell
values and error tokens a saved workbook would. No real Bloomberg value is kept in the
repository.

**The synthetic RV book** (one tab, `Telecoms`, its header on sheet row 1 and its rows from
sheet row 2 in this order; other columns blank unless example 4 fills them; Alder's Core
Business Description is the three-part text `Towers | fibre \ masts`, a line break, `UK sites`):

| Sheet row | Borrower Name | Sub-Sector | Sub-Group | Public/Private | Bloomberg |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 2, 3 | Meridian Towers Holdings (two rows) | Infrastructure | Towers | Private | |
| 4 | Alder Tower Corp | Infrastructure | Towers | Public | `ALDR US` |
| 5 | Birch Masts plc | Infrastructure | Towers | Public | `BRCH LN` |
| 6 | Cedar Cell Sites SA | Infrastructure | Towers | Public | `CDR FP` |
| 7 | Dune Towers GmbH | Infrastructure | Towers | Private | |
| 8, 9 | Elm Wireless Infrastructure (two rows) | Infrastructure | Towers | Public | `ELMW US` |
| 10 | Juniper Fibre Co | Infrastructure | Fibre | Private | |
| 11 | Fjord Fibre AS | Infrastructure | Fibre | Public | `FJRD NO` |
| 12 | Gorse Fibre Networks | Infrastructure | Fibre | Public | `GRSE XX` |
| 13 | Heath Datacentres Inc | Infrastructure | Fibre | Public | |
| 14 | Kestrel Mobile | Operators | Mobile | Private | |
| 15 to 26 | Operator 01 to Operator 12 (twelve rows) | Operators | Mobile | Public | `OP01 US` to `OP12 US` |

1. **Selection in a Sub-Group (C1).** Issuer "Meridian Towers Holdings".
   - Peers, in order: Alder Tower Corp (`ALDR US`), Birch Masts plc (`BRCH LN`), Cedar Cell
     Sites SA (`CDR FP`), Elm Wireless Infrastructure (`ELMW US`).
   - Group line: Sub-Group "Towers". One private company is counted and not named. Nothing is
     left out. Elm appears once.
   - Issuer "meridian towers holdings " (other case, trailing space) gives the same list.
   - Issuer "Meridian Towers" (no such name, no alias) gives no list and the reason
     `no RV book row`.
   - The same book with a second tab, `Media`, holding one more row for Meridian Towers Holdings
     (Sub-Group "Towers"): no list, and the reason names both tabs.
   - With Elm's second row holding `ELMW US Equity`: the same list; Elm is not left out for
     two tickers.
2. **Fallback to the Sub-Sector (C1).** Issuer "Juniper Fibre Co".
   - The Sub-Group "Fibre" has two usable public peers, fewer than three.
   - Peers, in order: Fjord Fibre AS (`FJRD NO`), Gorse Fibre Networks (`GRSE XX`), Alder Tower
     Corp, Birch Masts plc, Cedar Cell Sites SA, Elm Wireless Infrastructure. Gorse's ticker is
     used as written; no table of exchange codes is consulted.
   - Left out: Heath Datacentres Inc (no Bloomberg ticker).
   - Group line: Sub-Sector "Infrastructure", because the Sub-Group "Fibre" has 2 public peers
     with a ticker. Two private companies are counted and not named.
   - With the book read at 2026-12-01 06:00 UTC and the `Telecoms` tab kept from the read of
     2026-11-28 06:00 UTC: the preview and the group line give 2026-11-28 06:00 UTC and the
     stale mark, not the book's time. The peers are the same.
   - With the `Telecoms` tab read at 2026-12-01 06:00 UTC (`kept` false) and the book's file
     mark stale (the book has expired, or the last whole-book read failed): the preview and
     the group line give 2026-12-01 06:00 UTC and the stale mark. The peers are the same.
3. **The cap (C1).** Issuer "Kestrel Mobile". Peers: Operator 01 to Operator 10. Left out:
   Operator 11 and Operator 12, over the cap of 10. No private company is counted.
4. **Figures and gaps (C2).** Issuer "Meridian Towers Holdings", as-of 2026-12-01, the
   `Telecoms` tab read at 2026-12-01 06:00 UTC and not stale. The synthetic rows carry these
   cells ("blank" is an empty cell; a text in backticks beginning `#` is the cell's saved error
   text). Elm's two rows hold the same cells except where the table gives both.

   | Column | Alder (row 4) | Birch (row 5) | Cedar (row 6) | Elm (rows 8, 9) |
   | :--- | :--- | :--- | :--- | :--- |
   | Peer Currency | `USD` | `GBP` | `#N/A Invalid Security` | `USD` |
   | Peer Period End | 2025-12-31 | 2026-03-31 | `#N/A Invalid Security` | 2025-12-31 |
   | Peer Market Date | 2026-11-28 | 2026-12-02 | `#N/A Invalid Security` | blank |
   | Peer Revenue | `1840` | `655` | `#N/A Invalid Security` | `912.4` |
   | Peer EBITDA | `1104` | `371` | `#N/A Invalid Security` | `#N/A N/A` |
   | Peer Total Debt | `6210` | `2480` | `#N/A Invalid Security` | `3105` |
   | Peer Interest Expense | `298` | `#N/A Field Not Applicable` | `#N/A Invalid Security` | blank |
   | Peer Operating Cash Flow | `812` | `301` | `#N/A Invalid Security` | `355.2` |
   | Peer Change in Working Capital | `-21` | `0` | `#N/A Invalid Security` | `-4.1` |
   | Peer Cash | `143` | `88` | `#N/A Invalid Security` | row 8 `60.3`; row 9 blank |
   | Peer Market Cap | `9870` | `5120` | `#N/A Invalid Security` | `2210` |
   | Peer Enterprise Value | `16064` | `#N/A Requesting Data...` | `#N/A Invalid Security` | `#N/A N/A` |

   Expected, with every written row's Unit `millions` and Source "Bloomberg (desk RV book)":

   | Measure | Alder (USD) | Birch (GBP) | Cedar | Elm (USD) |
   | :--- | :--- | :--- | :--- | :--- |
   | Revenue | 2025-12-31 `1840` | 2026-03-31 `655` | gap: token | 2025-12-31 `912.4` |
   | EBITDA | 2025-12-31 `1104` | 2026-03-31 `371` | gap: token | gap: token `#N/A N/A` |
   | Total debt | 2025-12-31 `6210` | 2026-03-31 `2480` | gap: token | 2025-12-31 `3105` |
   | Interest expense | 2025-12-31 `298` | gap: token `#N/A Field Not Applicable` | gap: token | gap: blank |
   | Operating cash flow | 2025-12-31 `812` | 2026-03-31 `301` | gap: token | 2025-12-31 `355.2` |
   | Change in working capital | 2025-12-31 `-21` | 2026-03-31 `0` | gap: token | 2025-12-31 `-4.1` |
   | Cash and cash equivalents | 2025-12-31 `143` | 2026-03-31 `88` | gap: token | 2025-12-31 `60.3`, citing row 8 |
   | Market capitalisation | 2026-11-28 `9870` | gap: dated 2026-12-02, after 2026-12-01 | gap: token | gap: no Peer Market Date |
   | Enterprise value | 2026-11-28 `16064` | gap: token `#N/A Requesting Data...` | gap: token | gap: token `#N/A N/A` |

   - The stored file equals the F0 hand-written file byte for byte. It holds 36 figure rows:
     20 figures and 16 gaps (Alder 9 and 0, Birch 6 and 3, Cedar 0 and 9, Elm 5 and 4).
   - Each of Cedar's nine rows reads `Gap: Bloomberg returned #N/A Invalid Security`. Cedar
     stays in the peer list.
   - Birch's change in working capital is `0`, not a gap. Alder's is `-21`, sign kept.
   - No cell is empty where a value or a gap is due, and no gap reads `0`.
   - Each written row cites its tab, sheet row and column header: Alder's revenue cites
     `Telecoms, row 4` and `Peer Revenue`. A gap for Elm cites `Telecoms, rows 8 and 9`.
   - Rows disagree: with Elm's row 9 holding Peer Revenue `913`, Elm's revenue reads
     `Gap: the RV book's rows for this peer disagree on Peer Revenue`.
   - Currency: with Birch's Peer Currency cell holding `GBp`, each of Birch's nine rows reads
     `Gap: the RV book gives no currency for this peer`, except the rows whose own cell is a
     token or blank, which keep that gap.
   - A stale tab (C-13): with the `Telecoms` tab kept from the read of 2026-11-28 06:00 UTC,
     the file is written, its Peers table is unchanged, and all 36 figure rows read
     `Gap: withheld. The RV book's Telecoms tab is stale (rows read 2026-11-28 06:00 UTC)`.
   - No column: on a book read before the columns were added (no `Peer` header on the tab),
     the file is written and each row reads the "has no <header> column" gap for its measure.
   - No outside request: the write runs with the network refused and gives the same bytes.
   - Encoding: Alder's Description cell in the file reads `Towers \| fibre \\ masts\nUK sites`
     on one row, and parsing the file gives the book's text back, line break included.
   - A percentage style: with Alder's Peer Revenue cell storing `0.25` under a percentage
     style, Alder's revenue is written `0.25`, never `25`.
   - If S0 freezes a measure as a standing gap, or a unit word other than `millions`, the
     ruling restates the rows above that it changes before F0 lands.

   4a. **The reader (C2, `rv_book`).** A synthetic workbook, built as the reader's existing
   tests build theirs, with example 4's cells as cached formula values on the `Telecoms` tab.
   - The rows read hold the twelve cells of each peer as above: `1840` a `Decimal`, the blank
     not supplied, `#N/A Invalid Security` a token with no value, 2025-12-31 a date.
   - The same workbook without the twelve columns reads exactly as before: the same rows, the
     same result, no note.
   - A percent-styled money cell: with Alder's Peer Revenue a cached formula value stored
     `0.25` under a percentage style, the row holds the `Decimal` `0.25`. A percent-styled
     cell in one of the reader's existing percentage columns on the same workbook reads as it
     does today.
   - With `Peer Revenue` on two columns of the tab: the tab reads, Peer Revenue is on no row,
     the note names it, and the other eleven are read.
   - A second tab with no issuer table, and a tab whose required header is missing, give
     today's results.
5. **A past as-of date (C2, D-06).** The example 4 rows.
   - As-of 2026-02-15: Alder's seven fundamentals are written at 2025-12-31; Alder's two market
     rows read `Gap: the RV book's figure is dated 2026-11-28, after 2026-02-15`; each of
     Birch's rows that held a value reads `Gap: the RV book's figure is dated 2026-03-31, after
     2026-02-15` (its market capitalisation: dated 2026-12-02).
   - As-of 2025-06-30: no figure is written. Alder's and Elm's fundamentals read the "dated
     2025-12-31, after 2025-06-30" gap. The file is still written, with the four peers.
6. **Draft checks (C2, C3).** With the example 4 file in the draft:
   - changing the as-of date to 2026-11-20 refuses the review, naming the file;
   - changing the issuer to "Juniper Fibre Co" refuses the review, naming the file and both names;
   - removing the file with the peer source still `desk_public` gives the "no peer set" item with
     the new remedy, and no refusal.

   6b. **The write against the draft's other files (C2).**
   - Review, then the write, then Submit: a draft with no peers file is reviewed (the item is
     "no peer set"). The peers file is then written. Submit with that approval is refused with
     "the documents or answers changed after approval; review the summary again", and no run
     is queued. A new review names the file as written from the RV book, and Submit with its
     approval is accepted.
   - A second write for the same as-of date, on a draft that holds the example 4 file, is
     refused with "Remove the Public peers file first." The file's bytes are unchanged.
   - A name already taken: on a draft where an ordinary upload has stored
     `Public peers 2026-12-01.md` with other bytes, the write is refused with the same
     sentence and the uploaded bytes are unchanged.
   - A name taken between the check and the placement: with an upload of that name landing
     after the write's check and before its placement, the write is refused with the same
     sentence, the uploaded bytes are unchanged, and no part of the peers file is left in the
     draft.
   - Two writes for different as-of dates (2026-12-01 and 2026-11-20), interleaved so that
     both pass the check before either is placed: exactly one is placed and the other is
     refused with the same sentence; the draft holds one reserved file, with the bytes of
     the write that was placed.
   - A carry of `Public peers 2026-11-20.md` landing after the write's check and before its
     placement: the write is refused with the same sentence, the carried bytes are unchanged,
     and no part of the peers file is left in the draft.
7. **Research and Peer benchmark instructions (C4, C5).** Prepared offline with the example 4
   file among the pinned sources, peer source `desk_public`, a pathway holding CP-DR and CP-1C.
   - CP-DR's instructions before the method block hold none of "Peer pack:", "Private issuer
     peer discovery" and "TDR.7" (D-08). The archived method's own PEER PACK section
     is still sent, unedited. The register scope names TDR.4, TDR.5 and TDR.6 as not written, and
     the handoff check does not require them. Its plan is accepted with no `peer_targets`.
   - CP-1C's instructions name `Public peers 2026-12-01.md` and its SHA-256. The complete text
     sent to CP-1C is frozen: it holds the method block's Web Scrape Discovery Protocol line,
     unedited, and the override for a held file.
   - With no peers file among the pinned sources: CP-1C's instructions name no peers file and
     the expectations show the "no peer set" item. The complete text is frozen here too: the
     same method line and the override for no file ("no peer set", no discovery, state the gap).
   - The example 4 file's bytes under the name `peers.md`: an ordinary document. The same as
     the bullet above.
   - Peer source `cp_dr_public`: no peer block for either module, and the "no peer set" item.

   7b. **Resume (C5).** A resume of the example 4 run prepares with the same CP-1C instruction
   hash and the same peers file name and SHA-256 as the run's first `prepare`, and the plan-parity
   check passes.

   7c. **A reserved name that is not the run's peers file (C2, C5).** Each case is tried at the
   review and at a launch prepared offline, and each is refused in words, with no model call
   and no run started as "no peers file":
   - the example 4 file with one cell cut from one Figures row;
   - the example 4 file beside a second file named `Public peers 2026-11-20.md`;
   - the example 4 file in a run whose issuer is "Juniper Fibre Co";
   - the example 4 file in a run whose as-of date is 2026-11-20.
8. **Peer benchmark check (C5).** A canned CP-1C handoff whose T4.1 lists the four peers and
   whose tables state Alder's revenue as `1,840.0` in USD millions for FY 2025-12-31.
   - The check agrees: `1,840.0` and the file's `1840` are equal.
   - With a fifth T4.1 entity "Zephyr Towers", it disagrees, naming "Zephyr Towers".
   - With Alder's revenue stated as `1,850.0`, it disagrees, naming `1,850.0` and `1840`.
   - With no peers file in the run, it gives no new outcome.
   - Another peer source: with the example 4 file held, the peer source "I'll give peer
     figures" (`user_comps`) and the analyst's own peer "Zephyr Towers" in the handoff, nothing
     is rejected and no instruction names the file, through the acceptance check as a live run
     calls it, a replay and a resume's check.
   - Scale: Alder's revenue stated as `1,840,000` in USD thousands agrees with the file's
     `1840` in millions.
   - Currency: Alder's revenue stated as `1,840.0` in EUR millions disagrees, naming EUR and the
     file's USD.
   - Basis, on a hand-made variant of the file that also holds, for Alder, EBITDA on the
     trailing twelve months to 2025-12-31 of `1120` (synthetic) beside the fiscal-year `1104`:
     a row stating `1,120.0` and "TTM" agrees; a row stating `1,120.0` and "FY" disagrees,
     naming `1104`; a row stating `1,120.0` and no basis is `disagreed`, naming both.
   - Membership: with "Zephyr Towers" in T4.3 only, marked comparable, and T4.1 unchanged, it
     disagrees, naming "Zephyr Towers" and T4.3.
   - A figure for a gap: with Elm's EBITDA stated as `500.0` in USD millions for FY 2025-12-31,
     where the file's row is a gap, it disagrees, naming the gap.
   - T4.2: with T4.2 alone stating Alder's revenue as `1,850.0` in USD millions for FY
     2025-12-31, it disagrees, naming `1,850.0`, `1840` and T4.2.
   - T4.7: with "Zephyr Towers" as a T4.7 outlier for a T4.3 metric, it disagrees, naming
     "Zephyr Towers" and T4.7.
   - A peer marked as the borrower: with a T4.3 row "Zephyr Towers (borrower)", it disagrees,
     naming "Zephyr Towers" and T4.3. The row "Meridian Towers Holdings (borrower)" is not
     checked as a peer.
   - The decision: every case above that disagrees is asserted twice, as the recorded
     outcome's status (`disagreed`) and as the handoff decision (`method_scripts.issues`
     returns its issue, so the handoff is sent back). The cases that agree return no issue.
   - One wrong figure, three ways: the `1,850.0` case is run through the acceptance check as a
     live run calls it, through a replay, and through a resume's check of the accepted
     handoff. It is rejected in each (the resume does not keep the handoff as accepted), and
     the retained method-check record holds the disagreement.
9. **Credit Snapshot (C5).** A new run's research handoff with no TDR.4 and a CP-1C T4.1 naming
   the four peers: the peer cells are those four names and no cell reads "could not be read". The
   existing fixture `CP-DR.md` (an older run) still gives its TDR.4 names.
10. **Fallback (C6; deferred to the follow-on plan, D83; in no key of this approval).** F0
    records one real SEC company-concept answer for a public US registrant
    of the coordinator's choice and copies one interest-expense value from it by hand. A canned
    peers file names that registrant with an interest-expense gap.
    - Research's instructions name that peer and "Interest expense" and no other.
    - A canned TDR.6 row citing the retained answer, with a verbatim quote holding the value, is
      accepted, and the Peer benchmark reader returns the value.
    - The same row with one digit of the amount changed is sent back.
    - A row for a peer not in the file is sent back.
    - The accepted row with its citation removed is sent back, and the Peer benchmark reader
      returns nothing for it.
    - The accepted row under another peer's id (wrong issuer) is sent back.
    - The accepted row with its unit changed (thousands for the fact's unit) is sent back.
    - A row citing a fact in the same answer whose period ended before the as-of date and whose
      filing date is after it is sent back. F0c picks that fact from the recorded answer by hand
      and sets the as-of date between the two dates; if the recorded answer holds no such fact,
      F0c reports BLOCKED and the coordinator records another answer. No fact is made up.
    - Two facts in the recorded answer with the same concept, currency and end date and
      different start dates (a full year and a shorter period): a fiscal-year claim is
      resolved by the full-year fact's value; a row that gives the shorter period's value for
      the full year is sent back; and the accepted row with its period start removed is sent
      back. F0c picks the two facts by hand; if the recorded answer holds no such pair, F0c
      reports BLOCKED and the coordinator records another answer.
    - Search not available, through the real launch argument builder (`inbox/runs.py`,
      `command`): the argv holds no `--web-host`; the review reads "Web search is not available
      in this run. Missing figures for non-US peers stay gaps."; and Research's instructions say
      a non-US peer's missing figure is left a gap.
    - If D-07 is ruled the other way (run-start SEC fill), this example is replaced by: the file's
      row for that measure holds the SEC value with Source "SEC EDGAR".
11. **Search (C7; deferred to the follow-on plan, D83; in no key of this approval).** With the
    fake SDK client:
    - the research module's session is opened with its custom tools and the one built-in search
      name S2 pins, and nothing else; CP-1's session is opened with `["custom:*"]`;
    - a permission request of any other kind is refused for every module;
    - with `CREDIT_OS_SEARCH_API_KEY` set, no request goes to a Brave or Tavily host, and the
      review's search line names GitHub Copilot's built-in search;
    - an event carrying a built-in search with one result address makes that address fetchable by
      `fetch_page` and counts the query for the depth gate; an address that no search returned and
      that is not allowlisted is still refused;
    - a private case's instructions hold the sentence about file names and figures, and a query
      that matches a file name is recorded as an event with a hash and no text; its text is in
      none of the stored raw reply, the normalized response, the depth state and the events,
      before and after a resume, and the duplicate check and the bear-case gate still count it;
    - with the ordered events S2 recorded for one turn (a built-in search, then a custom
      `fetch_page`, with `assistant.usage` and the completion boundaries), the adapter answers
      the `fetch_page` call, treats the search's start as seen and not answered, and every model
      request in the exchange is covered by a hold before it is sent;
    - the review's search text, for a public and for a private case, is the boundary sentence of
      C7 and does not hold "blocked before any request" about a search;
    - every search tool an instruction names is the built-in one, by the name S2 pins; the
      retired project tool is named nowhere;
    - a session that reports the tool absent gives the "search unavailable" line of C7;
    - the search state: a run whose review said search is unavailable, launched when the
      session would offer the tool, opens the research session with `["custom:*"]` only; and
      a Submit made after the state changed is refused as changed, with no run queued;
    - the bound: N built-in searches in one exchange are allowed and counted; the next is
      denied by the hook before it is sent; and the hold placed before the exchange covers the
      N searches, the denied one's continuation and every model request (S2's recorded
      events);
    - only if S2 found the canary kept in the exchange's `.copilot-home`: after an exchange is
      torn down, that folder does not exist.
12. **Evidence.** After a run holding the example 4 file, Evidence shows under it, read from
    the file by the one parser: the source "Bloomberg (desk RV book)", the `Telecoms` tab, the
    rows' read time (2026-12-01 06:00 UTC) and that the tab was not stale, the as-of date, the
    attribution text, and for each figure its sheet row and column header. No other page draws
    any of this. The published page's component test asserts these lines for the file as a
    used source and as an unused one, beside an existing fetched-source row that still draws
    as it does today.
    - The replacement (backend key). The run pins the example 4 file's hash. Its stored
      bytes are then swapped for a second complete, valid peers file for the same issuer and
      as-of date whose sheet rows and column headers all differ from the example 4 file's.
      Evidence built again gives the source row with the original name and hash, no
      book-provenance field, none of the replacement's sheet rows, headers or texts anywhere
      in the payload, and one source issue saying the stored bytes do not match the recorded
      hash. With the stored bytes removed instead: the same row, no field, and one issue
      saying the file could not be read. Neither issue holds a server path.

Proof scope: no paid run. Examples use synthetic data and are labelled with that scope. No
Bloomberg value, live SEC answer or live search is part of acceptance. Three owner-watched
steps are recorded in `VERIFICATION.md` with their scope: the spikes S1 (on a copy of the
maintained workbook, on the work PC) and S2, and one first write from the maintained workbook
on the work PC at PR-1's finish, before PR-1 merges.

## Analyst-visible journeys for browser proof

Each runs in a real browser on the candidate revision, at 1440, 1280 and 1024 px, with an
Impeccable critique, against the examples above.

1. **Start page, peer source and panel.** The new default and its label; the panel for Meridian
   (example 1), for an unmatched name, with a stale tab, and with no desk; the action on the
   synthetic book giving example 4's counts (20 figures, 16 gaps); removing the file.
2. **Review.** The file named among the files read; the as-of and issuer refusals of example 6;
   the "no peer set" item; the search line of C7; the non-US fallback line of C6 (those two
   lines are deferred, D83).
3. **Peer benchmark lead.** A canned run whose CP-1C handoff was written from the example 4 file:
   the peer range charts and the peer register draw the four peers, the source control on a
   figure opens the trace drawer naming the peers file, and neither the source label nor a
   tab, row or column reference appears outside the drawer and Evidence.
4. **Evidence.** Example 12.
5. **Credit Snapshot preview.** Example 9's peer cells on the Deliverables page.

## Rulings

**Plan step S0, second sitting (frozen before any build slice):**
`docs/rulings/2026-12-03-desk-public-peers.md`. Its first sitting was written for Yahoo and is
committed on the run branch, not pushed. The second sitting rewrites it. It then holds:
- D-01, D-02, D88, D95, D96 and D97 in the owner's words, with D88's reason as the coordinator recorded it;
  D-03, D-04, D-06 (restated), D-07 and D-08; D-05 and D-09 marked superseded by D88;
- C-01 to C-05, C-08 and C-10 to C-13; C-06, C-07 and C-09 marked withdrawn;
- the twelve headers, and for each the field and the formula as S1 proved them, with the unit
  word and any measure frozen as a standing gap;
- the labels, the Basis words, the attribution and limitation texts, the gap sentences and
  the refusal sentences as constants, copied by the builders without rewording; the cell
  encoding;
- that nothing leaves the machine for the peer figures, and no new dependency.
No clause about Yahoo remains in it: no terms summary, host, header or symbol table.

`docs/TODO.md` gains one work-PC item at the same sitting (plan S0).

**New, plan PR-0b (written after S2; deferred to the follow-on plan, D83):**
`docs/rulings/2026-12-03-copilot-builtin-search.md`.
The search rules are their own ruling, so PR-0b can merge from `main` whether or not PR-0 has
landed. It stands alone and links to nothing PR-0 adds. It holds:
- D-SEARCH and C-SEARCH-PRIVATE in the owner's words;
- C7's constants: the boundary sentence, the "search unavailable" line, the built-in tool's
  name and the bound N;
- C7's accepted trade-offs and what S2 proved.

The dated note on `2026-11-29-cpdr-host-web-search-and-pdf.md` lands with it. The peer ruling
names the search ruling in words and does not link to it.

**Amended by a dated note in each.** The first eight notes were written at S0's first sitting
and are rewritten at the second where the table says so (the last row at PR-0b, deferred, D83):

| Ruling | What changes |
| :--- | :--- |
| `2026-11-13-cpdr-web-lookup.md` | "cp-dr needs to look online for peer data" no longer describes peer discovery. Rewritten: the note's Yahoo clause goes; the peers file is cited as the new ruling says. |
| `2026-11-13-appendix-and-routing-scope.md` | The scope file now cuts TDR.4 to TDR.6 for CP-DR under the new ruling. TDR.2 stays for its own gap rows, no longer for the peer pack's. |
| `2026-11-25-layer-1-in-all-assessment-pathways.md` (lines 82 to 87, 138 to 139) | Peers come from the desk's file by default, not from CP-DR's peer pack. |
| `2026-11-15-pathway-tiers-and-caps.md` (line 138) | The same. |
| `2026-11-15-method-script-checks.md` (lines 266 to 270) | "CP-DR's peer pack carries no multiple" becomes history; the outside operands are the peers file's. |
| `2026-11-26-coverage-analytics.md` ("A second source: the RV book") | Rewritten: a third use of the desk's RV book, choosing public peers and reading their Bloomberg figure columns at run start. Coverage itself is unchanged. |
| `2026-11-30-redo-review.md` (D-5, D-6, D-8; D-14) | Rewritten: the stored book is also read at run start, for peer selection and for the twelve optional figure columns, as saved. D-14 is unchanged and says so. |
| `2026-12-02-free-market-sources.md` (O-1, O-2, O-5, R-1) | Rewritten: the note written at the first sitting (a `Public peers` provider and its host) is withdrawn. The peers file has no origin record and that ruling is not amended. |
| `2026-11-29-cpdr-host-web-search-and-pdf.md` | Item 1: host search through Brave or Tavily is replaced by Copilot's built-in search (D-SEARCH), with the trade-offs of C7. Item 2: result addresses are recorded from session events. Item 3: the blocker still screens `fetch_page` and the SEC tools; for built-in search it becomes detection after the fact and an instruction (C-SEARCH-PRIVATE). Item 4: the gate counts built-in queries from events. |

`AGENTS.md` needs no change: nothing in it names the peer pack or the search provider, the
book is read as an input, and no workbook is generated.

## Known limitations

- The figures are only in the book once the desk has added the twelve columns to the
  maintained workbook, refreshed it in Excel and saved it, and the application has read it
  again. Until then every figure is a gap that says the column is missing.
- The application does not know when Excel last refreshed the Bloomberg formulas (finding
  10). It relies on each figure's own date in the book. A saved workbook whose formulas were
  not refreshed gives older figures under their true dates, not a warning.
- A BDP formula gives the latest figure only. A run with a past as-of date mostly gets gaps
  (D-06). There is no history in this build.
- A figure's date is its period end or its market date. The book does not say when it was
  published, and Bloomberg may have restated it since.
- The fundamentals are the latest fiscal year's (C-12), which can be up to a year old or
  more. There is no trailing-twelve-months figure in this build.
- EBITDA is Bloomberg's field definition, not the issuer's adjusted EBITDA. There is no FFO
  line.
- Figures are in each peer's own currency as Bloomberg reports its fundamentals, at the scale
  S0 freezes. Nothing is converted.
- Bloomberg data is for internal desk use under the desk's Bloomberg licence. The file says
  so and is not for redistribution outside the run. The build adds that line and no control:
  the file is a run source, so a module's model provider receives it as it receives every
  source, and Peer benchmark's handoff carries its figures into the issuer library. The owner
  has confirmed both are within the licence (D96).
- Workbook text is encoded in the file's cells (C2), so a description reads there with `\|`,
  `\\` and `\n` where the book has a pipe, a backslash and a line break.
- A file written by hand in the layout, under the reserved name, is read as the peers file
  (C-11).
- Private peers are excluded. An issuer whose group has no public company gets no desk peers.
- The peer list is only as good as the RV book's grouping, its Public/Private column and its
  Bloomberg column. A stale tab is used for the list as it stands, with its own read time and
  stale mark shown, and its figures are withheld (C-13). An issuer whose rows are on more than
  one tab gets no desk peers.
- A ticker Bloomberg does not know gives a peer with nine gaps, not a peer left out.
- The issuer is found by exact name, Company or admin alias. A new issuer the book spells
  differently needs an alias first.
- The action exists only in the live application.
- With built-in search, queries cannot be blocked before they leave, results are undated, and
  availability depends on a policy the application does not control. (This applies once the
  follow-on plan lands; D83.)
- Until the follow-on plan lands (D83), a figure the book does not hold stays a gap for every
  peer, US or not, and Research's search is the one it has today.
- No paid run proves that Peer benchmark uses the file well. That needs a new run, a separate
  explicit action by an analyst.
- A run started before this build cannot be resumed after it (finding 7).

## Not verified

- Revision 8: every Bloomberg field mnemonic, every formula, the `FUND_PER=Y` override, the
  currency override on the two market fields, the field that dates a market capitalisation,
  the scale and currency each field answers in, and the error texts Bloomberg writes. All are
  written from general knowledge. No Bloomberg documentation was read and none is available
  to this session. S1 proves them on the work PC or they stay unproven.
- Revision 8: that `method_scripts.scale_of` reads the words `millions` and `thousands`
  (revision 7 said only that it reads `units`), and which source type Peer benchmark's
  registers allow for a Bloomberg figure. Neither file was read for this revision; S0 reads
  both before it freezes the unit word and the source type.
- Revision 8: that the approval digest covers each document's bytes, the issuer and the as-of
  date, so that a peers file added or changed after the review, or a change of issuer or date,
  fails at Submit. `submissions.py` was not read for this revision. P3 reads it first (plan).
- Revision 8: that a pinned source whose bytes changed is already refused at launch and at
  resume, and that a carry copies a draft's documents so a carried peers file meets the
  review's as-of check. Not read.
- Revision 8: that adding optional cells to the stored rows changes nothing for Coverage,
  Market settings, the OpenFIGI check or any test that pins a row's keys. `rv_book.py` and
  `react_frontend/market.py` were read at the base, not run; their other readers were not read.
- Revision 8: how the reader's existing tests build a workbook with cached formula values,
  and whether a date a BDP formula returns is saved as a date-formatted number or as text.
- Revision 8: the code lines cited in findings 1, 2, 8 and 10 were read at the run branch's
  head, which holds only document commits on the base; nothing was run.
- Revision 8: whether the desk's Bloomberg licence allows the figures to be sent to a model
  provider inside a run, or to appear in a deliverable that leaves the desk. Revision 9: the
  owner decided it (D96) for the model provider and the issuer library; the licence itself was
  not read here, and a deliverable leaving the desk is not what D96's recorded text covers.
- Revision 9: D95, D96 and D97 reached the drafting agent as the coordinator's messages
  quoting the owner, not from the owner directly.
- Revision 9: read at the run branch's head, not run: `run_start/submissions.py` lines 560 to
  640 (`_place`, `add_file`), `rv_book.py` lines 240 to 320 (`_number`, `_value`, `_shown`),
  `EvidenceSources.tsx` lines 335 to 365 and 495 to 530. `workbook.percent_text` itself, how a
  carry reaches `_place`, and the published source-row type's other readers were not read.
- Revision 9: how the stored book and the reader hold a carriage return or another control
  character in a cell, and so whether the three-rule encoding is enough for every cell. S0
  reads it before it freezes the encoding.
- Revision 9, amended at revision 10: how close "an independently identified value" must be
  to the override's answer is ruled, 0.5% relative (coordinator, 2026-12-03; it reached the
  drafting agent through the brief and the dispositions file, and no ruling file was read).
  Whether the copy holds a deciding row for each market field is known only when S1 runs.
- Revision 10: the accuracy of the independent value (the time of the FX rate, the scale
  read) is the owner's on the work PC and nothing here checks it.
- Revision 10: read at the run branch's head, not run: `credit_os/evidence.py` lines 338 to
  440, `react_frontend/sources.py` lines 94 to 121 and 346 to 392. Which stored copy of a
  source Evidence is to hash (`inputs/<digest>` or the drop folder), and whether the two can
  differ, was not read; plan P3 reads it first.
- Revision 10: no web key asserts that a row without the field draws nothing; the field was
  already optional and the renderer's contract is unchanged.
- Revision 10: this revision was not reviewed across vendors.
- Revision 9: this revision was not reviewed across vendors.
- Revision 8: D88 and PL-9 reached the drafting agent through the coordinator's brief, not
  from the owner directly; so did the wording of Yahoo's terms in D88's reason.
- Revision 8: no prior-art search was made for this revision. The change is inside the
  existing reader and run-start code; revision 7's search was for a Yahoo reader and a symbol
  table, both now unused.
- The Public/Private values in the owner's RV book, and whether a Borrower Name's rows always
  share one Bloomberg ticker and one Sub-Group. S1 counts them.
- Whether the Copilot SDK (pinned at 1.0.28, not installed in this session) accepts a built-in
  tool name beside `custom:*`, what that name is, whether the built-in search raises a permission
  request, whether session events carry its query and result addresses, whether the SDK can report
  a session's tools without a model request, whether a built-in search is billed and reported in
  the session's usage events, whether a built-in search's events can sit in one exchange with a
  custom tool call and how many model requests it causes, whether an `on_pre_tool_use` hook can
  deny a built-in search before it is sent and what the continuation costs, whether the runtime
  keeps a query in `.copilot-home` or anywhere else, and whether the web-search policy
  applies to SDK sessions. All are S2's to prove.
- The owner's quotes. They reached the drafting agent through the coordinator's brief and
  messages, not from the owner directly.
- That a retained SEC company-concept answer's page text can be quoted verbatim by the existing
  row check (example 10 tests it; deferred).
- That nothing re-runs the method checks on an older run's stored handoffs.
- Revisions 5 to 7: what those revisions listed as not read about the origin record, the
  fingerprint, the two locks and a fetch in flight no longer applies (C-11). Their notes on
  C6 and C7 stand for the follow-on plan: DP6-02 to DP6-07 were not checked against the code;
  how a quote on an investor-relations page shows which company and which period start it is
  about; whether a real SEC company-concept answer holds two facts with one end date and two
  starts.
- Which tests that read the start form's template depend on its `cp_dr_public` value.
