# Final Audit Sweep (Refactoring & Optimization Plan Bundle)

Trigger phrase: `"final audit sweep"`. Authored against `origin/main` at `39dbf7832`; at launch, Stage 0 refreshes `BASE` to live `origin/main` HEAD.

## Scope & Exclusions

- **Included:** Repo-wide refactoring, dead-code/duplication cleanup, structural simplification, and isolated before/after performance & memory optimization across `src/` (including `src/deploy_workflow/credit_os/`, `src/deploy_workflow/update_library.py`, `research/{pdf_extract,plan,websearch,weblookup}.py`, `method_scripts_cp1c.py`), `react_frontend/`, remaining `apps/issuer-library/` (`packaging/`, `update_library.py` shim, `fixtures/`, `engine/run_workflow.py`), `proof/`, `tools/`, and `web/` (including Clean-Sheet Wave 1 `web/src/clean-sheet/*`, `web/src/styles/clean-sheet.css`, redesigned `LibraryIndex`/`IssuerRow`/`CreditView`/`TraceDrawer`, Coverage, Deliverables/Credit Snapshot, Exports, Forecast, Parallel CP-OS, Fault-Tolerant Resume, `.pptx`/OCR PDF stack, and connected colour-as-signal `web/src/pages/connected/signal.ts` per `docs/rulings/2026-11-27-colour-signal-build.md`).
- **Excluded:** Proactive UI/design discovery (`critique`, `audit`, `harden`, `polish`, `a11y-*`, design rubrics, clickable inventories), Windows/work-PC ZIP rehearsal, paid/`--live` model runs, and Signal news (`OD-1`: `src/deploy_workflow/signal/`, `web/src/pages/signal/`, `docs/signal/`, `tests/test_signal_*.py` stay read-only; Signal tests must still pass; see `docs/rulings/2026-11-28-offline-local-work-pc-signal.md` and `docs/rulings/2026-11-28-retire-static-signal-mount.md`).
- **Mandatory display gate:** Any accepted refactoring or optimization touching display-affecting paths (`checks.yml` `connected` trigger: `web/`, `src/`, `react_frontend/`, `apps/`, `proof/`, `prompts/`, `pyproject.toml`, `uv.lock`, `.github/workflows/checks.yml`) MUST still pass real-browser candidate proof + `impeccable` critique on rendered state in Stage 5 (`AGENTS.md`, `GEMINI.md`, `docs/superpowers/specs/2026-11-27-dev-coordinator.md`), or record explicit contract-only proof of no visible impact.

## ICM Routing & Stage Map (Stages 0–5)

| Stage | Contract | Purpose & Primary Skill Stack |
|---|---|---|
| 0 | [0-baseline.md](stages/0-baseline.md) | Refresh `BASE`, `gitnexus analyze --index-only`, mechanical baseline, `OD-4` live checks, `dev_ledger.py` approval card |
| 1 | [1-discover-refactor.md](stages/1-discover-refactor.md) | Parallel surface investigators + skeptics: `fallow`, `finding-duplicate-functions`, `ponytail-audit`, `rewrite-tournament-sweep`, `gitnexus-impact-analysis`, `ruff-gate` complexity (excluding closed PRs #220–#224) |
| 2 | [2-refactor-launch.md](stages/2-refactor-launch.md) | Disjoint-file worktree authors + fresh verifiers (`mx-precise`, `mx-invariants`/`mx-adversary` on sensitive paths), TDD causal tests, `codebase-design`, `vercel-composition-patterns`, `property-based-testing`, 5 zero-ignore `.importlinter` invariant |
| 3 | [3-rebaseline-discover-perf.md](stages/3-rebaseline-discover-perf.md) | Re-baseline barrier on final refactored tree; coordinator-only Chrome DevTools MCP (`chrome-devtools`, `debug-optimize-lcp`, `memory-leak-debugging`) or Playwright CDP + `optimize`, `vercel-react-best-practices`, `cProfile`/`tracemalloc` |
| 4 | [4-optimize-launch.md](stages/4-optimize-launch.md) | Land candidates (`confidence >= 2`, `score >= 2.0`), isolated repeated before/after (`>= threshold` and `>= 2x IQR`), work-count guards |
| 5 | [5-premerge-sendoff.md](stages/5-premerge-sendoff.md) | `ponytail-review`, `confidence-review`, `rewrite-tournament`, final `measurements.md`, full gates + browser/`impeccable`, `gitnexus-pr-review`, `mx-architect`, `VERIFICATION.md`, unmerged PR(s) |

## Execution Modes & Tool Ownership

- **Primary portable runtime (Gemini/Antigravity, Claude, Codex):** Coordinator + `subagent-driven-development` + **isolated git worktrees** per parallel writer (never share one checkout across concurrent writers) + shared primary-checkout `.superpowers/dev.sqlite` via `tools/dev_ledger.py` (pilot 4-worker ceiling). Route models per `GEMINI.md`, `CLAUDE.md`, or `AGENTS.md`.
- **Optional Antigravity `/swarm` mode:** When the owner explicitly invokes `/swarm`, follow [SWARM-PROMPT.md](SWARM-PROMPT.md) (`workspace: "inherit"` for read-only roles, `workspace: "share"` for disjoint-file authors, `dev_ledger.py` still active).
- **Chrome DevTools MCP:** No `mx-*` subagent has MCP tools. The primary coordinator runs Chrome DevTools MCP (`--memoryDebugging --isolated --no-usage-statistics --no-performance-crux`) sequentially and saves summaries/heap diffs to gitignored `.superpowers/sdd/final-audit-sweep-<YYYY-MM-DD>/`. Clients without MCP use Playwright CDP scripts; lock **one** harness per dimension across matched pairs.

## Prior Art & Artifact Locations

- **Prior sweeps (do not redo blindly):** `docs/audit/2026-11-16-final/output/6-sweep/report.md`, `docs/sweeps/2026-11-13-optimisation-review/REPORT.md`, `docs/sweeps/2026-11-25-instruction-length/REPORT.md`.
- **GitHub prior-art searches (2026-11-29):** Checked `EricMG13/credit-os2` (`docs/audit/2026-11-16-final/` + `docs/sweeps/*`), `EricMG13/caos-databricks` (`docs/rebuild/{final-sweep,optimization-sweep}/{CONTRACT.md,goal.txt}`), and public GitHub (`gh search repos "refactoring sweep contract"`, `gh search code "CONTRACT.md" "refactoring sweep"` — 2 generic hits, nothing repo-specific).
- **Decision:** **Adapt** `credit-os2` ICM stages + `caos-databricks` contract/void/evidence-table pattern + `sweep` skill into this self-contained bundle.
- **Plan bundle:** [CONTRACT.md](CONTRACT.md), [goal.txt](goal.txt), [SWARM-PROMPT.md](SWARM-PROMPT.md), [FINDINGS-SCHEMA.md](FINDINGS-SCHEMA.md).
- **Run outputs (committed):** `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/{knowledge.md,progress.md,register.md,measurements.md,report.md}` (lean Markdown only; no raw tokens or hex digests).
- **Heavy scratch (gitignored):** `.superpowers/sdd/final-audit-sweep-<YYYY-MM-DD>/` (raw traces, `.heapsnapshot`, probe scripts, JSONL).
