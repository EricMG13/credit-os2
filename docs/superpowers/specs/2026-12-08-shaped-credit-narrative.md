# Shaped Credit Narrative, Impeccable & Adversarial Screen Remediation Specification

- **Date:** 2026-12-08 (Revision 5 — closes all `mx-advisor` Rounds 1–3 findings; incorporates Narrative approval, all 38-screen Impeccable findings `2026-12-08T06-28-11Z__127-0-0-1.md`, and all 34-screen Adversarial Screen Review findings `adversarial-screen-review.md` + zero-conflict replay analysis of `remediation-verification.md` from session `8af1f6ce-0c61-4090-a5f2-f8c08a001e66`)
- **Branch / Base:** `restore_credit_narrative` on `origin/main` (`cfbf29413460dbdbe39552ffe9917fb7543dc2a2`)
- **Governing Ruling:** [docs/rulings/2026-12-08-shaped-credit-narrative.md](../../rulings/2026-12-08-shaped-credit-narrative.md)
- **Source Session Evidence (`8af1f6ce-0c61-4090-a5f2-f8c08a001e66`):**
  - Impeccable critique: `/private/tmp/cos2-live-eval/.impeccable/critique/2026-12-08T06-28-11Z__127-0-0-1.md` (**18 / 40**, 38 screens)
  - Adversarial screen review: `/Users/ericguei/.gemini/antigravity/brain/8af1f6ce-0c61-4090-a5f2-f8c08a001e66/adversarial-screen-review.md` (**12 CRITICAL**, **12 Warnings**, **6 Notes**, 34 screens)
  - Verified local remediation stack: `/private/tmp/cos2-live-eval` `36c44d80d..fe4683377` (`fix/pr1-live-blockers` through `fix/pr4-engine-ux`, `mx-architect PASS` H=0/M=0, **0 file overlap** with `36c44d80d..cfbf29413`)

---

## 1. Outcome & Complete Traceability Matrix

### User Outcome
Deliver three tightly coordinated improvements on `origin/main` (`cfbf29413`) in focused, independently verified stacked PRs (`<= 800` changed lines each):
1. **Already-Verified Live Remediation Replay (PR 0, per D-07):** Replay the zero-conflict `8af1f6ce` stack (`36c44d80d..fe4683377`) onto `cfbf29413` so every `mx-architect`-verified parser, chart, coverage LTM, and live-engine fix lands cleanly with zero rework.
2. **Shaped Credit Narrative (PR 1 + PR 2a + PR 2b):** Restore immediately readable, claim-first shaped credit narrative across **Overview** and **all 21 Module pages** — eliminating zero-line `<details>` / `"Read more"` collapses, restoring missing narrative on `CP-1B`/`CP-1C`/`CP-1D`/`CP-3D`, promoting Tier 1 `Key findings` / `Counter-case` above `<BentoGrid>` visuals, adding Tier 2 `Analytical commentary` preview cards, and adding Overview's stage-filterable `Module views` Bento — with zero text rewriting and zero raw Markdown walls.
3. **Remaining Impeccable + Adversarial Screen Review Defects (folded into PR 1, PR 2a, PR 2c, PR 3, PR 4a, PR 4b):** Resolve every still-open Critical, Warning, P0, P1, and P2 defect across Overview, TraceDrawer, Modules, News, Forecast/`CP-2G`, Calendar, Evidence, Changes, Deliverables, Coverage, Library/Evidence Hub, Start Run, Run Activity, Signal, Settings, and Help while strictly preserving all standing rulings (`AGENTS.md`, `DESIGN.md`, `G-5`, `G-6`, `G-9`, `G-18`, `G-27`, `G-29`, `2026-11-11`, `2026-11-25`, `2026-11-30`, `2026-12-05`).

### Adversarial Screen Review Coverage Audit (`C-01`–`C-12`, `W-01`–`W-12`, `N-01`–`N-06`)
| Source ID | Summary | Status on `cfbf29413` | Target PR |
|---|---|---|---|
| **C-01** | `Coverage → Qualitative` 214 unpaginated passages + raw `**bold**` | Fixed in `fix/pr2b` (`29db7b428`) | **PR 0** (replay) + **PR 4a** (pagination polish) |
| **C-02** | Overview clearance holds vs `CP-5` (`Pass with Remediation`) | Preserved per clearance ruling (`CallRow.tsx:494`) | **PR 1** (hero consolidation per **D-01**) |
| **C-03** | `CP-2A` Downside scenarios & EBITDA break points unreadable across 4 screens | Fixed in `fix/pr2a` (`771ef7247`) | **PR 0** (replay) |
| **C-04** | `Coverage Monitor` & `Screener` drop Net leverage (`2.90x`) & Interest cover (`6.55x`) | Fixed in `fix/pr2b` (`29db7b428`) | **PR 0** (replay) |
| **C-05** | `Coverage Credit Risk`: raw schema keys (`test_date;...`), `Headroom –`, false `24M liquidity` withhold, `1932px` clip | Schema keys fixed in `fix/pr2b`; Headroom + 24M liquidity + clip STILL OPEN | **PR 0** + **PR 4a** |
| **C-06** | `CP-1`: waterfall tspan spacing, Margins %, Debt maturities fit; Capital Structure arithmetic reconciliation; `FY` tab `9M-26 Cash`; `Facility register` clip | Tspan/Margins/Maturity fixed in `fix/pr2a`+`pr4`; Cap Structure reconciliation, gauges period bucket, Facility register clip STILL OPEN (`505 USD` unit preserved per `2026-11-25` ruling) | **PR 0** + **PR 2c** |
| **C-07** | `CP-3C` drops `2031 ($1,505m)` & `2033 ($1,694m)` maturity walls | Fixed in `fix/pr2a` (`771ef7247`) + `fix/pr4` (`446f398f5`) | **PR 0** (replay) |
| **C-08** | `Forecast` / `CP-2G`: 19 unrounded decimals, 30px bold hero, compact years; remaining `CP-2G` decimals/tooltips, `Accessible liquidity` `n.a.`, clipped SVG legend, ISO spans | Basis rounding, hero split, compact years fixed in `fix/pr3`; `CP-2G` grid decimals, `Accessible liquidity` lookup, SVG legend clip, table clip STILL OPEN | **PR 0** + **PR 3** |
| **C-09** | `Overview`: Capital Structure label overlap, Maturity Wall clip, wrong `4.50x` vs `5.50x` primary Covenant Test gauge | Cap Structure spacing & Maturity wrap fixed in `fix/pr3`; primary Covenant Test selection STILL OPEN | **PR 0** + **PR 1** |
| **C-10** | `CP-1A` `Capital allocation` all `– ⚠` + missing `Business description` | STILL OPEN | **PR 2c** |
| **C-11** | `Calendar` 118-year linear axis (`1915–2033`) | Fixed in `fix/pr3` (`3a27af504`) | **PR 0** (replay) + **PR 3** (pagination & **D-06**) |
| **C-12** | `Run Activity`: `context_limit` stop reason; hidden completed runs on `/runs`; stale `Notifications (9)`; `Resume` only on oldest stopped row; blank module assessment status on `/run/<id>` | `context_limit` & `"for it"` fixed in `fix/pr4`; `/runs` list, notifications, `Resume` links, `/run/<id>` module statuses STILL OPEN | **PR 0** + **PR 4b** |
| **W-01** | `Confidence` `0 Insufficient Information` on `CP-1C`/`CP-4`/`CP-5`/`CP-6` | STILL OPEN | **PR 2a** (**D-05**) |
| **W-02** | Internal leaks: `CP-1D` `AB-4`, `Evidence Hub` `htm.jsonl`, `News`/`CP-1A` ISO date spans (`D-1`) | `Evidence Hub` `"HTML (extracted)"` fixed in `fix/pr4`; `.htm.jsonl` filename display, `CP-1D` `AB-4`, ISO spans STILL OPEN | **PR 0** + **PR 2c** + **PR 3** + **PR 4a** |
| **W-03** | Table horizontal clipping at `1440px` across 6 screens (`Library`, `Credit Risk`, `CP-1`, `CP-2E`, `CP-2G`, `CP-4`) | STILL OPEN | **PR 2c** + **PR 3** + **PR 4a** |
| **W-04** | `CP-2` `Credit effect – ⚠`, empty `Outlook` `Downside`/`Management levers`, crowded `Transmission` DAG | STILL OPEN | **PR 2c** |
| **W-05** | `CP-2D` `Cash runway` bare `– ⚠` & unformatted bridge integers | Fixed in `fix/pr4` (`1627eb255`) | **PR 0** (replay) |
| **W-06** | `Coverage Charts & Compare`: 3-dp (`1.460`), omits `Q3-26`, oversized cohort note, 2-point line, native `<select multiple>` | STILL OPEN | **PR 4a** |
| **W-07** | `Start Run`: Credit Agreement / 2033 Indenture classifier, clipped Review modal, `Turns per module = 32` default | STILL OPEN | **PR 4b** (+ **D-08**) |
| **W-08** | `Trace Drawer`: duplicate `Period/Value/Unit` & dead `"No source passage was recorded"` on calculated ratios | STILL OPEN | **PR 1** |
| **W-09** | `CP-3` `⚠ 101` / `⚠ 14` per-row warning spam for one missing-quotes gap | STILL OPEN | **PR 2c** |
| **W-10** | `Evidence` duplicate guarantor gap in top 5 + raw `FY2023`/`Dated ...` headers | STILL OPEN | **PR 3** |
| **W-11** | `CP-2E` `Hedge dates` & `CP-0` timeline label collisions | STILL OPEN | **PR 2c** |
| **W-12** | Monolithic `data.js` / `view.json` payload scaling risk | Architecture note (out of current PR stack; follow-up RFC) | Tracked as known limitation |
| **N-01–N-06** | Grammar (`1 issuer` / `"for it"`), News search refusal wording, Deliverables metadata/scale, Changes dead CTA, `CP-1B` dividers/`%` YoY, `CP-1C` `n=1` 2-dot directional compare, Signal empty chips, `CP-NEWS` cross-link | `"1 issuer"` + `"for it"` fixed in `fix/pr2b`+`pr4`; rest STILL OPEN | **PR 0** + **PR 2c** + **PR 3** + **PR 4b** |

---

## 2. Explicit Owner Decisions (Confirmed on Approval Card Before Dispatch)

| Decision ID | Topic | Recommended Choice | Alternative |
|---|---|---|---|
| **D-01** | `Overview` hero disclaimers (`CallRow.tsx`, `C-02` / Impeccable P1 #3) | Consolidate `Decisions` / `ClearanceTile` / `ChangesTile` copy into a compact `"Scope & history"` status treatment (keeping `lg:col-span-8` Call tile + `lg:col-span-4` right card, exact accessible region names, `DECISION_MODULES` holds, and links to Modules/Changes/Evidence; updating `callRows.test.tsx` / `callRow.review.test.tsx`) | Keep existing 4 separate notices in `CallRow` untouched |
| **D-02** | Cross-app scope (**PR 4a** Coverage + Library/Evidence Hub, **PR 4b** Start Run + Run Activity + Signal + Settings + Help) | Approve full stacked sequence (**PR 0 → PR 1 → PR 2a → PR 2b → PR 2c → PR 3 → PR 4a → PR 4b**, every PR ≤ 800 changed lines) | Stop after **PR 3** (Report/Overview/Modules/News/Forecast/Calendar/Evidence only; omit PR 4a/4b) |
| **D-03** | Duplicate `Report · Forecast` vs `CP-2G` & `Report · News` vs `CP-NEWS` | Keep all module routes (`AGENTS.md` completion contract); add `Net leverage by case` parity to `CP-2G` and canonical cross-links between `#forecast`/`#news` and their module pages | Strip duplicate body on `CP-2G`/`CP-NEWS` to summary + redirect |
| **D-04** | Global left rail (`CleanShell`, `G-18`) | Keep existing `G-18` hover-expand + `Pin navigation` rail as built (`CleanShell.test.tsx:73`; add missing icon tooltips only) | Default rail expanded at `>= 1280 px` |
| **D-05** | `Confidence` `0 Insufficient Information` (`ConfidenceGauge.tsx` shared by `Confidence.tsx` & `CallRow.tsx:482`, `G-9` / `W-01`) | Implement inside `ConfidenceGauge.tsx` as a compact neutral pill `"0 · Insufficient Information"` (preserving `role="meter"`, `aria-valuenow="0"`, `aria-valuemin="0"`, `aria-valuemax="100"`, `[data-gauge]`, exact written `"0"`, written band, and Trace fidelity under `G-9` & `AGENTS.md` missing-vs-zero while removing the distracting empty radial arc) consistently on Modules and Overview | Hide numeric `"0"` behind an `"Unscored"` pill (explicit `G-9` amendment) OR keep radial arc as-is |
| **D-06** | `Calendar` `Hide routine filing signatures` default (`ReportLibrary.tsx:369`, `E-RP-03`) | Amend `E-RP-03` so `Hide routine filing signatures` defaults **ON** (`true`) on initial open (cutting `Calendar` from `6,791 px`), still toggleable and session-remembered | Keep `E-RP-03` default unchecked (`false`) and only paginate rows |
| **D-07** | Pre-flight replay of verified `8af1f6ce` stack (`36c44d80d..fe4683377`, 12 commits across 5 branches, 0 file overlap with `36c44d80d..cfbf29413`) | Replay all 5 verified branches (`fix/pr1-live-blockers` through `fix/pr4-engine-ux`) cleanly onto `cfbf29413` first as **PR 0** (re-running PR #586 regression & full affected gates on `cfbf29413` tip) before PR 1 | Replay UI/report branches only (`fix/pr2a..pr4`, skipping `fix/pr1-live-blockers` Copilot/engine commits) OR skip replay entirely |
| **D-08** | `Start run` default `Turns per module` (`W-07`, `src/deploy_workflow/inbox/runs.py:36` + frontend + `requests.golden/*.golden`) | Keep `DEFAULT_MAX_TURNS = 32` unchanged in PR 4b (avoiding cross-stack `runs.py:36` + 10+ `requests.golden/*.golden` + `ReviewStep.cost.audit.test.tsx` / `CustomRun.test.tsx` churn; analysts can adjust turns in Advanced) | Raise both `runs.py:36` and frontend default from `32` to `48` together with all `requests.golden/*.golden`, `ReviewStep.cost.audit.test.tsx`, `CustomRun.test.tsx`, and `tests/test_run_start*` updates |

---

## 3. Prior-Art & Component Source Record

- **GitHub Prior-Art Check (2026-12-08):** Audited `EricMG13/credit-os2` primitives, all 32 `EricMG13` repos (`gh search repos --owner EricMG13 --limit 20`, `gh search code --owner EricMG13 "PipelineRow OR OverviewPassage OR LedBody"` → 0 outside repo), and public GitHub (`gh search repos "react expandable card narrative OR collapsible prose clamp"` and `"react tailwind bento card expandable"` → 0 matches). **Decision:** Reuse/adapt repo primitives (`Tile`, `Bento`, `ProseTimeline`, `TraceControl`, `PublishedSource`, `StatusBadge`, `moduleBottomLines`, `byStage`, `ClampedText` pattern) and replay verified local `8af1f6ce` commits (**D-07**); **zero new dependencies**.
- **Approved Component Sources (`DESIGN.md` / `GEMINI.md`):** Live pages verified on `shadcnblocks.com` and `untitledui.com/react/components` (vendored under `web/src/components/`); HyperUI `ProseTimeline` already in `web/src/components/kit/ProseTimeline.tsx`. Light/Dark/Dim semantic CSS tokens only (`web/src/styles/theme.css`).

---

## 4. Core Shared Narrative Architecture (PR 1 — Slice 1)

### 4.1 `narrativeModel.ts` (`web/src/pages/connected/report/narrativeModel.ts`)

#### A. `splitClaim(rawBody: string, explicitLead?: string | null): ClaimSplit`
Pure, deterministic partitioning; **zero rewriting, zero dropped words/numbers**; length thresholds measured on `plainText(...)`:
1. **Explicit `Lead:` (`source: "lead"`):** `explicitLead?.trim()` non-empty → `{ headline: explicitLead.trim(), body: rawBody.trim(), source: "lead" }`.
2. **Opening Markdown bold clause (`source: "bold"`):** Match `^\*\*((?:(?!\*\*).)+)\*\*(\s*[:—–-]\s*|\s+)(\S[\s\S]*)$` (handles spaced separators AND unspaced em-dashes like `**Net leverage**—rose in FY25`):
   - `span = match[1].trim()`, `sep = match[2].trim()`, `rest = match[3].trim()`.
   - Preserve external punctuation (`:` / `—` / `–` / `-`) verbatim on `headline` when present and not already ending `span`.
   - Promote only when `plainText(span).length >= 6 && plainText(span).length <= 180 && plainText(rest).length > 0`.
3. **Multi-sentence plain paragraph (`source: "sentence"`):** Scan `trimmed = rawBody.trim()` tracking parenthesis depth (`depth`) AND bold-span state (`inBold`, toggling on every `**` so Step 3 never splits mid-bold):
   - Candidate break at `i` when `depth === 0 && !inBold`, `trimmed[i]` is `.`, `!`, or `?`, optionally followed by closing quotes/parens `["'”’)]*`, followed by `\s+`, followed by `[A-Z0-9"“‘(\[$£€¥*]`.
   - When `trimmed[i] === "."`, extract full dotted token immediately before `i` via `/([A-Za-z](?:\.[A-Za-z])*|[A-Za-z]+)$/` and skip breaking on abbreviations (`u.s`, `u.k`, `e.u`, `s.a`, `n.v`, `b.v`, `a.g`, `p.l.c`, `plc`, `inc`, `ltd`, `corp`, `co`, `l.p`, `llc`, `vs`, `approx`, `est`, `e.g`, `i.e`, `cf`, `no`, `sr`, `jr`, `mr`, `mrs`, `ms`, `dr`, `st`, `jan`, `feb`, `mar`, `apr`, `aug`, `sep`, `sept`, `oct`, `nov`, `dec`, `pp`, `p`, `cl`, `sec`, `fig`, `fy`, `q`, `vol`, `al`, `etc`, `bps`, `mn`, `bn`, `mgmt`, `adj`, `incl`, `excl`) and single-letter initials `(?:^|[\s.(])[A-Za-z]$`.
   - First valid break with `plainText(headline).length <= 220` and `plainText(body).length >= 15`. Normalized-whitespace verbatim invariant: `${headline} ${body}` === `rawBody.trim().replace(/\s+/g, " ")`.
4. **Fallback (`source: "plain"`):** `{ headline: null, body: trimmed, source: "plain" }`.

*(12 hand-written answer-key cases unchanged from Revision 3 — tested in controller-owned `narrativeModel.answerKey.test.ts`.)*

#### B. `moduleNarrative`, `moduleCommentary`, `moduleNeedsNarrativeGap`
- `DATA_MODULES_WITHOUT_FINDINGS = new Set(["CP-0", "CP-PARSE", "CP-1C"])` (matches `moduleFrameModel.ts:26`, preserving `CP-1` 11-gap `answerKey.U.test.tsx`).
- `moduleNarrative(entry, pathway)` returns `{ keyFindings, counterSections, sectionLines, inlineTableLines }` (empty on `parseError` / `drawsNothing`), covering all modules whenever written.
- `moduleCommentary(entry, consumedSectionLines, pathway)` collects remaining `role === "finding" || role === "passage"` prose sections (excluding `Bottom line`, `Limitations`, `Confidence inputs`, `heldInEvidence`, `role === "drawing"`, and `consumedSectionLines`). For `CP-2A` specifically (`entry.output.module === "CP-2A"`), `Modules.tsx` renders any unconsumed prose-only `frame.drawingGaps` via `DrawingGapTile` and adds their section lines to `usedSections` (preserving `Modules.order.test.tsx:283,308` without creating a false unfilled-slot gap row).
- `moduleNeedsNarrativeGap(entry)` returns `true` iff `!DATA_MODULES_WITHOUT_FINDINGS.has(entry.output.module) && !entry.output.parseError` and Tier 1 has neither `keyFindings` nor `counterSections`.

### 4.2 `ShapedNarrative.tsx`, `CommentaryGrid.tsx` & `clean-sheet.css`
- Reference-first Evidence boundary (`containsReference(body)` BEFORE `splitClaim`; sanitize explicit `lead` via `readableWords`; never display cited headline/body).
- 3-line/2-line visual clamp guardrail (`useLayoutEffect` + `ResizeObserver`, jsdom fallback `220`/`150` plain chars, inline `More`/`Less` with `aria-expanded`, `min-h-8`).
- `clean-sheet.css`: add `.cs-narrative-body` after line 122 (`color: var(--cs-ink-secondary); max-inline-size: 68ch; line-height: var(--cs-body-leading); text-wrap: pretty;`), `text-wrap: pretty` on `.reading-copy, p.text-body`, and `text-wrap: balance` on `.cs-root :is(h3, h4)`.
- `CommentaryGrid.tsx`: Tier 2 2-col Bento preview cards expanding in place via `ProseTimeline` with per-paragraph `<HeldTrace>` (G-5 empty rule returns `null`).

---

## 5. Stacked PR Design (Every PR Strictly ≤ 800 Changed Lines)

- **PR 0 (Base Replay, per D-07):** Cherry-pick verified `8af1f6ce` branches onto `cfbf29413` (`fix/pr1-live-blockers`, `fix/pr2a-report-parsers`, `fix/pr2b-coverage-workbench`, `fix/pr3-charts-forecast`, `fix/pr4-engine-ux` — 0 file overlap with `36c44d80d..cfbf29413`), run gates on `cfbf29413` tip.
- **PR 1 (Narrative Core + Overview + TraceDrawer — Slices 1–2):** `DESIGN.md`, `clean-sheet.css`, `narrativeModel.ts`, `ShapedNarrative.tsx`, `CommentaryGrid.tsx`; retire `drawnFigures.ts`; `reportView.ts` (`moduleBottomLines` adds `lead` + `markdown`), `OverviewPassage.tsx`, `CallRow.tsx` (+ **D-01**), `JudgementRow.tsx`, `ModuleViewsRow.tsx` + `ReportLibrary.tsx` (`view={judgementView}`); `StressRow.tsx` `useId()`; `DatesRow.tsx` dedup; **Adversarial C-09** (`creditGaugeData.ts:91-149` `overviewCovenant()`): filter to `ordinaryMaintenance` first when at least one maintenance-labelled test exists, otherwise fall back to non-incurrence / all `tests` (fixing `5.50x` vs `4.50x` while preserving single-row `"Net leverage"` `5.00x`/`4.20x` in `tiles.answerKey.test.tsx:44-52`); **Adversarial W-08** `TraceDrawer` remove duplicate `Period/Value/Unit` & link upstream source rows on calculated figures while keeping Coverage Workbench `operands` / `ExactFraction` display untouched.
- **PR 2a (Shared Module Frame + `BentoGrid` / `Confidence` — Slice 3):** `ReportContent.tsx`, `ModuleFrame.tsx`, `leads/kit/slotContent.tsx`, `leads/parts.tsx`, `Bento.tsx:16` `items-start`, `ConfidenceGauge.tsx` (shared by `Confidence.tsx` + `CallRow.tsx:482`) per **D-05**. Standalone green.
- **PR 2b (Atomic `Modules.tsx` Switch-Over + 17-Lead Cleanup — Slice 4):** Tier 1 `ModuleNarrativeBand` + Tier 2 `CommentaryGrid` in `Modules.tsx`, `CP-2A` `frame.drawingGaps` `DrawingGapTile` routing in `Modules.tsx` (lines added to `usedSections`), `moduleRecordsModel.ts` / `ModuleRecords.tsx` `inlineTableLines` + `notes: []` dedup, `moduleSlotRows.ts` gap parity (keeping `answerKey.U.test.tsx` untouched), 16-lead + `cp2a.tsx` `findings` slot removal, `Modules.narrative.answerKey.test.tsx`.
- **PR 2c-1 (Financial & Business Modules — Slice 5a):** `CP-1` `CashLadder` (keep `G-29` paired periods open, tab 3rd+ periods, collapse repeated gap lines), `CapitalStructureView` (reconcile finance leases/deferred costs without guessing units + fix `Facility register` sticky/scroll clipping), `CP-1` Credit gauges period-kind routing (`9M` out of `FY`, pick richest period kind first — `C-06`); `CP-1A` `Capital allocation` & `CompanyProfile` `Business description` bindings (`C-10`); `CP-1B` period-group dividers & stated YoY `%`; `CP-1C` `n = 1 · directional only (no cohort range)` 2-dot comparison reading strictly from stated numeric `CP-1C` table columns (`Issuer` + stated single peer value — zero prose extraction, zero cohort statistics below `n >= 3`); `CP-1D` add-back display polish keeping Trace verbatim + clean all-`–` leverage tabs.
- **PR 2c-2 (Credit, Structure & Rail Modules — Slice 5b):** `CP-2` `Ranked strengths and weaknesses` `Credit effect` parser, `Outlook` `Downside`/`Management levers` matchers, `Transmission` DAG readability (`W-04`); `CP-2A` `"14.2%"` nowrap & `"Cover"` dedup; `CP-2E` unclip `Hedge terms` scroll & prevent `Hedge dates` / `As of` overlap (`W-11`); `CP-3` compact quote-empty `InstrumentMatrix` rows (preserving `ViewChips`/`Why`) & collapse single-root-cause missing-quote warning spam (`W-09`); `CP-4` unclip `Structure` scroll & `pb-3` bottom padding; `Modules` sticky rail Stage `05` visibility & `CP-0` timeline label wrap.
- **PR 3 (Report Tabs — Slice 6):** **P0** `News.tsx:529-530` 324 px collision + `D-1` ISO span formatting + unconfigured-search wording; `Forecast.tsx` & `CP-2G` grid promotion (`Forecast.layout.test.tsx`), padded gap badges, `max-w-prose`, top legend, `D-18` remaining decimal formatting (exact in Trace), `Accessible liquidity` lookup fix, unclipped SVG legend & `CP-2G` scroll (`C-08`), **D-03**; `Calendar.tsx` pagination + timeline labels + **D-06**; `Evidence` deduplicate top-5 `Highest gaps` & tidy non-value display headers (`W-10`, strictly preserving exact written values on Evidence per `2026-11-11`); `Changes.tsx` hide/disable dead comparison CTA on first run; `Deliverables` metadata/scale caption; `ReportLibrary.tsx` `Run progress` pill.
- **PR 4a (Coverage + Library/Evidence Hub — Slice 7a, per D-02):** Coverage `h1 -> h2` (`MonitorKpiRow:91`, `WorkbenchBentoCard:84`, `CoverageWorkbench:99`, `QualitativeLens:63,185`); Credit Risk (`C-05`): fix frontend `Headroom` binding for valid stated numeric `CP-4` headroom (keeping `test_coverage_risk_extractors.py` `"20 trailing" -> None` AND `risk_extractors.py:420-421` `12/31` annual-schedule `24M liquidity` guard strictly untouched per `2026-12-05` §1.4; fix `24M liquidity` only for genuine matching `12/31` or dated non-annual schedules), caveat popover/scroll, `1932px` scroll affordance; Charts & Compare `D-18` 2-dp formatting, `Q3-26`/LTM inclusion, 2-point delta card, styled comboboxes, quiet cohort note (`W-06`); Monitor compact empty cards & hide 20 zeroed rating rows; Qualitative pagination polish; Library `Interest cover` scroll affordance + inline row behavior + `[R][F][C][M][S]` tooltips; Evidence Hub `.htm.jsonl` display keeping exact filename in trace/tooltip.
- **PR 4b (Operations & Support — Slice 7b, per D-02):** `layout.tsx:8` `field` placeholder contrast `>= 4.5:1`; Start Run (`IntakePanels:154` + `intake.ts:450` `"Copilot"` cleanup, Step-2 cap label, disabled `Inspect documents` hint, Credit Agreement / 2033 Indenture classifier fix, Review modal scroll, **D-08** `W-07`); Run Activity (`C-12`: show completed runs on `/runs`, clear stale notifications, inline `Resume` on all eligible stopped runs strictly preserving `runReaderGate` role checks, real module assessment statuses on `/run/<id>`, node state differentiation, flatten inner borders, `max-w-prose` + count parity); Signal (collapse 18 empty filter chips, remove duplicate inner Settings sidebar, unify role); Settings (local-mode copy); Help (search filter, credit/app glossary, local auto-sign-in guidance).

---

## 6. Independent Acceptance Examples & Real-Browser Proof

Verified per PR by automated Vitest/Pytest answer keys AND in real Chrome (`browser` subagent, `Model: "flash"`) on built `web/dist` at **1440 px, 1280 px, and 1024 px** across **Light, Dark, and Dim** themes using synthetic proof (`drive-synthetic-run.cjs` / `connected-proof.mjs`), retained replay fixtures (`cp2_tdg_replay.md`, realistic prose fixtures for `CP-1B`/`CP-1C`/`CP-1D`/`CP-3D`, `cp3d_tdg_replay.md` safely `Not assessable`), and live read-only ALSN verification (`20261208-001144-01`), together with `node docs/design/preview/check-render.cjs --widths 1440,1280,1024`, `impeccable detect --json --viewport 1440x960`, and an Impeccable visual critique on rendered candidate states.

## 7. Known Limitations & Parked Follow-Ups

- `W-12` (monolithic `data.js` / `view.json` lazy-loading architecture for 20+ issuer books) and `L1`–`L8` non-blocking Low notes from `remediation-verification.md` are tracked as follow-ups outside this stack unless explicitly added.
- No analytical prompt edits and no paid LLM provider runs.
- `Not verified` at spec stage: full offline gates, live Chrome rendering, `check-render.cjs`, and `impeccable detect` will run per PR after owner approval.
