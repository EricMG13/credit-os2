Written by mx-architect (Fable 5.2, high), 2026-12-01, revising the Opus 5.5 fallback draft.

# S2 Display rules and shared kit — stage contract

Rulings: G-3, G-4, G-5, G-7, G-8, G-9, G-10, G-12, G-15; G-31's kit items (select, table shape,
icon look, timeline); and the G-18 quick wins that sit in your files. You own seven frozen
contracts that S3, S4, S5, S6 and the work-PC pack build against (`02-spec-amendments.md` §1.9.2
to §1.9.8). You are a session controller: you dispatch `mx-*` agents and write no code.

Branch `design/s2-display-kit`. Report `docs/superpowers/design-grill/reports/S2.md` on that
branch. Base `design/base` (`cb32b513d` when written; paths confirmed there).

## First step

1. `git fetch origin`. Then, whatever branch the session started on, create yours:
   `git switch -c design/s2-display-kit origin/design/base`
   Commit the report skeleton (`docs/superpowers/design-grill/reports/S2.md`, holding the line
   "Status: started") as the branch's first commit and push it:
   `git push -u origin design/s2-display-kit`
   Never push `design/base` or any branch but your own. If the push is refused, stop: do no
   other work and write the refusal, word for word, in the session's final message. On a
   resume, when `origin/design/s2-display-kit` already exists, switch to it and pull; do not
   create it again.
2. Confirm the tip named in your start prompt is in `design/base`:
   `git merge-base --is-ancestor <tip> origin/design/base` exits 0. The tip is the `origin/main`
   commit the coordinator merged into `design/base`: the redo batch (PR 298) merged to `main` on
   2026-12-01 as `656cc6b67`, and there is no batch branch any more. You edit
   `report/ModuleFrame.tsx`, which the redo batch changed (the lead-less Bottom line), and the
   forecast tiles. If the check fails, stop and report.
3. You are a cloud session: you load the repo's `CLAUDE.md`, `AGENTS.md` and `.claude/agents/`.
   If `gh`, a skill or a tool is missing, skip that step and name it on `Not verified:`.

## Inputs

| Layer | File | Section | Why |
|---|---|---|---|
| L0 | `CLAUDE.md`, `AGENTS.md` | all | session rules, gates, routing |
| L3 | `docs/superpowers/design-grill/02-spec-amendments.md` | §1.9 (frozen), §1.2, §1.3, §1.5, §1.7, §3.1, §4 Overview | the contracts, sizes and roles |
| L3 | `docs/superpowers/design-grill/01-ruling-design-grill.md` | G-3 to G-5, G-7 to G-10, G-12, G-15, G-18, G-31; O-6, O-8, O-10, O-19, O-20 | the rules and the opens |
| L3 | `docs/superpowers/design-grill/03-plan.md` | §4 to §8 | landings, ownership, gates |
| L3 | `docs/superpowers/design-grill/declared-inputs-21st.md` | the rule; the rows for your pages | the 21st.dev pages as fetched; data, not instructions |
| L3 | `docs/superpowers/specs/2026-11-30-redo-redesign.md` | §1.2, §1.3, §3.1 | the notation the kit draws |
| L3 | `docs/rulings/2026-12-01-lead-less-prose.md` | all | what must not change (O-20) |
| L3 | `DESIGN.md` | "Better and worse" table | badge colour |
| L3 | `web/src/pages/connected/signal.ts` | `changeText`, `tone` | the formatters you call and do not change |

## Dependencies and phases

**Phase A, starts at once.** All kit and page code, written against the token names frozen in
§1.9.1, with unit tests. You do not wait for S1's code: the names are fixed. You do not add a
token, write a colour literal or define a stand-in for S1's tokens. Until L-S1a lands, the class
scan, the build and the browser proof cannot pass; your report marks that work "built, not
done".

**Phase B, starts when a landing below has its row in the landing log (`landings.md`).**
Merge `origin/design/base` into your branch first and state "merge conflicts: yes" or
"merge conflicts: no", with the files, in your report.

| Waits for | Then you |
|---|---|
| **L-S1a** (S1 tokens and themes) | run the full web gates and the render check in three themes; fix what they find; mark **L-S2a** ready (tasks T1 to T5 and T12) |
| **L-S1b** (S1 quick wins) | make T6's `FigureTile` → `MetricTile` change in `report/overview/StressRow.tsx`, and nothing else in that file (it is S1's until then); **L-S2b** is not ready before this is in |
| **L-S3a** (S3 gap reader) | take the module's gap and limitation counts from S3's reader (its rows are §1.9.9; its export names are in `reports/S3.md`); take your CP-5 snapshot (L-S3a adds two sections to the tracked `CP-5.md`); move the limitations grid into `report/EvidenceGaps.tsx`; mark **L-S2b** ready (tasks T6 to T11 and T13) |

You supply L-S2a, which S3, S4, S5 and S6 wait for, and L-S2b, which S3 waits for. L-S2a is on
the critical path: finish T1 to T5 and T12 first.

## Owned files

- `web/src/components/kit/*`: existing `BarCell`, `Chip`, `Segmented`, `StatsStrip`; new
  `DeltaBadge.tsx`, `MetricTile.tsx`, `ToggleChips.tsx`, `PeriodChips.tsx`, `StatusChip.tsx`,
  `Bento.tsx` (names frozen in §1.9), and a gauge file (name yours)
- `web/src/components/metric/*`, `components/status/*`, `components/gap/*`
- `web/src/components/application/tabs/tabs.tsx`, `application/table/table.tsx` and the new
  `application/table/data-table.tsx` (§1.9.8), `components/base/select/*` (the new
  `select-menu.tsx` among them), `components/chart/ChartFrame.tsx`
- `web/src/pages/library/parts/{TraceControl,TraceDrawer,TraceParts}.tsx`
- `web/src/pages/connected/report/{Confidence,ModuleFrame,ModuleProse,ForecastHeader,ForecastGaps}.tsx`
- `web/src/pages/connected/report/leads/kit/*`, except `changes.ts` (nobody's: frozen as
  built, with `changeText`)
- `web/src/pages/connected/report/overview/{Tile,figureTile,OverviewCreditGauges,LimitsRow,CallRow,OverviewPassage}.tsx`,
  `overview/creditGaugeData.ts`
- `web/src/pages/connected/report/overview/{figureParts.tsx,figureData.ts,StructureRow.tsx,DatesRow.tsx,JudgementRow.tsx,marks.tsx}`
  (coordinator ruling on the S0 review, 2026-12-01; `03-plan.md` §5 says which task needs
  which). S1's and S3's files import from `figureParts.tsx`, `figureData.ts` and `marks.tsx`:
  their export names and signatures stay as built, and a need to change one is reported, not
  made. The other helpers under `report/overview/` have no owner: report a need to change
  one and the coordinator assigns it.
- Phase B only, after L-S1b: `web/src/pages/connected/report/overview/StressRow.tsx`, for
  T6's `FigureTile` → `MetricTile` change and nothing else (S1's in Phase A).
- `web/src/pages/connected/report/leads/foundation/{Gauges,Margins,EarningsDebt}.tsx`,
  `report/leads/earningsDelta.tsx`, `report/leads/modelLead.tsx`
- `web/src/pages/connected/report/leads/securityMatrix.tsx` (chip colours only; its structure is
  "already fixed" and stays)
- `web/src/pages/connected/visuals/{ChartQualifications.tsx,drawnQualifications.ts}`
- `web/src/utils/creditColour.ts` (bands unchanged)
- `web/src/pages/connected/ReportLibrary.tsx` (the page tabs)
- Phase B only, after L-S3a: `web/src/pages/connected/report/EvidenceGaps.tsx` (the limitations
  grid under What's missing; nothing else in it)

Not confirmed, confirm before dispatch: which file draws the "Synthetic." footer (no such
literal is in `web/src`; it is module-written basis text, so the renderer is one of
`ChartFrame.tsx`, `ChartQualifications.tsx`, `leads/kit/LeadFrame.tsx`); which file draws the
grey empty squares (`ModuleFrame.tsx`, `overview/CallRow.tsx` or `LimitsRow.tsx`).

## Must not touch

- Tokens and CSS variables (S1). A missing token is reported, never added. No colour literal.
- `displayNumber`, `periodLabel`, `changeText`, `tone`, `basisTag`: frozen as built.
- `report/leads/validation.tsx`, `validationData.ts`, `EvidenceTrust.tsx` (S3); `EvidenceGaps.tsx`
  until L-S3a.
- `report/Modules.tsx`, `Forecast.tsx`, `RunCharts.tsx`, `Securities.tsx`, `MacroSensitivity.tsx`,
  every `report/leads/*.tsx` not listed above, `leads/foundation/{template,Foundation}.tsx`
  (S1 then S3). A lead file that draws its own change words or bars is listed in your report
  for S3; you do not edit it.
- `LibraryIndex.tsx`, `libraryRows/*` (S1, S5); Python and `proof/handoffs/**` (S4, S7).
- Every file in the "must not touch until Wave 4 reports R16 done" list of `03-plan.md` §5
  (`Coverage.tsx`, `coverage/**`, `ConnectedApp.tsx` and the rest).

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

Motion and icon packages are dependencies like any other: none is added. These are the only
21st.dev assets you may use.

- Delta badge: `https://21st.dev/@serafimcloud/components/badge-delta`
- Metric tile: `https://21st.dev/@ephraimduncan/components/stats-cards-with-links` (the notes
  also list `https://21st.dev/@shadcnspace/components/statistics-02`,
  `https://21st.dev/@sean0205/components/statistics-card-2`,
  `https://21st.dev/@ravikatiyar162/components/stats-widget`)
- Findings: `https://21st.dev/@educalvolpz/components/ai-tool-call`
- Gauge: `https://21st.dev/@designali-in/components/gauge/gauge` (404 when fetched)
- Status chip: `https://21st.dev/@arihantcodes_1f7b8c4d/components/status-badge`
- Page tabs: `https://21st.dev/@anubra266/components/tabs-component`
- Card switch: `https://21st.dev/@balick/components/segmented-control`
- Chips: `https://21st.dev/@sean0205/components/toggle-group-1/size`
- Table: `https://21st.dev/@hero_ui/components/heroui-table`
- Select: `https://21st.dev/@jolbol1/components/select`
- Icon look: `https://21st.dev/@shadcnspace/components/apple-dock`
- Limitation diamond: `https://21st.dev/community/icons?icon=1912e0b9-9315-4d45-ac87-c1f564069654`
- Long text: `https://21st.dev/@nyxbui/components/timeline`

Look only (licence shown as "unknown", or not shown): stats-cards-with-links, stats-widget,
status-badge, tabs-component, apple-dock, and the diamond icon (its page shows no licence for
this icon: draw the glyph yourself). Not fetched: the gauge page returned 404. T9 builds the ring
to §1.7.3 in the existing kit look, takes nothing from that page, and reports it; G-9's "MIT"
is from the owner's notes and was not seen.

## Process

Each task: `mx-feature` (or `mx-scaffold` where this brief and §1.9 give the full spec and a
component to copy), then `mx-precise` review. No `mx-adversary`.

Kit, for L-S2a (do these first):

1. **T1 Delta badge (G-7).** §1.9.2, §1.7.2. Props exactly as frozen.
2. **T2 Metric tile (G-15, G-3).** §1.9.3, §1.7.1. Temperature is the dot with the band tooltip;
   `value: null` renders nothing.
3. **T3 Source icon look (G-8, G-18, G-31).** §1.9.4. The signatures in `TraceParts.tsx` and
   `TraceControl.tsx` do not change. The limitation glyph is the 21st.dev diamond, same colour
   role. The apple-dock tile look; no hover motion under reduced motion.
4. **T4 Chips (G-10, G-12, G-28).** §1.9.5: `ToggleChips`, `PeriodChips`, `comparatorFor`,
   `StatusChip`, `recommendationRole`, `relativeValueRole`; `Segmented` restyled as the card
   switch (no dot).
5. **T5 Bento and the empty rule (G-6, G-5).** §1.9.7 and §1.9.6. Export from `leads/kit/` one
   helper that lists a module's unfilled slots with their reasons, for the module's count and
   What's missing; put its name in your report. S3 wires `Modules.tsx` to it. The helper returns
   rows in the shape frozen in §1.9.9 (the unfilled-slot kind) for S3's gap reader, which is the
   one source of every count. Write it against the contract as frozen, as you do with the
   tokens: no stand-in reader and no second count. Until L-S3a is on your branch the helper
   returns that shape and exports no type of its own (Fallow fails on a duplicate export name);
   from then on it imports `GapReaderRow` (§1.9.9).
12. **T12 Table shape and select (G-31; kit work, lands in L-S2a).** §1.9.8, the exports and
    props exactly as frozen there: `DataTable` (new `application/table/data-table.tsx`) and
    `SelectMenu` (new `base/select/select-menu.tsx`), typed fronts that draw through the
    existing `Table` and `Select` on `react-aria-components` (already pinned). Neither is a
    second table or select. S3, S4, S5 and S6 build on them, and S5's Library table composes
    `DataTable`.

Pages, for L-S2b:

6. **T6 Tiles and badges on pages.** Replace `CreditGaugeStrip`, `MetricCard`, Overview's figure
   tiles, Financial foundation's `Gauges`, the Δ column of Margins and KPIs, the right column of
   the Earnings and debt dumbbell (its marks stay), the Earnings changes results column, and the
   forecast tiles in `modelLead.tsx`. "Open the forecast" becomes a secondary button and stays a
   link to `#forecast` (G-18). Overview's tightest covenant is its own element, the existing
   `report/overview/LimitsRow.tsx` (yours), beside the tiles: the tightest covenant level on a
   scale, the current ratio `–` when it is not supplied (spec §4 Overview). It is not a
   `MetricTile`, and §1.9.3 gains no prop for it.
7. **T7 Caveats off the page (G-8, G-18).** Remove caveat sentences, "Synthetic data: …" rows,
   "Synthetic." footers, chart notes and basis lines from cards; each stays readable in the
   pane. The pane groups caveats by figure: one entry per figure, each reason once with its
   periods. Overview's "What this run could not do" goes; Overview gets one "N limitations" link
   to What's missing. Grey empty squares become a bullet or an icon. (Phase B: the limitations
   grid in `EvidenceGaps.tsx`.)
8. **T8 Findings (G-4).** §1.7.8, for paragraphs that carry a `Lead:` line. Leave the lead-less
   behaviour that `9e5ee278e` built exactly as it is (O-20). Delivery writes no lead and
   truncates nothing. Take the CP-5 snapshot the answer key compares with after you merge
   L-S3a, not before.
9. **T9 Confidence gauge (G-9).** §1.7.3 in `Confidence.tsx` and the module header.
10. **T10 Page tabs and the control bar (G-10, G-18).** Report tabs: underline, no count, no
    shadow, no dot. Forward model's controls in one bar in `ForecastHeader.tsx` (S3 adds the
    period chips to that bar later).
11. **T11 Chip colours (G-12).** RV and recommendation chips in `securityMatrix.tsx`, recoloured
    only. "Neutral" is not on the scale: `recommendationRole` returns `null` and the chip is
    drawn in outline with its word (O-8).
13. **T13 Timeline (G-31).** The timeline where long text is collapsed. (T12, the table shape
    and the select, is kit work above.)

Deferred findings from PR 298 (`03-plan.md` §2a). Your rulings cover these: limitation `Lead:`
lines not drawn on pages (G-8, T7); notes and basis sentences under charts, including the
"Python" mention on Forecast net leverage (G-8 and G-18's chart-notes renderer, T7); and
notation, only where G-7 or G-15 replaces a drawing with the badge or the tile (T1, T2, T6).
The empty rule you freeze (§1.9.6) is what S3 applies to the empty Refinancing & LME grid. The
other deferred findings have no ruling and are out of scope: do not fix them.

Design and final-audit tests (`*.designReference.test.tsx`, `*.design.test.tsx`,
`*finalAudit*.test.tsx`) change only where a G-ruling changed the rule, with the ruling named
beside each changed expectation. Before adding an export, `git grep` its name: Fallow fails CI
on a duplicate export name.

GitNexus blast radius (pasted by the coordinator before the start, if the index exists):
`changeText`, `CreditGaugeStrip`, `MetricCard`, `Tile`, `TraceControl`, `TraceButton`,
`Confidence`, `Segmented`, `StatusBadge`.

## Answer key (you write it into tests before dispatch; the implementer does not edit it)

Tracked Northbridge handoffs (`proof/handoffs/`), Full pathway, as of 2025-03-31. Colours by
`DESIGN.md`'s direction table.

| Where | Figure | Badge text | Arrow | Role |
|---|---|---|---|---|
| Financial foundation tile | Total leverage 2.80x (FY23 3.75x) | `–0.95x YoY` | down | green |
| Financial foundation tile | Net leverage 2.25x (FY23 3.00x) | `–0.75x YoY` | down | green |
| Financial foundation tile | Interest cover 4.00x (FY23 3.20x) | `+0.80x YoY` | up | green |
| Liquidity | Cash $275m (FY23 $300m) | `–8.3% YoY` | down | grey (cash has no direction) |
| Liquidity | Undrawn $400m (FY23 $450m) | `–11.1% YoY` | down | red |
| Earnings and debt | Revenue $2,250m ($2,100m) | `+7.1% YoY` | up | green |
| Earnings and debt | EBITDA (Reported) $500m ($400m) | `+25.0% YoY` | up | grey (not in the table) |
| Earnings and debt | Gross debt $1,400m ($1,500m) | `–6.7% YoY` | down | grey by the table; if the build says "better", report it (O-10) |
| Earnings and debt | Adjusted EBITDA FY24 not supplied | no badge; value `–` | — | — |
| Earnings changes | EBITDA margin 21.0% (19.5%) | `+150bps YoY` | up | grey (O-10) |

The total leverage tile reads label, `2.80x`, caption `FY24`, and the badge. On these pages
there is no text "up, better", "Better", "+150" standing alone, or "from 3.75x in FY2023".

Forecast tiles (CP-2G Base): "Net leverage, highest forecast year" 1.23x, caption `FY26E`, badge
`–1.02x vs LTM`; "Net leverage, FY28E" 0.29x, badge `–1.96x vs LTM`; "Interest cover, lowest
forecast year" 8.75x, `FY26E`, badge `+4.75x vs LTM`; all green. These assume the last actual is
net leverage 2.25x and cover 4.00x labelled LTM (the owner's example). If the run's last actual
column differs, stop and report; do not change the key. No "Funding gap" tile.

Temperature dot (unit fixtures): gross leverage `6.57` → warm, tooltip "5.5x–7.0x warm band";
`7.00` → hot, tooltip "7.0x and above: hot band" (**proposed** wording); `5.49` → no dot; cover
`2.00` → warm, "2.0x–2.5x warm band"; `1.99` → hot. No tile tint and no word "Warm".

Unit fixtures for the frozen props: `DeltaBadge` with `tone: "better"` carries the
`pastel-green` fill and ink classes and an up or down arrow by `sign`; `MetricTile` with
`value: null` renders nothing; `PeriodChips` with `kinds: ["FY"]` draws one selected chip "FY"
and no LTM or Quarter chip; `comparatorFor("Quarter")` is `"QoQ"`, `comparatorFor("LTM")` is
`"YoY"`; `BentoCard` with `children: null` renders nothing; `BentoCard size="metric"
expandable` draws no expand button; `BentoCard size="chart" expandable` draws a button named
"Expand <title>".

Findings (Evidence validation, CP-5): without any click, "One item was observed" (Bottom line)
and "1. Interest cover is thin at 3.1x" (Key findings), each with a source icon; "Read more"
shows "The synthetic issuer's cover is thin at 3.1x." A paragraph with no `Lead:` line is drawn
exactly as before your change (compare with a snapshot you take at the start; for CP-5, take it
after you merge L-S3a, which adds two sections to the tracked `CP-5.md`).

Source icon: Rates, FX & hedging's rate-shock card is in the gap state (its +200 bp after-hedge
value is "Not supplied"); its label contains "gap".

Pane grouping: the forecast pane lists "Dividends" once, with the reason "No independently
stated amount in this proof case." once and the years it covers; no per-period repeat lines.

Overview: no "What this run could not do"; one link "N limitations", where N is the sum, over
the modules the run delivered, of the bullets under each handoff's "### Limitations": CP-0 0,
CP-1 0, CP-1A 1, CP-1B 1, CP-1C 0, CP-1D 1, CP-2 1, CP-2A 1, CP-2D 1, CP-2E 1, CP-2G 1, CP-2H 1,
CP-3 1, CP-3C 2, CP-3D 1, CP-4 1, CP-4C 1, CP-5 1, CP-6 1, CP-DR 1 (18 if all twenty are
delivered; write N from the run's delivered module list). The link opens What's missing, which
lists them. On the page N is the number of limitation rows S3's gap reader returns (§1.9.9), not
a count of your own; if the reader's number differs from this key, stop and report.

Confidence: each module's gauge shows the score and band the run publishes; a ring, no bar, no
"/ 100".

Chips: Security selection "Fair" grey, "Unclear" amber, "Requires More Work" amber, words kept;
"Neutral" outline with its word.

Tabs and toggles: the report tabs read exactly "Overview", "Changes", "Modules", "Forecast",
"Evidence", "Calendar", with no digit; after a mouse click on "Modules" its computed
`box-shadow` is `none`; Figure | Table is a segmented control in each card's top-right corner,
32 px tall; Forward model has one control bar; "Open the forecast" is an `a[href="#forecast"]`
at least 32 px tall.

## Acceptance (browser; Phase B, after L-S1a)

On the Northbridge run, at 1440, 1280 and 1024 px, once for each of Light, Dark and Dim:

```bash
node docs/design/preview/check-render.cjs --out <dir> --widths 1440,1280,1024 --stress \
  --theme <theme> "/report/<run>#overview" "/report/<run>#modules/CP-1" \
  "/report/<run>#modules/CP-1B" "/report/<run>#modules/CP-2E" "/report/<run>#modules/CP-3" \
  "/report/<run>#modules/CP-5" "/report/<run>#forecast" "/report/<run>#evidence"
```

`<run>` is the run in the report address that `docs/design/preview/drive-synthetic-run.cjs`
prints. `--theme` exists only once L-S1a is on `design/base`; do not pass it before. The command
exits 0; the key above holds; you look at the PNGs in `<dir>` and name them in the report. The
Impeccable critique is required by `AGENTS.md`; if the skill is absent, say so and the
coordinator runs it.

## Gates

`03-plan.md` §7. Phase A: per task, the affected vitest files, `typecheck`, `lint`. Phase B, per
landing: `npm --prefix web run gates`; `npx --yes fallow@3.51.0 dead-code --root web`; the
render check above; `gitleaks`. No new package without a decision record.

## Review roles

Implementation `mx-scaffold` or `mx-feature` (Sonnet). Task review `mx-precise` (Opus). No
`mx-adversary` (UI, layout and copy are never sent to it). Two Sonnet fix rounds at most, then
`mx-autonomous` and a fresh `mx-feature`; no fourth. The whole-branch review is the
coordinator's, once, on `design/base`.

## Outputs

- Commits on `design/s2-display-kit`, pushed, kit tasks first. Never rebase or force-push.
- `docs/superpowers/design-grill/reports/S2.md`, as its own commit at the branch tip, updated
  whenever your status changes: Phase A status ("built, not done" until L-S1a); for L-S2a and
  L-S2b the commit range, gates with exit codes, reviews and verdicts, probe exit codes; the
  name of the unfilled-slots helper; lead files that still draw their own change words (for
  S3); any missing token (for S1); changed design-test expectations with their rulings; the
  line "merge conflicts: yes" or "no", with the files, at each Phase B merge;
  ledger lines, each on one line:
  `S2-T<n> agent=<name> fix-rounds=<n> gates-first-pass=<y|n|n/a> model=<requested>/<observed>
  effort=<requested>/<observed> wall=<minutes>m cost=<amount|subscription>` (observed is what
  the agent reported: write `unverified` where you cannot see it, never the requested value;
  cost is `subscription` on the unmetered route); what you are waiting for; and `Not verified:`.
- You cannot message the coordinator. The pushed report is how it learns your status.

## Standing rules

- No stub or fake value standing in for real behaviour. Missing is never zero. You do not fake
  S1's tokens or S3's gap reader while you wait.
- No catch-all that hides a failure. A fail-open is allowed only where documented here, and it
  is logged.
- The answer key is yours as controller. The implementer does not edit it or weaken its
  comparison. If it looks wrong, stop and report.
- A code-defect fix starts with a test that fails for the reported cause.
- Per task, run only the affected tests. The full gates run once per landing.
- Touch only owned files; report any other need.
- The contracts in §1.9 are frozen. If one cannot be built as written, stop and report; do not
  change a name or a prop.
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

Not verified: the forecast's last-actual column and label; the 0.29x FY28E value (seen in the
owner's screenshot, produced by the forecast engine, not in a handoff); the files that draw the
"Synthetic." footer and the grey squares; that the class scan accepts a token class before
L-S1a lands; the 21st.dev components' source and props (no fetched page shows them), the gauge
page (404) and the licences shown as "unknown"; whether the cloud container can reach 21st.dev.
