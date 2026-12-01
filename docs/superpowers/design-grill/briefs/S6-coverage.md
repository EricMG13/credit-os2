Written by mx-architect (Fable 5.2, high), 2026-12-01.

# S6 Coverage — stage contract

Ruling: G-24. Coverage becomes a 12-column bento terminal. Your starting point is the Coverage
page as the Wave 4 coverage session finishes R16; the bento redesign changes it from there. You
are a session controller: you dispatch `mx-*` agents and write no code.

Branch `design/s6-coverage`. Report `docs/superpowers/design-grill/reports/S6.md` on that
branch. Base `design/base` (`cb32b513d` when written). R16 is not on `design/base` yet: the
Coverage files there are the old eleven-view page, which R16 retires. Do not design on them.

## First step

1. `git fetch origin`. Confirm you started from `design/base`:
   `git merge-base --is-ancestor origin/design/base HEAD` and
   `git diff --quiet origin/design/base HEAD` both exit 0. If you started from `main`, run
   `git switch -c design/s6-coverage origin/design/base` and say so in the report.
2. You are a cloud session: you load the repo's `CLAUDE.md`, `AGENTS.md` and `.claude/agents/`.
   If `gh`, a skill or a tool is missing, skip that step and name it on `Not verified:`.

## Inputs

| Layer | File | Section | Why |
|---|---|---|---|
| L0 | `CLAUDE.md`, `AGENTS.md` | all; the Coverage exception in the delivery bullet | session rules; what Coverage may compute |
| L3 | `docs/superpowers/design-grill/01-ruling-design-grill.md` | G-24, G-3, G-5, G-7, G-20; O-4, O-18, O-30 | the rules and the opens |
| L3 | `docs/superpowers/design-grill/02-spec-amendments.md` | §6.3; §1.9 (frozen); §6.2 | the page and the contracts you consume |
| L3 | `docs/superpowers/specs/2026-11-30-redo-redesign.md` | §6.4 to §6.7 | rules that stand: periods, computed figures, never-drawn words, screens, Signal |
| L3 | `docs/superpowers/design-grill/03-plan.md` | §4 to §8 | landings, the closed file list, gates |
| L3 | `tests/fixtures/market-data/schema.json` | `ratings_average_columns`, `ratings_average_buckets`, `index_columns` | the shape of the RV-book panels |
| L4 | `reports/S2.md`, `reports/S4.md`, `reports/S5.md` on their branches (Phase B) | export names; reply fields; the windowing hook | what landed |
| L4 | Wave 4's R16 report, as the coordinator relays it (Phase B) | the final layout and file list | your starting point |

## R16 findings you verify and do not fix (from the relay's addendum)

The Wave 4 coverage session owns these and closes them in R16. They are layout-independent, so
they must hold on R16 as it lands **and still hold after your redesign**. At the start of Phase
B, check each one on `design/base`. Use Wave 4's own test where R16 carries one; otherwise write
a small check of your own from the description. If one is open, record it in `reports/S6.md`,
stop the task it touches, and wait. Do not fix it.

| # | Finding | Closed means |
|---|---|---|
| 1 | The CI proof script still drives the retired Coverage views | `checkCoveragePage` in `web/scripts/connected-proof.mjs` drives the current page; `npm --prefix web run proof:connected` exits 0 |
| 2 | The Signal channel link stays on `/coverage` | "Open the Signal channel" goes to `/signal#/signal/main/issuer/<id>` |
| 3 | A false "closest net leverage" peer label | an issuer with no net leverage shows no peer tagged "closest net leverage" |
| 4 | The reply's `newsError` is never shown | a Signal store failure is drawn as an error, not as "not linked" |
| 5 | The Fallow CI guard names a deleted file | the guard in `.github/workflows/checks.yml` names a file that exists; `npx --yes fallow@3.51.0 dead-code --root web` exits 0 (no duplicate export) |
| 6 | The Issuer column is not sticky in a wide grid | the Issuer column stays in view when the grid scrolls sideways, at 1440, 1280 and 1024 px, by mouse and keyboard; a focused cell is never under it |
| 7 | The same arrow marks mean two things | position against the group median uses hollow marks (△ ▽ ○); an arrow means change only |
| 8 | A wrong missing-figure reason | one reason on grid and panel: "no figure in this period group" where the issuer states the field in another group; the typed-state words only where it states it in none |

The coordinator also runs Wave 4's saved probes at L-R16 and records their exit codes. R15's
Fallow failure (the duplicate `trend` export) is Wave 4's too.

## Dependencies and phases

**Phase A, starts at once.** New files only, in a folder of your own, importing nothing from
`coverage/**` or `coverageData.ts`. It lands as **L-S6a**.

**Phase B, starts when the coordinator tells you all of these are on `design/base`.** Merge
`origin/design/base` into your branch first.

| Waits for | Why |
|---|---|
| **L-R16** (owner confirms the branch or commit) | your starting layout; until then every Coverage file is Wave 4's |
| **L-S1a** and **L-S2a** (tokens and kit) | `Bento`, `BentoCard`, `DeltaBadge`, `ToggleChips`, `StatusChip`, `TraceButton`, the table shape |
| **L-S4b** (S4 wired) | the RV-book reply fields: sector L1 and L2, market fields, sector averages, index statistics, read time |
| **L-S5a** (S5 windowing), only if the grid needs row windowing | you do not write a second windowing hook |

Phase B lands as **L-S6b**, the last landing of the plan.

Owner rulings and their defaults until ruled:

| Open | Default you build |
|---|---|
| O-30 "Δ DM 1M" | the RV book's Δ 1M as written, under the book's own header; not called a DM change |
| O-18 "Senior lev" | the column is not offered; your report says so |
| O-4 R16's own open items (period-group labels, trend across period kinds, two negative notations, peers for an issuer with no net leverage) | unchanged from R16; listed in your report |

## Owned files

Phase A:

- a new folder `web/src/pages/connected/coverageBento/` (name proposed): the layout model, the
  RV-book panels, the parallel-coordinates figure, the column-chooser model, their tests and
  fixtures

Phase B (after L-R16; the exact list is R16's final file list, which the coordinator sends):

- `web/src/pages/connected/Coverage.tsx`, `web/src/pages/connected/coverage/**`,
  `web/src/pages/connected/coverageData.ts`
- `web/src/styles/clean-sheet-coverage.css` (classes only; no token, no colour literal)
- the Coverage check in `web/scripts/connected-proof.mjs` and the Fallow guard lines in
  `.github/workflows/checks.yml`, only where your layout change requires it

## Must not touch

- **Until Wave 4 reports R16 done:** every file in the "must not touch" list of `03-plan.md` §5.
  For you: `Coverage.tsx`, `coverage/**`, `coverageData.ts`, `clean-sheet-coverage.css`,
  `ConnectedApp.tsx`, `clean-sheet/NotificationsDrawer.tsx`, `screenNotifications.ts`,
  `pages/signal/**`, `web/scripts/connected-proof.mjs`, the Fallow guard in `checks.yml`,
  `react_frontend/coverage*.py`, `screens.py`, `market.py`, `tests/fixtures/coverage/`.
- Always: the Python service (`react_frontend/**`; S4 and Wave 4), saved screens and
  notifications (R17), `pages/signal/**`, tokens (S1), the kit (S2), `LibraryIndex.tsx` and
  `libraryTable/` (S5), `displayNumber`, `periodLabel`, `changeText`, `tone`, `basisTag`.
- Coverage's ruled arithmetic (spec §6.5) is not extended. A new computation is reported to the
  owner, not built.

## 21st.dev components

Read the live page and check the licence before use. Re-style to the tokens. No new package
without a decision record: TanStack charts and d3 are not dependencies, so adapt the look onto
Recharts or plain SVG, or stop and ask for a decision record. If a page cannot be reached, do
not build from memory: report it.

- Filter chips: `https://21st.dev/@andrewlu0/components/filters`
- Pinned tooltip: `https://21st.dev/@paceui/components/tanstack-charts-pinned-nested-chart-tooltip`
- Parallel coordinates: `https://21st.dev/@paceui/components/tanstack-charts-parallel-coordinates`
- Dense grid, for reference: `https://21st.dev/@ruixen.ui/components/flexi-filter-table`,
  `https://21st.dev/@wensity/components/data-table`
- Later, not built now (G-24): `https://21st.dev/@paceui/components/tanstack-charts-force-directed-network`,
  `https://21st.dev/@amankaushik481/components/treemap-chart`

## Process

### Phase A → L-S6a

1. **T1 Layout model.** `mx-feature`; `mx-precise` review. Pure state with tests: the top strip;
   the main area at 8 of 12 columns; the side stack at 4; any panel expanded to 12 (one at a
   time; the grid keeps its place beneath); the depth toggle, compact or detailed, per panel;
   nothing persisted except through saved screens, which you do not change.
2. **T2 RV-book panels.** `mx-feature`. Two components with plain props: sector averages (the
   columns and the nine rating buckets of `schema.json`) and index statistics (four rows, the
   `index_columns`). A value that is "not supplied" is `–`. They import no Coverage file.
3. **T3 Parallel coordinates.** `mx-feature`. One figure, plain props, a table view, a text
   alternative; fewer than three issuers draws the table, not the figure (`DESIGN.md`).
4. **T4 Column chooser model.** `mx-feature`. The default columns of G-24 and a chooser over
   the rest, as data.

### Phase B → L-S6b

5. **T5 Verify the eight findings** (table above) on `design/base`. No code. Record each result.
6. **T6 Bento layout.** `mx-feature`; `mx-precise` review. `Coverage.tsx` in S2's
   `Bento density="terminal"`, with `BentoCard span` 8, 4 and 12:
   - top strip: saved screens; "RV book · read hh:mm" with the stale mark; the period group;
     search; filter chips in place of R16's filter rail;
   - main, 8 columns: the issuer grid. Default columns Issuer, L1/L2, Rating, 3Y DM, Δ 1M
     (O-30), YTM, Net lev, Total lev (each leverage with a `DeltaBadge`), Cover, News; sort,
     column chooser, pinned header, 32 px rows; the Issuer column pinned;
   - side, 4 columns, stacked: scatter against DM; sector averages; index statistics; the
     selected issuer's quartiles and peers; Trend as a panel. Each expands to 12 columns and has
     the depth toggle;
   - the legend moves into header tooltips; no legend paragraph and no key strip. A tooltip
     still says what a colour or mark means;
   - credit temperature is the dot with its band tooltip (G-3); the words "warm" and "hot" are
     not drawn on the page at rest.
7. **T7 Keep what R16 settled.** R16's tests stay green. A test changes only where G-24 changed
   the layout, with G-24 named beside it. The eight findings are re-checked on your final
   build.

Each code task: implementer, then `mx-precise` review. No `mx-adversary`.

GitNexus blast radius: not available until R16 is on `design/base`; the coordinator pastes it
with the L-R16 message if the index exists.

## Answer key (you write it into tests before dispatch; the implementer does not edit it)

**Layout model (Phase A).** Initial state: grid span 8; side stack span 4; no panel expanded;
every panel compact. Expand "Sector averages": that panel spans 12, the others keep 4, the grid
keeps 8. Expand "Index statistics" next: it spans 12 and "Sector averages" returns to 4.
Collapse: back to the initial state. Depth toggle on one panel changes that panel only.

**RV-book panels (Phase A), from `schema.json`.** Index statistics: four rows whose names end
"Ba", "Ba/B", "B", "Caa"; columns Market Value ($Bn), Avg Price, Δ 1D to Δ YTD, YTM, 3Y DM.
Sector averages: rows Ba2, Ba3, B1, B2, B3, Caa1, Caa2, Caa3, WR; columns # Issuers, Size ($Mn),
Margin, Maturity, Bid, Ask, Δ 1D to Δ YTD, Mid YTM, Mid 3Y DM. A cell given as `#N/A N/A` shows
`–`, never 0.

**Northbridge synthetic run, with S4's test workbook set as the RV book** (one issuer in
Coverage; the RV book does not hold it).

| Where | Expected |
|---|---|
| Top strip | "RV book · read " followed by a time; a period group control; search; filter chips; no left filter rail |
| Grid, row 1 | Issuer "Northbridge Synthetic Group"; L1 "Unclassified"; Rating `B+` with "computed"; 3Y DM `–`; Δ 1M `–`; YTM `–`; Net lev `2.25x` with badge `–0.75x YoY` (down, green); Total lev `2.80x` with badge `–0.95x YoY` (down, green); Cover `4.00x` with badge `+0.80x YoY` (up, green); News `–` |
| Side: quartiles | "fewer than three" issuers in the group, said in words; no quartile marks |
| Side: index statistics | four rows: Ba, Ba/B, B, Caa |
| Side: sector averages | the nine buckets for the chosen sector |
| Widths | at 1440, 1280 and 1024 px the grid card is 8 of 12 columns and the side stack 4; the page does not scroll sideways |
| Expand | pressing "Expand Index statistics" makes it 12 columns; a reload returns it to 4 |
| Words never drawn | score, weight, cheap, rich, attractive, improving, deteriorating, recommendation; and no "Warm" or "Hot" at rest |

After S4's acceptance step (the alias to "Kestrel Ridge Finco Inc" and the telecoms mapping):
L1/L2 reads "Communications · Telecommunications"; 3Y DM and YTM show the matched telecoms
instrument's values as the RV book gives them (you write the two figures from the Kestrel Ridge
rows of `tests/fixtures/market-data/telecoms.csv` and R16's "3Y DM" rule before dispatch).

**R16's own keys stay**, on R16's fixture: composite `Ba2 / BB- / BB` shows `BB` with
"computed"; the fitted line for (1, 100), (2, 300), (3, 200), (4, 400), (5, 500) shows R² 0.81
and count 5; the period group label reads `LTM · Q3-24 (7 issuers)`.

**The eight findings** hold on your final build (table above).

## Acceptance (browser; Phase B)

At 1440, 1280 and 1024 px, in Light, Dark and Dim:
`node docs/design/preview/check-render.cjs --widths 1440,1280,1024 --stress --theme <theme>
"/coverage"` exits 0, on the Northbridge run and with a fixture for the many-issuer case; the
key holds; `npm --prefix web run proof:connected` exits 0; you look at the PNGs and name them
in the report. The Impeccable critique is required by `AGENTS.md`; if the skill is absent, say
so and the coordinator runs it.

## Gates

`03-plan.md` §7. Per task: the affected vitest files, `typecheck`, `lint`. Per landing:
`npm --prefix web run gates`; `npx --yes fallow@3.51.0 dead-code --root web`; the render check;
`npm --prefix web run proof:connected` (Phase B); `gitleaks`. No new package without a decision
record.

## Review roles

Implementation `mx-feature` (Sonnet). Task review `mx-precise` (Opus). No `mx-adversary`: the
page, its layout and its tests are not sensitive code, and you change no service code. Two
Sonnet fix rounds at most, then `mx-autonomous` and a fresh `mx-feature`; no fourth. The
whole-branch review is the coordinator's, once, on `design/base`.

## Outputs

- Commits on `design/s6-coverage`, pushed. Never rebase or force-push.
- `docs/superpowers/design-grill/reports/S6.md`, as its own commit at the branch tip, updated
  whenever your status changes: for L-S6a and L-S6b the commit range, gates with exit codes,
  reviews and verdicts, probe exit codes; the eight findings, each "closed" or "open" with how
  you checked, at the start of Phase B and again on your final build; R16 tests you changed,
  each with G-24 named; columns left out and why; ledger lines `S6-T<n> agent=<name>
  fix-rounds=<n> gates-first-pass=<y|n|n/a>`; what you are waiting for; and `Not verified:`.
- You cannot message the coordinator. The pushed report is how it learns your status.

## Standing rules

- No stub or fake value standing in for real behaviour. Missing is never zero. You do not fake
  R16's page, S4's reply or S2's kit while you wait.
- No catch-all that hides a failure. A fail-open is allowed only where documented here, and it
  is logged.
- The answer key is yours as controller. The implementer does not edit it or weaken its
  comparison. If it looks wrong, stop and report.
- A code-defect fix starts with a test that fails for the reported cause. A defect in R16 itself
  is reported, not fixed here.
- Per task, run only the affected tests. The full gates run once per landing.
- Touch only owned files; report any other need.
- No provider call, no paid run. No probe near an OS limit (loops ≤ 1,000).
- Every task report and the session report end with a `Not verified:` line.

Not verified: R16's final layout, file list and reply shape (not finished when this was
written); the composite rating for Northbridge (`B+` assumes the service's mapping of a lone
B1); which RV-book row R16's "3Y DM" rule picks for Kestrel Ridge; whether Fallow's default
ignore of coverage output also hides a folder named `coverageBento`; the 21st.dev pages and
licences.
