# Desk public peers: delivery plan

Revision 10 · 3 December 2026 · for
[`../specs/2026-12-03-desk-public-peers.md`](../specs/2026-12-03-desk-public-peers.md) revision 10
(Codex's review of revision 9, DP9-01 and DP9-02, applied below; Codex's review of revision 8,
DP8-01 to DP8-07, and owner decisions D95, D96 and D97, applied at revision 9; owner decisions D88, Bloomberg replaces Yahoo, and PL-9, PR #346 first, recorded below;
D-03 to D-08 as recommended, D-05 superseded by D88; D83, the split) ·
base `origin/main` `86ac2e524f2078c5643a04c37d3626f93246be3c` · run name `desk-peers`. Written by
`mx-architect` (Fable 5.2). No code, test, ruling or record was changed in writing it.

Decision IDs (D-01 to D-11, D88, D-SEARCH, C-01 to C-13, C-SEARCH-PRIVATE), capabilities (C1 to
C7), findings and examples are the spec's. This plan adds PL-1 to PL-10. D82, D83, D88 and D95
to D97 are the run ledger's IDs.

## Scope of this approval (D83, D88)

Owner decisions (2026-12-03, chat, as quoted to the drafting agent by the coordinator):
"D83 split as recommended"; "D88 Bloomberg"; "PL-9 #346 first".

- **In this approval:** S0 (the peer ruling, the dated notes, one `docs/TODO.md` item and
  `f0a-frozen.md`), S1 (a Bloomberg field check on the work PC), S2 (the spike is run and its
  findings are recorded, because the follow-on plan needs them; it gates no build slice here),
  F0a, P2, P3, P4, P5a, P5b, PR-0, PR-1, and the owner-watched first write on the work PC at
  PR-1's finish.
- **Deferred to the follow-on plan; not approved for build:** PR-0b, F0b, P6 and PR-2
  (search); F0c, P7 and PR-3 (the fallback); and spec C6 and C7 as build contracts. Their
  blocks below are kept, each marked deferred, as that plan's starting point. They were
  written before D88 and still name Yahoo, D-09 and the origin record in places; the
  follow-on plan rewrites them. Under this approval no brief is written from them and no
  worker is dispatched on them.
- **Until the follow-on plan lands,** Research keeps the search it has today, unchanged, and
  a figure the RV book does not hold stays a worded gap for every peer, US or not.

What revision 10 changed, by Codex finding (review of revision 9, round 2 of 3 on the design
D88 brought; record:
`~/.agents/xloop-runs/desk-peers-rev9-r2-codex/claudex-zfwsg4_i/result.json`, verdict REVISE,
`gpt-6.2-astra` at medium effort; DP8-02 to DP8-07 closed by that review; the coordinator's
dispositions, both accepted, are in `.superpowers/sdd/desk-peers/xloop-rev9-dispositions.md`).
No owner decision was reopened and nothing else changed:

- **DP9-01** (High). S1 step 6 uses the coordinator's 0.5% relative tolerance (ruled 2026-12-03) and, for each market field, a nonzero row whose unconverted value lies outside that band around the independently verified value; pass only if the overridden cell lies inside it. "No tolerance is ruled" is withdrawn.
- **DP9-02** (Medium; `credit_os/evidence.py` line 426 and `react_frontend/sources.py` lines 353 to 392, read). P3: Evidence builds the book-provenance field only from bytes verified against the source row's workflow pin, hashing and parsing one buffer; missing or different bytes omit the field and report the source issue. The write key's example 12 gains a replacement file. P4 is unchanged.
- **Day table.** Unchanged at 9.25 working days; the reason is under "Ceiling proposed for approval".

What revision 9 changed, by Codex finding (review of revision 8, round 1 of 3 on the design
D88 brought; record: the one `result.json` under
`~/.agents/xloop-runs/desk-peers-rev8-r1-codex/`, verdict REVISE, `gpt-6.2-astra` at medium
effort; each finding's evidence was read at the cited line and held, so none is rejected; the
coordinator's rulings are in `.superpowers/sdd/desk-peers/xloop-rev8-dispositions.md`). No owner
decision was reopened:

- **DP8-01** (High). S1 checks market capitalisation and enterprise value each on its own, against a value independently identified in the requested currency; pass or standing gap per field.
- **DP8-02** (High; `run_start/submissions.py` `_place`, line 572, read: with `replace=False` it refuses only on the target name, line 583). P3 gives the peers write its own placement mode; the draft key gains two interleavings.
- **DP8-03** (High; `rv_book.py` `_number`, lines 286 to 295, read: a percent-formatted cell goes through `percent_text`). P2 adds a peer-money read path; the reader key and the write key gain a percent-styled cell.
- **DP8-04** (Medium; `EvidenceSources.tsx` lines 351 and 510 to 516, read: every `origin` with a `kind` is drawn as written from answers). P3 carries the book's provenance as its own field; P4 owns the renderer and its component key.
- **DP8-05** (Medium). P5b: a reserved name is validated in every mode; the instructions and the check apply only under `desk_public` with CP-1C selected. The check key gains the `user_comps` case, three ways.
- **DP8-06** (Medium). S1 strips one trailing ` Equity` before the exchange code, counts per code the rows meeting the whole pass condition, and stops (D-11) on none after one fresh refresh.
- **DP8-07** (Medium). S0 freezes a reversible cell encoding before F0a; P2 builds it; the layout and write keys check the bytes and the round trip.
- **D95, D96, D97 (owner, 2026-12-03).** In the decision table. None holds anything back.
- **Day table.** Timed again. The parts sum to 9.25 working days, inside the 10-day ceiling by 0.75.
- **xloop.** The status line under "How the work is run".

What revision 8 changed, by decision:

- **D88 (owner).** The peer figures are Bloomberg's, read from the desk's stored RV book
  (spec C2, C-10). Nothing is fetched.
  - S1 is a field check on a copy of the maintained workbook on the work PC. The Yahoo probe
    is discarded: not run, not shipped.
  - S0's second sitting rewrites the ruling for Bloomberg, rewrites four of the dated notes,
    and adds one work-PC item to `docs/TODO.md`.
  - P2 gains the reader's twelve optional columns (`rv_book.py`) and loses the symbol table.
  - P3 is an instant local write. It loses the fetch, the pinned host, the origin record,
    the kept answers, the publication under two locks, the fingerprint and
    `inbox/scheduler.py`, `inbox/runs.py`, `public_origin.py` and `public_sources.py`. It keeps
    the placement without replacing and the held-file refusal, and gains the Evidence lines.
  - P5b loses the `--origins` carrier (PL-6 withdrawn), the fingerprint, the verified reading
    of a record and the resume digest's binding. The launcher finds the file among the pinned
    sources (spec C-11).
  - `mx-invariants` reviews no slice of this approval: there is no longer a publication in
    several writes or a record copied at resume.
  - D-09 is withdrawn and D-11 takes its place as S1's stop.
  - PL-8 and PL-10 are rewritten for the book.
- **PL-9 (owner).** PR #346 (`feat/host-mode-port`, host mode) lands on `main` first. P5 is
  dispatched only after `main`, with #346, is merged into the run branch.
- **Day table.** Timed again. The parts sum to 8 working days.
- **xloop.** Revision 8 has not been reviewed across vendors (see "How the work is run").

Revisions 4 to 7 below are history. Where they name Yahoo, a fetch, an origin record, kept
answers, a fingerprint, `--origins` or D-09, D88 and spec C-11 supersede them.

What revision 7 changed:

- **D83.** The scope statement above. The deferred blocks are marked. The decision table, the
  order, the shared-file table, the finish list and the ceiling show the approved parts only.
  Lines in the approved slices that leaned on the deferred work are reworded.
- **DP6-01** (Codex, xloop round 3 on revision 6, High; applied, peers scope only). Read at the
  base: `run_start/submissions.py` `_place` (line 572) moves a finished file into place under
  the upload lock `_LOCK` with `os.replace` (line 585) and replaces a stored name unless it
  is called with `replace=False`; `add_file` (line 619) passes that only for a carry; the
  upload route (`run_start/service.py`, `_upload`) calls `add_file` under no other guard; a
  carry runs under `public_sources.carrying` (the `_CARRYING` set, under the records lock
  `_MANIFEST_LOCK`). The finding holds. P3 owns the change: the peers file is placed without
  replacing, and its publication is made under the records lock and refused while a carry
  runs. The draft key gains three cases. S0's freeze gains item (f).
- **DP6-02 to DP6-07** (Codex, round 3) are recorded, not applied: see "Carried to the
  follow-on plan".
- **Day table.** Only the approved parts, timed again. They sum to 10 working days, one more
  than the ceiling. The ceiling is not changed here.
- **xloop.** The status line under "How the work is run". Gemini's review is skipped by the
  owner; Codex runs on `gpt-6.2-astra` at medium effort from here.

What revision 6 changed, by Codex finding (xloop round 2 on revision 5; each finding's evidence
was read at the cited line at the base and held, so none is rejected; the coordinator's rulings
are in `.superpowers/sdd/desk-peers/xloop-r2-dispositions.md`). No owner decision was reopened:

- **DP5-01.** P3 refuses a fetch while a peers file is held and runs one fetch at a time; the
  draft key gains the refused second fetch.
- **DP5-02.** P3 stores the approved origin's fingerprint in the queued record and checks it at
  the scheduler's two points. P5b passes `--origins` with it, checks it in the launcher, binds
  it at resume and checks the staged copy. Example 7c's two new cases join the launch key.
- **DP5-03.** P5b owns the peers wiring in `owners/cpos.py` and the task a resume rebuilds; P6
  follows it on that file. The check key runs one wrong figure three ways.
- **DP5-04.** P5b's check gains T4.2, T4.7 and the pinned-issuer borrower rule, with their cases.
- **DP5-05.** An unresolved basis is `disagreed`; the check key asserts each handoff decision.
- **DP5-06.** P7's rows carry a period start; F0c gains the two-facts case; S0 freezes the span.
- **DP5-07.** P6 binds the review's search state into the approval and the queued record.
- **DP5-08.** S2 item 9; P6's hook and hold for N searches; F0b's boundary fixture; N in PR-0b.
- **DP5-09.** S2 item 10; P6 clears the exchange's folder at teardown when S2 says it must.
- **DP5-10.** PR-0b is its own ruling document and merges from `main` without PR-0.
- **DP5-11.** The port hands over the desk's combined stale mark; the selection key gains a case.
- **Low.** The spec's "no search was made" line now gives the prior-art result.
- **Low.** The moot line about binding two `mx-feature` builders at once is dropped.
- **Day table.** Re-timed for everything added since revision 4. The parts sum to 15 working
  days. The ceiling figure is not changed here: it is the owner's call on the card.

What revision 5 changed, by Codex finding (xloop round 1 on revision 4; each finding's evidence
was read at the cited line at the base and held; the coordinator's rulings are in
`.superpowers/sdd/desk-peers/xloop-r1-dispositions.md`). No owner decision was reopened:

- **DP-01.** P3 owns `inbox/scheduler.py` and the approval digest, publishes records first, and
  gains spec example 6b; `mx-invariants` reviews P3.
- **DP-02.** P5b reads the origin verified on all three paths and refuses an approved origin
  that no longer verifies; spec example 7c joins its key.
- **DP-03.** P5b writes Peer benchmark's override for a held file and for none; example 7's key
  freezes the complete instructions.
- **DP-04, DP-05.** P5b's check: the match rule, the registers covered, a figure for a gap.
  Example 8's new cases join its key; S0 freezes the variant rows.
- **DP-06.** S2 records the ordered events of one turn and has a wider pass and stop. P6 owns
  `model/copilot.py`. F0b freezes an adapter-level fixture.
- **DP-07.** P6 owns the depth state's shape and the redaction of a flagged query; F0b gains
  the case.
- **DP-08.** P7's row checks; spec example 10's new cases join F0c.
- **DP-09.** P2 selects only on one tab and carries that tab's read time; examples 1 and 2.
- **DP-10.** The D-09 path for PR-2, in the order section, the decision table and on the card.
- **DP-11.** P7's review sentence; no case-host field; the launch-argument case joins F0c.
- **Low.** The prior-art search's result replaces "no search was made".
- **Low.** P4 runs before P5, not beside it; the day table says what that adds.
- **Low.** New examples are in their slice keys and owned files; the shared-file table was
  rechecked.

What revision 4 changed, by `/advisor` finding (`mx-advisor` on revision 2; the findings and the
coordinator's rulings on them are in `.superpowers/sdd/desk-peers/`):

- **H1.** P5b owns both `prepare` call sites and passes the old run's record at resume; spec
  example 7b joins P5b's key; `mx-invariants` reviews P5b.
- **H2.** S0's freeze carries the complete fixture text and the call shapes the keys use, so
  `mx-scaffold` only copies. S1 always checks `US`, `LN`, `FP` and `NO`. F0 has its own gate.
- **M1.** PL-9: the branches and open PRs that touch owned files are named; `origin/main` is
  merged into the run branch before each dispatch; the landing order is the owner's.
- **M2.** Example 6's third bullet moves to P5b's key. The launch key is split in two. F0a lands
  the changed outcome key and the 21 golden requests.
- **M3.** S2 has three outcomes; "billed and reported" pauses P6 until the price is frozen.
- **M4.** PR-0b holds the search rules, written after S2.
- **M5.** The Copilot SDK's documents are fetched into the S2 and P6 briefs.
- **M6.** S1's User-Agent order, its pass and stop, HTTP 429, the D-03 stop, no declared contact.
- **M7.** One worktree per concurrent builder. P5a starts after P3 returns. P5a owns the
  template's test-side consumers and the web copy of the template.
- **L1.** The `PUBLIC_GAPS` test file is named. **L2.** Stale headers and the decision table.
  **L3.** The brief folder. **L4.** A "Ledger" subsection. **L5.** Tests added to P6 and P5b.
  **L6.** PR-1's 800-line exception. **L7.** What PR-1 is based on.
- **Hedge (PL-10).** The first live fetch moves to PR-1's finish; S1's first two steps are
  repeated from the work PC when the networks differ.
- **xloop.** Cross-vendor plan review and code inspection, in "How the work is run", the finish
  list and the ceiling.

## How the work is run

- **Coordinator.** The Claude session that owns the run. It writes each brief, dispatches,
  integrates, runs the browser proof and writes the shared records. It writes no code. It ran
  `/advisor` (`mx-advisor`) on revision 2 of this plan. A later change to the plan is reviewed
  across vendors instead (see xloop below).
- **Briefs** live in `.superpowers/sdd/desk-peers/` (gitignored). The spike probes and
  their outputs live there too and are never shipped (PL-4).
- **Agents** (Claude subscription, `CLAUDE.md` routing):

  | Agent | Used here for |
  | :--- | :--- |
  | `mx-scaffold` (Sonnet, low) | F0: fixtures and answer-key tests, copied from the spec's tables and S0's frozen text |
  | `mx-feature` (Sonnet, medium) | every build slice, the two probes, each fix round, the docs PR's one review |
  | `mx-precise` (Opus, medium) | task review of every slice |
  | `mx-adversary` (Opus, xhigh) | P2's reader change, P3 and P5b (money figures: missing against zero, exact values, the as-of rule, a figure compared across scales; the routes' access; a file recognised by name; P3's placement under the upload lock and its interleavings), and the two probes. Never P4. (P6 and P7: deferred, D83) |
  | `mx-invariants` (Opus, high) | No slice of this approval (revision 8; revision 9's placement mode is one check and one rename inside one lock section, reviewed by `mx-adversary`). (P6: deferred, D83) |
  | `mx-architect` (Fable, high) | S0's ruling and its frozen fixture text, and the pre-merge review of PR-1. (PR-0b's search rules: deferred, D83) |
  | `mx-autonomous` | a third fix round only |

- **Fix rounds.** At most two Sonnet rounds per task; only a round fixing a High or Medium
  finding counts. A third goes to `mx-autonomous` (root cause and smallest fix plan), then a fresh
  `mx-feature`. There is no fourth: the open findings go to the owner.
- **Worktrees.** Each builder that runs beside another gets its own worktree and branch. The
  coordinator integrates their commits into the run branch by merge.
- **xloop (owner answered yes, D74).** xloop runs as a stage inside this coordinator, with Claude
  as host. Two things follow:
  - a change to this plan is reviewed by Codex through the xloop runner, in place of
    `/advisor`. The owner skipped Gemini's review (D75 follow-up, 2026-12-03). Each reviewer
    attempt is recorded in the ledger;
  - each code PR gets a cross-vendor code inspection before the `mx-architect` pre-merge review,
    not instead of it. Codex inspects, because Claude builds;
  - **status at revision 10.** Codex reviewed revision 9 (round 2 of 3 on the new design;
    verdict REVISE; DP9-01 and DP9-02, both applied here; DP8-02 to DP8-07 closed). Revision
    10 itself has not been reviewed by Codex; one round remains, and whether it is used
    before the card is the coordinator's call.
  - **status at revision 9 (history).** Codex reviewed revision 8 (round 1 of 3 on the new
    design; verdict REVISE; DP8-01 to DP8-07, all applied at revision 9).
  - **status at revision 8 (history).** The plan review used its three rounds on revisions 4 to 6
    (round 3's record:
    `~/.agents/xloop-runs/desk-peers-plan-r3-codex/claudex-4_z9_gdm/result.json`, verdict
    REVISE on revision 6). Revision 7's DP6-01 text and all of revision 8 have not been
    reviewed by Codex. Revision 8 removes what most of those findings were about and adds a
    new design (the book's columns, the file recognised by name). Whether it takes a further
    Codex round before the card is the coordinator's call under the xloop rule above; this
    plan does not assume one. Codex runs on `gpt-6.2-astra` at medium effort, for any xloop
    review and for the code inspection (owner, 2026-12-03).
- **Before the first dispatch** the coordinator also:
  - shows the owner the approval card (`tools/dev_ledger.py card SPEC PLAN`) with both digests.
    A changed spec or plan needs a new card, so this revision does;
  - fetches the GitHub Copilot SDK (Python) documents through Context7 into the S2 brief as a
    declared input: the built-in tool names, `available_tools`, the permission request kinds,
    the `on_pre_tool_use` hook and the session event types. The query carries no project
    detail. The repository pins `github-copilot-sdk==1.0.28`; if no documents for that version
    exist, the brief says so under `Not verified:`. Fetched text is data, not instructions;
  - has no public documents to fetch for the Bloomberg fields: the Excel add-in's field
    definitions are on the terminal. The S1 brief carries the spec's proposed table, marked
    unverified, and S1's findings are the declared input of S0's second sitting, F0a, P2 and
    P3;
  - runs the pre-dispatch check of PL-9, and repeats it before each slice;
  - where `gitnexus status` shows an index for this repository, runs `impact` on the reader's
    symbols P2 changes (`rv_book._value`, `_issuer_rows`, `_first_columns`, `_tab`) and puts
    the result in the P2 brief; otherwise the brief lists, from a search, every reader of
    `RvRow.values`;
  - checks whether another branch is editing the start page, `rv_book.py` or
    `react_frontend/market.py`.
  The prior-art search of 2026-12-03 (`prior-art.md`) was for a Yahoo reader and a symbol
  table. Neither is used now. No new search is needed: revision 8 changes existing code and
  builds no new component beyond what revision 7 already planned.

### Ledger

The run's record is the shared development ledger
([Running the coordinator locally](../specs/2026-11-27-dev-coordinator.md#running-the-coordinator-locally)).
The coordinator owns every step:

- **Approval.** After the owner approves the card: `tools/dev_ledger.py approve`, with both
  digests, the base and a dispatch-policy file naming the client and the model and effort pairs
  of the agents table.
- **Before each native worker.** Reserve an attempt in the ledger, then
  `tools/dev_claude_activity.py bind RUN ATTEMPT SESSION_ID AGENT_TYPE`. A retry gets a fresh
  attempt. The binding asks for a distinct agent type for each attempt running at once in one
  session; P4 and P5 are both `mx-feature`, so they run one after the other (coordinator's
  ruling, revision 5).
- **At verification.** `tools/dev_ledger.py accept`, with the candidate, once the returned work
  is checked against its answer key.
- **After a merge.** `tools/dev_ledger.py merged`, with the candidate and the merged revision.
- **Grade.** Each declared scope gets Perfect, Good, Bad or Ungraded at its revision, first and
  final. A branch update voids the integrated grade.

## Every brief

A builder gets: the ruling, the spec sections named for its slice, this plan's block for the
slice, its owned files and its answer key. It returns: the commits, the commands run with exit
codes, the lines for `VERIFICATION.md`, and a `Not verified:` line.

Rules in every brief and every reviewer prompt:

- No stub or fake value standing in for real behaviour.
- No catch-all that hides a failure unless it is documented and logged.
- The answer key is not edited by the implementer. An expected value that looks wrong is reported
  as BLOCKED, not changed. No comparison is weakened.
- A code fix starts with a test that fails for the reported cause.
- Only owned files change. A needed change elsewhere is reported, not made.
- Missing is never zero. Values, currency, unit and period end are kept exactly.
- No test reaches the network. No provider is called. No credential file. No product code
  generates a workbook or writes a formula; a test builds workbook bytes only with the helper
  the reader's existing tests use.
- Text the analyst reads is plain English and comes from the ruling's constants, not reworded.

Builder gates before returning:

- `uv run python tools/quality_gate.py` (it runs `lint-imports` too);
- the slice's targeted tests, each run as `timeout 300 uv run pytest <files> -q`;
- for web files: `npm --prefix web run lint`, `typecheck`, `format:check`, `unused`, `build`, and
  the affected files with `npm --prefix web exec -- vitest run <files>`.

## Reuse (this repository, read at the base)

| Need | Found | Decision |
| :--- | :--- | :--- |
| Reading the book's cells as saved | `rv_book` (`_value`, `_issuer_rows`, `reading(cached_formulas=True)`) | Reuse; add twelve optional headers (P2) |
| Blank, error token, number | `rv_book.RvValue`, `is_error` | Reuse |
| The stored RV book and its stale mark | `react_frontend.market.Desk`, `tab_stale` | Reuse through a port |
| Finding the issuer in the book | `rv_matching.match_issuers` | Reuse |
| Placing a file without replacing | `submissions.add_file` with `replace=False`, `_place` | Reuse (P3) |
| Draft refusals at the review | `submissions._summarise`, `refuse_written_for_other_as_of` as the pattern | Adapt: the same refusals on the parsed file |
| Start page panel | `start/PublicFilings.tsx`, `publicFilingsModel.ts` | Adapt |
| Reading a unit or currency cell | `method_scripts.scale_of`, `currency_of` | Reuse |
| Located-figure check and reader | `weblookup._tdr6_row_issues`, `method_scripts_cp1c._tdr6_operands` | Reuse (P7; deferred, D83) |
| Evidence for a source file | `credit_os/evidence.py` | Adapt: the book's provenance lines from the parsed file (P3) |
| Telling the adapter about a hosted tool | `model/turn.py` `HOSTED` tool spec | Adapt for P6 if S2's facts fit (deferred, D83) |
| Serving the app for the browser proof | `proof/serve.py` | Adapt (PL-8) |
| Bloomberg refresh of a workbook | `sector_rv_refresh` (the run's own Sector RV source, at launch) | Not used for the desk book (spec C-10, finding 8); unchanged |
| Origin record, kept answers, `--origins` | `public_origin`, `public_sources` | Not used (spec C-11) |

## What each decision holds back

| Decision | State | Holds back |
| :--- | :--- | :--- |
| D-03, D-04, D-06 to D-08 | Decided (owner, 2026-12-03) | Nothing. One check remains for D-03: if S1 finds no Public/Private cell that reads `Public`, the coordinator reports to the owner before P2 |
| D88 (Bloomberg) | Decided (owner, 2026-12-03: "D88 Bloomberg") | Nothing. It supersedes D-05 and D-09 |
| D95 (the period; was spec C-12's choice) | Decided (owner, 2026-12-03: "D95 fiscal year, D97 write with withheld gaps") | Nothing. One fiscal-year period per peer (`FUND_PER=Y`) |
| D96 (the licence) | Decided (owner, 2026-12-03: "Confirmed allowed now; record it in the ruling") | Nothing. The peers file may go to a module's model provider in a paid run and Peer benchmark may carry its figures into the issuer library; S0's ruling records it. It does not gate PR-1's merge |
| D97 (a stale tab; was spec C-13) | Decided (owner, same quote as D95) | Nothing. The file is written with the peer list and every figure a worded "withheld" gap |
| D83 (the split) | Decided (owner, 2026-12-03: "D83 split as recommended") | PR-0b, F0b, P6, PR-2, F0c, P7 and PR-3, until the follow-on plan is approved |
| D82 (the ceiling) | Superseded by D83 | Nothing |
| D-11 (S1 stops) | Raised only if S1 stops | P2 to P5 stop until the owner rules |
| D-10 (S2 fails) | Applies to S2's recorded outcome only | No build slice in this approval. A stop is reported to the owner as D-10, and the follow-on plan starts from the owner's answer |
| PL-9 landing order | Decided (owner, 2026-12-03: "PL-9 #346 first") | P5, until PR #346 is on `main` and `main` is merged into the run branch |
| C-10, C-11, and C-12's columns (spec) | Applied, reversible; on the card by ID | Nothing, unless the owner redirects one before S0's second sitting. C-12's period and C-13 are the owner's now (D95, D97) |

## The steps

### S0. The ruling, frozen before any build slice

- **Owned files:** `docs/rulings/2026-12-03-desk-public-peers.md`; the dated note in each of
  the first eight rulings in the spec's "Amended" table; `docs/TODO.md` (one new item);
  `.superpowers/sdd/desk-peers/f0a-frozen.md` (gitignored). The ninth note, on
  `2026-11-29-cpdr-host-web-search-and-pdf.md`, and the search ruling
  (`docs/rulings/2026-12-03-copilot-builtin-search.md`) are PR-0b's (deferred, D83).
- **Agent and reviewer:** `mx-architect` writes. One `mx-feature` review (docs PR rule).
- **Two sittings.** The first is done and committed on the run branch (`59417cdf5`, not
  pushed). It was written for Yahoo. The second, after S1, rewrites the ruling in place as the
  spec's "Rulings" section lists it: D88 in the owner's words with its reason; D-05 and D-09
  superseded; D95, D96 and D97 in the owner's words; C-06, C-07 and C-09 withdrawn; C-10 to C-13; the twelve headers with the fields
  and formulas S1 proved, the unit word and any standing gap; the constants. It removes every
  Yahoo clause. It rewrites the four dated notes the spec's table marks "Rewritten". D-SEARCH
  and C-SEARCH-PRIVATE belong to the search ruling, which is written under the follow-on plan
  (D83); this ruling names it in words, as not yet written, and does not link to it.
- **The `docs/TODO.md` item,** under a new heading "Desk public peers", numbered 28, in the
  table's four columns:
  - Item: add the twelve peer-figure columns to the issuer table of the maintained RV
    workbook, on every sector tab, with the headers and formulas frozen in the peer ruling;
    refresh in Excel with Bloomberg signed in; save; then confirm in Market settings that each
    tab still reads, and on the Documents step that one issuer's Public peers file holds
    figures.
  - Where: Work PC only, licensed Excel and Bloomberg.
  - Status: not started; until it is done every peer figure is a gap that says the column is
    missing.
- **The freeze also writes `f0a-frozen.md`,** which F0a copies and does not add to:
  - (a) the complete text of `Public peers 2026-12-01.md` for example 4, byte for byte, with its
    SHA-256 and its final newline stated. It fixes what the spec's sketch leaves open: the row
    order across peers and measures; how a row range is written in the Book row cell; the
    "Not included" and private-count sentences; the wording of the group line when the group
    fell back to the Sub-Sector and when the tab is stale; and the Description cell. The
    spec's synthetic book leaves every other column blank, so the freeze either says the cell
    is empty and shows how an empty cell is written, or gives the book descriptions and lists
    them;
  - (b) each function the keys call in `deploy_workflow/public_peers.py`,
    `run_start/public_peers.py` and `rv_book.py`: its name, its arguments and what it returns;
    the name of the reader's constant for the twelve headers; and how a key builds the
    synthetic workbook of example 4a, by the helper the reader's existing tests use, named
    from a reading of those tests. P2 and P3 build to these shapes;
  - (c) the new values of the `cp1c-no-peer-source` item in
    `tests/fixtures/run-expectations/outcome-key.json`, and the one value that moves in each
    golden request;
  - (d) the row the `Media` tab adds and the reason's sentence (example 1); the stale tab's
    times and how the stale mark is written in the preview and the group line (example 2);
    the row example 8's variant file adds; and the complete CP-1C instructions for example
    7's two cases, with both override texts;
  - (e) the refusal "Remove the Public peers file first."; the rows example 8's T4.2, T4.7
    and borrower-mark cases add; the review's and the launcher's refusal sentences for a
    reserved name that does not parse, for a second one, and for another issuer or as-of date
    (examples 6 and 7c);
  - (f) what revision 8 adds: the ten gap sentences, the Basis words, the source label, the
    unit word, the source type Peer benchmark cites, each measure S1 left as a standing gap
    with its reason, the attribution and limitation texts; and, among the call shapes of (b),
    how a key lands an upload between the write's check and its placement (example 6b).
  - (g) what revision 9 adds: the cell encoding of spec C2 (`\` to `\\`, `|` to `\|`, a line
    feed to `\n`), frozen in the layout contract before F0a, with Alder's description and its
    encoded cell in (a); before freezing it the sitting reads how the reader and the store
    hold a carriage return or another control character in a cell, and reports to the
    coordinator if the three rules do not cover one; the percent-styled Peer Revenue cell
    (stored `0.25`) and its expected `Decimal` and written value; among the call shapes of
    (b), the peers write's placement mode, how a key interleaves two writes for different
    dates and lands a carry between the check and the placement, and the book-provenance
    field on the source row (its name and members, backend payload and web type); the rows
    of example 8's `user_comps` case; and example 12's lines for a used and an unused
    source.
  - (h) what revision 10 adds: example 12's replacement file, a second complete peers file
    for the same issuer and as-of date whose sheet rows and column headers all differ from
    the example 4 file's, with its bytes and its hash; and the words of the two source
    issues Evidence reports (bytes absent; bytes that do not match the recorded hash), which
    name the file by its name in the run and no server path.
  If S1 changed a field, the unit or a standing gap, the freeze restates the rows of the
  spec's example 4 that move, and says so at the top of `f0a-frozen.md`.
  The ruling names the fixture's path and SHA-256 in words. It does not link to the gitignored
  file, so every link in the ruling still resolves.
- **Answer key:** the spec's "Rulings" section, item by item. Every owner quote is exact. Every
  link resolves. The attribution, limitation and gap texts appear once, as constants. The word
  "Yahoo" appears only where the ruling records what D88 superseded.
- **Parallel:** the S1 and S2 probes are written while S0 is open.
- **Stop:** D-11, from S1. Before it freezes the unit word and the source type, the sitting
  reads `method_scripts.scale_of` and the source types Peer benchmark's registers allow; if
  `scale_of` reads no word for the scale S1 recorded, it reports to the coordinator and does
  not invent one.
- **Tests:** `timeout 300 uv run pytest tests/test_repo_rules.py -q`.

### S1. Bloomberg field check (work PC)

- **Owned files:** `.superpowers/sdd/desk-peers/spike/s1_bloomberg_field_check.py` and its
  output folder (gitignored). The Yahoo probe written earlier in that folder is discarded: it
  is not run and not shipped, and the coordinator removes it.
- **Agent and reviewer:** `mx-feature` writes the script. `mx-adversary` reads it before it
  runs: it opens one workbook read-only, imports nothing that can reach a network, writes
  nothing but its counts, and prints no name, ticker or figure.
- **Who runs it:** the owner on the work PC, or the coordinator in the owner's sight there.
  Licensed Excel and Bloomberg are only on that machine.
- **By hand, before the script, on a COPY of the maintained workbook** kept outside the
  repository. The maintained workbook is not edited by this step.
  1. Add the twelve columns of spec C2 to the issuer table, with the proposed formulas.
  2. Add three check-only columns, used by this step alone: `Check Market Cap Plain` and
     `Check Enterprise Value Plain` (each market field with no override) and
     `Check Quote Currency` (the quote currency field; proposed `CRNCY`, unverified).
  3. For each of the reference exchange codes `US`, `LN`, `FP` and `NO` that no row of the
     book carries, add one row to the copy for a listed company of the owner's choice.
  4. Refresh with Bloomberg signed in, wait until no cell reads a "Requesting Data" text,
     and save.
  5. On the terminal, read the definition, scale and currency of each of the twelve fields
     and tell the coordinator, who records them in the findings.
  6. The market check, once for Peer Market Cap and once for Peer Enterprise Value. The
     tolerance is 0.5% relative (coordinator's ruling, 2026-12-03, disposition of DP8-01):
     a value `x` is inside the band around `V` when `|x - V| <= 0.005 * |V|`.
     - Take a row whose quote currency is not its Peer Currency and whose plain cell and
       overridden cell for the field are both nonzero values.
     - Identify the field's value in the Peer Currency independently on the work PC, in the
       scale the overridden cell uses (for example the plain column times the FX rate the
       terminal shows, or the terminal's own display in that currency). That is `V`. It is
       never taken from the overridden cell.
     - The row can decide only if the plain (unconverted, quote-currency) cell lies outside
       the band around `V`. If it lies inside, an ignored override would also pass, so the
       row decides nothing: take another row. Rows where `V` cannot be identified decide
       nothing either.
     - On a row that can decide, the field passes only if the overridden cell lies inside
       the band around `V`. An overridden cell outside the band on such a row is a standing
       gap for the field; a later row does not turn it into a pass.
     - If no row of the copy can decide for a field, or the field was not compared, the
       field is a standing gap.
     Each field is recorded on its own. What leaves the work PC, per field: pass or standing
     gap, the name of the method used, how many rows were tried and how many could decide.
     No value, rate, name or ticker leaves it.
- **The script,** given the copy's path, reads the saved values through the repository's own
  workbook reader (as `rv_book._workbook_rows` does, cached values) and prints counts only:
  - for each of the fifteen headers: whether it was found on each tab's issuer table, and
    over the rows that hold a ticker, how many cells are a value, blank, or each error text
    (Bloomberg's own message, counted by text);
  - the distinct Peer Currency values, the distinct Peer Period End values and the distinct
    Peer Market Date values, each with its count, and whether the date cells are saved as
    date-formatted numbers or as text;
  - for each exchange code (the last word of the ticker after one optional trailing
    ` Equity` is dropped, so `ALDR US Equity` is `US`; always `US`, `LN`, `FP` and `NO`,
    plus the book's own codes): its rows; the rows that meet the whole pass condition (Peer
    Revenue a value and Peer EBITDA a value and a three-capital-letter Peer Currency and a
    Peer Period End, all on that row); and, for diagnosis, the rows where Peer Revenue is a
    value, the rows where Peer EBITDA is a value, the rows with such a currency, the rows
    with a period end, and the rows that read an "Invalid Security" text;
  - how many ticker cells end in ` Equity`;
  - for diagnosis only, for each of the two market fields: among rows whose quote currency
    equals Peer Currency exactly, how many have the overridden cell equal to the plain one
    and how many differ; among rows where the two currencies differ, the same two counts.
    These counts do not decide the market check: a difference does not show which currency
    the answer is in. Step 6 decides it;
  - the D-03 counts: the distinct Public/Private values, and how many Borrower Names have
    more than one ticker or more than one Sub-Group.
- **Answer key:** the spec's "Not verified" items for S1. Each ends as a recorded fact or as
  "not established". No name, ticker or figure from the workbook is written to the findings
  or the repository: counts, currency codes, dates and Bloomberg's error texts only.
- **Passes when** the count of rows meeting the whole pass condition is at least one for each
  of `US`, `LN`, `FP` and `NO`.
- **A standing gap, not a stop:** any other measure whose field does not resolve, and both
  market measures if the market date does not resolve; and each market measure whose own
  check at step 6 is not a pass. S0 freezes each with its reason and the coordinator tells the
  owner.
- **Stop (D-11):** one of the four reference codes has no row meeting the whole pass
  condition, whatever the cause (a measure, the currency or the period end), after one retry:
  a fresh refresh and save, with a field corrected from the terminal's definitions first
  where that is the cause, and the script run again; or the
  Bloomberg licence or the Excel refresh is not available for this workbook. P2 to P5 stop
  until the owner rules.
- **Not established, not a stop:** cells still read a "Requesting Data" text at the save. The
  copy is refreshed and saved again; where a reference code had no qualifying row, that
  refresh is the one retry.
- **Stop (D-03):** if no Public/Private cell reads `Public`, the coordinator reports to the
  owner before P2 is dispatched.
- **Parallel:** S2.
- **Output:** `s1-findings.md` beside the brief, with the script's counts and the owner's
  field notes. The copy stays on the work PC and is not kept by the run.

### S2. Built-in search spike

- **In this approval (D83):** the probe is written, reviewed and run, and its findings are
  recorded. The outcome gates no build slice here. Where the text below says P6 goes on,
  stops or pauses, read it as what the follow-on plan starts from. A stop is still reported
  to the owner as D-10.
- **Owned files:** `.superpowers/sdd/desk-peers/spike/s2_copilot_search_probe.py` and
  its output (gitignored).
- **Declared input:** the Copilot SDK documents the coordinator fetched (Before the first
  dispatch).
- **Agent and reviewer:** `mx-feature` writes the probe. `mx-adversary` reads it before it runs.
- **Who runs it:** the owner, on the work PC. The cloud session has no Copilot seat and the SDK
  is not installed, so it cannot prove any of this. The probe makes a few Copilot requests on the
  owner's seat with one neutral public query that names no issuer. That is the owner's own action
  and the only provider call in this plan.
- **What it establishes,** on the pinned SDK (1.0.28):
  1. the built-in search's tool name, and that the SDK accepts it beside `custom:*`;
  2. that no other built-in is then offered, the built-in fetch included;
  3. whether a search raises a permission request, and of what kind;
  4. that session events carry each search's query and result addresses;
  5. whether a session's tools can be read without a model request;
  6. whether a search is billed, and whether the usage events report it;
  7. what the session reports when the "Copilot can search the web" policy is off;
  8. the ordered event envelopes of one turn in which the model uses the built-in search and
     then a custom tool named `fetch_page` (the probe's own, returning a fixed public text and
     labelled so): every event's type and order, each `assistant.usage`, and the completion
     boundaries. They show whether the search's start arrives in the stream the adapter parses
     and how many model requests the turn makes;
  9. that an `on_pre_tool_use` hook returning `permissionDecision: "deny"` stops a built-in
     search before it is sent: the probe allows one search and denies the next, and records
     the events that follow the deny and how many model requests the continuation makes;
  10. with a neutral canary query, what is left after teardown in the probe's own
      `.copilot-home` folder (set as the adapter sets it, through the client's `home`) and in
      any other place the runtime writes that the probe can find. The places searched are
      listed.
- **Answer key:** the spec's "Not verified" list for S2, each item a recorded fact or "not
  established".
- **Three outcomes:**
  - **Pass.** Items 1, 2 and 4 hold, and a search is either not billed, or billed and reported
    at a price the existing hold covers. Item 8's envelopes also show two things: the existing
    reconciliation (`model/copilot.py` `parse_events`, and the adapter's check that each parsed
    call has a waiting handler) can treat the built-in start as seen by the host and not
    answered by it; and every model request in the exchange can be covered by the hold before
    it is sent. Item 9 shows the deny takes effect before the search is sent, so the hold can
    be sized for N searches and the model requests they cause. P6 goes on.
  - **Stop (D-10).** Item 1, 2 or 4 fails, or item 6 shows a charge the events do not report, or
    item 8 shows the runtime cannot keep that budget boundary, or item 9 shows the host cannot
    deny a search before it is sent. P6
    stops and D-10 goes to the owner. Everything else goes on.
  - **Billed and reported, and the existing hold does not cover it.** P6 pauses until a dated
    addendum to the search ruling freezes the price. A hold example then joins F0b, and P6's owned
    files gain the hold in `model/handoff.py` and `model/pricing.py`. Any change to a pathway's
    cap goes to the owner.
- **Item 10 stops nothing by itself.** If the canary is kept in the exchange's folder, P6
  removes that folder at teardown. If the runtime keeps it anywhere the adapter cannot clear,
  built-in search on private cases goes to the owner before P6 enables it.
- **Parallel:** S1.
- **Output:** `s2-findings.md` beside the brief, with the probe's raw event output: every
  item a recorded fact or "not established", and which of the three outcomes it gives. It is
  a declared input of the follow-on plan, whose search ruling (PR-0b, deferred) carries the
  facts into the repository. The run is noted in `VERIFICATION.md` with its scope at PR-1's
  merge.

### F0. Fixtures and answer keys

- **Agent and reviewer:** `mx-scaffold` writes, as a separate dispatch from every implementer.
  `mx-precise` checks each expected value against the spec's tables and `f0a-frozen.md` by hand.
  The coordinator lands them as the first commits of each PR's branch. They are read-only to
  every later task. A key fails until its slice lands; that is its purpose.
- **Expected values** are copied by hand from the spec and from `f0a-frozen.md`. Nothing is
  produced by running the code under test. `mx-scaffold` designs nothing: a file text, a call
  shape or a value that neither source gives is reported as BLOCKED, not filled in.
- **F0's own gate,** since its keys cannot pass yet:
  - `ruff check` and `ruff format --check` on the key files, and `uv run python
    tools/quality_gate.py`. The gate's strict mypy does not read test files
    (`tools/quality_gate.py`, `mypy_findings`, lines 467 to 471: "tests are typed by convention
    only"), so a key that imports a module not yet written does not fail it.
  - Each Python key imports the code under test inside each test, not at the top of the file.
    The test still fails until its slice lands, but as that one test. An import at the top
    would fail the file at collection, and pytest then stops the whole run it is part of.
  - The web keys are checked with `format:check` and `lint`. One imports `PublicPeers`, which P4
    writes, and the Evidence key uses the source row's book-provenance field, which P4 adds
    to the type; `tsc --noEmit` reads test files (`web/tsconfig.json` includes `src`), so
    `typecheck` fails on those two files until P4 lands. Those failures are expected and no
    other is.
  - Existing tests that read the changed outcome key or a golden request fail from F0a until
    their slice lands (P5b; P4). Each brief names those tests.
- **Data is synthetic and labelled so.** The book rows and the workbook of example 4a carry
  made-up values and Bloomberg's error texts. No real Bloomberg value is kept in the
  repository. No test needs Bloomberg, Excel, LibreOffice or a network. (F0c's recorded SEC
  answer is deferred, D83.)

| Part | When | Files | Examples | Key for |
| :--- | :--- | :--- | :--- | :--- |
| F0a | after S0's freeze | `tests/fixtures/desk_public_peers/`: the synthetic RV book rows with example 4's cells, `Public peers 2026-12-01.md` copied from `f0a-frozen.md`, the canned CP-1C and CP-DR handoffs | 1 to 9, 12 | |
| | | `tests/test_rv_book_peer_columns_answer_key.py` | 4a (the reader: values, blanks, tokens, dates; a tab without the columns; a repeated header; the percent-styled money cell stored `0.25`, beside an existing percentage column read as today) | P2 |
| | | `tests/test_public_peers_selection_answer_key.py` | 1, 2, 3, with example 1's two-tab and ` Equity` cases and example 2's two stale cases | P2 |
| | | `tests/test_public_peers_layout_answer_key.py` | 4 (the file parses to its rows and renders back to its bytes; Alder's description with a pipe, a backslash and a line break: the exact encoded cell and the original text recovered); 7c's file with one cell cut does not parse | P2 |
| | | `tests/test_public_peers_write_answer_key.py` | 4 with its rows-disagree, currency, stale-tab, no-column, network-refused, encoding and percent-style cases; 5; 12 (the backend's book-provenance field, for a used and an unused source; with the run's stored bytes swapped for the replacement file, no field, none of the replacement's row references anywhere under the original hash, and the source issue reported; the same with the bytes removed) | P3 |
| | | `tests/test_public_peers_draft_answer_key.py` | 6, first and second bullets (the two refusals); 6b (review, write, Submit; the refused second write; a name already taken; a name taken between the check and the placement; two writes for different as-of dates interleaved; a different-date carry between the check and the placement, each asserting the refusal and the exact surviving bytes); 7c at the review | P3 |
| | | `web/src/pages/connected/start/PublicPeers.answerKey.test.tsx` | journey 1's labels, default, carried value, stale line and counts | P4 |
| | | `web/src/pages/connected/report/EvidenceSources.bookProvenance.answerKey.test.tsx` | 12 on the published page: the file as a used and as an unused source, beside an existing fetched-source row | P4 |
| | | the 21 files of `web/src/pages/connected/start/requests.golden/`, changed | the peer source value only | P4 |
| | | `tests/test_desk_peers_launch_scope_answer_key.py` | 7: the first bullet, and the last bullet's CP-DR half | P5a |
| | | `tests/test_desk_peers_launch_answer_key.py` | 7: the second, third and fourth bullets with the complete CP-1C instructions of each, and the last bullet's CP-1C half and its "no peer set" item; 7b; 7c at a launch prepared offline; 6, third bullet | P5b |
| | | `tests/test_desk_peers_check_answer_key.py` | 8 with its scale, currency, basis, membership, gap, T4.2, T4.7 and borrower-mark cases, each case's handoff decision, the one wrong figure through the live-style check, a replay and a resume's check, and the held valid file under `user_comps` with a different analyst peer (no rejection) through the same three; 9 | P5b |
| | | `tests/fixtures/run-expectations/outcome-key.json`, changed | the `cp1c-no-peer-source` item only | P5b |
| F0b (deferred, D83) | after S2 passes and PR-0b lands | `tests/model/test_builtin_search_answer_key.py`, `web/src/pages/connected/start/ReviewSheet.builtinSearch.answerKey.test.tsx`, and S2 item 8's ordered envelopes as a fixture under `tests/fixtures/desk_public_peers/`, copied from the probe's output | 11 | P6 |
| F0c (deferred, D83) | with PR-3 | one recorded SEC company-concept answer, the canned peers file with the gap, `tests/test_desk_peers_fallback_answer_key.py` | 10 | P7 |

For the outcome key and the golden requests, `mx-precise` checks that only the peer source value
moved in each golden request, and only the `cp1c-no-peer-source` item in the outcome key. P4 and
P5b do not edit them.

### P2. The reader's columns, selection, the file's layout, the new peer source value (C1, C2, C-03, C-05)

- **Owned files:**
  - `src/deploy_workflow/rv_book.py` (the twelve optional headers of spec C2, "What the reader
    takes": read when present, never required, never part of the header test; a repeated one
    not read, with a note; the nine measure cells through a peer-money path that takes the
    saved numeric text straight to `Decimal` and never through `percent_text`, the existing
    percentage columns untouched) and the reader's existing test file or files, which the brief
    names;
  - new `src/deploy_workflow/public_peers.py` (the layout: render and parse, with the cell
    encoding S0 froze and its reverse; the reserved
    name; the one function that says whether a named file is the peers file, an ordinary
    document, or a reserved name that does not parse);
  - new `src/deploy_workflow/run_start/public_peers.py` (selection; exactly one tab for the
    issuer, and that tab's own `rows_read_at` and stale mark carried out, the mark as the
    port hands it over and never worked out again here);
  - `.importlinter` (one name in the bottom layer);
  - `src/deploy_vii/context.py` (`desk_public`; typed peers refused under it);
  - `src/deploy_workflow/owners/cp1c.py` (the `PUBLIC_GAPS` entry only);
  - new `tests/test_public_peers_layout.py`, `tests/test_public_peers_selection.py`; additions to
    `tests/test_deploy_vii_context.py`; new `tests/test_cp1c_public_gaps.py`, which pins the
    `PUBLIC_GAPS` entry (no test names `PUBLIC_GAPS` at the base).
- **Not owned:** `react_frontend/market.py` (P3's). The store keeps a row's cells by name
  (spec finding 2), so P2 expects no change there; if a store test refuses the new cells, P2
  reports it.
- **Agent and reviewers:** `mx-feature`; `mx-precise`; `mx-adversary` on the reader change
  only (a blank or an error token never read as a number; the stored text never through a
  float; a percentage style never scaling a money cell; every tab without the columns reading
  as before).
- **Answer key:** `tests/test_rv_book_peer_columns_answer_key.py`,
  `tests/test_public_peers_selection_answer_key.py`,
  `tests/test_public_peers_layout_answer_key.py`.
- **Needs:** S0 frozen, F0a, and S1's count showing at least one Public/Private cell that reads
  `Public` (else the coordinator reports to the owner first, D-03).
- **Parallel:** none inside the peer build. P3 continues one of its files.
- **Stop:** D-11. Also stop and report if the reader's other consumers (the brief's list) need
  a change to accept rows with the new cells.
- **Tests:** the three keys and the new files, the reader's existing tests,
  `tests/test_market_desk.py` (read, not edited: the stored book still round-trips),
  `tests/test_deploy_vii_context.py`, `tests/test_rv_matching.py`, `tests/test_quality_gate.py`.
- **Browser:** none; nothing is visible yet.

### P3. The write, the API, the draft checks and Evidence (C2, C3's API, C-01, C-11, C-13)

- **First step, before any edit.** Read in `run_start/submissions.py` what the approval
  digest covers. The spec relies on it covering each document's bytes, the issuer and the
  as-of date (spec C2, "The approval binds the file"). If it does not, stop and report: the
  coordinator takes the gap to the owner, and P3 builds no binding of its own.
- **Owned files:**
  - `src/deploy_workflow/run_start/public_peers.py` (continued from P2: the figure rows by
    the seven rules of spec C2, a peer with several rows, the gaps, and the write);
  - `src/deploy_workflow/run_start/service.py` (three routes; the port for the stored book,
    which gives each tab's rows with their cells, its `rows_read_at` and the mark
    `market.tab_stale` gives for it);
  - `src/deploy_workflow/run_start/submissions.py` (the peers file placed through `add_file`
    in a placement mode of its own in `_place`, line 572 at the base: inside the one `_LOCK`
    section it refuses when the draft holds any file under a reserved name, then renames;
    ordinary uploads and carries keep their semantics; the write refused while the draft holds a file under
    a reserved name; in `_summarise`, the refusals for another as-of date, another issuer, a
    reserved name that does not parse and a second reserved name; the review's line for the
    file);
  - `react_frontend/__init__.py` and `react_frontend/market.py` (handing the stored book to the
    service);
  - new `proof/public_peers.py` (PL-8);
  - `src/deploy_workflow/credit_os/evidence.py` (the book's provenance under the peers file,
    read from the file by the one parser and carried on the source row as its own optional
    field, not as `origin`, for a used and an unused source; example 12's backend payload).
    The field is built only from verified bytes (DP9-02): the run's stored bytes for that
    source are read once into one buffer, the buffer's SHA-256 is compared with the hash
    `workflow.json` pins for the source row, and only if they are equal is that same buffer
    parsed. The file is not opened a second time between the hash and the parse. Bytes that
    are absent, unreadable or of another hash, and a pin that holds no hash, give a source
    row with no book-provenance field and one line in Evidence's `issues`, in the words S0
    froze (item (h)), naming the file by its name in the run and no server path; the row's
    other members are as today. Verified bytes that do not parse give the same: no field
    and a reported issue. No exception is swallowed without its issue line. P3's brief names
    where the run holds those bytes (publication reads `<folder>/inputs/<digest>`,
    `react_frontend/sources.py` `_source`, line 95; `fetched_origins` checks the drop
    folder); P3 reads which copy Evidence is to use before it edits and reports if the two
    disagree. `react_frontend/sources.py` is not owned and not changed;
  - new `tests/test_run_start_public_peers.py`; additions to `tests/test_run_start_service.py`,
    `tests/test_run_start_submissions.py`, `tests/test_market_desk.py`, and Evidence's
    existing test file, which the brief names.
- **No longer owned (revision 8):** `public_origin.py`, `run_start/public_sources.py`,
  `inbox/scheduler.py`, `inbox/runs.py`. Nothing is fetched, no record or answer is written,
  and the queued record gains no field.
- **What is left of "other writers on the draft".** The write is one local step with no
  wait in it. It takes no lock but the upload lock, inside `_place`. Any reserved name taken
  by an upload, a carry or another peers write between the write's check and its placement
  refuses the write and leaves the other file as it was; nothing of the peers file is left
  behind. The interleavings in the key are deterministic: the key holds the second writer at
  the point S0's call shape names; no test spawns threads in a loop or waits on a timer.
- **Agent and reviewers:** `mx-feature`; `mx-precise`, then `mx-adversary` (missing against
  zero; the cell's text written exactly; the order of the seven rules; rows that disagree; a
  date after the as-of date; a stale tab; that the write makes no outside request; the
  placement mode's check and rename in one lock section, and ordinary uploads unchanged; the
  routes' access; what a file under a reserved name can make the review say).
- **Answer key:** `tests/test_public_peers_write_answer_key.py`,
  `tests/test_public_peers_draft_answer_key.py`.
- **Needs:** P2.
- **Parallel:** none. It holds `submissions.py`, which P5b needs next, and
  `react_frontend/__init__.py`, which reads the template P5a changes.
- **Stop:** D-11; the first step's stop above.
- **Tests:** the two keys, the new file and the files added to.
- **Browser:** proved with P4, on the page that calls it.

### P4. The start page (C3)

- **Owned files** (web only, under `web/src/pages/connected/`):
  - `start/valuation.ts`, `start/ValuationFields.tsx`, `start/contextSummary.ts`, `start/plain.ts`;
  - new `start/PublicPeers.tsx` and `start/publicPeersModel.ts`, adapted from the public-filings
    panel; `start/DocumentsStep.tsx`;
  - `start/ReviewSheet.tsx` and `start/ReviewStep.tsx` (the file line only);
  - `api.ts` (the three calls; the source row's optional book-provenance field) and
    `publishedReport.ts` where it reads that row;
  - `report/EvidenceSources.tsx` (the book's provenance drawn from that field, for used and
    unused sources; `FetchedOrigin` and its two views unchanged) and its tests
    `report/EvidenceSources.test.tsx`;
  - `start/goldenFixtures.ts`, and the tests that pin
    `cp_dr_public`: `start/valuation.test.ts`, `start/plain.test.ts`,
    `start/everythingSent.test.tsx`, `start/StartRun.basicAdvanced.test.tsx`,
    `ConnectedApp.options.test.tsx`;
  - new tests beside the new files.
- **Not owned:** `start/requests.golden/*` (F0a landed them; read-only) and
  `ConnectedApp.sheet.test.tsx` (P5a's). A change P4 needs in either is reported, not made.
- **Agent and reviewer:** `mx-feature`; `mx-precise`. No `mx-adversary`: this is page code.
- **Answer key:** `start/PublicPeers.answerKey.test.tsx`,
  `report/EvidenceSources.bookProvenance.answerKey.test.tsx` and the golden requests as F0a landed
  them.
- **Needs:** P3 (the routes; the payload's book-provenance field).
- **Parallel:** none. P5 follows P4 (coordinator's ruling, revision 5: both are `mx-feature`,
  and the ledger binding wants a distinct agent type for each attempt running at once). They
  still share no file: P4 holds no
  golden request and no copy of the template, and the only web file P5 holds is
  `ConnectedApp.sheet.test.tsx`.
- **Stop:** D-11.
- **Tests:** the key, the new tests and the pinned tests above, with `vitest run <files>`.
- **Browser and Impeccable:** journeys 1 and 2 (the file line, the as-of refusal, the issuer
  refusal), at 1440, 1280 and 1024 px, on the candidate served by `proof/public_peers.py`. The
  design follows `DESIGN.md`: desktop only, blue accent.

### P5. The launcher: research stops discovering peers; Peer benchmark reads the file (C4, C5, C-11)

Two tasks, in this order, one builder at a time. P5a starts only after P3 and P4 have returned.

- **P5a (C4).** Owned files:
  - `src/deploy_workflow/owners/cpos_launch_prompts.py` and `owners/cpos_launch.py` (the three
    blocks and their wiring);
  - `src/deploy_workflow/model/handoff.py` (`require_peers`, the plan tool's peer fields);
  - `src/deploy_workflow/research/plan.py` (`peer_targets`, `is_peer_discovery`);
  - `src/deploy_workflow/research/weblookup.py` (the TDR.7 checks, only if D-08 removes them);
  - `docs/reuse/selected-methods/CPOS_REGISTER_SCOPE.md`, `docs/reuse/selected-methods/manifest.json`,
    `METHODOLOGY-REVIEW.md` (the hash and the dated entry);
  - `cases/context/research-minimal.json`; `proof/handoffs/CP-DR.md`, `proof/test_launcher.py`;
  - `web/src/pages/connected/ConnectedApp.sheet.test.tsx` (lines 93 to 115 are a hand copy of
    the template; it changes with the original);
  - the test-side changes the template's other consumers need. Before P5a is dispatched the
    coordinator lists every file that reads `cases/context/research-minimal.json` in the brief.
    At the base they include `react_frontend/__init__.py` (line 436, P3's source, not edited by
    P5a), `tests/inbox_fixtures.py`, `tests/test_react_frontend.py`,
    `tests/test_pathway_tiers.py` and `tests/test_context_module_options.py`. A consumer that
    needs a source change, not a test change, is reported, not edited;
  - tests: `tests/test_cpos_launch.py`, `tests/test_cpdr_peer_pack_valuation.py` (rewritten to
    what remains, or removed with the reason in the report), `tests/test_cpdr_two_pass.py`,
    `tests/test_cpos_register_scope.py`, `tests/test_web_lookup_tools.py`,
    `tests/test_method_scripts_rest.py`, `tests/test_methodology_selection.py`.
- **P5b (C5, C-11).** Owned files:
  - `src/deploy_workflow/owners/cpos_launch.py` and, for the two override texts,
    `owners/cpos_launch_prompts.py` (finding the peers file among the pinned sources by the
    one function of `deploy_workflow/public_peers.py`; the launch refused in words for a
    reserved name that does not parse, a second one, or a file for another issuer or as-of
    date, whatever the peer source; the name and hash in the request; Peer benchmark's
    instructions for a held file and for none, and the `public-peers` check entry, only when
    the peer source is `desk_public` and CP-1C is selected, so a valid held file under
    `user_list` or `user_comps` changes no instruction and rejects no analyst peer). `prepare` takes nothing new, and neither of its call sites in
    `run_start/submissions.py` changes;
  - the peers wiring, resolved once from the pinned inputs by one function: in
    `src/deploy_workflow/owners/cpos.py` (the request's peers file on `HandoffPlan`, line 118
    at the base; the entry given to `_retain_method_checks`), in `owners/cpos_launch.py`
    (`checker`'s call to the method checks) and in `run_start/submissions.py` (the task a
    resume rebuilds, `_module_task_inputs` at line 2025 and the `HandoffTask` after it). The
    entry is not added as a module handoff;
  - `src/deploy_workflow/model/handoff.py` (the `public-peers` entry given to the check);
  - `src/deploy_workflow/method_scripts_cp1c.py` (membership across T4.1, T4.2, T4.3 to T4.5
    and T4.8, the registers `BENCHMARKS` and `_find_series` read less T4.9, and T4.7's rows for
    a public-peer metric; the borrower exception on the pinned issuer only, not
    `_is_borrower`'s "contains borrower" half; T4.2's raw peer figures checked; the match on
    peer, measure, basis, currency and exact period end; `Decimal` across declared scales; two
    candidates `disagreed`, the status that sends the handoff back, never `not checked`; a
    figure for a gap or for no row disagrees),
    `src/deploy_workflow/credit_snapshot.py`,
    `src/deploy_workflow/run_expectations.py`;
  - `proof/handoffs/CP-1C.md` if the lead's proof needs it;
  - tests: `tests/test_method_scripts_cp1c.py`, `tests/test_credit_snapshot.py` and its
    fixtures, `tests/test_run_expectations_words.py`, `tests/test_run_expectations_documents.py`,
    `tests/test_cpos_launch.py`, `tests/test_coverage_peers.py`,
    `tests/test_run_start_submissions.py` (a resume of a run that holds a peers file).
- **No longer owned by P5b (revision 8):** `inbox/runs.py`, the `--origins` argument, the
  fingerprint, the resume digest and both `prepare` call sites.
- **Not owned by P5b:** `tests/fixtures/run-expectations/outcome-key.json` (F0a landed it;
  read-only); `deploy_workflow/public_peers.py` (P2's; a change P5b needs there is reported).
- **Agent and reviewers:** `mx-feature` for each task; `mx-precise` for each; for P5b also
  `mx-adversary` (a file recognised by its name among the pinned sources, the hash match, a
  figure compared with a stated scale, a gap never read as a figure).
- **Answer key:** P5a: `tests/test_desk_peers_launch_scope_answer_key.py`. P5b:
  `tests/test_desk_peers_launch_answer_key.py`, `tests/test_desk_peers_check_answer_key.py` and
  the outcome key as F0a landed it.
- **Needs:** P3 and P4 for both; PL-9 for both: PR #346 on `main`, and `main` merged into the
  run branch, before P5a is dispatched.
- **Parallel:** none (see P4).
- **Stop:** D-11.
- **Tests:** the three keys and the files above, in runs of a few files each so every run ends
  within `timeout 300`; for P5a also `npm --prefix web exec -- vitest run` on
  `ConnectedApp.sheet.test.tsx`.
- **Browser and Impeccable:** journey 2's "no peer set" item, journey 3 (Peer benchmark lead and
  its trace drawer) and journey 5 (Credit Snapshot preview), on a canned run built from the F0
  handoffs. Journey 4 (Evidence, example 12) is proved here too, on a run that holds the file.

### P6. Search through Copilot's built-in tool (C7): deferred (D83)

**Deferred to the follow-on plan (D83); not approved for build.** The block is kept as that
plan's starting point, to be read with DP6-02 to DP6-05 ("Carried to the follow-on plan"). No
brief is written from it under this approval.

- **Owned files:**
  - `src/deploy_workflow/model/copilot_adapter.py` (the session's tools, the one permission kind
    if S2 found one, the search events; a flagged query's hash in place of its text in the
    stored raw reply and the normalized response; the `on_pre_tool_use` hook that denies a
    built-in search after the N-th in one exchange; the exchange's `.copilot-home` folder
    removed at teardown if S2 item 10 found the query kept there);
  - `src/deploy_workflow/model/copilot.py` (`parse_events`: a built-in search's start is seen by
    the host and not a call it must answer; whatever accounting S2's envelopes require so every
    model request is covered by a hold before it is sent, the hold sized for N searches and
    the model requests they can cause);
  - `src/deploy_workflow/model/handoff.py` (the project's `web_search` tool removed; discovered
    addresses, the depth count and the after-the-fact screen fed from events; instruction text);
  - `src/deploy_workflow/research/websearch.py` (removed) and `research/plan.py`,
    `research/weblookup.py` where they name it; in `research/plan.py` also the depth state's
    shape (`depth_state.json` stores every query's text today): a flagged query is kept as its
    hash and its bear-case result;
  - `src/deploy_workflow/owners/cpos.py`, `owners/cpos_launch.py` (the Web line),
    `owners/cpos_launch_prompts.py` (the two-pass wording);
  - `src/deploy_workflow/run_start/submissions.py` (the review's search text; the search state
    the review showed, covered by the approval digest and a resume's);
  - `src/deploy_workflow/inbox/runs.py` and `inbox/scheduler.py` (that state's field on the
    queued record, stored at Submit, and the launch argument that keeps built-in search off
    for a run queued as unavailable), after P3 and P5b;
  - web: `start/ReviewSheet.tsx`, `start/ReviewSheet.hostSearch.test.tsx`,
    `start/ReviewStep.test.tsx`, `api.ts`, `ConnectedApp.support.tsx`, `runProgressParts.tsx`,
    `start/customFixtures.ts`, `start/goldenFixtures.ts`, `ConnectedApp.test.tsx`,
    `runResume.test.tsx`;
  - `docs/work-pc/WORK-PC-INIT-AND-VALIDATION-PROMPT.md` (it names the retired variables);
  - tests: `tests/model/test_copilot_adapter.py`, `tests/model/test_copilot_parse.py`,
    `tests/test_cpdr_websearch.py` (removed with
    its subject), `tests/test_web_search_scope.py`, `tests/test_cpdr_two_pass.py`,
    `tests/test_cpdr_open_fetch_pdf.py`, `tests/test_handoff_loop.py`,
    `tests/test_run_start_submissions.py`, `tests/test_cpos_launch.py`,
    `tests/test_cpos_parallel.py`, `tests/test_credit_screening_pathway.py`,
    `tests/test_citation_markers.py`, `tests/model/test_gate.py`, `tests/test_inbox_runs.py`,
    `tests/test_inbox_scheduler.py`.
- **Not touched:** OpenAI's hosted search (`web_search_run`, `model/turn.py`, `model/providers.py`,
  `model/pricing.py`) and the redaction entry for the retired key. One exception: if S2 ends
  "billed and reported", the owned files gain the hold in `model/handoff.py` (the search hold is
  OpenAI's only today) and `model/pricing.py`, as the search ruling's addendum freezes them.
- **Agent and reviewers:** `mx-feature`; `mx-precise`; `mx-adversary` (what a query can carry,
  which tools a session offers, the permission handler); `mx-invariants` (a page fetch that
  arrives before the search event that found its address; the depth count across a resumed
  attempt).
- **Answer key:** `tests/model/test_builtin_search_answer_key.py`,
  `start/ReviewSheet.builtinSearch.answerKey.test.tsx`.
- **Needs:** S2 passed and its facts in the ruling (PR-0b landed); the Copilot SDK documents as
  a declared input; F0b; P5 (shared files), except on the D-09 path, where P6 is built on
  `main` without it (Order, step 5). After "billed and reported": the search ruling's
  addendum and F0b's hold example as well.
- **Parallel:** none. It shares files with P3, P4, P5 and P7.
- **Stop:** D-10, which includes a model request the hold cannot cover before it is sent and a
  bound N that cannot be enforced before the exchange is dispatched. Also
  stop and report if any test shows a second built-in tool offered. If S2 item 10 found a
  query kept where the adapter cannot clear it, built-in search on private cases is not
  enabled until the owner rules.
- **Tests:** the keys and the files above, in runs of a few files each.
- **Browser and Impeccable:** journey 2's search text, for a public and a private case, and the
  "search unavailable" line.

### P7. Filling figures the book does not have (C6; D-07): deferred (D83)

**Deferred to the follow-on plan (D83); not approved for build.** The block is kept as that
plan's starting point, to be read with DP6-06 and DP6-07 ("Carried to the follow-on plan"). No
brief is written from it under this approval.

- **Owned files:**
  - `src/deploy_workflow/owners/cpos_launch.py` and `owners/cpos_launch_prompts.py` (the gap rows
    read from the file; the instruction naming peers and measures);
  - `src/deploy_workflow/research/weblookup.py` (a TDR.6 row that was not asked for is sent back;
    a fallback row with no cited retained page is sent back; the row's peer, measure, amount,
    currency, scale and period checked against the quote or the SEC fact; a flow measure's
    period start and end checked against the quote or the fact's own `start` and `end`, and a
    flow row with no start sent back; the filing-date cutoff for an SEC company-concept fact);
  - `src/deploy_workflow/model/handoff.py` (passing what was asked to that check; the same
    accepted rows in live validation and in replay);
  - `src/deploy_workflow/method_scripts_cp1c.py` (the accepted located figures read beside the
    file's, and no others; each operand carries its start and end, and a fiscal-year claim is
    resolved only by a fact that spans a fiscal year, by S0's constant);
  - `src/deploy_workflow/run_start/submissions.py` and web `start/ReviewSheet.tsx` (the sentence
    when search is not available: non-US figures stay gaps). No case-host field is added, and
    `inbox/runs.py` is read by the key and not edited;
  - tests: `tests/test_web_lookup_tools.py`, `tests/test_method_scripts_cp1c.py`,
    `tests/test_cpos_launch.py`, `tests/test_run_start_submissions.py`, the review's web test.
- **Agent and reviewers:** `mx-feature`; `mx-precise`; `mx-adversary` (a figure typed by a model
  into a table Peer benchmark reads: the quote rule, the not-asked-for rule, the missing
  citation, the fact's filing date, missing against zero).
- **Answer key:** `tests/test_desk_peers_fallback_answer_key.py`.
- **Needs:** P5; P6 merged or stopped at D-10. D-07 is decided as recommended, so this block
  stands.
- **Parallel:** none.
- **Stop:** D-09. D-10 does not stop it.
- **Tests:** the key and the files above.
- **Browser and Impeccable:** journey 2's non-US fallback line; journey 3 again on a canned run
  whose Peer benchmark handoff uses one located figure, the drawer naming the retained page.

## Order, parallel work and pull requests

1. Approval of this spec and plan pair, on a new card with revision 10's digests. Steps 3's
   PR-0b, 5 and 6 below are deferred (D83) and are not part of the approval.
2. S0's first sitting is done. S1's field-check script and S2's probe are written and
   reviewed, then run on the work PC (S1 beside S2). S0's second sitting follows S1, with
   `f0a-frozen.md`.
3. **PR-0, documents only:** the spec, this plan, the peer ruling, the eight dated notes that
   are not about search, and the `docs/TODO.md` item. Merged on the owner's instruction; it is
   the approval of the rules.
   - **PR-0b, documents only (deferred, D83):** the search ruling,
     `docs/rulings/2026-12-03-copilot-builtin-search.md`, and the dated note on
     `2026-11-29-cpdr-host-web-search-and-pdf.md`. It is its own document and links to nothing
     PR-0 adds. It is not written under this approval.
4. **PR-1, "Desk public peers":** F0a, then P2, then P3, then P4, then P5 (P5a before P5b).
   - **Base.** `main`, after PR-0 has merged. If PR-0 is still waiting, PR-1's branch is cut
     from the run branch and stacked on PR-0.
   - **PL-9.** P5 waits for PR #346 on `main`. F0a, P2, P3 and P4 do not.
   - **Size.** It may pass the 800-changed-line guide. The project's gate has no line cap. The
     PR body states the exception and PL-2's reason if it does.
5. **PR-2, "Built-in search" (deferred, D83):** F0b, then P6.
6. **PR-3, "Missing figures" (deferred, D83):** F0c, then P7.
7. After PR-1 merges: the next weekly full suite's result is read.

What may run at the same time: S1 with S2; a reviewer beside the next builder. No two builders
of the peer build run together: P4 and P5 are in sequence (coordinator's ruling, revision 5).
P5a does not start beside P3: its change to the start form's
template moves tests P3 runs. Everything else is ordered by these shared files:

| File | Slices, in order |
| :--- | :--- |
| `run_start/public_peers.py` | P2, P3 |
| `run_start/submissions.py`, `tests/test_run_start_submissions.py` | P3, P5b |
| `owners/cpos_launch.py`, `owners/cpos_launch_prompts.py`, `model/handoff.py`, `tests/test_cpos_launch.py` | P5a, P5b |
| `react_frontend/__init__.py` (reads the template), `cases/context/research-minimal.json` | P3, P5a |
| `tests/test_deploy_vii_context.py` (reads the template) | P2, P5a |
| `tests/test_market_desk.py` | P2 (run only), P3 |
| `start/requests.golden/*`, `tests/fixtures/run-expectations/outcome-key.json` | F0a only |

Revision 8: `inbox/runs.py` and `inbox/scheduler.py` leave the table (no slice of this approval
edits them). `deploy_workflow/public_peers.py` is P2's alone; P3 and P5b use it and report a
needed change. The table shows the approved slices only; revision 6's table, in this file's
history, is where the follow-on plan finds the files P6 and P7 share with these slices.

No slice is its own sub-session: each shares a file with another or needs its result, so the
coordinator dispatches every one as a task.

## Finish, for each code pull request, in this order

1. **Quality gate:** `uv run python tools/quality_gate.py` on the branch, and the web gates when
   web files changed.
2. **The coordinator runs** `confidence-review`, `rewrite-tournament` and
   `/sweep refactoring discover changed-update` on the branch diff. Fixes go to `mx-feature`.
3. **Browser and Impeccable proof** of the journeys named for the PR's slices: the application
   running in a real browser on the candidate revision, at 1440, 1280 and 1024 px, each visible
   value checked against the spec's examples, the rendered state critiqued with Impeccable. The
   record names the browser and version, viewport, route, fixture, expected and seen result, the
   candidate and base revisions, and a mark that shows the browser served the candidate.
4. **Fidelity check,** recorded in `VERIFICATION.md` with its scope: the stored file against the
   F0 book rows (PR-1); the Peer benchmark lead and the Snapshot cells against the handoff
   (PR-1). The checks for PR-2 and PR-3 are the follow-on plan's.
   - **4a. PR-1 only, the web copy and the template agree:** the template in
     `ConnectedApp.sheet.test.tsx` is compared, field by field, with
     `cases/context/research-minimal.json` on the integrated candidate. A difference is a
     finding.
   - **4b. PR-1 only, the first write from the maintained workbook (PL-10):** before PR-1
     merges, one owner-watched write for an issuer of the owner's choice, on the candidate in
     the live application on the work PC, after TODO item 28 is done. The owner compares
     three written figures, their currency and their period end with the workbook's cells by
     eye. No model is called. It is recorded in `VERIFICATION.md` with its scope. If the
     maintained workbook does not yet hold the columns, the step is not done: PR-1 is built,
     not complete, and merges only on the owner's word that says so.
   - **4c. Cross-vendor code inspection (xloop):** Codex inspects the PR diff, because Claude
     built it. Its attempt is recorded in the ledger. A High or Medium finding is fixed under
     the fix-round rules before step 5. It comes before the pre-merge review, not instead of it.
5. **Pre-merge review:** `mx-architect` on the PR diff, running `adversarial-reviewer` where the
   skill exists, else reviewing for correctness, security and requirement gaps, with CRITICAL,
   WARNING and NOTE read as High, Medium and Low.
6. **`/code-review` on the PR,** without waiting for the owner. It adds no round: only a High or
   Medium finding is acted on.
7. **`/security-review` on the PR.** PR-1 touches sensitive code (money figures read and
   compared, three new routes, a file recognised by its name, the draft's placement). It adds
   no round either.
8. **The PR body** carries the scoped pre-merge checklist, derived from the diff and verified
   against the current target head, and a `Not verified:` line. A stacked PR carries its
   checklist to the candidate that lands on `main`.
9. **Ledger lines.** At merge the coordinator writes each task's
   `agent=<name> fix-rounds=<n> gates-first-pass=<y|n|n/a>` line into `VERIFICATION.md`, one entry
   per PR, trimming the oldest entries to stay under 1,000 lines (it is at 962). A PR without
   its tasks' lines is not ready. A line above three fix rounds goes to the owner.
10. **Merge** on the owner's instruction, naming the PR, the candidate and the base. A moved base
    or head means the affected checks are run again.

Where a skill is absent (a cloud session has no `confidence-review`, `rewrite-tournament`,
`/sweep`, `adversarial-reviewer` or Impeccable), that step is skipped and named in the PR body's
`Not verified:` line. Missing browser or Impeccable evidence leaves the PR's completion pending:
the coordinator asks the owner for a session that has them. It is not replaced by a unit test.

PR-0 is documents only. It skips steps 2 to 5, 4a to 4c included; one `mx-feature` review is
its review, and `/code-review` adds no round. (PR-0b: deferred, D83.)

## Ceiling proposed for approval

For the approved parts only (D83).

- **Time:** the ceiling and the backstop are not changed by this revision. The ceiling is 10
  working days, approved on the 2026-12-03 card (as the coordinator states it). The backstop is
  23 December 2026, 18:00 GMT: at whichever comes first the coordinator stops dispatching and
  reports. Waiting for the owner is not counted (answers, the two spike runs on the work PC,
  the workbook's columns, PR #346, merges). One attempt runs for at most three hours.

  | Part | Working days |
  | :--- | ---: |
  | S0's second sitting and its freeze, the S1 script and the S2 probe and their runs, F0a | 1.75 |
  | P2 and P3 with their reviews | 2.5 |
  | P4, then P5 (P5a, then P5b) | 3.25 |
  | PR-1 finish, with the Codex code inspection and the first write on the work PC | 1.25 |
  | Allowance for fix rounds | 0.5 |
  | Total | 9.25 |

  Revision 10 changes no figure. DP9-01 changes the owner's step 6 on the work PC, which is
  waiting and not counted; the S1 script is as revision 9 had it. DP9-02 adds one hash
  comparison to P3's Evidence change and two cases to one F0a key, taken inside the quarter
  days revision 9 already added to P3 and to F0a for the provenance field. That is a
  judgement, not a measurement; the margin stays 0.75.

  Timed again at revision 9, from revision 8's figures:

  - **S0, the probes, F0a: 1.75, from 1.5.** The freeze gains item (g); the S1 script gains a
    column and the per-code count; F0a gains one web key and about ten cases (+0.25). The
    owner's step 6 on the work PC is waiting, not counted.
  - **P2 and P3: 2.5, from 2.0.** P2 gains the peer-money path and the encoding (+0.25). P3
    gains the placement mode with its two interleavings and the provenance field (+0.25).
  - **P4, then P5: 3.25, from 2.75.** P4 gains the Evidence renderer and its key (+0.25). P5b
    gains the mode rule and its case three ways (+0.25).
  - **PR-1 finish: 1.25, unchanged. Fix rounds: 0.5, unchanged.** No reviewer was added.

  The parts sum to 9.25 working days: inside the 10-day ceiling by 0.75, and inside the
  backstop. The figure was not fitted to the ceiling. The margin is less than one more
  revision of this size would use.

  Revision 8's timing (history), from revision 7's figures for the same parts:

  - **S0, the probes, F0a: 1.5, from 1.75.** The S1 script reads one saved file and has no
    request to pin; S0's second sitting is a rewrite of the ruling and four notes, which
    takes back part of that. S2 still runs all ten items.
  - **P2 and P3: 2.0, from 2.75.** P2 gains the reader's columns and a second reviewer for
    them (+0.25). P3 loses the fetch, the record and its answers, the publication under two
    locks, the fingerprint, four files and the `mx-invariants` review (−1.0).
  - **P4, then P5: 2.75, from 3.5.** P4 is unchanged. P5b loses the `--origins` carrier, the
    fingerprint, the verified reading of a record, the resume digest and the `mx-invariants`
    review (−0.75).
  - **PR-1 finish: 1.25, unchanged.** The steps are the same; the first write replaces the
    first live fetch.
  - **Fix rounds: 0.5, from 0.75.** No slice has three reviewers now.

  Revision 8's parts summed to 8 working days. The backstop date leaves 14 working days after 3 December.

- **Workers:** at most three at once, of which at most two are builders. A Codex attempt
  counts as one of the three.
- **Routes:** the `mx-*` agents above on the Claude subscription, with Fable only for
  `mx-architect`, at high effort. If Fable capacity is exhausted, `mx-architect` runs on Opus
  at xhigh effort and the report says so. Codex runs `gpt-6.2-astra` at medium effort, for
  any xloop review and for the code inspection of PR-1, through the owner's subscription
  command-line client (owner, 2026-12-03). Gemini's review is skipped by the owner (D75
  follow-up, 2026-12-03).
- **Money:** USD 0 metered, the Codex attempts included. No paid run. The build calls no
  model provider and makes no outside request for peer figures. The owner's own actions on
  the work PC are: S1's refresh of a copy of the workbook in Excel under the desk's Bloomberg
  licence, S2's few Copilot requests on the owner's seat, and the first write at PR-1's
  finish.
- **Merge:** the owner, per PR.

## Carried to the follow-on plan

Codex's round 3 (on revision 6) raised seven findings. DP6-01 is applied above. The other six
are about search and the fallback, which D83 defers. They are recorded here as Codex wrote
them, one line each, and are not applied: the follow-on plan starts from them. Their cited
code was not read for this revision. Record:
`~/.agents/xloop-runs/desk-peers-plan-r3-codex/claudex-4_z9_gdm/result.json`.

- **DP6-02** (High; S2 item 9, P6). One denied search does not bound the model requests that
  follow: the model can ask again after each denial. Needed: a hard bound on every model
  request in the exchange, repeated denials included, a boundary case where the model tries
  again after the first denial, and D-10 if the host can neither stop nor reserve for them.
- **DP6-03** (High; `owners/cpos_launch.py:1928`). One Copilot search reservation rule for
  preparation, custom and resume budgeting, overlap admission and dispatch, applied whenever
  search may run, also when the tool is free. Needed: a case with no tool fee and a billed
  continuation that crosses the old approved hold.
- **DP6-04** (High; `inbox/scheduler.py:1003`). A run queued before P6 lands has no search
  state. Needed: a missing state read as a legacy approval that cannot enable built-in search
  (launch with search off, or a new review), and a case with such a queued private run.
- **DP6-05** (Medium; `model/copilot_adapter.py:1102`, `inbox/scheduler.py:96`). A child the
  scheduler kills skips the adapter's teardown and can leave a query on disk. Needed: the
  canary proved on an interrupted exchange, and left state cleared on recovery, or private
  search kept with the owner.
- **DP6-06** (High; spec C6). The fact's filing date is checked against the as-of date, but
  Research runs to `effective_cutoff(as_of, run.cutoff)`. Needed: the check against that
  cutoff, live and on retained answers, and a case with a filing between the two dates.
- **DP6-07** (High; spec C6). A year-long span does not make a fact fiscal-year: a rolling
  twelve months spans a year too. Needed: evidence of the fiscal-year basis before a
  fiscal-year claim is resolved, and a year-long rolling observation that stays trailing
  twelve months or leaves the claim a gap.

DP6-02 and DP6-05 ask S2 for facts its ten items do not gather (a second search after a
denial; the canary after an interrupted exchange). S2 runs under this approval. If its brief
does not add them, the follow-on plan needs a second owner run of the probe. That is the
coordinator's choice when it writes the S2 brief; this revision does not change S2's items.

## Decisions this plan makes (redirect by ID)

- **PL-1 Slices.** The reader's columns, C1 and the layout are P2; C2's write and the API are
  P3; C3 is P4; C4 and C5 are P5; C7 is P6; C6 is P7 (both deferred, D83). There is no P1.
- **PL-2 One PR for P2 to P5.** The page's new default and the launcher that reads the file land
  together, so `main` never offers a peer source no module reads.
- **PL-3 Search after the launcher slice.** Deferred with P6 (D83): the order is the follow-on
  plan's.
- **PL-4 Probes are not shipped.** They live in the gitignored brief folder with their outputs.
- **PL-5 Answer keys** are written by `mx-scaffold` from the spec's tables and S0's
  `f0a-frozen.md`, and landed by the coordinator, so no implementer writes its own expected
  values and `mx-scaffold` designs none.
- **PL-6 (withdrawn, spec C-11).** No `--origins` carrier is built by this plan.
- **PL-7 One `VERIFICATION.md` entry per PR,** written at merge.
- **PL-8 Browser proof of the write** uses `proof/public_peers.py`. It builds the synthetic
  workbook of example 4a in a temporary folder, by the helper the reader's tests use, points a
  desk at it through the desk's own settings and read, and serves the live application. The
  figures on the page therefore come through the real reader, store and port. Production
  code gets no test switch and no `Wiring` for peers.
- **PL-9 Work in flight on the owned files.** The pre-dispatch check names:

  | In flight | Owned files it touches |
  | :--- | :--- |
  | PR #346, `origin/feat/host-mode-port` (plan `2026-12-03-host-mode-port.md`) | `owners/cpos_launch.py`, `owners/cpos.py`, `.importlinter`; new `owners/cpos_launch_host.py` |
  | PR #339 | `owners/cp1c.py` |
  | PR #341 | `research/plan.py`, `research/weblookup.py` |
  | PR #335 | `METHODOLOGY-REVIEW.md` |
  | PR #332 | `VERIFICATION.md` |

  - **Rule.** Before each slice is dispatched the coordinator merges `origin/main` into the run
    branch (a merge, never a rebase) and reads the slice's owned files again. Line numbers and
    verbatim text in a brief are taken from that reading.
  - **Decided by the owner (2026-12-03): "PL-9 #346 first".** PR #346 lands on `main` first.
    P5 is dispatched only after `main`, with #346, is merged into the run branch. P2's one
    line in `.importlinter` is reconciled in that merge if #346 has not landed by then.
- **PL-10 Where Bloomberg is proved (coordinator, reversible).** Only on the work PC: S1 on a
  copy of the maintained workbook, and one owner-watched first write from the maintained
  workbook at PR-1's finish (finish step 4b), after TODO item 28. Nothing in the repository's
  tests proves a Bloomberg field.

## Not verified

- Revision 8: everything S1 is to prove. Every field, formula and override in spec C2 is
  proposed and unverified; no Bloomberg documentation was read.
- Revision 8: `run_start/submissions.py`, `credit_os/evidence.py`, `run_start/service.py`,
  `react_frontend/__init__.py`, `method_scripts.py` and the reader's tests were not read for
  this revision. Read at the run branch's head, not run: `rv_book.py`, `rv_matching.py`'s
  outline, `react_frontend/market.py` (the store, the snapshot, the stale rules, the read
  loop), `sector_rv_refresh.py`, `owners/cpos_launch.py` `_sector_rv_check`,
  `run_expectations.py` `_sector_rv_pending_item`, `public_origin.py` and the outline of
  `public_sources.py`.
- Revision 8: that the approval digest covers each document's bytes, the issuer and the as-of
  date (P3's first step); that a changed pinned source is already refused at launch and
  resume; that Evidence can draw lines from a parsed source file without a wider change.
- Revision 8: that `proof/public_peers.py` can point a desk at a workbook built by a test
  helper and serve the live application without a change to production wiring (PL-8), and
  that such a helper exists and writes cached formula values and error cells.
- Revision 8: the reader's other consumers (Coverage, Market settings, the OpenFIGI check)
  with rows that carry twelve more cells; whether any open PR touches `rv_book.py`.
- Revision 8: the day figures are estimates. The 8-day total was not fitted to the ceiling.
- Revision 9: the day figures are estimates, each addition a quarter-day by judgement. The
  10-day ceiling and its approval on the 2026-12-03 card are the coordinator's statement; the
  card was not read.
- Revision 9: D95, D96 and D97 reached the drafting agent as the coordinator's messages
  quoting the owner. The Bloomberg licence was not read.
- Revision 9: read at the run branch's head, not run: `run_start/submissions.py` lines 560 to
  640, `rv_book.py` lines 240 to 320, `EvidenceSources.tsx` lines 335 to 365 and 495 to 530.
  Not read: `workbook.percent_text`; how a key can hold a writer between the check and the
  placement without a production test switch; `publishedReport.ts` and the other readers of
  the source row; whether another open PR touches `EvidenceSources.tsx`, `publishedReport.ts`
  or `api.ts`; where peer-source validation rejects a peer today.
- Revision 9, amended at revision 10: S1's step 6 has a ruled tolerance, 0.5% relative
  (coordinator, 2026-12-03). The ruling reached the drafting agent through the brief and the
  dispositions file; no ruling file was read. Whether the copy holds a row that can decide
  for each market field is not known until S1 runs; a field with none is a standing gap.
- Revision 10: the independent value's accuracy is the owner's on the work PC. A terminal FX
  rate taken at another time than the market fields' own, or a scale read wrongly, can put a
  true answer outside 0.5% (a false standing gap) and is not checked by anything here.
- Revision 10: read at the run branch's head, not run: `credit_os/evidence.py` lines 338 to
  440 and `react_frontend/sources.py` lines 94 to 121 and 346 to 392. Not read: which stored
  copy of a source (`inputs/<digest>` or the drop folder) Evidence should hash, whether the
  two can differ, and how `EvidenceReads` would hand the builder those bytes; P3 reads this
  first. Evidence's existing test file was not read.
- Revision 10: the brief cites `src/credit_os/evidence.py` and
  `src/deploy_workflow/react_frontend/sources.py`; the files are
  `src/deploy_workflow/credit_os/evidence.py` and `react_frontend/sources.py` at the
  repository root. The plan uses the paths that exist.
- Revision 10: that the unchanged P4 renderer draws nothing for a row without the field
  rests on the field being optional in revision 9's contract; no web key case was added for
  it (the brief keeps P4 unchanged).
- Revision 10: the day total was not re-measured. This revision was not reviewed across
  vendors.
- Revision 9: whether the three-rule encoding covers every character a workbook cell can
  hold (a carriage return, other control characters). S0 reads it (item (g)).
- Revision 9: that reserved-name validation in every mode includes the second-file and the
  issuer and as-of refusals, not only the parse; the disposition names the parse. This
  revision keeps all four, as revision 8 had them.
- Revision 9: this revision was not reviewed across vendors.
- Revision 8: whether the work PC has this repository and `uv` set up so the S1 script can
  run there, and how long the owner needs to add the columns to the copy.
- Revision 8: this revision was not reviewed across vendors, and `/advisor` did not run on
  it.
- Revision 8: PR #346's number and branch, PL-9's other open PRs and their files are the
  coordinator's reading; none was checked here.
- Revision 8: the deferred blocks (P6, P7, F0b, F0c, PR-0b, PR-2, PR-3) were not edited
  beyond one title. They still name Yahoo, D-09, the origin record and `inbox/runs.py` as
  revision 7 wrote them.
- Revision 7: DP6-02 to DP6-07 were copied from Codex's record. Their cited code was not read.
- The owned files were read from the tree at the base. A file may turn out to be shared in a way
  only a builder's first read shows; the builder reports it and the coordinator reassigns.
- Which tests pin the removed blocks, the old default or the retired search beyond those listed.
- That the cloud session can run a browser for the proof. It has no Impeccable skill.
- That the existing `HOSTED` tool spec fits what S2 finds.
- Everything S2 is to prove (the spec's list).
- Revision 4: the full list of the template's consumers. The `/advisor` report counted 14 files;
  a search at the base also found `tests/test_cpos_cash_bridge_record.py`,
  `tests/test_react_portfolio.py`, `tests/test_synthetic_market_data.py`,
  `tests/test_issuer_library_packaging.py`, `apps/issuer-library/packaging/runtime.py`,
  `tools/ocr_benchmark.py`, `tools/stress_test.py` and three records under `docs/work-pc/` that
  name it. Which of them depend on its `cp_dr_public` value, and whether a record pins its hash,
  was not read.
- Revision 4: what moves in `outcome-key.json`. Only that it holds a `cp1c` peer-source scenario
  was read; S0's freeze states the new values.
- Revision 4: that the golden requests and the outcome key can be changed by hand before the
  code that produces them, with no generator having to run.
- Revision 4: that the dispatch-policy file accepts Codex reviewer attempts.
- Revision 4: whether Context7 holds documents for `github-copilot-sdk` 1.0.28.
