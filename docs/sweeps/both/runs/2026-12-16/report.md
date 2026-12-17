# Sweep Final Report — `both` (`section: app`, 2026-12-16)

- **Repository / Branch:** `EricMG13/credit-os2` · `section_performance_optimization_sweep` (unmerged, not pushed; owner authorizes merge per `OD-6`)
- **Base SHA:** `a2bcef1fe6e4f22e717ed0d4e5775b0009cdd601` (`origin/main`)
- **Sealed Stage A SHA:** `00233487d98b9480f0e6bd4b961339bdfe6beb6b`
- **Final Code SHA:** `a8da3ed30da1` (7 commits total: 5 feature/perf slices + 2 Stage C hardening commits; zero overlap with open PRs `#792–#809`, zero answer-key edits, zero new dependencies, `USD 0` paid provider spend)

## Headline Results

| Target | Metric | Before (Baseline) | After (`a8da3ed30` unless noted) | Improvement | Guard / Verification |
| :--- | :--- | ---: | ---: | ---: | :--- |
| `REF-001` | Python `jscpd` clones | `10` clones (`84` lines) | `3` clones (`25` lines) at `00233487d` | **`-70%`** (the `run_activity` / `run_metadata` pair had `0` clones at `a8da3ed30`) | `tests/test_react_run_activity.py` |
| `REF-002` | Web `jscpd` duplication (`<= 3.00%` CI limit) | `2.96%` (`1,057` clones) | `2.93%` (`1,046` clones) | **`-11` pairs (`-106` lines)** | `npm --prefix web run duplication` + `174` Vitest files |
| `PERF-001` | `get_snapshot_single_run` (150 runs, `K=5`) | `26.760 ms` (IQR `0.516`) | **`13.961 ms`** (IQR `0.899`) | **`-47.8%`** (SIG, `deepcopy 31,160 -> 0`) | `tests/test_react_sources.py` |
| `PERF-002` | `get_library` warm / cold (150 runs, `K=5`) | `47.099` / `363.557 ms` | **`33.133`** / **`313.637 ms`** | **`-29.7%`** / **`-13.7%`** (`SQL 168 -> 20`) | `tests/test_library_db_routes.py` (CAS/rollback/UTF-8) |
| `PERF-004` | `get_activity_warm` (150 runs, `K=5`) | `8.382 ms` (`150` opens) | **`2.674 ms`** (`0` opens) at `c2c9c48a4` | **`-68.1%`** (`-100%` opens) | `tests/test_react_run_activity.py` (fd/TOCTOU/ABA/Win) |

The final `a8da3ed30` profile recorded `2.516 ms` and `0` state opens for `get_activity_warm`.

## Recommended PR Split (`<= 800` Changed Lines per PR per `OD-6` / `D-SW-3`)
Each slice folds its corresponding Stage C hardening delta cleanly under `<= 800` lines with zero open-PR overlap:
1. **PR A — `REF-001` (`560` lines):** `run_metadata.py` + `run_activity.py` provenance deduplication (`70be2f79f` + `M4` from `c2c9c48a4`).
2. **PR B — `REF-002` (`532` lines):** 12 `web/src/**` TS/TSX clone cleanups + `chartTitleOf` in `leads/kit/tables.ts` (`00233487d` + `L1` from `c2c9c48a4`).
3. **PR C — `PERF-001` (`195` lines):** `sources.py:enrich` targeted copy optimization (`df10a90aa` + docstring from `c2c9c48a4`).
4. **PR D — `PERF-002` (`796` lines):** `library.py` bulk `JOIN runs r` + content-addressed LRU + atomic CAS (`7aa794292` + `library` hunks from `c2c9c48a4` & `a8da3ed30`).
5. **PR E — `PERF-004` (`673` lines, stacked on PR A):** `run_activity.py` POSIX stat/descriptor-guarded cache (`7931e44c1` + `run_activity` hunks from `c2c9c48a4` & `a8da3ed30`).
6. *(Optional docs PR / attached to final PR):* `docs/sweeps/both/runs/2026-12-16/*` + trimmed `VERIFICATION.md`.

## Verification, Reviews & Named Gaps
- **Gates (all exit `0` locally under `D-SW-1b` sequential exception):** `tools/quality_gate.py` (`0` findings), `--checks security` (`0` findings), `mypy react_frontend` (`0` issues), `lint-imports` (`5` kept), `745` targeted Python tests + `324`/`211` re-runs on final commits, `eslint`, `prettier`, `tsc`, `knip`, `fallow@3.51.0`, `jscpd` (`2.93%`), `test:scripts`, `audit`, `test:file:gates`, `build` (`deterministic=true`), `proof:connected` (`23/23` Chrome 159), `gitleaks_tracked.sh`, `BASE=main gitleaks_pr_history.sh`, and agent sync `diff -rq`.
- **Whole-Branch Reviews:**
  - **Pass 1 (Astra `gpt-6.3-astra`, high, `default`):** **CODE VERDICT `PASS`** (`0` High, `0` Medium, `0` Low remaining on `a8da3ed30`).
  - **Pass 2 (`mx-architect`, Gemini review seat, incl. `confidence-review` & `rewrite-tournament`):** **`0` High, `0` Medium code findings** (`Incumbent holds` on `library.py` and `run_activity.py`; `M-1` PR split addressed above).
  - **Named Cross-Vendor Gap:** Claude D539 seat (`claude -p`) returned `ECONNREFUSED` in this shell environment and is recorded honestly as unrun (never filled by another vendor).

## Not Verified
- Hosted GitHub Actions `checks.yml` (unpushed branch per `OD-6`), full repository pytest suite, `@pytest.mark.slow` / `@pytest.mark.live` suites, and full sharded Vitest coverage suite.
- Native Windows (`os.name == "nt"`) runtime execution (simulated via monkeypatch only), Edge/Safari/Firefox browsers (Chrome `159.0.8154.60` verified), and real multi-process OS-level SQLite WAL / directory-swap races.
- Claude D539 pre-merge review seat (`claude -p` blocked by `ECONNREFUSED` in shell) and `PERF-003` (`EvidenceGaps` lazy split, deferred due to synchronous protected answer keys).
- Pre-existing out-of-scope fd leak in `src/deploy_vii/platform_io.py:123-126` (`L4`, referred to owner).
