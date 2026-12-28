# Sweep Measurements — `both` (`section: app`, 2026-12-16)

All Stage B comparisons run against the **sealed Stage A baseline (`00233487d`)** on the same host (macOS Apple M1 Max, Python `3.13.15`, Node `v24.16.0`, Chrome `159.0.8154.60`), sequentially (`workers = 1` under `D-SW-1b`), using locked fixtures and harnesses. Raw JSON retained under gitignored `.superpowers/sdd/both-app-2026-12-16/raw/`.

## Stage A — Structural Duplication (`a2bcef1fe` -> `00233487d` -> `a8da3ed30`)

| Dimension | Pre-Sweep (`a2bcef1fe`) | Sealed Stage A (`00233487d`) | Final Code (`a8da3ed30`) | Delta |
| :--- | ---: | ---: | ---: | :--- |
| Python `jscpd` (`react_frontend`, `apps/issuer-library`) | `10` clones (`84` lines, `0.31%`) | `3` clones (`25` lines, `0.09%`) | `7` clones* (`0.20%`) | `-70%` clones in Stage A; `0` clones between `run_activity.py` & `run_metadata.py` |
| Web `jscpd` (`web/`, CI threshold `<= 3.00%`) | `2.96%` (`1,057` clones) | `2.93%` (`1,046` clones) | `2.93%` (`1,046` clones) | `-11` clone pairs (`-106` duplicated lines) |
| Web `knip` / `fallow@3.51.0` / `.importlinter` | 0 / 0 / 5 kept | 0 / 0 / 5 kept | 0 / 0 / 5 kept | Preserved |

*\*Python total includes unrelated untouched files scanned at `--min-lines 6 --min-tokens 40`; `run_activity.py` ↔ `run_metadata.py` remains `0` clones.*

## Stage B — Backend Library & Coverage DB (`benchmark_library_coverage_db.py --runs 150 --iterations 5 --warmup 1`)

| Operation | Stage A (`00233487d`) | Final (`a8da3ed30`) | Delta | Bytes Equal | Verdict |
| :--- | ---: | ---: | ---: | :---: | :--- |
| **`get_snapshot_single_run`** (`PERF-001`) | `26.760 ms` (IQR `0.516`) | **`13.961 ms`** (IQR `0.899`) | **`-47.8%`** (`7.1×` `2×IQR`) | `611,967 B` ✅ | **Accepted (SIG)** |
| **`get_library`** warm (`PERF-002`) | `47.099 ms` (IQR `0.432`) | **`33.133 ms`** (IQR `1.003`) | **`-29.7%`** (`7.0×` `2×IQR`) | `1,436,086 B` ✅ | **Accepted (SIG)** |
| `get_library_cold` (`N=1` advisory) | `363.557 ms` | `313.637 ms` | `-13.7%` | `1,436,086 B` ✅ | Improved |
| `get_evidence_page` (protected) | `5.440 ms` (IQR `0.322`) | `4.534 ms` (IQR `0.550`) | `-16.7%` | `27,384 B` ✅ | Protected OK |
| `get_evidence_search` (protected) | `4.678 ms` (IQR `0.542`) | `4.399 ms` (IQR `0.073`) | `-6.0%` | `4,842 B` ✅ | Protected OK |
| `get_coverage_meta_warm` (protected) | `6.804 ms` (IQR `0.503`) | `6.279 ms` (IQR `0.205`) | `-7.7%` | `3,355 B` ✅ | Protected OK |
| `post_coverage_query_warm` (protected) | `5.611 ms` (IQR `0.277`) | `4.671 ms` (IQR `0.331`) | `-16.8%` | `1,083,419 B` ✅ | Protected OK |
| `post_coverage_query_cold_hour` (protected) | `183.552 ms` (IQR `57.007`) | `185.901 ms` (IQR `2.201`) | `+1.3%` (within `2×IQR`) | `1,083,419 B` ✅ | Protected OK |
| `post_coverage_query_cold_restart` (protected) | `216.847 ms` (IQR `4.286`) | `218.215 ms` (IQR `6.083`) | `+0.6%` (within `2×IQR`) | `1,083,419 B` ✅ | Protected OK |
| `publish_initial` / `publish_plus_one` (`N=1`) | `6,456.4` / `852.9 ms` | `6,210.7` / `836.1 ms` | `-3.8%` / `-2.0%` | ✅ | Protected OK |

## Stage B — Python Handler Profile (`profile_stage_a_python.py`, 150 runs, `K=5`)

| Endpoint / Workload | Stage A (`00233487d`) | Final (`a8da3ed30`) | Delta | SQL / Opens | Peak Alloc |
| :--- | ---: | ---: | ---: | :--- | :--- |
| **`get_activity_warm`** (`PERF-004`) | `8.382 ms` (IQR `0.565`) | **`2.674 ms`** (`c2c9c48a4`) | **`-68.1%`** (SIG) | **`150 -> 0` opens (`-100%`)** | `447.6 -> 412.8 KiB` (`-7.8%`) |
| **`get_library_warm`** (`PERF-002`) | `45.359 ms` (IQR `1.211`) | **`32.774 ms`** (IQR `0.358`) | **`-27.7%`** (SIG) | **`168 -> 20` SQL (`-88.1%`)** | `14,293.2 -> 14,608.0 KiB` (`+2.20%`) |
| **`get_snapshot_single_run`** (`PERF-001`) | `24.166 ms` (IQR `0.233`) | **`13.942 ms`** (IQR `0.737`) | **`-42.3%`** (SIG) | `19 -> 19` SQL (`deepcopy 31,160 -> 0`) | `5,079.2 -> 4,646.5 KiB` (`-8.5%`) |
| HTTP `post_coverage_query_cold_hour` (protected) | `178.060 ms` | `179.536 ms` | `+0.8%` | `62 -> 62` SQL | `32,515.2 -> 32,520.6 KiB` (`+0.02%`) |
| Isolated `DIRECT query_cold_hour` (`K=5`, `gc.collect`) | `32,483.7 KiB` | `32,517.6 KiB` (`c2c9c48a4`) | `+0.10%` | `0` `coverage_engine/` edits | Confirmed zero Coverage regression |

## Stage B — Web Bundle & Chrome CDP (`1440×900`, `K=5` cold contexts)

| Asset / Route | Stage A (`00233487d`) | Final (`c2c9c48a4`, identical `web/` at `a8da3ed30`) | Delta |
| :--- | :--- | :--- | :--- |
| Bundle totals (`2×` builds) | `6,285.6 KiB` raw / `2,124.4 KiB` gz9 (`deterministic=true`) | `6,285.7 KiB` raw / `2,124.5 KiB` gz9 (`deterministic=true`) | `+0.00%` (within `<= 1 KiB`) |
| `front-assets` / static IIFE | `236.1 KiB` (2 files) / `1,611.1 KiB` (1 IIFE) | `236.1 KiB` (2 files) / `1,611.1 KiB` (1 IIFE) | `0 B` |
| `scale120/library` | ready `393.3 ms`, lcp `324 ms`, lt `186 ms`, js `1,116.3 KiB` | ready `406.2 ms` (`±18.0`), lcp `324 ms`, lt `185 ms`, js `1,116.3 KiB` | Within `2×IQR` |
| `scale120/coverage` | ready `283.7 ms`, lcp `244 ms`, lt `0 ms` | ready `282.4 ms`, lcp `236 ms`, lt `0 ms` | `-0.5%` |
| `scale120/report_overview` | ready `281.1 ms`, lcp `272 ms`, lt `69 ms` | ready `277.6 ms`, lcp `268 ms`, lt `68 ms` | `-1.2%` (`lt -1 ms`) |
| `scale120/report_forecast` | ready `277.6 ms`, lcp `216 ms`, lt `0 ms` | ready `269.3 ms`, lcp `208 ms`, lt `0 ms` | `-3.0%` |
| `scale120/report_evidence` | ready `885.8 ms`, lcp `220 ms`, lt `0 ms` | ready `892.0 ms` (`±10.1`), lcp `204 ms`, lt `0 ms` | Within `2×IQR` |
| `scale120/start_run` | ready `269.3 ms`, lcp `212 ms`, lt `0 ms` | ready `214.0 ms`, lcp `208 ms`, lt `0 ms` | `-20.5%` |
| `front/sign_in` | ready `71.7 ms`, lcp `52 ms`, lt `0 ms`, js `236.1 KiB` | ready `71.3 ms`, lcp `56 ms`, lt `0 ms`, js `236.1 KiB` | `-0.6%` |
