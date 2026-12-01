Written by mx-architect (Fable 5.2, high), 2026-12-01.

# S3 Module layouts — stage contract

Rulings: G-16 (gap-count fix, lands first), G-6 (bento on module pages), G-11 (instrument
table), G-13 (Structure card), G-14 (Rates, FX & hedging), G-17 (Clearance card), G-28 (period
chips on three pages), G-31 (chart tables move; jump menu). You are a session controller: you
dispatch `mx-*` agents and write no code.

Branch `design/s3-module-layouts`. Report `docs/superpowers/design-grill/reports/S3.md` on that
branch. Base `design/base` (`cb32b513d` when written; paths confirmed there with `git ls-tree`).

## First step

1. `git fetch origin`. Confirm you started from `design/base`:
   `git merge-base --is-ancestor origin/design/base HEAD` and
   `git diff --quiet origin/design/base HEAD` both exit 0. If you started from `main`, run
   `git switch -c design/s3-module-layouts origin/design/base` and say so in the report.
2. Confirm the batch tip named in your start prompt (`9e5ee278e` when written) is in
   `design/base`: `git merge-base --is-ancestor <tip> origin/design/base`. You design on
   Forecast, Fundamental credit and Downside, which that tip changed (the "Debt maturing" chart
   and the EdgeMap transmission and stress-flow maps now fit their boxes). Do not undo those
   fits. If the check fails, stop and report.
3. You are a cloud session: you load the repo's `CLAUDE.md`, `AGENTS.md` and `.claude/agents/`.
   If `gh`, a skill or a tool is missing, skip that step and name it on `Not verified:`.

## Inputs

| Layer | File | Section | Why |
|---|---|---|---|
| L0 | `CLAUDE.md`, `AGENTS.md` | all | session rules, gates, routing; "delivery adds no analysis" |
| L3 | `docs/superpowers/design-grill/01-ruling-design-grill.md` | G-6, G-11, G-13, G-14, G-16, G-17, G-28, G-31; O-5 to O-11, O-19 | the rules and the opens |
| L3 | `docs/superpowers/design-grill/02-spec-amendments.md` | §1.9 (frozen), §1.7, §3.1, §3.2 item 2, §4, §5 | contracts you consume and the page text |
| L3 | `docs/superpowers/design-grill/03-plan.md` | §4 to §8 | landings, ownership, gates |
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
- The answer-key tests for Phase B, written and failing for the right reason.

**Phase B, starts when the coordinator tells you a landing is on `design/base`.** Merge
`origin/design/base` into your branch first.

| Waits for | Then you |
|---|---|
| **L-S2a** (S2 kit) | may import `Bento`, `BentoCard`, `DeltaBadge`, `MetricTile`, `StatusChip`, `PeriodChips`, `TraceButton` |
| **L-S2b** (S2 pages) and **L-S1b** (S1 quick wins) | may edit `ForecastHeader.tsx`, `ReportLibrary.tsx`, `leads/foundation/template.tsx` and `Foundation.tsx` |
| **L-S7b** (S7 web readers) | place the period chips from S7's period-kind reader; draw working capital, EV and equity where the run holds them |

All four must be in before you mark **L-S3b** ready. Owner rulings: O-5 and O-6 before L-S3a's
browser proof; O-9 before EV, equity or a support map is drawn.

## Owned files

Phase A:

- `web/src/pages/connected/report/leads/validation.tsx`, `validationData.ts`,
  `report/EvidenceGaps.tsx`, `report/EvidenceTrust.tsx`, their tests, and one new gap-reader
  file beside them (name yours; put its exports in the report)
- `proof/handoffs/CP-5.md`, only if the owner chose O-5 (b)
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
- `report/ForecastHeader.tsx`, `web/src/pages/connected/ReportLibrary.tsx` (after L-S2b; the
  period chips and the jump menu only)
- `web/src/components/chart/*` except `ChartFrame.tsx`
- `web/src/styles/clean-sheet-modules.css`, `clean-sheet-report.css` (classes only; no token, no
  colour literal)

## Must not touch

- Tokens (S1) and the kit (S2): `theme.css`, `clean-sheet.css`, `components/{kit,metric,status,gap}/**`,
  `pages/library/parts/Trace*.tsx`, `report/ModuleFrame.tsx`, `report/leads/kit/**`,
  `overview/**`, `leads/foundation/{Gauges,Margins,EarningsDebt}.tsx`, `leads/modelLead.tsx`,
  `leads/securityMatrix.tsx` (its structure is "already fixed").
- The other "already fixed" items: the Downside scenario table, the assumptions grid and its
  case control, the baskets table, Evidence opening on Trust with hashes under Audit, `–$5m`
  inside Downside.
- `displayNumber`, `periodLabel`, `changeText`, `tone`, `basisTag`.
- `proof/handoffs/**` other than `CP-5.md`; `foundationData.ts`; Python (S4, S7).
- `LibraryIndex.tsx`, `libraryRows/**` (S1, S5).
- Every file in the "must not touch until Wave 4 reports R16 done" list of `03-plan.md` §5.

## 21st.dev components

Read the live page and check the licence before use. Re-style to the tokens. No new package
without a decision record. If a page cannot be reached, do not build from memory: report it.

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
   - Defaults until the owner rules: a written count that disagrees is not drawn on the page; it
     stays in the handoff under Evidence › Audit (O-6). Three count kinds are shown, Critical,
     Material and Minor; Scope-limit gaps stay listed in What's missing (O-7).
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
   - If the owner chose O-5 (b), add the same two sections to `proof/handoffs/CP-5.md` so the
     Northbridge run shows them, regenerate any web fixture built from it
     (`report/leads/fixtures/build_fixtures.py`, `cp5_synthetic.json`), and list every test
     whose expectation changed with G-16 named beside it. If the owner has not ruled, do not edit that handoff; prove
     G-16 on the fixture and name the missing browser proof on `Not verified:`.
2. **T2 Chart tables move (G-31).** `mx-scaffold` (a move with no new behaviour). "Chart tables
   from this run" (`RunCharts.tsx` near line 296) leaves Forecast and sits under Evidence ›
   Audit.
3. **T3 Readers.** `mx-feature`. Pure functions with tests, one per card below. They read what
   the handoff wrote and compute nothing new. Where a value is "Not supplied: …" the reader
   returns the gap and its reason, never zero.

### Phase B

4. **T4 Bento on module pages (G-6).** `Modules.tsx` renders slots inside S2's `Bento`; each
   slot gets a `size` by its content (§1.9.7). A slot nothing fills renders nothing; wire S2's
   unfilled-slots helper so its gap is counted and listed. Mock-up gate M-S3: screenshots of
   three module pages at 1440 px in the report, for the owner to approve the proposed sizes
   (O-19).
5. **T5 Instrument table (G-11).** `Securities.tsx`: `Instrument | Rank | Price | Yield | RV |
   Recommendation | ⓘ`, S2's table shape and chips. Rank short forms: First lien `1L`, Senior
   unsecured `SU`; **proposed** Second lien `2L`, Subordinated `Sub`; any other rank as written.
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
11. **T11 Change words.** Switch the lead files S2's report lists to `DeltaBadge`.

Each code task: implementer, then `mx-precise` review. No `mx-adversary`.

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
- On the tracked `CP-5.md` without the two sections: no count chip reads from "MINOR 1"; the
  written counts remain visible only in the handoff under Evidence › Audit.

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

## Acceptance (browser)

On the Northbridge run, at 1440, 1280 and 1024 px, in Light, Dark and Dim (themes once L-S1a is
in): `node docs/design/preview/check-render.cjs --widths 1440,1280,1024 --stress --theme <theme>`
exits 0 on `#modules/CP-1`, `#modules/CP-1B`, `#modules/CP-2`, `#modules/CP-2A`,
`#modules/CP-2E`, `#modules/CP-2G`, `#modules/CP-3`, `#modules/CP-4`, `#modules/CP-5`,
`#forecast` and `#evidence`; the key holds; the same pages are compared with the retained
TransDigm copy for layout parity; you look at the PNGs and name them in the report. The
Impeccable critique is required by `AGENTS.md`; if the skill is absent, say so and the
coordinator runs it.

## Gates

`03-plan.md` §7. Per task: the affected vitest files, `typecheck`, `lint`. Per landing:
`npm --prefix web run gates`; `npx --yes fallow@3.51.0 dead-code --root web`; the render check;
`gitleaks`. If `proof/handoffs/CP-5.md` changes: the Python tests that read proof handoffs
(`timeout 300 uv run pytest` on the tests the change affects) and `uv run python
tools/quality_gate.py`. No new package without a decision record.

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
  reviews and verdicts, probe exit codes; the M-S3 screenshots; ledger lines `S3-T<n>
  agent=<name> fix-rounds=<n> gates-first-pass=<y|n|n/a>`; what you are waiting for; and
  `Not verified:`.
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
- Every task report and the session report end with a `Not verified:` line.

Not verified: that G-16 still reproduces on `cb32b513d`; the cause of Trust's "No gaps
recorded"; which table Overview's capital structure reads; whether Northbridge holds an all-in
cover or currency-share figure; the 21st.dev page and licence; the evidence run itself (its two
sections are copied above; the run lives outside the repo).
