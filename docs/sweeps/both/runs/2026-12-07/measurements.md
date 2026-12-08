# Measurements (`both`: Refactoring + Optimization) · Section `app` · 7–8 December 2026

Base: `799803503792f168e4dc1f9679ade54f3e7dd6ef` (`origin/main` at start, tree `4301f53764bd23578bcc9baa9dc8e75cbe178cf5`).
Sealed Stage A Re-baseline: `5139d3d2cb9dbd97b55e63caa5e00b68ef66df9e` (tree `c5ed1e39a42abde38f0071c3ee1779c3a954412c`).
Final Stage B Candidate: `6c58e8f45` (`5628e8a96` for Python; no Python changes between `5628e8a96` and `6c58e8f45`).
All timed benchmarks ran sequentially in isolation with zero concurrent builds or test suites. Raw artifacts live under gitignored `.superpowers/sdd/optimization-app-2026-12-07/raw/`.

## 1. Stage A Structural & Quality Before/After (`799803503` → `6c58e8f45`)

| Metric | Baseline (`799803503`) | Final (`6c58e8f45`) | Outcome |
|---|---:|---:|---|
| `react_frontend/` `# type: ignore` | `1` (`coverage.py:201`) | **`0`** | Ratcheted (`REF-005`) |
| `react_frontend/screens.py` `# noqa: PLR0913` | `6` | **`5`** (`_market_members` refactored; 6-arg public `evaluate` & `_evaluate_pass` kept for answer-key/test callers) | Ratcheted (`REF-005`) |
| `web/.fallowrc.json` warnings (`fallow@3.51.0`) | `1` (2 redundant entries) | **`0`** (`0` dead-code issues, `0` cycles) | Cleaned (`REF-005`) |
| `web/src` duplication (`jscpd`) | `2.80%` (`904` clones; `tsx` `2.91%`) | **`2.78%`** (`900` clones; `tsx` `2.90%`) | 4 prod clone pairs removed (`REF-004`) |
| Top 3 TS McCabe outliers (`RunProgress` / `Monitor` / `MonitorRatingTabbedCard`) | `CC 82` / `60` / `55` | **`CC 9` (max `18`) / `5` (max `16`) / `10` (max `14`)** | All `<= 20` (`REF-002`, `REF-003`) |
| Overview / Forecast / Evidence static Recharts imports | Reachable from all 3 | **`0` transitive Recharts imports** in `overview/`, `ReportLibrary`, `Forecast`, `Evidence` | Decoupled (`REF-001`, `PERF-001`) |
| `gapReader.ts` saved vs used dedup (`REF-006`) & `libraryTable/model.ts` `nextEventComparator` (`REF-007`) | Confirmed defects | Fixed with causal TDD tests (`gapReader.savedDedup.test.ts`, `model.nextEventSort.test.ts`) | Fixed (`REF-006`, `REF-007`) |
| Python quality gate (`tools/quality_gate.py --base 799803503`), security, `mypy react_frontend`, `gitleaks` | `0` findings | **`0` findings / `0` errors / `0` leaks** | Pass |

## 2. Web Build & Bundle Bytes (`vite-bundle`, Sealed Stage A `5139d3d2c` → Final `6c58e8f45`)

Raw artifacts: `stage-a-bundle-baseline.json` vs `stage-b-bundle-after.json` (`deterministic_match: true` on both).

| Chunk / Metric | Stage A (`5139d3d2c`) | Stage B Final (`6c58e8f45`) | Delta | Notes |
|---|---:|---:|---:|---|
| `ReportLibrary-*.js` (raw / gz9) | `1,566,828 B` / `480,090 B` | **`236,420 B` / `78,961 B`** | **`-84.9%` raw / `-83.6%` gz9** | `PERF-001`; 0 Recharts, 0 `Forecast`, 0 `Modules` |
| `Forecast-*.js` (raw / gz9) | bundled in `ReportLibrary` | **`113,182 B` / `36,822 B`** | Separate lazy chunk | 0 Recharts (`legacyForecastGrid.ts` seam) |
| `Evidence-*.js` (raw / gz9) | bundled in `ReportLibrary` | **`91,050 B` / `26,299 B`** | Separate lazy chunk | 0 Recharts, 0 `Forecast`, 0 `Modules` |
| `Modules-*.js` (raw / gz9) | bundled in `ReportLibrary` | **`66,242 B` / `22,056 B`** | Separate lazy chunk | Lazy on `#modules` |
| `ConnectedApp-*.js` (raw / gz9) | `393,323 B` / `126,309 B` | `393,643 B` / `126,482 B` | `+0.1%` | `PERF-006` reverted (`-7.80 KiB` < 10 KiB floor) |
| Static IIFE `assets/index-*.js` (raw / gz9) | `1,480,938 B` / `435,045 B` | `1,480,938 B` / `435,045 B` | `0.0%` | Offline `file://` invariant preserved |
| Total HTML/CSS/JS (raw / gz9) | `5,254,538 B` / `1,546,838 B` | `5,275,875 B` / `1,568,981 B` | `+0.4%` raw | Split-chunk wrapper overhead; per-route load `-56.0%` |
| `npm --prefix web run build` median (IQR) | `27,152.87 ms` (`242.29 ms`) | `28,934.27 ms` (`806.53 ms`) | `D-PERF-007=NO` | Build script kept unchanged per owner ruling |

## 3. Python Connected App Backend (`cprofile-tracemalloc`, Sealed Stage A `5139d3d2c` → Final `5628e8a96`/`6c58e8f45`)

Raw artifacts: `stage-a-python-baseline.json` vs `stage-b-python-after.json` (`K = 5` after 1 warm-up) + `stage-b-targeted-after.json` (`K = 7`).

| Workload | Stage A Median (IQR) | Stage B Median (IQR) | Latency Delta | Stage A Peak Alloc | Stage B Peak Alloc | Alloc Delta |
|---|---:|---:|---:|---:|---:|---:|
| `admission_published_hit_120` | `39.67 ms` (`0.29`) | **`35.51 ms`** (`0.29`) | **`-10.5%` (SIG)** | `71,324.9 KiB` | **`517.2 KiB`** | **`-99.3%`** |
| `admission_published_miss_120` | `385.57 ms` (`3.11`) | `401.44 ms` (`8.45`) | `+4.1%` (noise `< 2×IQR`) | `402,450.2 KiB` | `402,454.7 KiB` | `+0.0%` |
| `library_index_120` | `44.98 ms` (`0.58`) | **`39.10 ms`** (`0.10`) | **`-13.1%` (SIG)** | `71,324.9 KiB` | **`517.2 KiB`** | **`-99.3%`** |
| `live_builder_universe_120` | `48.16 ms` (`0.28`) | **`41.57 ms`** (`0.97`) | **`-13.7%` (SIG)** | `71,327.5 KiB` | **`519.8 KiB`** | **`-99.3%`** |
| `sources_scoped_120` (raw uncached dict) | `9.18 ms` (`0.03`) | `9.52 ms` (`0.02`) | uncached safety path | `42.5 KiB` | `42.5 KiB` | `0.0%` |
| `sources_scoped_120` (**admitted published**, `PERF-003`) | `9.586 ms` (`0.099`, uncached) | **`0.213 ms`** (`0.078`) | **`-97.8%` (45× faster, SIG)** | — | — | `88,080` → `~18` lookups |
| `coverage_legacy_24_same_issuer` (`PERF-009`) | `0.38 ms` (`0.01`) | `0.40 ms` (`0.04`) | `1,312` → **`48` `asOf` reads (`-96.3%`)** | `102.2 KiB` | `102.2 KiB` | `0.0%` |
| `coverage_legacy_120` | `2.35 ms` (`0.52`) | `2.45 ms` (`0.22`) | `+4.2%` (noise) | `686.6 KiB` | `686.6 KiB` | `0.0%` |
| `coverage_v2_query_miss_120_real` (`PERF-004`) | `0.93 ms` (`0.07`) | **`0.51 ms`** (`0.02`) | **`-45.7%` (SIG)** | `185.3 KiB` | `185.3 KiB` | `0.0%` |
| `coverage_v2_http_miss_1000` (cold filter miss, `PERF-004`) | `44.15 ms` (`2.25`) | **`40.04 ms`** (`3.83`) | **`-9.3%`** (single-pass extract) | `8,712.1 KiB` | `8,862.6 KiB` | `+1.7%` |
| `coverage_v2_http_paginate_1000` (same-cohort page, `PERF-004`) | `44.15 ms` (`2.25`) | **`21.98 ms`** (`0.79`) | **`-50.2%` (2.0× faster, SIG)** | — | — | `_monitor_cache` hit |
| `coverage_v2_http_hit_1000` | `8.38 ms` (`0.07`) | `8.22 ms` (`0.20`) | `-2.0%` | `7,130.2 KiB` | `7,130.4 KiB` | `0.0%` |
| `coverage_v2_series_http_1000` | `10.79 ms` (`0.33`) | `10.27 ms` (`0.43`) | `-4.8%` | `450.5 KiB` | `450.4 KiB` | `0.0%` |

## 4. Live Browser Performance (`playwright-cdp`, Chrome `158.0.8127.108`, Sealed Stage A `5139d3d2c` → Final `6c58e8f45`)

Raw artifacts: `stage-a-browser-baseline.json` vs `stage-b-browser-after.json` (`K = 3` cold isolated 1440×900 contexts after 1 server warm-up).

| Scenario / Route | Ready (Stage A → Stage B) | LCP (A → B) | Script (A → B) | Long Task (A → B) | Heap (A → B) | JS Raw / Gz (A → B) | First API Start (A → B) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `single / library` | `202.4` → `203.0 ms` | `196` → `204 ms` | `92.9` → `88.6 ms` | `55` → `57 ms` | `10.07` → `10.11 MiB` | `907.7` → `909.3 KiB` | `89.6` → **`69.9 ms` (`-22.0%`)** |
| `single / coverage` | `179.8` → `173.3 ms` | `196` → `180 ms` | `57.1` → `57.3 ms` | `0` → `0 ms` | `6.19` → `6.20 MiB` | `933.1` → `934.3 KiB` | `95.9` → **`67.2 ms` (`-29.9%`)** |
| `single / report_overview` | `319.2` → **`261.9 ms` (`-18.0%` SIG)** | `304` → **`240 ms` (`-21.1%`)** | `122.6` → `115.8 ms` | `61` → `62 ms` | `11.90` → `12.63 MiB` | `2,422.1` → **`1,065.7 KiB` (`-56.0%`)** | `156.9` → **`71.0 ms` (`-54.7%`)** |
| `single / report_forecast` | `318.2` → **`250.0 ms` (`-21.4%` SIG)** | `296` → **`228 ms` (`-23.0%`)** | `122.6` → `112.9 ms` | `61` → `61 ms` | `11.90` → `12.67 MiB` | `2,422.1` → **`1,065.7 KiB` (`-56.0%`)** | `149.3` → **`69.8 ms` (`-53.2%`)** |
| `single / start_run` | `165.3` → `160.7 ms` | `184` → `184 ms` | `54.7` → `52.7 ms` | `0` → `0 ms` | `5.97` → `6.03 MiB` | `939.1` → `939.5 KiB` | `111.4` → `116.6 ms` |
| `scale120 / library` | `317.5` → `304.2 ms` | `260` → `252 ms` | `193.1` → **`165.5 ms` (`-14.3%` SIG)** | `165` → **`92 ms` (`-44.2%` SIG)** | `23.15` → `23.22 MiB` | `907.7` → `909.3 KiB` | `84.7` → **`64.6 ms` (`-23.7%`)** |
| `scale120 / coverage` | `194.2` → `182.1 ms` | `196` → `192 ms` | `59.6` → `59.2 ms` | `0` → `0 ms` | `6.83` → `6.91 MiB` | `933.1` → `934.3 KiB` | `84.7` → **`66.2 ms` (`-21.8%`)** |
| `scale120 / report_overview` | `241.3` → **`144.1 ms` (`-40.3%` SIG)** | `320` → **`224 ms` (`-30.0%`)** | `113.8` → `106.0 ms` | `55` → `54 ms` | `12.86` → **`10.58 MiB` (`-17.7%`)** | `2,422.1` → **`1,065.7 KiB` (`-56.0%`)** | `153.5` → **`66.5 ms` (`-56.7%`)** |
| `scale120 / report_forecast` | `313.5` → **`145.5 ms` (`-53.6%` SIG)** | `316` → **`224 ms` (`-29.1%`)** | `116.6` → **`104.6 ms` (`-10.3%` SIG)** | `56` → `54 ms` | `12.90` → **`10.71 MiB` (`-17.0%`)** | `2,422.1` → **`1,065.7 KiB` (`-56.0%`)** | `156.2` → **`65.2 ms` (`-58.3%`)** |
| `scale120 / start_run` | `165.0` → `166.6 ms` | `184` → `184 ms` | `54.1` → `52.3 ms` | `0` → `0 ms` | `5.97` → `6.04 MiB` | `939.1` → `939.5 KiB` | `97.8` → `96.9 ms` |
