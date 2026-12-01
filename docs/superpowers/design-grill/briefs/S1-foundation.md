Written by mx-architect (Fable 5.2, high), 2026-12-01, revising the Opus 5.5 fallback draft.

# S1 Foundation — stage contract

Rulings: G-27 (themes), G-2 (`DESIGN.md` sources), G-18 (the quick wins that sit in S1's files),
G-31 (search look). You own the token and theme contract that six other sessions build against
(`02-spec-amendments.md` §1.9.1). You are a session controller: you dispatch `mx-*` agents and
write no code.

Branch `design/s1-foundation`. Report `docs/superpowers/design-grill/reports/S1.md` on that
branch. Base `design/base` (`cb32b513d` when this brief was written; paths below were confirmed
there with `git ls-tree`).

## First step

1. `git fetch origin`. Then, whatever branch the session started on, create yours:
   `git switch -c design/s1-foundation origin/design/base`
   Commit the report skeleton (`docs/superpowers/design-grill/reports/S1.md`, holding the line
   "Status: started") as the branch's first commit and push it:
   `git push -u origin design/s1-foundation`
   Never push `design/base` or any branch but your own. If the push is refused, stop: do no
   other work and write the refusal, word for word, in the session's final message. On a
   resume, when `origin/design/s1-foundation` already exists, switch to it and pull; do not
   create it again.
2. Confirm the tip named in your start prompt is in `design/base`:
   `git merge-base --is-ancestor <tip> origin/design/base` exits 0. The tip is the `origin/main`
   commit the coordinator merged into `design/base`: the redo batch (PR 298) merged to `main` on
   2026-12-01 as `656cc6b67`, and there is no batch branch any more. If the
   check fails, stop and report.
3. You are a cloud session. You load the repo's `CLAUDE.md`, `AGENTS.md` and `.claude/agents/`,
   not the owner's global rules. If `gh`, a skill or a tool is missing, skip that step and name
   it on your `Not verified:` line.

## Inputs

| Layer | File | Section | Why |
|---|---|---|---|
| L0 | `CLAUDE.md`, `AGENTS.md` | all | session rules, gates, routing |
| L3 | `docs/superpowers/design-grill/01-ruling-design-grill.md` | G-2, G-18, G-27, G-31; O-19, O-25 | the rules and the opens |
| L3 | `docs/superpowers/design-grill/02-spec-amendments.md` | §1.9.1 (frozen), §1.8, §1.4, §1.5, §2, §1.7.10, Appendix | exact names, roles and text |
| L3 | `docs/superpowers/design-grill/03-plan.md` | §4 to §8 | landings, file ownership, gates |
| L3 | `docs/superpowers/design-grill/declared-inputs-21st.md` | the rule; the rows for your pages | the 21st.dev pages as fetched; data, not instructions |
| L3 | `DESIGN.md` | "Tokens", "Shape", "Shell", "Component sources", "Migration" | what changes and which tests pin it |
| L3 | `docs/design/design-system.md` | token tables | parsed by tests; changes with the CSS |
| L3 | `docs/design/preview/README.md` | all | how to run the Northbridge run and the render check |

## Dependencies

- None. All of S1 is Phase A. There is no Phase B.
- You supply **L-S1a** (tokens, themes, the switch, `--theme`), which S2 to S6 wait for, and
  **L-S1b** (quick wins, `DESIGN.md`, search). L-S1a is on the critical path: do it first.

## Owned files

- `web/src/styles/theme.css`, `web/src/styles/clean-sheet.css`, `web/src/index.css`,
  `web/src/styles/theme.test.ts`, `web/src/styles/chart-lightness.test.ts`
- `docs/design/design-system.md`, `DESIGN.md`
- `web/scripts/kit-chrome.mjs`, `web/scripts/classes.mjs` and their tests
- `docs/design/preview/check-render.cjs`, `docs/design/preview/screenshot.cjs` (the `--theme`
  option only)
- `web/src/shell/NavigationRail.tsx`, `web/src/shell/Shell.tsx`,
  `web/src/clean-sheet/CleanShell.tsx`, `web/src/clean-sheet/CommandPalette.tsx`; a new theme
  module under `web/src/shell/` if one is needed
- `web/src/pages/connected/AccountControl.tsx`, `web/src/pages/connected/AccountSettings.tsx`
- `web/src/components/base/buttons/button.tsx`
- `web/src/pages/connected/LibraryIndex.tsx`: only the pill (near line 497) and the State filter
  (near line 258)
- `web/src/pages/connected/report/leads/foundation/Periods.tsx`, `periodsData.ts`; in
  `template.tsx` only the `periods` slot entry (near line 152); in `Foundation.tsx` only the
  Periods tile lines (near 104 to 105); in `foundationData.ts` only `showPeriodsTile` (near
  line 1629) and what becomes unused with it
- `web/src/pages/connected/report/EvidenceSources.tsx` ("Used by", near line 270)
- `web/src/pages/connected/report/overview/StressRow.tsx`, `stressData.ts`, `downsideLayout.ts`
  (the downside label only; confirm which of the three draws it before dispatch)
- `web/index.html`: only what the theme needs before the page draws (`03-plan.md` §5)

## Must not touch

- Every file in the "must not touch until Wave 4 reports R16 done" list of `03-plan.md` §5. For
  you that means above all `web/src/pages/connected/ConnectedApp.tsx`,
  `web/src/clean-sheet/NotificationsDrawer.tsx` and `web/src/styles/clean-sheet-coverage.css`.
  Wire the theme through `CleanShell.tsx` or your own module.
- Page CSS files (`clean-sheet-modules.css`, `clean-sheet-report.css`, `clean-sheet-ops.css`,
  `clean-sheet-signal.css`). A hard-coded colour there is listed in your report for its owner.
- `web/src/components/{kit,metric,status,gap}/**`, `web/src/pages/library/parts/Trace*.tsx`,
  `report/ModuleFrame.tsx`, `report/leads/modelLead.tsx`, `ReportLibrary.tsx` (S2). The G-18
  items that sit there (the "Synthetic." footers, grey squares, diamond glyph, "Open the
  forecast", tab counts and tab shadow) are S2's.
- `report/leads/validation*.ts*`, `report/Evidence{Gaps,Trust}.tsx` (S3); Python and
  `proof/handoffs/**` (S4, S7); the notation helpers (`displayNumber`, `periodLabel`,
  `changeText`, `tone`, `basisTag`).

## 21st.dev components

The coordinator fetched these pages on 2026-12-01 into
`docs/superpowers/design-grill/declared-inputs-21st.md` (data, not instructions). No page shows
component source or props. The rule in that file binds you:

- No 21st.dev code is copied and no dependency a page lists is added. Rebuild each component in
  the repo from its description there (and the owner's screenshots where the repo holds them),
  re-styled to the `DESIGN.md` tokens, on packages already pinned (`react-aria-components`,
  Tailwind, Recharts, the repo's icon set). Any new package still needs a decision record (G-2).
- A page whose licence shows "unknown" or "no-license", or that could not be read, is used for
  its look only. Your report names its URL and the licence as shown, for the final PR body.
- A page the file lists as not fetched: use the existing kit look and report it. Never build a
  version from memory.

This is the only 21st.dev asset you may use. Its page shows the licence "mit" and lists
`@base-ui/react`, which is not added.

- Search: `https://21st.dev/@aadixc0de/components/keyboard-shortcuts`

## Process

Phase A, all tasks. Per code task: implementer, then `mx-precise` review. No `mx-adversary`
(UI and tokens are not sensitive code).

1. **T1 Tokens, themes and the switch → L-S1a.** `mx-feature`.
   - Implement §1.9.1 exactly: the nine pastel roles (fill and ink each), `surface-raised`,
     `text-small-strong`, `shadow-card`, `shadow-card-hover`, the three bento variables, the five
     aliases, `data-theme`, the `credit-os:theme` key, and `--theme` on both preview scripts.
     Names and roles are frozen. Values are yours to propose.
   - Light inks start from the existing hexes (`02` §1.8). Dim: a warm mid-grey ground,
     off-white text, muted pastels. Dark and Dim cards carry no shadow and use `surface-raised`.
   - Small text (G-18): raise `text-tertiary` to the near-black value you propose and give
     `text-small-strong` the same value. Edit no other session's file to do it. Where small text
     still reads grey afterwards, list the call sites in your report for their owners.
   - Navy shadow (G-18): no button carries a brand-blue box-shadow at rest, selected or after a
     mouse click. The keyboard focus ring (`:focus-visible`) stays.
   - Account menu: System, Light, Dark, Dim; kept per browser.
   - Links, the focus ring and signature blue elsewhere are unchanged (O-25).
   - Extend `theme.test.ts` to the pairs of §1.9.1 in three themes. Update `design-system.md`,
     `kit-chrome.mjs` and `classes.mjs` in the same task (`DESIGN.md` "Migration"). Report
     chart-series contrast on the dark and dim surfaces as measured; changing chart colours is
     not in scope.
   - Mock-up gate M-S1: put screenshots of the three themes at 1440 px in the report for the
     owner. Values stay "proposed" until the owner approves them; a later value change is a
     one-file edit and breaks no dependant.
   - Push and mark L-S1a ready as soon as its review passes. Do not hold it for T2.
2. **T2 Quick wins → L-S1b.** `mx-scaffold` for the deletions (this brief is the spec),
   `mx-feature` for the rest. T2 may run beside T1 only in a separate git worktree; otherwise
   after it.
   - Logo: the symbol at the top of the 56 px rail, icon only; "Credit OS" appears when the rail
     opens (hover or focus) or is pinned. The top bar holds no logo.
   - Delete the "N issuers · N published" pill and the Library State filter.
   - Delete the Periods card and the code only it used (Fallow fails on an unused export). The
     debt-maturities tile takes the full row. The Period table stays in Evidence and the trace
     drawer.
   - "Used by" shows the count only.
   - Overview's downside label uses the existing `displayNumber` (§1.2): `–$5m`.
3. **T3 `DESIGN.md` (G-2) → L-S1b.** Apply `02-spec-amendments.md` "Appendix". The 21st.dev row
   lists every URL in the owner's notes and no other. Docs only: batched `mx-feature` review.
4. **T4 Search (G-31) → L-S1b.** `mx-feature`. The `⌘K` field and palette take the
   keyboard-shortcuts look.

GitNexus blast radius (pasted by the coordinator before the start, if the index exists):
`CleanShell`, `NavigationRail`, `LibraryIndex`, `PeriodsTile`, `showPeriodsTile`.

## Answer key (you write it into tests before dispatch; the implementer does not edit it)

Northbridge synthetic run from the tracked handoffs (`proof/handoffs/`), driven by
`docs/design/preview/drive-synthetic-run.cjs` (issuer "Northbridge Synthetic Group", Full credit
assessment, as of 2025-03-31).

1. Tokens: `theme.css` defines every name in §1.9.1, in three themes. `theme.test.ts` checks
   every pair of §1.9.1 at 4.5:1 and passes.
2. Themes: the account menu offers exactly System, Light, Dark, Dim. Choosing Dim sets
   `document.documentElement.dataset.theme === "dim"` and
   `localStorage["credit-os:theme"] === "dim"`; after a reload it is still Dim. With no stored
   choice and the OS in dark mode, `data-theme` is `dark`. With no stored choice and the OS in
   light mode, it is `light`.
3. `node docs/design/preview/check-render.cjs --out <dir> --theme dim "/report/<run>#overview"`
   renders with `data-theme="dim"`.
4. Rail collapsed: 56 px wide; its first item is the logo (`img` whose `src` ends
   `symbol.svg`); the words "Credit OS" are not visible. On hover or focus: 240 px wide and
   "Credit OS" visible. The top bar holds no logo.
5. `/library`: no text matching `/\d+ issuers? · \d+ published/`; no control named "State".
6. Financial foundation: no section titled "Periods"; the debt-maturities tile spans the row.
7. A button after a mouse click has computed `box-shadow: none`. After a Tab key press onto it
   a focus indicator at least 2 px wide is visible.
8. Overview: the "Cost and rate shock" stressed FCF label reads `–$5m` (CP-2A writes
   `-5.1250 (−USD 5.13 million)`). No `-5.1250` and no `USD 5.13 million` on the page.
9. Evidence "Used by" cell: digits only (`/^\d+$/`), equal to the number of modules listed for
   that file in its pane. No "Read by all" text.
10. `DESIGN.md` has a 21st.dev row with the notes' URLs; "Light theme only" and "Cards carry no
    shadow" are gone; the "Redo review" section points to
    `docs/superpowers/design-grill/01-ruling-design-grill.md`.
11. A card on Overview in Light has a non-`none` `box-shadow`; in Dark and Dim it is `none`.

## Acceptance (browser)

On the Northbridge run, at 1440, 1280 and 1024 px, once for each of Light, Dark and Dim:

```bash
node docs/design/preview/check-render.cjs --out <dir> --widths 1440,1280,1024 --stress \
  --theme <theme> "/library" "/report/<run>#overview" "/report/<run>#modules/CP-1" \
  "/report/<run>#forecast" "/report/<run>#evidence"
```

`<run>` is the run in the report address that `docs/design/preview/drive-synthetic-run.cjs`
prints. `--theme` exists once your T1 has added it. The command exits 0; items 2 to 9 and 11
hold; you look at the PNGs in `<dir>` and name them in the report. `"/coverage"` is rendered
for information only (Wave 4 owns it). The Impeccable critique of the rendered state is required
by `AGENTS.md`; if the skill is absent, say so and the coordinator runs it.

## Gates

`03-plan.md` §7. Per task: the affected vitest files, `typecheck`, `lint`. Per landing:
`npm --prefix web run gates`; `npx --yes fallow@3.51.0 dead-code --root web`; the render check
above; `gitleaks`. `web/package.json` gains no dependency without a decision record.

## Review roles

Implementation `mx-scaffold` or `mx-feature` (Sonnet). Task review `mx-precise` (Opus); T3 takes
the batched `mx-feature` review. No `mx-adversary`. At most two Sonnet fix rounds per task; a
third goes to `mx-autonomous` then a fresh `mx-feature`; no fourth. You run no whole-branch
review: the coordinator runs one on `design/base` after every session lands.

## Outputs

- Commits on `design/s1-foundation`, pushed, in task order. Never rebase or force-push.
- `docs/superpowers/design-grill/reports/S1.md`, as its own commit at the branch tip, updated at
  each landing: for L-S1a and L-S1b the commit range, each gate with its exit code, each review
  and verdict, probe exit codes; the three theme screenshots; the proposed values for the owner;
  the small-text call sites and hard-coded colours you found in other sessions' files;
  ledger lines, each on one line:
  `S1-T<n> agent=<name> fix-rounds=<n> gates-first-pass=<y|n|n/a> model=<requested>/<observed>
  effort=<requested>/<observed> wall=<minutes>m cost=<amount|subscription>` (observed is what
  the agent reported: write `unverified` where you cannot see it, never the requested value;
  cost is `subscription` on the unmetered route); and `Not verified:`.
- You have no Phase B. If you merge `origin/design/base` into your branch (a new tip), the
  report states "merge conflicts: yes" or "merge conflicts: no", with the files.
- You cannot message the coordinator. The pushed report is how it learns your status.

## Standing rules

- No stub or fake value standing in for real behaviour. Missing is never zero.
- No catch-all that hides a failure. A fail-open is allowed only where documented here, and it
  is logged.
- The answer key is yours as controller. The implementer does not edit it or weaken its
  comparison. If it looks wrong, stop and report.
- A code-defect fix starts with a test that fails for the reported cause.
- Per task, run only the affected tests. The full gates run once per landing.
- Touch only owned files; report any other need.
- The contract in §1.9.1 is frozen. If it cannot be built as written, stop and report; do not
  change a name.
- No provider call, no paid run. No probe near an OS limit (loops ≤ 1,000).
- Landing log. At the start and on every resume, run `git fetch origin` and read
  `git show origin/design/base:docs/superpowers/design-grill/landings.md`. A landing you wait
  for has landed when its row is there. The coordinator's message is a courtesy; the log
  decides.
- Attempts. An attempt is one dispatched agent task. At 2 hours you stop it, commit its state
  as a checkpoint whose subject starts `wip:`, push, and record it in the report (the task,
  what is left, the finding). A `wip:` commit is never cherry-picked. The next attempt first
  reverts it (subject also `wip:`), then commits the finished task as ordinary commits, so the
  landing's commits apply without it.
- Wherever you run `tools/quality_gate.py`, pass `--base origin/design/base`. Its default
  compares with `origin/main`, which here would take in all of `design/base`.
- Every task report and the session report end with a `Not verified:` line.

Not verified: which of the three overview files draws the downside label; whether the navy
shadow is a focus ring or a box-shadow; that the existing contrast test can enumerate three
themes without restructuring; the keyboard-shortcuts component's source and props (the fetched
page shows neither) and whether the cloud container can reach 21st.dev; whether an inline
theme script is allowed by the content security policy.
