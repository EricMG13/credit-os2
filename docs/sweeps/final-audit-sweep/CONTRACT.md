# Final Audit Sweep Contract

## 0. Owner Decisions (Apply Defaults Unless Owner Redirects)

| ID | Topic | Standing Default |
|---|---|---|
| `OD-1` | Signal scope | Exclude Signal news (`src/deploy_workflow/signal/`, `web/src/pages/signal/`, `docs/signal/`, `tests/test_signal_*.py`) from edits and dead-code classification; Signal tests must still pass. Honor `docs/rulings/2026-11-28-offline-local-work-pc-signal.md` and `docs/rulings/2026-11-28-retire-static-signal-mount.md` (static `#/signal` retired; fixture at `web/test-fixtures/signal-scenes.json`). Connected colour-as-signal `web/src/pages/connected/signal.ts` (`docs/rulings/2026-11-27-colour-signal-build.md`) IS in scope. |
| `OD-2` | Execution & model routing | Portable primary: coordinator + isolated git worktrees + `tools/dev_ledger.py` (4-worker ceiling). Optional `/swarm` via `SWARM-PROMPT.md`. Model routing follows active client (`GEMINI.md`, `CLAUDE.md`, or `AGENTS.md`). |
| `OD-3` | Paid / live runs | Not authorized. Zero `--live` calls, zero provider spend; offline/synthetic/deterministic fixtures only. |
| `OD-4` | Public / visible removals | Preserve remaining `apps/issuer-library/` (`packaging/`, `update_library.py` shim, `fixtures/`, `engine/run_workflow.py`; `credit_os/*` moved to `src/deploy_workflow/credit_os/`, `update_library.py` folded into `src/deploy_workflow/update_library.py`, workspace package dropped), static `web/index.html` (without retired static `#/signal` mount), public routes, and user-visible controls. Verify live status in Stage 0; removals require explicit owner decision. |
| `OD-5` | Dependencies & lockfiles | No new dependencies, no pin bumps, no `pyproject.toml` / `uv.lock` / `web/package-lock.json` churn without a decision record. |
| `OD-6` | PR structure & merge | Target `main`; ≤ 800 changed lines per PR (excluding lockfiles). Split into Refactoring PR and Optimization PR if needed (or one combined PR if ≤ 800 lines). Never auto-merge; owner authorizes merge. |

## 1. Authority & Base Comparison

- **Authority:** `AGENTS.md`, active client rules (`GEMINI.md` / `CLAUDE.md`), `docs/QUALITY-GATE.md`, `docs/rulings/*`, `tests/test_repo_rules.py`, and `docs/superpowers/specs/2026-11-27-dev-coordinator.md`.
- **Base & comparison:** Plan authored against `origin/main` at `39dbf7832`. Stage 0 MUST refresh `BASE` to current `origin/main` HEAD (`git rev-parse origin/main`), record `git status --short` and dirty/untracked identities, and cut isolated branch/worktrees from `BASE`. Never hardcode `39dbf7832` at launch.

## 2. Scope, Ownership & Protected Behavior

- **In-scope:** `src/` (including `src/deploy_workflow/credit_os/`, `src/deploy_workflow/update_library.py`, `research/{pdf_extract,plan,websearch,weblookup}.py`, `research/web_denylist.json`, `method_scripts_cp1c.py` per `docs/rulings/2026-11-29-cpdr-host-web-search-and-pdf.md`), `react_frontend/`, remaining `apps/issuer-library/`, `proof/`, `tools/`, `web/` (including Clean-Sheet Wave 1 `web/src/clean-sheet/*`, `web/src/styles/clean-sheet.css`, `CleanShell`, `CommandPalette`, `Limitations`, redesigned `LibraryIndex`/`IssuerRow`/`CreditView`/`TraceDrawer`), and affected tests/docs. Concurrent writers NEVER share a checkout directory (`quality_gate.py`, `web/dist/`, `proof-artifacts/`, and test runs cross-contaminate).
- **Protected assets & invariants:** `docs/reuse/selected-methods/` (sha256-pinned archive), 5 zero-ignore `.importlinter` contracts (2 exhaustive layer, 3 forbidden; no new `ignore_imports`), tracked `.xlsx` (`docs/templates/portfolio.template.xlsx`, `proof/northbridge-portfolio.xlsx`), `WORKBOOK_WRITERS_ALLOWED` (`src/deploy_workflow/credit_snapshot_workbook.py`), `docs/audit/` and `docs/sweeps/` historical records, instruction files ≤ 200 lines (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`), `VERIFICATION.md` < 1,000 lines, zero credential files, exact figures/periods/units/missing-vs-zero/source provenance, and offline runtime.
- **No proactive UI audit:** Exclude `critique`, `audit`, `harden`, `polish`, `a11y-*` discovery and Windows/work-PC ZIP rehearsal; display-affecting changes still trigger the Stage 5 real-browser + `impeccable` gate (`AGENTS.md`, `GEMINI.md`).

## 3. Gates & Baseline Commands

All commands run from repo root with bounded waits (no shell `sleep`; no GNU `timeout` assumed on macOS; use Python `subprocess` / tool timeouts):

- **Python gate & import direction:** `uv run python tools/quality_gate.py --base origin/main` (enforces `tools/ruff-gate.toml`, `C901 <= 15`, `PLR09xx`, `ruff format`, strict `mypy`, `.importlinter`).
- **Fast Python tests:** Run `npm --prefix web ci` first (so `tests/test_signal_*.py` execute against real React/esbuild), then run `.github/workflows/checks.yml`'s `fast-tests` command: `uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" $deselect tests proof/test_launcher.py` (with `$deselect` built from `tests/known-failures.txt`; shard if any invocation nears 300s).
- **Frontend gates:** `npm --prefix web run lint`, `format:check`, `typecheck`, `unused` (knip), `npx --yes fallow@3.8.1 dead-code --root web` (`docs/rulings/2026-11-28-fallow-in-ci.md`), `npm --prefix web run duplication`, `npm --prefix web test`, `npm --prefix web run build`, `npm --prefix web run test:scripts`, `npm --prefix web run audit`, `CI=true npm --prefix web run test:file:gates`, and `npm --prefix web run proof:connected` (strictly *after* `build` and on a clean `git status --short`).
- **Conditional dashboard proof:** If `tools/dev_dashboard*`, `tools/dev_ledger.py`, or `web/scripts/dev-dashboard-proof.mjs` changed, run `mkdir -p proof-artifacts/dev-dashboard && CREDIT_OS2_DASHBOARD_PROOF=proof-artifacts/dev-dashboard node web/scripts/dev-dashboard-proof.mjs`.
- **Secrets:** `bash tools/gitleaks_tracked.sh` and (post-commit only, with >= 1 commit in `origin/main..HEAD`) `BASE=main bash tools/gitleaks_pr_history.sh`.
- **Tool honesty:** `pyproject.toml` pins `pytest`, `ruff`, `mypy`, `hypothesis`, `import-linter` (NOT `complexipy`, `bandit`, `pip-audit`, or `mutmut`). Measure Python complexity/suppressions via `uv run ruff check --config tools/ruff-gate.toml`, Python duplication via `node web/node_modules/jscpd/run-jscpd.js --threshold 3 --format python src react_frontend apps proof tools` (after `npm --prefix web ci`), and property tests via `hypothesis` / `fast-check`. Record unrun tools (e.g. `mutmut`) under `Not verified:`.

## 4. Refactoring Targets & Stop Conditions

- **Targets:** Remove confirmed unreachable/dead code (`fallow`, `knip`, cross-reference callers), reduce `jscpd` duplication below 3% on touched modules, lower `C901 > 15` / `PLR09xx` complexity, and tighten shared contracts (`codebase-design`, `vercel-composition-patterns`). Skip already-closed Phase 5A–5C2 items (`#220–#224`).
- **Stop conditions & safety caps:** Max **40 candidate rows** across Stages 1–4. Max **2** `mx-feature` fix rounds per task (+ 1 `mx-autonomous`-planned round 3; no round 4 — escalate to owner). Loops/probes capped `<= 1,000` (macOS 16,384-thread kernel-panic guard; simulate OS limits via mocks). Two consecutive non-reproducing perf candidates halt that lane to re-profile.

## 5. Optimization Measurement Contract

- **Re-baseline barrier:** Stage 3 MUST re-profile and re-measure on the final Stage 2 refactored tree; earlier baselines are void.
- **Harness & isolation:** Run benchmarks sequentially with zero concurrent test suites. Coordinator owns **Chrome DevTools MCP** (`--memoryDebugging --isolated --no-usage-statistics --no-performance-crux`); clients without MCP use deterministic Playwright + CDP scripts. Lock **one** harness per dimension across matched before/after pairs.
- **Separate workloads:** Track **production** (`proof.serve` routes including Clean-Sheet `LibraryIndex`/`IssuerRow`/`CommandPalette`, `tools/ocr_benchmark.py`/PDF fixtures, `src/deploy_workflow/research/pdf_extract.py`, `react_frontend/`, `react_frontend/coverage.py`, `src/deploy_workflow/credit_snapshot.py`, `proof/test_launcher.py`) separately from **CI/test critical path** (`pytest --durations=25`, slowest Vitest files).
- **Single noise estimator (timed dimensions):** **Median** + **IQR (`P75 - P25`)** on `K = 5` isolated runs after 1 warm-up (Python/service/PDF/OCR/test) or `K = 3` isolated cold browser contexts. Minimum contract thresholds: **`>= 10%` median reduction** for production latency/LCP/PDF/OCR and **`>= 15%` median reduction** for CI/test critical path. Acceptance requires median gain `>=` contract threshold **AND** `>= 2 * max(IQR_before, IQR_after)`.
- **Deterministic dimensions (`noise = 0`, 2 identical runs):** Bundle raw/gzip bytes & API payload bytes (`>= 5%` or `>= 10 KiB`), deterministic work counts (`>= 15%` calls/queries/renders/allocations on a hot path), fixed-fixture retained-heap delta (`>= 15%`).
- **Scoring & floor:** `score = (Impact * Confidence) / Risk`; ties favor lower Risk. Implementation requires **`Confidence >= 2` AND `score >= 2.0`**. Impact bands: `5` (>= 35% hot path or >= 150 KiB bundle / >= 25% CI critical path), `4` (20–34% or 75–149 KiB), `3` (10–19% or 25–74 KiB), `2` (5–9% or 10–24 KiB), `1` (< 5% / < 10 KiB). Confidence: `1` hypothesis, `2` reproduced profile attribution, `3` trial patch measured gain + intact behavior. Risk: `1` leaf, `2` pinned read path, `3` shared helper, `4` cache/concurrency/schema seam, `5` money/ordering/security/invariant.
- **Regression guards:** Every accepted optimization leaves a deterministic work-count/size/allocation guard (no wall-clock assertions in CI) and zero regression on protected dimensions.

## 6. Runtime, State & Completion Criteria

- **Runtime routing:** Gemini (`GEMINI.md`: `mx-scaffold`/`mx-feature` `flash`, `mx-precise`/`mx-invariants`/`mx-autonomous`/`mx-architect`/`mx-advisor` `pro`, `mx-adversary` `pro`/`inherit`, `browser` `flash`, `dev_ledger.py` `client: "gemini" unmetered: true`); Claude (`CLAUDE.md` + `dev_claude_activity.py bind` + `/ship`); Codex (`AGENTS.md` Astra medium native subagents + `dev_ledger.py`).
- **State:** Lean Markdown outputs under `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/`; raw traces, `.heapsnapshot`, probes, and JSONL under gitignored `.superpowers/sdd/final-audit-sweep-<YYYY-MM-DD>/`.
- **Void conditions:** Any un-refreshed stale `BASE`, concurrent shared-checkout edits, mixing MCP vs CDP across a before/after pair, unverified optimization below threshold or `< 2 * IQR`, edited answer keys/weakened assertions, Signal edits without `OD-1` override, or missing browser/`impeccable` proof on display-affecting diffs voids completion.
- **Completion:** Stage 5 finish order complete, `report.md` and trimmed `VERIFICATION.md` (< 1,000 lines) written, `gitleaks` clean, unmerged PR(s) ≤ 800 changed lines targeting `main`, and final report ending with `Not verified:`.
