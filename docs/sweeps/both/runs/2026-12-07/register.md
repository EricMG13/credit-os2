# Unified Register (`both`: Refactoring + Optimization) · Section `app` · 7–8 December 2026

Base: `799803503792f168e4dc1f9679ade54f3e7dd6ef` → Sealed Stage A: `5139d3d2c` → Final Code Candidate: `6c58e8f45`. Contract: `docs/sweeps/both/CONTRACT.md`.

## Part A: Refactoring Rows (`REF-*` — Executed in Stage A)

| ID | Sev | Final Status | Commit | Summary & Verified Result |
|---|---|---|---|---|
| **REF-001** | Medium | `accepted` | `ec336e693`, `6c58e8f45` | Extracted `legacyForecastGrid.ts`, `purposeReportMeta.ts`, `reportExportMeta.ts`, `RunSwitcher.tsx`, `LimitsVisual.tsx`, `cp3Slots.ts`, `cp2gSlots.ts`, `slotLeads.ts`; `0` transitive Recharts imports in `overview/`, `ReportLibrary`, `Forecast`, and `Evidence`. |
| **REF-002** | Medium | `accepted` | `5139d3d2c` | Decomposed `RunProgress` (`CC 82 -> 9`, max extracted `18`), zero test edits. |
| **REF-003** | Medium | `accepted` | `5139d3d2c` | Decomposed `Monitor` (`CC 60 -> 5`, max `16`) and `MonitorRatingTabbedCard` (`CC 55 -> 10`, max `14`), zero test edits. |
| **REF-004** | Low | `accepted` | `5139d3d2c` | Eliminated 4 production clones (`evidenceTableCells.tsx`, `useCollectionTask`, `fixedResizeObserver`, `AnalysisCharts`); `jscpd` `2.80% -> 2.78%` (`904 -> 900` clones). |
| **REF-005** | Low | `accepted` | `5139d3d2c` | Ratcheted `react_frontend/` `# type: ignore` `1 -> 0` (`coverage.py:201`), `# noqa: PLR0913` `6 -> 5` (`screens.py:_market_members`; public `evaluate` & `_evaluate_pass` kept for answer-key/test callers), removed 2 redundant `.fallowrc.json` entries (`fallow@3.51.0` `0` warnings). |
| **REF-006** | Low | `accepted` | `ec336e693` | Approved `D-REF-006` (`SW-22`): fixed `gapReader.ts` `ownLimitationRows` dedup for `!entry.selected` with causal TDD test `gapReader.savedDedup.test.ts` (`gapReader.test.ts` untouched). |
| **REF-007** | Low | `accepted` | `ec336e693` | Approved `D-REF-007` (`SW-21`): fixed `libraryTable/model.ts` `nextEventComparator` strict total order with causal TDD test `model.nextEventSort.test.ts` + `13^3*2` probe (`parts.key.test.tsx` answer key untouched). |
| **REF-008** | Info | `fixed-at-base` | `799803503` | Prior `coverage/model.ts` / `coverageBento/` already removed at base; single `DEFAULT_BANDS` in `creditColour.ts`. |
| **REF-009** | Low | `deferred` | — | Analytical display rulings (`SW-07`, `SW-08`) require explicit owner analytical ruling; deferred. |
| **REF-010** | Info | `deferred` | — | `react_frontend/market.py` (`2,839L`): `0` complexity/mypy/jscpd/suppression findings; deferred. |
| **REF-011** | Low | `platform-only` | — | 7 pytest tests fail on macOS default long `TMPDIR` (> `MAX_ROOT=80`); all pass with `TMPDIR=/tmp`. |

## Part B: Optimization Rows (`PERF-*` — Re-baselined on `5139d3d2c`, Executed in Stage B)

| ID | Final Status | Commit | Before (Stage A `5139d3d2c`) | After (`6c58e8f45`) | Verified Guard |
|---|---|---|---|---|---|
| **PERF-001** | `accepted` | `059ae801c`, `6c58e8f45` | `ReportLibrary` `1,566.8 KiB` raw / `480.1 KiB` gz9; Overview JS `2,422.1 KiB` raw; `scale120/report_overview` ready `241.3 ms`, heap `12.86 MiB` | `ReportLibrary` **`236.4 KiB` (`-84.9%`) / `79.0 KiB` (`-83.6%`)**; Overview JS **`1,065.7 KiB` (`-56.0%`)**; ready **`144.1 ms` (`-40.3%`)**, heap **`10.58 MiB` (`-17.7%`)**; `Forecast` `113.2 KiB` & `Evidence` `91.1 KiB` (0 Recharts in all 3) | `web/scripts/bundle-split.test.mjs` (`3/3`), `Evidence.auditFocus.test.tsx`, `leads/index.test.ts` |
| **PERF-002** | `accepted` | `d399b21af`, `5628e8a96` | `admission_published_hit_120`: `39.67 ms`, `71,324.9 KiB` peak alloc; `library_index_120`: `44.98 ms` | Hit **`35.51 ms` (`-10.5%`, SIG)**, **`517.2 KiB` (`-99.3%`)**; `library_index_120` **`39.10 ms` (`-13.1%`, SIG)**; cold miss `401.44 ms` (no regression, `< 2×IQR`) | `tests/test_react_performance.py` (`tracemalloc < 2 MiB`, TOCTOU, cold-miss single-read, negative limit) |
| **PERF-003** | `accepted` | `d399b21af` | `sources.scoped` uncached on 120-run / 88,080-chip snapshot: `9.586 ms` (IQR `0.099`) | Admitted published cached (`admission.chip_index` `MappingProxyType`): **`0.213 ms` (`-97.8%`, 45× faster)** | `tests/test_react_performance.py` (chip-index reuse + Probes S1/S2 concurrency/eviction) |
| **PERF-004** | `accepted` | `18cd34270` | `coverage_v2_query_miss_120_real`: `0.93 ms`; `perf-1000` miss: `44.15 ms` (`67,435` `row_record` calls) | `120_real` **`0.51 ms` (`-45.7%`, SIG)**; `perf-1000` cold miss **`40.04 ms` (`-9.3%`)**, same-cohort page **`21.98 ms` (`-50.2%`, 2.0× faster)** | `tests/test_coverage_perf_budget.py` (`row_record <= 2×150`, sort invariance, 128-LRU, purge/concurrency isolation) |
| **PERF-005** | `accepted` | `059ae801c`, `6c58e8f45` | `scale120` API start: `report_overview` `153.5 ms`, `report_forecast` `156.2 ms`, `library` `84.7 ms`; `report_forecast` ready `313.5 ms` | API start **`66.5 ms` (`-56.7%`)**, **`65.2 ms` (`-58.3%`)**, **`64.6 ms` (`-23.7%`)**; `report_forecast` ready **`145.5 ms` (`-53.6%`, SIG)** | `ConnectedApp.preload.test.tsx`, `ahead.test.ts` |
| **PERF-006** | `reverted/deferred` | `059ae801c` | `ConnectedApp` `393.3 KiB` raw | Lazy `AdminConsole` alone saved `-7.80 KiB` (< `10 KiB` floor); reverted cleanly to eager | — |
| **PERF-007** | `deferred` | — | `npm run build` `28.80 s` | Owner ruled `D-PERF-007 = NO` (keep `npm run build` unchanged) | — |
| **PERF-008** | `accepted` | `059ae801c` | `scale120/library`: `script 193.1 ms` (IQR `6.1`), `long_task 165 ms` (IQR `5.5`) | `script` **`165.5 ms` (`-14.3%`, SIG)**, `long_task` **`92 ms` (`-44.2%`, SIG)** | `LibraryTable.test.tsx`, `measure.ts` batched geometry read |
| **PERF-009** | `accepted` | `d399b21af` | `coverage.py:_order`: `1,312` `asOf` reads on 24 runs | `collections.Counter`: **`48` `asOf` reads (`-96.3%`)** | `tests/test_react_coverage.py` (`<= 60` reads guard) |
| **PERF-010** | `accepted` | `d399b21af` | `live_market.run_stores`: repeated `_has_symlink` ancestor walks on 120 runs (`610` `Path.__eq__`) | Shared `runs_root` ancestor check (`live_builder_universe_120`: `48.16 -> 41.57 ms`, **`-13.7%`**, combined with `PERF-002`) | `tests/test_coverage_live_market.py` (`is_symlink` call-count + symlink refusal + fallback guards) |
| **PERF-011** | `deferred` | — | Scoped pytest `test_credit_snapshot_*` `~24.7 s` | Deferred to CI-test backlog per approved scope | — |

**Final Totals (`22` rows):** `15` `accepted` (`7` `REF-*` + `8` `PERF-*`), `1` `fixed-at-base`, `1` `reverted/deferred` (`PERF-006`), `4` `deferred` (`REF-009`, `REF-010`, `PERF-007`, `PERF-011`), `1` `platform-only` (`REF-011`).
