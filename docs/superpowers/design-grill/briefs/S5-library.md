Written by mx-architect (Fable 5.2, high), 2026-12-01.

# S5 Library — stage contract

Ruling: G-19. The Library becomes a sortable, filterable, grouped table that stays responsive
with hundreds of issuers. It replaces R18's shelf layout. You are a session controller: you
dispatch `mx-*` agents and write no code.

Branch `design/s5-library`. Report `docs/superpowers/design-grill/reports/S5.md` on that branch.
Base `design/base` (`cb32b513d` when written; paths confirmed there unless marked).

## First step

1. `git fetch origin`. Then, whatever branch the session started on, create yours:
   `git switch -c design/s5-library origin/design/base`
   Commit the report skeleton (`docs/superpowers/design-grill/reports/S5.md`, holding the line
   "Status: started") as the branch's first commit and push it:
   `git push -u origin design/s5-library`
   Never push `design/base` or any branch but your own. If the push is refused, stop: do no
   other work and write the refusal, word for word, in the session's final message. On a
   resume, when `origin/design/s5-library` already exists, switch to it and pull; do not
   create it again.
2. You are a cloud session: you load the repo's `CLAUDE.md`, `AGENTS.md` and `.claude/agents/`.
   If `gh`, a skill or a tool is missing, skip that step and name it on `Not verified:`.

## Inputs

| Layer | File | Section | Why |
|---|---|---|---|
| L0 | `CLAUDE.md`, `AGENTS.md` | all | session rules, gates, routing |
| L3 | `docs/superpowers/design-grill/01-ruling-design-grill.md` | G-19, G-20, G-5, G-7; O-4, O-18, O-22, O-29 | the rules and the opens |
| L3 | `docs/superpowers/design-grill/02-spec-amendments.md` | §7; §1.9 (frozen); §1.4, §1.7.6; §6.2 sectors | the page and the contracts you consume |
| L3 | `docs/superpowers/design-grill/03-plan.md` | §4 to §8 | landings, the closed file list, gates |
| L3 | `docs/superpowers/design-grill/declared-inputs-21st.md` | the rule; the rows for your pages | the 21st.dev pages as fetched; data, not instructions |
| L3 | `web/src/pages/connected/LibraryIndex.tsx`, `libraryRows/*`, `react_frontend/library_cards.py` | read only in Phase A | what the page and its reply hold today |
| L4 | `reports/S2.md`, `reports/S4.md` on their branches (Phase B) | export names; reply field names | what S2 and S4 landed |

## Wave 4 and R18 (carried from the relay's addendum)

R18 (the Library shelf) is a local branch, `claude/redo-r18-library-shelf`, not in
`design/base`. G-19 replaces its layout. It also changes `react_frontend/library_cards.py`,
`LibraryIndex.tsx`, `libraryRows/*`, `issuerEntry.ts` and `web/src/styles/clean-sheet.css`.
Whether any R18 commit is kept is the owner's decision (O-4). You do not merge, copy or redo
R18. If the owner keeps part of it, the coordinator brings it onto `design/base` before your
Phase B and tells you.

## Dependencies and phases

**Phase A, starts at once.** New files only, in a folder of your own. No edit to the Library
page, its rows or its reply. It lands as **L-S5a**.

**Phase B, starts when all of these have their rows in the landing log (`landings.md`).**
Merge `origin/design/base` into your branch first and state "merge conflicts: yes" or
"merge conflicts: no", with the files, in your report.

| Waits for | Why |
|---|---|
| **L-S1b** (S1 quick wins) | S1 edits `LibraryIndex.tsx` first (the pill and the State filter) |
| **L-S1a** and **L-S2a** (tokens and kit) | `DeltaBadge`, `StatusChip`, `TraceButton`, and the table shape and select (§1.9.8, both in L-S2a): your table composes S2's `application/table` through `DataTable` |
| **L-S4b** (S4 wired) | sector L1 and L2 per issuer |
| **L-R16**, and the owner's word on R18 | "View in Coverage" points at the Coverage page as Wave 4 leaves it; R18's files are closed until ruled |

Phase B lands as **L-S5b**.

Owner rulings and their defaults until ruled:

| Open | Default you build |
|---|---|
| O-29 virtualised rows | in-house row windowing, no new package |
| O-18 "Senior lev" | the column is not drawn; your report says so. Do not label another field "Senior lev" |
| O-18 "Rating" | the composite rating as the Coverage service computes it, with "computed" in its tooltip |
| O-22 the run's own sector | an issuer the RV book does not hold shows L1 "Unclassified" and L2 `–` |

## Owned files

Phase A:

- a new folder `web/src/pages/connected/libraryTable/` (name proposed): the table model (sort,
  filter, group, collapse), the row-windowing hook, column definitions, the table parts with
  plain props (columns and cells for S2's table, §1.9.8), and their tests and fixtures

Phase B:

- `web/src/pages/connected/LibraryIndex.tsx`
- `web/src/pages/connected/libraryRows/*`, `web/src/pages/connected/issuerEntry.ts`
- `react_frontend/library_cards.py` and its test `tests/test_react_library_cards.py` (additive
  reply fields)

## Must not touch

- In Phase A: `LibraryIndex.tsx`, `libraryRows/**`, `issuerEntry.ts`,
  `react_frontend/library_cards.py`.
- Always: `web/src/styles/theme.css`, `clean-sheet.css` (S1); the kit (S2);
  `web/src/pages/library/**` (the older static library; not in scope);
  `displayNumber`, `periodLabel`, `changeText`, `tone`, `basisTag`.
- Every file in the "must not touch until Wave 4 reports R16 done" list of `03-plan.md` §5
  (`Coverage.tsx`, `coverage/**`, `coverageData.ts`, `ConnectedApp.tsx`, `react_frontend/coverage*.py`,
  `react_frontend/market.py` and the rest). After L-R16 they are S6's and S4's, not yours.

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

These are the only 21st.dev assets you may use.

- Filter chips: `https://21st.dev/@andrewlu0/components/filters`
- Table with filters, for the layout of filters over a dense table:
  `https://21st.dev/@ruixen.ui/components/flexi-filter-table`
- Data table: `https://21st.dev/@wensity/components/data-table`

Look only (licence shown as "unknown"): flexi-filter-table. The filters page lists `motion` and
`lucide-react`, and the data-table page lists `framer-motion` and others; none is added.

The table shape (`https://21st.dev/@hero_ui/components/heroui-table`) and the select come from
S2's kit (§1.9.8); you do not adapt those pages again.

## Process

### Phase A → L-S5a

1. **T1 Table model.** `mx-feature`; `mx-precise` review. Pure functions with tests:
   - sort by any column, both directions; a missing figure sorts last in both;
   - filter by sector (L1, L2), pathway, rating and period, and search by words;
   - group by Sector L1 with a count per group; groups collapse; "Unclassified" is a group;
   - a row's runs, newest first, for the expanded row.
2. **T2 Row windowing.** `mx-feature`; `mx-precise` review. A hook that only windows rows
   inside a scroll box its caller owns: it passes the rows in view plus a buffer and keeps the
   space for the rest. It draws no sticky header of its own: the header is `DataTable`'s
   `stickyHeader` (§1.9.8). 36 px rows and keyboard reach to every row; the caller names the
   scroll box and makes it focusable (`check-render.cjs` fails otherwise). Group headers and
   expanded rows are rows of other heights; the hook handles them. Every loop is capped.
   Export it so S6 can use it; put its name in the report.
3. **T3 Table parts.** `mx-feature`. Columns from definitions and cells from plain props,
   shaped to the table contract frozen in §1.9.8, so that in Phase B the Library table composes
   S2's `application/table` through `DataTable` (T6). It is not a second table: no table shell
   of your own ships, and before L-S2a you copy nothing from that contract's component.
   It imports nothing from the kit yet; where a cell will hold a `DeltaBadge` or a chip it
   takes a render prop. It draws no stand-in badge of its own.
4. **T4 Fixture.** A deterministic 300-issuer fixture built in the test from a short
   hand-written rule (see the answer key), not copied from production code.

### Phase B → L-S5b

5. **T5 Reply.** `mx-feature`; `mx-precise` review. `library_cards.py` adds, per issuer: sector
   L1 and L2 (from S4's function, named in `reports/S4.md`), total, net and (if ruled) senior
   leverage and interest cover, each with its prior-period value and both periods, the rating,
   the next event. A figure the run does not hold is absent, never 0.
6. **T6 Page.** `mx-feature`; `mx-precise` review. `LibraryIndex.tsx` draws the table by
   composing S2's `application/table` through `DataTable` (§1.9.8): your model orders, filters
   and groups the rows; your windowing hook passes only the rows in view, inside the scroll
   box the page owns, and the header is the table's own (`stickyHeader`); group headers and
   open rows are full rows. If the contract cannot carry that, stop and
   report; do not build a second table. Columns
   Issuer, Sector L1, Sector L2, Report (pathway, period, state), Total lev, Net lev, Int cover
   (each with a `DeltaBadge` from `changeText` and `tone`), Rating, Next event, Open. No
   liquidity column, no issuer-count pill, no State filter. Filters and search above the
   table. A row expands to its runs with Changes and Deliverables links. Each row has "View in
   Coverage". A missing figure is `–`.
7. **T7 Remove what the table replaces.** `mx-scaffold`. Delete the row components and tests the
   table makes unused (Fallow fails on dead exports); change a test only where G-19 changed the
   rule, with G-19 named beside it.

Each code task: implementer, then `mx-precise` review. No `mx-adversary`.

GitNexus blast radius (pasted by the coordinator before the start, if the index exists):
`LibraryIndex`, `IssuerRow`, `libraryChoices`, `sectorSlots`, `figureChange`, `rowSnapshot`.

## Answer key (you write it into tests before dispatch; the implementer does not edit it)

**Model, on the 300-issuer fixture.** Issuers are numbered 1 to 300 and named "Issuer 001" to
"Issuer 300". Sector L1 by number: 1 to 120 Technology, 121 to 210 Health Care, 211 to 270
Industrials, 271 to 300 Unclassified. Net leverage is `(number mod 50) / 10 + 1.0` as decimal
text, except every tenth issuer (10, 20, …), which has none.

- Group counts: Technology 120, Health Care 90, Industrials 60, Unclassified 30.
- Issuers with no net leverage: 30. Sorted by Net lev ascending, the last 30 rows of the
  ungrouped list are the ones with `–`; sorted descending, the last 30 are the same ones.
- Ascending, the first row has net leverage `1.10x` (issuer 1, 51, 101, …; ties keep issuer
  order, so "Issuer 001" is first).
- Filter Sector L1 = Health Care: 90 rows. Search "300": 1 row, "Issuer 300". Search "zzz": no
  row, and the page-level empty state.
- Collapse Technology: 180 rows stay reachable; its header still reads "Technology (120)".

**Windowing, in a browser at 1440 × 900 on the 300-issuer fixture.** Fewer than 60 row elements
are in the DOM at any scroll position; "Issuer 300" is reachable by scroll and by keyboard; the
header stays in view (it is `DataTable`'s `stickyHeader`, not a header the hook draws); a row
is 36 px tall.

**Northbridge synthetic run** (issuer "Northbridge Synthetic Group", Full credit assessment, as
of 2025-03-31; one issuer in the Library; the RV book does not hold it).

| Column | Expected |
|---|---|
| Group header | "Unclassified (1)" |
| Issuer | Northbridge Synthetic Group |
| Sector L1 · L2 | Unclassified · `–` |
| Report | Full credit assessment · FY24, with its state |
| Total lev | `2.80x`, badge `–0.95x YoY`, down, green |
| Net lev | `2.25x`, badge `–0.75x YoY`, down, green |
| Int cover | `4.00x`, badge `+0.80x YoY`, up, green |
| Senior lev | no column (O-18) |
| Rating | `B+`, computed, from the Moody's B1 entered at run start |
| Open | opens the report |

- No text matching `/\d+ issuers? · \d+ published/`, no control named "State", no column named
  "Liquidity".
- Expanding the row shows one run with links "Changes" and "Deliverables".
- "View in Coverage" is a link to the Coverage page.
- After S4's acceptance step (the alias to "Kestrel Ridge Finco Inc" and the telecoms mapping),
  the group header reads "Communications (1)" and L2 reads "Telecommunications".
- "Next event": the date `2025-03-31`, drawn with its day, month and year, and the label
  "Synthetic note". Read from tracked files, not from the page: the event table of
  `proof/handoffs/CP-0.md` (and, word for word, of CP-1A, CP-1B, CP-2D, CP-2E, CP-3, CP-3C,
  CP-4, CP-6 and CP-DR) writes
  `| 2025-03-31 | day | 2024-11-07 | Synthetic note | Scheduled — matures | Filing p.1 | Wall |`;
  the run's as-of date is 2025-03-31 (`docs/design/preview/drive-synthetic-run.cjs`); and
  the ruled rule is the next dated item on or after the as-of date
  (`docs/rulings/2026-11-11-reader-and-issuer-report.md`, "Nearest dates"). No Scheduled or
  Scenario row in any tracked handoff is dated earlier.

## Acceptance (browser; Phase B)

On the Northbridge run and on a preview workspace seeded with the 300-issuer fixture, at 1440,
1280 and 1024 px, once for each of Light, Dark and Dim:

```bash
node docs/design/preview/check-render.cjs --out <dir> --widths 1440,1280,1024 --stress \
  --theme <theme> "/library"
```

Phase B starts after L-S1a, so `--theme` exists. The command exits 0 (no sideways page scroll;
the table's scroll box named and focusable); the key holds; you look at the PNGs in `<dir>` and
name them in the report. The Impeccable critique is required by `AGENTS.md`; if the skill is
absent, say so and the coordinator runs it.

## Gates

`03-plan.md` §7. Per task: the affected vitest files, `typecheck`, `lint`; for T5
`timeout 300 uv run pytest tests/test_react_library_cards.py` and
`uv run python tools/quality_gate.py --base origin/design/base`. Per landing:
`npm --prefix web run gates`; `npx --yes fallow@3.51.0 dead-code --root web`; the render check;
`gitleaks`. Property tests (`fast-check`, already pinned) for sort and filter. No new package
without a decision record.

## Review roles

Implementation `mx-scaffold` (T7) or `mx-feature`. Task review `mx-precise` (Opus). No
`mx-adversary`: a table, its layout and its tests are not sensitive code. Two Sonnet fix rounds
at most, then `mx-autonomous` and a fresh `mx-feature`; no fourth. The whole-branch review is
the coordinator's, once, on `design/base`.

## Outputs

- Commits on `design/s5-library`, pushed. Never rebase or force-push.
- `docs/superpowers/design-grill/reports/S5.md`, as its own commit at the branch tip, updated
  whenever your status changes: the windowing hook's file and export name; for L-S5a and L-S5b
  the commit range, gates with exit codes, reviews and verdicts, probe exit codes; the columns
  left out and why; the reply fields added; the line "merge conflicts: yes" or "no", with the
  files, at the Phase B merge;
  ledger lines, each on one line:
  `S5-T<n> agent=<name> fix-rounds=<n> gates-first-pass=<y|n|n/a> model=<requested>/<observed>
  effort=<requested>/<observed> wall=<minutes>m cost=<amount|subscription>` (observed is what
  the agent reported: write `unverified` where you cannot see it, never the requested value;
  cost is `subscription` on the unmetered route); what you are waiting for; and `Not verified:`.
- You cannot message the coordinator. The pushed report is how it learns your status.

## Standing rules

- No stub or fake value standing in for real behaviour. Missing is never zero. You do not fake
  S2's badge or S4's sector while you wait.
- No catch-all that hides a failure. A fail-open is allowed only where documented here, and it
  is logged.
- The answer key is yours as controller. The implementer does not edit it or weaken its
  comparison. If it looks wrong, stop and report.
- A code-defect fix starts with a test that fails for the reported cause.
- Per task, run only the affected tests. The full gates run once per landing.
- Touch only owned files; report any other need.
- No provider call, no paid run. No probe near an OS limit: the 300-issuer fixture is the
  largest; no test grows it past 1,000 rows.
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

Not verified: the Library reply's present shape and whether it already carries prior-period
figures; the address "View in Coverage" must use (R16 is not finished); the composite rating
for Northbridge (`B+` assumes the Coverage service's mapping of a lone B1); the 21st.dev
components' source and props (no fetched page shows them) and whether the cloud container can
reach 21st.dev; that `DataTable` as built carries windowed rows of differing heights (§1.9.8
says it does; it is not built yet); whether the owner keeps any R18 commit; for the Next
event key, that a Historical row dated on the as-of date (`proof/handoffs/CP-2H.md`: "Synthetic
affirmation", `Historical — affirmed`, 2025-03-31) is not the next event: no ruling line
says so, and the key's label rests on it (the date does not). If the build disagrees, stop
and report; do not change the key.
