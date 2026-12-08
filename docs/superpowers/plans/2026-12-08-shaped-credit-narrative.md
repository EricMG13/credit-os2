# Shaped Credit Narrative, Impeccable & Adversarial Remediation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `subagent-driven-development` with fresh `mx-feature` (`Model: "pro"`) implementers per slice and fresh `mx-precise` (`Model: "pro"`, read-only) reviewers after each slice. Controller-owned answer keys (`*.answerKey.test.*`, `notation.contract.test.ts`, `designDoc.contract.test.ts`) are updated ONLY by the coordinator before slice dispatch — implementers NEVER edit them.

- **Goal:** Deliver (1) clean pre-flight replay of verified `8af1f6ce` live-remediation branches (**PR 0**, per **D-07**), (2) claim-first shaped credit narrative across **Overview** and **all 21 Module pages** (**PR 1, PR 2a, PR 2b**), and (3) all remaining P0–P2 Impeccable (`2026-12-08T06-28-11Z__127-0-0-1.md`, **18 / 40**) and Adversarial Screen Review (`adversarial-screen-review.md`, **12 CRITICAL / 12 Warnings / 6 Notes**) defects (**PR 2c-1, PR 2c-2, PR 3, PR 4a, PR 4b**) in focused stacked PRs (`<= 800` changed lines each).
- **Base SHA:** `cfbf29413460dbdbe39552ffe9917fb7543dc2a2` (`origin/main`) on branch `restore_credit_narrative`
- **Spec:** [docs/superpowers/specs/2026-12-08-shaped-credit-narrative.md](../specs/2026-12-08-shaped-credit-narrative.md)
- **Ruling:** [docs/rulings/2026-12-08-shaped-credit-narrative.md](../../rulings/2026-12-08-shaped-credit-narrative.md)

---

## Global Constraints & Coordinator Protocol

1. **Gemini Model Matrix (`GEMINI.md` — unmetered subscription):**
   - Coordinator: Gemini 4 Neon @ high (`client: "gemini"`, `unmetered: true`)
   - `mx-scaffold` (`Model: "flash"`): mechanical configs/fixtures if needed
   - `mx-feature` (`Model: "pro"`): slice implementation & fixes (≤ 2 substantive High/Medium fix rounds; 3rd round → `mx-autonomous` (`Model: "inherit"`) root-cause plan → fresh `mx-feature`; no 4th round — escalate to owner)
   - `mx-precise` (`Model: "pro"`, read-only): per-slice task reviewer (spec compliance, then code quality)
   - `mx-advisor` (`Model: "inherit"`, read-only): pre-dispatch plan critique
   - `mx-architect` (`Model: "inherit"`, read-only): whole-branch `adversarial-reviewer` pre-merge review (H=0, M=0 passes)
   - `browser` (`Model: "flash"`): real-browser acceptance proof on candidate `web/dist`
2. **Coordinator Ledger, Briefs & Agent Sync (`GEMINI.md`, `2026-11-27-dev-coordinator.md`):**
   - Shared ledger DB: `/Users/ericguei/Documents/credit-os-connected/.superpowers/dev.sqlite`.
   - Step briefs written by coordinator in `.superpowers/sdd/2026-12-08-shaped-credit-narrative/` (gitignored, never committed).
   - Agent mirror check before dispatch: `diff -rq -x 'cavecrew-*' ~/.gemini/config/agents .agents/agents` (exit 0).
   - Approval card binds exact `SHOWN_SPEC_SHA256`, `SHOWN_PLAN_SHA256`, `SHOWN_BASE_SHA`, dispatch policy digest, wall-clock deadline, per-attempt timeout, max parallel workers (`<= 4`), `xloop: yes/no`, owner decisions **D-01–D-08**, and owner merge authority. After explicit owner approval: `approve`, then `launch` / `settle` / `accept` per attempt.
3. **Controller-Owned Answer Keys (NEVER edited by implementers):**
   - **Preserved untouched:** `answerKey.U.test.tsx` (`CP-1` 11 gaps), `answerKey.G29.test.tsx` (`CP-1` paired `FY24`/`FY23` cash conversion), `Bento.answerKey.test.tsx`, `securityMatrix.answerKey.test.tsx`, `Confidence.answerKey.test.tsx` & `Confidence.recovery.test.tsx` (under recommended **D-05**), `designDoc.contract.test.ts`, `Forecast.recovery.test.tsx:565-566`, `RuntimeMetadata.test.tsx:92`, `test_coverage_risk_extractors.py`.
   - **Re-keyed ONLY by coordinator before dispatch (citing `docs/rulings/2026-12-08-shaped-credit-narrative.md`):**
     - Before Slice 2: `web/src/utils/notation.contract.test.ts` (remove line 54 `drawnFigures.ts`), `web/src/pages/connected/report/overview/disclosureCue.answerKey.test.tsx`.
     - Before Slice 3: `web/src/pages/connected/report/answerKey.I2.test.tsx`, `leadlessProse.answerKey.test.tsx`, `ModuleFrame.findingsO20.answerKey.test.tsx`, `ModuleFrame.findings.answerKey.test.tsx`.
   - **Created ONLY by coordinator before dispatch:** `narrativeModel.answerKey.test.ts` (Slice 1), `ModuleViewsRow.answerKey.test.tsx` (Slice 2), `Modules.narrative.answerKey.test.tsx` (Slice 4).
4. **PR Cap & Hygiene:**
   - Every PR strictly targets **`<= 800` changed lines** (excluding lockfiles).
   - Zero stubs/fakes; zero undocumented catch-alls; zero new dependencies; cap test loops `<= 1,000`; quote globs in zsh; every subagent report ends with `Not verified:`.
   - **Merges happen ONLY on explicit owner instruction.**

---

## Stacked PR & Delivery Slice Map

| PR | Slice | Scope | Target Lines | Dependencies |
|---|---|---|---|---|
| **PR 0** *(D-07)* | **Slice 0** | Clean replay of verified `8af1f6ce` stack (`36c44d80d..fe4683377` — 0 file overlap with `36c44d80d..cfbf29413`): `fix/pr1-live-blockers`, `fix/pr2a-report-parsers`, `fix/pr2b-coverage-workbench`, `fix/pr3-charts-forecast`, `fix/pr4-engine-ux`, re-verified on `cfbf29413` | 5 existing PRs (`<= 797` each) | Base `cfbf29413` |
| **PR 1** | **Slices 1–2** | `DESIGN.md` + `clean-sheet.css` + Shared Narrative (`narrativeModel`, `ShapedNarrative`, `CommentaryGrid`) + Overview (`OverviewPassage`, `CallRow` + **D-01**, `JudgementRow`, `ModuleViewsRow`, `ReportLibrary`, `reportView`, retire `drawnFigures`) + Overview/Trace Impeccable & Adversarial (`StressRow` `useId`, `DatesRow` dedup, **C-09** primary maintenance covenant `5.50x`, **W-08** `TraceDrawer` dedup + upstream links) | ~750 | PR 0 (or `cfbf29413`) |
| **PR 2a** | **Slice 3** | Shared Module Frame (`ReportContent`, `ModuleFrame`, `leads/kit/slotContent`, `leads/parts`) + `Bento.tsx` `items-start` + `Confidence` (**D-05** / `W-01`) — 100% standalone green | ~520 | PR 1 |
| **PR 2b** | **Slice 4** | Atomic `Modules.tsx` Tier 1/Tier 2 switch-over + `CP-2A` drawing-prose routing + `moduleRecordsModel.ts` / `ModuleRecords.tsx` note & `inlineTableLines` dedup + `moduleSlotRows.ts` gap parity (`answerKey.U` intact) + 16-lead + `cp2a.tsx` `findings` slot removal + `Modules.narrative.answerKey.test.tsx` | ~680 | PR 2a |
| **PR 2c-1** | **Slice 5a** | Financial & Business Module Impeccable + Adversarial: `CP-1` `CashLadder` (`G-29` paired open + 3rd+ tabs + shared gap banner), `CapitalStructureView` (reconciliation lines + `Facility register` clip fix), `CP-1` Credit gauges period bucket (`C-06`); `CP-1A` `Capital allocation` & `Business description` (`C-10`); `CP-1B` dividers + stated YoY `%`; `CP-1C` `n = 1` 2-dot directional compare; `CP-1D` add-back display polish + clean all-`–` leverage tabs (`W-02`) | ~620 | PR 2b |
| **PR 2c-2** | **Slice 5b** | Credit, Structure & Rail Module Impeccable + Adversarial: `CP-2` `Credit effect` parser, `Outlook` `Downside`/`Management levers`, `Transmission` DAG readability (`W-04`); `CP-2A` `"14.2%"` nowrap & `"Cover"` dedup; `CP-2E` unclip `Hedge terms` & prevent `Hedge dates` collision (`W-11`); `CP-3` compact quote-empty `InstrumentMatrix` (keeping `ViewChips`/`Why`) + collapse single-root-cause warning spam (`W-09`); `CP-4` `Structure` scroll & `pb-3`; `Modules` Stage `05` rail scroll & `CP-0` timeline wrap | ~580 | PR 2c-1 |
| **PR 3** | **Slice 6** | Report Tabs Impeccable + Adversarial: **P0** `News.tsx:529-530` 324 px collision + `D-1` ISO spans + clear search refusal copy; `Forecast.tsx` & `CP-2G` grid promotion (`Forecast.layout.test.tsx`), padded gap badges, `max-w-prose`, top legend, `D-18` remaining decimals, `Accessible liquidity` lookup, unclipped SVG legend & `CP-2G` scroll (`C-08`), **D-03**; `Calendar.tsx` pagination + timeline labels + **D-06**; `Evidence` deduplicate top-5 gaps & `D-1` headers (`W-10`); `Changes` disable/hide dead CTA on first run; `Deliverables` metadata/scale; `Run progress` pill | ~650 | PR 2c-2 |
| **PR 4a** *(D-02)* | **Slice 7a** | Coverage & Library/Evidence Hub Impeccable + Adversarial: Coverage `h1 -> h2` (`MonitorKpiRow`, `WorkbenchBentoCard`, `CoverageWorkbench:99`, `QualitativeLens`); Credit Risk `Headroom` binding + `24M liquidity` matching-date fix + caveat popover/scroll + `1932px` scroll affordance (`C-05`); Charts & Compare `D-18` 2-dp, `Q3-26`/LTM, 2-point delta card, styled comboboxes, quiet cohort note (`W-06`); Monitor compact/hide 20 zeroed rows; Qualitative pagination polish; Library `Interest cover` scroll affordance + inline row behavior + `[R][F][C][M][S]` tooltips; Evidence Hub `.htm.jsonl` display keeping exact filename in trace/tooltip | ~680 | PR 3 |
| **PR 4b** *(D-02)* | **Slice 7b** | Operations & Support Impeccable + Adversarial: `layout.tsx:8` placeholder contrast `>= 4.5:1`; Start Run (`IntakePanels:154` + `intake.ts:450` `"Copilot"` cleanup, Step-2 cap label, disabled `Inspect documents` hint, Credit Agreement / 2033 Indenture classifier fix, Review modal scroll, **D-08** `W-07`); Run Activity (`C-12`: show completed runs on `/runs`, clear stale notifications, inline `Resume` on all eligible stopped runs, real module assessment statuses on `/run/<id>`, node state differentiation, flatten borders, `max-w-prose` + count parity); Signal (collapse 18 empty chips, remove duplicate sidebar, unify role); Settings (local-mode copy); Help (search + glossary) | ~680 | PR 4a |

---

## PR 0 — Slice 0: Clean Replay of Verified `8af1f6ce` Remediation Stack *(Per D-07)*

- [ ] **0.1 Pre-flight & cherry-pick:** Replay verified commits `36c44d80d..fe4683377` (12 commits grouped cleanly by the 5 verified branches `fix/pr1-live-blockers` through `fix/pr4-engine-ux`, or `fix/pr2a..pr4` per **D-07**; verified 0 file overlap with `36c44d80d..cfbf29413`) onto `cfbf29413`, preserving separate PR branch tips (`<= 797` lines each) and keeping `VERIFICATION.md < 1,000` lines.
- [ ] **0.2 Re-verify on `cfbf29413` tip (incl. merged PR #586 checks):** Run affected Python pytest (`tests/test_prose_checks.py`, `tests/test_handoff_transport.py`, `tests/model/test_copilot_adapter.py`, `tests/test_coverage_statements.py`, `tests/test_cpos_cp1_check.py`, `tests/test_react_run_activity.py`, `tests/test_cost_visibility_gate.py`, `tests/test_react_frontend.py`, `tests/quality_loop/test_harness.py`, `tests/test_repo_rules.py`), `uv run python tools/quality_gate.py --base origin/main`, and web static gates + targeted Vitest on replayed files.

---

## PR 1 — Slices 1–2: Narrative Core, Overview Narrative, `C-09` Covenant Selection & `W-08` TraceDrawer

- [ ] **1.1 Coordinator writes `narrativeModel.answerKey.test.ts` (all 12 `splitClaim` cases + `moduleNarrative`/`moduleCommentary`/`moduleNeedsNarrativeGap`), updates `notation.contract.test.ts` (line 54) & `disclosureCue.answerKey.test.tsx`, and creates `ModuleViewsRow.answerKey.test.tsx`.**
- [ ] **1.2 Slice 1 (`mx-feature`, `Model: "pro"`):** Update `DESIGN.md` & `clean-sheet.css` (`.cs-narrative-body`, `text-wrap: pretty`/`balance`), build `narrativeModel.ts`, `ShapedNarrative.tsx` (reference-first check before `splitClaim`, `ResizeObserver` + jsdom clamp), `CommentaryGrid.tsx`, and unit tests. Review with `mx-precise`.
- [ ] **1.3 Slice 2 (`mx-feature`, `Model: "pro"`):** Extend `reportView.ts` (`moduleBottomLines` `lead` + `markdown`), retire `drawnFigures.ts`, refactor `OverviewPassage.tsx`, `CallRow.tsx` (+ **D-01**), `JudgementRow.tsx`, add `ModuleViewsRow.tsx` wired in `ReportLibrary.tsx` (`view={judgementView}`); fix `StressRow.tsx` `useId()` & `DatesRow.tsx` dedup; fix **C-09** in `creditGaugeData.ts:91-149` (`overviewCovenant()` prefers `ordinaryMaintenance` when >= 1 maintenance-labelled test exists, else falls back to non-incurrence / all `tests`, keeping `tiles.answerKey.test.tsx:44-52` green); fix **W-08** `TraceDrawer` duplicate `Period/Value/Unit` & upstream source links for calculated ratios without altering Coverage Workbench `operands` / `ExactFraction` display. Update affected tests and review with `mx-precise`.
- [ ] **1.4 PR 1 Gate:** `npm --prefix web exec vitest run src/styles/ src/utils/notation.contract.test.ts src/pages/connected/reportView.test.ts src/pages/connected/report/overview/ src/pages/connected/ReportLibrary src/pages/library/parts/TraceDrawer src/pages/connected/workbench/` + `lint` + `format:check` + `typecheck` + `unused` + `duplication`.

---

## PR 2a — Slice 3: Shared Module Frame, `BentoGrid` & `Confidence` Hardening (Standalone Green)

- [ ] **3.1 Coordinator updates controller answer keys:** `answerKey.I2.test.tsx`, `leadlessProse.answerKey.test.tsx`, `ModuleFrame.findingsO20.answerKey.test.tsx`, `ModuleFrame.findings.answerKey.test.tsx` (keeping `Bento.answerKey.test.tsx`, `Confidence.answerKey.test.tsx`, `Confidence.recovery.test.tsx` untouched under recommended **D-05**).
- [ ] **3.2 Implementer (`mx-feature`, `Model: "pro"`):** Update `ReportContent.tsx` (`FindingParagraph`), `ModuleFrame.tsx` (open `BottomLineText`, retire `LedParagraph`/`ledBottomLine`/`<details>Read on</details>`, `LeadFindings`, `ModuleParagraph`, `ModuleNarrativeBand`, `ANCHOR.commentary`), `leads/kit/slotContent.tsx`, `leads/parts.tsx`, `Bento.tsx:16` (`items-start`), `ConfidenceGauge.tsx` (**D-05** shared by `Confidence.tsx` & `CallRow.tsx:482`, preserving `role="meter"`, `aria-valuenow="0"`, `aria-valuemin="0"`, `aria-valuemax="100"`, `[data-gauge]`). Update affected unit tests (`ModuleFrame.leadLess/leadList`, `ReportContent.moduleLead`, `Modules.review.test.tsx`, `Modules.test.tsx`, `slotContent`, `cp2g`, `cpdr`, `validation.page`, `leadlessProse`).
- [ ] **3.3 PR 2a Gate & `mx-precise` Review:** Run Vitest on `Bento.answerKey`, `ReportContent.moduleLead`, `Confidence.answerKey`, `Confidence.recovery`, `ModuleFrame*`, `Modules.review`, `Modules.test`, `answerKey.I2`, `leadlessProse.answerKey`, `slotContent` + `lint` + `format:check` + `typecheck`.

---

## PR 2b — Slice 4: Atomic `Modules.tsx` Switch-Over & 17-Lead Cleanup

- [ ] **4.1 Coordinator creates `Modules.narrative.answerKey.test.tsx`** (realistic prose fixtures for `CP-1B`/`CP-1C`/`CP-1D`/`CP-3D`, `cp3d_tdg_replay.md` `Not assessable`, zero double-rendered `record.notes`/inline tables, `StageNav <= 3` words, `answerKey.U.test.tsx` untouched).
- [ ] **4.2 Implementer (`mx-feature`, `Model: "pro"`):** Wire Tier 1 `ModuleNarrativeBand` + Tier 2 `CommentaryGrid` + `CP-2A` drawing-prose routing in `Modules.tsx`; update `moduleRecordsModel.ts` & `ModuleRecords.tsx` (`inlineTableLines` + `notes: []` when in `usedSections`); update `moduleSlotRows.ts` (`moduleNeedsNarrativeGap`); remove redundant bottom `findings` slots from 16 leads + `cp2a.tsx`; update affected module/lead tests.
- [ ] **4.3 PR 2b Gate & `mx-precise` Review:** `npm --prefix web exec vitest run src/pages/connected/report/ src/pages/library/` + `lint` + `format:check` + `typecheck` + `unused` + `duplication`.

---

## PR 2c-1 — Slice 5a: Financial & Business Modules (`CP-1`, `CP-1A`, `CP-1B`, `CP-1C`, `CP-1D`)

- [ ] **5a.1 Causal failing tests → Implement (`mx-feature`, `Model: "pro"`):**
  - `CP-1` `CashLadder.tsx`: keep `G-29` paired `FY24`/`FY23` open (`answerKey.G29.test.tsx` untouched!), tab 3rd+ periods, collapse identical all-gap lines into one shared banner (`CashLadder.test.tsx`).
  - `CP-1` `CapitalStructureView.tsx` & `foundation/Gauges`: surface reconciling finance-lease/deferred-cost rows without guessing `"m"` (`2026-11-25` ruling preserved); fix `Facility register` sticky/min-width clipping inside existing `scrollRegion`; fix Credit gauges period-kind routing (`9M` out of `FY`, pick richest reported period kind first — `C-06`).
  - `CP-1A` (`cp1a.tsx`, `businessCapital.ts`, `CompanyProfile.tsx`): fix `Capital allocation` & `Business description` parser bindings (`C-10`).
  - `CP-1B` (`earningsDelta.tsx`): add visual period-group dividers (`Q3` vs `9M`) and stated YoY `%` change column.
  - `CP-1C` (`peerBenchmark.tsx`): draw `n = 1 · directional only (no cohort range)` 2-dot comparison reading strictly from stated numeric `CP-1C` table columns (`Issuer` + stated single peer value — zero prose extraction, zero cohort statistics below `n >= 3`).
  - `CP-1D` (`earningsQuality.tsx`): polish `[Insufficient Information]` / `AB-4` display keeping exact verbatim values in Trace + clean all-`–` leverage tabs (`earningsQualityReal.test.tsx`).
- [ ] **5a.2 PR 2c-1 Gate & `mx-precise` Review:** Vitest on `foundation/`, `cp1a`, `earningsDelta`, `peerBenchmark`, `earningsQuality`, `CapitalStructure`, `CompanyProfile` + static gates.

---

## PR 2c-2 — Slice 5b: Credit, Structure & Rail Modules (`CP-0`, `CP-2`, `CP-2A`, `CP-2E`, `CP-3`, `CP-4`, `Modules` Rail)

- [ ] **5b.1 Causal failing tests → Implement (`mx-feature`, `Model: "pro"`):**
  - `CP-2` (`cp2.tsx`): fix `Ranked strengths and weaknesses` `Credit effect` parser, `Outlook` `Downside`/`Management levers` matchers, and `Transmission` DAG readability (`W-04`).
  - `CP-2A` (`Downside.tsx`): `whitespace-nowrap` on `"14.2%"` & deduplicate `"Cover / Interest cover"`.
  - `CP-2E` (`cp2e.tsx`, `EventAxis.tsx`) & `CP-0`: unclip `Hedge terms` (`1360px` in `968px`) scroll wrap & prevent `Hedge dates` / `CP-0` timeline label collisions (`W-11`).
  - `CP-3` (`securityMatrix.tsx`): compact quote-empty `Market quote`/`Facts` rows keeping `ViewChips`, `BucketChip`, and `<details>Why</details>` (`securityMatrix.answerKey.test.tsx` untouched!) + collapse repeated single-root-cause missing-quote `⚠` badge spam (`W-09`).
  - `CP-4` (`cp4.tsx`): unclip `Structure` `Obligor/guarantor` scroll & add `pb-3` bottom padding on `#module-slot-baskets` & `#module-slot-structure`.
  - `Modules` rail (`clean-sheet-modules.css`): ensure sticky rail exposes Stage `05` cleanly.
- [ ] **5b.2 PR 2c-2 Gate & `mx-precise` Review:** Vitest on `cp2`, `Downside`, `cp2e`, `cp3`, `securityMatrix`, `cp4`, `sourceReadiness`, `EventAxis` + static gates.

---

## PR 3 — Slice 6: Report Tabs (`News`, `Forecast`, `CP-2G`, `Calendar`, `Evidence`, `Changes`, `Deliverables`)

- [ ] **6.1 Causal failing tests → Implement (`mx-feature`, `Model: "pro"`):**
  - **P0:** `News.tsx:529-530` `min-w-0` + `wrap-anywhere` (324 px collision fix); format raw ISO date ranges per `D-1` (`W-02`); distinguish unconfigured search API key from policy refusal.
  - `Forecast.tsx` & `CP-2G` (`cp2g.tsx`, `ForecastStatement.tsx`, `ForecastPath.tsx`): move `Forecast grid` directly below KPI cards (`Forecast.layout.test.tsx`), pad `gap-hatch` badges (`py-0.5 px-1.5`), `max-w-prose` secondary lines, top `n.a.`/`–` legend, format remaining unrounded decimals per `D-18` (exact in Trace), fix `Accessible liquidity` lookup from `CP-1` coverage/chart tables, unclip SVG legend `"Not calculated Not published"` & `CP-2G` `1387px` table scroll (`C-08`), apply **D-03** (`CP-2G` `Net leverage by case` parity / jump link).
  - `Calendar.tsx` & `ReportLibrary.tsx:369`: pagination + timeline label collision fix + **D-06** (`Calendar.test.tsx`, `ReportLibrary.calendarFilter.audit.test.tsx`).
  - `Evidence` (`EvidenceGaps.tsx` / `Evidence.tsx`): deduplicate identical top-5 `Highest gaps` bullets & tidy non-value display headers (`W-10`, keeping exact written values on Evidence per `2026-11-11`).
  - `Changes.tsx`, `Deliverables`, `ReportLibrary.tsx`: hide/disable dead `"Review comparison evidence →"` CTA on first run; add quiet file metadata/scale caption on `Deliverables` tiles; style `Run progress` as pill link.
- [ ] **6.2 PR 3 Gate & `mx-precise` Review:** Vitest on `News`, `Forecast`, `cp2g`, `Calendar`, `Evidence*` (`Evidence.test.tsx`, `Evidence.redo.test.tsx`, `EvidenceSources.test.tsx`, `EvidenceGaps*`), `Changes`, `ReportLibrary` + static gates.

---

## PR 4a — Slice 7a: Coverage & Library / Evidence Hub *(Confirmable via D-02)*

- [ ] **7a.1 Causal failing tests → Implement (`mx-feature`, `Model: "pro"`):**
  - Coverage `h1 -> h2` skips (`MonitorKpiRow.tsx:91`, `WorkbenchBentoCard.tsx:84`, `CoverageWorkbench.tsx:99`, `QualitativeLens.tsx:63,185`).
  - Coverage Credit Risk (`C-05`): fix frontend `Headroom` binding for valid stated numeric `CP-4` headroom while keeping `test_coverage_risk_extractors.py` (`"20 trailing" -> None`) AND `risk_extractors.py:420-421` (`12/31` annual-schedule `24M liquidity` guard per `2026-12-05` §1.4) strictly untouched; fix `24M liquidity` only for genuine matching `12/31` or dated non-annual schedules; move long covenant caveat to popover/scroll; add horizontal scroll affordance on `1932px` table.
  - Coverage Charts & Compare (`W-06`): format values to `D-18` 2 dp (fixing `1.460`), include `Q3-26`/LTM latest metric, replace 2-point line chart with paired delta card, replace native `<select multiple>` with token-styled comboboxes, quiet `Cohort band hidden (n = 1 < 3)` caption.
  - Coverage Monitor & Qualitative: compact empty Monitor boxes & hide 20 zeroed rating rows; Qualitative pagination polish.
  - Library & Evidence Hub: fix rightmost `Interest cover` clipping (`1968px` in `1320px`) + scroll affordance + inline row behavior; add `[R][F][C][M][S]` inline tooltip legend; clean `.htm.jsonl` display in `EvidenceHubTab` keeping exact filename in tooltip/trace/accessibility attributes.
- [ ] **7a.2 PR 4a Gate & `mx-precise` Review:** Vitest on `workbench/`, `libraryTable/` + affected `pytest tests/test_coverage_*.py` + `quality_gate.py` + web static gates.

---

## PR 4b — Slice 7b: Start Run, Run Activity, Signal, Settings & Help *(Confirmable via D-02)*

- [ ] **7b.1 Causal failing tests → Implement (`mx-feature`, `Model: "pro"`):**
  - `layout.tsx:8` `field`: placeholder contrast `>= 4.5:1` across Light/Dark/Dim (`DocumentsStep.tsx:520,540`).
  - Start Run (`W-07`, **D-08**): replace `"Verified Copilot model and effort"` in `IntakePanels.tsx:154` + `intake.ts:450` (`S3.impeccable.audit.test.tsx:204`), clarify Step-2 cap label, add inline hint beside disabled `Inspect documents`, fix document classifier (conformed Credit Agreement vs amendment; detect 2033 Notes Indenture), fix Review modal clipping bottom 2 modules; apply **D-08** (recommended: keep `DEFAULT_MAX_TURNS = 32` untouched; if owner overrides to `48`, update both `src/deploy_workflow/inbox/runs.py:36` + frontend default + `web/src/pages/connected/start/requests.golden/*.golden` + `ReviewStep.cost.audit.test.tsx` + `CustomRun.test.tsx` + `tests/test_run_start*`).
  - Run Activity (`C-12`): show completed runs on `/runs` list, clear stale `Notifications (9)`, provide inline `Resume stopped run` on ALL eligible stopped runs (strictly preserving `runReaderGate`: Readers never see actionable `Resume`), populate real module assessment statuses on `/run/<id>`, differentiate resumed/new/gap node states, flatten inner `nested-cards`, cap summary prose at `max-w-prose` with count parity (`react_frontend/run_activity.py` + `RunActivity.tsx` / `RunProgress.tsx`).
  - Signal, Settings & Help: Signal collapse/disable 18 empty filter chips, remove duplicate inner Settings sidebar, unify `Owner`/`Admin` role; Settings reconcile local-mode vs Microsoft sign-in copy (`AccountSettings.test.tsx`); Help add search filter, credit/app glossary, and local auto-sign-in guidance.
- [ ] **7b.2 PR 4b Gate & `mx-precise` Review:** Vitest on `start/`, `run/`, `src/pages/connected/run*.test.tsx` (`runResume`, `runLayout`, `runReasons.audit`, `runReaderGate.audit`), `shellFinalAudit.test.tsx`, `RunActivity`, `RunProgress`, `Signal`, `AccountSettings`, `Help` + affected `pytest tests/test_react_run_activity.py tests/test_run_start*` + `quality_gate.py` + web static gates.

---

## Coordinator Finish & Pre-Merge Gate (Per PR & Final Candidate)

- [ ] **F.1 Full Offline Gates:** `npm --prefix web run gates` (incl. `src/pages/library/` & `--coverage`, `audit`, `unused`, `duplication`, `build`, `test:scripts`, `test:file:gates`), `uv run python tools/quality_gate.py --base origin/main`, `uv run pytest tests/test_repo_rules.py` (+ affected Python suites), `diff -rq -x 'cavecrew-*' ~/.gemini/config/agents .agents/agents`, `gitleaks detect --no-git`.
- [ ] **F.2 Quality Audits:** `confidence-review` on branch diff, post-edit `rewrite-tournament` on nontrivial changed functions, `/sweep refactoring discover changed-update` (when applicable).
- [ ] **F.3 Real-Browser Acceptance Proof + `check-render.cjs` + Impeccable Critique (`browser` subagent, `Model: "flash"`):** Serve built `web/dist` locally against synthetic proof, retained replay fixtures, and live ALSN check; run `node docs/design/preview/check-render.cjs --widths 1440,1280,1024` & `impeccable detect --json --viewport 1440x960`; verify 1440/1280/1024 px × Light/Dark/Dim; run Impeccable visual critique on rendered candidate states.
- [ ] **F.4 Whole-Branch Pre-Merge Review (`mx-architect`, `Model: "inherit"`, fresh read-only subagent):** `adversarial-reviewer` on PR diff (H=0, M=0 passes).
- [ ] **F.5 `VERIFICATION.md` & Owner Merge Authorization:** Record base (`cfbf29413`), candidate SHA, scope, ledger lines, gate results, browser/Impeccable proof, and `Not verified:` in `VERIFICATION.md` (`< 1,000` lines). Present verified PR(s) and wait for explicit owner merge instruction.
