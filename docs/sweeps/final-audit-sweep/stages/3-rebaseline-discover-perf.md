# Stage 3: Re-baseline & Discover Performance

## Inputs

| Layer | File | Section | Why |
|---|---|---|---|
| L1 | `docs/sweeps/final-audit-sweep/FINDINGS-SCHEMA.md` | `perf` Fields | Scoring, harness, and stats schema |
| L2 | `docs/sweeps/final-audit-sweep/CONTRACT.md` | §5 | Re-baseline barrier, Median+IQR, bands, `score >= 2.0` |
| L3 | `docs/audit/2026-11-16-final/output/6-sweep/report.md`, `docs/sweeps/2026-11-13-optimisation-review/REPORT.md` | Prior findings | Avoid stale baselines; verify if already resolved |
| L4 | `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/register.md` | Sealed Stage 2 SHA | Confirm Stage 2 is frozen before profiling |

## Process

1. **Strict re-baseline barrier:** Discard all pre-Stage-2 timings. Build `npm --prefix web run build` on the sealed Stage 2 tree and confirm zero concurrent test/build processes.
2. **Sequential coordinator profiling (Chrome DevTools MCP / CDP):**
   - Primary coordinator (only role with MCP tools) runs Chrome DevTools MCP (`--memoryDebugging --isolated --no-usage-statistics --no-performance-crux`) sequentially on synthetic `proof.serve` routes including Clean-Sheet `LibraryIndex`/`IssuerRow`/`CommandPalette` (`K = 3` cold isolated contexts for LCP/INP/render; fixed-fixture heap snapshots for `memory-leak-debugging`), writing summaries to `.superpowers/sdd/final-audit-sweep-<YYYY-MM-DD>/traces/`.
   - Clients without MCP run standalone deterministic Playwright + CDP scripts via `run_command`. **Lock one harness per dimension** for the rest of the sweep.
3. **Sequential timed backend/CI captures & parallel code investigation:**
   - **Sequential timed captures (zero concurrent load):** Run **Production Python/PDF/OCR** (`cProfile` / `tracemalloc` on `tools/ocr_benchmark.py`, `src/deploy_workflow/research/pdf_extract.py`, `react_frontend/`, `react_frontend/coverage.py`, `src/deploy_workflow/credit_snapshot.py`, and `proof/test_launcher.py`; `K = 5` after 1 warm-up) and **CI critical path** (`pytest --durations=25`, slowest Vitest files) sequentially so no concurrent suite perturbs timings, alongside `vite` raw/gzip bundle bytes (`noise = 0`, 2 runs).
   - **Parallel read-only investigation & skeptic ranking:** Once captures are saved, run parallel read-only investigators (`optimize`, `vercel-react-best-practices`) and skeptics to attribute hot paths and rank `PERF-*` rows (`Impact * Confidence / Risk`); require `Confidence >= 2` and `score >= 2.0` (total `REF-*` + `PERF-*` rows `<= 40`).
4. **Freeze Stage 3 baseline:** Record matched baselines in `measurements.md` and ranked candidates in `register.md` before Stage 4.

## Outputs

- `.superpowers/sdd/final-audit-sweep-<YYYY-MM-DD>/traces/` & `raw/perf-*.jsonl` (raw profiles, heap summaries, gitignored)
- `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/measurements.md` (Stage 3 isolated baseline table)
- `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/register.md` (ranked `PERF-*` rows added)
