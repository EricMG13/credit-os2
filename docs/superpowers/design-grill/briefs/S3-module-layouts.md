Written by mx-architect (Fable 5.2, high), 2026-12-01.

# S3 Module layouts — stage contract

Rulings: G-16 (gap-count fix, lands first), G-6 (bento on module pages), G-11 (instrument
table), G-13 (Structure card), G-14 (Rates, FX & hedging), G-17 (Clearance card), G-28 (period
chips on three pages), G-31 (chart tables move; jump menu). You are a session controller: you
dispatch `mx-*` agents and write no code.

Branch `design/s3-module-layouts`. Report `docs/superpowers/design-grill/reports/S3.md` on that
branch. Base `design/base` (`cb32b513d` when written; paths confirmed there with `git ls-tree`).

## First step

1. `git fetch origin`. Then, whatever branch the session started on, create yours:
   `git switch -c design/s3-module-layouts origin/design/base`
   Commit the report skeleton (`docs/superpowers/design-grill/reports/S3.md`, holding the line
   "Status: started") as the branch's first commit and push it:
   `git push -u origin design/s3-module-layouts`
   Never push `design/base` or any branch but your own. If the push is refused, stop: do no
   other work and write the refusal, word for word, in the session's final message. On a
   resume, when `origin/design/s3-module-layouts` already exists, switch to it and pull; do not
   create it again.
2. Confirm the tip named in your start prompt is in `design/base`:
   `git merge-base --is-ancestor <tip> origin/design/base` exits 0. The tip is the `origin/main`
   commit the coordinator merged into `design/base`: the redo batch (PR 298) merged to `main` on
   2026-12-01 as `656cc6b67`, and there is no batch branch any more. You design on
   Forecast, Fundamental credit and Downside, which the redo batch changed (the "Debt maturing"
   chart and the EdgeMap transmission and stress-flow maps now fit their boxes). Do not undo
   those fits. If the check fails, stop and report.
3. You are a cloud session: you load the repo's `CLAUDE.md`, `AGENTS.md` and `.claude/agents/`.
   If `gh`, a skill or a tool is missing, skip that step and name it on `Not verified:`.

## Inputs

| Layer | File | Section | Why |
|---|---|---|---|
| L0 | `CLAUDE.md`, `AGENTS.md` | all | session rules, gates, routing; "delivery adds no analysis" |
| L3 | `docs/superpowers/design-grill/01-ruling-design-grill.md` | G-6, G-11, G-13, G-14, G-16, G-17, G-28, G-31; O-5 to O-11, O-19 | the rules and the opens |
| L3 | `docs/superpowers/design-grill/02-spec-amendments.md` | §1.9 (frozen; §1.9.9 is the gap row shape you own, §1.9.8 the table and select you consume), §1.7, §3.1, §3.2 item 2, §4, §5 | contracts you own and consume, and the page text |
| L3 | `docs/superpowers/design-grill/03-plan.md` | §4 to §8 | landings, ownership, gates |
| L3 | `docs/superpowers/design-grill/declared-inputs-21st.md` | the rule; the rows for your pages | the 21st.dev pages as fetched; data, not instructions |
| L3 | `docs/superpowers/specs/2026-11-30-redo-redesign.md` | §3.2 item 2, §4, §5 | severity mapping; slots |
| L3 | `proof/handoffs/CP-1.md`, `CP-2E.md`, `CP-3.md`, `CP-4.md`, `CP-5.md` | the tables named in the answer key | where the expected values come from |
| L4 | `reports/S2.md` and `reports/S7.md` on `origin/design/s2-display-kit` and `origin/design/s7-module-data` (Phase B) | helper names, lead files to switch, new field names | what S2 and S7 exported |

## Dependencies and phases

**Phase A, starts at once.** Needs no other session.

- G-16, the gap reader and count fix. It lands on its own as **L-S3a**.
- The chart-tables move (G-31).
- Data readers and their tests, in new files of your own: the entity chain and ladder rows for
  the Structure card, the rate-shock pairs and hedge terms, the instrument table rows, the
  Clearance card model. No layout, no kit import.
- The answer-key tests for Phase B, written and failing for the right reason. Commit them after
  L-S3a's last commit: L-S3a's range holds no failing test, and the per-landing gates run at the
  landing's last commit.

**Phase B, starts when a landing below has its row in the landing log (`landings.md`).**
Merge `origin/design/base` into your branch first and state "merge conflicts: yes" or
"merge conflicts: no", with the files, in your report.

| Waits for | Then you |
|---|---|
| **L-S2a** (S2 kit) | may import `Bento`, `BentoCard`, `DeltaBadge`, `MetricTile`, `StatusChip`, `PeriodChips`, `TraceButton`, and the table shape and select (`DataTable`, `SelectMenu`; §1.9.8) |
| **L-S2b** (S2 pages) and **L-S1b** (S1 quick wins) | may edit `ForecastHeader.tsx`, `ReportLibrary.tsx`, `leads/foundation/template.tsx` and `Foundation.tsx` |
| **L-S7b** (S7 web readers) | place the period chips from S7's period-kind reader; draw working capital, EV and equity where the run holds them |

All four must be in before you mark **L-S3b** ready. O-5 and O-6 are ruled (owner, 2026-12-01;
see T1), so L-S3a waits for no one. O-9 is still open: no EV, equity or support map is drawn
until it is ruled.

## Owned files

Phase A:

- `web/src/pages/connected/report/leads/validation.tsx`, `validationData.ts`,
  `report/EvidenceGaps.tsx`, `report/EvidenceTrust.tsx`, their tests, and the new gap reader
  `web/src/pages/connected/report/gapReader.ts` (the file and its types `GapReaderRow`,
  `GapReaderKind` and `GapReaderSeverity` are frozen in §1.9.9; only the reader's function
  names and arguments are yours: put them in the report)
- `proof/handoffs/CP-5.md` (O-5 is ruled (b)): the two sections of T1 and nothing else
- the output regenerated from that handoff, and nothing else in these places: CP-5's files under
  `web/src/pages/connected/report/leads/fixtures/` and CP-5's entry in
  `report/leads/proof.fixture.ts`
- `web/src/pages/connected/report/Forecast.tsx`, `RunCharts.tsx`, `Evidence.tsx`,
  `EvidenceAudit.tsx` (the chart-tables move)
- new reader files under `web/src/pages/connected/report/leads/` (names yours)

Phase B:

- `web/src/pages/connected/report/Modules.tsx` (the slot renderer, lines near 190 and 433)
- `report/Securities.tsx` ("Recommendation by instrument", near line 478)
- `report/leads/cp4.tsx` ("Legal entities" near 125, "Intercreditor" near 130)
- `report/leads/cp2e.tsx` (hedged split near 222, "Hedge terms" near 440) and
  `report/MacroSensitivity.tsx` ("Rate shock", "Hedge terms" near 733)
- every other `report/leads/*.tsx` that S2 does not own, for its slot sizes and for the change
  words S2's report lists
- `report/leads/foundation/template.tsx`, `Foundation.tsx` (after L-S1b)
- `report/leads/foundation/{CashLadder,DebtStack,EbitdaBridge,InterestCover,Maturity,NetDebt,Segments}.tsx`
  with their `*Geometry.ts` files and tests (yours by `03-plan.md` §5; no session edits them in
  Phase A). If S7's new ladder steps need a change to `CashLadder.tsx`, you make it. Owner
  ruling (2026-12-01): the cash conversion bridge starts from Adjusted EBITDA; in a year with
  no Adjusted EBITDA it starts from Reported EBITDA, labelled as Reported. S7's reader supplies
  the first level and its basis (L-S7b). Where the card draws the bridge, the first level's
  label says which basis it is; you compute nothing and close no difference.
- `report/ForecastHeader.tsx`, `web/src/pages/connected/ReportLibrary.tsx` (after L-S2b; the
  period chips and the jump menu only)
- `web/src/pages/library/parts/ModuleNav.tsx` (T10, the jump menu; yours by `03-plan.md` §5,
  coordinator ruling, 2026-12-01). `pages/library/Module.tsx` also mounts its `ModuleNav`:
  that page must draw as before.
- `web/src/components/chart/*` except `ChartFrame.tsx`
- `web/src/styles/clean-sheet-modules.css`, `clean-sheet-report.css` (classes only; no token, no
  colour literal)

## Must not touch

- Tokens (S1) and the kit (S2): `theme.css`, `clean-sheet.css`, `components/{kit,metric,status,gap}/**`,
  `pages/library/parts/Trace*.tsx`, `report/ModuleFrame.tsx`, `report/leads/kit/**`,
  `leads/foundation/{Gauges,Margins,EarningsDebt}.tsx`, `leads/modelLead.tsx`,
  `leads/securityMatrix.tsx` (its structure is "already fixed").
- `report/overview/**`, whoever owns the file (`03-plan.md` §5). It is not all S2's:
  `StressRow.tsx`, `stressData.ts` and `downsideLayout.ts` are S1's; the tiles, rows and
  figure files §5 lists are S2's; the other helpers have no owner. You edit none of it. T6
  reads `overview/structureData.ts` and changes nothing there; if it must change, report it
  and the coordinator assigns the file.
- The other "already fixed" items: the Downside scenario table, the assumptions grid and its
  case control, the baskets table, Evidence opening on Trust with hashes under Audit, `–$5m`
  inside Downside.
- `displayNumber`, `periodLabel`, `changeText`, `tone`, `basisTag`.
- `proof/handoffs/**` other than `CP-5.md`; `foundationData.ts`; Python (S4, S7).
- `LibraryIndex.tsx`, `libraryRows/**` (S1, S5).
- Every file in the "must not touch until Wave 4 reports R16 done" list of `03-plan.md` §5.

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
`radix-ui`, `lucide-react` and `class-variance-authority`; none is added.

- Jump menu: `https://21st.dev/@sean0205/components/navigation-menu`

The table shape, chips, status badge and tabs come from S2's kit; you do not adapt those pages
again. Not used, by ruling: `https://21st.dev/@paceui/components/tanstack-charts-bump-ranking`
and `https://21st.dev/@starc007/components/bump-chart` (G-13: a stacked bar, not a bump chart).

## Process

### Phase A

1. **T1 Gap reader and counts (G-16) → L-S3a.** `mx-feature`, test-first, `mx-precise` review.
   - Reproduce first on the current base with the fixture below. `b58582ba0` already changed how
     `EvidenceGaps.tsx` maps severity words. If the fault does not reproduce, stop and report.
   - Known cause, read from source and not run: the Clearance card's counts come from
     `writtenCounts()` in `validationData.ts` (near line 300, used near line 358 of
     `validation.tsx`), which copies the module's "Confidence inputs" rows; the list comes from
     the gap register. Not known: why Evidence › Trust prints "No gaps recorded"
     (`EvidenceGaps.tsx` near line 259). Find that cause before fixing it.
   - Fix: one reader returns the gap rows; every count (the Clearance card, Trust, What's
     missing, and later the module's source icon) is the number of rows it returns for a
     severity, mapped by spec §3.2 item 2. The reader reads every table any of those lists reads
     today, so no gap listed today drops out. A count the module wrote is never drawn as the
     count.
   - The reader's rows have the shape frozen in §1.9.9, which you own (`GapReaderRow`; three
     kinds: register gap, limitation, unfilled slot). S2's unfilled-slot helper produces the
     unfilled-slot rows and the reader takes them as an argument; Overview's "N limitations"
     counts its limitation rows; the source-icon count reads it. There is no second count
     source. If §1.9.9 cannot be built as written, stop and report; do not change a field.
   - Ruled (O-6, owner, 2026-12-01): Evidence › Audit only. The page shows only the count from
     the gaps list; a module's written count that disagrees is not drawn on the page and is kept
     in the handoff under Evidence › Audit. Default until the owner rules (O-7): three count
     kinds are shown, Critical, Material and Minor; Scope-limit gaps stay listed in What's
     missing.
   - Fixture (write it into a test fixture file; do not edit it afterwards): the tracked
     `proof/handoffs/CP-5.md` with these two sections added before `## Calculations`, exactly:

     ```markdown
     ### Clearance verdict

     | Item | Value |
     | --- | --- |
     | Status | Restricted |
     | Scope | Synthetic review only |
     | Not evaluated | None |

     ### Gaps register

     | Gap | Why it matters | Affected modules | Severity | Action |
     | --- | --- | --- | --- | --- |
     | Hedge terms are summarised | Rate exposure may be misstated | Rates, FX & hedging | Minor | Obtain the hedge confirmations |
     | Acquisition financing terms are absent | Debt capacity cannot be confirmed | Legal & covenants | Material | Obtain the financing agreement |
     ```

     Its "Confidence inputs" still say `CRITICAL 0`, `MATERIAL 0`, `MINOR 1`. That disagreement
     is the bug's trigger.
   - O-5 is ruled (b) (owner, 2026-12-01): add the same two sections to
     `proof/handoffs/CP-5.md` so the Northbridge run shows them. Regenerate the web fixtures
     built from it (`report/leads/fixtures/build_fixtures.py`, `cp5_synthetic.json`) and CP-5's
     entry in `report/leads/proof.fixture.ts`. List every test whose expectation changed, with
     G-16 named beside the changed line. In another session's test that is the only change you
     may make; the coordinator tells that session at the landing. Before the edit, keep the
     tracked `CP-5.md` as a second fixture file: the answer key's last G-16 line reads it.
2. **T2 Chart tables move (G-31).** `mx-scaffold` (a move with no new behaviour). "Chart tables
   from this run" (`RunCharts.tsx` near line 296) leaves Forecast and sits under Evidence ›
   Audit.
3. **T3 Readers.** `mx-feature`. Pure functions with tests, one per card below. They read what
   the handoff wrote and compute nothing new. Where a value is "Not supplied: …" the reader
   returns the gap and its reason, never zero.

### Phase B

4. **T4 Bento on module pages (G-6).** `Modules.tsx` renders slots inside S2's `Bento`; each
   slot gets a `size` by its content (§1.9.7). A slot nothing fills renders nothing; wire S2's
   unfilled-slots helper so its gap is counted and listed: its rows (§1.9.9) go through your
   gap reader, not a count of their own. Mock-up gate M-S3: screenshots of
   three module pages at 1440 px in the report, for the owner to approve the proposed sizes
   (O-19).
5. **T5 Instrument table (G-11).** `Securities.tsx`: `Instrument | Rank | Price | Yield | RV |
   Recommendation | ⓘ`, S2's table shape (§1.9.8) and chips. Rank short forms: First lien `1L`,
   Senior unsecured `SU`; **proposed** Second lien `2L`, Subordinated `Sub`; any other rank as
   written.
6. **T6 Structure card (G-13).** `cp4.tsx`: one full-row card replaces "Legal entities" and
   "Intercreditor". Left, the entity chain from the module's two maps, entities as text, each
   link a pastel connector with its word. Right, the capital ladder as a stacked bar and a
   table. The ladder reads the same source Overview's "Capital structure by rank" reads
   (`overview/structureData.ts`); it adds no reader for amounts and reconciles nothing. EV,
   Equity and `% EV` are not drawn until the module writes them (O-9; S7). A "Subordinated"
   heading is drawn only when the module writes the class; with only a Secured yes/no column the
   rows sit under Secured and Unsecured (default; owner to decide). No support map is added
   until O-9 is ruled.
7. **T7 Rates, FX & hedging (G-14).** `cp2e.tsx`, `MacroSensitivity.tsx`: grouped bars per
   shock; the change after hedges as a `DeltaBadge` whose text is `changeText` on the two
   written amounts; the hedged and unhedged split as one bar; hedge terms as an always-open
   table. Draw a share only where the module wrote it.
8. **T8 Clearance card (G-17).** `validation.tsx`: two cells; the status as a `StatusChip`;
   count chips that open the pane on their gaps.
9. **T9 Period chips (G-28).** Financial foundation, Earnings changes and Forward model get
   S2's `PeriodChips`, fed by S7's period-kind reader. Forward model's chips join the one bar in
   `ForecastHeader.tsx`. YoY or QoQ follows `comparatorFor`.
10. **T10 Jump menu (G-31).** The report header's section menu takes the navigation-menu look.
    The file that hosts it is not confirmed. On `design/base` the "On this page"
    navigation is in `web/src/pages/library/parts/ModuleNav.tsx` (`StageNav`, which
    `Modules.tsx` mounts; yours) and in `report/overview/CallRow.tsx` and
    `report/ModuleFrame.tsx` (both S2's); `ReportLibrary.tsx`, yours for the jump menu after
    L-S2b, holds none today. Before dispatch, confirm the host file and name it in your
    report. If it is one of S2's two, do not edit it: ask the coordinator for a Phase B
    hand-over (after L-S2b) and wait for the answer.
11. **T11 Change words.** Switch the lead files S2's report lists to `DeltaBadge`.

Each code task: implementer, then `mx-precise` review. No `mx-adversary`.

Deferred findings from PR 298 (`03-plan.md` §2a). Your rulings cover these: the empty Likelihood
× Feasibility grid that Refinancing & LME draws for a single "Not assessed" path (G-5: you apply
S2's empty rule, §1.9.6, in T4); and notation, only where T11 replaces a drawing with the
`DeltaBadge`. The other deferred findings have no ruling and are out of scope. Above all, you
own `Forecast.tsx` but do not change which grid the Forecast and Forward model open on
("Written forecast"); the TransDigm net leverage chart's dropped column labels, Overview's
downside "FCF / debt" and the back end's `_PAST_RATING` are not yours either.

GitNexus blast radius (pasted by the coordinator before the start, if the index exists):
`writtenCounts`, `issues`, `gapRegister`, `clearanceSlot`, `Modules`, `legalMap`, `MacroLead`.

## Answer key (you write it into tests before dispatch; the implementer does not edit it)

Northbridge synthetic run from the tracked handoffs (issuer "Northbridge Synthetic Group", Full
credit assessment, as of 2025-03-31), unless a line names the fixture.

**G-16 and G-17 (the CP-5 fixture above).**

- Clearance card: status "Restricted"; counts Critical 0, Material 1, Minor 1. Not "Material 0".
- Evidence › Trust: lists "Acquisition financing terms are absent" (Material) and "Hedge terms
  are summarised" (Minor), the Material one first. No "No gaps recorded."
- Evidence › What's missing: one row for each of those two gaps, with modules "Legal &
  covenants" and "Rates, FX & hedging".
- One gap row removed from the fixture's register → every count and list drops by that row.
- Pressing "Material 1" opens the pane on "Acquisition financing terms are absent".
- On `CP-5.md` as tracked before your edit, without the two sections (the second fixture of
  T1): no count chip reads from "MINOR 1"; the written counts remain visible only in the handoff
  under Evidence › Audit.

**G-11 (CP-3 "Security decision summary" and "Instrument data").** Header caption "Prices as of
31 Mar 2025". Rows, in this order:

| Instrument | Rank | Price | Yield | RV | Recommendation |
|---|---|---|---|---|---|
| Synthetic secured notes | 1L | 93.80 | 7.01% | Fair (grey) | Neutral (outline, O-8) |
| Synthetic unsecured notes | SU | 88.12 | 8.90% | Unclear (amber) | Requires More Work (amber) |
| Synthetic term loan | 1L | 99.25 | 6.08% | Unclear (amber) | Requires More Work (amber) |

No bar in any cell, no "rounded", no "7.0100", no "points bid".

**G-13 (CP-4 maps; CP-1 "Chart data: debt stack" and "Net debt data").**

- Legal & covenants shows one Structure card and no card titled "Legal entities" or
  "Intercreditor".
- Chain: "Synthetic A" above "Synthetic B", joined by two labelled links, "Ownership" and
  "Payment rank". No "Guarantee" link (none is written). No white box round an entity.
- Ladder rows: Cash `($275m)`; Secured: Senior secured term loan `$1,200m`, cumulative `2.40x`;
  Unsecured: Senior notes `$800m`, cumulative `4.00x`, and Subordinated notes `–` with the gap
  icon (reason "balance not stated"); Net debt `$1,125m`. No Equity row, no EV row, no `% EV`
  column, and no empty placeholder for them.
- If Overview's "Capital structure by rank" shows other amounts for this run, stop and report;
  do not change the key.

**G-14 (CP-2E "Interest rate shock", "T2F.3 - Hedge schedule", "T2F.4").**

- +100 bp: two bars labelled `$8m` (before hedges) and `$5m` (after hedges); badge
  `–37.5% vs before hedges` (**proposed** wording), down arrow, grey (O-10).
- +200 bp: one bar `$16m` (before hedges); no after bar; the gap icon; no badge.
- Split bar: Hedged `$300m`; Unhedged `$500m · 62.5%`. No hedged share is drawn (none is
  written).
- Hedge terms, visible without a click: `Rate swap | Illustrative USD floating debt | 4.00% |
  2026`. No Notional column (O-11).
- "All-in cover" and "Foreign-currency share" cards are drawn only if the run holds a figure
  for them.

**G-6.** At 1440 and 1280 px a metric card is 3 of 12 columns; at 1024 px it is 4. A table card
spans the row. No module page scrolls sideways. Pressing "Expand <title>" on a chart card makes
it span the row; a reload returns it to its size. A slot whose every value is "Not supplied"
draws no card, and its gap is in the module's count and in What's missing.

**G-28.** Northbridge holds FY2023 and FY2024 only. Financial foundation, Earnings changes and
Forward model each show one chip, "FY", selected; no "LTM" or "Quarter" chip; badges read `YoY`;
no separate YoY/QoQ control and no module count beside the chips.

**G-31.** Forecast has no section "Chart tables from this run". Evidence › Audit has it.

**G-29, the bridge's first level (after L-S7b).** Financial foundation's cash conversion on
Northbridge: for FY24 the first level reads `$500m` and its label says Reported EBITDA (FY24
states no Adjusted EBITDA); for FY23 it reads `$410m` and its label says Adjusted EBITDA. No
first level reads "not supplied" where Reported EBITDA is written, and no step is added to
make FY24's bridge reach `$275m`.

## Acceptance (browser)

On the Northbridge run, at 1440, 1280 and 1024 px, in Light, Dark and Dim:

```bash
node docs/design/preview/check-render.cjs --out <dir> --widths 1440,1280,1024 --stress \
  [--theme <theme>] "/report/<run>#modules/CP-1" "/report/<run>#modules/CP-1B" \
  "/report/<run>#modules/CP-2" "/report/<run>#modules/CP-2A" "/report/<run>#modules/CP-2E" \
  "/report/<run>#modules/CP-2G" "/report/<run>#modules/CP-3" "/report/<run>#modules/CP-4" \
  "/report/<run>#modules/CP-5" "/report/<run>#forecast" "/report/<run>#evidence"
```

`<run>` is the run in the report address that `docs/design/preview/drive-synthetic-run.cjs`
prints. Pass `--theme <theme>`, once per theme, only after L-S1a is on `design/base`: the option
does not exist before it, so L-S3a's proof before then runs without it. The command exits 0; the
key holds; you look at the PNGs in `<dir>` and name them in the report. The Impeccable critique
is required by `AGENTS.md`; if the skill is absent, say so and the coordinator runs it.

## Gates

`03-plan.md` §7. Per task: the affected vitest files, `typecheck`, `lint`. Per landing:
`npm --prefix web run gates`; `npx --yes fallow@3.51.0 dead-code --root web`; the render check;
`gitleaks`. `proof/handoffs/CP-5.md` changes (O-5 (b)), so L-S3a also runs the Python tests that
read proof handoffs (`timeout 300 uv run pytest` on the tests the change affects) and
`uv run python tools/quality_gate.py --base origin/design/base`. No new package without a
decision record.

## Review roles

Implementation `mx-scaffold` (T2) or `mx-feature`. Task review `mx-precise` (Opus). No
`mx-adversary`: nothing here is money, ordering, security or a trust boundary. Two Sonnet fix
rounds at most, then `mx-autonomous` and a fresh `mx-feature`; no fourth. The whole-branch
review is the coordinator's, once, on `design/base`.

## Outputs

- Commits on `design/s3-module-layouts`, pushed; L-S3a's commits first and on their own. Never
  rebase or force-push.
- `docs/superpowers/design-grill/reports/S3.md`, as its own commit at the branch tip, updated
  whenever your status changes: the gap reader's file and export names; the cause found for
  Trust's "No gaps recorded"; for L-S3a and L-S3b the commit range, gates with exit codes,
  reviews and verdicts, probe exit codes; the M-S3 screenshots; every test whose expectation
  changed, with G-16 named; the line "merge conflicts: yes" or "no", with the files, at each
  Phase B merge;
  ledger lines, each on one line:
  `S3-T<n> agent=<name> fix-rounds=<n> gates-first-pass=<y|n|n/a> model=<requested>/<observed>
  effort=<requested>/<observed> wall=<minutes>m cost=<amount|subscription>` (observed is what
  the agent reported: write `unverified` where you cannot see it, never the requested value;
  cost is `subscription` on the unmetered route); what you are waiting for; and `Not verified:`.
- You cannot message the coordinator. The pushed report is how it learns your status.

## Standing rules

- No stub or fake value standing in for real behaviour. Missing is never zero. You do not fake
  S2's kit or S7's fields while you wait.
- No catch-all that hides a failure. A fail-open is allowed only where documented here, and it
  is logged.
- The answer key is yours as controller. The implementer does not edit it or weaken its
  comparison. If it looks wrong, stop and report.
- A code-defect fix starts with a test that fails for the reported cause (T1).
- Delivery adds no analysis: a card draws what a module wrote. A new sum, share or
  classification is reported to the owner, not built.
- Per task, run only the affected tests. The full gates run once per landing.
- Touch only owned files; report any other need.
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

Not verified: that G-16 still reproduces on `cb32b513d`; the cause of Trust's "No gaps
recorded"; which table Overview's capital structure reads; whether Northbridge holds an all-in
cover or currency-share figure; the navigation-menu component's source and props (the fetched
page shows neither) and whether the cloud container can reach 21st.dev; the evidence run itself
(its two sections are copied above; the run lives outside the repo); layout parity with the
retained TransDigm copy (that step was dropped by the coordinator on 2026-12-01 and is not
run); which tests pin the tracked `CP-5.md` and move with the two added sections; which file
hosts the jump menu (T10: the candidates named there were read at `ad26de050`, none was
confirmed as the host; `ModuleNav.tsx` is yours and two are S2's).
