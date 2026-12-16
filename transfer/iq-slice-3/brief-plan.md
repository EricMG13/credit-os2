# Brief: IQ slice 3 implementation plan (mx-architect)

Base: origin/main a2f974b923971c94be80009493b5caf36841d349. Write ONE file:
`docs/superpowers/plans/2026-12-14-iq-slice-3.md`, in the form of the slice 0 plan
(`docs/superpowers/plans/2026-12-14-iq-slice-0.md`): header (date, revision 1, spec rev 9, rulings,
base, branches), Global constraints, Review focus, Answers from the code, Plan decisions (PD-n),
File map, Tasks (Task 0 pre-flight first), Answer key to tests table, Finish, Not verified.
Target length: at most 330 lines. Do not edit any other file. Do not commit.

## Inputs
- Spec `docs/superpowers/specs/2026-12-14-iq.md` rev 9: section 14 row "3" is the whole contract:
  Inputs: slice 2. Outputs: many-topic skills (D697); theme sheet with the analyst's signed ordering
  and stated criteria, unranked names listed apart (D589, D683); topic pages for sector, industry,
  market; "an input changed" for published inputs only (L2); others' calls folded until the analyst
  has written their own. Acceptance case: D683, two issuers, one without comparable evidence, shown
  unranked; key per D1013. Decide before its plan: how a market topic binds to an RV book row id.
  Also read sections 2 (Topic page row: components/card for recommendations side by side,
  components/timeline for notes by date), 4 (glossary: Topic includes Bloomberg sector, Bloomberg
  industry, market; a watchlist expands to its issuers), 5 (topics/inputs records), 6.1, 10, 12, 13,
  14 (signed claims rules: sourced/recomputed/accepted/unresolved), 15, 16, 19.
- The decision sources (`swarm/grill-answers.md` D589/D683/D697, `review-iq.md` L2) are NOT in the
  repository. Every reading of them is from the spec's one-line summaries: say so in each PD that
  relies on one, and list "confirm the readings of D589, D683, D697, L2" as an owner item.
- Owner D1214: every slice is built now, in parallel, against the spec, accepting rework when
  earlier slices land. Slices 0, 1a, 2 are not on main (no `src/deploy_workflow/iq/` exists). Slice 0's
  plan is on main; slice 1a and 2 plans are to be on branches `iq-slice-1a`, `iq-slice-2`, which did
  not exist on GitHub at a2f974b9. Mark every task that needs their code "awaits slice N" and say
  main is merged in as they land (never rebase or force-push).
- Code facts (read them yourself, cite path:line at a2f974b9):
  - Bloomberg Industry/Sector exist only in the desk RV book: `src/deploy_workflow/sector_taxonomy.py`
    `classify_row` (taxonomy `bloomberg_industry`: l1 = the `Industry` column, l2 = `Sector`);
    `react_frontend/market_match.py` `_catalog`, `_unique` (issuer-to-RV-row match via
    `deploy_workflow/rv_matching.py`). BICS is out of v1 (D698): the run identity's `sector_l1/l2`
    (`src/deploy_vii/context.py:122-129`, validated against BICS at `:633-643`) must not be used as a
    sector/industry topic.
  - `.importlinter`: `deploy_workflow` layers are exhaustive; slice 0 puts `iq` in the top layer beside
    `accounts`, which also holds `rv_book`, `sector_taxonomy`, `rv_matching` (same layer may import
    each other). `deploy_workflow` never imports `react_frontend`.
  - Slice 0 plan interfaces (Task 2 `Store`, `InputRow`, `Topic`, `Snapshot`; Task 3 `RunRef`,
    `Issuer`, `issuers`, `topic_for`): `InputRow.run_id`/`run_digest` are `str` (not null) and
    `topics.kind` allows issuer, sector, industry, market. An input on a sector/industry/market topic
    has no run, so the store needs nullable run fields for non-issuer topics: a schema change slice 3
    makes after slice 0 (version 2, with the backup step the spec puts in slice 1a-1): "awaits slice 0
    and 1a".
  - Components: `web/src/components/card/Card.tsx`, `web/src/components/timeline/Timeline.tsx`.
  - Quality gate: `uv run python tools/quality_gate.py` (strict mypy, ruff, complexity, format on
    changed code) and `--checks security`.

## Shape the plan must take (coordinator's decisions; refine wording, keep the substance)
1. Split tasks into BUILDABLE NOW and AWAITS. Buildable-now tasks are pure functions over plain data in
   new modules under `src/deploy_workflow/iq/`, importing nothing from slices 0/1a/2. Where they read a
   slice 0 row or a slice 2 claim record they take a `typing.Protocol` that names only the attributes
   used, matching the slice 0 plan's dataclass field names and the spec section 14 claim fields, so the
   later rows satisfy it structurally. `src/deploy_workflow/iq/__init__.py` is created empty (slice 0
   creates the same empty file; identical add/add merges cleanly), and `.importlinter` gets `iq` in the
   top layer exactly as slice 0's plan says (one token added to that layer line).
2. Buildable now, in this order (each its own task, own tests, own review):
   - Task 2 `iq/theme_sheet.py`: the D683 core. Criteria = list of {metric, unit, direction
     (higher first | lower first)} plus one reference calendar quarter for the sheet (periods grouped
     by the calendar quarter they end in, as the third AGENTS.md exception already rules for Coverage).
     An issuer has comparable evidence when, for every criterion, it has a claim with status sourced
     or recomputed, its own issuer key, the criterion's metric and unit, and a period ending in the
     reference quarter. Otherwise it is unranked, with one reason per failing criterion from a fixed
     list (no checked figure; accepted, not checked; unresolved; period not in the reference quarter;
     unit differs). The ORDER is the analyst's, never computed: the analyst submits an ordering of issuer
     keys that must be exactly the comparable set, each once; an unranked name in it, a missing
     comparable name or a repeat is refused with a fixed code. Unranked names are listed apart, ordered
     by name case-folded then key. No score, no computed rank, no check of the order against the
     values (record as PD). At least one criterion; no repeated (metric, unit). The result is the
     sheet's content model (ranked rows with each criterion's claim, unranked rows with reasons);
     signing it is slice 2's sign-off (awaits slice 2).
   - Task 3 `iq/topic_page.py`: projection of a topic's inputs for one viewer: cards = live
     Recommendations (one per author, section 6.1 order, leader first, Agrees/Differs by 6.2 direction
     of grade only between analyst grades), timeline = published Notes and Research newest first,
     withdrawn rows in withdrawn form (no text), private-label rows never. Folding: while
     `own_view_written` is false, other authors' Recommendations are folded: only their count is
     returned, with no author, grade, date, text, leader or Agrees/Differs; the viewer's own
     Recommendations and every Note and Research are shown. `own_view_written` is computed by the
     caller (awaits slice 2: a thesis version on an idea that holds this topic, or a Recommendation by
     the viewer on this topic in any state; once written it stays unfolded). Topic kinds accepted:
     sector, industry; market refused while `MARKET_TOPICS_ENABLED = False` (owner item).
   - Task 4 `iq/input_changes.py` (L2): given the inputs a signed sheet cited, each with the state and
     rev it had at signing, and the current rows, list "an input changed" items only for inputs that
     were published with a public label at signing and whose state or rev now differs (replaced,
     withdrawn), plus none for drafts or private-label rows. Fixed change kinds; no text of a
     withdrawn input.
   - (If it fits the 800-line PR limit, otherwise listed as next) Task 5 `iq/topic_keys.py`: key form
     `sector:<text as written>`, `industry:<text as written>`, `market:<rv row id>`; the sector and
     industry catalogue from RV book rows classified with taxonomy `bloomberg_industry` only (reuse
     `classify_row`); market keys refused while the flag is off. And many-topic expansion (D697) of a
     list of picks to issuer keys: issuer -> itself; watchlist -> its issuers; sector/industry -> the
     member issuers given as a plain mapping by the caller; order of first appearance, duplicates
     dropped, any private pick makes the result private.
3. AWAITS tasks (spell out inputs, outputs, files, tests, and which slice): store version 2 for
   non-issuer topic inputs (label from the writing session, no run copy) [slice 0, 1a];
   issuer-to-Bloomberg-Industry/Sector membership read at request time via the RV match in
   `react_frontend` [slice 0]; routes: topic page GET, publish on a sector/industry topic, theme sheet
   draft/sign, "an input changed" on sheet read [slice 0, 2]; many-topic skills in the / menu and the
   "topic's published inputs" read tool returning others' calls folded [slice 1a, 2]; web topic page
   (card + timeline) and theme sheet page with own browser proofs on the signed-in proof server of
   slice 0 Task 5 and Impeccable [slice 0, 2]; slice 3 decision record and whether AGENTS.md needs text
   (topic pages are inside IQ, not the issuer library: say what you find) [owner key approval];
   market topics [owner item].
4. Owner items (numbered OI-1..): OI-1 how a market topic binds to an RV book row id (market stays
   behind a disabled flag; sector and industry built first); OI-2 approve the D1013 key (it is
   UNAPPROVED; owner D1214 lets the buildable-now tasks start against it, accepting rework); OI-3
   confirm the readings of D589, D683, D697, L2 that were made without the source text; OI-4 whether
   folding also applies on the Credit OS Overview block (the plan says no: slice 0/2's Overview is open
   to readers and its keys are frozen); OI-5 where else "an input changed" is shown (plan: signed
   sheets only; chat notices and the slice 5 inbox not built).
5. Answer key: leave a section `## Answer key (D1013, draft, NOT APPROVED)` containing exactly the line
   `<!-- KEY: drafted separately by a non-building reviewer and inserted by the coordinator -->`.
   Name the keys' rows T3-1.. in the "Answer key to tests" table only by the test names you plan;
   the coordinator will reconcile names after the key is drafted.
6. Routes and roles: writers `mx-feature` (Claude Sonnet 5.5 medium) and reviewers `mx-precise`
   (Claude Opus 5.5 high), both Claude: name this as a route gap against Model routes (Codex writer,
   Sol slot A and Neon slot B cannot launch from a cloud session; task review pair rule 3 then closes
   only under the D637 exception, flagged). `mx-adversary` on Task 4 and on every AWAITS route task.
   No provider call, no paid run, no workbook. At most two fix rounds then root cause then owner.
7. Global constraints: copy the slice 0 plan's standing text (no stub or fake value; no catch-all
   hiding a failure; answer key not edited; `Not verified:` ends every report; a code fix starts with
   a failing test; no real issuer or person names: use `Example P`, `Example Q`...; PR at most 800
   changed lines tests included; only the coordinator writes VERIFICATION.md, rulings, ledger lines;
   merges are the owner's through the PR manager).
8. Branch: this cloud session may push only `claude/adoring-newton-gxixyv`; state that PR 3-1 (this
   plan plus the buildable-now tasks that fit 800 lines) is on it, and later PRs use `iq/s3-<pr>-<name>`
   when the owner permits more branches.
9. Prior art (CLAUDE.md): record that the coordinator searched (`gh api search/code`: "topic page
   timeline" and "unranked" in this repo; "theme sheet" public; `search/repositories` "analyst ranking
   unranked criteria signed"), found only this repo's spec/design docs and unrelated public code, and
   the decision: build new, reusing `classify_row`, `rv_matching`, `Card`, `Timeline` and the slice 0
   store pattern.

End your report with the file's line count and a `Not verified:` line.
