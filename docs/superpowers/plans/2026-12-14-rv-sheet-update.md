# Implementation plan: the desk's updated RV sheet

Date: 2026-12-14. Revision 3: revision 2 as approved (D1077), then the owner's two instructions of the same day ("open all slices at once using gemeni and claude cloudspace"; "root cause after 2 fixes") and invented figures in place of those copied from the desk's sheet. No rule, scope or test changed. Wording corrected after the S0 docs review.
Spec: [`docs/superpowers/specs/2026-12-14-rv-sheet-update.md`](../specs/2026-12-14-rv-sheet-update.md). Ruling: [`docs/rulings/2026-12-14-rv-sheet-update.md`](../../rulings/2026-12-14-rv-sheet-update.md).
Base: `origin/main` at `774ac1a27` (D1087; the spec's line numbers are from `30b52c18f`, and only `IssuerInspector.tsx` moved). Four slices, one branch and one PR each. Briefs and reports live in `.superpowers/sdd/rv-sheet-v4/` (never committed). Probes: `.superpowers/sdd/rv-sheet-v4/probes/` (`uv run python <probe> <tmpdir> <probes dir>`).
Deadline proposed: 2026-12-16 18:00 UK. At most 4 workers at once. Subscription only, USD 0 metered. No xloop (D1062). The PR manager merges, on the owner's word.

## 0. Rules for every brief and review

- No stub or fake value standing in for real behaviour. No catch-all hiding a failure unless the fail-open is documented and logged.
- Each code slice starts with T0: the spec's answer key (section 6) written as tests from its literals. T1, a fresh writer, makes them pass and edits no T0 file and no frozen key (`tests/test_rv_book_answer_key.py`, `test_rv_book_v3_answer_key.py`, `test_rv_book_v3_consumers.py`, `test_rv_book.py`, `test_handoff_workbook_pages.py`, `test_market_match_http.py`, `test_coverage_vocabulary_answer_key.py`). A key that looks wrong goes back to the coordinator.
- Frozen expectations the spec changes are changed by the T0 writer only, to the spec's exact values: two sets in `tests/test_coverage_vocabulary.py` (AK-V11) and `iIds` in `screenerPacks.test.ts` (AK-C1). A T0 writer who finds another frozen list the new columns change stops and reports it.
- No feature beyond the spec. A hostile or unusual input the spec does not name is written down for the end batch, not built.
- Tests: fast targeted runs only, each inside 300 s. Every report names each command with its exit code and ends with a `Not verified:` line.
- No `assert` in `src/`. `cpos_launch.py`, `MonitorRatingTabbedCard.tsx` and `LoanChecklist.tsx` are not edited. `live_market.py`, `model/handoff.py`, `IssuerInspector.tsx` and `screenerPacks.test.ts` get only the edit the spec names (open PRs #717, #692, #706, #711).
- PR at most 800 changed lines, counted with the command in `~/.agents/RULES.md` §3. The coordinator counts before review; a slice over the cap is split before dispatch, not after.
- The coordinator writes no code and is the only writer of `VERIFICATION.md` (ledger lines with `route=`, and the fidelity record for S1 and S2). Low and Info findings go to `.superpowers/sdd/pr-inventory/end-batch.md`.
- Before any agent copies files: `df -h ~`; scratch is removed by its exact path.

## 1. Pre-flight (coordinator, before the first dispatch)

1. `git diff 30b52c18f origin/main -- src react_frontend web tests .importlinter` and re-check every line the spec cites. A moved line is corrected in the brief.
2. Re-run the three probes on the tip and keep their output in the brief folder: they are the "before" of AK-V1, AK-V2, AK-V5 and AK-T1.
3. Seeded service: write the script that starts a live-mode service (`react_frontend.make_server`, `environ={}`, no sign-in) over a temporary root with one synthetic published run and the v4 book loaded by the market desk, from the builders in `tests/coverage_perf_fixtures.py` and `tests/test_coverage_live_builder.py`. S1 and S2 use it for their browser checks. If Coverage cannot be shown this way, the browser check is a named gap for the owner and the slice is built, not done.
4. Prior art: changes inside existing code. The one new module filters this repository's own workbook spans for one sheet layout; a repository search found no existing filter. Public search skipped for that reason.
5. Docs: no public-library API new to the repository is used. `openpyxl` appears in tests only, as today (S3's T0 uses it for one fill and three comments).
6. D1054 is answered (owner, 2026-12-14): hidden column D is `Borrower Name`. No owner question is open.
7. Read the diffs of #692, #706, #711 and #717 at the lines this plan edits and put any overlap in the brief.
8. The "Plan review" route ran on revision 1 and revision 2 (`.superpowers/sdd/rv-sheet-v4/02-plan-review-neon.md`, `04-plan-review-neon-r2.md`). Its three last fixes are applied here word for word. Revision 3 changed launch details and fixture figures only, so it runs again only if a rule, the scope or a test changes.

## 2. Slices

| Slice | Scope | Owns (files) | Depends on | Review | Browser | Estimated changed lines |
|---|---|---|---|---|---|---|
| S0 `rv/s0-docs` | The ruling, spec and plan; the `AGENTS.md` sixth-exception edit; the dated pointer; the Work PC checklist row | `docs/rulings/2026-12-14-rv-sheet-update.md`, the spec and plan files, `AGENTS.md` (one line edited in place), `docs/rulings/2026-12-05-coverage-workbench-and-rv-book.md` (one line), `docs/work-pc/checklists/COVERAGE.md` (one row) | Approval; no code | Docs-only: one batched review by a vendor that did not write it; no confidence-review, tournament, sweep or pre-merge | None | about 310 |
| S1 `rv/s1-reader` | Reader rules V1 to V10; the S1 consumers of spec section 3; vocabulary; the Issuers-mode strip and the comparison guard; the Credit Snapshot identifier rule | `src/deploy_workflow/rv_book.py`, `rv_dimensions.py`, `coverage_vocabulary.py`, `credit_snapshot.py` (`_present` only); `react_frontend/coverage_market.py`, `coverage_engine/live_market.py`, `coverage_engine/service_projections.py`; `tests/test_rv_book_v4_answer_key.py`, `tests/test_rv_book_v4_consumers.py`, `tests/rv_book_workbook.py` (new builders only), `tests/test_coverage_vocabulary.py` (two sets, T0) | Approval; cites S0 but does not wait for it | Sensitive: `mx-adversary` on S1.3; `/security-review` on the PR | Seeded service: ratings of both agencies and loan names | about 640 (source 175, tests 465) |
| S2 `rv/s2-coverage-columns` | Spec section 5 and the three name fallbacks | `web/src/pages/connected/workbench/screenerPacks.ts`, `ScreenerControls.tsx`, `ScreenerPreview.tsx` (`:320`), `SideBySideCompareView.tsx` (`:76`), `IssuerInspector.tsx` (`:48`), `react_frontend/market_match.py` (`:73`); `screenerPacks.test.ts`, `ScatterCompare.test.tsx`, the compare and inspector tests, `tests/test_rv_book_v4_names.py` | S1's branch (stacked) | Not sensitive: no `mx-adversary` and no `/security-review`; the standard task, PR and pre-merge reviews | Seeded service: AK-C2 | about 190 |
| S3 `rv/s3-run-text` | Spec section 4 (T1 to T5) | new `src/deploy_workflow/rv_run_text.py`, `.importlinter` (one name in the lowest layer), the calls in `model/handoff.py` (`_workbook_pages`, `_comment_lines`), `tests/test_rv_run_text_answer_key.py` | Approval; independent of S1 | Sensitive: `mx-adversary` on S3.1 (what a model may read); `/security-review` on the PR | `proof:connected` as a regression run: the source viewer reads the same pages | about 300 |

All four start at once (owner). S0, S1 and S3 share no file. S2 is stacked: it writes its answer key and web work first, merges `rv/s1-reader` when S1 pushes it, and its PR targets that branch until S1 is on `main`. Merge order: S1 before S2; S0 and S3 in any order.

Launch (owner, "cloud sub-sessions"): the existing GitHub Codespace `credit-os2-start-when-ready` (D1087; 4 cores, 16 GB, stops after 30 idle minutes, at most 20 machine hours for this run), shared with the run it was made for, whose worktrees are not touched. One headless `claude` sub-session per slice over `gh codespace ssh`, each in its own worktree with `XLOOP_CHILD=1`, dispatching `mx-feature` and `mx-scaffold` and committing only to its own `rv/` branch. `agy` reviews run from this Mac on the fetched candidate. No credential is copied. The local coordinator keeps the ledger, pushes the branches, opens the PRs and speaks to the owner.

The repository is public: no issuer, loan, identifier or figure from the desk's sheet goes into a commit, branch, PR or cloud brief.

## 3. Tasks

| Task | Work | Writer | Proves (spec) |
|---|---|---|---|
| S0.1 | Commit the three documents as written. Edit the `AGENTS.md` sixth exception in place and add the dated line to the 2026-12-05 ruling (ruling section 3 gives both texts). In `COVERAGE.md` add one row: load the desk's real book; confirm it is read, the rating pair shows both agencies, the notices of V7 to V9 match the sheet, there is no `Conflicting figi: -`, and a run's page text shows no column from Peer 3Y DM rightwards. | `mx-scaffold` | `tests/test_repo_rules.py` (200-line cap); links resolve |
| S1.T0 | Builders `loans_v4_sheet`, `index_v4_sheet`, `v4_book` in `tests/rv_book_workbook.py` from the spec's literals; `tests/test_rv_book_v4_answer_key.py` (AK-V1 to AK-V9); `tests/test_rv_book_v4_consumers.py` (AK-V10 to AK-V16); the two set changes of AK-V11. They fail on the base for the causes the probes show, except AK-V15's refusal, which is pinned. | `mx-feature` | The key itself |
| S1.1 | `rv_dimensions.row_ratings` (V3). `rv_book.py`: V1, V2, V4 to V10. `_header_problem`, `_classify`, `_value`, `_issuer_rows`, `_block`, `_tab` (it builds `tab.headers` and calls the row and block readers, so the pair's header text and the `Loans`-only scope pass through it), `_parse_loans`; new constants beside the existing ones. | `mx-feature` | AK-V1 to AK-V9 |
| S1.2 | `coverage_vocabulary.py`: eight fields, the desk four with `modes=INSTRUMENTS`, and `DESK_RV_FIELDS`. | `mx-scaffold` | AK-V11 |
| S1.3 | `live_market._recommendation_instrument` (asset class, name, `ranking_name`); `coverage_market._instrument`; `service_projections.issuer_field` and the `delta` guard; `credit_snapshot._present`. | `mx-feature` | AK-V10, AK-V12 to AK-V16 |
| S2.T0 | AK-C1 in `screenerPacks.test.ts` (the `iIds` expectation at `:112` changed to the spec's list, the rest appended) and `ScatterCompare.test.tsx`; AK-C3 in the compare and inspector tests and `tests/test_rv_book_v4_names.py`. | `mx-feature` | The key itself |
| S2.1 | `screenerPacks.ts`: eight columns in the spec's order, the pack, `instrumentsOnly` on the desk four, the help text in `screenerColumnHelp`; the chooser entry's `title` in `ScreenerControls.tsx`; the pack button's mode-aware columns in `ScreenerPreview.tsx`; the two one-line name fallbacks; the `loanType` line in `market_match.py`. | `mx-scaffold` | AK-C1, AK-C3 |
| S2.2 | The browser check of AK-C2 on the candidate SHA, with an Impeccable critique of the rendered page; the seeding script stays in the brief folder, not the repository. | `mx-feature` | AK-C2 |
| S3.T0 | `tests/test_rv_run_text_answer_key.py` (AK-T1 to AK-T5), with the S1 literals copied into this file so S3 does not wait for S1, the fill on `B15` and the three comments. | `mx-feature` | The key itself |
| S3.1 | `rv_run_text.py` (T1 to T5), its `.importlinter` entry, the calls in `_workbook_pages` and `_comment_lines`. Contract: spans in; per sheet, a test of whether a cell address is left out, and at most one line; nothing for any workbook without a `Loans` sheet, so the caller's output is unchanged. | `mx-feature` | AK-T1 to AK-T5 |

Order inside S1: T0, then S1.1, then S1.2, then S1.3 (it uses `DESK_RV_FIELDS`). V3 changes `row_ratings` for every layout: S1.1's report states that the frozen keys pass unedited (AK-V9).

## 4. Gates (each exits 0 on the candidate SHA; the report gives the command and the code)

| Gate | Command | Slices |
|---|---|---|
| Quality gate (ruff, complexity, format, strict mypy, imports) | `uv run python tools/quality_gate.py` | S1, S2 (one Python line), S3 |
| Security | `uv run python tools/quality_gate.py --checks security` | S1, S3 |
| Import direction | `uv run lint-imports` | S1, S3 (S3 adds a module) |
| Targeted tests | `uv run pytest <the slice's test files, the frozen keys of section 0, tests/test_coverage_vocabulary.py, tests/test_coverage_market.py, tests/test_market_history_answer_key.py, tests/test_cp8_rv_pin.py, tests/test_react_sources.py> -q` | S1, S2, S3 as affected |
| Repository rules | `uv run pytest tests/test_repo_rules.py -q` | S0 |
| Web | `npm --prefix web run lint`; `npm --prefix web run typecheck`; `npm --prefix web run test -- src/pages/connected/workbench src/pages/connected/start` | S2 |
| Browser proof | `npm --prefix web run proof:connected`, with `git rev-parse HEAD` in the report | S1, S2, S3 (regression) |
| Browser check, seeded service | The script of pre-flight step 3: S1 shows the ratings of both agencies and the loan names; S2 shows AK-C2. Screenshots with the candidate SHA | S1, S2 |
| Mutation (review step) | `mutmut` on `rv_run_text.py` and on the changed lines of `service_projections` (`issuer_field`, `delta`), `_recommendation_instrument` and `_present`; surviving mutants killed or justified in the PR | S1, S3 |
| Size | the 800-line command of `~/.agents/RULES.md` §3 | all |

Finish per code PR, in order: gates; the coordinator's `confidence-review`, `rewrite-tournament` (post-edit, on `_header_problem`, `_parse_loans`, `rv_run_text`) and `/sweep refactoring discover changed-update` on the branch diff; the PR review set; the pre-merge review; the scoped pre-merge checklist in the PR body; then hand the PR to the PR manager with candidate SHA, base SHA and cleanup manifest. S0 takes its one batched review and the hand-off only.

## 5. Routes (today; Codex has no usage until 2026-12-20)

| Role | Route today | Note |
|---|---|---|
| Writer `mx-feature` | `claude-sonnet-5-5`, medium | Fallback under the usage rule, not a failed gate |
| Writer `mx-scaffold` | `claude-sonnet-5-5`, low | Moves to `mx-feature` only after a failed gate or BLOCKED |
| Task review A | No route | A named gap; slot B must stand and is another vendor than the writer |
| Task review B | `gemini-4-neon-xhigh` | The coordinator supplies the test reruns with exit codes |
| Sensitive review `mx-adversary` (S1.3, S3.1) | `gemini-4-neon-xhigh` | The table's primary is `claude-opus-5-5`, xhigh; this coordinator runs Opus review stages on Neon (owner, 2026-12-13) |
| Root cause `mx-autonomous` | `gemini-4-neon-xhigh` | The table's primary is `claude-opus-5-5`, high; run on Neon likewise (owner, 2026-12-13) |
| Plan review | `gemini-4-neon-xhigh` | Once per plan revision that changes a rule, the scope or a test |
| PR review, combined pass 1 (Astra) | No usage | A named gap in the PR body unless usage returns |
| PR review, combined pass 2 | `gemini-4-neon-xhigh` | |
| `/code-review` on S1, S2, S3; `/security-review` on S1 and S3 | Coordinator's session | |
| Pre-merge | `gemini-4-neon-xhigh`, with `mx-architect` on Fable, medium, filling the Astra seat while Codex has no usage (owner, 2026-12-14) | A fresh agent, not this plan's author session |
| S0 batched docs review | `gemini-4-neon-xhigh` | The documents were written on Claude |

Fix rounds (owner, for this plan): at most two ordinary rounds; then the root-cause round (`mx-autonomous` plan, fresh writer); then open High or Medium findings go to the owner.

## 6. Scoped pre-merge checklist (copied unchecked into each PR body)

- [ ] S0: `AGENTS.md` is still 200 lines; every link and cited ruling resolves.
- [ ] S1: the three probes re-run on the candidate; the book loads; ratings show both agencies; no `Conflicting figi: -`.
- [ ] S1: legacy and v3 frozen keys pass unedited; `VERIFICATION.md` holds the fidelity record with its scope (synthetic fixture, not the desk's workbook).
- [ ] S1: no desk field in an Issuers-mode reply, filter, sort or export (AK-V14); none in `delta` (AK-V12); none in history (AK-V13); no alert level on one (AK-V15).
- [ ] S2: Issuers mode shows no desk column; the scatter axes and compare columns hold none; AK-C2 captured on the candidate; the launcher's stored selections are unchanged.
- [ ] S3: a non-RV workbook's pages are byte-identical; no column from AP rightwards, no row below the index table and no comment on either is in the page text.
- [ ] All: combined candidate verified against current `main` after reconciliation with #692, #706, #710, #711, #717.

## 7. Not covered by any gate

The desk's real workbook (only screenshots were seen): header spelling, the apostrophe in `Moody's`, that the real book of over 1,000 rows loads, and that the hidden columns AT to BM stay out of run page text are confirmed on the Work PC by C15. The content of AT to BM stays unread and unconfirmed (spec section 7).
