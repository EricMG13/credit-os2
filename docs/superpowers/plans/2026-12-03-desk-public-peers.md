# Desk public peers: delivery plan

Revision 2 · 3 December 2026 · for
[`../specs/2026-12-03-desk-public-peers.md`](../specs/2026-12-03-desk-public-peers.md) revision 3
(owner decisions D-03 to D-08 recorded as recommended and C-SEARCH-PRIVATE accepted as drafted;
the plan's slices and dependencies are unchanged, and the dependencies on D-03 to D-08 are now
met) ·
base `origin/main` `86ac2e524f2078c5643a04c37d3626f93246be3c` · run name `desk-peers`. Written by
`mx-architect` (Fable 5.2). No code, test, ruling or record was changed in writing it.

Decision IDs (D-01 to D-10, D-SEARCH, C-01 to C-09, C-SEARCH-PRIVATE), capabilities (C1 to C7),
findings and examples are the spec's. This plan adds PL-1 to PL-8.

## How the work is run

- **Coordinator.** The Claude session that owns the run. It writes each brief, dispatches,
  integrates, runs the browser proof and writes the shared records. It writes no code. It runs
  `/advisor` (`mx-advisor`) on this plan once before the first dispatch.
- **Briefs** live in `.superpowers/sdd/cpdr-peers-rv-yahoo/` (gitignored). The spike probes and
  their outputs live there too and are never shipped (PL-4).
- **Agents** (Claude subscription, `CLAUDE.md` routing):

  | Agent | Used here for |
  | :--- | :--- |
  | `mx-scaffold` (Sonnet, low) | F0: fixtures and answer-key tests, copied from the spec's tables |
  | `mx-feature` (Sonnet, medium) | every build slice, the two probes, each fix round, the docs PR's one review |
  | `mx-precise` (Opus, medium) | task review of every slice |
  | `mx-adversary` (Opus, xhigh) | P3, P5b, P6, P7 and the two probes: outside requests, trust boundaries, money figures. Never P4 |
  | `mx-invariants` (Opus, high) | P6 (the order of search events and page fetches); P3 only if it adds a lock or state of its own |
  | `mx-architect` (Fable, high) | S0's ruling, and the pre-merge review of each code PR |
  | `mx-autonomous` | a third fix round only |

- **Fix rounds.** At most two Sonnet rounds per task; only a round fixing a High or Medium
  finding counts. A third goes to `mx-autonomous` (root cause and smallest fix plan), then a fresh
  `mx-feature`. There is no fourth: the open findings go to the owner.
- **Before the first dispatch** the coordinator also:
  - shows the owner the approval card (`tools/dev_ledger.py card SPEC PLAN`) with both digests;
  - checks whether another branch has already built the `--origins` carrier (PL-6) or is editing
    the start page or `react_frontend/market.py`;
  - where `gh` exists, searches GitHub for a Yahoo time-series reader and a Bloomberg-to-Yahoo
    symbol table before P2 and P3 are dispatched, and records the queries, what they found and
    the decision in the brief. Queries carry no issuer or business detail. This session had no
    `gh`, so that search has not been made.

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
| Draft refusals | `submissions.refuse_written_for_other_as_of` | Reuse; add the issuer check beside it |
| Finding the issuer in the book | `rv_matching.match_issuers` | Reuse |
| The stored RV book | `react_frontend.market.Desk`, `rv_book` | Reuse through a port |
| Start page panel | `start/PublicFilings.tsx`, `publicFilingsModel.ts` | Adapt |
| Reading a unit or currency cell | `method_scripts.scale_of`, `currency_of` | Reuse |
| Located-figure check and reader | `weblookup._tdr6_row_issues`, `method_scripts_cp1c._tdr6_operands` | Reuse (P7) |
| Evidence for a written file | `credit_os/evidence.py` | Reuse |
| Telling the adapter about a hosted tool | `model/turn.py` `HOSTED` tool spec | Adapt for P6 if S2's facts fit |
| Serving the app with recorded answers | `Wiring` on each desk; `proof/serve.py` | Adapt (PL-8) |
| Yahoo reader; Bloomberg-to-Yahoo table | none | Build new, standard library only |

`yfinance` is not used: it adds packages and relies on a cookie and crumb (spec, out of scope).

## What each open decision holds back

| Decision | Holds back |
| :--- | :--- |
| D-03 public values, D-04 group and cap | F0a, P2 |
| D-05 Yahoo risk, label, EBITDA wording | S0's freeze, F0a. If (a) is declined, P2 to P5 and P7 stop; P6 goes on |
| D-06 past as-of dates | F0a, P3 |
| D-08 precedent discovery (TDR.7) | P5 |
| D-07 fallback | P7 only |
| D-09 (S1 fails) | P2 to P5 and P7 stop until the owner rules. P6 goes on |
| D-10 (S2 fails) | P6 stops. Everything else goes on; P7 uses the "search not available" line |

## The steps

### S0. The ruling, frozen before any build slice

- **Owned files:** new `docs/rulings/2026-12-03-desk-public-peers.md`; one dated note in each of
  the nine rulings in the spec's "Amended" table.
- **Agent and reviewer:** `mx-architect` writes. One `mx-feature` review (docs PR rule).
- **Two sittings.** Opened first, with D-01, D-02, D-SEARCH in the owner's words, the owner's
  answers to D-03 to D-08, C-01 to C-09 and C-SEARCH-PRIVATE, and what Yahoo's terms say, read
  that day. Frozen after S1, adding what S1 proved: the host, the address shape, the series
  names, the headers and User-Agent, the symbol table rows that were checked, and the request
  count per peer. If S2 is still out, the search facts are frozen in a dated addendum before P6.
- **Answer key:** the spec's "Rulings" section, item by item. Every owner quote is exact. Every
  link resolves. The attribution, limitation and boundary texts appear once, as constants.
- **Parallel:** the S1 and S2 probes are written while S0 is open.
- **Stop:** D-05(a) declined stops the peer build here. If Yahoo's terms cannot be read from the
  session, the clause says so and D-05(a) goes to the owner with that stated.
- **Tests:** `timeout 300 uv run pytest tests/test_repo_rules.py -q`.

### S1. Yahoo spike

- **Owned files:** `.superpowers/sdd/cpdr-peers-rv-yahoo/spike/s1_yahoo_probe.py` and its output
  folder (gitignored).
- **Agent and reviewer:** `mx-feature` writes the probe. `mx-adversary` reads it before it runs.
- **Who runs it:** the owner, on the machine that runs the live application, or the coordinator
  in the owner's sight there. The cloud session has no stored RV book.
- **What it does,** with `signal.fetch` and the host pinned, one request at a time, about 40
  requests at most, no cookie:
  1. asks for the nine measures of one well-known US symbol with the five headers of finding 2,
     and keeps the status, the bytes and the headers sent;
  2. asks for an unknown symbol, to see how Yahoo answers it;
  3. finds how many series one request may carry, so the request count per peer is known;
  4. records any redirect and its host;
  5. from the stored book, prints counts only, no names: the distinct Public/Private values, the
     distinct exchange codes, and how many Borrower Names have more than one ticker or Sub-Group;
  6. checks one live symbol for each exchange code the book uses, through the proposed table.
- **Answer key:** the spec's "Not verified" list for S1. Each item ends as a recorded fact or as
  "not established". The probe sends no issuer name, no document and no figure.
- **Passes when** the plain request returns data with no cookie and no crumb. A measure Yahoo
  does not carry is recorded as a standing gap, and goes to the owner if it is revenue or EBITDA.
- **Stop (D-09):** Yahoo answers only with a cookie and crumb, or only to a browser-like
  User-Agent. P2 to P5 and P7 stop until the owner rules. P6 goes on.
- **Parallel:** S2.
- **Output:** `s1-findings.md` beside the brief, and the raw answers. One raw answer becomes the
  F0 shape check only if the ruling's reading of Yahoo's terms allows keeping it in the
  repository. Otherwise the shape check is synthetic and says so.

### S2. Built-in search spike

- **Owned files:** `.superpowers/sdd/cpdr-peers-rv-yahoo/spike/s2_copilot_search_probe.py` and
  its output (gitignored).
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
  7. what the session reports when the "Copilot can search the web" policy is off.
- **Answer key:** the spec's "Not verified" list for S2, each item a recorded fact or "not
  established".
- **Stop (D-10):** item 1, 2 or 4 fails, or item 6 shows a charge the events do not report. P6
  stops and D-10 goes to the owner. Everything else goes on.
- **Parallel:** S1.
- **Output:** `s2-findings.md` beside the brief. S0 records the facts.

### F0. Fixtures and answer keys

- **Agent and reviewer:** `mx-scaffold` writes, as a separate dispatch from every implementer.
  `mx-precise` checks each expected value against the spec's tables by hand. The coordinator
  lands them as the first commits of each PR's branch. They are read-only to every later task.
  A key fails until its slice lands; that is its purpose.
- **Expected values** are copied by hand from the spec. Nothing is produced by running the code
  under test.
- **Recorded answers are real or labelled synthetic, never invented as real.** The one SEC answer
  of F0c is fetched once with the contact the owner has already set for SEC requests, by the
  coordinator where the session's network allows it, else by the owner.

| Part | When | Files | Examples | Key for |
| :--- | :--- | :--- | :--- | :--- |
| F0a | after S0's freeze | `tests/fixtures/desk_public_peers/`: the synthetic RV book rows, the synthetic Yahoo answers in S1's shape, the hand-written `Public peers 2026-12-01.md`, one real answer if kept, the canned CP-1C and CP-DR handoffs | 1 to 9, 12 | |
| | | `tests/test_public_peers_selection_answer_key.py` | 1, 2, 3 | P2 |
| | | `tests/test_public_peers_layout_answer_key.py` | 4 (the file parses to its rows and renders back to its bytes) | P2 |
| | | `tests/test_public_peers_fetch_answer_key.py` | 4, 5, 12 | P3 |
| | | `tests/test_public_peers_draft_answer_key.py` | 6 | P3 |
| | | `web/src/pages/connected/start/PublicPeers.answerKey.test.tsx` | journey 1's labels, default, carried value and counts | P4 |
| | | `tests/test_desk_peers_launch_answer_key.py` | 7 | P5 |
| | | `tests/test_desk_peers_check_answer_key.py` | 8, 9 | P5 |
| F0b | after S2 passes | `tests/model/test_builtin_search_answer_key.py`, `web/src/pages/connected/start/ReviewSheet.builtinSearch.answerKey.test.tsx` | 11 | P6 |
| F0c | after D-07 | one recorded SEC company-concept answer, the canned peers file with the gap, `tests/test_desk_peers_fallback_answer_key.py` | 10 | P7 |

### P2. Selection, the file's layout, the new peer source value (C1, C2 "One parser", C-03, C-05, C-09)

- **Owned files:**
  - new `src/deploy_workflow/public_peers.py` (the layout: render and parse);
  - new `src/deploy_workflow/run_start/public_peers.py` (selection and the symbol table; no
    network in this slice);
  - `.importlinter` (one name in the bottom layer);
  - `src/deploy_vii/context.py` (`desk_public`; typed peers refused under it);
  - `src/deploy_workflow/owners/cp1c.py` (the `PUBLIC_GAPS` entry only);
  - new `tests/test_public_peers_layout.py`, `tests/test_public_peers_selection.py`; additions to
    `tests/test_deploy_vii_context.py` and to the test that pins `PUBLIC_GAPS`.
- **Agent and reviewer:** `mx-feature`; `mx-precise`.
- **Answer key:** `tests/test_public_peers_selection_answer_key.py`,
  `tests/test_public_peers_layout_answer_key.py`.
- **Needs:** S0 frozen, F0a, D-03, D-04.
- **Parallel:** none inside the peer build. P3 continues one of its files.
- **Stop:** D-09.
- **Tests:** the two keys and the two new files, `tests/test_deploy_vii_context.py`,
  `tests/test_rv_matching.py`, `tests/test_quality_gate.py`.
- **Browser:** none; nothing is visible yet.

### P3. The fetch, the stored file, the API and the draft checks (C2, C3's API, C-01, C-07)

- **Owned files:**
  - `src/deploy_workflow/run_start/public_peers.py` (continued from P2: the fetch and the write);
  - `src/deploy_workflow/public_origin.py` (the `Public peers` provider and its one host);
  - `src/deploy_workflow/run_start/service.py` (three routes; the port for the stored book);
  - `src/deploy_workflow/run_start/submissions.py` (the issuer refusal beside
    `refuse_written_for_other_as_of`);
  - `src/deploy_workflow/run_start/public_sources.py` (the same refusal in `kept_for_run`; what
    `listed` returns for the review);
  - `react_frontend/__init__.py` and `react_frontend/market.py` (handing the stored book to the
    service; an optional `Wiring` for the peers desk, production passing none);
  - new `proof/public_peers.py` (serves the live application with the F0 answers behind that
    `Wiring`, labelled synthetic; PL-8);
  - `src/deploy_workflow/credit_os/evidence.py` only if example 12 fails without a change;
  - new `tests/test_run_start_public_peers.py`; additions to `tests/test_run_start_service.py`,
    `tests/test_run_start_submissions.py`, `tests/test_run_start_public_origins.py`,
    `tests/test_run_start_public_sources.py`, `tests/test_market_desk.py`.
- **Agent and reviewers:** `mx-feature`; `mx-precise`, then `mx-adversary` (what leaves the
  machine, the pinned host, the refused redirect, the record and its kept answers, the routes'
  access). `mx-invariants` only if the slice adds a lock or state beyond `add_file` and `record`.
- **Answer key:** `tests/test_public_peers_fetch_answer_key.py`,
  `tests/test_public_peers_draft_answer_key.py`.
- **Needs:** P2, D-05, D-06.
- **Parallel:** none. It holds `submissions.py`, which P5 needs next.
- **Stop:** D-09.
- **Tests:** the two keys, the new file and the five files added to.
- **Browser:** proved with P4, on the page that calls it.

### P4. The start page (C3)

- **Owned files** (web only, under `web/src/pages/connected/`):
  - `start/valuation.ts`, `start/ValuationFields.tsx`, `start/contextSummary.ts`, `start/plain.ts`;
  - new `start/PublicPeers.tsx` and `start/publicPeersModel.ts`, adapted from the public-filings
    panel; `start/DocumentsStep.tsx`;
  - `start/ReviewSheet.tsx` and `start/ReviewStep.tsx` (the file line only);
  - `api.ts` (the three calls);
  - `start/goldenFixtures.ts`, `start/requests.golden/*`, and the tests that pin
    `cp_dr_public`: `start/valuation.test.ts`, `start/plain.test.ts`,
    `start/everythingSent.test.tsx`, `start/StartRun.basicAdvanced.test.tsx`,
    `ConnectedApp.options.test.tsx`, `ConnectedApp.sheet.test.tsx`;
  - new tests beside the new files.
- **Agent and reviewer:** `mx-feature`; `mx-precise`. No `mx-adversary`: this is page code.
- **Answer key:** `start/PublicPeers.answerKey.test.tsx`. A golden request changes only where the
  peer source value changes; any other difference is a finding.
- **Needs:** P3 (the routes).
- **Parallel:** P5. They share no file.
- **Stop:** D-09.
- **Tests:** the key, the new tests and the pinned tests above, with `vitest run <files>`.
- **Browser and Impeccable:** journeys 1 and 2 (the file line, the as-of refusal, the issuer
  refusal), at 1440, 1280 and 1024 px, on the candidate served by `proof/public_peers.py`. The
  design follows `DESIGN.md`: desktop only, blue accent.

### P5. The launcher: research stops discovering peers; Peer benchmark reads the file (C4, C5, C-06)

Two tasks, in this order, one builder at a time.

- **P5a (C4).** Owned files:
  - `src/deploy_workflow/owners/cpos_launch_prompts.py` and `owners/cpos_launch.py` (the three
    blocks and their wiring);
  - `src/deploy_workflow/model/handoff.py` (`require_peers`, the plan tool's peer fields);
  - `src/deploy_workflow/research/plan.py` (`peer_targets`, `is_peer_discovery`);
  - `src/deploy_workflow/research/weblookup.py` (the TDR.7 checks, only if D-08 removes them);
  - `docs/reuse/selected-methods/CPOS_REGISTER_SCOPE.md`, `docs/reuse/selected-methods/manifest.json`,
    `METHODOLOGY-REVIEW.md` (the hash and the dated entry);
  - `cases/context/research-minimal.json`; `proof/handoffs/CP-DR.md`, `proof/test_launcher.py`;
  - tests: `tests/test_cpos_launch.py`, `tests/test_cpdr_peer_pack_valuation.py` (rewritten to
    what remains, or removed with the reason in the report), `tests/test_cpdr_two_pass.py`,
    `tests/test_cpos_register_scope.py`, `tests/test_web_lookup_tools.py`,
    `tests/test_method_scripts_rest.py`, `tests/test_methodology_selection.py`.
- **P5b (C5, C-06).** Owned files:
  - `src/deploy_workflow/owners/cpos_launch.py` (the `--origins` argument, reading the record,
    the name and hash in the request, Peer benchmark's instructions);
  - `src/deploy_workflow/inbox/runs.py` and the one `prepare` call in
    `src/deploy_workflow/run_start/submissions.py` (passing the record file);
  - `src/deploy_workflow/model/handoff.py` (the `public-peers` entry given to the check);
  - `src/deploy_workflow/method_scripts_cp1c.py`, `src/deploy_workflow/credit_snapshot.py`,
    `src/deploy_workflow/run_expectations.py`;
  - `proof/handoffs/CP-1C.md` if the lead's proof needs it;
  - tests: `tests/test_method_scripts_cp1c.py`, `tests/test_credit_snapshot.py` and its
    fixtures, `tests/test_run_expectations_words.py`, `tests/test_run_expectations_documents.py`,
    `tests/test_inbox_runs.py`, `tests/test_cpos_launch.py`, `tests/test_coverage_peers.py`.
- **Agent and reviewers:** `mx-feature` for each task; `mx-precise` for each; `mx-adversary` for
  P5b (a path read from an argument, the hash match, a figure compared with a stated scale).
- **Answer key:** `tests/test_desk_peers_launch_answer_key.py`,
  `tests/test_desk_peers_check_answer_key.py`.
- **Needs:** P2 for P5a; P3 for P5b; D-08.
- **Parallel:** P4. They share no file.
- **Stop:** D-09. If the `--origins` carrier is already on the base when P5b is dispatched, P5b
  reuses it and builds none (PL-6).
- **Tests:** the two keys and the files above, in runs of a few files each so every run ends
  within `timeout 300`.
- **Browser and Impeccable:** journey 2's "no peer set" item, journey 3 (Peer benchmark lead and
  its trace drawer) and journey 5 (Credit Snapshot preview), on a canned run built from the F0
  handoffs. Journey 4 (Evidence, example 12) is proved here too, on a run that holds the file.

### P6. Search through Copilot's built-in tool (C7)

- **Owned files:**
  - `src/deploy_workflow/model/copilot_adapter.py` (the session's tools, the one permission kind
    if S2 found one, the search events);
  - `src/deploy_workflow/model/handoff.py` (the project's `web_search` tool removed; discovered
    addresses, the depth count and the after-the-fact screen fed from events; instruction text);
  - `src/deploy_workflow/research/websearch.py` (removed) and `research/plan.py`,
    `research/weblookup.py` where they name it;
  - `src/deploy_workflow/owners/cpos.py`, `owners/cpos_launch.py` (the Web line),
    `owners/cpos_launch_prompts.py` (the two-pass wording);
  - `src/deploy_workflow/run_start/submissions.py` (the review's search text);
  - web: `start/ReviewSheet.tsx`, `start/ReviewSheet.hostSearch.test.tsx`,
    `start/ReviewStep.test.tsx`, `api.ts`, `ConnectedApp.support.tsx`, `runProgressParts.tsx`,
    `start/customFixtures.ts`, `start/goldenFixtures.ts`;
  - `docs/work-pc/WORK-PC-INIT-AND-VALIDATION-PROMPT.md` (it names the retired variables);
  - tests: `tests/model/test_copilot_adapter.py`, `tests/test_cpdr_websearch.py` (removed with
    its subject), `tests/test_web_search_scope.py`, `tests/test_cpdr_two_pass.py`,
    `tests/test_cpdr_open_fetch_pdf.py`, `tests/test_handoff_loop.py`,
    `tests/test_run_start_submissions.py`, `tests/test_cpos_launch.py`,
    `tests/test_cpos_parallel.py`, `tests/test_credit_screening_pathway.py`,
    `tests/test_citation_markers.py`, `tests/model/test_gate.py`.
- **Not touched:** OpenAI's hosted search (`web_search_run`, `model/turn.py`, `model/providers.py`,
  `model/pricing.py`) and the redaction entry for the retired key.
- **Agent and reviewers:** `mx-feature`; `mx-precise`; `mx-adversary` (what a query can carry,
  which tools a session offers, the permission handler); `mx-invariants` (a page fetch that
  arrives before the search event that found its address; the depth count across a resumed
  attempt).
- **Answer key:** `tests/model/test_builtin_search_answer_key.py`,
  `start/ReviewSheet.builtinSearch.answerKey.test.tsx`.
- **Needs:** S2 passed and its facts in the ruling; F0b; P5 (shared files).
- **Parallel:** none. It shares files with P3, P4, P5 and P7.
- **Stop:** D-10. Also stop and report if any test shows a second built-in tool offered.
- **Tests:** the keys and the files above, in runs of a few files each.
- **Browser and Impeccable:** journey 2's search text, for a public and a private case, and the
  "search unavailable" line.

### P7. Filling figures Yahoo does not have (C6; D-07)

- **Owned files:**
  - `src/deploy_workflow/owners/cpos_launch.py` and `owners/cpos_launch_prompts.py` (the gap rows
    read from the file; the instruction naming peers and measures);
  - `src/deploy_workflow/research/weblookup.py` (a TDR.6 row that was not asked for is sent back);
  - `src/deploy_workflow/model/handoff.py` (passing what was asked to that check);
  - `src/deploy_workflow/method_scripts_cp1c.py` (the located figures read beside the file's);
  - `src/deploy_workflow/run_start/submissions.py` and web `start/ReviewSheet.tsx` (the line for
    non-US peers when search is not available);
  - tests: `tests/test_web_lookup_tools.py`, `tests/test_method_scripts_cp1c.py`,
    `tests/test_cpos_launch.py`, `tests/test_run_start_submissions.py`, the review's web test.
- **Agent and reviewers:** `mx-feature`; `mx-precise`; `mx-adversary` (a figure typed by a model
  into a table Peer benchmark reads: the quote rule, the not-asked-for rule, missing against zero).
- **Answer key:** `tests/test_desk_peers_fallback_answer_key.py`.
- **Needs:** P5; P6 merged or stopped at D-10; D-07 answered as recommended. If the owner rules
  D-07 the other way (a run-start SEC fill), this block is replaced and the change is shown to
  the owner before dispatch.
- **Parallel:** none.
- **Stop:** D-09. D-10 does not stop it.
- **Tests:** the key and the files above.
- **Browser and Impeccable:** journey 2's non-US fallback line; journey 3 again on a canned run
  whose Peer benchmark handoff uses one located figure, the drawer naming the retained page.

## Order, parallel work and pull requests

1. Approval of this spec and plan pair. `/advisor` on the plan.
2. S0 opened. S1 and S2 probes written and reviewed, then run (S1 beside S2). S0 frozen.
3. **PR-0, documents only:** the spec, this plan, the ruling and the dated notes. Merged on the
   owner's instruction; it is the approval of the rules.
4. **PR-1, "Desk public peers":** F0a, then P2, then P3, then P4 beside P5 (P5a before P5b).
5. **PR-2, "Built-in search":** F0b, then P6. Stacked on PR-1.
6. **PR-3, "Missing figures":** F0c, then P7. Stacked on PR-2, or on PR-1 if P6 stopped.
7. After the last merge: one owner-watched first live fetch for an issuer of the owner's choice
   (Yahoo only, no model), recorded in `VERIFICATION.md` with its scope; the next weekly full
   suite's result is read.

What may run at the same time: S1 with S2; P4 with P5; a reviewer beside the next builder.
P5a shares no source file with P3 and may start beside it when a worker is free; its change to
the start form's template can move tests P3 runs, so P3's builder is told. Everything else is
ordered by these shared files:

| File | Slices, in order |
| :--- | :--- |
| `run_start/public_peers.py` | P2, P3 |
| `run_start/submissions.py`, `tests/test_run_start_submissions.py` | P3, P5b, P6, P7 |
| `owners/cpos_launch.py`, `owners/cpos_launch_prompts.py`, `model/handoff.py`, `tests/test_cpos_launch.py` | P5, P6, P7 |
| `research/weblookup.py`, `research/plan.py`, `tests/test_web_lookup_tools.py`, `tests/test_cpdr_two_pass.py` | P5a, P6, P7 |
| `method_scripts_cp1c.py`, `tests/test_method_scripts_cp1c.py` | P5b, P7 |
| `start/ReviewSheet.tsx`, `api.ts`, `start/goldenFixtures.ts` | P4, P6, P7 |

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
   F0 answers (PR-1); the Peer benchmark lead and the Snapshot cells against the handoff (PR-1,
   PR-3); the review's search text against the ruling's constant (PR-2).
5. **Pre-merge review:** `mx-architect` on the PR diff, running `adversarial-reviewer` where the
   skill exists, else reviewing for correctness, security and requirement gaps, with CRITICAL,
   WARNING and NOTE read as High, Medium and Low.
6. **`/code-review` on the PR,** without waiting for the owner. It adds no round: only a High or
   Medium finding is acted on.
7. **`/security-review` on the PR.** All three code PRs touch sensitive code (an outside fetch
   and a path argument; what a search can send; figures a model types). It adds no round either.
8. **The PR body** carries the scoped pre-merge checklist, derived from the diff and verified
   against the current target head, and a `Not verified:` line. A stacked PR carries its
   checklist to the candidate that lands on `main`.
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

PR-0 is documents only. It skips steps 2 to 5; its one `mx-feature` review is its review, and
`/code-review` adds no round.

## Ceiling proposed for approval

- **Time:** 9 working days of work, not counting time spent waiting for the owner (answers,
  the two spike runs, merges). A backstop date of 23 December 2026, 18:00 GMT: at whichever comes
  first the coordinator stops dispatching and reports. One attempt runs for at most three hours.

  | Part | Working days |
  | :--- | ---: |
  | S0, the two probes, F0a | 1.25 |
  | P2 and P3 with their reviews | 1.75 |
  | P4 beside P5 | 1.5 |
  | PR-1 finish | 1 |
  | F0b, P6 and PR-2 finish | 1.75 |
  | F0c, P7 and PR-3 finish | 1.25 |
  | Allowance for fix rounds | 0.5 |
  | Total | 9 |

- **Workers:** at most three at once, of which at most two are builders.
- **Routes:** the `mx-*` agents above on the Claude subscription. If Fable capacity is exhausted,
  `mx-architect` runs on Opus at xhigh effort and the report says so.
- **Money:** USD 0 metered. No paid run. The build calls no model provider. The only outside
  calls are the two spikes, run or watched by the owner: S1's Yahoo requests (no account) and
  S2's few Copilot requests on the owner's seat.
- **Merge:** the owner, per PR.

## Decisions this plan makes (redirect by ID)

- **PL-1 Slices.** C1 and the layout are P2; C2 and the API are P3; C3 is P4; C4 and C5 are P5;
  C7 is P6; C6 is P7. There is no P1: the spec names P2 as the first build slice and P7 as the
  last, and F0 comes before both.
- **PL-2 One PR for P2 to P5.** The page's new default and the launcher that reads the file land
  together, so `main` never offers a peer source no module reads.
- **PL-3 Search after the launcher slice.** P6 does not depend on the peers in meaning, only in
  files. If the owner wants search first, the order becomes P6 then P2 onward, and PR-2 lands
  before PR-1.
- **PL-4 Probes are not shipped.** They live in the gitignored brief folder with their outputs.
- **PL-5 Answer keys** are written by `mx-scaffold` from the spec's tables and landed by the
  coordinator, so no implementer writes its own expected values.
- **PL-6 The `--origins` carrier** is built in P5b unless another plan has landed it first.
- **PL-7 One `VERIFICATION.md` entry per PR,** written at merge.
- **PL-8 Browser proof of the fetch** uses `proof/public_peers.py`, which gives the peers desk
  recorded answers through its `Wiring`. Production code gets no test switch.

## Not verified

- The owned files were read from the tree at the base. A file may turn out to be shared in a way
  only a builder's first read shows; the builder reports it and the coordinator reassigns.
- Which tests pin the removed blocks, the old default or the retired search beyond those listed.
- That the cloud session can run a browser for the proof. It has no Impeccable skill.
- That `react_frontend.serve` can take a `Wiring` for the peers desk without wider change.
- That the existing `HOSTED` tool spec fits what S2 finds.
- Everything S1 and S2 are to prove (the spec's list), and Yahoo's terms.
- The day estimates. No slice of this size has been timed on these routes in this repository.
- No GitHub search for similar code was made: `gh` is absent in this session.
- Whether the free-market-sources work or the design branch is editing any owned file now.
