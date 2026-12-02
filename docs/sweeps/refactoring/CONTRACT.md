# Refactoring sweep contract · changed-update · prepared 2 December 2026

Kind `refactoring`, scope `changed-update`. Prepared only: no discovery or launch is authorized by this file.
Gate commands, protected assets and owner decisions are reused from the
[final audit sweep contract](../final-audit-sweep/CONTRACT.md) (`OD-1`–`OD-6`, §2, §3) and are not repeated here.

## Authority

`AGENTS.md`, `CLAUDE.md`, `~/.claude/CLAUDE.md` (§1, §3, §7; the `~/Documents/credit-os` amendments do not apply to this repo),
`docs/QUALITY-GATE.md`, `docs/rulings/*`, `tests/test_repo_rules.py`, `.github/workflows/checks.yml`.
Retained: confidence-review on every modification; the §7 pre-merge review. Merges on the owner's instruction only.

## Base and comparison

| Identity | Value |
|---|---|
| Start commit | `0a5bc8ffc2f8863241cfe3370c3557b9c467eb9d` (= `origin/main` locally, not fetched), tree `3a51ba7cd3a5128970b2913f33f06773cd8d3e6c` |
| Comparison base | `7ec20130b432394e216e0f86f97cf44c09cf5da9` (tree `6883a906a…`), base of the 30 November final audit sweep |
| Why | Last audited base; its candidate `a1faf4d3e` is merged into the start commit. Range = 649 commits of unswept work. |
| Dirty inputs | None at prepare (`git status --short` empty) |
| Changed-file manifest | `.superpowers/sdd/sweep-refactoring-2026-12-02/changed-files.txt`, sha256 `c096333b…f67a`, 368 non-test code files (621 incl. tests; +63,560/−27,157) |

Manifest excludes Signal news (`OD-1`), JSON, Markdown and fixtures. Recompute both at launch; a different start commit voids this table.

## Scope and ownership

- In: manifest files plus callers/importers found by GitNexus `impact` (re-index first; check `gitnexus status`) or search.
  Heaviest areas: `web/src/pages/connected/{report,coverage,start,visuals}`, `src/deploy_workflow`, `react_frontend`, `web/src/clean-sheet`, `web/src/components/chart`, `tools`.
- Out: Signal news (`OD-1`), predecessor repos, historical run dirs, `docs/sweeps/**` and `docs/audit/**` records, lockfiles.
- Carried rows from the 30 November register, re-checked at base before reuse: REF-005, REF-006, REF-007, PERF-001 (deferred); REF-008, REF-009 (environment).
- Writers: one isolated worktree per task; no shared checkout. Other sessions' worktrees are not touched.

## Decisions and permissions

- Spend: none. No `--live`, no provider calls (`OD-3`).
- No new dependency, pin or lockfile change (`OD-5`). No behaviour change to figures, periods, units, missing-vs-zero or provenance.
- No removal of public routes or visible controls without an owner decision (`OD-4`).
- PR ≤ 800 changed lines excluding lockfiles (global §3); target `main`; never auto-merge.
- Open: none blocking discover.

## Targets (measured only)

Discover records before-values; launch acts only on rows with a measured cost in this range:
- `ruff` gate C901 > 15 / PLR09xx in changed functions (`uv run ruff check --config tools/ruff-gate.toml`).
- Duplication ≥ 3% in touched modules (`npm --prefix web run duplication`; jscpd for Python per final contract §3).
- Unused exports/files (`npm --prefix web run unused`, `npx --yes fallow@3.51.0 dead-code --root web`, the CI pin; the final contract's 3.8.1 is stale), each confirmed by reading every caller.
- Reproduced defects (causal failing test first).
Taste-only refactors do not qualify.

## Runtime

Claude controller writes no code. `mx-scaffold`/`mx-feature` implement; `mx-precise` reviews per task; `mx-adversary` only on money, ordering, security, secrets code; `mx-architect` (Opus/xhigh while Fable is limited) pre-merge. No goal runner used.

## Stop conditions

Max 25 register rows; max 12 rows launched. Two Sonnet fix rounds per task, a third via `mx-autonomous` plan, no fourth.
Launch wall-time cap 8 hours; on exhaustion remaining rows become `deferred`. Probes loop ≤ 1,000 iterations.

## State and evidence

| File | Path |
|---|---|
| Contract, goal | `docs/sweeps/refactoring/CONTRACT.md`, `goal.txt` |
| Register, progress, knowledge, report | `docs/sweeps/refactoring/runs/<YYYY-MM-DD>/` |
| Raw logs, probes, manifest | `.superpowers/sdd/sweep-refactoring-2026-12-02/` (gitignored) |

## Completion

All final-contract §3 gates plus `uv run python tools/quality_gate.py --checks security` exit 0 on the final tree; every register row has a status;
protected assets unchanged (sha256 on `docs/reuse/selected-methods/`, tracked `.xlsx`); browser + Impeccable proof for display-affecting diffs;
`VERIFICATION.md` < 1,000 lines (985 at prepare); report ends with `Not verified:`.
