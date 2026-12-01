# Redo redesign: delivery plan

Revision 1 · 2026-11-30 · for
[`../specs/2026-11-30-redo-redesign.md`](../specs/2026-11-30-redo-redesign.md) revision 1 · base
`origin/main` `98050ac9951cbc6f3f3285b8e4fba7b12bd1f91b` · run name `redo`.

## How the work is run (D-51)

- **Coordinator and PR reviewer:** the OpenChamber session that recorded the review (Claude Fable
  5.2). It writes the briefs and the shared records, dispatches, reviews every PR, runs the
  browser proof and the Impeccable critique, and writes no application code.
- **Builders:** one new OpenChamber session per slice, model `openai/gpt-6.2-sol`, variant
  `xhigh`, each in its own worktree and branch from `origin/main` (or from the branch it is
  stacked on), nested under the coordinator, its final answer returned to the coordinator. One
  writer per slice. A builder may use its own subagents inside its slice.
- **Route record:** `tools/dev_ledger.py`'s dispatch policy admits only the `codex`, `claude` and
  `gemini` clients, so this route is approved in the ledger without a policy file and each
  attempt's requested model and effort are recorded as notes; the observed model is what the
  session reports. Route trials (the specification's builder canary) are not run for this route.
- **Limits:** at most three builders at once, the coordinator being the fourth worker; one
  attempt is at most four hours; two substantive fix rounds per slice, then the open findings go
  to the owner; wall-clock deadline 2026-12-14 18:00 GMT. The spend cap and its unit are those
  recorded with the approval in the run ledger.
- **Merge:** on the owner's instruction only, per PR, against the tested candidate and base.

## Every slice

A builder receives: the ruling, the specification sections named for its slice, this plan's row,
its owned paths, and the fixture. It returns: the PR, the commands run with exit codes, the
answer-key cases it added, and a `Not verified:` line.

Rules in every brief: no stub or fake value standing in for behaviour; no catch-all that hides a
failure unless the fail-open is documented and logged; expected values are copied by hand from
the specification's tables and are not edited to fit the code; a comparison is never weakened;
module prose is never rewritten; missing is never zero; no provider is called; no credential
file; no workbook; predecessor repositories and historical run folders are not touched; only
files in the owned paths change, and a needed change outside them is reported, not made.

Builder gates before returning: `uv run python tools/quality_gate.py`; the affected `pytest`
files (each run under five minutes); `npm --prefix web run lint`, `typecheck`, `format:check`,
`unused`, the affected `vitest` files, `build`; `confidence-review`; `rewrite-tournament` on
non-trivial changed functions. A test on `main` that requires the written period or unrounded
digits on a screen is changed to the specification's expected text, with the reason beside it;
tests of Evidence, the trace drawer, downloads and matching keep the written value.

Coordinator review per PR: read the diff against the specification and the owned paths; run the
affected tests; build the candidate and serve it against the fixture; drive the affected journey
in a real browser at 1440, 1280 and 1024 px for both issuers; assert the specification's
examples; capture and run the Impeccable critique; check fidelity of every changed figure
against the handoff; write the scoped pre-merge checklist in the PR body with base, candidate,
results and gaps. Findings are High, Medium or Low; only High or Medium reopen the slice. Slices
marked sensitive (money, ordering, access, file paths) get a second, adversarial read for wrong
figures, lost data, a leaked path and failure on ordinary inputs.

**Fixture.** `~/cos2-preview-N5zjXD` (a disposable copy: Northbridge synthetic Full, 17 modules;
TransDigm Deep test assembly, 20 modules; eight partial swarm runs; synthetic Signal stories)
with accounts in `~/cos2-accounts-HPPQ7D`, served with provider variables unset:
`PYTHONPATH=src .venv/bin/python -m react_frontend --root ~/cos2-preview-N5zjXD --accounts-dir
~/cos2-accounts-HPPQ7D --local-user 'Mara L' --port <port>`. Typed output (§3.2) is proved on a
fresh no-cost proof run (`python -m proof.serve`) of the candidate. Neither is a live result.

## Reuse (searched in this repository before planning)

| Need | Found | Decision |
|---|---|---|
| Period parsing and order | `web/src/utils/periodOrder.ts`, `src/deploy_vii/period_order.py`, shared cases | Reuse the parser; add the formatter beside it |
| Compact labels | `src/deploy_vii/model/periods.py` (`FY25`, `LTM Q2 26`) | Adapt its rules to the specification's notation |
| Change text, money units | `signal.ts` `changeText`, `moneyUnits.ts` `withUnit` | Extend in place |
| Trace drawer and pane | `TraceDrawer.tsx`, `TraceSplit.tsx`, `TraceControl.tsx` | Extend to four states |
| Tokens, shell | `styles/clean-sheet.css`, `clean-sheet/CleanShell.tsx` | Extend; replace the top-bar areas |
| Waterfall, node map, bullet, forecast grid | `components/chart/WaterfallChart.tsx`, `visuals/EdgeMap.tsx`, `kit/marks/Bullet.tsx`, `visuals/ForecastGrid.tsx` | Adapt |
| Rating tiers, CSV reading, cohort maths | `coverage/portfolioMath.ts`, `portfolioCsv.ts`, `coverageMath.ts`, `cohort.ts` | Reuse |
| RV book reading | `deploy_workflow.credit_snapshot`, `sector_rv_refresh.py` | Reuse the reader for the market file |
| Signal issuer link | `signal/issuers.py` (`libraryKey`), `signal/live/libraryBridge.tsx` | Extend with automatic matching |
| Typed tables and checks | `owners/cpos_launch_tables.py`, `cpos_cp1_check.py` | Extend |

New components (donut, ladders, two-lane flow, structure chart, timeline with a break, heat
grid, gauges) are adapted from the sources `DESIGN.md` lists, read live by the builder. `Not
verified:` no search of public GitHub or the owner's other repositories was made.

## Slices

Each slice is one builder session and one PR (a builder may stack small PRs inside its slice).
"After" lists what must be merged first. Paths are owned exclusively.

### Wave 0: foundations (three at once)

| ID | Slice | Spec | Owned paths | After |
|---|---|---|---|---|
| R01 | Display notation: `periodLabel`, `displayNumber`, change wording, basis tag, colour and temperature helpers, applied at the shared formatters | §1.1, §1.2, §1.5 | `web/src/utils/*`, `web/src/pages/connected/moneyUnits.ts`, `signal.ts`, `report/leads/kit/{tables,numbers,changes}.ts`, `report/{YearChange,Changes,Calendar}.tsx`, `report/changes/*`, `publishedReport.ts`, `export/*`, `visuals/{EventAxis,EventLane}.tsx`, `libraryRows/FigureMark.tsx`, their case files and tests | – |
| R02 | Source icon states, pane order, `–` and collapsed-rows components, limitations count; inline basis and limitation text removed from the shared tile and lead frames | §1.3 | `web/src/pages/library/parts/Trace*.tsx`, `report/TraceSplit.tsx`, `PublishedTrace.tsx`, `traceCitations.ts`, `components/gap/*`, `clean-sheet/Limitations.tsx`, `report/leads/kit/{LeadFrame,UnreadFigures}.tsx`, `kit/marks/GapSlot.tsx`, `pages/library/parts/MetricTile.tsx` | – |
| R03 | Shell: left panel, slim top bar, account menu, run switcher, spacing and type tokens applied app-wide; the highlight switch removed | §1.4, §2 | `web/src/clean-sheet/{CleanShell,CommandPalette}.tsx`, `web/src/shell/*`, `web/src/styles/*.css`, `pages/connected/{ConnectedApp,layout,ReportLibrary}.tsx`, `report/History.tsx` | – |

### Wave 1: kit, layouts and typed output

| ID | Slice | Spec | Owned paths | After |
|---|---|---|---|---|
| R04 | Visual kit on the Kit page with TransDigm data: two-lane flow, donut, ladder, gauges strip, timeline with a break, heat grid, severity bars with reference lines, diverging bar, year-tab waterfall. **Gate M1: the owner approves the look before Wave 2** | §1.6 | `web/src/components/chart/*`, `components/{metric,timeline,path}/*`, `report/leads/kit/marks/*` (except `GapSlot.tsx`), `pages/Kit.tsx`, `visuals/EdgeMap.tsx` | R01, R02 |
| R05 | Fixed layout framework: template registry, slots, Records, leads with their fallback, section contents, readers' interface | §3.1 | `report/{ModuleFrame,Modules,ModuleProse,ModuleRecords,ModuleTable,ModuleFigures,ModuleStats}.tsx`, `moduleFrameModel.ts`, `moduleRecordsModel.ts`, `leads/{index,types,read,written,parts}.ts(x)`, `ReportContent.tsx` | R01, R02 |
| R06 | Typed output A (sensitive): the contract and its acceptance checks; `Lead:` and `Severity` for every module; Coverage data for the Financial foundation family (CP-1, 1A, 1B, 1C, 1D); proof handoffs updated; method revision recorded | §3.2 items 1–3 | `src/deploy_workflow/owners/{cpos_launch_tables,cpos_launch_prompts,cpos_cp1_check,cp1a,cp1b,cp1c,cp1d}.py`, `prose_checks.py`, `docs/reuse/selected-methods/*`, `proof/handoffs/{CP-0,CP-1,CP-1A,CP-1B,CP-1C,CP-1D}.md`, their tests | – |
| R07 | Typed output B (sensitive): Coverage data, forecast lines and split cells for CP-2, 2A, 2D, 2E, 2G, 2H, 3, 3C, 3D, 4, 4C; the forecast publisher reads the new lines | §3.2 items 3–5 | `src/deploy_workflow/owners/{cp2,cp2a,cp2d,cp2e,cp2g,cp2h,cp3,cp3c,cp3d,cp4,cp4c,cpos_forecast,cpos_periods}.py`, `credit_os/cashflow.py`, the remaining `proof/handoffs/*.md`, their tests | R06 |

### Wave 2: report pages (after M1; three at once)

| ID | Slice | Spec | Owned paths | After |
|---|---|---|---|---|
| R08 | Overview | §4 | `report/overview/*`, `report/{Confidence,IdentityBand,CompanyProfile}.tsx` | R04, R05 |
| R09 | Financial foundation, Earnings changes, Earnings quality, Peer benchmark | §4 | `leads/foundation/*`, `leads/{financials,earningsDelta,earningsDeltaData,earningsQuality,earningsQualityData,peerBenchmark,peerBenchmarkData,bridge,bullet}.ts(x)` | R04, R05 |
| R10 | Business & governance, Research questions, Fundamental credit, Liquidity, Rates, FX & hedging, Ratings & triggers, Source readiness | §4 | `leads/{cp1a,cpdr,cp2,credit,cp2d,cp2e,cp2h,sourceReadiness,sourceReadinessData}.ts(x)`, `report/MacroSensitivity.tsx` | R04, R05 |
| R11 | Downside, Forward credit model, Forecast | §4 | `leads/{cp2a,cp2g,modelLead}.tsx`, `report/{Downside,BreakPoints,Forecast*,forecastData,forecastDrivers,caseRationale,RunCharts}.ts(x)`, `visuals/{Forecast*,LegacyForecast,scenarioPeriods}.ts(x)` | R04, R05 |
| R12 | Legal & covenants, Refinancing & LME, Recovery & fulcrum, Security selection, Market-implied risk, Evidence validation, Committee decision, Short snapshot | §4 | `leads/{cp4,cp3c,cp4c,cp3,cp3d,structure,validation,validationData,committee,committeeData,decision,shortSnapshot,shortSnapshotData}.ts(x)`, `report/{Securities,PortfolioBasis}.tsx`, `visuals/PortfolioLimits.tsx` | R04, R05 |

### Wave 3: Evidence

| ID | Slice | Spec | Owned paths | After |
|---|---|---|---|---|
| R13 | Evidence in four tabs, severity mapping for older runs, figure search | §5 | `report/{Evidence*,evidence*,ScriptChecks,scriptCheckParts,Record,CheckingRecord,gapLine,ArtifactDownloads}.ts(x)`, `react_frontend/sources.py` | R02, R05 |

### Wave 4: Coverage

| ID | Slice | Spec | Owned paths | After |
|---|---|---|---|---|
| R14 | Market file and admin (sensitive): reader, hourly loop in the application's process, history, path checks, admin API and screen, temperature bands setting | §6.2 | new `src/deploy_workflow/market_file.py` and `react_frontend/market.py`, `react_frontend/{__init__,auth_routes}.py` (routes only), `clean-sheet/AdminConsole.tsx`, `pages/connected/AccountSettings.tsx`, their tests | R01 |
| R15 | Coverage data service (sensitive): typed fields and older-run readers, period groups, composite rating, group statistics, market groups, fitted line, trend, peers; one API | §6.1, §6.4, §6.5 | `react_frontend/coverage.py`, new `react_frontend/coverage_*.py`, `pages/connected/coverageData.ts`, `coverage/{coverageMath,cohort,monitorMath,direction,boundUnit}.ts`, `coverageMath.cases.json`, their tests | R06, R14 |
| R16 | Coverage page: top bar, filter rail, Grid, Scatter, Trend, side panel; the eleven old views retired | §6.3 | `pages/connected/Coverage.tsx`, `coverage/*.tsx`, `coverage/{trendLayout,useNarrow}.ts`, `styles/clean-sheet-coverage.css` (handed over by R03 once merged) | R03, R04, R15 |
| R17 | Saved screens and notifications; Signal linking and the News column (sensitive: per-account data) | §6.6, §6.7 | new `src/deploy_workflow/screens.py` and `react_frontend/screens.py`, `src/deploy_workflow/signal/{issuers,issuer_view,api_issuers}.py`, `clean-sheet/NotificationsDrawer.tsx`, `pages/signal/live/libraryBridge.tsx`, `pages/signal/settings/*Issuer*`, their tests | R15, R16 |

### Wave 5: Library

| ID | Slice | Spec | Owned paths | After |
|---|---|---|---|---|
| R18 | Library shelf | §7 | `pages/connected/LibraryIndex.tsx`, `libraryRows/*` (except `FigureMark.tsx`), `react_frontend/library_cards.py`, `src/deploy_workflow/credit_os_catalogue.py` (display fields only) | R03, R17 |

R06 and R07 run beside Waves 0 to 2 (Python only, no shared path with them). R14 may start as
soon as R01 is merged. R01 changes the shared formatters and the screens no later slice rebuilds
(Changes, Calendar, export); each later slice applies §1 inside the pages it owns. R05 builds the
registry so that a module's template lives in that module's own lead file: Wave 2 slices do not
edit `leads/index.ts`.

## Order and gates

1. This documents PR (ruling, specification, plan, the `AGENTS.md` sentence and the `DESIGN.md`
   and Coverage-ruling notes) is merged on the owner's instruction: it is the approval of the
   rules.
2. Wave 0, with R06 beside it.
3. Wave 1. **M1:** the coordinator shows the owner the Kit page for TransDigm in the browser;
   Wave 2 starts on approval of the look.
4. Wave 2, with R07 and R14 beside it. **M2:** the two issuers' Financial foundation, Fundamental
   credit and Forecast pages are shown side by side to the owner (D-49).
5. Waves 3 to 5. **M3:** Coverage with a market file the coordinator writes to the
   specification's columns (synthetic values, labelled so).
6. After the last merge: the weekly full suite's result is read, `VERIFICATION.md` gets one entry
   for the run (its oldest entries trimmed to stay under 1,000 lines), and the open Low findings
   are listed for one batch.

## Decisions the plan makes (redirect by ID)

- P-1 Builders are separate OpenChamber sessions, as the owner asked; their work is followed in
  the session list and through PRs, not on a Sub-agents page.
- P-2 The coordinator reviews; no second reviewer model is used. A sensitive slice gets the
  adversarial read described above from the coordinator.
- P-3 `VERIFICATION.md` is written once at the end and per-PR evidence lives in each PR body,
  because the file is at 989 of its 1,000 lines.
- P-4 Coverage is last among the redesigns because it needs R06 and R14; the present Coverage
  views stay until R16 replaces them in one PR.
- P-5 No paid run is part of this plan. Reports with the typed output need new runs, each a
  separate explicit action by an analyst under the existing caps.

## Not verified

The plan's owned paths were read from the tree at the base; a file may be shared by two slices
in ways only a builder's first read shows, in which case the builder reports it and the
coordinator reassigns. No timing or cost of a Sol 6.2 `xhigh` session on this repository has
been measured. The fixture's TransDigm copy came from a temporary folder that no longer needs to
exist; the copy under the home folder is the only one.
