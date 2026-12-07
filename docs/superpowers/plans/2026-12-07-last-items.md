# Plan: last items (launcher fields, RV v3, refresh, click-through, cost gating, Teams cards)

**Status:** revision 8, 2026-12-07: revision 7 re-based on `799803503`. A re-baseline only: no
decision, answer key or PR order changed. The re-read changed citations, replaced the open-PR
overlap notes, added one test file to B4.2's list and one condition to C-a's sub-session (§5),
and found what spec F19 records about D413 (§2 step 9). Revision 7 was revision 6 with the three
Medium findings of `/advisor`'s
re-check applied (N1: the run page and the report record hide cost by role in C-b1; N2: the
Coverage asset-class line ships in B1a; N3: B2.4 ships in B3b) and a written fallback for the
meta route (§2 step 4). Revision 6 was revision 5 re-based on `8bd79fb4c` with `/advisor`'s
findings applied (`.superpowers/sdd/2026-12-07-last-items/13-advisor-findings.md`: H1–H3, M1–M7,
L2–L5) and the coordinator's D414 and D415. The owner's decisions (D352–D366, D377–D379, D386,
D388, D389, D399–D401, D406, D408–D410, D412, D413, the schedule ruling and the history ruling)
are recorded in the ruling (`docs/rulings/2026-12-07-last-items.md`); D381–D384, D411, D414,
D415 and the B4.1 review ruling are the coordinator's. Nothing is dispatched until PR 0 lands.
**Spec:** `docs/superpowers/specs/2026-12-07-last-items.md` (sections and `AK-*` keys cited below).
**Base:** `origin/main` `799803503` (#570, #571 and #572 merged; #572 carried #508, #509,
#557–#559 and #562). **Sequencing (D365):** start on main; no PR is open at `799803503`, so
nothing is left to rebase onto. **xloop:** no (D366). `/advisor` ran on revision 5 and
re-checked revision 6 (all of H1–H3 and M1–M7 fixed; N1–N3 applied in revision 7); revision 8 is
a re-baseline only, and `/advisor` has not read it.
**Briefs:** `.superpowers/sdd/2026-12-07-last-items/` (gitignored).

## 1. Prior-art record (from the coordinator's inputs, 2026-12-07)

| Search | Found | Decision |
|---|---|---|
| This repo, issuer-to-RV matching | `src/deploy_workflow/rv_matching.py` (`match_issuers`, FIGI then name) | Reuse as is for the issuer's own loans |
| This repo, peer comparison | Coverage ruling §1.5 `D-13` comparator, `react_frontend/coverage_engine/analytics.py:218-329`; seniority and rating helpers `react_frontend/coverage_market.py:64-151` | Repurpose: representative-tranche rule, self-exclusion, three-issuer minimum; helpers move to `src/deploy_workflow/rv_dimensions.py` |
| This repo, Credit Snapshot peers | `credit_snapshot.py:1470-1575` (`_peers_of`, `_peer_market`, `_named_peers`) | Adapt: the peer table takes the run's RV peer rows, the first ten (D384, D410); main's named-peer list is reused unchanged for the Valuation peers block (spec §3.4A) |
| This repo, computed Snapshot cells | `_Maker` (`credit_snapshot.py:804-869`); the Model sheet's computed figures (`credit_snapshot_model.py:184`) | Reuse the `computed` kind and its Sources line for the peer Mid (D409) |
| This repo, CP-1C public peers | `research/peers.py` | Out of scope for RV peers (D360); the Public-rows candidate feed is follow-up F1 (spec §4.6) |
| This repo, name link | `workbench/IssuerInspector.tsx:314-315` (the legacy grid's link is deleted on main) | Adapt into one `IssuerNameLink` |
| This repo, Workbench RV status | `workbench/ScopeBar.tsx:226-228` ("RV Book loaded"), fed by `GET /connected/coverage/meta` (`coverage_engine/service.py:222-240`) | Reuse as the host of the refresh time, read time and stale state (spec T-12) |
| This repo, scheduled work and refresh | The market desk's worker loop and admin actions (`react_frontend/market.py:261-284`, `:2796-2815`); `sector_rv_refresh.refresh_workbook` (`:861-894`) | Reuse both for the scheduled refresh; no new scheduler |
| This repo, exclusive file creation and store links | `run_inputs.py:542` (`O_EXCL`), `market.py:1304` (`_refuse_links`) | Reuse for the write-back (spec T-9) |
| This repo, snapshot history | `react_frontend/market_history.py:224-266` (`record_snapshot`) | Adapt: a dated `refresh_time` source and the day's-snapshot rule (spec T-11) |
| Public GitHub, `gh search repos "leveraged loan relative value"` | 0 | — |
| Public GitHub, `gh search repos "bond peer comparable selection spread"` | 0 | — |
| Public GitHub, `gh search code "LN_TRANCHE_SIZE"` | 1 notebook, a BQL reference | Not reusable |

Decision: no public candidate; build on the in-repo code. One dependency change: `tzdata`,
already locked, becomes a declared dependency (spec F17). Its decision record is written by
`mx-architect` before B4.1 is briefed. An empty search does not prove nothing exists. No GitHub
search was run for the schedule, the holiday calendar, the write-back or the static-field rule
(B4.8); the coordinator runs one before B4 is briefed and records it.

## 2. Pre-flight (coordinator, before the first dispatch)

1. Revision 3's questions are answered (D406, D408–D411) and revision 4's seven readings are
   settled (ruling §5). Assign IDs to the schedule ruling, the history ruling and the B4.1
   review ruling; the documents name them in words until then.
2. Record from `799803503` into brief A1: the `content_hash()` of every context JSON (they live
   under `cases/`: `cases/context/primary-full.json`, `cases/context/research-minimal.json`,
   `cases/cpdr-context-cutoff/context.json`, not under `tests/`) and of the 21 web request
   goldens (AK-L1; the expected values are recorded here). Any hash recorded at `024cdd970` is
   void: #571 changed all 21 goldens. No context JSON and no request golden is in
   `git diff --name-only 8bd79fb4c 799803503`, so a hash recorded at `8bd79fb4c` still holds.
3. No PR is open at `799803503` (the coordinator, 2026-12-07). #508, #509, #557, #558, #559 and
   #562 landed inside #572 (merge `672528e3b`); #570 and #571 were merged before it. Closed:
   #495, #498, #506, #549, #553. So §4 has no overlap with an open PR; each of its notes states
   that and the same-file sequencing left between this plan's own PRs. Before each PR's first
   dispatch run `gh pr list --state open` and, for any PR it lists, `gh pr diff <n> --name-only`
   against the task's files; and re-read the task's cited lines if `origin/main` has moved.
4. Confirm: `src/` never imports `react_frontend/`; how the library index and evidence record
   are served (spec C6); the list of admin routes (C7); whether run events carry amounts; the
   importers of `runFigures.ts` that draw a figure (C4c; §4 lists them, the same files at
   `799803503` as at `8bd79fb4c`);
   how `RunProgress.tsx` and `report/Record.tsx`, which read no account today, learn the
   account's `profile_type` (C4c; `readAccount`, `ConnectedApp.tsx:317-322`); the store's
   migration steps for new
   tables and a new `rv_snapshots` column (`market.py` `_bring_to_shape`, `_migrate`,
   `_expected_columns`); how the commit of a scheduled read can know which parsed cells hold
   Bloomberg formulas (spec T-10, S-D6); how the meta route reaches the desk for `stale` and
   `scheduledRefresh` (`CoverageService` holds no desk; `LiveDeps.market_desk`,
   `live_builder.py:40-46`); where the Workbench draws a history point's badge besides
   `MonitorMoversCard.tsx:121`; that `tools/teams_brand_images.mjs` runs here. Already settled
   at `8bd79fb4c`, in files that have not changed since: every `rv_book._ROW_COLUMNS` header
   must be in the vocabulary
   (`tests/test_coverage_vocabulary.py:236-241`); stored `date_source` labels are validated at
   `market.py:1060`; the Workbench name sites are listed in spec §5 (re-read at `799803503`).

   Fallback for the meta route, if that check fails. The first choice is spec T-12's:
   `make_coverage_service` (`live_builder.py:666-703`) already holds `deps.market_desk`, so it
   hands `CoverageService` one more callable, as it hands `key_builder` (`:693`), and `meta`
   calls it for `stale` and `scheduledRefresh` when it answers; the service class still names
   no desk. If the desk cannot be read while a meta request is answered, B4.7 holds both in the
   cached snapshot payload beside `rvLoaded` instead, written by `build_live_universe` from
   what `prepare` reads from the desk whenever a request names no revision (`:670-674`; the
   latest attempt is added to that read), and `SnapshotKey` (`snapshot_store.py:27`; built at
   `live_builder.py:209-222`) gains two fields: the desk's stale flag (`Snapshot.stale`) and
   the latest attempt's London date, slot and status, None when there is none. Revision rule:
   a lapsed interval, or a slot that ends `failed`, `interrupted` or `stored only`, changes the
   key and so makes a new Coverage revision although no book was stored; a request that names
   an earlier `snapshotRevision` is answered with that revision's values, as the payload's
   other meta fields are. `meta` still drops `scheduledRefresh` for a non-Admin with C3a's
   gate function when it answers, whatever the payload holds. The cost is one rebuild of the
   universe per account for each such change. AK-D16 and AK-D19 hold either way; under the
   fallback B4.7's test also asserts that a failed slot changes `snapshotRevision`. The
   coordinator records which was taken in brief B4.7 before B4d is briefed; spec T-12 allows
   both.

5. `tests/test_repo_rules.py` checks none of the `AGENTS.md` bullets this work amends. It checks
   the line caps (`:205-216`), the tracked workbooks (`:260-265`) and workbook writers under
   `src` and `apps` only (`:305-314`). So no test proves an amendment's wording: the F reviewer
   reads each against ruling §3. `AGENTS.md` is 200 lines, at the cap of
   `test_instruction_files_thin` (spec F18): write each amendment's exact wording and wrapping
   into its brief so the file gains no line. Run the workbook-writer detection over
   `react_frontend/` at the base and record what it finds, before B3.3 extends the scan there
   (spec §3.5).
6. `gitnexus status`; where indexed, `impact` on `Identity`, `parse_rv_book`, `first_rows`,
   `prepare_sources`, `refresh_workbook`, `_apply_sector_rv`, `_resume_sector_rv`,
   `seniority_group`, `dynamic_benchmark`, `record_snapshot`, `Desk._read_book`,
   `Desk._commit_read`, `Desk._run`, `CoverageService.meta`, `build_live_universe`,
   `_named_peers`, `market_sheet`, `run_activity.reply`, `started_card`; put each blast radius
   in its brief.
7. Docs into briefs. Brief B4.1: SIFMA's published US holiday recommendations (full closes) for
   2026 and 2027, fetched from sifma.org with no project detail in the request; the seed list
   is copied from that page, not from memory. `zoneinfo` is stdlib and needs no fetch. If D2's
   tool needs a public-library API new to the repo, fetch it into brief D2 first.
8. Ask the owner, for the Work PC (the three marked answers are gate D414, §2A): a sanitised
   copy of the v3 workbook's header rows (no prices needed) to check AK-R1..R3; which columns
   hold Bloomberg formulas; whether the book links to other workbooks; **where the file lives**
   (local disk, network share, synced folder); whether the desk keeps it open and **whether the
   saved file can be read while Excel has it open** (D406); **whether the refresh command can
   restrict a refresh to rows and to columns**; how long a whole-book and a market-only refresh
   take (spec S-D2). Until then the v3 fixtures are synthetic and labelled so.
9. Read into brief B3.5: `credit_snapshot_workbook.py:1329-1341` (`_as_put`: a cell in a market
   column), `credit_snapshot_formulas.py:1392-1430` (`_peer_rows` in the loan and bond blocks),
   the `pe.FIGI` and `pe.TOKEN` patterns, how a located `computed` cell gets its basis and
   Sources line (`credit_snapshot.py:837-840`; `_Maker.computed`, `:858-859`, takes neither), how
   a decimal cell is read, and the cells below the peers table where the Valuation peers block
   goes; correct AK-S1, AK-S3 and AK-S6's literals if they do not fit. D413 rests on the
   Evidence page and the trace drawer showing a pinned `.csv` source's rows. Read at
   `799803503`, not run (spec F19): the run's Evidence page and the Evidence Hub
   (`/connected/library/evidence`, now on the base) list such a source as a file and do not draw
   its rows, and the trace drawer shows a citation's quote or excerpt. The owner answered with
   D421: the run's Evidence page gains a download link for the pinned extract (the file as
   saved; rows not drawn in the app), built in B3.2 (PR B3b), answer key AK-F16. A run with a
   pinned `.csv` source, opened in a browser, confirms the F19 reading first if one can be made
   offline.
10. Size (L4). C-b, B3a, B4c and B4d were estimated at 780 to 800 lines, each out by up to
    half, so they take their named split by default (§4). Before briefing each, re-estimate it
    from the brief's file list at the then-current base; the halves ship as one PR only when the
    measured diff is at most 800. Revision 7's moves put B1a (820) and C-b1 (910) over the cap
    by estimate, so they take their named split by default as well; each split keeps a refusal
    or a gate in the same PR as the consumer line or page it needs (§4).

## 2A. Gate D414: Work PC answers before B3 and B4 are briefed

No B3 or B4 brief is written until the owner's answers to the three marked questions of
pre-flight step 8 are recorded in `.superpowers/sdd/2026-12-07-last-items/` and cited in the
brief: (a) the refresh command can restrict a refresh to listed rows, and to listed columns;
(b) the saved file can be read while Excel has it open; (c) the file is on a local disk, a
share or a synced folder. PR 0, A, B1, B2, C and D do not wait. A "no" to (b) or a synced
folder in (c) goes back to the owner (D406, D399; §7) before B4a.

Whole-book fallback (outline only: it replaces D378 and D386 and relaxes D358, which are the
owner's, so it needs the owner's ruling before any brief rests on it; the coordinator prepares
that ruling). If the command cannot restrict a refresh to rows, every refresh is the whole
book: a run sends `scope="book"` with no rows file and `bdp_cells` equal to the book's count,
and the outside-the-request check has nothing to compare. The selection, the two-CSV extract,
receipt `/2`, resume and Credit Snapshot (B3.2 to B3.6) are unchanged, because they read the
refreshed workbook, not the request. Every scheduled slot is `book` as well: B4.4's `market`
scope, the column list and the static-field store (B4.8, D412) are not built, and AK-D2, AK-D8
(first half), AK-D21 and AK-D22 are rewritten. The cost is Bloomberg usage: the whole book's
cells per run and four times a day, instead of about 100 cells per run and the market fields
after 09:00. If rows can be restricted but columns cannot, B3 is built as written and only the
B4 half of this fallback applies. The fallback ruling must also say whether a run may read the
latest scheduled refresh instead of refreshing the book again.

## 3. Rules every brief and reviewer prompt carries

No stub or fake value standing in for real behaviour. No catch-all hiding a failure unless the
fail-open is documented and logged. The task's `AK-*` rows are the answer key: the implementer
writes tests asserting them and does not edit the expected values or weaken the comparison. A
code fix starts with a test that fails for the reported cause. No test exhausts an OS limit.
Every report ends with `Not verified:`. Targeted tests only, each run within five minutes (the
Bash tool's timeout; this Mac has no `timeout` binary). Gate: `uv run python tools/quality_gate.py`.
A task that edits a file under `web/` (A3, B2.3, B3.2, B3.6, B4.2, C1, C2, C4a, C4b, C4c) also runs
`npm --prefix web run lint`, `npm --prefix web run typecheck` and vitest on the test files its
row names (`npm --prefix web exec vitest run <files>`), and reports each exit code
(`docs/QUALITY-GATE.md:178-194`). A PR lands green: a task that turns an existing test red
ports that test in the same PR, on the coordinator's written instruction where it is an answer key.

## 4. Pull requests and tasks

Reviewer legend: P = `mx-precise` task review; A = `mx-adversary` (sensitive code only);
F = `mx-feature` scoped re-review or docs batch.

Size. Each PR is at most 800 changed lines (lock files excluded), measured with the gate command
before it is opened. PR 0 is docs only (about 1,574 added lines) and is exempt from the cap. The figures below are the architect's estimates of source plus tests; none
was measured and each may be out by half. There are twenty slices and PR 0. Two adjacent slices
may ship as one PR when their measured total is at most 800; a slice that measures over 800
takes its named split, and the six of pre-flight step 10 take theirs by default.

| PR | Tasks | Estimate | If over 800 |
|---|---|---|---|
| 0 | 0.1 | docs | — |
| A-a | A1, A2 | 490 | A2 moves to A-b |
| A-b | A3 | 530 | goldens ship first as their own PR |
| B1a | B1.1, B1.4 | 820 | by default the additive v3 parse (R1–R6, R10) with both consumer lines (`market_match.py:107`, `live_market.py:436-437`) first; the v2 refusal (R7), the ported fixtures and B1.4 second, so the refusal never lands ahead of a consumer line |
| B1b | B1.2, B1.3 | 360 | — |
| B2a | B2.1 | 300 | — |
| B2b | B2.2 | 640 | property tests follow in B2c |
| B2c | B2.3 | 550 | the search route ships first |
| B3a | B3.1, B3.3 | 780 | by default B3.3 ships with B3b |
| B3b | B3.2, B2.4 | 750 | resume ships with B3c |
| B3c | B3.6, B3.4 | 310 | — |
| B3d | B3.5 | 700 | the Valuation peers block ships alone |
| B4a | B4.4, B4.5 | 760 | B4.4 ships alone |
| B4b | B4.6, B4.8 | 730 | B4.8 ships alone |
| B4c | B4.1, B4.3 | 780 | by default the holiday list and its action ship second, with B4.3 |
| B4d | B4.7, B4.2 | 780 | by default B4.7 ships alone, first |
| C-a | C1, C2 | 650 | C2's sites other than the Screener ship second |
| C-b1 | C3a, C4a, C4c, C5 | 910 + about 120 for D424/D425 (not measured) | by default the run half ships second: C3a's run-detail reply (`run_activity.py` figures, AK-C4) with C4c; the gate module, the context and summary replies, the Submit binding, C4a and C5 first. No split puts a reply's gate and its page in different PRs |
| C-b2 | C3b | 400 | — |
| C-c | C4b | 90 | — |
| D | D1, D2 | 450 | — |

### PR 0 — ruling (docs only)

| Task | Files | Agent | Review | Notes |
|---|---|---|---|---|
| 0.1 | `docs/rulings/2026-12-07-last-items.md` (section 5 as the owner settled it: D412, D413, five defaults standing; D414, D415) | controller | F (batched) | Lands first. Each amendment of ruling §3 to `AGENTS.md` or to an earlier ruling travels with the PR that makes it true (B1a, B3b, B3c, B3d, B4c, C-b1, D), each adding no line to `AGENTS.md` (spec F18). |

### PRs A-a, A-b — launcher fields (spec §1)

No open PRs at `799803503`. `react_frontend/__init__.py` (A2) and
`web/src/pages/connected/api.ts` (A3) are as merged by #572; `/connected/context` is at
`__init__.py:397-401`. `context.py`, `market_match.py`, the files under `start/` and the 21
goldens did not change between `8bd79fb4c` and `799803503`. Same-file sequencing inside this
plan, in §5's order: `react_frontend/__init__.py` (A2, then C3a), `react_frontend/market_match.py`
(A2, then B1.1, B2.3), `src/deploy_vii/context.py` (A1, then B2.3), `api.ts` (A3, then C4c if it
needs it, B2.3, B3.6), `start/ContextStep.tsx` (A3, then B2.3) and `start/intake.ts` (A3, then
C4a). After any rebase re-run the task's tests and re-record the browser evidence.

| Task | Files | Agent | Review | Tests | Key | Depends |
|---|---|---|---|---|---|---|
| A1 Identity contract | `src/deploy_vii/context.py`; `tests/test_deploy_vii_context.py`, new `tests/test_identity_fields_answer_key.py` | mx-feature | P | the two test files; `tests/test_context_*.py` | AK-L1..L7 | — |
| A2 Service: BICS list, match loans | `react_frontend/__init__.py`, `react_frontend/market_match.py`; `tests/test_market_match_answer_key.py`, `tests/test_market_match_http.py` | mx-scaffold | P | those files | AK-L8, L9 (service half), L10 (reply half) | — |
| A3 Launcher page | `start/ContextStep.tsx`, `start/plain.ts`, `start/intake.ts`, `start/intakeHooks.ts`, `start/contextSummary.ts`, `web/src/pages/connected/api.ts`, `start/requests.golden/*` | mx-feature | P | the start folder's tests; lint, typecheck | AK-L8..L12 | A1, A2 |

A3 golden rule: the permitted golden diff is spec §1.3's, nothing else; the reviewer reads the
golden diff line by line. A3 is analyst-visible: browser run on the candidate, Impeccable on
the rendered Issuer details, fidelity note in `VERIFICATION.md`.

### PRs B1a, B1b — RV v3 parser, header search, consumers (spec §2, §3.2)

No open PRs at `799803503`. `coverage_engine/live_market.py` (B1.1) is as merged by #572, whose
hunks there are in `portfolio_data` (`:487-505`); `_recommendation_instrument` (`:432-440`) is
as at `8bd79fb4c`, and brief B1.1 cites it there. `libraryTable/adapter.ts` is as merged too
(the `NO_ROW` comparison is at `:154-162`); B1.3 runs its tests and does not edit them.
`rv_book.py`, `sector_rv_refresh.py`, `rv_matching.py`, `bics_sectors.py`,
`coverage_vocabulary.py`, `market.py` and `market_history.py` did not change between the bases.
Same-file sequencing inside this plan: B1.1 edits `react_frontend/market_match.py`, which A2
edits, so B1a starts after A-a merges; `rv_book.py` (B1.1, then B4.6), `sector_rv_refresh.py`
(B1.2, then B3.1, B3.6, B4.4), `credit_snapshot.py` (B1.2, then B3.5) and
`react_frontend/market.py` (B1.3 if it needs it, then B4.6, B4.8, B4.1, B4.7) follow §5's order.

| Task | Files | Agent | Review | Tests | Key | Depends |
|---|---|---|---|---|---|---|
| B1.1 v3 parse, aliases, new columns in the vocabulary, v2 refusal, stored labels, no date from B2 (D400), USD (D401), the Coverage asset-class line (R10; revision 7, N2), and the tests the refusal turns red | `src/deploy_workflow/rv_book.py`, `src/deploy_workflow/coverage_vocabulary.py`, `react_frontend/market_match.py:107` (`eligible`), `react_frontend/coverage_engine/live_market.py:436-437` (`_recommendation_instrument`: a `loans` row with a Loan Type is a loan), `tests/rv_book_workbook.py`, new `tests/test_rv_book_v3_answer_key.py`; `tests/test_rv_book_v2_answer_key.py` retired to refusal cases; ported fixtures in `tests/test_market_history_answer_key.py`, `test_market_match_answer_key.py`, `test_market_match_sector_limit.py`, `test_pr458_low_findings.py` | mx-feature | P | `tests/test_rv_book*.py`, `tests/test_coverage_vocabulary*.py`, the four ported files, `tests/test_market_store_corrupt.py`, `tests/test_live_builder.py` (AK-R13, beside `:641`) | AK-R1..R11, R13 | A-a |
| B1.4 Rule text for the layout | `AGENTS.md` (sixth exception: `Loans` + `Index & Sector RV`), `docs/rulings/2026-12-05-coverage-workbench-and-rv-book.md` (dated pointer at §3.1 to ruling §3) | controller | F | `tests/test_repo_rules.py` (line cap only) | ruling §3 | B1.1, same PR |
| B1.2 Header search (test first: row-5 header fails on main) | `src/deploy_workflow/sector_rv_refresh.py` (`first_rows` and its three callers), `src/deploy_workflow/credit_snapshot.py:3131-3158` and `market_sheet`'s start row (`:3241-3246`) | mx-feature | P | `tests/test_sector_rv_refresh.py`, `tests/quality_loop/test_f_dlv1_007.py`, `tests/quality_loop/test_f_dlv1_022.py`, `tests/quality_loop/test_snapshot_fix_edges.py`, Credit Snapshot RV tests | AK-F9 | — |
| B1.3 Remaining consumers (spec §2.2): every "no change, verified by" row | `react_frontend/market.py` only if a stored label needs it; no other source file (the R10 asset-class line is B1.1's) | mx-feature | P | `tests/test_coverage_market.py`, `tests/test_sector_taxonomy.py`, `tests/test_market_history_guards.py`, the Coverage engine tests on the v3 fixture, `libraryTable/runSector.key.test.tsx`, `libraryTable/adapter.key.test.ts` | AK-R12; AK-R13 run again, unedited | B1a |

B1.1 refuses v2 books, which turns the v2 answer key and the v2 fixtures of four consumer test
files red, and the ported match fixtures need `eligible` to admit `loans`. So those changes ship
in B1a with the parser (revision 5 had them in B1b, which would have landed B1a red). They are
made on the coordinator's written instruction in brief B1.1 (which cases become refusals, which
constants swap), not at the implementer's discretion.

Revision 7 (N2): the asset-class line of `live_market.py:436-437` ships in B1.1 too, as
`market_match.py:107` does. Revision 6 had it in B1.3: with the two-tab layout refused in B1a,
every loan of a `Loans` book would have had no asset class until B1b merged, so Coverage would
have drawn no proposal for it (`_recommendation_instrument` returns None, `:439-440`). The line
lands with its key, AK-R13, in a test that fails first. #572 is merged: its hunks in that file
are in `portfolio_data` (`:487-505`) and leave `:432-440` as they were (re-read at `799803503`).

Every "no change, verified by" row of spec
§2.2 is run in B1.3 and its exit code reported; a row whose named test does not exist is
reported, not skipped.

### PRs B2a–B2c — peer selection (spec §4)

No open PRs at `799803503`; `coverage_market.py` and `coverage_engine/analytics.py` did not
change between the bases. Same-file sequencing inside this plan: B2.3 shares `ContextStep.tsx`,
`context.py` and `market_match.py` with A, `ReviewStep.tsx` with C4a and `api.ts` with A3 and
C4c, so B2c starts after A-b and C-b1 merge.

| Task | Files | Agent | Review | Tests | Key | Depends |
|---|---|---|---|---|---|---|
| B2.1 Move the shared helpers | new `src/deploy_workflow/rv_dimensions.py`; `react_frontend/coverage_market.py`, `coverage_engine/analytics.py` (import from it) | mx-scaffold | P | `tests/test_coverage_market.py`, the analytics tests | no behaviour change: existing tests pass unedited | B1b |
| B2.2 Selector (pure), added and picked loans | new `src/deploy_workflow/rv_peer_selection.py`; new `tests/test_rv_peer_selection_answer_key.py`, `tests/test_rv_peer_selection_properties.py` (`hypothesis`) | mx-feature | P | the two files | AK-P1..P6, P9..P11 | B2.1 |
| B2.3 Override: context, search route, page, summary | `src/deploy_vii/context.py` (`market_peers`), `react_frontend/market_match.py` (loans route), `start/RvPeers.tsx` or `ContextStep.tsx`, `start/ReviewStep.tsx`, `web/src/pages/connected/api.ts` | mx-feature | P | context tests, `tests/test_market_match_http.py`, start folder tests; lint, typecheck | AK-P7, P8, spec §4.3, §4.4 | A-b, C-b1, B2.2 |

B2.2 is a deterministic calculation: property tests are required, and mutation testing
(`mutmut`) runs on `rv_peer_selection.py` at the branch review, survivors killed or justified
in the PR. B2.3 is analyst-visible. B2.4, the coverage ruling's §1.5 pointer, is in B3b's table
(revision 7, N3).

### PRs B3a–B3d — selective refresh, the run extract, Credit Snapshot peers (spec §3)

Gate: D414 (§2A). No open PRs at `799803503`. #572's merged hunks in `owners/cpos_launch.py`
are the CP-8 pack sizing (`_projected_pack_bytes`, `_prepare`); the Sector RV functions moved
down one line and are otherwise as at `8bd79fb4c`, and `tests/test_cpos_launch.py` changed one
pinned method hash. Same-file sequencing inside this plan: B3.2 and B3.6 edit
`run_start/submissions.py`, which C3a and C3b edit: B3b starts after C-b2 merges. B3.5 edits
`credit_snapshot.py`, which B1.2 edits: after B1b. B3.6 edits `api.ts` after A3, C4c and B2.3.

| Task | Files | Agent | Review | Tests | Key | Depends |
|---|---|---|---|---|---|---|
| B3.1 Row-list contract, `scope`, reply rule, verification, receipt `/2` | `src/deploy_workflow/sector_rv_refresh.py`; `tests/test_sector_rv_refresh.py`, new `tests/test_sector_rv_selective_answer_key.py` | mx-feature | P + A (D383) | those files; `mutmut` on the row-list and command-line builders | AK-F1..F7, F10, F11 | B1b, D414 |
| B3.2 Run selection, extract pinning and resume | new `src/deploy_workflow/rv_run_selection.py`; `owners/cpos_launch.py` (`_resume_sector_rv`, `_sector_rv_check`, `_apply_sector_rv`, `:860-996`; receipt write `:2025-2026`); D421's download link: `web/src/pages/connected/report/EvidenceSources.tsx`, `src/deploy_workflow/credit_os/evidence.py` (`:705-757`) | mx-feature | P | launch RV tests; the Evidence page tests (`web/src/pages/connected/report/EvidenceSources.test.tsx`) | AK-F8, F13, F14, F16, spec §3.4 | B2b, B3.1 |
| B2.4 Rule text (from B2b; revision 7, N3) | `docs/rulings/2026-12-05-coverage-workbench-and-rv-book.md` (dated pointer at §1.5 to ruling §3) | controller | F | — | ruling §3 | B3.2, same PR |
| B3.3 Rule test: Coverage starts no refresh; workbook-writer scan extended to `react_frontend/` (spec §3.5) | `tests/test_repo_rules.py` (`:305-314`) or a new test beside it | mx-scaffold | P | that file | AK-F12 | — |
| B3.4 `docs/TODO.md` item 26 text, Work PC acceptance steps | `docs/TODO.md:90` | controller | F | — | spec §3.6 | B3.1 |
| B3.5 Credit Snapshot: the first ten RV peer rows (D384, D410), computed Mid (D409), Valuation peers block (D410) | `src/deploy_workflow/credit_snapshot.py` (`market_sheet`, `_Run.rv_peers`, `_named_peers`, `_peers`, `_peer_market`, the Mid function, the new block); `credit_snapshot_workbook.py` and `credit_snapshot_formulas.py` for the new block's rows and a computed Mid, as pre-flight step 9 shows; new `tests/test_credit_snapshot_rv_peers_answer_key.py` (with the `hypothesis` property of spec §3.4A); `AGENTS.md` ninth exception and the CS-R6, CS-R10, CS-R11 wording in `docs/rulings/2026-12-03-credit-snapshot-redesign.md` by the controller | mx-feature | P | the new file, the Credit Snapshot peer and workbook tests, `tests/test_repo_rules.py`; `mutmut` on the Mid function | AK-S1..S6, spec §3.4A | B3.2 |
| B3.6 What is shown: expectations, readiness, instructions, banner, summary | `run_expectations.py:882-943` (texts only); `run_start/submissions.py` (`_rv_readiness`, `:968`); `sector_rv_refresh.py` instruction texts; `start/SectorRvBanner.tsx`, `web/src/pages/connected/api.ts` | mx-feature | P | run-start RV tests, run-expectations tests, start folder tests; lint, typecheck | AK-F15, spec §3.1, §3.4 | B3.2, C-b2 |

`rv_run_selection.py` exists because `rv_book` imports `sector_rv_refresh` (`rv_book.py:28`),
so the refresher cannot import the parser. B2.4's pointer says the `D-13` rules are also used to
choose a run's market peers. That becomes true when a run calls the selector, which B3.2 wires
into the launch (`_sector_rv_check`); B2.2 is a pure module, and no B2 task's file list holds a
production caller of it. So the pointer ships in B3b with B3.2 (revision 6 had it in B2b),
under ruling §3's "never before". D383: the adversary's brief for B3.1 names the trust
boundary row of spec §3.3 and asks for workbook content that reaches `argv`, a row list the
command line does not carry, and a reply that passes with cells outside the request changed.
Mutation testing runs on the functions that build the rows file and the argument list, survivors
killed or justified in the PR. `/security-review` runs on B3a. B3.5 is a presentation change to
the one generated workbook: its fidelity check goes in `VERIFICATION.md`. It adds one computed
figure, the peer Mid (D409): a deterministic calculation, so its property test and mutation
testing are required; every other cell is copied as written or left to the analyst. B3.6 is
analyst-visible. The full peer set gets no page of its own (D413): no task builds one.

Built, not done, until the owner's Work PC acceptance (spec §3.6): the reports and the ledger
lines say so.

### PRs B4a–B4d — scheduled whole-book refresh (spec §3A)

Gate: D414 (§2A). No open PRs at `799803503`. `coverage_engine/live_builder.py` (B4.7) is as
merged by #572, ten lines longer above the cited sites (`rvLoaded` is at `:651`); `market.py`,
`market_history.py`, `coverage_market.py`, `MarketFileSettings.tsx`, `workbench/ScopeBar.tsx`
and `workbench/workbenchTypes.ts` did not change between the bases. Same-file sequencing inside
this plan: `market.py` is also edited by B1.3, and `sector_rv_refresh.py` by B3.1 and B3.6, so
B4 runs after B3 in the same session. B4.2 stays out of `workbench/CoverageWorkbench.tsx`, which
C2 edits: the status is its own component with its own test file. It does edit one assertion of
`CoverageWorkbench.shell.test.tsx`: that test expects the text "RV Book loaded" (`:120`), which
spec T-12 replaces, so B4.2 ports it (§3: a PR lands green). Revision 7 kept B4.2 out of that
file only because #562 and #572 were editing it. C2 ports other lines of the same file, so C-a
and B4d meet in it: §5. B4a and B4b add code with no production caller
until B4c; their PR bodies say so, and nothing in them is a stub.

| Task | Files | Agent | Review | Tests | Key | Depends |
|---|---|---|---|---|---|---|
| B4.4 Refresher scopes `market` and `book`: columns in the request and rows file, the outside-the-request check by column | `src/deploy_workflow/sector_rv_refresh.py`; `tests/test_sector_rv_selective_answer_key.py` | mx-feature | P + A (D383's boundary) | that file; `mutmut` on the column request and the rows-file builder | spec §3.3; AK-D2 and AK-D7 (counts), AK-D8 (first half) | B3.1, D414 |
| B4.5 Write-back: can-write and open-book checks, same-workbook check, previous copy, exclusive new file, replace, the store-only outcome when an open book refuses the replace (D406), read-back and restore | new `react_frontend/market_writeback.py`; new `tests/test_market_writeback_answer_key.py` | mx-feature | P + A (D415) | the new file; `mutmut` on `market_writeback.py` | spec T-6 (file checks), T-9; AK-D8 (second half), D9, D10 | B1a, D414 |
| B4.6 History: `refresh_time` source, stamp, `refresh_slot`, the day's snapshot in D408's slot order, time label and badge | `src/deploy_workflow/rv_book.py` (`DATE_SOURCES`, `:44-46`), `react_frontend/market_history.py` (`:224-266`), the store shape in `react_frontend/market.py`, the history readers that carry the label; `tests/test_market_history_answer_key.py`, new `tests/test_market_history_refresh_day.py` (`hypothesis`) | mx-feature | P | those files, `tests/test_market_history_guards.py`; `mutmut` on the day's-snapshot function | spec T-11; AK-D11..D13, D17 | B1b |
| B4.8 Static fields from the store (D412): the kept full-field set and its upgrade, the rule that fills a `market` read from it, its notices | new `react_frontend/market_static_fields.py`; the store shape in `react_frontend/market.py`; new `tests/test_market_static_fields_answer_key.py` (`hypothesis`) | mx-feature | P | the new file, `tests/test_market*.py` | spec T-10 (static fields); AK-D22, D17 (no set kept) | B4.6 |
| B4.1 Schedule: zone, days, slots and windows, the scope rule (D411, D412: `book` only for the day's first refresh that runs), the open-book checks and the store-only refresh (D406), the due rule, the attempt row, the job, the stamp on reads, keeping the full-field set at a `book` commit and filling a `market` read from it (B4.8's rule), the interval-read rule, the two admin actions, retention rule | new `react_frontend/market_refresh.py`; `react_frontend/market.py` (new tables and their upgrade, `_act`, `_read_book`, `_commit_read`, `_run`, `set_retain_history`); `pyproject.toml` and `uv.lock` (`tzdata` declared), with its decision record under `docs/rulings/` written by `mx-architect`; new `tests/test_market_scheduled_refresh_answer_key.py` (with the `hypothesis` property of spec §3A: at most one due slot per London date and slot over random clock sequences across a DST change); the rule test of B3.3 extended | mx-feature | P + A | the new file, `tests/test_market*.py`, the rule test, `uv lock --check`; `mutmut` on the due rule | spec T-1..T-8, T-10; AK-D1..D7, D14, D15, D18, D20, D21 | B4.4, B4.5, B4.6, B4.8 |
| B4.3 Rule text and Work PC steps | `AGENTS.md` (the one-workbook bullet and the sixth exception's schedule clause), `docs/rulings/2026-12-05-coverage-workbench-and-rv-book.md` (dated pointer at "as saved", "initiates zero network refreshes" and the history rule to ruling §3), `docs/TODO.md:90` | controller | F | `tests/test_repo_rules.py` (line cap only) | ruling §3 | B4.1, same PR |
| B4.7 Admin status and the Workbench meta by role, the `stored only` state and the Admin notice (D406) | `react_frontend/market.py` (`_rv_admin_status`), `coverage_engine/live_builder.py` (`rvBook` beside `rvLoaded`, `:651`), `coverage_engine/service.py` (`meta`, `:222-240`: `stale` and `scheduledRefresh` read from the desk per request, or, under pre-flight step 4's fallback, held in the payload with `SnapshotKey`'s two new fields in `coverage_engine/snapshot_store.py`) | mx-feature | P | `tests/test_market*.py`, the Coverage engine meta tests, the cost-visibility leak scan | spec T-12; AK-D16 | B4.1 |
| B4.2 Page: setting, holiday list, slot states, attempts; the Workbench RV Book status and the two Admin marks | `web/src/pages/connected/MarketFileSettings.tsx`; `workbench/ScopeBar.tsx` (`:226-228`), `workbench/workbenchTypes.ts` (`MetaPayload`, `:57-68`; `dateSource`, `:362`), new `workbench/RvBookStatus.tsx` and `workbench/RvBookStatus.test.tsx`; `workbench/CoverageWorkbench.shell.test.tsx` (the status assertion at `:120` only); not `Coverage.tsx`, not `CoverageWorkbench.tsx` | mx-feature | P | `MarketFileSettings*.test.tsx`, the new test file, `workbench/*.test.tsx`; lint, typecheck | AK-D19, spec T-1, T-2, T-12 | B4.7 |

B4.1 is ordering code (coordinator ruling): at most one command invocation per slot across
processes, restarts, a clock set back and setting changes (spec T-4, T-7). `mx-adversary`
reviews it with `mx-precise`. Its brief asks for an interleaving of two desks, a crash between
the attempt row and the command, a clock set back across a slot boundary and a DST change, that
invokes the command twice for one slot, runs a passed slot, or leaves no record; for a
store-only refresh that an interval read then replaces with the unrefreshed file; for a second
`book` refresh in one day; and for a stored book that, after a `market` refresh or an interval
read, holds a refreshed static field from the desk's file although the store keeps a
full-field refresh of it (D412). Mutation testing runs on the due rule. The `tzdata` change is
proved by `uv lock --check` exiting 0 with `pyproject.toml` and `uv.lock` in the same commit.

B4.5 gets `mx-adversary` and mutation testing (D415): it replaces a file the app does not own,
in a race with the desk's own saves. Its brief asks for a sequence that leaves the desk's file
changed after a `failed` attempt, a desk save overwritten, a file left in the desk's folder, or
a refresh stored although the desk saved during it. No test opens Excel or holds a real OS lock:
the lock file, the changed file and the refused replace are simulated.

B4.6 is a deterministic choice: property tests (any order of successes on a day gives the same
snapshot as the rule states) and mutation testing on the day's-snapshot function. B4.8 is a
deterministic selection: its property test holds that a `market` read's market columns, index
rows and typed cells are the output's and every kept cell is the store's. B4.2 is
analyst- and admin-visible: browser run as Admin and as Analyst on the candidate, Impeccable on
the settings block and the Workbench status. `/security-review` runs on B4a and B4c.

Built, not done, until the owner's Work PC acceptance (spec §3A table).

### PRs C-a, C-b1, C-b2, C-c — click-through and cost gating (spec §5, §6)

No open PRs at `799803503`. `libraryTable/columns.tsx` and `LibraryTable.tsx` (C1),
`workbench/ScreenerPreview.tsx` and `CoverageWorkbench.tsx` (C2) and `react_frontend/__init__.py`
(C3a) are as merged by #572, and the briefs cite the lines of spec §5 and §6.2 at this base;
C-a's click-through targets the Workbench only (the legacy grid is deleted on main), and the
Evidence Hub tab that #572 added to the Library is not a C1 site (spec §5, S-X1).
`react_frontend/library_evidence.py` and its route `/connected/library/evidence` are on the
base, so C3b's leak scan (AK-C8) covers that route, the Library reply and the Signal companion
routes from its first run. Read at this base, an Evidence Hub row holds no cost field
(`library_evidence.py:59-76`); the Library reply still carries what spec §6.2 row 7 lists, and
the companion replies were not read for cost fields. #571 is merged,
so `tests/test_approved_summary_limits.py` and `tests/test_custom_estimate.py` are at their new
base. C4c's files (`runFigures.ts`, `RunProgress.tsx`, `runProgressParts.tsx`,
`report/Record.tsx`) did not change between `8bd79fb4c` and `799803503`. Same-file sequencing
inside this plan: C3a edits `react_frontend/__init__.py` and C4a edits `start/intake.ts`, both
edited by PR A, so C-b1 starts after A-b merges; C3a and C3b both edit
`react_frontend/run_activity.py` (C-b1, then C-b2); C4c may edit `api.ts`, which A3 edits; C2
and B4.2 both port lines of `workbench/CoverageWorkbench.shell.test.tsx` (§5).

| Task | Files | Agent | Review | Tests | Key | Depends |
|---|---|---|---|---|---|---|
| C1 `IssuerNameLink`, Library | new `IssuerNameLink.tsx`; `libraryTable/columns.tsx`, `LibraryTable.tsx` | mx-scaffold | P | `libraryTable/columns.test.tsx`, `LibraryTable.test.tsx`; lint, typecheck | AK-X1, X2, X7 | — |
| C2 Workbench name link, row click, details button | `workbench/ScreenerPreview.tsx` (`:249-258`), `CoverageWorkbench.tsx` (`:169`), `DownsideRecoveryRow.tsx` (`:94`), `MaturityCovenantsCards.tsx` (`:181`), `QualitativeLens.tsx` (`:119`, `:202`) | mx-feature | P | `workbench/*.test.tsx`, porting the row-header look-ups of `CoverageWorkbench.shell.test.tsx` (`:88`, `:107`) that the new cell changes; lint, typecheck | AK-X3..X6, X8 | C1 |
| C3a Service gate, first half (test first: AK-C1 fails on main): the gate functions, the context, summary and run-detail replies, the Submit binding (rule C5) | new gate module beside `accounts/`; `react_frontend/__init__.py`, `react_frontend/run_activity.py` (figures), `run_start/service.py`, `run_start/submissions.py` | mx-feature | P + A | new `tests/test_cost_visibility_answer_key.py`, `tests/test_react_run_activity.py`, `tests/test_approved_summary_limits.py`, `tests/test_custom_estimate.py`; `mutmut` on the gate module | AK-C1..C6, C13, C14 | A-b |
| C4a Page, with C3a: Submit without a shown cap; no cap, estimate or "unavailable" text for a non-admin on the pathway cards and the review step; D424/D425: each pathway card shows its typical run time (median of finished runs, from 5) or module count, and the 1–5 depth bar, Custom "time varies" (spec §6.1A) | `start/ReviewStep.tsx` (`:164-168`), `start/PurposeStep.tsx`, `start/CustomEstimate.tsx`, `start/intake.ts`; the context reply in `react_frontend/__init__.py` and the summary reply in `run_start/submissions.py`; durations read from `inbox/runs.py` (`load_all`, `started_at`, `ended_at`, status `finished`) | mx-feature | P | the start folder's tests; lint, typecheck | AK-C15, C17..C19; the page half of AK-C2, C3 | C3a, same PR |
| C4c Page, with C3a (from C4b; revision 7, N1): for a non-admin the run page draws no spend block and the report record no Cap usage item, and `spendFigure` and `spendParts` give nothing to draw; for an Admin both are as on main, the "unavailable" note included | `runFigures.ts` (`spendFigure`, `:27-56`; `spendParts`, `:62-72`), `RunProgress.tsx` (`:523`), `runProgressParts.tsx` (`SpendBlock`, `:620`), `report/Record.tsx` (`RunTotals`, `:114-141`; `CapUsageItem`, `:177-217`), `web/src/pages/connected/api.ts` only if `ConnectedRun` must allow `cap` and `spent` to be absent (`:261-262`) | mx-feature | P | `runFigures*.test.ts`, the run page and report record tests; lint, typecheck | AK-C16 | C3a, same PR |
| C5 Rule text | `AGENTS.md:97-99`, `docs/rulings/2026-11-11-run-start-submit.md` (amendment paragraph), `docs/rulings/2026-11-15-pathway-tiers-and-caps.md` (dated pointer at the `X-Shown-Cap` rule to ruling §3) | controller | F | `tests/test_repo_rules.py` (line cap only) | ruling §3 | C3a, same PR |
| C3b Service gate, second half (test first: the AK-C8 leak scan fails on the branch): the free-text sanitiser (rule C3), static artefacts (C6), admin routes (C7) | `react_frontend/run_activity.py` (reasons), `library_index.py`, `credit_os/evidence.py`, the admin routes | mx-feature | P + A | `tests/test_cost_visibility_answer_key.py`, `tests/test_react_run_activity.py` | AK-C7..C9, C11 | C-b1 |
| C4b Page: rail link (the run page and the report record are C4c's) | `shell/NavigationRail.tsx` | mx-feature | P | rail tests; lint, typecheck | AK-C10; AK-C12 asserted in the browser on this PR | C-b2 |

Revision 5 landed the service gate (C-b) before the page (C-c). With no `submission_caps_usd`
in an analyst's context reply the page finds no cap and disables Submit
(`ReviewStep.tsx:164-168`), so between those two merges no analyst could start a run. C4a
therefore ships in C-b1 with C3a, and AK-C15 is its key.

Revision 6 left the run page and the report record in C-c (N1). With no `spent` in an analyst's
run-detail reply `spendFigure` returns "Cap usage is unavailable; the budget journal could not
be read" (`runFigures.ts:29-34`), which the run page (`RunProgress.tsx:523`) and the report
record (`report/Record.tsx:126-138`) draw: between C-b1 and C-c every analyst would have read of
a journal failure that had not happened. C4c therefore ships in C-b1 with C3a, and AK-C16 is
its key. The hiding is by role, not by the missing field: an Admin whose journal could not be
read still sees that note (`runFigures.test.ts:55-59` keeps its expected value), and with
sign-in off the figures are drawn as today (spec S-C1). Importers of `runFigures.ts`, read at
`8bd79fb4c` and the same at `799803503`: 21 files besides its tests. Only `RunProgress.tsx` and
`report/Record.tsx` call
`spendFigure` or `spendParts`; `SpendBlock` (`runProgressParts.tsx:620`) and `CapUsageItem`
(`Record.tsx:177`) draw what they return. The other 19 import `stamp`, `asOfDate`,
`shortAsOfDate` or `finishedFigure`, none of which draws a cost; `runProgressParts.tsx` is one
of them and is in C4c's files for `SpendBlock` only. `feedLines` (run page only) draws the
stored reason, whose amounts C3b's sanitiser removes in C-b2, so AK-C12, the whole run page
without "USD", stays the browser check of C-c. If C-b1 splits, the run-detail reply and C4c go
together in its second half.

C3a and C3b are money and a trust
boundary: `mx-adversary` on both; mutation testing on the gate module; `/security-review` on
C-b1 and C-b2. The adversary's brief names spec rules C1..C8 and asks for the route it can reach
as Analyst or Reader that still returns a figure. B4.7 adds a role-gated meta field
(`scheduledRefresh`); it uses C3a's gate function, and the leak scan is extended to that field
in B4d.

### PR D — Teams cards (spec §7)

No open PRs at `799803503`. #571 (`pinned=record.preset_modules`, `inbox/teams.py:461`) is
merged; nothing between `8bd79fb4c` and `799803503` edits `inbox/teams.py`, `teams_brand.py`,
the generator or `docs/design/teams-cards/`, and no other task of this plan edits them.

| Task | Files | Agent | Review | Tests | Key | Depends |
|---|---|---|---|---|---|---|
| D1 Remove cap, colours, tint key | `src/deploy_workflow/inbox/teams.py`; `tests/test_inbox_teams.py` | mx-scaffold | P | that file | AK-T1..T5, T8 | — |
| D2 Brand images and design folder | `tools/teams_brand_images.mjs`, `teams_brand.py` (generated), `docs/design/teams-cards/*` | mx-feature | P | `tests/test_inbox_teams.py`; the generator run | AK-T2 for the regenerated colours, AK-T6; AK-T7 as a consistency check only | D1 |
| D3 Test-channel post | none (owner, Work PC) | owner | — | — | spec §7 | D2 merged |

D is presentation: fidelity check recorded in `VERIFICATION.md` (scope: synthetic records,
Microsoft's reference renderer). AK-T7 shows only that `teams_brand.py` is the tool's output;
the colours are proved by AK-T2, which D2's reviewer runs on the regenerated file. Built, not
done, until D3.

### Follow-up F1 — CP-1C candidates from RV rows marked Public (spec §4.6)

Not in these PRs. It changes what CP-DR is told and needs a retained live response to prove, so
it gets its own plan after B3d, with the contract of spec §4.6 (P-1..P-4) as its starting point.

## 5. Order

```
PR 0 ── A-a ── A-b ── C-b1 ── C-b2 ── C-c
           └── B1a ── B1b ── B2a ── B2b ── B2c ── [D414] ── B3a ── B3b ── B3c ── B3d ── B4a ── B4b ── B4c ── B4d
C-a   (normal PR, not a sub-session: D422)        D   (own sub-session)
```

B1a waits for A-a; B2c for A-b and C-b1; B3b for C-b2; B3a and everything after it for D414.
Only D shares no source file with another step, so only D runs as a sub-session, in its own
worktree and branch with its own test database. C-a is a normal PR in the owning session (D422).
C-a was re-checked at
`799803503`, with the Workbench re-host (M7) and #572's Library and Workbench changes on the
base: its files are `IssuerNameLink.tsx`, `libraryTable/columns.tsx`,
`LibraryTable.tsx`, `workbench/ScreenerPreview.tsx`, `CoverageWorkbench.tsx`,
`DownsideRecoveryRow.tsx`, `MaturityCovenantsCards.tsx` and `QualitativeLens.tsx`; B4.2's are
`MarketFileSettings.tsx`, `workbench/ScopeBar.tsx`, `workbenchTypes.ts` and the new
`RvBookStatus.tsx`. Those source files are disjoint as long as B4.2 stays out of
`CoverageWorkbench.tsx` and C2 reads `runFolder` (`workbenchTypes.ts:161`) without editing
`workbenchTypes.ts`; a brief that breaks either condition is returned to the coordinator.

One test file is not disjoint: `workbench/CoverageWorkbench.shell.test.tsx`. C2 changes the
Monitor summary's row header (`CoverageWorkbench.tsx:168-170`), which that test finds by its
exact name (`:88`, `:107`; its fixture row has no report, so the header gains "No report yet"),
and B4.2 replaces the text it asserts at `:120`. Each task ports its own lines (§3). D422: C-a
is a normal PR in the owning session, and whichever of C-a and B4.2 lands second ports the
shell test. D is unaffected. A, B and C-b/C-c share
`react_frontend/__init__.py`, `market_match.py`,
`context.py`, `run_start/submissions.py`, `api.ts` and files under `start/`, so they stay in
the owning session.

## 6. Fix rounds, finish and merge

- At most two `mx-feature` fix rounds per task; a third goes to `mx-autonomous` then a fresh
  `mx-feature`; no fourth: the open findings go to the owner. Only a round fixing a High or
  Medium finding counts. Low and Info findings ride with the next fix or one batch at the end.
- Per PR, in order: quality gate, and for a PR with a file under `web/` the lint, typecheck and
  targeted vitest of §3; `confidence-review`, `rewrite-tournament` and
  `/sweep refactoring discover changed-update` on the branch diff (fixes to `mx-feature`);
  pre-merge review by a fresh `mx-architect` running `adversarial-reviewer`; `/code-review` on
  the PR; `/security-review` as well for B3a (D383), B4a, B4c, C-b1 and C-b2. PR 0 and the other
  docs-only changes take the one batched `mx-feature` review.
- Mutation testing (`mutmut`), survivors killed or justified in the PR: `rv_peer_selection.py`
  (B2.2); the rows-file and command-line builders (B3.1, B4.4); the Mid function (B3.5);
  `market_writeback.py` (B4.5); the day's-snapshot function (B4.6); the due rule (B4.1); the
  gate module (C3a).
- Analyst-visible PRs (A-b, B2c, B3b, B3c, B3d, B4d, C-a, C-b1, C-c) complete only with the app
  running in a real browser on the candidate, the `AK-*` examples asserted there and Impeccable
  applied.
- Each PR description carries the scoped pre-merge checklist derived from its diff, the review
  verdicts with report paths, and its `Not verified:` line.
- Ledger: one line per task in `VERIFICATION.md` at merge,
  `agent=<name> fix-rounds=<n> gates-first-pass=<y|n|n/a>`; `VERIFICATION.md` is at 993 of
  1,000 lines at `799803503`, so trim its oldest entries in the same commit.
- Merges on the owner's word naming the PR, candidate and base.

## 7. Risks the coordinator carries

| Risk | Where | Handling |
|---|---|---|
| The real v3 sheet differs from the screenshot description | B1.1 | Pre-flight step 8; synthetic scope stated until then |
| Excel requests every BDP cell on open, so neither the row list nor the market-only scope bounds usage | B3, B4 | Gate D414 (§2A): asked before B3 and B4 are briefed; the whole-book fallback then goes to the owner. If it is found only at acceptance, the outside-the-request check fails every `market` slot and says why |
| The Work PC command cannot restrict a refresh to columns | B4.4 | Gate D414; D386 is then not deliverable as written and the B4 half of the fallback goes to the owner |
| No PR is open at `799803503`, but `origin/main` moves again before a dispatch and shifts a cited line or a shared file | every task | Pre-flight step 3 is repeated before each PR's first dispatch; the brief cites the then-current lines |
| C2 and B4.2 both port `CoverageWorkbench.shell.test.tsx` | C-a, B4.2 | D422 (§5): C-a is a normal PR; the second of C-a and B4.2 to land ports the shell test; each task ports only its own lines |
| A run started before B1.2 with a Loans-layout workbook is refused on resume | B1.2 | Stated in spec §3.2; the message tells the analyst to start a new run |
| The extract's CSV pages read differently from the workbook's sheet page for CP-0, CP-3, CP-6 | B3.2 | Offline proof is deterministic only; a live run is the owner's paid action |
| The Credit Snapshot gains a Valuation peers block and a computed Mid, so the sheet's layout below the peers table changes | B3.5 | Pre-flight step 9 fixes the cells; fidelity check on the rendered workbook; ruling Q-V2, Q-S4 |
| The full peer set is reachable only through Evidence and the trace drawer (D413); read at `799803503` they list a pinned extract as a file and do not draw its rows (spec F19), so the Snapshot's "Shown" line points at a file name | B3.2, B3.5 | Owner answered with D421: the run's Evidence page gets a download link for the extract (B3.2, AK-F16); rows are not drawn; no new exception |
| Analysts can no longer see the cap they approve | C3a | Owner-approved (D379) |
| A merge between the service gate and its page leaves analysts unable to Submit | C3a, C4a | Both ship in C-b1; AK-C15 is asserted in a browser on that PR |
| A merge between the run-detail gate and the run page tells analysts the budget journal could not be read | C3a, C4c | Both ship in C-b1, in the same half if it splits; AK-C16 is asserted in a browser on that PR |
| A merge between the v2 refusal and the Coverage asset-class line leaves a `Loans` book's loans without a proposal | B1.1 | Both ship in B1a, the refusal never ahead of the line if it splits; AK-R13 |
| The desk cannot be read while a meta request is answered | B4.7 | Pre-flight step 4's fallback: both fields in the snapshot payload and two new key fields; recorded in brief B4.7 before B4d is briefed |
| Request goldens and v2 answer keys change | A3, B1.1 | Permitted diffs written in the brief; reviewer checks them |
| The desk keeps the RV Book open all day: every refresh runs at the last check of its window (12:50, 16:50, 20:50, 23:50), store-only, the first covering every field and the rest the market fields only (D412), and the desk's file is never updated | B4.1, B4.5, B4.8 | D406, D412; ruling Q-D8; the Admin notice; Coverage's static fields are the store's (spec T-10) |
| The day's first refresh fails: no static field is refreshed that day, and Coverage's static fields are those of the last successful full-field refresh, possibly an earlier day's | B4.1, B4.8 | D412 as worded (ruling §5); the read's notice gives that refresh's time; the Admin sees the failed slot |
| The commit cannot tell a Bloomberg formula cell from a typed one, so the static-field rule cannot be built as written | B4.8 | Pre-flight step 4; if it cannot, S-D6 goes back to the coordinator before B4b is briefed |
| The saved file cannot be read while Excel has it open, so the store-only refresh cannot run | B4.1 | Gate D414; the slot would end `not run` with the reason, and D406 goes back to the owner before B4a |
| The app replaces the desk's own workbook: a bad output would damage the desk's sheet | B4.5 | Same-workbook check, sha256 re-check, one previous copy, read-back and restore (spec T-9); `mx-adversary` and mutation testing (D415); Work PC acceptance opens the file in Excel after each write |
| The RV Book lives on a share or a synced folder where a replace is not atomic or makes conflict copies | B4.5 | Gate D414; not designed for a synced folder: if it is one, back to the owner before B4a |
| A whole-book refresh takes longer than the 1,800 s default | B4.1 | Pre-flight step 8; the constant is set from the measured time |
| A run's refresh overlaps a scheduled slot on the Work PC; with four slots in working hours this is likely | B3, B4 | Not designed, and recorded in ruling §5 as a coordinator assumption the owner may revisit: it ends in a failed, withheld receipt or a failed slot, never a stored wrong value; Work PC acceptance includes it, and a one-at-a-time lock is the follow-up if it fails |
| The holiday list is not kept up to date | B4.1 | The status says when it ends; the schedule then runs every weekday |
| The day's historic price is not the 17:00 refresh | B4.6 | D408's order (21:00, then 13:00, then 09:00); the point carries its time and the "Not the 17:00 refresh" badge |
| `AGENTS.md` is at its line cap and four tasks amend it; no test checks their wording | B1.4, B3.5, B4.3, C5 | Pre-flight step 5: each amendment's wording is fixed in its brief and adds no line; the F reviewer reads it against ruling §3 |

Not verified: the per-PR line estimates (none was measured; B1a's, B1b's, C-b1's and C-c's
changed in revision 7 by the architect's guess at the size of the moved work); that the tests named in each row cover the change (their files existed
at `8bd79fb4c` and none changed up to `799803503`; none was run); which launch test file holds
the RV launch tests (a search for the three Sector RV function names finds
`tests/quality_loop/test_f_dlv1_007.py` and `tests/test_cpos_news_pack_isolation.py` only; tests
that reach them through `prepare` were not looked for); the vitest command form and that
`npm --prefix web run lint` and
`typecheck` pass at the base; whether the workbook-writer detection finds anything in
`react_frontend/` today; whether a new vocabulary field changes a generated web file; that
`tools/teams_brand_images.mjs` runs on this machine; GitNexus index status; the market store's
migration steps; how the meta route reaches the desk; whether `python-dateutil` and so `tzdata`
is installed on the Work PC today; SIFMA's dates (not fetched); whether, on a real run, the
Evidence page, the Evidence Hub and the trace drawer show more of a pinned extract than spec F19
reads from the code (D413); whether
the commit can tell a Bloomberg formula cell from a typed one (S-D6); the Snapshot writer's
cells below the peers table; the three D414 answers; that no PR is open at `799803503` (the
coordinator's word: `gh pr list` was refused in the architect's session; that #572 merged as
`672528e3b`, carrying the W6 stack, is from `git log`); `/advisor` has not run on this revision;
for revision 8: only the files in `git diff --name-only 8bd79fb4c 799803503` that the documents
cite were re-read, the others are taken as unchanged; whether the Signal companion replies carry
a cost field; that C2's new cell and B4.2's new status
text turn `CoverageWorkbench.shell.test.tsx` red (read from `:88`, `:107` and `:120`, not run),
and whether any other Workbench test finds an issuer by a name the new cell changes; how the
run page
and the report record learn the account's role; that `tests/test_live_builder.py` is where
AK-R13's test belongs; whether the desk can be read while a meta request is answered, whether
the Workbench names a `snapshotRevision` in its meta requests, and what a rebuild per account
costs (the fallback of §2 step 4); that no B2 task calls the selector from production code
(read from the file lists only); no test or gate was run for this document.
