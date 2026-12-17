# Interactive HTML Credit Snapshot Implementation Plan (Revision 2)

> **For agentic workers:** REQUIRED SUB-SKILL: Use `subagent-driven-development` (recommended) or `executing-plans` to implement this plan slice-by-slice. Steps use checkbox (`- [ ]`) syntax for tracking.

**Revision History:** Revision 2 (2026-12-14) applies all 24 findings from the read-only `mx-advisor` plan critique (`C-1`–`C-5`, `G-1`–`G-12`, `X-1`–`X-6`, Single Riskiest Assumption; see §6 Dispositions). Awaiting owner approval alongside the design specification before first dispatch.

**Goal:** Replace the generated `.xlsx` Credit Snapshot deliverable with a self-contained, offline-capable, branded interactive HTML Credit Snapshot featuring live charts, an Excel-grade Base & Downside cash-flow model with horizontal pointer-drag assumption scrubbers, and full `.xlsx` workbook retirement (`WORKBOOK_WRITERS_ALLOWED = frozenset()`).

**Architecture:** Preserve the verified Python reading/projection/recommendation core (`credit_snapshot.py` + 3-line additive `Snapshot.review` field, `credit_snapshot_model.py`, `credit_snapshot_template.py`, `credit_snapshot_trailing.py`, `recommendation.py`, `recommendation_review.py`). Cleanly move the 148 existing pure non-openpyxl model-gathering and projection functions out of `credit_snapshot_workbook.py` into two cohesive pure modules (`credit_snapshot_model_blocks.py` and `credit_snapshot_axis.py`) with a typed `ForecastEngineSpec` dataclass, serialize a reader-safe versioned JSON payload (`credit-snapshot-html/1`) with isolated `sources`/`traceById` provenance via `credit_snapshot_payload.py`, and inline a dedicated pre-built React/Vite classic IIFE bundle (`web/src/snapshot/` → `web/dist/snapshot-assets/snapshot.{js,css}`), 6 base64 `.woff2` fonts (no 700 Bold), and Cobalt Blue Symbol B SVG via `credit_snapshot_html.py`. Cut over `/connected/deliverables/<folder>/credit-snapshot.html`, `ReportLibrary.tsx`, and `OverviewCockpit.tsx` atomically in `C1`, then delete `credit_snapshot_workbook.py` and `credit_snapshot_formulas.py` in `R1`.

**Tech Stack:** Python 3.13 (`uv`, `ruff`, `mypy`, `pytest`, `lint-imports`), TypeScript 5.9, React 19, Recharts 3.10, Tailwind CSS 4, `@untitledui/icons`, Vite 6, Vitest + `fast-check`, Fallow `3.51.0`, Playwright 1.62, Impeccable CLI. **Zero new Python or npm dependencies.**

**Spec:** [`docs/superpowers/specs/2026-12-14-interactive-html-credit-snapshot-design.md`](../specs/2026-12-14-interactive-html-credit-snapshot-design.md)  
**Companion Ruling (created in Slice S0):** `docs/rulings/2026-12-14-interactive-html-credit-snapshot.md`  
**Base:** `origin/main` at `46b8fb5d01e49bae0dbb9f25e50f8fe758a2cd9a`  
**Brief folder (gitignored, never committed):** `.superpowers/sdd/interactive-credit-snapshot-html/`

---

## Global Constraints

Every slice and reviewer brief inherits these non-negotiable constraints verbatim:

- **Zero new dependencies** (Python or npm); reuse only installed packages.
- **Zero hex literals or raw colour functions under `web/src/snapshot/**` (`theme.test.ts:241-257`):** Every `.css`, `.ts`, `.tsx`, test file, and comment under `web/src/snapshot/` MUST use strictly CSS custom properties (`var(--color-action)`, `var(--color-chart-1)`, `var(--color-chart-4)`, `var(--color-surface-selected)`, `var(--color-pastel-*)`, etc.) and Tailwind theme utilities from `web/src/styles/theme.css`. Zero `#RGB`/`#RRGGBB` literals and zero `rgb()`/`rgba()`/`hsl()`/`oklch()` calls anywhere under `web/src/snapshot/`.
- **Web static-gate discipline:**
  - `motion-policy.test.mjs`: Never write object literal properties named `duration`, `delay`, `ease`, `delayChildren`, or `repeatDelay` with literal values in non-test files under `web/src/snapshot/`.
  - `classes.mjs`: Any string literal matching `^(bg|text|border|ring|outline|fill|stroke|divide|shadow|rounded|from|to|via)-\S+$` is treated as a Tailwind utility class; construct non-class tokens dynamically (e.g., `const TO_REVIEW = ["to", "review"].join("-");` per `recommendationReview.tsx:12`).
  - `duplication.mjs`: Keep `jscpd` duplication `< 3%` across `web/src/`.
  - `vitest.config.ts`: Maintain `>= 80%` line coverage across `web/src/**/*.{ts,tsx}`.
  - `fallow`: Run `npx --yes fallow@3.51.0 dead-code --root web` on web slices.
- **Zero generated Excel workbooks** after Slice `R1` (`tests/test_repo_rules.py` `WORKBOOK_WRITERS_ALLOWED = frozenset()`); `AGENTS.md` stays `<= 200` lines; `VERIFICATION.md` stays `< 1,000` lines.
- **Offline standalone guarantee:** Every assembled HTML file starts with `<!doctype html>`, opens identically over `http://` and `file://` with zero external network fetches, zero `url("/fonts/...")` references, and `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; font-src data:; img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'">`.
- **XSS-safe serialization:** Both `credit_snapshot_html.py` and `saveFinalizedHtml.ts` escape `<` (`\u003c`), `>` (`\u003e`), `&` (`\u0026`), `\u2028`, and `\u2029` inside `<script type="application/json">`. `credit_snapshot_html.py` fails closed (`ValueError`) if `</script` appears case-insensitively inside `snapshot.js`. Zero `dangerouslySetInnerHTML` anywhere under `web/src/snapshot/`.
- **Strict provenance isolation:** Zero `CP-*` methodology codes, file names, SHA-256 hashes, register IDs, or run codes appear on Tabs 1–3. All raw `written` text, `Basis:` lines, file names, and SHA-256 digests live strictly in `sources` (Tab 4 + Trace Drawer).
- **Exact financial fidelity & CS-R8 basis discipline:** Missing figures are `–` (never `0`). Untouched Model defaults reproduce verified baseline cells verbatim (exact zero-delta no-op). `Adj. EBITDA` and `Structuring EBITDA` are never mixed on one row; where CS-R8 leaves forecast `Adj. EBITDA` as `–`, the Hero leverage chart and margin scrubber operate on and label `Structuring EBITDA` inline.
- **Preserved methodology rulings:** `CS-4` (`Adj. EBITDA`), `CS-5` (`Multiple`), `CS-7` (realised add-backs vs grey memo unrealised/Structuring), `CS-8` (exact 38-digit trailing-4Q metrics in Q/YTD/PYTD), `CS-10` (Valuation KPI tile score only), `D384`/`D409`/`D410`/`D413` (top-10 RV peers, computed peer Mid, separate Valuation peers block), `D666`/`D667` (`Proposed · to review` contradiction check).
- **Hybrid v4 Unslopped + Impeccable craft floor:** Symbol B (`web/public/symbol.svg` in Cobalt Blue `var(--color-action)`, no text wordmark, no issuer logo); zero sparklines; conditional Transaction Summary (omitted cleanly with zero gap card when no active deal); 4px spacing scale; zero nested cards; sentence case everywhere; weights `400`/`500` (`600` primary title/headline KPIs only, **zero `700`** — embed only the 6 used `.woff2` fonts); no italic on ratio rows; 16px/1.5-stroke line icons (zero unicode `▲▼▸▾↔`); min font size `>= 12px`; min interactive target `>= 32px` (including inline table controls & scrubber resets); zero yellow; desktop-only (`1024px`, `1280px`, `1440px`); dates/periods chronologically on horizontal X-axis; URL hash tab routing (`#snapshot`, `#model`, `#valuation`, `#sources`) for full-tab `check-render.cjs` inspection; mandatory `impeccable detect` (exit 0) + Unslop & Impeccable critique/audit/polish passes + `web-interface-checklist.md` + `a11y-audit`.
- **No stubs, no silent fail-opens, OS resource safety:** Loops `<= 1,000`, concurrency tests `<= 5` threads, no shell `sleep`, no paid LLM calls, every task report ends with `Not verified:`.
- **Fix-round cap & merge authority:** At most two substantive fix rounds per slice (round 1 → root-cause round via `mx-autonomous` + fresh writer → escalate open High/Medium to owner). Merges happen strictly on explicit owner instruction.

---

## 1. Slice Map, Waves, PR Sizing & Open PR Overlap

### 1.1 Delivery Slices (One PR per Slice — or Owner-Approved Branch Sequence)

All new-code slices stay `<= 800` changed lines. Three slices exceed 800 raw diff lines strictly due to **pure file moves** (`P1a-1`, `P1a-2`, lifting battle-tested non-openpyxl functions verbatim from `credit_snapshot_workbook.py` without rewriting) or **whole-file deletions** (`R1`, deleting ~17,455 lines of retired `.xlsx` modules and openpyxl-only tests). Owner approval of these three explicit exceptions is requested on the approval card.

| Slice | Title | Owned Files (Create / Modify / Delete) | Depends On | Sensitive / Invariants? | Analyst-Visible? | Est. Diff Lines |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **S0** | Companion Ruling, Plan Rev 2 & Frozen Contracts | Create `docs/rulings/2026-12-14-interactive-html-credit-snapshot.md`; commit Plan Rev 2 + spec sync; pin HTML/font contract & shared `tests/fixtures/credit_snapshot/recommendation_parity.json` vector file | Approval | No (docs + fixture) | No | ~520 (docs) |
| **P1a-1** | Move Pure Model-Block & `model_files` Readers | Create `src/deploy_workflow/credit_snapshot_model_blocks.py` (verbatim move of pure non-openpyxl functions from `credit_snapshot_workbook.py:2656–4822`); `credit_snapshot_workbook.py` temporarily re-imports them; update `.importlinter` Layer 3; migrate `tests/test_credit_snapshot_model.py`, `tests/test_credit_snapshot_model_fix.py`, `tests/test_credit_snapshot_model_review.py` imports | S0 | Yes (financial pins & accounting extraction) | No | ~2,100 pure move (net ~60 new) |
| **P1a-2** | Move Pure Model Axis, Projection Adapter & Typed `ForecastEngineSpec` | Create `src/deploy_workflow/credit_snapshot_axis.py` (verbatim move of `credit_snapshot_workbook.py:4937–6090` + typed `ForecastEngineSpec`, `PeriodColumn`, `ProjectedModel`, CS-R8 `ebitda_basis`, `project_snapshot_model(snapshot)`); `credit_snapshot_workbook.py` temporarily re-imports them; update `.importlinter` Layer 3; migrate `tests/test_credit_snapshot_statement_units.py`, `tests/test_credit_snapshot_cash_unit.py`, `tests/test_credit_snapshot_debt_units.py`; create `tests/test_credit_snapshot_axis.py` | P1a-1 | Yes (financial projection, CS-8 & units) | No | ~1,450 pure move (net ~280 new) |
| **P1b** | Typed JSON Payload Builder (`credit-snapshot-html/1`) | Modify `src/deploy_workflow/credit_snapshot.py` (3-line additive `Snapshot.review: Review \| None = None` in `gather`); create `src/deploy_workflow/credit_snapshot_payload.py` (with `_DEBT_RECONCILIATION_NOTE`, `_DEBT_FIXED_RATE_NOTE`, typed `KpiModelRef`, `rv_peer_extract` hook for D384/D409/D410/D413, strict `sources`/`traceById` isolation); update `.importlinter`; create `tests/test_credit_snapshot_payload.py` + golden `tests/fixtures/credit_snapshot/sample_payload_full.json`; migrate the 9 workbook/formula tests in `tests/test_credit_snapshot.py` | P1a-2 | Yes (financial data, D666 & provenance boundary) | No | ~760 |
| **P2** | Single-File HTML Assembler | Create `src/deploy_workflow/credit_snapshot_html.py` (`STANDALONE_CSP`, `safe_json_for_script`, strip `url("/fonts/...")`, inline 6 `.woff2` fonts + Cobalt Blue Symbol B SVG favicon, fail closed on `</script` in `snapshot.js` or missing assets, Windows-bundle-safe root path resolution); update `.importlinter`; create `tests/test_credit_snapshot_html.py` | P1b | Yes (XSS escaping & CSP boundary) | No | ~440 |
| **W1a** | Standalone Vite Build, Scoped CSS, Types, Rec & Save Engines | Create `web/snapshot.html`, `web/vite.snapshot.config.ts`, `web/src/snapshot/snapshot.css` (`@import "tailwindcss" source("."); @import "../styles/theme.css";`, `.snap-display-title` binding `"Schibsted Grotesk"`, zero hex literals), `web/src/snapshot/types.ts` (1:1 mirror of `ForecastEngineSpec` & `KpiModelRef`), `web/src/snapshot/main.tsx`, `web/src/snapshot/engines/recommendationEngine.ts` (integer exact parity vs `recommendation_parity.json`), `web/src/snapshot/engines/saveFinalizedHtml.ts` (prepends `<!doctype html>\n`, empty `#root`, 3-round idempotency), plus Vitest tests; update `web/scripts/build.mjs`, `web/scripts/source-provenance.mjs`, `web/knip.json`, `web/.fallowrc.json`, `web/tsconfig.json`, `web/scripts/classes.test.mjs`, `web/scripts/open-from-disk.mjs`, `tools/package_react_windows.py`, `tests/test_package_react_windows.py`, `Run-React-Proof.cmd` | P1b | Yes (recommendation parity, build & XSS save round-trip) | No (engines + build) | ~760 |
| **W1b** | Deterministic Base & Downside Model Engine | Create `web/src/snapshot/engines/modelEngine.ts` (consumes typed `ForecastEngineSpec` & golden `sample_payload_full.json`, zero-delta baseline invariance, per-account presence & sign conventions, Base/Downside isolation, manual overrides, TSV paste parser, Formula Bar expressions, `getAffectedCellKeys`, `liveKpis`), `web/src/snapshot/engines/modelEngine.test.ts` (with `fast-check`) | W1a | Yes (cash-flow cascade & no-op invariance) | No (pure engine) | ~640 |
| **W2a** | Snapshot Core Shell, Recommendations, Profile, KPIs, Narrative & Conditional Tx *(dormant pre-cutover)* | Create `web/src/snapshot/SnapshotApp.tsx` (hash routing `#snapshot`/`#model`/`#valuation`/`#sources`), `web/src/snapshot/components/{HeaderBar,SymbolMark,TraceButton,TraceDrawer,RecommendationsStrip,ProfileAssessments,KpiStrip,ThesisCatalysts,RiskRubricStrip,CreditSummaryCard,TransactionSummaryCard}.tsx`, `SnapshotCore.test.tsx`; wire `main.tsx`. Verified via `credit_snapshot_html.py` + headless Chrome `check-render.cjs` | W1b, P2 | No (UI) | Yes (rendered fixture proof) | ~760 |
| **W2b** | Snapshot Hero Visuals, Capital Structure & Relative Value *(dormant pre-cutover)* | Create `web/src/snapshot/components/{LeverageChart,EbitdaBridgeChart,BusinessMixCard,MaturityWallChart,CapitalStructureTable,RelativeValueSection}.tsx`, `SnapshotVisuals.test.tsx`; mount in `SnapshotApp.tsx`. Verified via rendered HTML + `check-render.cjs` | W2a | No (UI) | Yes (rendered fixture proof) | ~760 |
| **W3** | Excel-Grade Model Sheet, Formula Bar & Cursor-Drag Scrubbers *(dormant pre-cutover)* | Create `web/src/snapshot/components/{ModelTab,FormulaBar,ModelSheet,AssumptionsScrubberRail,ScrubberField}.tsx`, `ModelTab.test.tsx`; mount in `SnapshotApp.tsx`. Verified via rendered HTML (`#model`) + `check-render.cjs` | W2b | No (UI) | Yes (rendered fixture proof) | ~760 |
| **W4** | Valuation & Matrix Tab, Sources Tab, Print & Save HTML Wiring *(dormant pre-cutover)* | Create `web/src/snapshot/components/{ValuationMatrixTab,SourcesTab}.tsx`, `MatrixSourcesTabs.test.tsx`; finalize `SnapshotApp.tsx` & `@media print` CSS. Verified via rendered HTML (`#valuation`, `#sources`, `file://` round-trip) + `impeccable detect` | W3 | No (UI) | Yes (rendered fixture proof) | ~600 |
| **C1** | Atomic Route Cutover, Deliverables Tile, Overview Tag, Preview CLI, Stress Test & Consumer Migration | Modify `react_frontend/deliverables.py` (`credit-snapshot\.html`, query grammar `""` / `"download=1"` / else `400`, no duplicate `X-Content-Type-Options`, rename `MAX_CACHED_REPORTS`/`_cached_report`), `react_frontend/__init__.py`, `web/src/pages/connected/ReportLibrary.tsx`, `web/src/pages/connected/report/overview/OverviewCockpit.tsx` (`tag: "HTML"`), `web/src/pages/connected/report/CapitalStructureView.tsx` (comment), `tools/credit_snapshot_preview.py`, `tools/stress_test.py`, `AGENTS.md` (`<= 200` lines), `docs/TODO.md`; migrate all consumer tests (`test_react_frontend.py`, `test_audit_s9_run_kind.py`, `test_audit_s10_*.py`, `test_qa_s7_workbook_tag.py`, `test_drawn_instrument_names.py`, `quality_loop/test_*dlv1*.py`, `quality_loop/test_snapshot_fix_edges.py`, `test_stress_test.py`, `test_credit_snapshot_preview.py`, `ReportExportPreview.test.tsx`, `ReportCompanions.test.tsx`, `recommendationReview.test.tsx`) | P2, W4 | Yes (HTTP routes, CSP, admission) + **Invariants** (`deliverables.py` singleflight lock) | Yes (`proof:connected`, `check-render.cjs`, `a11y-audit`, `web-interface-checklist.md`, Impeccable) | ~740 |
| **R1** | Full `.xlsx` Retirement & Repo Rule Lock | Delete `src/deploy_workflow/credit_snapshot_workbook.py`, `src/deploy_workflow/credit_snapshot_formulas.py`, and 9 strictly openpyxl-only tests (`test_credit_snapshot_workbook*.py`, `test_credit_snapshot_formulas.py`, `test_credit_snapshot_layout.py`, `test_credit_snapshot_look.py`, `test_credit_snapshot_model_layout.py`, `test_credit_snapshot_rd55.py`); migrate `tests/test_credit_snapshot_fidelity.py` & `tests/credit_snapshot_case.py` to payload/HTML; clean `.importlinter`; set `WORKBOOK_WRITERS_ALLOWED = frozenset()` in `tests/test_repo_rules.py` | C1 | Yes (repo-rule lock & dead-code removal) | No | ~260 edited + ~17,455 deleted files |

**Execution Waves:**
- **Wave 0:** `S0`
- **Wave 1:** `P1a-1`
- **Wave 2:** `P1a-2`
- **Wave 3:** `P1b`
- **Wave 4 (parallel):** `P2` **∥** `W1a` (followed immediately by Wave 4 integration smoke test assembling real `W1a` output through `P2`'s `render_html`!)
- **Wave 5:** `W1b`
- **Wave 6:** `W2a`
- **Wave 7:** `W2b`
- **Wave 8:** `W3`
- **Wave 9:** `W4`
- **Wave 10:** `C1`
- **Wave 11:** `R1`
- **Wave 12:** Closing Verification (full Python + Web + Fallow gates, Chrome E2E across `1440/1280/1024` + `proof:connected` + `check-render.cjs` on all 4 hash tabs + `file://` 3-round Save HTML proof + `web-interface-checklist.md` + `a11y-audit` + mandatory **Unslop + Impeccable** passes + `confidence-review` + `rewrite-tournament` + pre-merge review set + `VERIFICATION.md` trimmed `< 1,000` lines + handoff for owner merge authorization).

### 1.2 Open PR Overlap (Checked `EricMG13/credit-os2` 2026-12-14)

- **PR #747 (`fp/w1a-shell`):** touches `web/scripts/build.mjs`, `web/knip.json`, `web/.fallowrc.json`, `web/scripts/source-provenance.mjs` (our `W1a`). Disjoint entries; reconcile by merge commit if #747 lands first.
- **PR #717 (`dev/migrate-coverage-library-db`):** touches `react_frontend/__init__.py` (our `C1`, line 461). Disjoint routes; reconcile by merge commit if #717 lands first.
- **Zero open PRs** touch `credit_snapshot*.py` or `react_frontend/deliverables.py`.

---

## 2. Frozen Cross-Slice Contracts (Pinned in Slice S0)

Pinning these four contracts in `S0` prevents any Wave 4 (`P2` ∥ `W1a`) or cross-language drift:

1. **HTML Document & Font Contract (`P2` ↔ `W1a`):**
   - Built assets: `web/dist/snapshot-assets/snapshot.js` (classic IIFE) and `web/dist/snapshot-assets/snapshot.css`.
   - Document shell: starts with `<!doctype html>\n`, carries `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; font-src data:; img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'">`, contains `<div id="root"></div>`, `<script id="credit-snapshot-data" type="application/json">...</script>`, `<script id="credit-snapshot-analyst" type="application/json">{}</script>`, and inline `<style>` + `<script>`.
   - Fonts: `credit_snapshot_html.py` strips all `@font-face` blocks containing `url("/fonts/` or `url('/fonts/` from inlined `snapshot.css` and injects 6 base64 `data:font/woff2;base64,...` `@font-face` blocks (`Geist` 400/500/600, `Geist Mono` 400/500, `Schibsted Grotesk` 600 — omitting weight `700`). `snapshot.css` declares `.snap-display-title { font-family: "Schibsted Grotesk", var(--font-display); font-weight: 600; }`.
2. **Typed `ForecastEngineSpec` (`P1a-2` → `P1b` → `W1a` `types.ts` → `W1b`):**
   ```python
   @dataclass(frozen=True)
   class ForecastYearBaseline:
       period_id: str
       revenue: str | None
       ebitda: str | None
       interest: str | None
       tax_wc: str | None
       cfo: str | None
       capex: str | None
       fcf: str | None
       closing_debt: str | None
       closing_cash: str | None
       undrawn: str | None
       liquidity: str | None
       net_debt: str | None
       drivers: Mapping[str, str | None]  # exact decimal strings from forecast_exact.json

   @dataclass(frozen=True)
   class ForecastEngineSpec:
       ebitda_basis: Literal["adj_ebitda", "structuring_ebitda", "reported_ebitda"]
       downside_mode: Literal["drivers", "shock", "none"]
       outflow_signs: Mapping[str, Literal[-1, 1]]  # preserved handoff sign per account (CS-R3)
       anchor_period_id: str | None
       anchor_revenue: str | None
       anchor_closing_debt: str | None
       anchor_closing_cash: str | None
       anchor_undrawn: str | None
       base_years: tuple[ForecastYearBaseline, ...]
       downside_years: tuple[ForecastYearBaseline, ...]
   ```
3. **Typed `KpiModelRef` (`P1b` → `W1a` `types.ts` → `W1b` → `W2a`):**
   ```ts
   export interface KpiModelRef {
     section: "Income statement" | "Cash flow" | "Balance sheet" | "Credit metrics";
     rowId: string;
     primaryPeriodId: string;
     comparePeriodIds: readonly string[];
     formatKind: "money" | "multiple" | "percent";
   }
   ```
4. **Shared Recommendation Parity Vector (`S0` → `P1b` & `W1a`):**
   `tests/fixtures/credit_snapshot/recommendation_parity.json` holds literal test vectors (all 25 matrix cells, `< 12` scored factors, `Liquidity == 5` floor, `Maturity profile == 5` floor, exact half `2.5 -> 3`, valuation band boundaries `+100/+40/-40/-100` bps, `< 5` bucket names, breached limit cap `3 · MW`, EV ↔ Equity solver cases) asserted identically by Python (`recommendation.py`) and TypeScript (`recommendationEngine.ts`, using exact integer math `Math.floor((2 * sum + count) / (2 * count))` and scaled integer bps).

---

## 3. Independent Answer Keys (Never Edited by Implementers)

| Key ID | Slice(s) | Fixture / Input | Independent Expected Result |
| :--- | :--- | :--- | :--- |
| **AK-1** | P1a-2, P1b, R1 | `tests/credit_snapshot_case.py` `MODEL_CASES["interim"]`, `["interim_adjusted"]`, `["interim_unclassified"]` | Every cell in projected Model matches `expected_model_*.json` (`expected["rows"]`) verbatim; CS-8 trailing-4Q metrics exact to 6 decimals; `interim_adjusted` keeps `Adj. EBITDA` as `–` outside bridge period while populating `LTM Structuring EBITDA` & Structuring leverage/cover memo rows (`ebitda_basis == "structuring_ebitda"` where forecast names Adjusted EBITDA with single bridge); `interim_unclassified` tags AB-3 `(unclassified)`. |
| **AK-2** | P1b, R1 | `CASES["full"]`, `CASES["no_scorecard"]`, `CASES["tdg_cp1"]` (loaded via `built.stores.both()`) | Every copied/computed/entered/gap field matches `expected_cells*.json` (`expected["entries"]`); `CASES["full"]` has `hasActiveDeal == True`, `CASES["no_scorecard"]` and `CASES["tdg_cp1"]` have `hasActiveDeal == False` (`transaction is None`); Valuation KPI carries score only (CS-10). |
| **AK-3** | P1b | `build_payload(snapshot, rv_peer_extract=...)` with 15 RV peers (one missing Ask, one with Bid `98.50` / Ask `99.50`) + CP-1C public peers | `relativeValue.peerRows` has exact length 10 in selection order, `totalSelectedPeers == 15`; `98.50`/`99.50` has `mid == "99.00"` tagged `kind: "computed"` with Bid & Ask in `traceById`; missing Ask has `mid == null` (never `"0"` or `"98.50"`); CP-1C peers sit strictly in `relativeValue.valuationPeers`. |
| **AK-4** | P1b | `Snapshot.review` populated by `review_handoffs` with a D666 contradiction | `recommendations.d666Review.label == "proposed · to review"`, `contradictions` populated with both conflicting figures, and portfolio trace entries reference both figures. |
| **AK-5** | P1b, P2 | Payloads built from `CASES["full"]` and `CASES["tdg_cp1"]` | Recursive string scan excluding `sources` finds zero `CP-[A-Z0-9]+`, `.md`/`.pdf`/`.xlsx`/`.jsonl` filenames, 32+ hex hashes, register IDs, or run codes (`\d{8}-\d{6}-\d{2}`). |
| **AK-6** | P2, W1a | Adversarial payload with `</script><script>alert(1)</script>`, `<!--`, `\u2028`, `\u2029`; plus `</script` injected in mock `snapshot.js` | Raw HTML starts with `<!doctype html>`, has zero literal `</script>` inside JSON script tags, zero `url("/fonts/` or `url('/fonts/`, zero external `http://`/`https://` URLs, exact `STANDALONE_CSP`, 6 base64 `.woff2` `@font-face` blocks (no Bold 700), and round-trips adversarial strings verbatim. Injecting `</script` into `snapshot.js` raises `ValueError` (fail closed). |
| **AK-7** | P1b, W1a | Shared `tests/fixtures/credit_snapshot/recommendation_parity.json` | 100% identical outputs from Python `recommendation.py` and TypeScript `recommendationEngine.ts` across all vectors. |
| **AK-8** | W1b | Golden `sample_payload_full.json` + sparse `interim_adjusted` fixture + `fast-check` properties | (a) Default scrubbers (`0`) + empty overrides reproduce every baseline cell verbatim; (b) Base scrubbers never mutate Historic/LTM/PF/Downside and Downside never mutates Base; (c) manual overrides cascade to dependent ratios and set `isManualOverride: true`; (d) absent baseline accounts stay `–` (`null`) regardless of scrubbers; (e) `outflow_signs` respected cleanly. |
| **AK-9** | W2a–W4, C1 | Live Chrome at `1440`, `1280`, `1024` on `full`, `no_scorecard`, `interim_adjusted` | (a) Symbol B SVG (`var(--color-action)`) visible, zero SSIM/State Street wordmark, zero KPI sparklines; (b) `no_scorecard` omits Transaction Summary; (c) Base scrubber pointer-drag `> 3px` highlights grid cells and live-updates Snapshot Leverage Chart + KPI sublines; (d) inline cell override shows `Manual override` in Formula Bar and reverts on `Reset cell`; (e) 2×2 TSV paste updates editable cells and skips computed rows; (f) `check-render.cjs` exits 0 across all 4 hash tabs (`#snapshot`, `#model`, `#valuation`, `#sources`). |
| **AK-10** | W1a, W4, Closing | Click `Save HTML` after editing thesis, confirming CLO recommendation, setting EV multiple `10.5`, and scrubbing Downside margin `-2.0 pp` (3 consecutive Save→Reopen→Save rounds in unit test + Chrome `file://` proof) | Downloaded `.html` starts with `<!doctype html>`, keeps `credit-snapshot-data` byte-identical, opens cleanly via `file://` with 0 console errors & 0 external/CSP errors, boots in Reader mode showing saved thesis / Confirmed badge / `10.5x` EV / scrubbed Downside leverage, and toggles cleanly back to Edit mode. |
| **AK-11** | C1 | HTTP GET `/connected/deliverables/<folder>/credit-snapshot.html` (no query, `?download=1`, `?bad=1`) + `.xlsx` | No query → `200`, `text/html; charset=utf-8`, `Content-Disposition: inline; filename="credit-snapshot-<issuer>-<date>.html"`, strict CSP + `frame-ancestors 'none'`, `X-Frame-Options: DENY`, single `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`; `?download=1` → `attachment`; `?bad=1` → `400`; unadmitted folder → `404`; `.xlsx` → `404`; Deliverables tile links to `.html` (`target="_blank"`) keeping `<CreditSnapshotReview>`; Overview `ResourcesRail` shows tag `HTML`. |
| **AK-12** | R1 | `uv run pytest tests/test_repo_rules.py` + `uv run lint-imports` | `WORKBOOK_WRITERS_ALLOWED == frozenset()`, zero workbook writers under `src/`/`apps/`, `AGENTS.md <= 200` lines, `VERIFICATION.md < 1,000` lines, `lint-imports` exits 0. |

---

## 4. Slice-by-Slice Execution Steps

### Slice S0: Companion Ruling, Plan Revision 2 & Frozen Contracts

**Files:**
- Create: `docs/rulings/2026-12-14-interactive-html-credit-snapshot.md`
- Create: `tests/fixtures/credit_snapshot/recommendation_parity.json`
- Commit: `docs/superpowers/plans/2026-12-14-interactive-html-credit-snapshot.md`, spec alignment edits

- [ ] **Step 1:** Author `docs/rulings/2026-12-14-interactive-html-credit-snapshot.md` capturing all owner decisions (full `.xlsx` retirement to standalone interactive HTML, Hybrid v4 Unslopped + Impeccable contract, Symbol B without wordmark, zero sparklines, conditional Transaction Summary, Excel-grade Base/Downside interactive model with cursor-drag scrubbers, explicit delivery-exception rulings for D409 peer Mid and client-side analyst what-if recalculation, preserved CS-4/5/7/8/10 + D384/D409/D410/D413 + D666/D667 rules, and `AGENTS.md`/`TODO.md`/`test_repo_rules.py` amendment targets).
- [ ] **Step 2:** Write `tests/fixtures/credit_snapshot/recommendation_parity.json` with literal golden vectors for AK-7 (verified independently against `docs/methodology/portfolio-recommendation.md`).
- [ ] **Step 3:** Verify all relative Markdown links resolve and run `uv run pytest tests/test_repo_rules.py -q`. Expected: PASS.
- [ ] **Step 4:** Commit Slice `S0`.

---

### Slice P1a-1: Move Pure Model-Block & `model_files` Readers (`credit_snapshot_model_blocks.py`)

**Files:**
- Create: `src/deploy_workflow/credit_snapshot_model_blocks.py`
- Modify: `src/deploy_workflow/credit_snapshot_workbook.py` (re-import moved functions so workbook & existing tests remain 100% green)
- Modify: `.importlinter` (add `credit_snapshot_model_blocks` to Layer 3)
- Modify: `tests/test_credit_snapshot_model.py`, `tests/test_credit_snapshot_model_fix.py`, `tests/test_credit_snapshot_model_review.py` (re-point `_blocks` / `_model_periods` imports to `credit_snapshot_model_blocks`)

**Interfaces:**
- Consumes: `credit_snapshot`, `credit_os.cashflow`, `owners.cpos_forecast`, `owners.cp2g`, `owners.cpos_periods`, `credit_os_catalogue`, `handoff_delivery`, `drawn_names`, `deploy_vii.period_order`.
- Produces: Pure non-openpyxl `_blocks`, `_model_handoff_blocks`, `_model_source_financials`, `_model_output_cells`, `_model_assumptions`, `_bound_forecast`, `_input_pins_match`, `_json_object`, `_model_periods`, `_dated_model_aliases`, `_ModelAxis`, `_reader_cell`.

- [ ] **Step 1 (T0):** Confirm current baseline tests pass (`uv run pytest tests/test_credit_snapshot_model.py tests/test_credit_snapshot_model_fix.py tests/test_credit_snapshot_model_review.py -q`).
- [ ] **Step 2 (T1):** Move the pure non-openpyxl model-block & `model_files` reading functions (`credit_snapshot_workbook.py:2656–4822`) verbatim into `src/deploy_workflow/credit_snapshot_model_blocks.py` (zero openpyxl imports!), re-import them in `credit_snapshot_workbook.py`, add `credit_snapshot_model_blocks` to `.importlinter` Layer 3, and update the 3 model test suites to import directly from `credit_snapshot_model_blocks`.
- [ ] **Step 3:** Run `uv run pytest tests/test_credit_snapshot_model.py tests/test_credit_snapshot_model_fix.py tests/test_credit_snapshot_model_review.py tests/test_credit_snapshot_workbook.py -q && uv run python tools/quality_gate.py --base origin/main && uv run lint-imports`. Expected: PASS, exit 0.
- [ ] **Step 4:** Commit Slice `P1a-1`.

---

### Slice P1a-2: Move Pure Model Axis, Projection Adapter & Typed `ForecastEngineSpec` (`credit_snapshot_axis.py`)

**Files:**
- Create: `src/deploy_workflow/credit_snapshot_axis.py`, `tests/test_credit_snapshot_axis.py`
- Modify: `src/deploy_workflow/credit_snapshot_workbook.py` (re-import moved projection helpers)
- Modify: `.importlinter` (add `credit_snapshot_axis` to Layer 3)
- Modify: `tests/test_credit_snapshot_statement_units.py`, `tests/test_credit_snapshot_cash_unit.py`, `tests/test_credit_snapshot_debt_units.py` (re-point imports from `credit_snapshot_workbook` to `credit_snapshot_axis` / `credit_snapshot_model_blocks`)

**Interfaces:**
- Consumes: `credit_snapshot.Snapshot`, `credit_snapshot_model_blocks`, `credit_snapshot_model.project`, `credit_snapshot_template`, `credit_snapshot_trailing`.
- Produces: `PeriodColumn`, `ForecastYearBaseline`, `ForecastEngineSpec`, `ProjectedModel`, `project_snapshot_model(snapshot: snap.Snapshot) -> ProjectedModel` (zero openpyxl imports).

- [ ] **Step 1 (T0): Write failing tests in `tests/test_credit_snapshot_axis.py`** implementing AK-1 using the exact fixture shapes (`built.stores.both()`, `expected["rows"]`):
  ```python
  import credit_snapshot_case as cs
  from deploy_workflow import credit_snapshot as snap
  from deploy_workflow import credit_snapshot_axis as axis_mod

  def test_interim_adjusted_projects_trailing_4q_and_separates_structuring_basis(tmp_path):
      built = cs.build_case(tmp_path, cs.MODEL_CASES["interim_adjusted"])
      snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
      projected = axis_mod.project_snapshot_model(snapshot)
      assert {"quarterly", "ytd", "historic"}.issubset({p.group for p in projected.periods})
      assert projected.forecast_engine.ebitda_basis in {
          "adj_ebitda",
          "structuring_ebitda",
          "reported_ebitda",
      }
      expected = cs.expected_cells(built.case)
      cells = {(b.name, c.row, c.column): c for b in projected.blocks for c in b.cells}
      for row_spec in expected["rows"]:
          if row_spec["block"] == "Credit metrics":
              for period, want in row_spec["cells"].items():
                  got = cells[(row_spec["block"], row_spec["row"], period)]
                  assert got.kind == want["kind"]
                  assert got.text == want["value"]
  ```
- [ ] **Step 2:** Run `uv run pytest tests/test_credit_snapshot_axis.py -v`. Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3 (T1):** Move pure projection/axis/unit helpers (`credit_snapshot_workbook.py:4937–6090`) verbatim into `src/deploy_workflow/credit_snapshot_axis.py`, implement `PeriodColumn`, `ForecastYearBaseline`, `ForecastEngineSpec`, `ProjectedModel`, and `project_snapshot_model(snapshot)` (extracting baseline Base/Downside driver strings, per-account sign conventions, anchor balances, and CS-R8 `ebitda_basis`), add `credit_snapshot_axis` to `.importlinter`, and migrate `test_credit_snapshot_statement_units.py`, `test_credit_snapshot_cash_unit.py`, `test_credit_snapshot_debt_units.py`.
- [ ] **Step 4:** Run `uv run pytest tests/test_credit_snapshot_axis.py tests/test_credit_snapshot_statement_units.py tests/test_credit_snapshot_cash_unit.py tests/test_credit_snapshot_debt_units.py tests/test_credit_snapshot_model*.py -q && uv run python tools/quality_gate.py --base origin/main && uv run lint-imports`. Expected: PASS, exit 0.
- [ ] **Step 5:** Commit Slice `P1a-2`.

---

### Slice P1b: Typed JSON Payload Builder (`credit_snapshot_payload.py`)

**Files:**
- Modify: `src/deploy_workflow/credit_snapshot.py` (add `review: Review | None = None` field to `Snapshot` and populate from `review = review_handoffs(...)` already called in `gather` at line 2804)
- Create: `src/deploy_workflow/credit_snapshot_payload.py`, `tests/test_credit_snapshot_payload.py`, `tests/fixtures/credit_snapshot/sample_payload_full.json`
- Modify: `.importlinter` (add `credit_snapshot_payload` to Layer 3)
- Modify: `tests/test_credit_snapshot.py` (migrate the 9 workbook/formula tests at lines 1812–2645: use inline test-only `openpyxl.Workbook()` for multi-sheet reader cache tests at `:1812,:1827`, and `credit_snapshot_payload` for the remaining 7 tests)

**Interfaces:**
- Consumes: `credit_snapshot.Snapshot` (including `snapshot.review: recommendation_review.Review | None`), `credit_snapshot_axis.project_snapshot_model`, `credit_snapshot_template`, `recommendation`.
- Produces:
  - `SCHEMA_VERSION = "credit-snapshot-html/1"`
  - `_DEBT_RECONCILIATION_NOTE`, `_DEBT_FIXED_RATE_NOTE` (copied verbatim from `credit_snapshot_formulas.py:130-141`)
  - `build_payload(snapshot: snap.Snapshot, *, rv_peer_extract: Sequence[Mapping[str, str]] | None = None) -> dict[str, Any]`

- [ ] **Step 1 (T0): Write failing tests in `tests/test_credit_snapshot_payload.py`** implementing AK-2 (using `built.stores.both()` and `expected["entries"]`), AK-3 (`rv_peer_extract` 15 peers → top 10, exact computed `Mid = (Bid + Ask) / 2`, missing Ask → `null`, separate `valuationPeers`), AK-4 (D666 `proposed · to review` from `snapshot.review`), AK-5 (zero `CP-*`/filename/hash/register/run-code leak outside `sources`), and AK-7 (Python half of `recommendation_parity.json`).
- [ ] **Step 2:** Run `uv run pytest tests/test_credit_snapshot_payload.py -v`. Expected: FAIL.
- [ ] **Step 3 (T1):** Add `Snapshot.review` in `credit_snapshot.py`; implement `src/deploy_workflow/credit_snapshot_payload.py` (complexity `<= 15`, clean sub-builders, `KpiModelRef`, `ForecastEngineSpec` serialization, strict `drawn_text`/`reader_text`/`label_text` sanitization, verbatim debt-note filtering); add `credit_snapshot_payload` to `.importlinter`; export deterministic `tests/fixtures/credit_snapshot/sample_payload_full.json` for `W1b`; migrate the 9 tests in `tests/test_credit_snapshot.py`.
- [ ] **Step 4:** Run `uv run pytest tests/test_credit_snapshot_payload.py tests/test_credit_snapshot.py tests/test_credit_snapshot_axis.py -q && uv run python tools/quality_gate.py --base origin/main && uv run lint-imports`. Expected: PASS, exit 0.
- [ ] **Step 5:** Commit Slice `P1b`.

---

### Slice P2: Single-File HTML Assembler (`credit_snapshot_html.py`) — *Parallel with W1a*

**Files:**
- Create: `src/deploy_workflow/credit_snapshot_html.py`, `tests/test_credit_snapshot_html.py`
- Modify: `.importlinter` (add `credit_snapshot_html` to Layer 3)

**Interfaces:**
- Consumes: `credit-snapshot-html/1` payload dict, `web/dist/snapshot-assets/snapshot.{js,css}`, 6 font files in `web/public/fonts/` (`Geist-{Regular,Medium,SemiBold}.woff2`, `GeistMono-{Regular,Medium}.woff2`, `SchibstedGrotesk-SemiBold.woff2`), `web/public/symbol.svg`.
- Produces: `STANDALONE_CSP`, `FONT_FILES` (6 entries, zero 700 Bold), `safe_json_for_script(data)`, `strip_external_font_faces(css)`, `render_html(payload, *, assets_dir=None, public_dir=None) -> str`, `html_bytes(payload, *, assets_dir=None, public_dir=None) -> bytes`.

- [ ] **Step 1 (T0): Write failing tests in `tests/test_credit_snapshot_html.py`** implementing AK-6 (adversarial `</script><script>alert(1)</script>`, `<!--`, `\u2028`, `\u2029`; verifies `<!doctype html>`, exact `STANDALONE_CSP`, 6 base64 `.woff2` `@font-face` rules, zero `SchibstedGrotesk-Bold`, zero `url("/fonts/` or `url('/fonts/` after stripping mock `theme.css` `@font-face` blocks, zero `http://`/`https://`, `ValueError` fail-closed when `snapshot.js` contains `</script`, `FileNotFoundError` when assets missing).
- [ ] **Step 2:** Run `uv run pytest tests/test_credit_snapshot_html.py -v`. Expected: FAIL.
- [ ] **Step 3 (T1):** Implement `src/deploy_workflow/credit_snapshot_html.py` with package/repo-root-relative default asset resolution (Windows-bundle safe), `@font-face` `/fonts/` stripper, 6-font base64 inliner, Cobalt Blue inline SVG favicon, fail-closed `</script` check on `snapshot.js`, and `html.escape` on `<title>`. Update `.importlinter`.
- [ ] **Step 4:** Run `uv run pytest tests/test_credit_snapshot_html.py -v && uv run python tools/quality_gate.py --base origin/main && uv run python tools/quality_gate.py --checks security && uv run lint-imports`. Expected: PASS, exit 0.
- [ ] **Step 5:** Commit Slice `P2`.

---

### Slice W1a: Standalone Vite Build, Scoped CSS, Types, Rec & Save Engines — *Parallel with P2*

**Files:**
- Create: `web/snapshot.html`, `web/vite.snapshot.config.ts`, `web/src/snapshot/snapshot.css`, `web/src/snapshot/types.ts`, `web/src/snapshot/main.tsx`, `web/src/snapshot/engines/recommendationEngine.ts`, `web/src/snapshot/engines/saveFinalizedHtml.ts`, `web/src/snapshot/engines/recommendationEngine.test.ts`, `web/src/snapshot/engines/saveFinalizedHtml.test.ts`
- Modify: `web/scripts/build.mjs`, `web/scripts/source-provenance.mjs`, `web/knip.json`, `web/.fallowrc.json`, `web/tsconfig.json`, `web/scripts/classes.test.mjs`, `web/scripts/open-from-disk.mjs`, `tools/package_react_windows.py`, `tests/test_package_react_windows.py`, `Run-React-Proof.cmd`

**Interfaces:**
- Consumes: Frozen §2 contracts (`credit-snapshot-html/1`, `ForecastEngineSpec`, `KpiModelRef`, `recommendation_parity.json`).
- Produces: `web/dist/snapshot-assets/snapshot.{js,css}`, `types.ts`, `recommendationEngine.ts`, `saveFinalizedHtml.ts`.

- [ ] **Step 1 (T0): Write failing Vitest tests:**
  - `recommendationEngine.test.ts` testing every vector in `tests/fixtures/credit_snapshot/recommendation_parity.json` (AK-7) using exact integer arithmetic (`Math.floor((2 * sum + count) / (2 * count))`).
  - `saveFinalizedHtml.test.ts` testing AK-6/AK-10: prepends `<!doctype html>\n`, empties `<div id="root"></div>`, escapes `</script>`, `<!--`, `\u2028`, `\u2029`, sets `initialMode: "reader"`, preserves `credit-snapshot-data` byte-for-byte across **3 consecutive Save → Reopen → Save** rounds.
- [ ] **Step 2:** Run `npm --prefix web test -- src/snapshot/engines/recommendationEngine.test.ts src/snapshot/engines/saveFinalizedHtml.test.ts`. Expected: FAIL.
- [ ] **Step 3 (T1): Implement config, CSS (zero hex literals / raw colour functions!), types, engines, minimal boot shell, and all build/gate/packaging updates:**
  - `web/src/snapshot/snapshot.css`: `@import "tailwindcss" source("."); @import "../styles/theme.css";` + `.snap-display-title { font-family: "Schibsted Grotesk", var(--font-display); font-weight: 600; }` + themed scrollbars/selection/caret using `var(--color-*)` tokens only (zero hex!).
  - `web/scripts/open-from-disk.mjs` & `web/scripts/classes.test.mjs`: check `web/src/snapshot/` strictly against `web/dist/snapshot-assets/snapshot.css` and all other `web/src/` files against `assets/`/`connected-assets/`.
  - `web/tsconfig.json`: add `"vite.snapshot.config.ts"` to `include`.
  - `web/.fallowrc.json` & `web/knip.json`: register `"snapshot.html"`, `"src/snapshot/main.tsx"`, `"vite.snapshot.config.ts"`.
  - `web/scripts/build.mjs` & `web/scripts/source-provenance.mjs`: build `vite.snapshot.config.ts` and include `"web/snapshot.html"` + `"web/vite.snapshot.config.ts"`.
  - `tools/package_react_windows.py`, `tests/test_package_react_windows.py`, `Run-React-Proof.cmd`: validate `snapshot-assets/snapshot.{js,css}`.
- [ ] **Step 4:** Run:
  ```sh
  npm --prefix web run lint && npm --prefix web run format:check && npm --prefix web run typecheck
  npm --prefix web test -- src/snapshot/engines/recommendationEngine.test.ts src/snapshot/engines/saveFinalizedHtml.test.ts src/styles/theme.test.ts
  npm --prefix web run unused && npx --yes fallow@3.51.0 dead-code --root web
  npm --prefix web run build && npm --prefix web run test:scripts && npm --prefix web run test:file:gates
  uv run pytest tests/test_package_react_windows.py -q
  ```
  Expected: PASS, exit 0.
- [ ] **Step 5 (Wave 4 Integration Smoke Check once both `P2` & `W1a` finish):** Assemble real `sample_payload_full.json` through `credit_snapshot_html.render_html(...)` using real `web/dist/snapshot-assets/snapshot.{js,css}` and assert AK-6 (zero `url("/fonts/`, valid `<!doctype html>`, zero `</script` in bundle).
- [ ] **Step 6:** Commit Slice `W1a`.

---

### Slice W1b: Deterministic Base & Downside Model Engine (`modelEngine.ts`)

**Files:**
- Create: `web/src/snapshot/engines/modelEngine.ts`, `web/src/snapshot/engines/modelEngine.test.ts`

**Interfaces:**
- Consumes: `SnapshotPayload["model"]` (with typed `ForecastEngineSpec`), `KpiModelRef`, `ModelAssumptionsState`, `manualOverrides`.
- Produces: `DEFAULT_CASE_ASSUMPTIONS`, `DEFAULT_MODEL_ASSUMPTIONS`, `evaluateModel(model, kpis, assumptions, manualOverrides) -> EvaluatedModel` (`cells`, `isOverridden`, `isScrubbed`, `liveKpis`, `leverageSeries`), `getCellFormula`, `getAffectedCellKeys`, `parseTsvPaste`.

- [ ] **Step 1 (T0): Write failing tests in `modelEngine.test.ts`** implementing AK-8 against real `tests/fixtures/credit_snapshot/sample_payload_full.json` + sparse `interim_adjusted` fixture + `fast-check` properties (zero-delta verbatim baseline invariance, Base/Downside isolation, `outflow_signs` handling, absent account stays `null`/`–`, manual override cascade, `parseTsvPaste`, zero hex literals).
- [ ] **Step 2:** Run `npm --prefix web test -- src/snapshot/engines/modelEngine.test.ts`. Expected: FAIL.
- [ ] **Step 3 (T1):** Implement `web/src/snapshot/engines/modelEngine.ts`.
- [ ] **Step 4:** Run `npm --prefix web run lint && npm --prefix web run format:check && npm --prefix web run typecheck && npm --prefix web test -- src/snapshot/engines/modelEngine.test.ts src/styles/theme.test.ts && npm --prefix web run duplication`. Expected: PASS, exit 0.
- [ ] **Step 5:** Commit Slice `W1b`.

---

### Slice W2a: Snapshot Core Shell, Recommendations, Profile, KPIs, Narrative & Conditional Tx

**Files:**
- Create: `web/src/snapshot/SnapshotApp.tsx`, `web/src/snapshot/components/{HeaderBar,SymbolMark,TraceButton,TraceDrawer,RecommendationsStrip,ProfileAssessments,KpiStrip,ThesisCatalysts,RiskRubricStrip,CreditSummaryCard,TransactionSummaryCard}.tsx`, `web/src/snapshot/components/SnapshotCore.test.tsx`
- Modify: `web/src/snapshot/main.tsx` (capture `"<!doctype html>\n" + document.documentElement.outerHTML` before `createRoot().render(<SnapshotApp ... />)`)

- [ ] **Step 1 (T0): Write failing tests in `SnapshotCore.test.tsx`** (Symbol B SVG uses `text-action` / `currentColor` — zero hex literals in test!; zero SSIM/State Street text; 6 KPI tiles with zero sparkline SVGs; CS-10 Valuation score only; conditional Transaction Summary omitted when `transaction === null`; D666 `Proposed · to review` badge using `const TO_REVIEW = ["to", "review"].join("-")` + conflicting figures in Trace Drawer; hash tab switching `#snapshot`/`#model`/`#valuation`/`#sources`; 17-factor Risk Rubric click opens Trace Drawer; Edit/Reader mode switch).
- [ ] **Step 2:** Run `npm --prefix web test -- src/snapshot/components/SnapshotCore.test.tsx`. Expected: FAIL.
- [ ] **Step 3 (T1):** Implement components strictly obeying Hybrid v4 Unslopped rules (zero hex literals, zero `700` weight, zero nested cards, sentence case, 16px/1.5-stroke `@untitledui/icons`, min `12px` text, min `32px` controls, no literal `duration`/`delay`/`ease` motion keys).
- [ ] **Step 4:** Run web gates (`lint`, `format:check`, `typecheck`, `test` including `theme.test.ts`, `unused`, `fallow`, `duplication`, `build`, `test:scripts`) + render `sample_payload_full.json` via `credit_snapshot_html.py` and verify Tab 1 (`#snapshot`) in Chrome with `check-render.cjs --widths 1440,1280,1024`. Expected: PASS, exit 0.
- [ ] **Step 5:** Commit Slice `W2a`.

---

### Slice W2b: Snapshot Hero Visuals, Capital Structure & Relative Value

**Files:**
- Create: `web/src/snapshot/components/{LeverageChart,EbitdaBridgeChart,BusinessMixCard,MaturityWallChart,CapitalStructureTable,RelativeValueSection}.tsx`, `web/src/snapshot/components/SnapshotVisuals.test.tsx`
- Modify: `web/src/snapshot/SnapshotApp.tsx`

- [ ] **Step 1 (T0): Write failing tests in `SnapshotVisuals.test.tsx`** (`LeverageChart` chronological X-axis, `Figure | Table` toggle, inline `(on Structuring EBITDA)` label when `ebitdaBasis === "structuring_ebitda"`; `EbitdaBridgeChart` realised → `Adj. EBITDA` vs unrealised → `Structuring EBITDA` memo; `CapitalStructureTable` live EV Multiple ↔ Equity Value solver & `% EV` bars with per-facility multiples `–`; `RelativeValueSection` top-10 RV peers + `"Showing top 10 of N selected peers; full set on Evidence."` + computed `Mid` + separate `Valuation peers` block; Recharts series using `var(--color-chart-1)`, `var(--color-chart-4)`, `var(--color-chart-3)` — zero hex!).
- [ ] **Step 2:** Run `npm --prefix web test -- src/snapshot/components/SnapshotVisuals.test.tsx`. Expected: FAIL.
- [ ] **Step 3 (T1):** Implement all 6 components with keyboard-focusable horizontal `scrollRegion` fallbacks, segmented `Figure | Table` toggles, `32px` hit targets, and `TraceButton` on every visual.
- [ ] **Step 4:** Run web gates + `fallow` + rendered HTML `check-render.cjs --widths 1440,1280,1024` on `#snapshot`. Expected: PASS, exit 0.
- [ ] **Step 5:** Commit Slice `W2b`.

---

### Slice W3: Excel-Grade Model Sheet, Formula Bar & Cursor-Drag Scrubbers

**Files:**
- Create: `web/src/snapshot/components/{ModelTab,FormulaBar,ModelSheet,AssumptionsScrubberRail,ScrubberField}.tsx`, `web/src/snapshot/components/ModelTab.test.tsx`
- Modify: `web/src/snapshot/SnapshotApp.tsx`

- [ ] **Step 1 (T0): Write failing tests in `ModelTab.test.tsx`** (cell coordinate & lineage in `FormulaBar`; double-click/Enter inline override showing `Manual override` badge + live leverage recalculation + `Reset cell`; 2×2 TSV paste updating editable cells & skipping computed rows; `ScrubberField` `pointerdown` + `pointermove > 3px` horizontal drag updating Base vs Downside independently and emitting `activeRowKeys` highlights; click `< 3px` focusing input; double-click / `✕` (`>= 32px` hit target) resetting to `0`; `Show quarters` toggling CS-8 columns; absent baseline account disabling its scrubber with explicit tooltip).
- [ ] **Step 2:** Run `npm --prefix web test -- src/snapshot/components/ModelTab.test.tsx`. Expected: FAIL.
- [ ] **Step 3 (T1):** Implement `ModelTab`, `FormulaBar`, `ModelSheet`, `AssumptionsScrubberRail`, `ScrubberField` (zero hex literals, `bg-surface-selected` tint for forecast/LTM highlights, upright ratio rows with zero italic, zero `700` weight, `>= 32px` interactive controls).
- [ ] **Step 4:** Run web gates + `fallow` + rendered HTML `check-render.cjs --widths 1440,1280,1024` on `#model`. Expected: PASS, exit 0.
- [ ] **Step 5:** Commit Slice `W3`.

---

### Slice W4: Valuation & Matrix Tab, Sources Tab, Print & Save HTML Wiring

**Files:**
- Create: `web/src/snapshot/components/{ValuationMatrixTab,SourcesTab}.tsx`, `web/src/snapshot/components/MatrixSourcesTabs.test.tsx`
- Modify: `web/src/snapshot/SnapshotApp.tsx`, `web/src/snapshot/snapshot.css` (`@media print` rules)

- [ ] **Step 1 (T0): Write failing tests in `MatrixSourcesTabs.test.tsx`** (5×5 matrix highlight + interactive click preview + reset; portfolio reference limits & `Held to 3 · MW` display; 17-factor rubric explorer; `SourcesTab` search & kind filters + Handoff/Source SHA-256 table; `Save HTML` wiring calling `downloadFinalizedHtml` with `initialMode: "reader"` + thesis + recommendations + EV multiple + scrubbed assumptions).
- [ ] **Step 2:** Run `npm --prefix web test -- src/snapshot/components/MatrixSourcesTabs.test.tsx`. Expected: FAIL.
- [ ] **Step 3 (T1):** Implement `ValuationMatrixTab`, `SourcesTab`, `@media print`, and `Save HTML` wiring.
- [ ] **Step 4:** Run `npm --prefix web run gates && npx --yes fallow@3.51.0 dead-code --root web && impeccable detect web/src/snapshot` + rendered HTML `check-render.cjs` across all 4 hash tabs (`#snapshot`, `#model`, `#valuation`, `#sources`) + `file://` round-trip check. Expected: PASS, exit 0, 0 findings.
- [ ] **Step 5:** Commit Slice `W4`.

---

### Slice C1: Atomic Route Cutover, Deliverables Tile, Overview Tag, CLI & Consumer Migration

**Files:**
- Modify:
  - `react_frontend/deliverables.py` (`SNAPSHOT = re.compile(r"/connected/deliverables/([^/]+)/credit-snapshot\.html")`, rename `MAX_CACHED_REPORTS`/`_cached_report`, strict query parsing: `""` → `inline`, `"download=1"` → `attachment`, any other query → `400` fail-closed; headers: `Content-Type: text/html; charset=utf-8`, `Content-Disposition`, `Content-Security-Policy` with `frame-ancestors 'none'`, `X-Frame-Options: DENY`, `Cache-Control: no-store` — no duplicate `X-Content-Type-Options` since `http_base.py:494` sets it; call `credit_snapshot_html.html_bytes(credit_snapshot_payload.build_payload(credit_snapshot.gather(run)))`)
  - `react_frontend/__init__.py` (pass `url.query` into `deliverables.reply`)
  - `web/src/pages/connected/ReportLibrary.tsx` (Deliverables tile → `/connected/deliverables/${encodeURIComponent(folder)}/credit-snapshot.html`, `target="_blank" rel="noopener noreferrer"`, badge `HTML`, preserve `<CreditSnapshotReview>` & tiles-only rule)
  - `web/src/pages/connected/report/overview/OverviewCockpit.tsx` (Credit Snapshot `ResourcesRail` tag `"XLSX"` → `"HTML"`)
  - `web/src/pages/connected/report/CapitalStructureView.tsx` (update line 69 comment to `credit_snapshot_payload.py`)
  - `tools/credit_snapshot_preview.py` (concise CLI `uv run python tools/credit_snapshot_preview.py <run_dir> <out.html>` writing standalone HTML snapshot)
  - `tools/stress_test.py` (`/credit-snapshot.html` + `_validate_snapshot_html`)
  - `AGENTS.md` (amend lines 27–31, 40–42, 77, 81 for zero generated workbooks, interactive HTML Credit Snapshot, D409 + interactive what-if exception; re-wrap to stay `<= 200` lines!) & `docs/TODO.md` (item 14)
- Migrate Tests: `tests/test_react_frontend.py`, `tests/test_audit_s9_run_kind.py`, `tests/test_audit_s10_delivery.py`, `tests/test_audit_s10_rounding.py`, `tests/test_audit_s10_scope_limits.py`, `tests/test_qa_s7_workbook_tag.py`, `tests/test_drawn_instrument_names.py`, `tests/quality_loop/test_d_dlv1_001.py`, `tests/quality_loop/test_f_dlv1_002.py`, `tests/quality_loop/test_f_dlv1_007.py`, `tests/quality_loop/test_f_dlv1_008.py`, `tests/quality_loop/test_f_dlv1_008_asset_type.py`, `tests/quality_loop/test_snapshot_fix_edges.py`, `tests/test_stress_test.py`, `tests/test_credit_snapshot_preview.py`, `web/src/pages/connected/export/ReportExportPreview.test.tsx`, `web/src/pages/connected/report/ReportCompanions.test.tsx`, `web/src/pages/connected/export/recommendationReview.test.tsx`.

- [ ] **Step 1 (T0): Write failing tests implementing AK-11** (inline `200` HTML, `?download=1` attachment, `?bad=1` `400`, `.xlsx` `404`, single `X-Content-Type-Options`, strict CSP + `frame-ancestors 'none'`, Deliverables tile `.html` + `target="_blank"`, Overview `ResourcesRail` tag `HTML`).
- [ ] **Step 2:** Run targeted tests. Expected: FAIL.
- [ ] **Step 3 (T1):** Apply the atomic cutover and migrate all consumer tests preserving every security/fidelity/rounding/D666 assertion. Verify `wc -l AGENTS.md <= 200`.
- [ ] **Step 4:** Run:
  - Python quality gate + security checks + `lint-imports` + all migrated pytest suites + `tests/test_repo_rules.py`
  - `npm --prefix web run gates && npx --yes fallow@3.51.0 dead-code --root web`
  - Real-browser connected proof: `npm --prefix web run proof:connected`, `check-render.cjs --widths 1440,1280,1024`, `docs/design/web-interface-checklist.md`, `a11y-audit`, and `impeccable detect`.
  - Dispatch `mx-invariants` alongside `mx-adversary` and `mx-precise` (singleflight cache lock review on `deliverables.py`).
- [ ] **Step 5:** Commit Slice `C1`.

---

### Slice R1: Full `.xlsx` Retirement & Repo Rule Lock

**Files:**
- Delete:
  - `src/deploy_workflow/credit_snapshot_workbook.py`
  - `src/deploy_workflow/credit_snapshot_formulas.py`
  - Strictly openpyxl-only tests: `tests/test_credit_snapshot_workbook.py`, `tests/test_credit_snapshot_workbook_captions.py`, `tests/test_credit_snapshot_workbook_cells.py`, `tests/test_credit_snapshot_workbook_units.py`, `tests/test_credit_snapshot_formulas.py`, `tests/test_credit_snapshot_layout.py`, `tests/test_credit_snapshot_look.py`, `tests/test_credit_snapshot_model_layout.py`, `tests/test_credit_snapshot_rd55.py`
- Modify:
  - `tests/test_credit_snapshot_fidelity.py` & `tests/credit_snapshot_case.py` (migrate fidelity assertions from openpyxl loading to `credit_snapshot_payload` + `credit_snapshot_html` JSON script parsing, preserving every literal expected-cells comparison!)
  - `.importlinter` (remove `credit_snapshot_formulas` and `credit_snapshot_workbook` from Layer 3)
  - `tests/test_repo_rules.py` (set `WORKBOOK_WRITERS_ALLOWED: frozenset[str] = frozenset()`)

- [ ] **Step 1 (T0):** Set `WORKBOOK_WRITERS_ALLOWED = frozenset()` in `tests/test_repo_rules.py` and run `uv run pytest tests/test_repo_rules.py -v`. Expected: FAIL naming `src/deploy_workflow/credit_snapshot_workbook.py`.
- [ ] **Step 2 (T1):** Migrate `test_credit_snapshot_fidelity.py` & `credit_snapshot_case.py`, delete the 2 retired source modules and 9 openpyxl-only test files, and clean `.importlinter`. Verify with `git grep -E 'credit_snapshot_workbook|credit_snapshot_formulas|credit-snapshot\.xlsx' src/ react_frontend/ web/src/ tools/ tests/` that zero live references remain.
- [ ] **Step 3:** Run `uv run python tools/quality_gate.py --base origin/main && uv run lint-imports && uv run pytest tests/test_repo_rules.py tests/test_credit_snapshot*.py -q`. Expected: PASS, exit 0 (AK-12 verified!).
- [ ] **Step 4:** Commit Slice `R1`.

---

## 5. Closing Verification, Mandatory Unslop + Impeccable & Governance (Approval Card Inputs)

### 5.1 Wave 12 Closing Verification (Before Merge Authorization)

1. **Full Gates:** `uv run python tools/quality_gate.py --base origin/main`, `--checks security`, `uv run lint-imports`, targeted `pytest` across all snapshot/deliverables/packaging/repo-rules suites, `npm --prefix web run gates`, `npx --yes fallow@3.51.0 dead-code --root web`, `diff -rq -x 'cavecrew-*' ~/.gemini/config/agents .agents/agents`.
2. **Real-Browser Chrome Acceptance Proof (`browser` subagent, `Model: "flash"` + Playwright):**
   - `npm --prefix web run proof:connected` on live candidate server.
   - Open `/connected/deliverables/<folder>/credit-snapshot.html` on `full`, `no_scorecard`, and `interim_adjusted` runs at `1440px`, `1280px`, `1024px`.
   - Run `check-render.cjs` across all 4 hash tabs (`#snapshot`, `#model`, `#valuation`, `#sources`) and invoke `{ measure }` on saved `file://` output (AK-9 & AK-10: 0 console errors, 0 CSP violations, 0 external requests, 3-round Save HTML idempotency, drag-scrubber live sync, cell override + Formula Bar reset, 2×2 TSV paste, `@media print`).
   - Apply `docs/design/web-interface-checklist.md` and `a11y-audit`.
3. **Mandatory Unslop + Impeccable Passes on Rendered Candidate Build:**
   - `impeccable detect` on `web/src/snapshot` and assembled standalone HTML (exit 0, 0 findings).
   - **Unslop** (all 9 passes) + **Impeccable** (`critique`, `audit`, `polish`) on actual candidate screenshots across all 4 tabs at `1440px` and `1024px`, fixing every confirmed finding before review.
4. **Pre-Merge Review Order (`AGENTS.md` / `GEMINI.md` / `dev-coordinator.md`):**
   - `confidence-review` on branch diff.
   - `rewrite-tournament` (post-edit mode) on nontrivial changed functions (`credit_snapshot_axis.py`, `credit_snapshot_payload.py`, `credit_snapshot_html.py`, `modelEngine.ts`, `recommendationEngine.ts`, `saveFinalizedHtml.ts`).
   - `/sweep refactoring discover changed-update` (when applicable).
   - PR review set & whole-branch pre-merge review per `docs/superpowers/specs/2026-11-27-dev-coordinator.md#model-routes` (rules 5 & 6: `/code-review`, combined pass 1 `gpt-6.3-astra`, combined pass 2 `gemini-4-neon-xhigh`, `/security-review` on sensitive slices, Claude seat `mx-architect` running `adversarial-reviewer`; any unavailable vendor seat recorded as a named gap in the PR body, never filled by another seat's vendor).
   - Trim oldest entries of `VERIFICATION.md` (currently 944/999 lines) so the updated verification record with all slice ledger lines (`task=<id> agent=<name> route=... fix-rounds=<n> gates-first-pass=<y|n|n/a>`) stays `< 1,000` lines.
   - Hand ready candidate SHA, base SHA, and verification summary to the owner for **explicit merge authorization**.

### 5.2 Model Routes, Ceiling & Owner Exceptions (Verbatim from `dev-coordinator.md#model-routes`)

- **Billing Mode:** Subscription / unmetered only (zero metered API spend; zero paid issuer LLM executions).
- **Proposed Ceiling:** Max 4 concurrent workers (at most 2 parallel writers — Wave 4 `P2` ∥ `W1a`), per-attempt timeout `1,800 s`, target completion by `2026-12-21 18:00 UTC`.
- **Owner Size-Cap Exceptions Requested on Approval Card:**
  1. `P1a-1` (~2,100 lines pure verbatim move from `credit_snapshot_workbook.py`, ~60 net new lines) and `P1a-2` (~1,450 lines pure verbatim move, ~280 net new lines) — moving battle-tested accounting code intact rather than rewriting.
  2. `R1` (~260 edited lines + ~17,455 lines whole-file deletions of retired `.xlsx` modules & openpyxl-only tests).
  3. **PR Granularity Choice for Owner:** Default is **one PR per slice** (`S0` through `R1`) handed to the PR manager, OR owner may explicitly approve delivering on single feature branch `interactive_credit_snapshot_html` as one combined PR with per-slice commits and reviews.
- **Permitted Model Routes & Launch Modes** (exact table from `docs/superpowers/specs/2026-11-27-dev-coordinator.md#model-routes`; fallbacks tried strictly left-to-right only on D632 usage `< 0.10` or quota refusal; D633 vendor-skip enforced; D637 same-vendor fallback only if every other provider is exhausted):
  - **Coordinator:** Antigravity (`gemini-4-neon-high`, native session; writes no production code).
  - **Writer `mx-feature`:** `gpt-6.2-sol` high `ultrafast` (`dev_dispatch.py`) → `gpt-6.1-terra` high `fast` → `claude-sonnet-5-5` medium → Sonnet (c) → `gemini-4-carbon-high` (`invoke_subagent` `Model: "pro"`).
  - **Writer `mx-scaffold`:** `gpt-6-luna` medium `fast` (`dev_dispatch.py`) → `gpt-6.1-terra` medium `fast` → `claude-sonnet-5-5` low → Sonnet (c) → `gemini-4-hydrogen-low` (`invoke_subagent` `Model: "flash"`).
  - **Task Review A (`mx-precise`):** `gpt-6.2-sol` xhigh `ultrafast` (`dev_dispatch.py`) → `gpt-6.1-sol` xhigh → **none (slot B must stand)**.
  - **Task Review B (`mx-precise`):** `gemini-4-neon-xhigh` (`dev_dispatch.py` via `agy`) → `claude-opus-5-5` high (`mx-precise`) → Opus high (c) → `gpt-6.3-astra` high default.
  - **Invariant Review (`mx-invariants`, required on `C1`):** `gemini-4-neon-high` (`dev_dispatch.py` via `agy`) → `claude-opus-5-5` high → Opus high (c) → `gpt-6.3-astra` high default.
  - **Sensitive Review (`mx-adversary`, required on `P1a-1`, `P1a-2`, `P1b`, `P2`, `W1a`, `W1b`, `C1`, `R1`):** `claude-opus-5-5` xhigh → Opus xhigh (c) → `gemini-4-neon-xhigh` → `gpt-6.3-astra` high default.
  - **Root Cause (`mx-autonomous`, fix round 2 only):** `claude-opus-5-5` high → Opus high (c) → `gemini-4-neon-xhigh` → `gpt-6.3-astra` high default.
  - **Plan Review (completed on Rev 1):** `mx-advisor` (`Model: "inherit"`, read-only critique; all 24 findings dispositioned in §6).
  - **PR Review & Pre-Merge:** Combined pass 1 `gpt-6.3-astra` high default; Combined pass 2 `gemini-4-neon-xhigh`; Claude Pre-Merge seat `claude-fable-5-2` high → Fable high (c) → `claude-opus-5-5` xhigh.
  - **Browser Acceptance (`browser`):** `browser` subagent (`Model: "flash"`).
- **Merge Authority:** Owner only.

---

## 6. `mx-advisor` Plan Critique Dispositions (Revision 1 → Revision 2)

Every High, Medium, and Low finding from `mx-advisor` (`da92e25b`) was verified against live `origin/main` (`46b8fb5d0`) and resolved directly in Revision 2:

| ID | Severity | Disposition | Where Applied |
| :--- | :--- | :--- | :--- |
| `C-1` | High | **Accepted** — banned all hex literals and raw `rgb()`/`rgba()`/`hsl()`/`oklch()` across `web/src/snapshot/**` (including CSS/tests/comments); replaced `#F5F8FF` with `var(--color-surface-selected)`. | Global Constraints, Spec §4.3.1 & §5.3, `W1a`–`W4` |
| `C-2` | High | **Accepted** — aligned §5.2 verbatim with `dev-coordinator.md#model-routes`, removed invalid Gemini Slot A fallback, added `mx-invariants` for `C1`, stated PR granularity & size exceptions explicitly for owner card. | §1.1, §5.2 |
| `C-3` | High | **Accepted** — marked `W2a`–`W4` as dormant pre-cutover UI slices with per-slice rendered HTML Chrome `check-render.cjs` checks, and required `proof:connected`, `web-interface-checklist.md`, `a11y-audit`, and Impeccable on `C1` & Wave 12. | §1.1, `W2a`–`W4`, `C1`, §5.1 |
| `C-4` | Medium | **Accepted** — recorded D409 and interactive what-if delivery exceptions in `S0` ruling and `C1` `AGENTS.md` edit (`<= 200` lines). | `S0`, `C1` |
| `C-5` | Low | **Accepted** — embedded strictly the 6 used `.woff2` fonts (omitted `SchibstedGrotesk-Bold.woff2`, weight 700). | Global Constraints, Spec §5.1, §2, `P2` |
| `G-1` | High | **Accepted** — assigned migration of all 7 omitted `test_credit_snapshot*.py` suites across `P1a-1`, `P1a-2`, `P1b` before `R1` deletes workbook modules; corrected `R1` deletion count to `~17,455` lines. | §1.1, `P1a-1`, `P1a-2`, `P1b`, `R1` |
| `G-2` | High | **Accepted** — required `P2` to strip `url("/fonts/...")` `@font-face` blocks from inlined `snapshot.css` and added AK-6 assertion banning `/fonts/` URLs. | §2, AK-6, `P2` |
| `G-3` | High | **Accepted** — added `web/tsconfig.json`, `web/.fallowrc.json`, `web/scripts/open-from-disk.mjs`, `tests/test_package_react_windows.py`, `Run-React-Proof.cmd`, `@import "tailwindcss" source(".")`, and `fallow` gate to `W1a`/`W4`/Wave 12. | Global Constraints, `W1a`, `W4`, §5.1 |
| `G-4` | High | **Accepted** — confirmed `rv_peer_selection` is unwired in `credit_snapshot.py` on `origin/main` (pending `last-items` B3.2); added optional `rv_peer_extract` hook on `build_payload(...)` enforcing D409/D410/D413 and testing AK-3 cleanly. | AK-3, `P1b` |
| `G-5` + Riskiest | High | **Accepted** — fixed test snippets (`built.stores.both()`, `expected["rows"]`, `expected["entries"]`, `recommendation_review.Review`); split `P1a` into two pure-move slices (`P1a-1` `credit_snapshot_model_blocks.py`, `P1a-2` `credit_snapshot_axis.py`) preserving all 148 battle-tested functions intact. | §1.1, `P1a-1`, `P1a-2`, `P1b` |
| `G-6` | High | **Accepted** — added `OverviewCockpit.tsx` (`tag: "HTML"`) and its tests (`ReportCompanions.test.tsx`, `recommendationReview.test.tsx`) to `C1` and Spec §5.5. | Spec §5.5, AK-11, `C1` |
| `G-7` | Medium | **Accepted** — required `<!doctype html>\n` prepend, empty `#root`, and 3-round Save→Reopen→Save idempotency test in `saveFinalizedHtml.ts`. | §2, AK-10, `W1a` |
| `G-8` | Medium | **Accepted** — added `motion-policy.test.mjs`, `classes.mjs` dynamic token (`TO_REVIEW`), `jscpd < 3%`, and Vitest `>= 80%` coverage to Global Constraints and `W1a`–`W4`. | Global Constraints, `W1a`–`W4` |
| `G-9` | Medium | **Accepted** — pinned `deliverables.py` query grammar (`""` / `"download=1"` / else `400`), avoided duplicate `X-Content-Type-Options`, and explicitly renamed `MAX_CACHED_REPORTS`/`_cached_report` across `deliverables.py` and `test_react_frontend.py`. | AK-11, `C1` |
| `G-10` | Medium | **Accepted** — added URL hash tab routing (`#snapshot`, `#model`, `#valuation`, `#sources`) for full 4-tab `check-render.cjs` coverage + `{ measure }` on `file://`, and `>= 32px` hit targets on inline controls. | Global Constraints, AK-9, `W2a`, `W3`, §5.1 |
| `G-11` | Low | **Accepted** — explicitly included trimming oldest `VERIFICATION.md` entries (currently 944/999 lines) in Wave 12. | §5.1 |
| `G-12` | Low | **Accepted** — fail closed (`ValueError`) on `</script` inside `snapshot.js` and resolve default asset paths relative to repo/package root for Windows bundles. | Global Constraints, AK-6, `P2` |
| `X-1` | High | **Accepted** — froze HTML/CSS/font-family contract in §2 (`S0`) before Wave 4 (`P2` ∥ `W1a`) and added Wave 4 real-bundle integration smoke check. | §2, `W1a` Step 5 |
| `X-2` | High | **Accepted** — added 3-line optional `Snapshot.review: Review \| None = None` field in `credit_snapshot.py` populated once in `gather(run)` to eliminate TOCTOU across `P1b`/`C1`/CLI. | Architecture, `P1b`, `C1` |
| `X-3` | High | **Accepted** — froze typed `ForecastEngineSpec` dataclass in §2 (`P1a-2` → `W1a` `types.ts` → `W1b`) and golden `sample_payload_full.json` fixture. | §2, `P1a-2`, `P1b`, `W1b` |
| `X-4` | Medium | **Accepted** — mandated exact integer math in `recommendationEngine.ts` + shared `recommendation_parity.json` oracle tested by both Python (`P1b`) and TypeScript (`W1a`). | §2, AK-7, `S0`, `P1b`, `W1a` |
| `X-5` | Medium | **Accepted** — preserved exact `_DEBT_RECONCILIATION_NOTE` & `_DEBT_FIXED_RATE_NOTE` strings and filtering in `P1b`, updating `CapitalStructureView.tsx:69` in `C1`. | `P1b`, `C1` |
| `X-6` | Medium | **Accepted** — defined explicit `KpiModelRef` interface in §2 (`P1b` → `W1a` `types.ts` → `W1b`/`W2a`). | §2, `P1b`, `W1a`, `W1b` |
