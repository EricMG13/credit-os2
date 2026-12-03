Written by mx-architect (Fable 5.2, high), 2026-12-01, revising the Opus 5.5 fallback draft.
Revised at S0 on 2026-12-01 by mx-architect: the owner's rulings (§0 points 6 to 14), the
`/advisor` rulings (`mx-advisor`, Opus 5.5 high) and the merge of PR 298.
Revised on 2026-12-02 by mx-architect (Fable 5.2): O-4 and O-8 ruled, L-R16 and L-S5a landed,
the choices on PR 298's deferred items (§2a), new file owners (§5), the kit grid's export name
(§5a) and the web test command (§7).
Revised again on 2026-12-02 by mx-architect (Fable 5.2): the coordinator rulings of
2026-12-02 under the owner's `/goal` (`01-ruling-design-grill.md`): L-S4b split into L-S4b1
and L-S4b2 (§4, §5a, §6), new file owners (§5), the notation remainder (§2a), the final PR's
800-line cap (§6, §12) and §11; and the same day their revision after a contradiction check:
C-O21 and C-P4 are withdrawn, L-S4b2 also waits for L-S4b1 (§4, §6), and two files pass to S7
(§5; C-P2, narrowed for CP-2G by C-S7-3); then the owner's ruling of that day: the `AGENTS.md` wording of O-21 is approved
and the final PR is exempt from the 800-line cap (§6, §11, §12).
Revised again on 2026-12-02 by mx-architect (Opus 5.5, xhigh: Fable's fallback while its
capacity is limited until 2026-12-02 07:00): the coordinator's later rulings of that day
and the owner's approval of S4 T8's fourth round (`01`): L-S4b1's composition and
L-S4b1-T8, and L-S7b landing with S3-T15 (§4, §6); two file owners (§5); the landing
checklist (§6 step 4, §7); the owner's open T8 findings and T8's fifth round (§11); then
C-D3-1, C-D3-7 and C-D3-8, the coordinator's rulings on that revision's contradictions
(§5, §11), and C-D3b-1 and C-D3b-2 on what that pass found (§5, §11).
Revised again on 2026-12-02 by mx-architect (Fable 5.2, high; D-7): the coordinator's rulings
of that day C-L4b1-split and S6 Phase C (PC-Q1 to PC-Q5, PC-Q15), S5's wait for L-S5b and the
new L-S5c, and the owner's T8 rounds 5 and 6 with the set follow-up: L-S4b1 becomes L-S4b1a
(landed) and L-S4b1b, L-S4b1-T8 landed, L-S6c becomes L-S6c1 and L-S6c2, T15's place in the
order (§4, §5a, §6), three file owners and the coordinator's landing fixes (§5), and §11.
Revised on 2026-12-03 by mx-architect (Fable 5.2, high; end-batch docs pass E6): C-S3-6's
hand-over of five S2 files to S3 after L-S2b (§5) and O-19's closure (§11).

# Coordinator plan: design grill (G-1 to G-31)

Rules: `01-ruling-design-grill.md`. Spec changes and frozen contracts: `02-spec-amendments.md`
(§1.9). Briefs: `briefs/S1-foundation.md`, `S2-display-kit.md`, `S3-module-layouts.md`,
`S4-market-data.md`, `S5-library.md`, `S6-coverage.md`, `S7-module-data.md` (all removed by O-23;
in git history at `515dcb155`) and the work-PC brief, now `docs/work-pc/design-grill-pack.md`.
The lead coordinator's start prompt is `briefs/00-lead-coordinator.md` (same). Once committed, all of
these live on `design/base` under `docs/superpowers/design-grill/` with the same file names.
The same folder holds the landing log, `landings.md` (§6; removed by O-23, same), and the 21st.dev pages the
coordinator fetched, `declared-inputs-21st.md`.
Repo: `~/Documents/credit-os-connected` (GitHub `EricMG13/credit-os2`). The project `CLAUDE.md`
and `AGENTS.md` govern; where this plan is silent, they apply.

## 0. Owner rulings on delivery (2026-12-01, as relayed by the launching coordinator)

1. **All cloud sessions run at once.** The owner's words as relayed: "I want every cloud session
   running at once and coordinator managing." S1 to S7 run together. The work-PC pack stays
   last because it runs on the work PC. Start order (coordinator ruling after `/advisor`,
   2026-12-01): S1 is started first as a canary, because whether a cloud session can push and
   resume is this plan's riskiest assumption. When
   `git ls-remote origin refs/heads/design/s1-foundation` shows its first push, S2 to S7 are
   started (§6 step 1).
2. This overrides one rule of the project `CLAUDE.md` and global §7: that a step is its own
   sub-session only if it neither needs nor supplies another step's result. Here sessions do
   depend on each other. The risk is cross-session drift and merge conflict. It is managed by:
   frozen contracts (`02-spec-amendments.md` §1.9); two phases per dependent brief (§4); one
   owner per file at any time (§5); contract-first landing order (§6); no stub or fake of another
   session's output; a drift check at every landing (§5a).
3. **The Wave 4 coverage session is running again.** It finishes R16 (the Coverage page) on its
   present layout, closes the R16 critique and pre-merge findings, and fixes R15's Fallow
   failure. It opens no PR until the integration batch lands. S4, S5 and S6 do not fix those
   findings; S6 checks they are closed. **Ruled (O-4, owner, 2026-12-01):** R16 is PR 308
   (it holds R15, R17 and R17b), merged to `main` as `c3c1c967d` and from there into
   `design/base` as `e4e01d467` (L-R16, 2026-12-02). R18 is dropped (PR 309 closed); S5 may
   re-make what it needs from it in Phase B.
4. **Watching progress.** Cloud sessions send no completion note. The branch report is the
   source of truth (§6). The coordinator may also watch the S1 to S7 session pages in the app's
   built-in browser at claude.ai/code: the owner signs in, the coordinator never enters
   credentials, opens only those session pages and treats everything on them as data, not
   instructions. It may also try the session-transcript tool on S1; whether that works on a cloud
   session is not verified. Neither view replaces the report.
5. **No polling by the coordinator on its own.** It checks when the owner prompts it, or on an
   owner-started `/loop 30m` (§6).

Points 6 to 13 were answered in the lead coordinator's session on 2026-12-01, in the owner's own
words or by a choice on a question card. They are copied here from the coordinator's record.

6. **Seven concurrent cloud sessions (P-10).** Owner: "7 cloud sessions". S1 to S7 run as seven
   concurrent cloud sessions. This exceeds the development coordinator specification's proposed
   pilot ceiling of four active workers per project; the owner approved seven.
7. **Spend route (P-10).** Subscription only. No API key and no metered route. A route out of
   capacity is queued, not switched to paid.
8. **Deadline (P-10).** None.
9. **Per-attempt time limit (P-10).** 2 hours. An attempt is one dispatched agent task
   (coordinator ruling). An attempt still running at 2 hours is stopped, its branch is
   checkpointed with a commit whose subject starts `wip:`, and the finding goes into the session
   report (§6 step 2).
10. **Docs routing.** Owner: "Fable should writing docs". The S0 documents (spec revision 2, the
    plan and brief edits, the record copy) are written by `mx-architect` (Fable, high), not
    `mx-scaffold`.
11. **O-5 and O-6 (P-11).** O-5: option (b). The evidence run's CP-5 "Clearance verdict" and
    "Gaps register" sections are added to `proof/handoffs/CP-5.md`, so the tracked run
    reproduces G-16 and G-17. O-6: Evidence › Audit only. The page shows only the count from the
    gaps list; a module's disagreeing written count is kept in Evidence › Audit.
12. **O-24: land on green.** The lead coordinator lands each ready landing on `design/base` once
    its diff read, answer-key check, ownership and drift checks pass and its gates exit 0, then
    reports it (§6 step 4). Merging `design/base` into `main` still needs the owner's word.
13. **S7's reconciliation basis.** Adjusted EBITDA. The cash conversion ladder starts from
    Adjusted EBITDA. In a year with no Adjusted EBITDA the bridge starts from Reported EBITDA,
    labelled as such, and the reconciliation check does not run that year (owner, 2026-12-01).
    The coordinator's interim rule stands until the owner says otherwise: the check records a
    flag on new launches and never rejects a handoff (`briefs/S7-module-data.md`, removed by O-23; in git history at `515dcb155`).
14. **The cloud session start prompt is a goal.** Owner, as relayed in the lead coordinator's
    message of 2026-12-01: "Set cloud session init prompt as a goal". Each session's start
    prompt, and each Phase B resume prompt, is sent as a `/goal` whose condition the goal
    evaluator can judge from the transcript alone, because it cannot read files (§6 step 1; the
    text is in `briefs/00-lead-coordinator.md` (removed by O-23; in git history at `515dcb155`)). Two facts from the docs
    (https://code.claude.com/docs/en/goal, read by the lead coordinator on 2026-12-01): a new
    `/goal` replaces the active one, and `/goal clear` removes it. Whether `/goal` is supported
    in claude.ai/code cloud sessions is not documented, so the S1 canary checks it: the session
    page shows the goal, or the session runs on unprompted. If it is not supported, the same
    text is sent as a plain prompt.

## 1. Roles

| Role | Who | Does | Does not |
|---|---|---|---|
| Lead coordinator | the session started with `briefs/00-lead-coordinator.md` (removed by O-23; in git history at `515dcb155`), in a worktree on `design/base` | pre-flight; `/advisor`; starts S1, then S2 to S7 (§6); reads each session's branch and report; lands ready landings on green by cherry-pick onto `design/base`; writes the landing log (`landings.md`, removed by O-23; in git history at `515dcb155`); tells waiting sessions a contract has landed; merges `origin/main` when it moves (§2); runs the end reviews; writes the ledger and `VERIFICATION.md` | write code; rule on owner-pending items; merge to `main` |
| Session controller | one cloud session per brief S1 to S7, own branch | runs SDD for its brief; dispatches `mx-*` agents; pushes its branch; commits its report | write code; write shared records; cherry-pick or merge into `design/base` |
| Wave 4 coverage session | an existing local session | finishes R16; closes its findings; fixes R15's `trend` duplicate | take S4, S5 or S6 work |
| PR manager | the "Open PRs review and merge" session, backlogged | makes the final merge of `design/base` into `main` on the owner's word. PR 298 (`claude/redo-batch-1`) merged on 2026-12-01, so it no longer owns or announces a batch branch | take session PRs (so cloud work comes back by cherry-pick) |
| Work PC | the owner's work-PC session | `docs/work-pc/design-grill-pack.md`, staged | start a stage before its gate |

Models (project `CLAUDE.md`, routing of 2026-12-01): `mx-scaffold` (Sonnet, low) is the default
when a task brief has a complete spec and code or a pattern to copy; `mx-feature` (Sonnet,
medium) for everything else that writes code; `mx-precise` (Opus, medium) task review;
`mx-adversary` (Opus, xhigh) only for money, ordering or concurrency, security, auth, secrets and
trust-boundary code, never UI, layout, copy, docs or test-only diffs; `mx-invariants` (Opus,
high) where correctness depends on interleaving; `mx-advisor` (Opus, high) plan critique;
`mx-architect` (Fable, high) is the only Fable agent, for the pre-merge review and development
documents, with Opus at xhigh as its fallback, noted in the report. No session or controller
runs on Fable.

## 2. Branches

- **Integration branch:** `design/base`, on GitHub at `cb32b513d` when this plan was first
  written (its later tips are in the Batch tip log below). It holds the redo stack and the redo
  batch (PR 298, `claude/redo-batch-1` → `main`, merged on 2026-12-01 as `656cc6b67`). Sessions'
  work is cherry-picked onto it. It is not merged to `main` without the owner's word.
- **Batch tips.** PR 298 is merged and there is no batch branch to track. From now on "batch
  tip" means `origin/main`. When `origin/main` moves, the lead coordinator merges it into
  `design/base` with a merge commit, never a rebase, reruns
  `uv run pytest tests/test_repo_rules.py` (the `VERIFICATION.md` cap) and the affected web
  tests, and tells every session. The tip a start prompt carries is the `origin/main` commit
  merged into `design/base`. A session that designs on Forecast, Fundamental credit, Downside or
  any module's Bottom line (S1, S2, S3, S7) confirms that `design/base` holds that tip before it
  touches those files: `git merge-base --is-ancestor <tip> origin/design/base`.
- **Batch tip log.** 2026-12-01: the head of PR 298 moved from `9e5ee278e` to `7b660df0a` (it adds
  the routing sync of the same day, the Redo batch 1 ledger lines and a merge of `main`). The lead
  coordinator merged it into `design/base` with a merge commit, `9f3ffa5c6`. Briefs and
  `02-spec-amendments.md` still name `cb32b513d` and `9e5ee278e` as written; the start prompt of
  each session carries the current batch tip. Later on 2026-12-01 (20:58 UTC): PR 298 merged as
  `656cc6b67`; `origin/main` then stood at `c21970951` (the merge and the work-PC change pack
  for it). The lead coordinator merges `origin/main` into `design/base` with a merge commit
  before the sessions start.
- **Session branches:** `design/s1-foundation`, `design/s2-display-kit`,
  `design/s3-module-layouts`, `design/s4-market-data`, `design/s5-library`,
  `design/s6-coverage`, `design/s7-module-data`.
- **Where a cloud session starts.** A cloud session started by a local coordinator begins from
  the coordinator's pushed worktree branch; with no worktree it begins from the repo's default
  branch, `main`. So the lead coordinator runs in a worktree on `design/base`, pushed and up to
  date, before it starts S1 to S7. Each session's first step is unconditional (coordinator
  ruling after `/advisor`): it creates its branch from `origin/design/base` whatever it started
  on, commits a report skeleton and pushes. A session pushes its own branch and no other, never
  `design/base`. A refused push stops the session, which writes the refusal in its final
  message.
- **Redo work that was local only.** R15, R16, R17 and R17b reached `main` through PR 308
  (`c3c1c967d`) and `design/base` at L-R16 (`e4e01d467`, 2026-12-02). R18 is dropped and its
  PR 309 is closed (O-4, owner, 2026-12-01).

### 2a. Deferred findings from PR 298

PR 298 merged with Medium findings deferred (owner: "Log them later"). Each is mapped here to
the ruling that covers it. A session fixes only what its own rulings cover; an item with no
ruling stays deferred for the owner and no session takes it. The owner's choices on four of
them, relayed by the PR manager on 2026-12-01 and not seen here as the owner's words, were
entered on 2026-12-02; so was the routing of "FCF / debt", from the landing log.

| Deferred finding | Covered by | Who |
|---|---|---|
| Limitation `Lead:` lines are not drawn on pages | G-8: limitations leave the page; the source icon and What's missing carry them | S2 |
| The Forecast and Forward model grid opens on "Written forecast", nearly all "n.a.", where no lines are written | ruled: "Calculated if no written" (`docs/rulings/2026-12-01-forecast-grid-default-view.md`; relayed, 2026-12-01) | the PR manager, in `visuals/ForecastStatement.tsx`, which no session owns (PR 312, open on 2026-12-02; the ruling file and the fix reach `design/base` when it merges and `origin/main` is merged in, §2). S3 does not change the default in `Forecast.tsx` |
| Refinancing & LME draws an empty Likelihood × Feasibility grid for a single "Not assessed" path | G-5: the empty rule (§1.9.6) | S2's contract, applied by S3 |
| Notation not as spec §1.1 and §1.2 (FY2026 labels, raw decimals, unit-less multiples, ISO dates) | partly: where G-7 or G-15 replaces a drawing with the badge or the tile; and ISO dates and unit-less multiples in files no session owns, through the frozen helpers (relayed, 2026-12-01). The notation helpers stay frozen (§5a). The rest is ruled (coordinator, 2026-12-02, under the owner's `/goal`; C-P3): a session that edits a file in Phase B applies spec §1.1 and §1.2 there through the frozen helpers, and the rest of the unowned files go to the end batch | S2 and S3 for the replaced drawings; the PR manager on `main` for the ISO dates and unit-less multiples in unowned files (PR 312, open on 2026-12-02); for the rest, the session that edits the file in Phase B, and the end batch for the unowned files left (C-P3) |
| Notes and basis sentences under charts (§1.3), including a "Python" mention on Forecast net leverage | G-8, and G-18's chart-notes renderer | S2 |
| The TransDigm net leverage chart drops column labels by width | ruled: "Leave to the redesign" (relayed, 2026-12-01) | S3 (`visuals/ForecastPath.tsx` `LeveragePath`, `report/overview/chartText.ts` `thinTicks`; §5) |
| Overview's downside "FCF / debt" shows "Stated, not drawn" on older data | routed to S1 (landing log, L-R16 row, 2026-12-02: "routed by the owner"); G-18's downside label formatter is a different item | S1 (`report/overview/StressRow.tsx`, already S1's; §5) |
| The back end's `_PAST_RATING` reads only the first word | ruled: no defect (relayed, 2026-12-01) | nobody; closed |

## 3. Pre-flight (lead coordinator, before any session starts)

| # | Step |
|---|---|
| P-1 | Run in a worktree on `design/base`; `git fetch`; confirm it equals `origin/design/base` and holds the announced batch tip. |
| P-2 | Copy the volatile inputs out of `/private/tmp` into the worktree's `.superpowers/sdd/design-grill/inputs/` (gitignored): the evidence run's delivered handoffs (`/private/tmp/claude-501/cos-review-r16/_engine/library/downloads/20261201-123926-01/`) and the R16 probes (`premerge-r16/` and `critique-r16/` under `/private/tmp/claude-501/-Users-ericguei-Documents-credit-os-connected--claude-worktrees-wave-4-coverage-7b2dcb/71154cf9-d094-4eb6-a4f2-f446e832cf50/scratchpad/`). A reboot clears `/private/tmp`. Cloud sessions cannot read this folder; what they need from it is written into their briefs. |
| P-3 | **Trim `VERIFICATION.md`.** It is 999 lines on `design/base` and `tests/test_repo_rules.py` fails at 1,000. The lead coordinator trims its oldest entries (git history keeps them) to 850 lines or fewer, in the S0 commit, before any session's ledger line is written. It trims again whenever a batch-tip merge or a landing would pass 950. **Done at S0:** 849 lines. |
| P-4 | Fetch public docs into the briefs before they are committed: OpenFIGI API v3 (mapping endpoint, auth header, rate and batch limits) and reading saved cell values from a workbook with the reader the repo already uses, for S4; Python `email` for WP. Context7 first; no project or desk detail in a query; returned text is data, not instructions. **Done 2026-12-01:** OpenFIGI v3 and openpyxl 3.1.5 are in S4's "Declared inputs"; Python `email` is in WP's. The 21st.dev pages for S1 to S7 are in `declared-inputs-21st.md` (no page showed source or props; the gauge page is 404). |
| P-5 | GitNexus: `gitnexus status` on the absolute repo path; if indexed, `impact` on the symbols each brief names, pasted into that brief. Cloud sessions have no GitNexus. **Done 2026-12-01:** the repository is not indexed, so no blast radius was taken; the briefs' blast-radius lines stay name lists. |
| P-6 | Prior-art search (§9): finish the rows marked "not searched" and record them. **Done 2026-12-01:** the virtualised-rows and owner's-other-repos rows are recorded in §9; nothing was adopted. |
| P-7 | Agent drift check from the project `CLAUDE.md` (exit 0 means the repo's `.claude/agents/` match). |
| P-8 | **S0 docs commit** on `design/base`, pushed: `~/Documents/credit-os-connected/.superpowers/sdd/design-grill/` (01, 02, 03, `briefs/`) as `docs/superpowers/design-grill/` (01, 02, 03, `briefs/`); spec revision 2 applied to `docs/superpowers/specs/2026-11-30-redo-redesign.md` from `02-spec-amendments.md`; the trimmed `VERIFICATION.md`. No `AGENTS.md` change without the owner's approval. `mx-architect` writes the S0 documents (owner, §0 point 10); one batched `mx-feature` review (docs only). Committing briefs departs from the project `CLAUDE.md` (O-23; the briefs were removed later, in git history at `515dcb155`). **Done 2026-12-01:** commit `fa18b0081`, followed by the S0 fix pass that applies the rulings in this revision. |
| P-9 | `/advisor` (`mx-advisor`, Opus) once on this plan and the briefs. Apply its points before the first start. Again only if the plan changes. **Done 2026-12-01** (Opus 5.5, high): its sixteen points and its riskiest assumption were ruled on by the coordinator and are applied in this revision and the briefs. |
| P-10 | Owner approval card, as `AGENTS.md` requires before writers start: the spec and plan, the slices (S1 to S7, WP), the ceiling, the model routes above and the merge authority. **Answered 2026-12-01** (§0 points 6 to 10): seven concurrent cloud sessions; subscription only; no deadline; a 2-hour limit per attempt; documents written by `mx-architect`. |
| P-11 | Owner answers the opens that gate a first landing: O-5 and O-6 (S3's gap fix). Everything else has a stated default in its brief and does not block a start. **Answered 2026-12-01** (§0 point 11): O-5 option (b); O-6 Evidence › Audit only. |

## 4. Sessions, phases and what each waits for

S1 starts first as a canary and S2 to S7 start as soon as its first push shows (§6 step 1);
from then on all seven run at once. **Phase A** is work that needs no other session's output:
data readers, back end, tests and answer keys, and the session's own non-shared components. It
starts at once. **Phase B** is work that consumes another session's contract or edits a file
another session owned first. It starts when the named landing has its row in the landing log,
`landings.md` on `design/base` (§6 step 4; removed by O-23, in git history at `515dcb155`). Every session reads that log at its start and on
every resume; the coordinator also messages the waiting session, and the log decides. A session
that finishes Phase A before then pushes, writes its report and stops.

Landings (the names every brief uses):

| Landing | Content | Needs on `design/base` first |
|---|---|---|
| L-S1a | S1 tokens, themes, theme switch, `--theme` on the render check (§1.9.1) | — |
| L-S1b | S1 quick wins (G-18), `DESIGN.md`, search | — |
| L-S3a | S3 gap reader (rows as §1.9.9) and count fix (G-16) | — (O-5 and O-6 are ruled, §0 point 11) |
| L-S7a | S7 typed module output and proof handoffs (G-29, G-28 data) | — |
| L-S4a | S4 RV book reader, BICS mapping, matching, OpenFIGI client; not wired | — |
| L-S5a | S5 table model and row windowing; not wired | — |
| L-S6a | S6 panel components and layout model; not wired | — |
| L-S2a | S2 kit: delta badge, metric tile, source icon look, chips, empty rule, bento, table shape and select (§1.9.2 to §1.9.8) | L-S1a |
| L-S2b | S2 pages: Overview, tiles on pages, findings, gauge, caveats, toggles, timeline; `DataTableColumn.help` (S6-Q11) | L-S2a, L-S3a; L-S1b for its one change in `StressRow.tsx` (§5) |
| L-S7b | S7 web readers for the new fields, landed together with S3-T15 (S3's ladder first-level label) in one landing, S7's commits then S3's (C-S3-1) | L-S1b, L-S7a; S3-T15 ready |
| L-R16 | R16 with R15, R17 and R17b: PR 308 merged to `main` (`c3c1c967d`), then `origin/main` merged into `design/base` (O-4). **Landed 2026-12-02**, `e4e01d467` | — |
| L-S4b1a | The landed part of what this plan called L-S4b1 (C-L4b1-split, coordinator, 2026-12-02): S4's T3b, T5a1 and T5a2, with the coordinator's landing fix T19 (§5). **Landed 2026-12-02**, `bce0b0d23` | L-R16, L-S4a |
| L-S4b1b | The rest of L-S4b1 (C-L4b1-split): T6 (the Coverage reply fields; K6 with K6a and K6b; PC-Q4's additions: each instrument's RV cells with at least Δ 1M as value tokens and its `tab`, the `tab` on each `sectors` entry, the `source` word when L1/L2 come from the BICS columns, and the file-level read mark stated in the reply contract) and T5b (the cut-over). Next | L-S4b1a |
| L-S4b1-T8 | S4's T8 (one byte budget per upload: `MAX_WORK_BYTES` 768 MiB, `MAX_CELLS` 150,000; owner, 2026-12-02, round 5), on its own, after the owner-approved rounds 5 and 6 and the set follow-up; known limits M1 and L2 are stated in the final PR (§11). **Landed 2026-12-02**, `407c2d31b` | the owner's decision (given, §11) |
| L-S4b2 | S4's admin page (T7) (C-S4-6) and the admin action that clears one issuer's binding (C-S4-R3) | L-S4b1b (C-L4b1-split, coordinator, 2026-12-02), L-S1a, L-S2a |
| L-S3b | S3 module layouts | L-S1b, L-S2b, L-S3a, L-S7b |
| L-S5b | S5 Library page (S5's T6, T7, K6 and its Low batch) | L-R16, L-S1b, L-S2a, L-S4b1a, L-S5a; it needs nothing from L-S4b1b (S5, relayed by the coordinator, 2026-12-02) |
| L-S5c | S5-T5d: the Library reply's `rv` (sectors, index rating and desk status), read through S4's `issuer_sectors` (FIGI-first); it imports S6's `StaleMark` (§5) (coordinator, 2026-12-02) | L-S4b1b, L-S6c1 |
| L-S6b | S6 Coverage bento; B1h (header help, S6-Q11) only if L-S2b is in | L-R16, L-S1a, L-S2a, L-S4b1a (it needs nothing from T6; coordinator, 2026-12-02), L-S6a (L-S5a if it needs row windowing); B1h waits on L-S2b |
| L-S6c | Void (PC-Q2, coordinator, 2026-12-02): B1h header help landed with L-S2b. Replaced by L-S6c1 and L-S6c2 | — |
| L-S6c1 | S6's T4b credit half, the parked tone cases, the Northbridge credit row, the left-out count and `StaleMark` (built by S6, key first, PC-Q5; §5). It needs nothing from S4 (PC-Q1, PC-Q2) | L-S6b |
| L-S6c2 | S6's L1/L2, Δ 1M, YTM, the RV cards, "RV book · read", the stale and desk states, O-22, the sector chip and its saved-screen filter (`filters.sectorL1`, `filters.sectorL2`, PC-Q3; §5), the Kestrel and Cortaar rows, Northbridge `B+` (PC-Q1, PC-Q2) | L-S6c1, L-S4b1b |
| T15 | Tone alignment (D-6; `tone()` in `signal.ts`), a coordinator task, not a session landing. Never lands while S6's C2, C6 or C9 holds `coverage/model.ts` (PC-Q15, coordinator, 2026-12-02) | L-S3b, L-S6b, L-S6c1 |

The table shape and the select are frozen as §1.9.8 and land in L-S2a (coordinator ruling after
`/advisor`), so the waits of L-S4b2, L-S5b and L-S6b on L-S2a hold: S4's admin page, S5's
Library table and S6's grid build on them. S5's table composes S2's `application/table`
through `DataTable`; it is not a second table. S6 waits for L-S5a only if its grid needs row
windowing.

**L-S4b is split (C-S4-6; coordinator, 2026-12-02, under the owner's `/goal`).** L-S4b1 is
the back end and waits for L-R16 and L-S4a. Its composition (coordinator, 2026-12-02) is
T3b, T5a1, T5a2, T6 and T5b, without T8: S4 showed the separation by reverting T8's six
commits on a scratch tree (the related suites gave 417 passed). T8 lands on its own as
**L-S4b1-T8** (held then for the owner's decision on a fifth round; since landed, below).
L-S4b2 is the admin page (T7) and waits for L-S4b1 (now L-S4b1b, below), L-S1a and L-S2a: T7
edits the mapping the back end stores.
S5 and S6 waited on "L-S4b" for the reply fields; they now wait only for L-S4b1, not for
L-S4b1-T8. The briefs still say "L-S4b"; read it as L-S4b1 for the reply fields.

**L-S4b1 is itself split (C-L4b1-split; coordinator correction, 2026-12-02).** The paragraph
above gives L-S4b1 five tasks, but S4's ready line and the landing carried only T3b, T5a1 and
T5a2, and the coordinator did not check the landing against this plan. The landed part is
**L-S4b1a** (`bce0b0d23`, 2026-12-02, with landing fix T19). S4's remainder, T6 (K6 with K6a
and K6b, and PC-Q4's additions) and T5b (the cut-over), is **L-S4b1b**; it waits for L-S4b1a
and is next. L-S4b2 (T7 and the clear-binding action) waits for L-S4b1b, L-S1a and L-S2a.
Where the paragraph above says "L-S4b1", the reply fields are L-S4b1b's. The "wait is over"
messages S5 and S6 got at the landing were wrong for anything that needs T6 or T5b; both were
told. Their waits now (coordinator, 2026-12-02): L-S5b and L-S6b wait for L-S4b1a only; L-S5c
and L-S6c2 wait for L-S4b1b; L-S6c1 needs nothing from S4.

**L-S4b1-T8 landed** (`407c2d31b`, 2026-12-02), after the owner's rounds 5 and 6 and the set
follow-up (§11), so it is no longer held; `MAX_CELLS` is 150,000, not 200,000.

**L-S6c is void; L-S6c1 and L-S6c2 replace it (PC-Q2; coordinator, 2026-12-02).** B1h landed
with L-S2b. L-S6c1 lands after L-S6b; L-S6c2 after L-S6c1 and L-S4b1b. T15 (tone alignment,
D-6) lands after L-S3b, L-S6b and L-S6c1, and never while S6 holds `coverage/model.ts`
(PC-Q15).

**L-S7b and S3-T15 land together (C-S3-1; coordinator, 2026-12-02).** L-S7b alone would
make Financial foundation's ladder label a Reported first level "EBITDA (Adjusted)". S3
builds S3-T15 (the drawn first-level label, from the ebitda step's `bases`) on
`design/s3-ladder-label`, cut from S7's ready tip, and the coordinator lands S7's commits
and then S3-T15's in one landing, so `design/base` never carries the wrong label. That
landing's ownership and tree-equality checks (§6 step 4) cover both sessions' files.

| Session | Rulings | Phase A | Phase B | Brief (removed by O-23; in git history at `515dcb155`) |
|---|---|---|---|---|
| S1 Foundation | G-2, G-18 (its files), G-27, G-31 search | all of it (L-S1a, L-S1b) | none | `briefs/S1-foundation.md` |
| S2 Display rules and kit | G-3, G-4, G-5, G-7, G-8, G-9, G-10, G-12, G-15, G-18 (its files), G-31 kit | kit and page code against the frozen token names | gates, browser proof and landing after L-S1a; module counts, the limitations grid and its CP-5 snapshot after L-S3a | `briefs/S2-display-kit.md` |
| S3 Module layouts | G-16, G-6, G-11, G-13, G-14, G-17, G-28 chips on pages, G-31 moves and jump menu | G-16 (L-S3a); data readers; the chart-tables move | layouts on the kit (L-S3b) | `briefs/S3-module-layouts.md` |
| S4 Market data back end | G-20 mapping, G-21, G-22, G-23 | L-S4a | L-S4b1a (landed), L-S4b1-T8 (landed), L-S4b1b, L-S4b2 | `briefs/S4-market-data.md` |
| S5 Library | G-19 | L-S5a | L-S5b, L-S5c | `briefs/S5-library.md` |
| S6 Coverage | G-24, from R16's final layout | L-S6a | L-S6b, L-S6c1, L-S6c2; checks R16's findings are closed | `briefs/S6-coverage.md` |
| S7 Module data | G-29, G-28 data | L-S7a | L-S7b | `briefs/S7-module-data.md` |
| WP Work PC | G-25, G-26, G-30; BDP columns | stage 0 any time | stages 1 on: after the final PR is on `main` | `docs/work-pc/design-grill-pack.md` |

Changes to the relay's split, for the owner to strike:

- **Order.** The relay's sequence (S2 after S1, S3 after S2, S5 after S1 and S4, S6 after S4 and
  S5) is replaced by the owner's ruling in §0. The same dependencies remain, as Phase B waits.
- **G-16 lands on its own** (L-S3a), first, as G-16 asks.
- **G-18 items follow file ownership.** With every session running at once, a file has one
  owner. The G-18 items that sit in S2's files go to S2's first landing: the "Synthetic."
  footers (the same renderer as G-8's chart notes), the grey empty squares, the 21st.dev diamond
  glyph, "Open the forecast", and the tab counts and tab shadow (G-10 already says "no counts,
  no navy shadow"). S1 keeps the rest.
- **The bento grid is S2's** (kit), as the owner's ruling puts each shared contract with S1 or
  S2. S3 applies it to module pages (G-6); S6 to Coverage.
- **G-28's chips**: the component is S2's, the period data S7's, the placement S3's.
- **G-31**: search to S1; select, table shape (both in L-S2a, §1.9.8), icon look and timeline
  to S2; the chart-tables move and the jump menu to S3.
- **Session reviews.** The relay's per-session pre-merge review is replaced by one whole-branch
  review on `design/base` after all sessions land (§8), as the owner ruled.

## 5. File ownership

One owner per file at a time. A file that two sessions need is owned by the first in Phase A,
and the second touches it only in Phase B after the first has landed. Paths were confirmed with
`git ls-tree` on `origin/design/base` at `cb32b513d` unless marked.

| Files | Phase A owner | Later, in Phase B |
|---|---|---|
| `web/src/styles/theme.css`, `clean-sheet.css`, `web/src/index.css`, `theme.test.ts`, `chart-lightness.test.ts`, `docs/design/design-system.md`, `DESIGN.md`, `web/scripts/kit-chrome.mjs`, `classes.mjs`, `docs/design/preview/check-render.cjs`, `screenshot.cjs`, `drive-synthetic-run.cjs` (assigned by the coordinator, 2026-12-01), `web/index.html` | S1 | nobody (a missing token is reported to S1) |
| `web/src/shell/*`, `web/src/clean-sheet/CleanShell.tsx`, `CommandPalette.tsx`, `web/src/pages/connected/AccountControl.tsx`, `AccountSettings.tsx`, `web/src/components/base/buttons/button.tsx`, `report/EvidenceSources.tsx`, `report/overview/{StressRow.tsx,stressData.ts,downsideLayout.ts}` | S1 | S2 (`report/overview/StressRow.tsx` only, after L-S1b, for T6's `FigureTile` → `MetricTile` change and nothing else) |
| `report/leads/foundation/{Periods.tsx,periodsData.ts,template.tsx,Foundation.tsx,foundationData.ts}` | S1 (the Periods card only) | S7 (`foundationData.ts`, after L-S1b), then S3 (`template.tsx`, `Foundation.tsx`, after L-S7b) |
| `web/src/pages/connected/LibraryIndex.tsx` | S1 (the pill and the State filter only) | S5, after L-S1b and L-R16 |
| `web/src/components/{kit,metric,status,gap}/*`, `components/application/{tabs,table}/*`, `components/base/select/*`, `components/chart/ChartFrame.tsx`, `web/src/pages/library/parts/{TraceControl,TraceDrawer,TraceParts}.tsx`, `report/{Confidence,ModuleFrame,ModuleProse,ForecastHeader,ForecastGaps}.tsx`, `report/ForecastRecord.tsx` (T7's pane grouping; assigned by the coordinator, 2026-12-02), `report/leads/kit/*` except `changes.ts`, `report/overview/{Tile,figureTile,OverviewCreditGauges,LimitsRow,CallRow,OverviewPassage}.tsx`, `overview/creditGaugeData.ts`, `leads/foundation/{Gauges,Margins,EarningsDebt}.tsx`, `leads/earningsDelta.tsx`, `leads/modelLead.tsx`, `leads/securityMatrix.tsx`, `visuals/{ChartQualifications.tsx,drawnQualifications.ts}`, `web/src/utils/creditColour.ts`, `web/src/pages/connected/ReportLibrary.tsx` | S2 | S3 (`ForecastHeader.tsx`, `ReportLibrary.tsx`, after L-S2b); S3 also, after L-S2b and for the period-kind input only (C-S3-6, coordinator, 2026-12-02): `leads/foundation/{Gauges,Margins,EarningsDebt}.tsx`, `leads/foundation/earningsDebtGeometry.ts` and `leads/earningsDelta.tsx` |
| `report/overview/{figureParts.tsx,figureData.ts,StructureRow.tsx,DatesRow.tsx,JudgementRow.tsx,marks.tsx}` | S2, by the first-in-Phase-A rule ("Overview's other files", below) | — |
| `report/leads/{validation.tsx,validationData.ts}`, `report/EvidenceGaps.tsx`, `report/EvidenceTrust.tsx`, the new `report/gapReader.ts` (§1.9.9), `proof/handoffs/CP-5.md`, and the output regenerated from that handoff: CP-5's files under `report/leads/fixtures/` and CP-5's entry in `report/leads/proof.fixture.ts` | S3 (G-16) | S2 (`EvidenceGaps.tsx`, the limitations grid, after L-S3a) |
| `report/{Forecast.tsx,RunCharts.tsx,Evidence.tsx,EvidenceAudit.tsx,Modules.tsx,MacroSensitivity.tsx,Securities.tsx}`, every `report/leads/*.tsx` not listed above, `components/chart/*` except `ChartFrame.tsx`, `web/src/styles/clean-sheet-modules.css`, `clean-sheet-report.css` (classes only) | S3 | — |
| `web/src/pages/library/parts/ModuleNav.tsx` (`StageNav`, the report's "On this page" list; `pages/library/Module.tsx` mounts its `ModuleNav`) | S3 (T10, the jump menu; coordinator ruling, 2026-12-01) | — |
| `visuals/ForecastPath.tsx` (`LeveragePath`) and `report/overview/chartText.ts` (`thinTicks`): the net leverage chart's dropped labels, a deferred finding of PR 298 (§2a). Neither had an owner | S3 (assigned 2026-12-01) | — |
| `report/leads/foundation/CashLadder.tsx` (S7's new ladder steps reach it through `foundationData.ts`; a change the card needs to draw them is S3's, in L-S3b), `InterestCover.tsx` (it draws a change word: S3's T11), `DebtStack.tsx`, `EbitdaBridge.tsx`, `Maturity.tsx`, `NetDebt.tsx`, `Segments.tsx` (slot sizes: S3's T4), with their `*Geometry.ts` files and tests | S3 for each of the seven; no session edits them in Phase A (S2 changes how the kit draws their notes, not these files) | — |
| `report/leads/kit/changes.ts` | nobody: frozen as built, with `changeText` (§5a) | nobody |
| `src/deploy_workflow/market_file.py`, new RV book, BICS, matching and OpenFIGI modules under `src/deploy_workflow/`, their tests, `tests/fixtures/market-data/`, `tools/synthetic_market_data.py` | S4 | — |
| `react_frontend/market.py`, `react_frontend/coverage_market.py` (R15's; on `design/base` since L-R16), `web/src/pages/connected/MarketFileSettings.tsx`, `web/src/clean-sheet/AdminConsole.tsx`, `src/deploy_workflow/sector_rv_refresh.py` | Wave 4 for the first two until L-R16 (landed 2026-12-02) | S4, in Phase B |
| `src/deploy_vii/preparation.py` (`xlsx_content` only: a cell-count cap and a string-length cap, the Medium S4's review inherited; owner, 2026-12-02). The module is one file; there is no `preparation/xlsx_content.py` | nobody | S4, in Phase B (test-first; `mx-adversary` review; the test sets a low cap and does not reproduce the memory growth, §7) |
| `tests/test_coverage_market.py`, `tests/test_coverage_service.py`, `tests/test_r17b_news_join.py` (on the list lifted at L-R16, below; no owner until C-S4-1, coordinator, 2026-12-02) | nobody | S4, in Phase B, for T5b only; each changed expectation is marked G-21 or G-22 and its reason is in S4's report |
| `react_frontend/__init__.py` (on the same list; no owner until C-S4-4, coordinator, 2026-12-02) | nobody | S5, in Phase B, after L-S4b1b (coordinator, 2026-12-02: T5b's cut-over is what changes `__init__.py`, where the old Desk starts), for the one change that passes the desk into `library_cards.py` and nothing else |
| `react_frontend/coverage_typed.py` (Coverage's reader; on the list lifted at L-R16; no owner until C-S7-6, coordinator, 2026-12-02) | nobody | S7, in Phase B (L-S7b), for C-S7-6's one change and nothing else: the reader's known fields take CP-1's capital-structure names and the `share of EV (<Facility>)` form, imported from `cpos_launch_tables`; the two failing tests in `tests/test_coverage_typed.py` are its failing tests and are not edited. Then S6, after L-S7b |
| `src/deploy_workflow/owners/cpos_launch_prompts.py` (no owner until C-R17 as amended; listed by C-D3-8, coordinator, 2026-12-02) | nobody | S7, in Phase B (L-S7b), for CP-2G's instruction sentence in `FORECAST_BLOCK` (C-R17, C-S7-3) and nothing else |
| `web/src/pages/connected/ReportContent.tsx`, `web/src/pages/connected/report/evidenceSearchModel.ts` (no owner until 2026-12-02; listed by C-D3-8) | nobody | S3, in Phase B (L-S3b): in `ReportContent.tsx`, the trace drawer draws no CP-5 written severity counts (O-6), the hard-coded white (S1's routing), the "High" chip's `bg-brand-700` (O-25) and S3-T16's confidence colours; in `evidenceSearchModel.ts`, gaps come from the §1.9.9 reader |
| `src/deploy_workflow/model/handoff.py` (its three `xml_part` calls, about lines 635 to 646, only; listed by C-D3-8) | nobody | S4, in T8's scope (L-S4b1-T8, landed 2026-12-02, `407c2d31b`; §4): the calls take the upload's byte budget. Its page text outside the budget is the owner's finding H3 (§11), not T8's |
| `src/deploy_vii/inputs/portfolio_export.py` (`workbook_sheets`' unlogged catch only); `src/deploy_workflow/credit_snapshot.py`, `reference_portfolios.py` and `portfolio_workbook.py` (their refusal texts only); listed by C-D3-8 | nobody | S4, after T5b: the catch is logged, and each refusal text says what was refused |
| L-S1c's no-owner files, read from its commits (`87f362da0`, `77f9f9de3`, `ece067ed6`, `b3472cbde`, `f5c531195`): `web/scripts/{open-from-disk.mjs,classes.test.mjs}`; `web/src/components/base/{badges/badges.tsx,button-group/button-group.tsx,button-group/button-group.test.tsx,tooltip/tooltip.tsx}`; `web/src/pages/connected/ConnectedApp.signal.test.tsx`; `web/src/pages/connected/report/{IssuerFrontPage,PublishedTrace}.tsx`; `web/src/pages/connected/start/{DocumentsStep,ReviewSheet}.tsx`; `web/src/pages/connected/visuals/{EventAxis.tsx,EventLane.tsx,ForecastGrid.tsx,ForecastStatement.test.tsx}`; `web/src/pages/library/parts/{RunFeed,RunFrame,SourcesSwitch}.tsx`; `web/src/pages/model/parts/{Banner,ModelShell,SectionIndex}.tsx`; `web/src/pages/run/activity/{Feed,ModuleSteps}.tsx`; `web/src/pages/run/start/{Documents.tsx,Documents.test.tsx}`; `web/src/pages/signal/{SignalFrame.tsx,frame.test.tsx}`; `web/src/styles/{clean-sheet-ops.css,clean-sheet-signal.css,smallStrongClass.test.ts}` (listed by C-D3-8) | nobody | S1, in L-S1c (landed 2026-12-02). The same commits also changed S1's own files and two files this table gives to S3: `web/src/pages/library/parts/ModuleNav.tsx` and `clean-sheet-report.css`. C-D3b-1: both stay S3's. S1's one-line token change to `ModuleNav.tsx` (`text-action` to pastel blue ink) is accepted as a token pass; `clean-sheet-report.css`'s three small-text lines were ruled to L-S1c, and S3 keeps the classes and resolves them on its next merge |
| `src/deploy_workflow/accounts/screens.py`, `react_frontend/screens.py` (on the list lifted at L-R16, below; no owner until PC-Q3, coordinator, 2026-12-02) | nobody | S6, in Phase B (L-S6c2), for `filters.sectorL1` and `filters.sectorL2` in the validator and the evaluator and nothing else; key first; `mx-adversary` review (trust boundary) |
| new `web/src/components/gap/StaleMark.tsx` (in S2's `components/gap/` directory; ownership exception, PC-Q5, coordinator, 2026-12-02; S2 is on standby) | — | S6 builds it, key first, in L-S6c1; S5 imports it (L-S5c) and does not build one. One builder only: if S5 needs it before L-S6c1 lands, S5 says so and the coordinator moves the build |
| Coordinator-owned landing fixes on `design/base` (coordinator, 2026-12-02), in files that stay their owners': T17 (C-S3-15) and T20 (S6-Q39) in S1's `docs/design/preview/check-render.cjs` and `check-render.test.cjs`; T19 in S4's `tests/test_rv_desk.py` | S1; S4 | the lead coordinator, for those three fixes only, each test first; no session's ownership changes |
| `web/src/pages/connected/AccountSettings.test.tsx` (not named in this table until C-S4-5, coordinator, 2026-12-02; `AccountSettings.tsx` is S1's) | — | S4, in Phase B, for T7; changed expectations marked |
| new folder `web/src/pages/connected/libraryTable/` (name proposed) | S5 | — |
| `web/src/pages/connected/libraryRows/*`, `issuerEntry.ts`, `react_frontend/library_cards.py` (the files R18 changed; R18 is dropped and PR 309 closed: O-4, owner, 2026-12-01) | nobody | S5, in Phase B; it may re-make what it needs from R18, under its own review |
| new folder `web/src/pages/connected/coverageBento/` (name proposed) | S6 | — |
| `src/deploy_workflow/method_scripts_cp1b.py` (CP-1B's T4.4 check) and `src/deploy_workflow/owners/cpos_forecast.py` (CP-2G's `_check_flow_period`); neither had an owner (C-P2 as revised, coordinator, 2026-12-02) | nobody | S7, in Phase B (L-S7b): CP-1B's T4.4 check is extended to accept quarterly and LTM columns, test-first (G-28, G-29). CP-2G's `_check_flow_period` is not changed (C-S7-3): it already takes an LTM base and quarter-end balances, and CP-2G gets one instruction sentence instead |
| `web/src/pages/connected/Coverage.tsx`, `coverage/**`, `coverageData.ts`, `web/src/styles/clean-sheet-coverage.css`, the Coverage check in `web/scripts/connected-proof.mjs`, the Fallow guard in `.github/workflows/checks.yml` | Wave 4 until L-R16 (landed 2026-12-02) | S6, in Phase B |
| `src/deploy_workflow/owners/cpos_launch_tables.py`, `src/deploy_workflow/credit_os/handoff_fields.py`, `proof/handoffs/*.md` except `CP-5.md`, the output regenerated from S7's handoff edits (`report/leads/fixtures/**` except CP-5's files, and the entries of `report/leads/proof.fixture.ts` other than CP-5's), the module method texts (paths not confirmed; S7's controller locates them), new `web/src/utils/periodKinds.ts` | S7 | — |

**`src/deploy_workflow/rv_book.py`'s B405** (CI 46807359533; coordinator, 2026-12-02). The
file is S4's already (the RV book reader of L-S4a; the S4 row above). #313's bandit ratchet
flags its line 21 (`from xml.etree.ElementTree import ParseError`), which `main`'s baseline
does not hold. The fix was planned as L-S4b1's first commit: no `xml` import and no `nosec`, the
exception taken from the parser module `rv_book` already calls (`portfolio_export`) or the
one that module raises; the baseline is not raised. It landed on its own instead, before
L-S4b1a (coordinator, 2026-12-02): S4's `7fcc1c357`, on `design/base` as `5ab035dd4`
(`landings.md`, "S4 B405"; removed by O-23, in git history at `515dcb155`). It is part of neither L-S4b1a nor L-S4b1b.

**Overview's other files** (coordinator ruling on the S0 review, 2026-12-01). Six files
under `report/overview/` had no owner. S2 is the first session whose Phase A work reaches
them and no other session has a task that edits one, so all six are S2's:

- What S2's T6 tiles need: `StructureRow.tsx`, which draws Overview's two figure tiles
  ("Maturity wall" and "Capital structure by rank") through S2's `figureTile.tsx`;
  `figureParts.tsx`, the source control, key and gap note those tiles carry; `figureData.ts`,
  the readers they take their figures from; and `marks.tsx`, which holds the `Slope` that
  S2's `leads/foundation/EarningsDebt.tsx` draws (T6 replaces that card's right column; its
  marks stay).
- Not T6: `DatesRow.tsx` and `JudgementRow.tsx`. They draw through S2's `Tile.tsx`, and
  `JudgementRow.tsx` through `OverviewPassage.tsx`, so they are S2's where T7 (caveats,
  the grey empty squares) or T8 (findings) needs a change in them.

S1's `StressRow.tsx` and `stressData.ts` and S3's lead files import from `figureParts.tsx`,
`figureData.ts` and `marks.tsx`, so their export names and signatures stay as built; a need
to change one is reported, not made. The S2 brief lists the six.

`overview/OverviewCreditGauges.tsx` and `overview/LimitsRow.tsx` are S2's in the table above.
C-S2-16 (coordinator, 2026-12-02) names the tasks: T6 owns the first and T7 the second.

`StressRow.tsx` draws through `FigureTile` too. It is S1's in Phase A and S2's in Phase B,
after L-S1b, for T6's `FigureTile` → `MetricTile` change and nothing else; so L-S2b needs
L-S1b as well (§4).

`chartText.ts` is S3's since 2026-12-01 (the table above). The twelve other source files
under `report/overview/` have no owner:
`category.ts`, `decision.ts`, `drawnFigures.ts`, `markLayout.ts`,
`notes.tsx`, `pathLayout.ts`, `read.ts`, `reason.tsx`, `structureData.ts`, `svgScale.ts`,
`traceLine.ts` and `useFrameWidth.ts`. A session that needs to change
one reports it and the coordinator assigns it; until then no session edits one. Importing
from them needs no owner.

**Regenerated answer-key inputs** (coordinator ruling after `/advisor`). The session that edits
a proof handoff owns the output regenerated from it and nothing else there: S3 for `CP-5.md`, S7
for the others. `report/leads/proof.fixture.ts` is one file with an entry per module; a conflict
in it at a landing is resolved by regenerating the entry on `design/base` (`mx-feature`), never
by hand. An expectation in another session's test may change only where the handoff edit moved
it, with G-16 (S3) or G-29 (S7) named beside the changed line; the report lists each one and the
coordinator tells the owning session at the landing. S2 takes its CP-5 snapshot after L-S3a.

**Closed until R16 landed; lifted at L-R16** (2026-12-02, `e4e01d467`; O-4). No session
touched the files below while Wave 4 was finishing R16. The list is lifted: each file passes to
its Phase B owner in the table above (S4: `react_frontend/market.py` and `coverage_market.py`;
S6: the Coverage page files; S5: `LibraryIndex.tsx`, after L-S1b). A file on the list that the
table gives to no session has no owner: a session that needs to change one reports it and the
coordinator assigns it. The list is kept for the record (these are the files the R16 branch
changed against its fork point): `react_frontend/{__init__,coverage,coverage_market,coverage_peers,coverage_periods,coverage_typed,market,screen_periods,screens}.py`;
`src/deploy_workflow/accounts/screens.py`, `credit_os_catalogue.py`,
`signal/{api_issuers,issuer_view,issuers}.py`; `tests/test_coverage_*.py`, `tests/test_screens_*.py`,
`tests/test_r17*.py`, `tests/test_react_screens_http.py`, `tests/test_signal_issuer_api.py`,
`tests/test_signal_links_news.py`, `tests/fixtures/coverage/`;
`web/scripts/connected-proof-coverage.test.mjs`;
`web/src/clean-sheet/{NotificationsBell.follow,NotificationsBell.unread,OpsPages}.test.tsx`;
`web/src/pages/connected/ConnectedApp.{auth,signal}.test.tsx`, `Coverage*.test.tsx`,
`coverageData*.test.ts`; `web/src/pages/signal/issuers.test.tsx`,
`signal/live/{issuers.test,libraryBridge.test,test-helpers}.tsx`,
`signal/settings/{IssuerLinks.focus,IssuerLinks,IssuersSection}.test.tsx`;
`web/src/clean-sheet/{NotificationsDrawer.tsx,screenNotifications.ts}`;
`web/src/pages/connected/{ConnectedApp.tsx,Coverage.tsx,coverageData.ts}`, `coverage/**`;
`web/src/pages/signal/{FeedPage,SettingsPage,SignalPage}.tsx`, `signal/live/libraryBridge.tsx`,
`signal/settings/{IssuerLinks,IssuersSection}.tsx`, `signal/writes.ts`;
`web/src/styles/clean-sheet-coverage.css`; `web/scripts/connected-proof.mjs` (its Coverage
check); the Fallow guard lines in `.github/workflows/checks.yml`. The test files were added
at S0 from `git diff --name-only 96c21c0bc...claude/redo-r16-coverage-page` (tip `36f941f50`);
the list was not re-read against the merged PR 308. A session whose change breaks an
expectation in a test it does not own still stops that task and reports it.

**R18's test files** (from `git diff --name-only 96c21c0bc...claude/redo-r18-library-shelf`,
tip `aac6904e6`). R18 is dropped (O-4, owner, 2026-12-01), so these are S5's in Phase B,
with R18's source files: `tests/test_react_library_cards.py`,
`web/src/pages/connected/issuerEntry.test.ts`
and every test under `libraryRows/`. R18 also changed four test sets that pin files a session
owns in Phase A: `LibraryIndex.*.test.tsx` and `libraryStates.test.tsx` (S1's pill and State
filter), `shellFinalAudit.test.tsx` (S1's shell) and `ReportLibrary.design.test.tsx` (S2's
page tabs). Those stay open to the owning session, which changes an expectation only where
its own ruling moved it, with the ruling named beside it. R18's edits to them do not arrive:
the branch is not merged (collision risk 2).

**Collision risks named.** (1) R16 was 140 commits behind `design/base` and edits
`ConnectedApp.tsx` and `react_frontend/market.py`; bringing it in would have conflicted with
anything a session changed there, which is why those files were closed until L-R16 (landed
2026-12-02). (2) R18 edits `web/src/styles/clean-sheet.css` (S1's) and `LibraryIndex.tsx`. It
is dropped (O-4): what S5 needs from it is re-made in S5's Phase B, never brought in as a
branch merge or a cherry-pick over S1's tokens. (3) S7 adds
rows to proof handoffs that other sessions' answer keys read; S7 adds rows and sections and
changes no existing value.

### 5a. Shared contracts: one owner, named dependants

| Contract | Pinned in | Owner (landing) | Dependants | Drift check at each landing |
|---|---|---|---|---|
| Token names and roles; themes; `data-theme`; `--theme` | `02` §1.9.1, §1.8 | S1 (L-S1a) | S2, S3, S4, S5, S6, WP | no colour literal outside `theme.css`; `theme.test.ts` passes in three themes |
| Delta badge | §1.9.2, §1.7.2 | S2 (L-S2a) | S3, S5, S6, WP | one `DeltaBadge` export; no "up, better" words; no second change formatter |
| Metric tile | §1.9.3, §1.7.1 | S2 (L-S2a) | S3, S5, S6, WP | one `MetricTile` export in `components/kit`; no tile tint or band word |
| Source icon states and counts | §1.9.4, §1.3 | S2 (L-S2a); counts from S3's gap reader (L-S3a) | S3, S4 (flagged rows), S5, S6 | `TraceState` unchanged; no count read from a module-written count; on one fixture a module's source-icon count equals the rows the gap reader (§1.9.9) returns for it (gaps: its register-gap and unfilled-slot rows; limitations: its limitation rows) |
| Period, case and status chips | §1.9.5, §1.7.4, §1.7.5, §1.7.7 | S2 (L-S2a); period kinds from S7 (L-S7b) | S3, S5, S6, WP | one `PeriodChips`; no separate YoY/QoQ control |
| Empty rule | §1.9.6 | S2 (L-S2a) | S3, S5, S6, WP | no "no data" card; a nothing-collected slot renders nothing and is counted |
| Bento sizing and API | §1.9.7 | S2 (L-S2a) | S3, S6, WP | one `BentoGrid` export, in `components/kit` (owner, 2026-12-02); no other new grid; `report/overview/Tile.tsx`'s `Bento` stays until its last importer moves to the kit, and gains no importer; no layout library |
| Table shape and select | §1.9.8, §1.7.6, §1.7.10 | S2 (L-S2a) | S3, S4, S5, S6, WP | one `DataTable` and one `SelectMenu` export, each a front on the existing `Table` and `Select`; S5's Library table composes `DataTable`; no session draws a table shell or a select of its own |
| Gauge, findings | §1.7.3, §1.7.8 | S2 (L-S2b) | S3, S5, S6, WP | — |
| Gap reader (one reader for every count and list; its row shape) | §1.9.9; `02` §3.2 item 2 | S3 (L-S3a) | S2 (the unfilled-slot helper, the source-icon count, Overview's "N limitations"), S3's own Clearance card | Clearance, Trust, What's missing, the source-icon count and Overview's "N limitations" agree on one fixture; "N limitations" is the number of the reader's limitation rows; S2's unfilled-slot helper returns §1.9.9 rows; no second count source |
| Sector L1, L2, L3 and the RV-book reply fields | `02` §6.2; S4's report states the field names | S4 (L-S4b1b for T6's reply fields, C-L4b1-split, coordinator, 2026-12-02; C-S4-6) | S5 (L-S5c), S6 (L-S6c2) | Library and Coverage show the same L1/L2 for one issuer |
| Typed module fields (working capital, EV, equity, period kinds) | `02` §3.2 items 3, 4, 6 | S7 (L-S7a, L-S7b) | S2 (chips), S3 (ladder, cash conversion), WP | handoff contract tests |
| Notation: `displayNumber`, `periodLabel`, `changeText`, `tone`, `basisTag` | spec §1.1, §1.2 | nobody: frozen as built | all | no session edits them; a need is reported |

A dependant imports; it does not re-implement. Fallow already fails CI on a duplicate export
name, so a new export name is checked with `git grep` before it is added.

## 6. How work comes back, and the landing order

1. **Start (canary first).** After pre-flight the coordinator starts S1 as a cloud session from
   its pushed `design/base` worktree. When
   `git ls-remote origin refs/heads/design/s1-foundation` shows S1's first push (its report
   skeleton), the coordinator starts S2 to S7. If no push shows, cloud sessions cannot push by
   this route: the coordinator starts no other session and takes it to the owner. Each start
   prompt is a `/goal` (§0 point 14; its text is in `briefs/00-lead-coordinator.md`, removed by O-23; in git history at `515dcb155`): read
   `docs/superpowers/design-grill/briefs/SN-<name>.md` on `design/base` (git history) and follow it, with the
   current tip (§2), and a condition the evaluator can judge from the session's last message
   alone. The goal is met when that message shows (a) the output of
   `git ls-remote origin refs/heads/design/sN-<slug>` matching the pushed report commit, and
   (b) the report's status table, with every Phase A landing marked ready (each gate with exit
   code 0) or blocked (with the reason), and the landings its Phase B waits for. A refused push
   or a stop the brief orders is reported in the last message; the goal is then impossible. The
   canary also shows whether a cloud session takes `/goal`; if it does not, the same text is
   sent as a plain prompt.
2. **A session's output.** Its first step is unconditional: it creates `design/sN-<slug>` from
   `origin/design/base`, commits a report skeleton (status "started") and pushes. It pushes no
   other branch. A refused push stops it. It keeps its report at
   `docs/superpowers/design-grill/reports/SN.md` on that branch, in commits that touch only that
   file, the newest at the branch tip: status per landing (commits first..last, gates and their
   exit codes, task reviews and verdicts), what it is waiting for, its ledger lines (§8), and
   `Not verified:`. It never force-pushes or rebases a pushed branch. At the start of Phase B it
   merges `origin/design/base` into its branch and its report states "merge conflicts: yes" or
   "no", with the files.
   **Attempts.** An attempt is one dispatched agent task. At 2 hours the session stops it,
   commits its state as a checkpoint whose subject starts `wip:`, pushes and records it in the
   report. A `wip:` commit is never cherry-picked. The next attempt first reverts the checkpoint
   (subject also `wip:`), then commits the finished task as ordinary commits, so a landing's
   commits apply without it.
3. **Reading progress.** The coordinator does not poll on its own. When the owner prompts it, or
   on an owner-started `/loop 30m`, it runs `git ls-remote origin 'refs/heads/design/s*'`,
   fetches the branches that moved and reads each
   `git show origin/design/sN-<slug>:docs/superpowers/design-grill/reports/SN.md`. No timed
   loop of its own, no background poller. The claude.ai/code session pages (§0 point 4) are its
   live view between reports. The report alone decides what is cherry-picked and which ledger
   lines are written.
4. **Landing (on green; O-24 ruled, §0 point 12).** The coordinator lands without asking and
   then reports the landing to the owner. For a landing the report marks ready, in order:
   1. records the tip of `design/base` (the pre-landing SHA);
   2. reads the diff (a report is not proof); checks the brief's answer key was not edited;
      checks file ownership (§5) and the drift checks (§5a);
   3. cherry-picks the session's own commits, in order, leaving out merge commits, report
      commits and every commit whose subject starts `wip:`. The tip after the last cherry-pick
      is the post-landing SHA;
   4. checks tree equality for the session's owned files:
      `git diff <session ready SHA> <post-landing SHA> -- <owned files>` prints nothing. Any
      difference goes to `mx-feature`;
   5. reruns the landing's gates (§7, with its landing checklist additions) on the
      post-landing SHA, the quality gate with
      `--base <pre-landing SHA>`, and reruns the render check and the brief's browser acceptance
      on that SHA;
   6. pushes, runs `gh workflow run checks.yml --ref design/base` and waits for the run. CI does
      not run on `design/base` by itself (the workflow runs on pull requests and on dispatch).
      "Green" means that run concluded success and the gates of step 5 exited 0. No draft PR to
      `main` is opened for this;
   7. on green, adds the landing's row to `landings.md` (removed by O-23; in git history at `515dcb155`; landing, post-landing SHA, date) and the
      ledger lines to `VERIFICATION.md` with both SHAs (§8), reruns
      `uv run pytest tests/test_repo_rules.py`, commits and pushes;
   8. messages every session whose Phase B waits on it. If a session does not resume, the
      coordinator prints a Phase B resume prompt for the owner to paste
      (`briefs/00-lead-coordinator.md`, in git history at `515dcb155`). It is a `/goal` of the same form: it names the landed
      IDs from `landings.md` and is met when every Phase B landing is ready or blocked. The
      resumed session reads its branch report and the landing log. A new `/goal` replaces the
      one the session had.

   A conflict goes to `mx-feature` under a short brief. A landing that fails a check or is not
   green gets no row in the log: the coordinator messages the session with the finding, and a
   fault already pushed is repaired by a new commit (`mx-feature`), never by a force-push.

   **`AGENTS.md` change 1 is approved (owner, 2026-12-01; relayed by the lead coordinator from
   the owner's card answer).** Its wording is in `01-ruling-design-grill.md`, "The
   `AGENTS.md` change this needs", item 1. The hold the S0 review put on L-S4b and L-S6b is
   lifted: both land on green like any other landing (L-S4b is now L-S4b1 and L-S4b2, §4). The
   lead coordinator puts the approved wording into `AGENTS.md` on `design/base` before L-S4b1
   lands;
   `grep -n 'RV book workbook as saved' AGENTS.md` shows whether it is in. No session edits
   `AGENTS.md`.
5. **Order (contract first).** S0 docs (done, the first row of `landings.md`, in git history at `515dcb155`); L-S1a; then, as
   each is ready, L-S1b, L-S3a, L-S7a, L-S4a, L-S5a, L-S6a; L-S2a; L-S2b; L-S7b, with
   S3-T15 in the same landing (C-S3-1); L-R16 when Wave 4 reports and the owner
   confirms; L-S4b1a (landed 2026-12-02, `bce0b0d23`) and L-S4b1-T8 (landed 2026-12-02,
   `407c2d31b`); L-S4b1b next, after L-S4b1a; L-S4b2 once L-S4b1b, L-S1a and L-S2a are in
   (C-S4-6, C-L4b1-split); L-S3b and L-S5b; L-S6b; L-S6c1 after L-S6b; then L-S6c2 (after
   L-S6c1 and L-S4b1b) and L-S5c (after L-S4b1b and L-S6c1); T15 after L-S3b, L-S6b and
   L-S6c1, never while S6 holds `coverage/model.ts` (coordinator, 2026-12-02; §4). L-S6c is
   void. If L-S1a and L-S1b are both ready, the quick
   wins go first (G-18), but L-S1a is never held for them.
   Two landings are in, out of this order (`landings.md`, git history at `515dcb155`): L-R16 on 2026-12-02, through `main`
   (O-4), and L-S5a, which landed ahead of L-S1a on the owner's word (2026-12-02). The order
   stays contract-first otherwise.
6. **When `origin/main` moves.** It is merged as §2 says, between landings, never in the
   middle of one.
7. **End.** When every landing is on `design/base`: the full gates (§7); the coordinator runs
   `confidence-review`, `rewrite-tournament` and `/sweep refactoring discover changed-update` on
   the `design/base` diff (fixes to `mx-feature`); the Impeccable critique of the rendered
   pages; the fidelity check, recorded in `VERIFICATION.md`; then the one whole-branch pre-merge
   review (§8). PR 298 is on `main` (`656cc6b67`), so nothing waits on it: merge `origin/main`
   into `design/base`; remove `docs/superpowers/design-grill/briefs/`, `landings.md` and, if any
   report reached it, `reports/` from `design/base` (O-23, owner, 2026-12-01: keep rulings,
   drop briefs; `01`, `02` and `03` stay as the decision record, and
   `declared-inputs-21st.md`, which they cite and the ruling does not name, stays unless the
   owner says otherwise); rerun the gates and the browser proof, open the final PR
   `design/base` → `main`, with its exemption from the 800-line cap recorded in the PR body
   (owner, 2026-12-02; below), run `/code-review` on it and act only on High or Medium
   findings.
   The PR manager merges on the owner's word.

The 800-line PR cap of the global rules cannot hold for the final PR. Ruled (owner,
2026-12-02: "approve O-21 wording and exempt the final PR", relayed by the lead coordinator):
the final PR is exempt from the cap, and its body records the exemption. The coordinator's
own ruling to that effect (C-P4) had been withdrawn, because an exemption loosens a global
gate, which only the owner may do. Each task still aims to stay small.

## 7. Gates (unchanged per session; "done" means each ran and exited 0)

| Stack | Per task (affected only) | Per landing | On `design/base` at the end |
|---|---|---|---|
| Web | `cd web && npx vitest run <affected files>`, run from `web/` (`npm --prefix web exec vitest run <files>` from the repo root is not used: it does not resolve the `@/` alias, which `web/vitest.config.ts` sets); `npm --prefix web run typecheck`; `npm --prefix web run lint` | `npm --prefix web run gates`; `npx --yes fallow@3.51.0 dead-code --root web` (as CI runs it); `node docs/design/preview/check-render.cjs --out <dir> --widths 1440,1280,1024 --stress [--theme <theme>] "/report/<run>#<page>" …` on each changed page; the brief's browser acceptance on the Northbridge run | all of these, plus `npm --prefix web run proof:connected` |
| Python | `timeout 300 uv run pytest <affected tests>`; `uv run python tools/quality_gate.py --base origin/design/base` | `uv run python tools/quality_gate.py --base <base> --checks code`, `--checks imports`; the tests the brief names; `uv run pytest tests/test_repo_rules.py`; the landing checklist additions below | the same |
| All | — | `gitleaks`; no new package without a decision record | the same |

**Landing checklist additions (coordinator, 2026-12-02; `01`, "Rulings after S0").** Besides
the per-landing gates above, the lead coordinator runs, at each landing:

- `uv run pytest -q proof/test_launcher.py` when the landing changes `proof/handoffs/` (CI
  46794078218 failed on a proof change that test pinned);
- `npm --prefix web run proof:connected` when the landing changes pages (`web/*.html`,
  `web/public/` or the connected bundle), run by the lead coordinator in branded Chrome and
  Edge: cloud sessions have only Chrome for Testing, cannot run it, and name it on their
  `Not verified:` line (L-S3b, L-S2a, L-S2b, L-S5b, L-S6b, L-S1c);
- `uv run python tools/quality_gate.py --checks security` on every landing (#313's bandit
  ratchet; its baseline is never raised).

The render check: `--out <dir>` is required. A report page is given by its full address,
`"/report/<run>#overview"`, where `<run>` comes from the report address that
`docs/design/preview/drive-synthetic-run.cjs` prints; a page outside a report is its plain path
(`"/library"`). `--theme <theme>` is passed once per theme (light, dark, dim) and only after
L-S1a is on `design/base`: the option does not exist before it.

The quality gate compares with `origin/main` unless told otherwise, which on these branches
would take in all of `design/base`. A session passes `--base origin/design/base`. The lead
coordinator passes `--base <pre-landing SHA>` at each landing (§6 step 4). The dispatched
`checks.yml` run compares its changed-code job with `HEAD~1` only, so it does not replace that
local run.

A Phase A landing whose gates need another session's landing (S2 before L-S1a) is "built, not
done", and its report says so. A cloud session that lacks a tool, `gh` or a skill skips that
step and names it on its `Not verified:` line. The Impeccable critique and any skipped skill
step are then run by the lead coordinator on `design/base`; completion stays pending until they
are (`AGENTS.md`). No probe or test approaches an OS limit: loops are capped at 1,000 and a
thread, process or file-limit failure is simulated by patching the call to raise.

## 8. Review roles

| Step | Agent | When |
|---|---|---|
| Plan critique | `mx-advisor` (Opus) | once, P-9 (done 2026-12-01); again only if the plan changes |
| Implementation | `mx-scaffold` by default where the task brief has a full spec and a pattern to copy; else `mx-feature` | every task |
| Task review | `mx-precise` (Opus) per code task; one batched `mx-feature` review for docs, config and decision-record tasks | after each task, in the session |
| Sensitive review | `mx-adversary` (Opus, xhigh): S4 only (the OpenFIGI key and outbound call; path validation; the order of reads, last-good data and admin edits), and WP stage 3 (recipients, attachments, send log). `mx-invariants` if S4's correctness depends on a read, a check and an admin edit interleaving. Never on UI, layout, copy, docs or tests | on those diffs, in the session |
| Re-review | only the fixed findings; `mx-feature` for a small fix; Opus only for a High or Medium fix | after a fix |
| Fix rounds | two Sonnet rounds at most; a third is `mx-autonomous` (root cause, smallest plan) then a fresh `mx-feature`; no fourth, the findings go to the owner | per task |
| Whole-branch pre-merge | `mx-architect` (Fable, high; fallback Opus xhigh, noted) running `adversarial-reviewer`, in a fresh agent | **once, on `design/base`, after all sessions land** |
| `/code-review` | the `/ship` review | once, on the final PR; adds no round |

Severity: CRITICAL → High, WARNING → Medium, NOTE → Low. Only High or Medium reopens review. Low
and Info ride with the next fix or one batch at the end. Findings that predate the change go to
the owner. Reviewers save each probe as a script named in the finding; the fixer runs it and
reports its exit code. Risk named: one review at the end reads a large diff. It is offset by
the per-task reviews, the coordinator's read of every landing, and the drift checks of §5a.

Ledger: the lead coordinator writes each task's line into `VERIFICATION.md` when its landing is
landed: `<session>-T<n> agent=<name> fix-rounds=<n> gates-first-pass=<y|n|n/a>
model=<requested>/<observed> effort=<requested>/<observed> wall=<minutes>m
cost=<amount|subscription>`, on one line. The observed model and effort are what the agent
reported; where a session cannot see them it writes `unverified` and never copies the requested
value. Cost is `subscription` when the route is unmetered. Each landing's entry also records the
pre-landing and post-landing SHAs of `design/base` (§6 step 4). A line above 3 fix rounds goes
to the owner. Sessions return their lines in their report and write no shared record.

## 9. Prior-art search record

| Need | Query and place | Found | Decision |
|---|---|---|---|
| RV book reader | this repo | `src/deploy_workflow/market_file.py` (validated read-only open, columns by header name, last-good data); `deploy_vii.inputs.portfolio_export` (xlsx reading, already used by `market_file.py`); `tools/synthetic_market_data.py` and `tests/fixtures/market-data/` (RV-book-shaped sheets as CSV, dirty cells, `schema.json` answer key); `src/deploy_workflow/sector_rv_refresh.py` | repurpose `market_file.py` and the fixtures; reuse the xlsx reader |
| OpenFIGI client | `gh search repos openfigi` | `OpenFIGI/api-examples` (Apache-2.0), `jwergieluk/openfigi` (MIT), `tlouarn/pyopenfigi` (MIT) | adapt the request shape with the standard library; no new package; licence re-read before any line is copied; docs fetched 2026-12-01 into S4's Declared inputs |
| Unsent Outlook draft | `gh search code "X-Unsent: 1"` | nothing reusable | build new with Python's `email` (standard library) |
| Thesis export | this repo | `src/deploy_workflow/credit_snapshot.py`, `credit_snapshot_formulas.py`, `credit_snapshot_workbook.py`, `react_frontend/deliverables.py`, `tests/fixtures/credit_snapshot/` | repurpose; the workbook writer stays the one allowed writer |
| Bento grid | `DESIGN.md` sources | React Bits Pro bento, shadcnblocks bento | adapt; CSS grid only (G-6) |
| Change badge, tile, tone | this repo | `web/src/pages/connected/signal.ts` (`changeText`, `tone`, `movedColour`), `components/kit`, `components/metric` | reuse the formatters unchanged; new kit components draw their output |
| Virtualised rows | `gh search repos "react virtualized table"`; `web/package.json` | six small personal repos, most with no licence; `web/package.json` has no windowing package | none adopted; in-house windowing, S5's `useRowWindow` (O-29, ruled C-O29, coordinator, 2026-12-02) |
| Owner's other repos | `gh repo list EricMG13` (30 repos); `gh search code --owner EricMG13` for "X-Unsent" and "virtual" | nothing reusable (hits were a browser flag, an SQLite FTS table and a patch text) | build new |

An empty search does not prove nothing exists.

## 10. Risks

| Risk | Effect | Mitigation |
|---|---|---|
| Sessions that depend on each other run at once (owner ruling) | drift on shared contracts; conflicts at landing | §1.9 frozen contracts; Phase A and B; one owner per file; contract-first order; drift checks; no stubs |
| A contract proves wrong once built | every dependant built against it | only the lead coordinator edits §1.9, on the owner's word, and messages every dependant; S2 reports a problem before working round it |
| A Phase A is thin and a session idles | cost with no output | Phase A lists are in each brief; a session that finishes pushes, reports and stops |
| R16 was still moving and 140 commits behind | S4, S5, S6 Phase B blocked; conflicts when it lands | closed: L-R16 landed on 2026-12-02 through `main` (O-4) and the closed file list is lifted (§5) |
| R15 to R18 existed only on one machine | lost work | closed: R15, R16, R17 and R17b are on `main` (PR 308); R18 is dropped (PR 309 closed; O-4) |
| `origin/main` moves (PR 298 is merged; work-PC packs and other PRs follow) | a session overrides a fix | the tip rule (§2); merge commits only |
| A cloud session cannot push or does not resume (the riskiest assumption) | seven sessions with no output; Phase B never starts | S1 first as a canary (§6 step 1); the landing log read at every start and resume; a resume prompt the owner pastes |
| CI does not run on `design/base` by itself | a red landing looks green | a dispatched `checks.yml` run after every landing, plus the local gates with `--base <pre-landing SHA>` (§6 step 4, §7) |
| An attempt runs past 2 hours | a half-done task on a branch | the `wip:` checkpoint rule (§6 step 2); a `wip:` commit never lands |
| `VERIFICATION.md` near its 1,000-line cap (849 after the P-3 trim) | `test_repo_rules` fails on a ledger line | the 950-line watch (P-3) |
| Cloud sessions cannot report or read local files | lost status; missing inputs | branch report is the source of truth; needed inputs are written into the briefs; skipped steps named under `Not verified:` |
| The evidence run and R16 probes live in `/private/tmp` | lost on reboot | P-2 |
| 21st.dev components pull packages (motion, icon sets, Radix, TanStack, d3) | dependency creep; CSP (everything is self-hosted); licences | adapt onto `react-aria-components`, Tailwind and Recharts, already pinned; any package needs a decision record; licence recorded per component |
| The tile and badge reach every page | design and final-audit tests pinned to the old look fail | a test changes only where a G-ruling changed the rule, with the ruling named beside it; answer keys are not weakened |
| Three themes against tests that parse the token register | `theme.test.ts`, `chart-lightness.test.ts`, `design-system.md` break | S1 changes register, CSS and tests together (`DESIGN.md` "Migration") |
| OpenFIGI sends data off the server | desk data or key exposed; rate-limit ban | only FIGIs are sent; key from the environment, never logged or shown; documented limits; switch off by default; `mx-adversary` review |
| One whole-branch review at the end | a late High finding touches many sessions | per-task reviews; landing reads; drift checks |
| A probe exhausts an OS limit | kernel panic on the Mac | caps at 1,000; simulate failures |
| Paid runs | cost | new module output is proved on `proof/handoffs` only; no provider is called |

## 11. Owner-pending

Still with the owner. The coordinator does not rule on these:

- Merges to `main`, the final PR included (§6 step 7).
- Credentials.
- Paid runs.
- The work-PC stages (`docs/work-pc/design-grill-pack.md`), because they need the owner's work PC. They
  include stage 0's two BDP columns (O-28; C-O28) and the Outlook `.eml` test (O-3; C-O3).
- The two Thesis-composer questions filed under O-8, for the work-PC phase: whether the
  composer offers the proposed recommendation of the 2026-11-25 ruling (R5, R6) as a
  suggestion, and whether G-25 replaces that ruling's R1, R2, R3 and R5.
- The owner's open findings from S4's T8 review. They predate the change, so they are the
  owner's, parked and not in T8 (owner, 2026-12-02):
  - H1: a ZIP member's size is understated, so decompression is unbounded.
  - H3: `handoff.py`'s page text is outside the upload budget.
  - M4: `prepare()`'s pack serialisation is outside the budget.
  - L1: parsing the ZIP directory costs CPU outside the budget.
- C-D3-1, reported to the owner: the owner's `/goal` of 2026-12-02 is taken as the owner's
  word for additive §1.9 amendments only (optional props, new optional fields), so S5 Q12's
  `rowCount` and `rowIndex` and S6 Q11's `DataTableColumn.help` stand; a change that renames,
  removes or alters a frozen name goes to the owner.

Ruled by the owner on 2026-12-02 ("approve O-21 wording and exempt the final PR", relayed by
the lead coordinator), after the coordinator withdrew its own rulings C-O21 and C-P4:

- O-21: `AGENTS.md` change 2 is approved and applied as `248a3dc7c` (Deliverables is tiles and
  the Thesis composer, with a preview of the Credit Snapshot; the Thesis export is that
  workbook). Change 3: the one-workbook bullet stands and no PDF file is approved (R3 stands).
  The wording is in `01-ruling-design-grill.md`, "The `AGENTS.md` change this needs".
- The final PR is exempt from the 800-line cap; its body records the exemption (§6).

Ruled by the owner on 2026-12-02 in the words "Yes, round 4" (from the lead coordinator's
record): S4 T8's fourth fix round, one fresh `mx-feature` round on this task's findings
H2, M1, M2 and M3, then `mx-adversary` (`01`, "Rulings after S0").

Ruled by the owner on 2026-12-02 (from the lead coordinator's record of the owner's words),
after round 4 left Mediums in its own changes (M-1 to M-3) and an answer-key breach (L-4; the
original key stands), so T8 is no longer pending:

- Round 5, "one round with this plan": one fix round on the root-cause plan, with `MAX_CELLS`
  150,000 and `MAX_WORK_BYTES` kept at 768 MiB, the whole-book pre-count choosing only the
  refusal message, and M3 narrowed to invalid UTF-8; the edited key line restored.
- Round 6, "Small round 6": duplicate worksheet targets are refused before any worksheet is
  decompressed (M2), and a sharedStrings part no longer moves the cell refusal (L1); stale
  comments (L3). The last review round.
- The follow-up, "One-line set fix": the duplicate check keeps a set beside the list;
  verified by the reviewer's probe, the keys and the gates, with no review round.
- T8 landed as L-S4b1-T8 (`407c2d31b`, 2026-12-02; §4). Its known limits, stated in the final
  PR: M1, an inline-string sheet with any non-ASCII character is charged 14x, not 10x, so
  such a book is refused at about 96% of the 150,000-cell cap, and an Excel-maximum styles
  part stays charged at about 198 MiB for the whole read (both need at least about 135,000
  cells; the largest real book has 63,000); L2 (Low), `x:`-prefixed cells are pre-counted 0,
  so an over-cap book of them is refused for memory, not named by its cell count. H1, H3, M4
  and L1 above stay parked with the owner.

Everything else that stood in this section was ruled by the lead coordinator on 2026-12-02
under the owner's `/goal` of that day ("act as coordinator, manage sub-sessions and apply your
recommendations to all questions and issues to plan completion"). An owner ruling wins over a
coordinator ruling, and seven of these were revised the same day to follow the owner's rulings
(C-O9, C-O18, C-O25, C-S2-13, C-S2-18, C-P2, C-S4-6). The text of each ruling, as revised, is in
`01-ruling-design-grill.md`: the O-items in "Open / waiting on owner", the rest in "Rulings
after S0", under "Coordinator rulings of 2026-12-02".

- The open items of `01`: O-1, O-3, O-7, O-9 to O-11, O-13 to O-20, O-22 and O-25 to O-30
  (C-O1 to C-O30, by the item's number), and the four leftovers of O-4 (C-O4r). O-26 and O-27
  (the Codex setting and OpenCode `ultrafast`) are closed with no change.
- The proposed values marked in `02-spec-amendments.md`: approved as built, and open to change
  at the end-of-run Impeccable critique (C-O19). O-19 is closed (owner, "Approve as built",
  2026-12-02); the markers outside §1.9 are removed and the built values recorded (C-R13, E6).
- S7's reconciliation check: the 0.5-of-the-unit tolerance is approved and the check stays
  flag-only for this redo (C-P1; §0 point 13).
- G-28's quarterly and LTM columns for CP-1B and CP-2G (C-P2 as revised, completed by C-S7-3;
  the files are in §5): S7, in L-S7b, extends CP-1B's T4.4 check. CP-2G's
  `_check_flow_period` is unchanged; CP-2G gets one instruction sentence and its chips offer
  FY.
- The notation remainder among PR 298's deferred findings (C-P3; §2a). Every row of §2a now
  names a ruling.
- Figma (C-P5, revised by C-D3-7): connected in the lead coordinator's session and used
  locally by the coordinator at the end-of-run design review; cloud sessions cannot reach
  it. The first form, replaced: Figma was not used.
- S4's Phase B items (C-S4-1 to C-S4-10; the split of L-S4b is in §4, the files in §5) and
  S2's report items (C-S2-2, 3, 4, 13, 16 to 19, 21 and 22).
- Low findings ride with the next fix in the same files or wait for the end batch (C-D3-6;
  corrected by C-D3b-2); S7's open Lows wait for the end batch, and the §1.5 colour row
  (D-1b) was applied by D-4 (C-D4-4). The first form said Low findings wait for the end
  batch.
- The later rulings of 2026-12-02: C-R17 to C-R19, C-S7-6 to C-S7-9, C-S3-1, and the S1,
  S3, S4, S5 and S6 session rulings and landing rules (`01`, "Rulings after S0", from
  "Later rulings of 2026-12-02").

Ruled by the owner before that: O-4 (R16 through `main`, R18 dropped), O-5, O-6, O-8 (the
recommendation chips), O-23, O-24 and O-32 (§0, §6 step 7); `AGENTS.md` change 1 (§6 step 4).

`02-spec-amendments.md` and the spec carry the ruled items that change spec text (O-7, O-9,
O-10, O-14, O-18, O-20, O-25, C-S2-13 and C-S2-18). The briefs still carry the defaults written
before these rulings; this revision does not edit them.

## 12. What "done" means for the whole redo

1. Every ruling G-1 to G-31 is built and its acceptance holds on the Northbridge synthetic run
   at 1440, 1280 and 1024 px in Light, Dark and Dim, or it is listed as owner-pending with its
   reason.
2. Every landing of S1 to S7 is on `design/base`, and the gates of §7 exit 0 there.
3. The Impeccable critique and the fidelity check are recorded in `VERIFICATION.md`, with the
   candidate and base they were run on.
4. The whole-branch review has no open High or Medium finding. Low and Info findings are fixed
   in one batch or listed for the owner.
5. PR 298 is on `main` (done: `656cc6b67`, 2026-12-01); `origin/main` is merged into
   `design/base`; the final PR carries `01`, `02` and `03` of `docs/superpowers/design-grill/`
   and no `briefs/`, `reports/` or `landings.md` (O-23, §6 step 7), records in its body its
   exemption from the 800-line cap (owner, 2026-12-02; §6, §11), and has passed
   `/code-review`; the owner has given the word; the PR manager has merged it.
6. Every task has its ledger line and `VERIFICATION.md` is under its cap.
7. The work-PC pack has passed each stage in order, function before visuals, including the
   Outlook test.

Not verified: GitNexus (the repository is not indexed, so no blast radius was taken); 21st.dev
component source and props (no fetched page shows them), the gauge page (404) and the licences
shown as "unknown" or "no-license"; whether a cloud session starts from the coordinator's pushed
worktree branch as relayed, and whether it can push and resume (the canary tests it); whether
the session-transcript tool or the claude.ai/code pages work for cloud sessions; that
`gh workflow run checks.yml --ref design/base` is accepted (the workflow declares
`workflow_dispatch`; no run was dispatched); R16's file list as merged (the test files added
to §5 were read from the local R16 and R18 branch tips named there, before PR 308 merged, and the
advisor's own list of them was not among this revision's inputs); the rulings in §0 points 1 to
5 were relayed by the launching coordinator and were not seen in the owner's own words, except
the one sentence quoted, points 6 to 13 were copied from the lead coordinator's record of the
owner's answers, and point 14 from the lead coordinator's message; whether `/goal` is supported
in claude.ai/code cloud sessions (not documented; the S1 canary checks it), and the two `/goal`
facts in §0 point 14, which the lead coordinator read and this revision's writer did not. For
the revision of 2026-12-02: the owner's card answers (O-4, O-8, the grid's export name, S4's
inherited Medium) were copied from the lead coordinator's record and not seen; the choices on
PR 298's deferred items were relayed by the PR manager; that L-S5a landed early "on the owner's
word" and that "FCF / debt" was "routed by the owner" are the landing log's words; neither web
test command was run by this revision's writer (the `@/` alias was read in
`web/vitest.config.ts`); `docs/rulings/2026-12-01-forecast-grid-default-view.md` and its fix are
in open PR 312, on neither `main` (`d6a990e25`) nor `design/base`; when this was written S2's
branch still exported the kit grid as `Bento`; S4's caps on `xlsx_content` are not written yet.
For the coordinator rulings of 2026-12-02: the owner's `/goal` was copied from the lead
coordinator's rulings file and not seen in the owner's session; S4's and S2's reports and task
lists (T5a to T8, T6, T7) were not read, so the tasks named in §4 and §5 are as the rulings
give them; `landings.md` (git history at `515dcb155`) was not re-read, so which of these landings are already in (the
ruling says L-R16 and L-S4a are) is not checked here; the two period checks C-P2 names were
found by name in the two files and not read; the owner's words on O-21 and the 800-line cap
were relayed by the lead coordinator and not seen. For the revision on the later rulings of
2026-12-02: they were copied from the lead coordinator's rulings file, and the owner's words
on T8's fourth round from its record of them, not seen; the sessions' reports, the commits,
CI runs and test counts they name, `rv_book.py`, `coverage_typed.py` and
`proof/test_launcher.py` were not read or run; whether T8's commits apply to `design/base`
on their own, without L-S4b1, was not checked. For C-D3-1, C-D3-7 and C-D3-8: copied from
the lead coordinator's rulings file, and the Figma entry from its owner-rulings record, not
seen; the §5 paths for `workbook_sheets`, `credit_snapshot`, `reference_portfolios` and
`portfolio_workbook` were found with `git grep` and `git ls-files` by this revision's
writer, and the catch and refusal texts in them were not read; L-S1c's file list was read
from its five commits with `git show --name-only`. For C-D3b-1 and C-D3b-2: copied from
the same file, not seen; L-S1c's change to `ModuleNav.tsx` was read only as a one-line
count.
For D-7: C-L4b1-split, the PC- rulings and the T8 rounds were copied from the lead
coordinator's rulings file and its record of the owner's words, not seen; S5's wait for L-S5b
and the L-S5c row are as the coordinator relayed them, S5's report not read; `bce0b0d23` and
`407c2d31b` were read as commit subjects on `design/base`, their diffs and tests not read or
run; S4's, S5's and S6's briefs and task lists were not read, so T6, T5b, K6, T5d, T4b and the
C- task names are as the rulings give them; `StaleMark.tsx` does not exist yet. That T5b's
cut-over is what changes `react_frontend/__init__.py` is the coordinator's statement, not read
in S4's branch; the B405 fix was read as commit subjects and its `landings.md` row (git history at `515dcb155`) only.
For E6: C-S3-6 was copied from the lead coordinator's rulings file, not seen; the five paths
were found on `design/base` `c5396e305`; whether S3 has made its period-kind change in them
was not read.
