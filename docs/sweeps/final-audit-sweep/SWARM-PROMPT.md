# Final Audit Sweep Launch Prompt

## Mode A: Antigravity `/swarm` Kickoff (Owner Explicitly Invokes `/swarm`)

Paste below the line after refreshing `origin/main`:

---

Run the `"final audit sweep"` on `EricMG13/credit-os2` following `AGENTS.md`, `GEMINI.md`, `docs/sweeps/final-audit-sweep/README.md`, `docs/sweeps/final-audit-sweep/CONTRACT.md`, and `docs/sweeps/final-audit-sweep/goal.txt`.

Execution rules for this swarm:
1. Run Stages `0-baseline` -> `1-discover-refactor` -> `2-refactor-launch` -> `3-rebaseline-discover-perf` -> `4-optimize-launch` -> `5-premerge-sendoff` in strict order; never skip the Stage 3 re-baseline barrier.
2. **Workspaces:** Read-only investigators, skeptics, and reviewers use `workspace: "inherit"`. Parallel authors in Stages 2 and 4 MUST use `workspace: "share"` with strictly disjoint file ownership and `tools/dev_ledger.py` reservations (pilot 4-worker ceiling). Never run concurrent writers in one checkout.
3. **Model routing (`GEMINI.md`):** `mx-scaffold` / `mx-feature` (`flash`), `mx-precise` / `mx-invariants` / `mx-autonomous` / `mx-architect` / `mx-advisor` (`pro`), `mx-adversary` (`pro`/`inherit`), `browser` (`flash`). Every subagent brief enforces: no stubs, no silent catch-alls, immutable answer key, closing `Not verified:`.
4. **Chrome DevTools MCP:** Only the primary coordinator runs Chrome DevTools MCP (`--memoryDebugging --isolated --no-usage-statistics --no-performance-crux`) sequentially, saving trace summaries and heap diffs to `.superpowers/sdd/final-audit-sweep-<YYYY-MM-DD>/` for `mx-*` agents to read. Lock one harness per dimension across matched pairs.
5. **Scope & gates:** Honor `OD-1..OD-6` (exclude Signal news edits; include `web/src/pages/connected/signal.ts`; exclude proactive UI design discovery and work-PC ZIP rehearsal; enforce Stage 5 real-browser + `impeccable` gate whenever display-affecting paths change). Keep PRs `<= 800` changed lines, unmerged into `main`.

## Mode B: Portable Non-`/swarm` Coordinator Kickoff (Gemini, Claude, or Codex)

Run `"final audit sweep"` per `docs/sweeps/final-audit-sweep/README.md` and `CONTRACT.md` using `subagent-driven-development`:
- **Gemini:** follow `GEMINI.md` + `tools/dev_ledger.py` (`client: "gemini"`, `unmetered: true`) across isolated git worktrees.
- **Claude:** follow `CLAUDE.md` (`mx-scaffold` Sonnet low, `mx-feature` Sonnet medium, `mx-precise` Opus medium, `mx-invariants` Opus high, `mx-adversary` Opus xhigh, `mx-architect` Fable high, `mx-advisor` Opus 5.5 high (owner, 2026-12-01)) + `tools/dev_claude_activity.py bind` + `/ship` `/code-review`; use Playwright CDP scripts where MCP is unavailable.
- **Codex:** follow `AGENTS.md` §"Credit OS2 development coordinator" (Astra medium native subagents + `tools/dev_ledger.py`); use Playwright CDP scripts where MCP is unavailable.

Return the verbatim Final Evidence Table from `goal.txt` plus `Not verified:`.
