# Desk public peers: the peer list from the RV book, figures from Yahoo Finance at run start

by: user
date: 2026-12-03

**Status: open: not yet frozen.** This is the first of two sittings (plan step S0). It holds the
owner's decisions, the coordinator's choices, what Yahoo's terms say and the texts that depend on
no spike. Every part headed "Frozen after S1" is a placeholder: it holds no value yet and no
builder may read one into it. No build slice is dispatched from this record until those parts are
filled and this line is replaced.

This is a decision record. It carries no `lifts:` or `configs:` line and does not lift the
paid-run pause: the fetch it rules is free, happens before Submit and calls no model provider. The
owner's decisions are quoted; the coordinator's choices were part of the spec the owner approved;
the wording of the record is the drafting agent's (`mx-architect`, Fable 5.2). The owner's words
reached the drafting agent through the coordinator's brief and messages, not from the owner
directly. Spec: [desk public peers, revision 7](../superpowers/specs/2026-12-03-desk-public-peers.md).
Plan: [delivery plan, revision 7](../superpowers/plans/2026-12-03-desk-public-peers.md). Base:
`origin/main` `86ac2e524`.

## What the owner decided (2026-12-03, chat)

- **D-01 Outcome.** "review cp-dr - proving to be over complicated for the use and failing to find
  peers for most issuers. might be overly strict on qualified peers." "all the data it need should
  be on yahoo finance, so search does not even need to read fillings". "over complicating again. we
  need public peers, we have data Yahoo, the RV book is already grouped and has public/private and
  descriptions, and EDGAR or search IR for public no-US."
- **D-02 Bloomberg column.** "yes Bloomberg is the equity ticker, go ahead with /dev". The RV
  book's Bloomberg column holds the company's equity ticker (for example `VOD LN`). The CP-3
  schema reference calls Bloomberg and FIGI "exact instrument identifiers"; for this column the
  owner's word governs.
- **D-03 to D-08.** "Approve D-03 to D-08 as recommended". Each recommendation is therefore the
  owner's decision, as written in the next section.
- **D83 The split.** "D83 split as recommended". See "What D83 defers".

## D-03 to D-08 as decided

- **D-03 Which Public/Private values mean public.** A row is public only when its Public/Private
  cell reads `Public`, spaces trimmed and letter case ignored. Anything else is not public: a
  blank, `Private`, an error token. Plan step S1 lists the distinct values in the stored book
  (counts only). If no cell reads `Public`, the coordinator reports that to the owner before the
  selection slice is dispatched.
- **D-04 Group, fallback and cap.**
  - The group is the issuer's Sub-Group on the issuer's own sector tab.
  - When that gives fewer than three public peers with a Yahoo symbol, the group widens to the
    issuer's Sub-Sector on the same tab: the Sub-Group's peers first, then the rest.
  - At most 10 peers, in the book's own row order. A peer left out by the cap is named in the
    file.
  - A group never spans tabs.
- **D-05 Yahoo Finance as the default figure source.**
  - (a) Risk. Yahoo is an aggregator and its data addresses are not a documented public service.
    The recommendation was to accept that risk as the owner did for the ICE BofA series
    ([2026-12-02-ice-bofa-series-kept.md](2026-12-02-ice-bofa-series-kept.md)). The owner's
    acceptance of the aggregator and terms risk is the approval quoted above: "Approve D-03 to
    D-08 as recommended". It was given before Yahoo's terms were read; the spec says so under
    "Not verified". What the terms say, read afterwards, is in "Yahoo's terms, read on
    2026-12-03". The run keeps each Yahoo answer beside the origin record, because an origin
    record is valid only while its answers are kept.
  - (b) Citation label. In the file and on Evidence the source reads `YAHOO_SOURCE_LABEL`
    (below). Peer benchmark cites the file with Source type `Other` and a limitation, as the
    2026-11-17 amendment of
    [2026-11-13-cpdr-web-lookup.md](2026-11-13-cpdr-web-lookup.md) rules for Yahoo pages.
  - (c) EBITDA. The EBITDA written is Yahoo's own figure, labelled so. It is not the issuer's
    adjusted EBITDA, and Peer benchmark says so wherever it compares the two.
- **D-06 Runs with a past as-of date.** Yahoo's series give each figure the date its period
  ended, not the date it was published. Only figures whose period ended on or before the as-of
  date are written, and the file states that a period ending shortly before the as-of date may
  not have been public on it.
- **D-07 Filling figures Yahoo does not have.** One fallback, in the run, by Research, for named
  peers and named measures only: its existing SEC tools for a US peer, the company's
  investor-relations pages for a non-US peer. The decision stands. Its build is deferred (D83).
- **D-08 Precedent M&A discovery (TDR.7).** Removed with the peer pack. Precedents the analyst
  types on the start page stay.

## Coordinator choices in the approved spec (reversible; redirect by ID)

- **C-01 Where and when.** Selection and the Yahoo fetch happen before Submit, in the live
  application, by one analyst action on the Documents step. No module fetches peer figures. The
  standalone run-start service, synthetic mode and the preview have no desk: they show
  `NO_DESK_STATUS` and offer no action.
- **C-02 Selection is by code.** One entry per Borrower Name, the issuer left out, the book's row
  order, nothing guessed. Peer benchmark may leave a peer out with a reason.
- **C-03 New peer source.** The value `desk_public`, labelled `PEER_SOURCE_LABEL`, is the
  default. `cp_dr_public` stays a readable value, so earlier runs, CP-8 history and the catalogue
  still load. The page no longer offers it and maps a carried `cp_dr_public` to `desk_public`.
  The shared context model (`deploy_vii/context.py`) gains the value and refuses typed peers
  under it, as it does for `none`. The start form's template
  (`cases/context/research-minimal.json`) changes to `desk_public`, so the service's default and
  the page's agree.
- **C-04 Research stops discovering peers.** TDR.4 to TDR.6 are cut through the existing
  register-scope file, so the archived method file is not edited. The peer prompt blocks, the
  `require_peers` switch and `peer_targets` go.
- **C-05 Path B is out of scope.** The owner-core path (`owners/cpdr.py::_peer_pack`,
  `research/peers.py`, `research/peer_basis.py`, `owners/cp1c.py` PeerSheet and `_pack_sheet`,
  `deploy_vii/methods/cpdr.md`, `deploy_vii/bindings/cpdr.py`, `methodology.json`) is not the
  analyst path. It is left as it is, with one forced change: `owners/cp1c.PUBLIC_GAPS` gains a
  `desk_public` entry, so that path states a gap, not "not applicable", for the new value.
- **C-06 The carrier to the launcher** is the origin record, passed as `--origins`, as the
  free-market-sources spec defines it. That carrier is not on `main` at the base. Whichever plan
  reaches it first builds it; the other reuses it.
- **C-07 Provider label.** The origin record's provider is `Public peers`. Each figure row names
  its own source.
- **C-08 Coverage's nearest-peer panel is untouched.** It reads Peer benchmark's T4.1, which
  keeps its shape.
- **C-09 Symbol table.** The table from Bloomberg exchange code to Yahoo suffix is fixed in code
  and frozen in this ruling (rows: "Frozen after S1"). A code not in the table leaves that peer
  out, by name, with the reason. No admin screen in this build.

## What D83 defers

Owner: "D83 split as recommended".

- **Approved now:** this ruling; the two spikes (S1 on Yahoo, S2 on Copilot's built-in search,
  whose findings are recorded and gate no build here); and the desk peers: selection from the RV
  book, the Yahoo fetch and the stored file, the start page, and the launcher (Research stops
  discovering peers; Peer benchmark reads the file).
- **Deferred to a follow-on plan, not approved for build:** search through Copilot's built-in
  tool, and the fallback for figures Yahoo does not have (D-07). They are planned again after
  S2's facts are recorded, under their own spec and plan revision, cross-vendor review and
  approval card.
- **The decisions stand.** D83 defers builds, not decisions. The owner's decision on search
  (D-SEARCH) and the accepted choice on search in private cases (C-SEARCH-PRIVATE) belong to the
  search ruling, which is not yet written. It is written under the follow-on plan and will hold
  those words; this ruling does not hold them and rules nothing on search.
- **Until the follow-on plan lands,** Research keeps the search it has today, unchanged. A figure
  Yahoo does not have stays a worded gap for every peer, US or not, and Peer benchmark states it.
- D83 also settles the ceiling question (D82): about 9 working days, with the backstop of
  23 December 2026, 18:00 GMT.

## Yahoo's terms, read on 2026-12-03

Read by the drafting agent on 2026-12-03 at 13:52 UTC, by one plain GET with no cookie:
`https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html` (HTTP 200; the page ends "Last
updated: 1 November 2026"; SHA-256 of the bytes received
`268da8486fc5ac8919487c759188e60055386f7dd6aae0d0c667d06bb45439fe`). It is the United States
English edition of the Yahoo Terms of Service. The page says one set of terms applies worldwide,
with the providing company and the governing law set by region in its last sections: in the
United States Yahoo Finance is provided by Yahoo Finance LLC, and for Europe, the Middle East and
Africa the company is Yahoo International Limited, under Irish law. What follows is a summary in
the drafting agent's words, with one phrase quoted. It is a reading for an engineering decision,
not legal advice.

- **Automated access.** Under "Member conduct" the user agrees not to access or collect data
  from Yahoo's services by any automated means (the list names robots, spiders, scrapers and data
  gathering or extraction tools), for any purpose, "without our express, prior permission". The
  run-start fetch and the S1 probe are automated access. The terms give no such permission, and
  none has been sought or obtained.
- **Method of access.** Under "Use of Services" the services may be reached only through the
  interface and instructions Yahoo provides. The fundamentals address this build proposes is not
  documented by Yahoo.
- **Commercial use.** The same clause bars accessing or reusing the services for any commercial
  purpose unless Yahoo expressly says otherwise. A business that uses the services, or anyone
  using them commercially, also indemnifies Yahoo for claims arising from that use or from a
  breach of the terms.
- **Storing and reusing the data.** Under "Ownership and Reuse", without explicit written
  permission no part of the services or their content may be reproduced, modified, distributed
  or made into a derivative work, and legal notices shown with the services may not be removed.
  "Member conduct" also bars using Yahoo's content or data to build a database, archive or data
  feed that competes with or materially replaces Yahoo's services or its data providers'. The
  terms set no separate rule on how long a fetched figure may be kept. A run's source file that
  copies Yahoo's figures, and the answers kept beside its origin record, are reproduction and
  storage of Yahoo's content inside the desk.
- **Headers.** "Member conduct" bars forging or manipulating headers or identifiers to disguise
  the origin of what is sent through the service. This bears on D-09: a User-Agent that names the
  software says what the client is; a desktop-browser string does not.

What follows from the reading:

- As read, the terms do not permit what D-05 does. The risk the owner accepted in D-05(a) is
  therefore a risk of acting outside Yahoo's terms, and of Yahoo refusing or blocking the
  requests, not only of an undocumented address changing. The acceptance quoted above predates
  this reading. The drafting agent returned the reading to the coordinator at this sitting, for
  the owner.
- No raw Yahoo answer is kept in the repository. The shape check among the fixtures is synthetic
  and says so (plan S1, "Output").
- The acceptance is for internal use by the desk in a run's source file and on Evidence. It is
  not a licence and grants nothing.

## Constants

Builders copy each text byte for byte: the line inside the fence is the constant's whole value,
with no trailing newline and the straight apostrophe as shown. A word in angle brackets is a
field the writer fills and is the only thing it changes. Origin: S, the approved spec's own
words; P, paraphrased by the drafting agent (Yahoo gives no wording for it). Each text appears
here once.

Values fixed by C-03 and C-07: the peer source value `desk_public`; the origin record's provider
`Public peers`; the stored file's name `Public peers <as-of>.md`, the as-of date written
`YYYY-MM-DD`.

### Labels and status

`PEER_SOURCE_LABEL` (S):
```text
Public peers from the RV book (default)
```

`YAHOO_SOURCE_LABEL` (S):
```text
Yahoo Finance (aggregator, not the company's filing)
```

`NO_DESK_STATUS` (S):
```text
no desk: no public peers
```

### Attribution

`YAHOO_ATTRIBUTION` (P), the body of the file's `## Attribution`:
```text
Figures are from Yahoo Finance (finance.yahoo.com), an aggregator, as Yahoo held them on <fetch date>. They are not the companies' filings, and Yahoo has not reviewed or endorsed this file. The gap wording and the arrangement of these tables are Credit OS's, not Yahoo's.
```

### Limitation

`PEERS_LIMITATION` (S), the paragraph under the file's Issuer and Group lines. The words are
fixed here; where the file breaks its lines is fixed with the fixture text ("Frozen after S1").
```text
The peer list was drawn by code from the RV book: the public companies in the issuer's group. The figures are Yahoo Finance's, an aggregator, not the companies' filings. EBITDA is Yahoo's definition, not the issuer's adjusted EBITDA. Each figure's date is its period end; Yahoo does not say when it was published, so a period ending shortly before <as-of> may not have been public on that date. Values are copied from Yahoo's answers and arranged into these tables.
```

Gaps are written in words, never blank and never `0`:

`GAP_NO_OBSERVATION` (S):
```text
Gap: Yahoo Finance's answer holds no <label> dated on or before <as-of>
```

`GAP_NO_DATA` (S):
```text
Gap: Yahoo Finance has no data for <symbol> (HTTP 404)
```

`GAP_NOT_FETCHED` (S):
```text
Gap: could not be fetched (<reason>)
```

### Boundary: what leaves the machine

`YAHOO_SEES` (P), drawn on the Documents step's panel and on the review:
```text
Yahoo Finance sees the peers' ticker symbols, this machine's network address and five request headers. It is not sent the issuer's name, a document or a figure. The peer set does point to the issuer's group.
```

The browser sends the issuer's name and the as-of date to the application. It never sends a
symbol or an address. The request is `https`, GET, with no cookie and no body, to one pinned host
that is a subdomain of `finance.yahoo.com`; a redirect to any other host is refused. One request
at a time. At most three requests per peer, so at most 30 answers, the origin record's limit.

### Review and refusal

`REVIEW_FILE_LINE` (S), beside the file's name among the files read:
```text
written from Yahoo Finance answers for as-of <date>
```

`REVIEW_NO_PEERS_REMEDY` (S), the remedy of the existing "no peer set" item when the peer source
is `desk_public`, Peer benchmark is in the run and the draft holds no peers file:
```text
Add public peers on the Documents step, or choose another peer source.
```

`REFUSE_HELD` (S), given by a fetch when the draft holds a held `Public peers` origin or any file
under the name the fetch would write, at the first check and at publication:
```text
Remove the Public peers file first.
```

The refusal a fetch gives while a carry is running onto the draft is a constant of this ruling
too. Its words are fixed at the freeze (see the last placeholder).

## Known limitations

- Yahoo Finance is an aggregator. Its data addresses are undocumented and can change, slow or
  refuse without notice, and its terms do not permit automated access (above). When the fetch
  fails, the figures are gaps and the analyst can name peers or give figures instead.
- A figure's date is its period end. Yahoo does not say when it was published (D-06).
- EBITDA is Yahoo's definition, not the issuer's adjusted EBITDA. Yahoo has no FFO line.
- Yahoo's history is short: about four fiscal years, and the latest trailing twelve months. An
  as-of date further back has gaps.
- Figures are in each peer's reporting currency and in single units. Nothing is converted.
- Private peers are excluded. An issuer whose group has no public company gets no desk peers.
- The peer list is only as good as the RV book's grouping, its Public/Private column and its
  Bloomberg column. A stale tab is used as it stands, with its own read time and stale mark
  shown. An issuer whose rows are on more than one tab gets no desk peers.
- The issuer is found by exact name, Company or admin alias. A new issuer the book spells
  differently needs an alias first.
- The symbol table covers the frozen exchange codes only.
- The fetch exists only in the live application.
- Until the follow-on plan lands (D83), a figure Yahoo does not have stays a gap for every peer.
- No paid run proves that Peer benchmark uses the file well. That needs a new run, a separate
  explicit action by an analyst.
- A run started before this build cannot be resumed after it.

## No new dependency

The fetch uses `deploy_workflow.signal.fetch` and the standard library. No package, key or
account is added.

## Rulings this one amends

Each carries a note dated 2026-12-03 that points here:
[2026-11-13-cpdr-web-lookup.md](2026-11-13-cpdr-web-lookup.md),
[2026-11-13-appendix-and-routing-scope.md](2026-11-13-appendix-and-routing-scope.md),
[2026-11-25-layer-1-in-all-assessment-pathways.md](2026-11-25-layer-1-in-all-assessment-pathways.md),
[2026-11-15-pathway-tiers-and-caps.md](2026-11-15-pathway-tiers-and-caps.md),
[2026-11-15-method-script-checks.md](2026-11-15-method-script-checks.md),
[2026-11-26-coverage-analytics.md](2026-11-26-coverage-analytics.md),
[2026-11-30-redo-review.md](2026-11-30-redo-review.md) and
[2026-12-02-free-market-sources.md](2026-12-02-free-market-sources.md). The note on the
2026-11-29 ruling about Research's host web search is the search ruling's and is not written
here (D83). `AGENTS.md` needs no change: nothing in it names the peer pack or the search
provider.

## Frozen after S1

Each part below is empty until the second sitting. The spec's C1 and C2 hold proposals for them;
a proposal is not a ruling and is not copied here. If S1 shows that Yahoo answers only with a
cookie and crumb, or only to a desktop-browser User-Agent, nothing below is frozen: that is D-09
and the owner's call.

### Frozen after S1: the host

Not yet frozen. One host, a subdomain of `finance.yahoo.com`, as S1 proved it answers.

### Frozen after S1: the exact address shape

Not yet frozen. The path and query the code builds from the symbol, the series names and the
as-of date, and the shape of the answer.

### Frozen after S1: the series names

Not yet frozen. The series asked for each of the file's measures, the bases Yahoo gives for
each, and any measure Yahoo does not carry (a standing gap; revenue or EBITDA goes to the owner).

### Frozen after S1: the five headers and the User-Agent

Not yet frozen. The five header names and values the run-start fetch sends, and the User-Agent
Yahoo accepted.

### Frozen after S1: the symbol table rows that were checked

Not yet frozen. The rule that turns a Bloomberg ticker into a Yahoo symbol, and the exchange-code
rows S1 checked against a live symbol. Only checked rows are frozen.

### Frozen after S1: the request count per peer

Not yet frozen. How many series one request may carry and so how many requests one peer takes,
within the limit of three ruled above.

### Frozen after S1: the fixture file `f0a-frozen.md`, its path and SHA-256

Not yet frozen. The path and SHA-256 are named here in words, not linked (the file is not in the
repository). With it this ruling gains, as constants, the sentences the fixture fixes: the reason
when the issuer's rows are on more than one tab; the group line when the group fell back to the
Sub-Sector; how a stale tab is marked in the preview and the group line; the "Not included" and
private-count sentences; where the file's rows draw `YAHOO_SOURCE_LABEL`; the two texts that
tell Peer benchmark not to discover peers, with a file and without one; the fingerprint's exact
input and the name of the launch argument that carries it; and the refusal a fetch gives while a
carry is running onto the draft.

## Not verified

- Everything under "Frozen after S1": nothing was fetched from a Yahoo Finance data host in
  writing this record.
- Yahoo's terms were read in the United States English edition only. The edition served to a
  reader in the United Kingdom, any supplemental terms specific to Yahoo Finance, and Yahoo's
  `robots.txt` were not read. Yahoo's Developer API terms
  (`https://legal.yahoo.com/us/en/yahoo/terms/product-atos/apiforydn/index.html`) answered but
  were not relied on: whether they reach an address Yahoo does not document is not established.
- Whether a Yahoo answer carries a legal notice that must be kept with the data (S1 keeps the
  answer's bytes; the freeze reads them).
- The owner's quotes, which reached the drafting agent through the coordinator.
- Whether the owner has seen the reading of the terms above.
