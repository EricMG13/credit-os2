# Stage 1: Discover Refactoring Candidates

## Inputs

| Layer | File | Section | Why |
|---|---|---|---|
| L1 | `docs/sweeps/final-audit-sweep/FINDINGS-SCHEMA.md` | JSONL Fields | Canonical `REF-*` row schema and statuses |
| L2 | `docs/sweeps/final-audit-sweep/CONTRACT.md` | §0 (`OD-1`, `OD-4`), §2, §4 | Signal exclusion, protected assets, 40-row cap |
| L3 | `docs/audit/2026-11-16-final/output/6-sweep/report.md`, `.importlinter` | Prior findings, `ignore_imports` | Avoid redoing closed items; target real import debt |
| L4 | `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/knowledge.md` | Baseline | Stage 0 measured starting metrics |

## Process

1. **Parallel read-only surface investigators** (`workspace: "inherit"` in `/swarm`, or read-only `mx-*` subagents):
   - **Frontend (`web/`):** Run `fallow`, `knip`, `jscpd`, and `vercel-composition-patterns` audit across `web/src/` (including `web/src/pages/connected/signal.ts`, excluding `web/src/pages/signal/`).
   - **Python (`src/`, `react_frontend/`, `apps/`, `proof/`, `tools/`):** Run `finding-duplicate-functions`, `ponytail-audit`, `rewrite-tournament-sweep` discovery, `ruff-gate.toml` complexity hotspots (`C901 > 15`, `PLR09xx`), and `.importlinter` `ignore_imports` removal analysis (excluding `src/deploy_workflow/signal/`).
   - **Test & proof surface:** Identify duplicated fixtures, dead helpers, and brittle assertions without editing `tests/test_signal_*.py`.
2. **Skeptic pass:** Every investigator row MUST be challenged by a separate read-only skeptic (`mx-precise` or `mx-invariants` on sensitive paths) checking `gitnexus-impact-analysis`, all dynamic/runtime callers, `OD-4` protection, and causal reproducers for suspected defects.
3. **Consolidate:** Deduplicate by root cause, assign `REF-001..` IDs (reserving headroom within the **40-row** sweep cap for Stage 3 `PERF-*` rows), mark unconfirmed suspicions as evidence gaps, and flag `OD-4` items as `decision`.

## Outputs

- `.superpowers/sdd/final-audit-sweep-<YYYY-MM-DD>/raw/refactor-*.jsonl` (investigator + skeptic evidence)
- `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/register.md` (consolidated `REF-*` rows with `owned_paths`)
- `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/progress.md` (updated after Stage 1)
