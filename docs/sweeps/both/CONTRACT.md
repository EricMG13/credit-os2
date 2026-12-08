# Refactoring & Optimization Sweep Contract (`both`) · Section `app` · 7 December 2026

Kind **`both`** (`refactoring` first → mandatory re-baseline barrier → `optimization`), scope `section: app` (`web/`, `react_frontend/`, `apps/issuer-library/`, excluding Signal news per `OD-1`). Steps authorized now: **`prepare` + `discover`** across both lanes. **`launch` requires explicit owner approval** after reviewing the combined register and Launch Approval Card.

## Authority

- **Project & client rules:** `AGENTS.md`, `GEMINI.md`, `docs/QUALITY-GATE.md`, `docs/rulings/*`, `tests/test_repo_rules.py`, `.github/workflows/checks.yml`, `docs/superpowers/specs/2026-11-27-dev-coordinator.md`.
- **Standing owner decisions (`OD-1`..`OD-6`):**
  - `OD-1` Signal news (`src/deploy_workflow/signal/`, `web/src/pages/signal/`, `docs/signal/`, `tests/test_signal_*.py`, `react_frontend/signal_host.py`, `react_frontend/signal_companions.py`) excluded from edits; Signal tests must still pass. Connected colour-as-signal (`web/src/pages/connected/signal.ts`) is in scope.
  - `OD-2` Execution & routing: coordinator + `mx-*` subagents per `GEMINI.md` (4-worker ceiling, isolated git worktrees for concurrent writers, shared `.superpowers/dev.sqlite` via `tools/dev_ledger.py` with `client: "gemini"`, `unmetered: true`).
  - `OD-3` Paid / live provider runs: **not authorized** (`USD 0` spend, zero `--live` calls; offline synthetic/deterministic fixtures only).
  - `OD-4` Public / visible removals: preserve `apps/issuer-library/`, static `web/index.html`, connected `web/connected.html`, public routes, and user-visible controls. Removals require explicit owner decision.
  - `OD-5` Dependencies & lockfiles: no new dependencies, no pin bumps, no `pyproject.toml` / `uv.lock` / `web/package-lock.json` churn without a decision record.
  - `OD-6` PR structure & merge: target `main`, `<= 800` changed lines per PR (excluding lockfiles; split into Refactoring PR and Optimization PR(s) cleanly), never auto-merge (owner authorizes merge).

## Base and Comparison

| Identity | Value |
|---|---|
| Branch & worktree | `app_performance_optimization_sweep` at `/Users/ericguei/.gemini/antigravity/worktrees/credit-os-connected/app_performance_optimization_sweep` |
| Start & comparison base (`origin/main`) | `799803503792f168e4dc1f9679ade54f3e7dd6ef` (fetched 2026-12-07; tree `4301f53764bd23578bcc9baa9dc8e75cbe178cf5`) |
| Dirty inputs at start | None (`git status --short` clean before sweep docs; zero production files touched during `prepare` + `discover`) |
| Machine & toolchains | macOS 26.5.1 (25F80), Apple M1 Max (10 cores, 64 GiB RAM), Python 3.13.15 (`uv 0.12.5`), Node `v24.16.0`, Vite `6.4.5`, React `19.3.0`, Recharts `3.10.1`, Vitest `4.1.12`, Playwright `1.62.1`, Chrome `158.0.8127.108` |

## Scope and Ownership

- **In scope (`section: app`):** `web/`, `react_frontend/` (excl. `signal_host.py`, `signal_companions.py`), `apps/issuer-library/`, and affected tests (`tests/test_react_*.py`, `tests/test_coverage_*.py`, `tests/test_library_*.py`, `web/src/**/*.test.*`).
- **Out of scope:** Analytical LLM modules/prompts (`src/deploy_workflow/owners/`, `prompts/`), Signal news (`OD-1`), predecessor repos, historical `runs/`, `docs/reuse/selected-methods/` (sha256-pinned archive), tracked `.xlsx` templates, `docs/audit/` and prior `docs/sweeps/*` records.

## Mandatory `both` Execution Barrier

1. **Stage A (Refactoring Launch):** Execute approved `REF-*` rows first (with causal failing tests for confirmed code defects, measurable before/after structural metrics, per-task `mx-precise` review, and affected gates). Seal the final refactored tree.
2. **Re-baseline Barrier:** Discard pre-refactoring optimization timings. Re-build (`npm --prefix web run build`) and re-run sequential isolated optimization baselines (`vite-bundle`, `cprofile-tracemalloc`, `playwright-cdp`) on the **actual final Stage A tree** before landing any `PERF-*` candidate.
3. **Stage B (Optimization Launch):** Execute approved `PERF-*` rows (`Confidence >= 2`, `score >= 2.0`) against the Stage A re-baseline, verifying matched before/after acceptance (`>= threshold` AND `>= 2 * max(IQR_before, IQR_after)`), zero regression on protected dimensions, and deterministic regression guards.
4. **Stage C (Pre-merge Finish):** Full quality gates (`quality_gate.py --base origin/main`, `--checks security`, affected pytest/Vitest/knip/Fallow/jscpd/build/test:scripts/file-gates/gitleaks), `confidence-review`, `rewrite-tournament` on nontrivial changed functions, real-browser Chrome proof (`proof:connected` + candidate assertions + Impeccable on rendered state for display-affecting diffs), whole-branch `mx-architect` (`adversarial-reviewer`), and `VERIFICATION.md` (< 1,000 lines).

## Protected Behavior

- Exact analytical figures, periods, units, missing-vs-zero semantics, currency, tie-breaking/sort order, source provenance, and trace-drawer integrity (`AGENTS.md`, `tests/test_repo_rules.py`).
- Offline operation (zero non-loopback network requests; static `file://` IIFE compatibility in `web/vite.config.ts` with `assetsInlineLimit: 0`).
- 5 zero-ignore `.importlinter` contracts, `WORKBOOK_WRITERS_ALLOWED`, zero credential files, `VERIFICATION.md` < 1,000 lines, instruction files `<= 200` lines, strict tenant/watchlist isolation and cache purge eviction.

## Gates and Baseline Commands

- **Python quality, imports & security:** `uv run python tools/quality_gate.py --base origin/main` (ruff, format, complexity `<= 15`, strict mypy, `.importlinter`) and `--checks security` (bandit floor/ratchet, `pip-audit --strict`, `npm audit --omit=dev`).
- **Repo rules & secrets:** `uv run pytest -q -p no:cacheprovider tests/test_repo_rules.py`, `bash tools/gitleaks_tracked.sh`, and (post-commit) `BASE=main bash tools/gitleaks_pr_history.sh`.
- **Affected Python tests:** `TMPDIR=/tmp uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" tests/test_react_*.py tests/test_coverage_*.py tests/test_library_*.py tests/test_issuer_library_packaging.py`.
- **Frontend gates:** `npm --prefix web run lint`, `format:check`, `typecheck`, `unused` (`knip`), `npx --yes fallow@3.51.0 dead-code --root web`, `npm --prefix web run duplication`, `npm --prefix web test`, `npm --prefix web run build`, `npm --prefix web run test:scripts`, `CI=true npm --prefix web run test:file:gates`, `npm --prefix web run proof:connected`.

## Targets & Measurement Contract

### Refactoring Targets (`REF-*`)
- **Structural seams:** Decouple data helpers from chart UI modules (`LegacyForecast.tsx` → chart-free `legacyForecastGrid.ts`) to remove unintended Recharts coupling.
- **Measured TS complexity:** Lower top TypeScript McCabe complexity outliers (`RunProgress` CC=82, `Monitor` CC=60, `MonitorRatingTabbedCard` CC=55) to `<= 20` per extracted unit.
- **Duplication headroom:** Keep `web/src` overall `jscpd` comfortably below the `3.00%` CI gate (baseline `2.80%`, `tsx` `2.91%`) by eliminating confirmed production source clones (`EvidenceHandoffs`/`EvidenceSources`, `SavedViewsMenu`/`WatchlistManager`, `resize.fixture`/`setup.ts`, `AnalysisCharts`).
- **Suppression & config ratchet:** Reduce Python `# type: ignore` (`1 → 0` in `react_frontend/coverage.py:201`), `# noqa: PLR0913` in `screens.py` (`3 → 0`), and clean redundant `.fallowrc.json` entry patterns (`2 → 0` warnings).
- **Reconciled defects:** Repair owner-approved defects (`SW-22` `gapReader.ts`, `SW-21` `libraryTable/model.ts`) strictly TDD (causal failing test first).

### Optimization Measurement Contract (`PERF-*`)
- **Sequential isolation:** Zero concurrent builds/tests during timed captures. Lock **one** harness per dimension across matched before/after pairs.
- **Separate workloads:** Never mix **production** (`vite-bundle`, `cprofile-tracemalloc`, `playwright-cdp`) with **CI/test** (`pytest-durations`, `vite build`).
- **Noise estimator:** Median + inclusive IQR (`P75 - P25`) over `K = 5` serial runs after `1` warm-up (Python/build/CI) or `K = 3` cold isolated Chrome contexts per route (`playwright-cdp`, with 1 server warm-up request for `scale120`); deterministic bytes/work-counts (`noise = 0`, 2 identical runs).
- **Acceptance thresholds:**
  - Production timed latency / LCP / script / long task: `>= 10%` median reduction AND `>= 2 * max(IQR_before, IQR_after)`.
  - CI/test critical path: `>= 15%` median reduction AND `>= 2 * max(IQR_before, IQR_after)`.
  - Bundle raw/gzip bytes or API payload bytes: `>= 5%` OR `>= 10 KiB` (`noise = 0`).
  - Deterministic work counts or fixed-fixture peak/retained memory delta: `>= 15%`.
  - Zero regression on protected dimensions; every landed `PERF-*` leaves a deterministic regression guard.
- **Scoring (`score = Impact * Confidence / Risk`, floor `Confidence >= 2` and `score >= 2.0`):**
  - Impact `5` (`>=35%` hot path / `>=150 KiB` bundle / `>=25%` CI), `4` (`20–34%` / `75–149 KiB` / `20–24%` CI), `3` (`10–19%` / `25–74 KiB` / `15–19%` CI), `2` (`5–9%` / `10–24 KiB`), `1` (`<5%` / `<10 KiB`).
  - Confidence `1` hypothesis, `2` reproduced profile attribution, `3` trial patch measured gain with intact behavior.
  - Risk `1` leaf, `2` pinned read path, `3` shared helper, `4` cache/concurrency/schema seam (name invariant), `5` money/ordering/security/critical invariant.

## Runtime, Stop Conditions & State

- **Workers:** Coordinator (Gemini 4 Neon @ high); `mx-advisor` (`inherit`) before first dispatch; `mx-feature` (`pro`) / `mx-scaffold` (`flash`) writers; `mx-precise` (`pro`) per-task reviewers; `mx-invariants` / `mx-adversary` (`inherit`) on Risk `>= 4` / security seams; `mx-architect` (`inherit`) whole-branch review; `browser` (`flash`) live proof.
- **Caps:** Max **30 rows** combined (`REF-*` + `PERF-*`); max 2 `mx-feature` fix rounds per task (+ 1 `mx-autonomous` round 3; no round 4). Loops/probes `<= 1,000` (macOS 16,384-thread guard). Two consecutive non-reproducing perf candidates halt that lane to re-profile.
- **State & evidence:** Contract/goal at `docs/sweeps/both/{CONTRACT.md,goal.txt}`; lean Markdown under `docs/sweeps/both/runs/2026-12-07/{knowledge.md,measurements.md,register.md,progress.md}`; heavy scratch (probes, traces, JSON, CPU profiles) under gitignored `.superpowers/sdd/optimization-app-2026-12-07/`.
