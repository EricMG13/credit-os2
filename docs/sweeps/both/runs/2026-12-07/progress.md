# Progress (`both`: Refactoring + Optimization) · Section `app` · 7–8 December 2026

| Field | Value |
|---|---|
| Branch | `app_performance_optimization_sweep` |
| Sweep Base SHA | `799803503792f168e4dc1f9679ade54f3e7dd6ef` (`origin/main` at start, tree `4301f53764bd23578bcc9baa9dc8e75cbe178cf5`) |
| Sealed Stage A SHA | `5139d3d2cb9dbd97b55e63caa5e00b68ef66df9e` (tree `c5ed1e39a42abde38f0071c3ee1779c3a954412c`) |
| Final Code SHA | `6c58e8f45` (7 code commits; upstream `origin/main` moved separately to `36c44d80d` — reconcile via PR manager on owner word) |
| Authorized Scope | Section `app` (`web/`, `react_frontend/`, `apps/issuer-library/`, excl. Signal news per `OD-1`) |
| Current Phase | **COMPLETE (Stages A, Re-baseline Barrier, B, and C verified; awaiting owner push/merge authorization per `OD-6`)** |
| Live / Provider Spend | `USD 0` (`OD-3`) |

## Completed Stages

1. **Prepare & Discover (both lanes):** Reset clean branch to `799803503`, installed `.venv` & `web/node_modules`, profiled bundle/Python/browser/structural baselines, wrote `CONTRACT.md`, `goal.txt`, `knowledge.md`, `measurements.md`, `register.md`, and obtained owner approval (`D-REF-006=YES`, `D-REF-007=YES`, `D-PERF-007=NO`, `xloop=no`).
2. **Pre-dispatch `mx-advisor` Critique:** Completed (`562c58b3`); all 12 rulings (`R-ADV-01..12`) applied to plan, register, and briefs before dispatch.
3. **Stage A — Refactoring (`ec336e693`, `5139d3d2c`):** Completed `REF-001`..`REF-007` across Tasks A1–A3; all 3 passed `mx-precise` first-pass (`fix-rounds=0`, `gates-first-pass=y`).
4. **Mandatory `both` Re-baseline Barrier (`5139d3d2c`):** Re-measured `vite-bundle`, `cprofile-tracemalloc`, and `playwright-cdp` sequentially in isolation on sealed Stage A.
5. **Stage B — Optimization (`059ae801c`, `d399b21af`, `18cd34270`, `5628e8a96`, `6c58e8f45`):**
   - **Accepted (`8`):** `PERF-001`, `PERF-002`, `PERF-003`, `PERF-004`, `PERF-005`, `PERF-008`, `PERF-009`, `PERF-010`.
   - **Reverted / Deferred (`3`):** `PERF-006` (lazy `AdminConsole` saved `-7.80 KiB` < `10 KiB` floor — reverted cleanly), `PERF-007` (owner `D-PERF-007=NO`), `PERF-011` (deferred CI test backlog).
   - Caught & fixed `admission_published_miss_120` cold-miss double-read regression (`5628e8a96`) and `answerKey.G6` / `limitations.answerKey` / `Evidence` & `Forecast` Recharts coupling (`6c58e8f45`).
6. **Stage C — Pre-merge Verification:**
   - Python quality/security/mypy/gitleaks (`0` findings, `0` leaks), affected pytest (`1,919` passed in-scope; `0` in-scope failures), frontend lint/format/typecheck/knip/fallow/duplication/build/scripts/file-gates (all `0`), affected Vitest (`477/477` files, `5,464` passed + `4/4` cold-cache files `32/32`).
   - `confidence-review` (`0` confirmed defects) and `rewrite-tournament` (Incumbent holds on `CoverageService._get_or_build_monitor` and `admission.published`).
   - Real-browser proof: `proof:connected` `2/2` (Chrome `158.0.8127.108` & Edge `158.0.4370.61`) + live `browser` subagent (`Model: "flash"`, host-verified `http://127.0.0.1:18421`, 5/5 journeys, `0` console/page errors, Impeccable desktop pass).
   - Whole-branch `mx-architect` `adversarial-reviewer` (`799803503..6c58e8f45`): **PASS (`CLEAN` — `0 High / 0 Medium / 5 Low / 3 Info`)**.

## Next Step (Owner Authority)

No push or merge performed (`OD-6`). Awaiting owner authorization to publish stacked PRs (each `<= 800` changed lines where feasible) and reconcile against current `origin/main` (`36c44d80d`).
