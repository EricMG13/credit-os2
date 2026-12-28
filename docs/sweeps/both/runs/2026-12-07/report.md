# Final Sweep Report (`both`: Refactoring + Optimization) · Section `app` · 8 December 2026

## 1. Run Identity & Governance

- **Branch:** `app_performance_optimization_sweep` (local only — **not pushed, not merged** per `OD-6`)
- **Sweep Base SHA:** `799803503792f168e4dc1f9679ade54f3e7dd6ef` (`origin/main` at launch; tree `4301f53764bd23578bcc9baa9dc8e75cbe178cf5`)
- **Sealed Stage A SHA:** `5139d3d2cb9dbd97b55e63caa5e00b68ef66df9e` (tree `c5ed1e39a42abde38f0071c3ee1779c3a954412c`)
- **Final Code SHA:** `6c58e8f45` (`7` code commits; note upstream `origin/main` moved separately to `36c44d80d` during execution — reconcile via merge commit before PR merge on owner instruction)
- **Scope:** Connected application (`web/`, `react_frontend/`, `apps/issuer-library/`, excluding Signal news per `OD-1`). Zero paid/live provider spend (`USD 0`, `OD-3`), zero new dependencies/pins (`OD-5`), zero `*.answerKey.test.*` edits.
- **Owner Rulings Applied:** `D-REF-006 = YES` (`SW-22`), `D-REF-007 = YES` (`SW-21`), `D-PERF-007 = NO` (`npm run build` unchanged), `xloop = no`.

## 2. Headline Improvements

### Stage A — Refactoring & Confirmed Defects (`799803503` → `5139d3d2c`)
- **Overview & chart seam decoupling (`REF-001`):** Extracted `legacyForecastGrid.ts`, `purposeReportMeta.ts`, `reportExportMeta.ts`, and `RunSwitcher.tsx`, eliminating all transitive Recharts imports from `overview/`.
- **Complexity reduction (`REF-002`, `REF-003`):** Decomposed the top 3 TypeScript McCabe outliers: `RunProgress` (`CC 82 -> 9`, max `18`), `Monitor` (`CC 60 -> 5`, max `16`), and `MonitorRatingTabbedCard` (`CC 55 -> 10`, max `14`).
- **Clone & suppression ratchets (`REF-004`, `REF-005`):** Removed 4 production clone pairs (`jscpd` `2.80% -> 2.78%`, `904 -> 900` clones); ratcheted `react_frontend/` `# type: ignore` `1 -> 0`, `# noqa: PLR0913` `6 -> 5`, and `.fallowrc.json` warnings `1 -> 0`.
- **Defect fixes (`REF-006`, `REF-007`):** Fixed saved-vs-used limitation deduplication in `gapReader.ts` and `nextEventComparator` non-transitivity in `libraryTable/model.ts`, each landed with a causal TDD test.

### Stage B — Verified Optimizations (`5139d3d2c` → `6c58e8f45`)
- **Frontend bundle & runtime (`PERF-001`, `PERF-005`, `PERF-008`):**
  - `ReportLibrary-*.js`: **`1,566.8 KiB -> 236.4 KiB` raw (`-84.9%`)** / **`480.1 KiB -> 79.0 KiB` gz9 (`-83.6%`)**; Overview JS transferred **`2,422.1 -> 1,065.7 KiB` raw (`-56.0%`)**; `ReportLibrary`, `Forecast` (`113.2 KiB`), and `Evidence` (`91.1 KiB`) all carry **zero static Recharts imports**.
  - `scale120/report_overview`: ready **`241.3 -> 144.1 ms` (`-40.3%`)**, LCP **`320 -> 224 ms` (`-30.0%`)**, heap **`12.86 -> 10.58 MiB` (`-17.7%`)**, API start **`153.5 -> 66.5 ms` (`-56.7%`)**.
  - `scale120/report_forecast`: ready **`313.5 -> 145.5 ms` (`-53.6%`)**, LCP **`316 -> 224 ms` (`-29.1%`)**, heap **`12.90 -> 10.71 MiB` (`-17.0%`)**, API start **`156.2 -> 65.2 ms` (`-58.3%`)**.
  - `scale120/library`: script **`193.1 -> 165.5 ms` (`-14.3%`)**, long task **`165 -> 92 ms` (`-44.2%`)**, API start **`84.7 -> 64.6 ms` (`-23.7%`)**.
  - `PERF-006` (lazy `AdminConsole`) saved `-7.80 KiB` (< `10 KiB` threshold) and was cleanly reverted.
- **Backend & Coverage v2 (`PERF-002`, `PERF-003`, `PERF-004`, `PERF-009`, `PERF-010`):**
  - `admission_published_hit_120`: peak alloc **`71,324.9 -> 517.2 KiB` (`-99.3%`)**, median **`39.67 -> 35.51 ms` (`-10.5%`)**; cold-miss regression caught and fixed (`5628e8a96`) back within noise (`401.44 ms`).
  - `library_index_120`: **`44.98 -> 39.10 ms` (`-13.1%`)** and **`-99.3%`** peak alloc; `live_builder_universe_120`: **`48.16 -> 41.57 ms` (`-13.7%`)** and **`-99.3%`** peak alloc.
  - `sources.scoped` on admitted 120-run/88,080-chip publication: **`9.586 -> 0.213 ms` (`-97.8%`, 45× faster)** via `MappingProxyType` index under `admission._LOCK`.
  - Coverage v2 (`PERF-004`): `coverage_v2_query_miss_120_real` **`0.93 -> 0.51 ms` (`-45.7%`)**; `perf-1000` cold filter miss **`44.15 -> 40.04 ms` (`-9.3%`)**; `perf-1000` same-cohort pagination **`21.98 ms` (`-50.2%`, 2.0× faster)** with strict tenant/watchlist/sort/purge isolation.
  - Legacy `coverage.py:_order`: `1,312 -> 48` `asOf` reads (`-96.3%`).

## 3. Verification & Review Summary

- **Gates (all exit `0`):** `tools/quality_gate.py --base 799803503` (`0` findings), `quality_gate.py --checks security` (`0`), `mypy react_frontend` (`0` errors / 46 files), `gitleaks_tracked.sh` & `gitleaks_pr_history.sh` (`0` leaks), `.agents/agents` sync (`0`), `eslint --max-warnings=0`, `prettier --check`, `tsc --noEmit`, `knip`, `fallow@3.51.0` (`0`), `jscpd` (`2.78%`), `npm run build` (`deterministic_match: true`), `bundle-split.test.mjs` (`3/3`), `test:scripts` (`127/127`), `test:file:gates` (`97/97`).
- **Tests:** Affected Python pytest `1,919` passed (`0` in-scope failures; 2 pre-existing macOS `/tmp` vs `/private/tmp` symlink assertions in out-of-scope `test_react_frontend_signal.py`); affected Vitest `477/477` files (`5,464` passed, `0` failed, `10` todo) plus `4/4` cold-cache Vitest files (`32/32`).
- **Reviews & Self-Checks:**
  - `mx-advisor` pre-dispatch critique (`562c58b3`, `R-ADV-01..12` applied).
  - Per-task reviews: `mx-precise` PASS on all 6 tasks; `mx-adversary` PASS on B2 (incl. cold-miss fix) and B3; `mx-invariants` PASS on B3 after Fix Round 1.
  - `confidence-review`: `0` confirmed defects across 7 high-risk seams; `rewrite-tournament`: Incumbent holds on `CoverageService._get_or_build_monitor` and `admission.published`.
  - Whole-branch `mx-architect` `adversarial-reviewer` (`87d7f9b0`, `799803503..6c58e8f45`): **PASS (`CLEAN` — `0 High / 0 Medium / 5 Low / 3 Info`)**.
- **Real Browser & Impeccable:** `npm --prefix web run proof:connected` `2/2` (Chrome `158.0.8127.108` + Edge `158.0.4370.61`) + live `browser` subagent (`Model: "flash"`, host-verified `http://127.0.0.1:18421`, `1440×900`): `5/5` analyst journeys PASS (`Library`, `Coverage` Monitor/Screener, `Report Overview`, `Report Forecast`, `Report Evidence` Missing/Audit), `0` console/page errors, Impeccable visual audit PASS.

## 4. Stacked PR Recommendation (`OD-6` `<= 800` Changed Lines Target)

1. **PR 1 (Stage A1 — `ec336e693`):** Overview decoupling (`REF-001`) + `gapReader` & `nextEventComparator` fixes (`REF-006`, `REF-007`).
2. **PR 2 (Stage A2+A3 — `5139d3d2c`):** Clone elimination, suppression/Fallow ratchets, and `RunProgress`/`Monitor` decomposition (`REF-002..REF-005`).
3. **PR 3 (Stage B2 — `d399b21af` + `5628e8a96`, ~709 lines):** Backend `admission.py` streaming/cold-miss, `sources.py` chip index, `coverage.py` Counter, `live_market.py` ancestor cache (`PERF-002`, `PERF-003`, `PERF-009`, `PERF-010`).
4. **PR 4 (Stage B3 — `18cd34270`, 779 lines):** Coverage v2 single-pass monitor extraction & cohort monitor cache (`PERF-004`).
5. **PR 5 (Stage B1 — `059ae801c` + `6c58e8f45`):** Frontend lazy report tabs, Recharts elimination from `ReportLibrary`/`Forecast`/`Evidence`, parallel preload, batched `LibraryTable` layout (`PERF-001`, `PERF-005`, `PERF-008`) + sweep docs/verification records. *(Note: combined B1 is > 800 lines due to mechanical moves of `LegacyForecast` → `legacyForecastGrid` and `visuals/index` → `LimitsVisual`; split `059ae801c` and `6c58e8f45` into two PRs if strict `<= 800` diff lines is enforced.)*

## 5. Not Verified

- Full repository pytest suite beyond the 1,919 targeted app/repo tests (runs weekly in CI) and remaining non-connected Vitest files outside the 477 affected + 4 cold-cache files (plus Vitest 80% global coverage threshold in CI).
- Windows filesystem I/O behavior and free-threaded (no-GIL) Python builds.
- OS-limit thread exhaustion beyond macOS-safe caps (`<= 8` threads / `<= 200` ops).
- `mx-adversary` ran at coordinator `high` rather than `xhigh (Extra)` (harness does not expose per-subagent effort override).
- Live paid issuer runs (`USD 0` per `OD-3`), real RV book workbooks, and reconciliation against upstream `origin/main` commits after `799803503` (`36c44d80d`).
