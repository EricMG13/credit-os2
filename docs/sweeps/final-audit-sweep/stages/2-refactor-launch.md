# Stage 2: Launch Refactoring

## Inputs

| Layer | File | Section | Why |
|---|---|---|---|
| L0 | `AGENTS.md`, `GEMINI.md` / `CLAUDE.md` | Subagent rules | Fix-round cap (2 + 1), TDD for defects, no stubs |
| L2 | `docs/sweeps/final-audit-sweep/CONTRACT.md` | §2, §4, §6 | Protected behavior, isolated worktrees, `dev_ledger.py` |
| L4 | `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/register.md` | Open `REF-*` rows | Ranked refactoring/defect queue and `owned_paths` |

## Process

1. **Partition disjoint ownership:** Coordinator groups `open` `REF-*` rows into batches with strictly disjoint `owned_paths` (including caller edits). Reserve attempts in `tools/dev_ledger.py` (max 4 active workers).
2. **Isolated writer execution:** Dispatch `mx-scaffold` / `mx-feature` into **isolated git worktrees** (`workspace: "share"` under `/swarm`, or separate `git worktree` checkouts). Never share a checkout across concurrent writers.
   - **Defects:** Land causal failing test first (`test-driven-development`), then smallest shared-cause repair; examine siblings.
   - **Structural refactors:** Apply `codebase-design` / `vercel-composition-patterns`; add `hypothesis` / `fast-check` property tests where deterministic calculations change (`property-based-testing`); keep `AGENTS.md`/`CLAUDE.md`/`GEMINI.md` `<= 200` lines and the 5 zero-ignore `.importlinter` contracts (2 exhaustive layer, 3 forbidden) intact (no new `ignore_imports`).
   - **Display-affecting note:** Flag any batch touching `checks.yml` `connected` paths for mandatory Stage 5 browser + `impeccable` verification.
3. **Targeted checks & fresh review:** Each writer runs `tools/quality_gate.py --base origin/main` and affected tests (`<= 300s`). Fresh `mx-precise` verifies spec + code quality; sensitive code (money, concurrency, ledger, resume, auth, caps) requires `mx-invariants` / `mx-adversary`.
4. **Integrate sequentially:** Merge verified worktrees into the sweep integration branch, re-running `quality_gate.py` and affected tests after each merge. Update `register.md` (`fixed` / `deferred`) before crossing Stage 3.

## Outputs

- `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/register.md` (updated `REF-*` dispositions, commit SHAs, check exits)
- `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/progress.md` (Stage 2 complete; integration SHA sealed for Stage 3)
