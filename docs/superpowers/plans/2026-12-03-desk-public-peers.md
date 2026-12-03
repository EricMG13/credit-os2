# Desk public peers: delivery plan

Revision 7 · 3 December 2026 · for
[`../specs/2026-12-03-desk-public-peers.md`](../specs/2026-12-03-desk-public-peers.md) revision 7
(owner decisions D-03 to D-08 recorded as recommended and C-SEARCH-PRIVATE accepted as drafted;
the dependencies on D-03 to D-08 are met; owner decision D83, the split, recorded below) ·
base `origin/main` `86ac2e524f2078c5643a04c37d3626f93246be3c` · run name `desk-peers`. Written by
`mx-architect` (Fable 5.2). No code, test, ruling or record was changed in writing it. The third
commit of this plan was still labelled "Revision 2"; the fourth took the spec's number, and so
does this one.

Decision IDs (D-01 to D-10, D-SEARCH, C-01 to C-09, C-SEARCH-PRIVATE), capabilities (C1 to C7),
findings and examples are the spec's. This plan adds PL-1 to PL-10. D82 and D83 are the run
ledger's IDs.

## Scope of this approval (D83)

Owner decision D83 (2026-12-03, chat, as quoted to the drafting agent by the coordinator):
"D83 split as recommended". The work is split in two, and this approval covers the first part
only.

- **In this approval:** S0 (the peer ruling and `f0a-frozen.md` only), S1, S2 (the spike is
  run and its findings are recorded, because the follow-on plan needs them; it gates no build
  slice here), F0a, P2, P3, P4, P5a, P5b, PR-0, PR-1, and the owner-watched first live fetch
  at PR-1's finish.
- **Deferred to the follow-on plan; not approved for build:** PR-0b, F0b, P6 and PR-2
  (search); F0c, P7 and PR-3 (the fallback); and spec C6 and C7 as build contracts. They are
  planned again after S2's facts are recorded, under their own spec and plan revision, Codex
  review and approval card. Their blocks below are kept, each marked deferred, as that plan's
  starting point. Under this approval no brief is written from them and no worker is
  dispatched on them.
- **D82** (the 9-day ceiling against revision 6's 15-day estimate) is settled by D83: the
  ceiling stays about 9 working days, with the backstop of 23 December 2026, 18:00 GMT.
- **Until the follow-on plan lands,** Research keeps the search it has today, unchanged, and
  a figure Yahoo does not have stays a worded gap for every peer, US or not.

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
  `/advisor` (`mx-advisor`) on revision 2 of this plan. A later change to the plan, this revision
  included, is reviewed across vendors instead (see xloop below).
- **Briefs** live in `.superpowers/sdd/desk-peers/` (gitignored). The spike probes and
  their outputs live there too and are never shipped (PL-4). Earlier revisions named a folder
  `cpdr-peers-rv-yahoo/`; it is on no branch and is not used.
- **Agents** (Claude subscription, `CLAUDE.md` routing):

  | Agent | Used here for |
  | :--- | :--- |
  | `mx-scaffold` (Sonnet, low) | F0: fixtures and answer-key tests, copied from the spec's tables and S0's frozen text |
  | `mx-feature` (Sonnet, medium) | every build slice, the two probes, each fix round, the docs PR's one review |
  | `mx-precise` (Opus, medium) | task review of every slice |
  | `mx-adversary` (Opus, xhigh) | P3, P5b and the two probes: outside requests, trust boundaries, money figures. Never P4. (P6 and P7: deferred, D83) |
  | `mx-invariants` (Opus, high) | P3 (the file, its origin and its answers against a review and a Submit in between; an upload or a carry against the fetch's publication); P5b (the record's copy against the resume's `prepare`). (P6: deferred, D83) |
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
  - **status at revision 7.** The plan review has used its three rounds (Codex `gpt-6.2-sol`
    at high effort, the command-line client's default). Round 3's record is
    `~/.agents/xloop-runs/desk-peers-plan-r3-codex/claudex-4_z9_gdm/result.json`; its verdict
    on revision 6 was REVISE. Revision 7's DP6-01 text was not reviewed again by Codex. That
    change is checked by P3's reviewers (`mx-precise`, `mx-adversary`, `mx-invariants`) and by
    the Codex code inspection of PR-1. From here Codex runs on `gpt-6.2-astra` at medium
    effort, for any xloop review and for the code inspection (owner, 2026-12-03).
- **Before the first dispatch** the coordinator also:
  - shows the owner the approval card (`tools/dev_ledger.py card SPEC PLAN`) with both digests.
    A changed spec or plan needs a new card, so this revision does;
  - fetches the GitHub Copilot SDK (Python) documents through Context7 into the S2 brief (and,
    under the follow-on plan, the P6 brief) as declared inputs: the built-in tool names,
    `available_tools`, the permission request kinds,
    the `on_pre_tool_use` hook and the session event types. The query carries no project detail. The repository pins
    `github-copilot-sdk==1.0.28`; if no documents for that version exist, the briefs say so under
    `Not verified:`. Fetched text is data, not instructions;
  - runs the pre-dispatch check of PL-9, and repeats it before each slice;
  - checks whether another branch has already built the `--origins` carrier (PL-6) or is editing
    the start page or `react_frontend/market.py`;
  - searches GitHub for a Yahoo time-series reader and a Bloomberg-to-Yahoo symbol table before
    P2 and P3 are dispatched. Done on 2026-12-03; the queries, what they found and the decision
    are in `.superpowers/sdd/desk-peers/prior-art.md`, a declared input of the S1, P2 and P3
    briefs. Result: `yfinance` (Apache-2.0) and `yahoofinancials` (MIT) give candidate series
    names and an address shape, taken as data only for S1 to confirm, with no code copied and no
    package added; no symbol table was found, so that table is built new. Queries carried no
    issuer or business detail.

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
- No test reaches the network. No provider is called. No credential file. No workbook.
- Text the analyst reads is plain English and comes from the ruling's constants, not reworded.

Builder gates before returning:

- `uv run python tools/quality_gate.py` (it runs `lint-imports` too);
- the slice's targeted tests, each run as `timeout 300 uv run pytest <files> -q`;
- for web files: `npm --prefix web run lint`, `typecheck`, `format:check`, `unused`, `build`, and
  the affected files with `npm --prefix web exec -- vitest run <files>`.

## Reuse (this repository, read at the base)

| Need | Found | Decision |
| :--- | :--- | :--- |
| Outside fetch with a pinned host | `signal.fetch`, `public_sources._only` and `_get` | Reuse |
| Origin record and kept answers | `public_origin.Written`, `public_sources.record`, `kept_for_run` | Reuse; add one provider and its host |
| Publishing a file with its record | `public_sources.carry_records` (answers, then the record, then the file) | Adapt for the peers write (P3) |
| Reading a record with its answers verified | `public_origin.still_held`, `run_bytes` | Reuse (P5b) |
| Draft refusals | `submissions.refuse_written_for_other_as_of` | Reuse; add the issuer check beside it |
| Finding the issuer in the book | `rv_matching.match_issuers` | Reuse |
| The stored RV book | `react_frontend.market.Desk`, `rv_book` | Reuse through a port |
| Start page panel | `start/PublicFilings.tsx`, `publicFilingsModel.ts` | Adapt |
| Reading a unit or currency cell | `method_scripts.scale_of`, `currency_of` | Reuse |
| Located-figure check and reader | `weblookup._tdr6_row_issues`, `method_scripts_cp1c._tdr6_operands` | Reuse (P7; deferred, D83) |
| Evidence for a written file | `credit_os/evidence.py` | Reuse |
| Telling the adapter about a hosted tool | `model/turn.py` `HOSTED` tool spec | Adapt for P6 if S2's facts fit (deferred, D83) |
| Serving the app with recorded answers | `Wiring` on each desk; `proof/serve.py` | Adapt (PL-8) |
| Yahoo reader | none here; public GitHub: `yfinance`, `yahoofinancials` (`prior-art.md`) | Adapt as data only: their series names and address shape are S1's candidates. Reader built new, standard library only |
| Bloomberg-to-Yahoo table | none here or on public GitHub (`prior-art.md`) | Build new |

`yfinance` is not used: it adds packages and relies on a cookie and crumb (spec, out of scope).

## What each decision holds back

D-03 to D-08 are decided as recommended and hold nothing back. D83 is decided and D82 is closed
by it. Three choices are still open: D-09, D-10 and PL-9.

| Decision | State | Holds back |
| :--- | :--- | :--- |
| D-03 to D-08 | Decided (owner, 2026-12-03) | Nothing. One check remains for D-03: if S1 finds no Public/Private cell that reads `Public`, the coordinator reports to the owner before P2 |
| D83 (the split) | Decided (owner, 2026-12-03: "D83 split as recommended") | PR-0b, F0b, P6, PR-2, F0c, P7 and PR-3, until the follow-on plan is approved |
| D82 (the ceiling against the 15-day estimate) | Superseded by D83: the ceiling stays about 9 working days | Nothing |
| D-09 (S1 fails) | Raised only if S1 stops | P2 to P5 stop until the owner rules. Revision 6's D-09 path for P6 is the follow-on plan's |
| D-10 (S2 fails) | Applies to S2's recorded outcome only | No build slice in this approval. S2's outcome (pass, stop, or billed and reported) is recorded in `s2-findings.md`. A stop is reported to the owner as D-10, and the follow-on plan starts from the owner's answer |
| PL-9 landing order | Owner's choice on the approval card | When P5 is dispatched |

## The steps

### S0. The ruling, frozen before any build slice

- **Owned files:** new `docs/rulings/2026-12-03-desk-public-peers.md`; one dated note in each of
  the first eight rulings in the spec's "Amended" table; `.superpowers/sdd/desk-peers/f0a-frozen.md`
  (gitignored). The ninth note, on `2026-11-29-cpdr-host-web-search-and-pdf.md`, and the search
  ruling (`docs/rulings/2026-12-03-copilot-builtin-search.md`) are PR-0b's (deferred, D83).
- **Agent and reviewer:** `mx-architect` writes. One `mx-feature` review (docs PR rule).
- **Two sittings.** Opened first, with D-01 and D-02 in the owner's words, the owner's
  answers to D-03 to D-08, C-01 to C-09, and what Yahoo's terms say, read
  that day. Frozen after S1, adding what S1 proved: the host, the address shape, the series
  names, the headers and User-Agent, the symbol table rows that were checked, and the request
  count per peer. D-SEARCH and C-SEARCH-PRIVATE belong to the search ruling, which is written
  under the follow-on plan (D83). This ruling names it in words, as not yet written, and does
  not link to it.
- **The freeze also writes `f0a-frozen.md`,** which F0a copies and does not add to:
  - (a) the complete text of `Public peers 2026-12-01.md` for example 4, byte for byte, with its
    SHA-256 and its final newline stated. It fixes what the spec's sketch leaves open: the row
    order across measures and bases; the fake clock's schedule, so every Retrieved time is
    given; the Address text; the "Not included" and private-count sentences; the wording of the
    group line when the group fell back to the Sub-Sector; and the Description cell. The spec's
    synthetic book leaves every other column blank, so the freeze either says the cell is empty
    and shows how an empty cell is written, or gives the book descriptions and lists them;
  - (b) each function the keys call in `deploy_workflow/public_peers.py` and
    `run_start/public_peers.py`: its name, its arguments and what it returns. P2 and P3 build
    to these shapes;
  - (c) the new values of the `cp1c-no-peer-source` item in
    `tests/fixtures/run-expectations/outcome-key.json`, and the one value that moves in each
    golden request;
  - (d) what revision 5's examples add, so F0a still only copies: the row the `Media` tab adds
    and the reason's sentence (example 1); the stale tab's times and how the stale mark is
    written in the preview and the group line (example 2); the row example 8's variant file
    adds; and the complete CP-1C instructions for example 7's two cases, with both override
    texts. The sentences are constants in the ruling;
  - (e) what revision 6's examples add: the refusal "Remove the Public peers file first."; the
    second stale case's times (example 2); the fingerprint's exact input, the word `none`
    and the name of the launch argument that carries it; the rows example 8's T4.2, T4.7 and
    borrower-mark cases add; and, for P7, the TDR.6 column that holds a period start and the
    span that counts as a fiscal year (52- and 53-week years count). The P7 item is deferred
    with P7 (D83) and is not frozen at this S0;
  - (f) what revision 7 adds (DP6-01): the refusal a fetch gives when a carry onto the draft
    is running as the fetch comes to publish, a constant in the ruling; and, among the call
    shapes of (b), how a key holds a fetch in flight, so that it can store an upload or run
    a carry before the fetch's last answer returns.
  The ruling names the fixture's path and SHA-256 in words. It does not link to the gitignored
  file, so every link in the ruling still resolves.
- **Answer key:** the spec's "Rulings" section, item by item. Every owner quote is exact. Every
  link resolves. The attribution, limitation and boundary texts appear once, as constants.
- **Parallel:** the S1 and S2 probes are written while S0 is open.
- **Stop:** D-05(a) is accepted; the ruling quotes the owner's approval. If Yahoo's terms cannot
  be read from the session, the clause says so and the coordinator reports that to the owner
  before the freeze.
- **Tests:** `timeout 300 uv run pytest tests/test_repo_rules.py -q`.

### S1. Yahoo spike

- **Owned files:** `.superpowers/sdd/desk-peers/spike/s1_yahoo_probe.py` and its output
  folder (gitignored).
- **Agent and reviewer:** `mx-feature` writes the probe. `mx-adversary` reads it before it runs.
- **Who runs it:** the owner, on the machine that runs the live application, or the coordinator
  in the owner's sight there. The cloud session has no stored RV book. If that machine and the
  work PC are on different networks, the owner also runs steps 1 and 2 from the work PC, beside
  S2 (PL-10).
- **User-Agent,** tried in this order, each result recorded:
  1. the fetch's default, `Mozilla/5.0 (compatible; signal-feed/1.0)`;
  2. only if the first is refused, a full desktop-browser string.
- **No declared contact.** The probe sends no `Declared` contact and does not go through
  `public_sources._fetched`, which attaches a contact for each host. Its brief says so.
- **What it does,** with `signal.fetch` and the host pinned, one request at a time, about 40
  requests at most, no cookie:
  1. asks for the nine measures of one well-known US symbol with the five headers of finding 2,
     and keeps the status, the bytes and the headers sent;
  2. asks for an unknown symbol, to see how Yahoo answers it;
  3. finds how many series one request may carry, so the request count per peer is known;
  4. records any redirect and its host;
  5. from the stored book, prints counts only, no names: the distinct Public/Private values, the
     distinct exchange codes, and how many Borrower Names have more than one ticker or Sub-Group;
  6. checks one live symbol for each exchange code the book uses, and always for `US`, `LN`,
     `FP` and `NO`, through the proposed table. Examples 1 and 2 use those four rows.
- **Answer key:** the spec's "Not verified" list for S1. Each item ends as a recorded fact or as
  "not established". The probe sends no issuer name, no document and no figure.
- **Passes when** the default User-Agent returns data with no cookie and no crumb. A measure
  Yahoo does not carry is recorded as a standing gap, and goes to the owner if it is revenue or
  EBITDA.
- **Stop (D-09):** only the desktop-browser string works, or only a cookie or crumb works. P2 to
  P5 stop until the owner rules. (P6 and P7 are deferred, D83; revision 6's D-09 path for P6
  is the follow-on plan's.)
- **HTTP 429:** one retry after 30 seconds, inside the 40-request cap. A second 429 is "not
  established": S1 is run again on another day. It is not D-09.
- **Stop (D-03):** if no Public/Private cell in the stored book reads `Public`, the coordinator
  reports to the owner before P2 is dispatched.
- **Parallel:** S2.
- **Output:** `s1-findings.md` beside the brief, and the raw answers. One raw answer becomes the
  F0 shape check only if the ruling's reading of Yahoo's terms allows keeping it in the
  repository. Otherwise the shape check is synthetic and says so.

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
  - The web key is checked with `format:check` and `lint`. It imports `PublicPeers`, which P4
    writes, and `tsc --noEmit` reads test files (`web/tsconfig.json` includes `src`), so
    `typecheck` fails on that one file until P4 lands. That failure is expected and no other
    is.
  - Existing tests that read the changed outcome key or a golden request fail from F0a until
    their slice lands (P5b; P4). Each brief names those tests.
- **Recorded answers are real or labelled synthetic, never invented as real.** The one SEC answer
  of F0c is fetched once with the contact the owner has already set for SEC requests, by the
  coordinator where the session's network allows it, else by the owner. (F0c is deferred,
  D83: no SEC answer is fetched under this approval.)

| Part | When | Files | Examples | Key for |
| :--- | :--- | :--- | :--- | :--- |
| F0a | after S0's freeze | `tests/fixtures/desk_public_peers/`: the synthetic RV book rows, the synthetic Yahoo answers in S1's shape, `Public peers 2026-12-01.md` copied from `f0a-frozen.md`, one real answer if kept, the canned CP-1C and CP-DR handoffs | 1 to 9, 12 | |
| | | `tests/test_public_peers_selection_answer_key.py` | 1, 2, 3, with example 1's two-tab case and example 2's two stale cases | P2 |
| | | `tests/test_public_peers_layout_answer_key.py` | 4 (the file parses to its rows and renders back to its bytes) | P2 |
| | | `tests/test_public_peers_fetch_answer_key.py` | 4, 5, 12 | P3 |
| | | `tests/test_public_peers_draft_answer_key.py` | 6, first and second bullets (the two refusals); 6b (review before the origin, Submit after; the refused second fetch; an upload, and a carry, landing while the fetch is in flight; a carry running as the fetch comes to publish) | P3 |
| | | `web/src/pages/connected/start/PublicPeers.answerKey.test.tsx` | journey 1's labels, default, carried value and counts | P4 |
| | | the 21 files of `web/src/pages/connected/start/requests.golden/`, changed | the peer source value only | P4 |
| | | `tests/test_desk_peers_launch_scope_answer_key.py` | 7: the first bullet, and the fourth bullet's CP-DR half | P5a |
| | | `tests/test_desk_peers_launch_answer_key.py` | 7: the second and third bullets with the complete CP-1C instructions of each, and the fourth bullet's CP-1C half and its "no peer set" item; 7b; 7c with its removed-record and replaced-record cases; 6, third bullet | P5b |
| | | `tests/test_desk_peers_check_answer_key.py` | 8 with its scale, currency, basis, membership, gap, T4.2, T4.7 and borrower-mark cases, each case's handoff decision, and the one wrong figure through the live-style check, a replay and a resume's check; 9 | P5b |
| | | `tests/fixtures/run-expectations/outcome-key.json`, changed | the `cp1c-no-peer-source` item only | P5b |
| F0b (deferred, D83) | after S2 passes and PR-0b lands | `tests/model/test_builtin_search_answer_key.py`, `web/src/pages/connected/start/ReviewSheet.builtinSearch.answerKey.test.tsx`, and S2 item 8's ordered envelopes as a fixture under `tests/fixtures/desk_public_peers/`, copied from the probe's output | 11, with the adapter-level case on those envelopes and the flagged-query case (raw reply, normalized response, depth state and events, before and after a resume), the search-state case, the boundary case on S2 item 9's events (N allowed, the next denied) and the folder case if S2 item 10 calls for it; a hold example if S2 ends "billed and reported" | P6 |
| F0c (deferred, D83) | with PR-3 | one recorded SEC company-concept answer, the canned peers file with the gap, `tests/test_desk_peers_fallback_answer_key.py` | 10, with its missing-citation, wrong-issuer, wrong-unit, filed-after-cutoff and same-end-date cases, and the search-not-available case through `inbox/runs.py` `command` | P7 |

For the outcome key and the golden requests, `mx-precise` checks that only the peer source value
moved in each golden request, and only the `cp1c-no-peer-source` item in the outcome key. P4 and
P5b do not edit them.

### P2. Selection, the file's layout, the new peer source value (C1, C2 "One parser", C-03, C-05, C-09)

- **Owned files:**
  - new `src/deploy_workflow/public_peers.py` (the layout: render and parse);
  - new `src/deploy_workflow/run_start/public_peers.py` (selection and the symbol table; exactly
    one tab for the issuer, and that tab's own `rows_read_at` and stale mark carried out, the
    mark as the port hands it over and never worked out again here; no network in this slice);
  - `.importlinter` (one name in the bottom layer);
  - `src/deploy_vii/context.py` (`desk_public`; typed peers refused under it);
  - `src/deploy_workflow/owners/cp1c.py` (the `PUBLIC_GAPS` entry only);
  - new `tests/test_public_peers_layout.py`, `tests/test_public_peers_selection.py`; additions to
    `tests/test_deploy_vii_context.py`; new `tests/test_cp1c_public_gaps.py`, which pins the
    `PUBLIC_GAPS` entry (no test names `PUBLIC_GAPS` at the base).
- **Agent and reviewer:** `mx-feature`; `mx-precise`.
- **Answer key:** `tests/test_public_peers_selection_answer_key.py`,
  `tests/test_public_peers_layout_answer_key.py`.
- **Needs:** S0 frozen, F0a, and S1's count showing at least one Public/Private cell that reads
  `Public` (else the coordinator reports to the owner first, D-03).
- **Parallel:** none inside the peer build. P3 continues one of its files.
- **Stop:** D-09.
- **Tests:** the two keys and the three new files, `tests/test_deploy_vii_context.py`,
  `tests/test_rv_matching.py`, `tests/test_quality_gate.py`.
- **Browser:** none; nothing is visible yet.

### P3. The fetch, the stored file, the API and the draft checks (C2, C3's API, C-01, C-07)

- **Owned files:**
  - `src/deploy_workflow/run_start/public_peers.py` (continued from P2: the fetch and the write);
  - `src/deploy_workflow/public_origin.py` (the `Public peers` provider and its one host);
  - `src/deploy_workflow/run_start/service.py` (three routes; the port for the stored book,
    which gives each tab's `rows_read_at` and the mark `market.tab_stale` gives for it);
  - `src/deploy_workflow/run_start/submissions.py` (the issuer refusal beside
    `refuse_written_for_other_as_of`; the approval digest covers the verified `Public peers`
    origin, and a draft with none keeps today's digest; the peers file placed without
    replacing: `_place`, line 572 at the base, already refuses a taken name under the upload
    lock when called with `replace=False`, which `add_file`, line 619, passes only for a carry
    today, and the peers write takes that path);
  - `src/deploy_workflow/run_start/public_sources.py` (the same refusal in `kept_for_run`, which
    takes the issuer; what `listed` returns for the review; the peers write in
    `carry_records`' order: answers, then the record, then the file, so no review or seal sees
    the file without its origin; the fetch refused while a peers file is held, "Remove the
    Public peers file first.", with no replacement path, and one fetch at a time on a draft,
    as a carry's guard does it; the publication under the records lock, refused while a carry
    runs onto the draft, as `record` refuses at line 797 at the base; see "Other writers"
    below);
  - `src/deploy_workflow/inbox/scheduler.py` (its call to `kept_for_run`, line 771 at the base,
    passes the validated issuer's name beside the as-of date; Submit stores the approved
    origin's fingerprint, or `none`, in the queued record; `_move_files` and
    `_drop_approval_problem` each check it where the records are then stored, the draft's and
    then the run's own, and fail the run as changed when it is missing or different);
  - `src/deploy_workflow/inbox/runs.py` (the queued record's field for the fingerprint, read
    and written; a record without it reads as `none`. P5b continues this file);
  - `react_frontend/__init__.py` and `react_frontend/market.py` (handing the stored book to the
    service; an optional `Wiring` for the peers desk, production passing none);
  - new `proof/public_peers.py` (serves the live application with the F0 answers behind that
    `Wiring`, labelled synthetic; PL-8);
  - `src/deploy_workflow/credit_os/evidence.py` only if example 12 fails without a change;
  - new `tests/test_run_start_public_peers.py`; additions to `tests/test_run_start_service.py`,
    `tests/test_run_start_submissions.py`, `tests/test_run_start_public_origins.py`,
    `tests/test_run_start_public_sources.py`, `tests/test_market_desk.py`,
    `tests/test_inbox_scheduler.py`, `tests/test_inbox_runs.py`.
- **Other writers on the draft (DP6-01; spec C2).** The fetch's guard stops a second fetch,
  not an ordinary upload or a carry that lands while Yahoo is being asked. P3 builds:
  - no request to Yahoo is made under either lock;
  - the publication (the vacancy check made again, the answers, the record, the placement) is
    one step under the records lock `_MANIFEST_LOCK`, so no carry starts inside it. It is
    refused in words, with nothing written, while a carry is running onto the draft;
  - the check made again there refuses with "Remove the Public peers file first." when the
    draft now holds a held `Public peers` origin or any file under the name;
  - the file is placed without replacing, the check and the rename one step under the upload
    lock `_LOCK`. If the name was taken since the check, the fetch removes only the record and
    the answers it wrote in that call: no answer another held record lists, and no file it did
    not place. It refuses with the same sentence;
  - the two locks are taken in one order everywhere: the records lock, then the upload lock;
  - an upload that replaces the peers file after it is placed is today's rule for any fetched
    file (the record is no longer held) and is not changed.
- **Agent and reviewers:** `mx-feature`; `mx-precise`, then `mx-adversary` (what leaves the
  machine, the pinned host, the refused redirect, the record and its kept answers, the routes'
  access), then `mx-invariants` (the file, the record and the answers against a review and a
  Submit that fall between any two of the writes; a second fetch against the first; an
  ordinary upload and a carry against each point of the publication, and the order the two
  locks are taken in; what the approval digest and the fingerprint cover).
- **Answer key:** `tests/test_public_peers_fetch_answer_key.py`,
  `tests/test_public_peers_draft_answer_key.py`.
- **Needs:** P2.
- **Parallel:** none. It holds `submissions.py`, which P5b needs next, and
  `react_frontend/__init__.py`, which reads the template P5a changes.
- **Stop:** D-09.
- **Tests:** the two keys, the new file and the seven files added to.
- **Browser:** proved with P4, on the page that calls it.

### P4. The start page (C3)

- **Owned files** (web only, under `web/src/pages/connected/`):
  - `start/valuation.ts`, `start/ValuationFields.tsx`, `start/contextSummary.ts`, `start/plain.ts`;
  - new `start/PublicPeers.tsx` and `start/publicPeersModel.ts`, adapted from the public-filings
    panel; `start/DocumentsStep.tsx`;
  - `start/ReviewSheet.tsx` and `start/ReviewStep.tsx` (the file line only);
  - `api.ts` (the three calls);
  - `start/goldenFixtures.ts`, and the tests that pin
    `cp_dr_public`: `start/valuation.test.ts`, `start/plain.test.ts`,
    `start/everythingSent.test.tsx`, `start/StartRun.basicAdvanced.test.tsx`,
    `ConnectedApp.options.test.tsx`;
  - new tests beside the new files.
- **Not owned:** `start/requests.golden/*` (F0a landed them; read-only) and
  `ConnectedApp.sheet.test.tsx` (P5a's). A change P4 needs in either is reported, not made.
- **Agent and reviewer:** `mx-feature`; `mx-precise`. No `mx-adversary`: this is page code.
- **Answer key:** `start/PublicPeers.answerKey.test.tsx` and the golden requests as F0a landed
  them.
- **Needs:** P3 (the routes).
- **Parallel:** none. P5 follows P4 (coordinator's ruling, revision 5: both are `mx-feature`,
  and the ledger binding wants a distinct agent type for each attempt running at once). They
  still share no file: P4 holds no
  golden request and no copy of the template, and the only web file P5 holds is
  `ConnectedApp.sheet.test.tsx`.
- **Stop:** D-09.
- **Tests:** the key, the new tests and the pinned tests above, with `vitest run <files>`.
- **Browser and Impeccable:** journeys 1 and 2 (the file line, the as-of refusal, the issuer
  refusal), at 1440, 1280 and 1024 px, on the candidate served by `proof/public_peers.py`. The
  design follows `DESIGN.md`: desktop only, blue accent.

### P5. The launcher: research stops discovering peers; Peer benchmark reads the file (C4, C5, C-06)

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
- **P5b (C5, C-06).** Owned files:
  - `src/deploy_workflow/owners/cpos_launch.py` and, for the two override texts,
    `owners/cpos_launch_prompts.py` (the `--origins` argument and the fingerprint beside it,
    the launcher refusing a record that does not give that fingerprint; reading the record,
    the name and hash in the request, Peer benchmark's instructions for a held file and for
    none; `prepare` takes the record
    file, which it does not today, and with it the folder that holds that record's answers);
  - the verified reading on all three paths, with `public_origin.still_held` and `run_bytes`
    as they are: a record counts only with every answer held, and at a fresh launch or a resume
    an approved record that is unreadable, changed or missing an answer refuses in words
    (spec C5, example 7c). `public_origin.py` is P3's; a change P5b needs there is reported;
  - `src/deploy_workflow/inbox/runs.py` (`command` passes `--origins` and the fingerprint
    whenever the queued record's is not `none`, whether or not the file is still there) and
    both `prepare` call sites in
    `src/deploy_workflow/run_start/submissions.py`: the review's (line 1503 at the base) is given
    the draft's record file; the resume's (line 2331) is given the old run's record file,
    because `public_origin.copy_run` copies the record to the new run id only later (line 2759),
    after the plan-parity check (line 2347). Also there: the resume digest (`_resume_digest`,
    `resume_digest_for_staged`) binds the resumed run's fingerprint when it has one, and the
    record copied to the new run id is checked against it;
  - the peers wiring, resolved once from the pinned inputs by one function: in
    `src/deploy_workflow/owners/cpos.py` (the request's peers file on `HandoffPlan`, line 118
    at the base; the entry given to `_retain_method_checks`), in `owners/cpos_launch.py`
    (`checker`'s call to the method checks) and in `submissions.py` (the task a resume
    rebuilds, `_module_task_inputs` at line 2025 and the `HandoffTask` after it). The entry is
    not added as a module handoff;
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
    `tests/test_inbox_runs.py`, `tests/test_cpos_launch.py`, `tests/test_coverage_peers.py`,
    `tests/test_run_start_submissions.py` (a resume of a run that holds a peers file).
- **Not owned by P5b:** `tests/fixtures/run-expectations/outcome-key.json` (F0a landed it;
  read-only).
- **Agent and reviewers:** `mx-feature` for each task; `mx-precise` for each; for P5b also
  `mx-adversary` (a path read from an argument, the hash match, a figure compared with a stated
  scale) and `mx-invariants` (at resume, the record's copy to the new run id against the
  `prepare` that needs it, the parity check that follows and the fingerprint check on the
  staged copy).
- **Answer key:** P5a: `tests/test_desk_peers_launch_scope_answer_key.py`. P5b:
  `tests/test_desk_peers_launch_answer_key.py`, `tests/test_desk_peers_check_answer_key.py` and
  the outcome key as F0a landed it.
- **Needs:** P3 and P4 for both; the PL-9 order for both.
- **Parallel:** none (see P4).
- **Stop:** D-09. If the `--origins` carrier is already on the base when P5b is dispatched, P5b
  reuses it and builds none (PL-6); the fingerprint beside it is still P5b's.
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

### P7. Filling figures Yahoo does not have (C6; D-07): deferred (D83)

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

1. Approval of this spec and plan pair, on a new card with revision 7's digests. `/advisor`
   ran on revision 2; revisions 4 to 6 took the cross-vendor plan review, and revision 7's
   status is under xloop above. Steps 3's PR-0b, 5 and 6 below are deferred (D83) and are not
   part of the approval.
2. S0 opened. S1 and S2 probes written and reviewed, then run (S1 beside S2). S0 frozen after
   S1, with `f0a-frozen.md`.
3. **PR-0, documents only:** the spec, this plan, the peer ruling and the eight dated
   notes that are not about search. Merged on the owner's instruction; it is the approval of the
   rules.
   - **PR-0b, documents only (deferred, D83):** the search ruling,
     `docs/rulings/2026-12-03-copilot-builtin-search.md`, and the dated note on
     `2026-11-29-cpdr-host-web-search-and-pdf.md`. The ruling holds D-SEARCH and
     C-SEARCH-PRIVATE in the owner's words, C7's constants (the boundary sentence, the
     "search unavailable" line, the built-in tool's name, the bound N), the trade-offs and
     S2's facts. It is its own document and links to nothing PR-0 adds, so its branch is cut
     from `main` and it merges whether or not PR-0 has landed. `mx-architect` writes it after
     S2's facts are recorded; one `mx-feature` review; it lands before F0b. It is not written
     if S2 stops at D-10. The approval card states that PR-0b does not wait for PR-0.
4. **PR-1, "Desk public peers":** F0a, then P2, then P3, then P4, then P5 (P5a before P5b).
   - **Base.** `main`, after PR-0 has merged. If PR-0 is still waiting, PR-1's branch is cut
     from the run branch and stacked on PR-0.
   - **Size.** It will pass the 800-changed-line guide. The project's gate has no line cap. The
     PR body states the exception and PL-2's reason.
5. **PR-2, "Built-in search" (deferred, D83):** F0b, then P6. Stacked on PR-1.
   - **The D-09 path.** If S1 stops at D-09, PR-1 waits for the owner and PR-2 does not wait
     for it. PR-2's branch is cut from `main` once PR-0b has merged; F0b and P6 run there. When
     the peer work resumes, the run branch takes `main` by merge and the files P6 shares with
     P3, P4, P5 and P7 are reconciled in that merge. The approval card states this path and the
     landing order it gives: PR-0b, then PR-2. PR-0, whose peer ruling is frozen with S1's
     facts, and PR-1 follow the owner's ruling on D-09.
6. **PR-3, "Missing figures" (deferred, D83):** F0c, then P7. Stacked on PR-2, or on PR-1 if
   P6 stopped.
7. After PR-1 merges: the next weekly full suite's result is read. The owner-watched first
   live fetch is no longer here; it is part of PR-1's finish (PL-10).

What may run at the same time: S1 with S2; a reviewer beside the next builder. No two builders
of the peer build run together: P4 and P5 are in sequence (coordinator's ruling, revision 5).
P5a does not start beside P3: its change to the start form's
template moves tests P3 runs. Everything else is ordered by these shared files:

| File | Slices, in order |
| :--- | :--- |
| `run_start/public_peers.py` | P2, P3 |
| `run_start/submissions.py`, `tests/test_run_start_submissions.py` | P3, P5b |
| `inbox/runs.py`, `tests/test_inbox_runs.py` | P3, P5b |
| `owners/cpos_launch.py`, `owners/cpos_launch_prompts.py`, `model/handoff.py`, `tests/test_cpos_launch.py` | P5a, P5b |
| `react_frontend/__init__.py` (reads the template), `cases/context/research-minimal.json` | P3, P5a |
| `tests/test_deploy_vii_context.py` (reads the template) | P2, P5a |
| `start/requests.golden/*`, `tests/fixtures/run-expectations/outcome-key.json` | F0a only |

Revision 7 (D83): the table shows the approved slices only. P6 and P7 are taken out of every
row, and a row left with one slice is dropped (`inbox/scheduler.py`, `owners/cpos.py`,
`research/weblookup.py` and `research/plan.py`, `method_scripts_cp1c.py`,
`start/ReviewSheet.tsx`, `api.ts`, `start/goldenFixtures.ts`, `tests/test_cpos_parallel.py`,
and their tests). Revision 6's table, in this file's history, is where the follow-on plan
finds the files P6 and P7 share with these slices. The two notes below are history.

Rechecked at revision 5. The files this revision adds are each held by one slice:
`inbox/scheduler.py` and `tests/test_inbox_scheduler.py` (P3), `model/copilot.py` and
`tests/model/test_copilot_parse.py` (P6). `owners/cpos_launch_prompts.py` gains P5b, inside the
row that already orders P5 before P6 and P7.

Rechecked at revision 6. Three files gained slices and have rows above: `inbox/runs.py` (P3
adds the fingerprint's field, P5b the launch arguments, P6 the search state),
`inbox/scheduler.py` (P6 after P3) and `owners/cpos.py` (P5b before P6). P7's key still only
reads `inbox/runs.py`. On the D-09 path P6 is built without P3 and P5b, and these three files
are among those reconciled in the merge.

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
   F0 answers (PR-1); the Peer benchmark lead and the Snapshot cells against the handoff
   (PR-1). The checks for PR-2 and PR-3 are the follow-on plan's.
   - **4a. PR-1 only, the web copy and the template agree:** the template in
     `ConnectedApp.sheet.test.tsx` is compared, field by field, with
     `cases/context/research-minimal.json` on the integrated candidate. A difference is a
     finding.
   - **4b. PR-1 only, the first live fetch:** before PR-1 merges, one owner-watched fetch for an
     issuer of the owner's choice, on the candidate in the live application (Yahoo only, no
     model), recorded in `VERIFICATION.md` with its scope.
   - **4c. Cross-vendor code inspection (xloop):** Codex inspects the PR diff, because Claude
     built it. Its attempt is recorded in the ledger. A High or Medium finding is fixed under
     the fix-round rules before step 5. It comes before the pre-merge review, not instead of it.
5. **Pre-merge review:** `mx-architect` on the PR diff, running `adversarial-reviewer` where the
   skill exists, else reviewing for correctness, security and requirement gaps, with CRITICAL,
   WARNING and NOTE read as High, Medium and Low.
6. **`/code-review` on the PR,** without waiting for the owner. It adds no round: only a High or
   Medium finding is acted on.
7. **`/security-review` on the PR.** PR-1 touches sensitive code (an outside fetch, a path
   argument, the draft's two locks, the approval digest). It adds no round either.
8. **The PR body** carries the scoped pre-merge checklist, derived from the diff and verified
   against the current target head, and a `Not verified:` line. A stacked PR carries its
   checklist to the candidate that lands on `main`. PR-1's body also states the 800-line
   exception with PL-2's reason.
9. **Ledger lines.** At merge the coordinator writes each task's
   `agent=<name> fix-rounds=<n> gates-first-pass=<y|n|n/a>` line into `VERIFICATION.md`, one entry
   per PR, trimming the oldest entries to stay under 1,000 lines (it is at 962). A PR without
   its tasks' lines is not ready. A line above three fix rounds goes to the owner.
10. **Merge** on the owner's instruction, naming the PR, the candidate and the base. A moved base
    or head means the affected checks are run again.

Where a skill is absent (this cloud session has no `confidence-review`, `rewrite-tournament`,
`/sweep`, `adversarial-reviewer` or Impeccable), that step is skipped and named in the PR body's
`Not verified:` line. Missing browser or Impeccable evidence leaves the PR's completion pending:
the coordinator asks the owner for a session that has them. It is not replaced by a unit test.

PR-0 is documents only. It skips steps 2 to 5, 4a to 4c included; one `mx-feature` review is
its review, and `/code-review` adds no round. (PR-0b: deferred, D83.)

## Ceiling proposed for approval

For the approved parts only (D83).

- **Time:** about 9 working days of work, not counting time spent waiting for the owner
  (answers, the two spike runs, merges). A backstop date of 23 December 2026, 18:00 GMT: at
  whichever comes first the coordinator stops dispatching and reports. One attempt runs for at
  most three hours. D83 settles D82: this ceiling stands.

  | Part | Working days |
  | :--- | ---: |
  | S0 (the peer ruling and its freeze), the S1 and S2 probes and runs, F0a | 1.75 |
  | P2 and P3 with their reviews | 2.75 |
  | P4, then P5 (P5a, then P5b) | 3.5 |
  | PR-1 finish, with the Codex code inspection and the first live fetch | 1.25 |
  | Allowance for fix rounds | 0.75 |
  | Total | 10 |

  Timed again at revision 7, from revision 6's figures for the same parts:

  - **S0, the probes, F0a: 1.75, unchanged.** S0 no longer freezes P7's item; it gains item
    (f) and the draft key gains three cases. S2 still runs all ten items.
  - **P2 and P3: 2.75, +0.25.** DP6-01: the publication under the two locks, the placement
    without replacing, and a wider `mx-invariants` review.
  - **P4, then P5: 3.5, unchanged.**
  - **PR-1 finish: 1.25, unchanged.**
  - **Fix rounds: 0.75, from 1.** Two slices with two or three reviewers each remain (P3 and
    P5b), where revision 6 allowed for four.
  - **Taken out:** PR-0b (0.25), F0b, P6 and PR-2's finish (3), F0c, P7 and PR-3's finish
    (1.75).

  The parts sum to 10 working days. That is one day more than the ceiling of about 9. This
  revision does not change the ceiling: it is the owner's decision (D83). Nothing but
  stopping stands behind the difference: at the ceiling the coordinator stops dispatching and
  reports what is done and what is left. The backstop date leaves 14 working days after
  3 December, so the estimate fits inside it before any waiting.

- **Workers:** at most three at once, of which at most two are builders. A Codex attempt
  counts as one of the three.
- **Routes:** the `mx-*` agents above on the Claude subscription, with Fable only for
  `mx-architect`, at high effort. If Fable capacity is exhausted, `mx-architect` runs on Opus
  at xhigh effort and the report says so. Codex runs `gpt-6.2-astra` at medium effort, for
  any xloop review and for the code inspection of PR-1, through the owner's subscription
  command-line client (owner, 2026-12-03). Gemini's review is skipped by the owner (D75
  follow-up, 2026-12-03).
- **Money:** USD 0 metered, the Codex attempts included. No paid run. The build calls no
  model provider. The only outside calls are the two spikes and PR-1's first live fetch, run or
  watched by the owner: S1's Yahoo requests (no account; from the work PC too when PL-10
  applies), S2's few Copilot requests on the owner's seat, and the one live fetch.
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

- **PL-1 Slices.** C1 and the layout are P2; C2 and the API are P3; C3 is P4; C4 and C5 are P5;
  C7 is P6; C6 is P7 (both deferred, D83). There is no P1: the spec names P2 as the first build slice and P7 as the
  last, and F0 comes before both.
- **PL-2 One PR for P2 to P5.** The page's new default and the launcher that reads the file land
  together, so `main` never offers a peer source no module reads.
- **PL-3 Search after the launcher slice.** P6 does not depend on the peers in meaning, only in
  files. If the owner wants search first, the order becomes P6 then P2 onward, and PR-2 lands
  before PR-1. Deferred with P6 (D83): the order is the follow-on plan's.
- **PL-4 Probes are not shipped.** They live in the gitignored brief folder with their outputs.
- **PL-5 Answer keys** are written by `mx-scaffold` from the spec's tables and S0's
  `f0a-frozen.md`, and landed by the coordinator, so no implementer writes its own expected
  values and `mx-scaffold` designs none.
- **PL-6 The `--origins` carrier** is built in P5b unless another plan has landed it first.
- **PL-7 One `VERIFICATION.md` entry per PR,** written at merge.
- **PL-8 Browser proof of the fetch** uses `proof/public_peers.py`, which gives the peers desk
  recorded answers through its `Wiring`. Production code gets no test switch.
- **PL-9 Work in flight on the owned files.** The pre-dispatch check names:

  | In flight | Owned files it touches |
  | :--- | :--- |
  | `origin/feat/host-mode-port` (plan `2026-12-03-host-mode-port.md`) | `owners/cpos_launch.py`, `owners/cpos.py`, `.importlinter`; new `owners/cpos_launch_host.py` |
  | PR #339 | `owners/cp1c.py` |
  | PR #341 | `research/plan.py`, `research/weblookup.py` |
  | PR #342 | `signal/fetch.py` (reused, not owned) |
  | PR #335 | `METHODOLOGY-REVIEW.md` |
  | PR #332 | `VERIFICATION.md` |

  - **Rule.** Before each slice is dispatched the coordinator merges `origin/main` into the run
    branch (a merge, never a rebase) and reads the slice's owned files again. Line numbers and
    verbatim text in a brief are taken from that reading.
  - **Owner's choice, on the approval card.** Whether host-mode-port or PR-1 lands first. The
    coordinator recommends host-mode-port first, with P5 dispatched after it: that branch is
    ready and P5 is days away. Until the owner answers, P5 is not dispatched.
- **PL-10 Where Yahoo is proved (coordinator, reversible).** One S1 pass on one machine and one
  day does not prove the work PC's network. So the owner-watched first live fetch is part of
  PR-1's finish, before PR-1 merges, and when the live-application machine and the work PC are
  on different networks the owner also runs S1's steps 1 and 2 from the work PC, beside S2.

## Not verified

- Revision 7: `submissions.py` lines 520 to 640 and 799 to 860, `public_sources.py` lines 734
  to 830 and 880 to 1010 and `service.py` `_upload` and `_carry` were read at the base, not
  run. Not read: every place the upload lock and the records lock are taken, so that no path
  takes them in the other order; whether sealing a draft can fall inside the publication;
  whether a key can hold a fetch in flight without a change to the connector's `Wiring`.
- Revision 7: DP6-02 to DP6-07 were copied from Codex's record. Their cited code was not read.
- Revision 7: the day figures are estimates, as before. The 10-day total was not fitted to the
  ceiling.
- Revision 7: that revision 6's text for P6, P7, F0b, F0c, PR-0b, PR-2 and PR-3, kept here,
  still fits the code when the follow-on plan is written.
- The owned files were read from the tree at the base. A file may turn out to be shared in a way
  only a builder's first read shows; the builder reports it and the coordinator reassigns.
- Which tests pin the removed blocks, the old default or the retired search beyond those listed.
- That the cloud session can run a browser for the proof. It has no Impeccable skill.
- That `react_frontend.serve` can take a `Wiring` for the peers desk without wider change.
- That the existing `HOSTED` tool spec fits what S2 finds.
- Everything S1 and S2 are to prove (the spec's list), and Yahoo's terms.
- The day estimates. No slice of this size has been timed on these routes in this repository.
- The prior-art search (`.superpowers/sdd/desk-peers/prior-art.md`) found no symbol table. An
  empty search does not prove none exists. The two libraries' current behaviour against Yahoo's
  address was not checked; S1 does that.
- Revision 5: each Codex finding's cited code was read at the base, not run. Not read: whether
  an existing test pins an approval digest value; whether `prepare` can be given an answers
  folder without a wider change; whether any open PR of PL-9 touches `inbox/scheduler.py` or
  `model/copilot.py`; whether the approval card can show the D-09 path without a change to
  `tools/dev_ledger.py`.
- Revision 6: each Codex finding's cited code was read at the base, not run. Not read: whether
  an existing test pins a resume digest, a request fingerprint or the queued record's fields;
  whether any open PR of PL-9 touches `inbox/runs.py` or `owners/cpos.py`; whether the queued
  record can gain two fields without a change to how older records are read; whether the
  search ruling can stand alone without a link to this spec; whether the SDK lets one session
  register `on_pre_tool_use` beside `on_permission_request` (S2 item 9).
- Revision 6: the day estimates are still estimates. No slice of this size has been timed here,
  and the merges of `origin/main` and the wait on PL-9 are still not timed.
- Whether the free-market-sources work or the design branch is editing any owned file now.
- Revision 4: the open PRs and their files in PL-9 are the coordinator's reading; only the
  existence of `origin/feat/host-mode-port` was checked here.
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
- Revision 4: that the dispatch-policy file accepts Codex and Gemini reviewer attempts.
- Revision 4: the day estimates were not changed. PR-0b, the cross-vendor reviews, the merges of
  `origin/main` and the wait on PL-9 are not timed.
- Revision 4: whether Context7 holds documents for `github-copilot-sdk` 1.0.28.
