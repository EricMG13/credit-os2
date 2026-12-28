# Knowledge (`both`: Refactoring + Optimization) · Section `app` · 7 December 2026

## Identities & Environment

- **Branch / Base / Tree:** `app_performance_optimization_sweep` reset cleanly to live `origin/main` `799803503792f168e4dc1f9679ade54f3e7dd6ef` (tree `4301f53764bd23578bcc9baa9dc8e75cbe178cf5`).
- **Host:** macOS `26.5.1` (`25F80`), Apple M1 Max (`10` cores, `64 GiB` RAM), Python `3.13.15` (`uv 0.12.5`), Node `v24.16.0`, Google Chrome `158.0.8127.108` via Playwright `1.62.1`.

## Refactoring Discovery Findings (Stage A)

- **Python app (`react_frontend/` + `apps/issuer-library/`, `21,786` lines excl. Signal):** Remarkably clean on gates (`0` ruff complexity findings, `0` `C901 > 15` even with `--ignore-noqa`, `0` `mypy --strict` errors across 51 files, `0` `.importlinter` findings, `0.11%` `jscpd`, `0` security/gitleaks findings, `33/33` `test_repo_rules.py` passed). Remaining concrete ratchets: `1` `# type: ignore[no-any-return]` (`coverage.py:201`) and `3` `# noqa: PLR0913` in `screens.py`. `market.py` (`2,839L`) has zero complexity/typing/duplication findings and is deferred rather than churned for line count alone.
- **Web app (`web/src/`, `146,959` non-test non-signal lines):**
  - Dead code clean (`knip` 0, `fallow@3.51.0` 0 — just 2 redundant entry patterns in `.fallowrc.json`).
  - **Architectural coupling (`REF-001`):** `report/overview/stressData.ts:3` imports pure `gridOf` from `visuals/LegacyForecast.tsx` (`1,140L`), pulling `~1,040 KiB` unminified `recharts`+`d3`+`redux`+`immer` into Overview.
  - **TypeScript complexity (`REF-002`, `REF-003`):** AST scan found `24` functions with McCabe `CC > 25`, led by `RunProgress` (`CC=82`, `530L`), Coverage Workbench `Monitor` (`CC=60`, `322L`), and `MonitorRatingTabbedCard` (`CC=55`, `233L`).
  - **Duplication headroom (`REF-004`):** Overall `jscpd` is `2.80%` (`tsx` `2.91%`, only `0.09%` below the `3.00%` CI gate). Four concrete non-test production clones total `52` duplicated lines (`EvidenceHandoffs`/`EvidenceSources` 14L, `SavedViewsMenu`/`WatchlistManager` 10L, `resize.fixture`/`setup` 15L, `AnalysisCharts` 13L). Note `SourcesSwitch.tsx` vs `ShowSources.tsx` explicitly keep separate session stores by design.
  - **Reconciled Dec 3 rows:** `SW-12..14` & `SW-19` are `fixed-at-base` (Coverage Workbench v2 + single `DEFAULT_BANDS` in `creditColour.ts`); `SW-22` (`gapReader.ts:301`) and `SW-21` (`libraryTable/model.ts:58`) are confirmed still present and registered as owner-decision rows (`REF-006`, `REF-007`); `SW-07` & `SW-08` remain deferred to the owner analytical list.

## Optimization Discovery Findings (Stage B — Re-baseline After Stage A)

- **Monolithic Report Chunk (`PERF-001`):** `ReportLibrary.tsx` statically imports all 8 report tabs + `REF-001` pulls Recharts into Overview (`1,527.7 KiB` raw / `467.5 KiB` gz; `61 ms` long task).
- **Full-File RAM Allocation on Cache Hit (`PERF-002`):** `admission.published()` reads all `73 MB` of `data.js` into RAM before SHA-256 hashing on every hit (`41.15 ms`, `71.3 MiB` peak RAM; `89%` of `/connected/library`).
- **Linear Chip Scan (`PERF-003`):** `sources.scoped()` makes `88,080` `str.rpartition` calls across all 120 runs (`9.54 ms`) per report open.
- **Coverage v2 `monitor_context` (`PERF-004`):** Consumes `50%` of `query_json` miss CPU on `perf-1000` (`348 ms / 699 ms`, `67,435` `row_record` calls) and recomputes across `page`/`sort` changes.
- **Sequential Preload Waterfall (`PERF-005`):** `ConnectedApp.tsx:179-182` waits for JS chunk downloads before firing `askAhead(...)` (`82–195 ms` API start delay).
- **Shell Bloat (`PERF-006`), Library Mount Cascade (`PERF-008`), Legacy O(N²) `asOf` (`PERF-009`), Repeated Ancestor Symlink Walks (`PERF-010`), Build `tsc` (`PERF-007` decision).**

## Protected Invariants

- Static `file://` IIFE (`vite.config.ts` `inlineDynamicImports: true`, `assetsInlineLimit: 0`), `O_NOFOLLOW`/`S_ISREG` + same-mtime rewrite detection (`admission.py`), shared publication immutability (`sources.py`), strict tenant/watchlist isolation + `on_market_history_purged` eviction (`CoverageService`), and 5 zero-ignore `.importlinter` contracts.
