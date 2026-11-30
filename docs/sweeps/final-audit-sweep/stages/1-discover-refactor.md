# Stage 1: Discover Refactoring Candidates

## Inputs

| Layer | File | Section | Why |
|---|---|---|---|
| L1 | `docs/sweeps/final-audit-sweep/FINDINGS-SCHEMA.md` | JSONL Fields | Canonical `REF-*` row schema and statuses |
| L2 | `docs/sweeps/final-audit-sweep/CONTRACT.md` | §0 (`OD-1`, `OD-4`), §2, §4 | Signal exclusion, protected assets, 40-row cap |
| L3 | `docs/audit/2026-11-16-final/output/6-sweep/report.md`, `docs/rulings/2026-11-29-cpdr-host-web-search-and-pdf.md` | Prior findings, research rules | Avoid redoing closed items (`#220–#224`); cover new Wave 1 / research surfaces |
| L4 | `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/knowledge.md` | Baseline | Stage 0 measured starting metrics |

## Process

1. **Parallel read-only surface investigators** (`workspace: "inherit"` in `/swarm`, or read-only `mx-*` subagents):
   - **Frontend (`web/`):** Run `fallow`, `knip`, `jscpd`, and `vercel-composition-patterns` audit across `web/src/` (including Clean-Sheet Wave 1 `web/src/clean-sheet/*`, `web/src/styles/clean-sheet.css`, redesigned `LibraryIndex`/`IssuerRow`/`CreditView`/`TraceDrawer`, and `web/src/pages/connected/signal.ts`; excluding `web/src/pages/signal/` and closed `purposeReport` clone `#224`).
   - **Python (`src/`, `react_frontend/`, `apps/`, `proof/`, `tools/`):** Run `finding-duplicate-functions`, `ponytail-audit`, `rewrite-tournament-sweep` discovery, and `ruff-gate.toml` complexity hotspots (`C901 > 15`, `PLR09xx`) including `src/deploy_workflow/credit_os/`, `src/deploy_workflow/update_library.py`, `research/{pdf_extract,plan,websearch,weblookup}.py`, `research/web_denylist.json`, and `method_scripts_cp1c.py` (excluding `src/deploy_workflow/signal/`; preserve remaining `apps/issuer-library/` packaging/shim/fixtures/`engine/run_workflow.py`; skip closed Phase 5A–5C1 `#220–#223`: `.importlinter` zero-ignore, `credit_os` move, `issuer-library` pkg drop, `context_cites` unification into `deploy_vii`, `cp3_relative_value` dedup).
   - **Test & proof surface:** Identify duplicated fixtures, dead helpers, and brittle assertions without editing `tests/test_signal_*.py`.
2. **Skeptic pass:** Every investigator row MUST be challenged by a separate read-only skeptic (`mx-precise` or `mx-invariants` on sensitive paths) checking `gitnexus-impact-analysis`, all dynamic/runtime callers, `OD-4` protection, and causal reproducers for suspected defects.
3. **Consolidate:** Deduplicate by root cause, assign `REF-001..` IDs (reserving headroom within the **40-row** sweep cap for Stage 3 `PERF-*` rows), mark unconfirmed suspicions as evidence gaps, and flag `OD-4` items as `decision`.

## Outputs

- `.superpowers/sdd/final-audit-sweep-<YYYY-MM-DD>/raw/refactor-*.jsonl` (investigator + skeptic evidence)
- `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/register.md` (consolidated `REF-*` rows with `owned_paths`)
- `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/progress.md` (updated after Stage 1)
