---
name: rewrite-tournament
description: Use when you have just written or modified a non-trivial function or module and it should be pressure-tested before declaring done or committing (no-argument post-edit mode), when the user asks for a rewrite tournament, best-of-N rewrite, adversarial rewrite, or "should this code be refactored or left alone?", or with explicit arguments `<path> [function-or-symbol]`. Not for trivial edits — renames, comments, docs, config, test-only tweaks, or generated files.
argument-hint: <path> [function-or-symbol]
---

# Adversarial Rewrite Tournament

## Overview

Best-of-N tournament for a single file/function: an Incumbent defends the
existing code, three Challengers rewrite it (speed, memory, readability), a
blind Arbiter runs the bracket, and **you — the Orchestrator — own
correctness**. Agents provide advocacy; only verified evidence (tests, callers,
invariants) decides. "Incumbent holds" is a fully legitimate outcome.

## When to Use / Skip

Use: non-trivial new or changed logic (branching, loops, parsing, math, money
paths), explicit user request, "is this over-complex?" judgment calls.

Skip (say so in one line): mechanical renames, comment/doc/config/test-only
changes, generated or vendored files, changes under ~15 lines with no new
branching.

## Target Resolution

- **Arguments given**: first token = file path (must resolve — if not, stop and
  ask). Remaining text scopes to a function/symbol/region.
- **No arguments (post-edit mode)**: `git diff HEAD --stat` on the working
  tree. Take functions you changed this session that pass the materiality bar
  above. Cap at the 2 most material symbols per pass; name any skipped ones.
  Never widen to the whole branch — that is rewrite-tournament-sweep's job.

## Ground Rules (before spawning anyone)

1. **Read the target with your own file tools.** Quote actual line ranges and
   paths — never abstractions.
2. **Detect the real test command** (package.json / Makefile / pyproject) and
   identify the focused subset covering the target.
3. **List the invariants the code must preserve**, from the project's
   CLAUDE.md/domain docs. Finance repos (e.g. CAOS): yield calcs, day-count
   conventions, covenant rules, cashflow waterfalls, NaN/±inf guards
   (`is_finite_number` before divide/multiply). Generic: rounding, timezone,
   ordering, idempotency, error contracts.

## Impact Set (hard constraint)

Build it before any rewrite:

- **GitNexus available** (`.gitnexus/` in repo or MCP tools): run
  `context({name: symbol})` to disambiguate shared names, then
  `impact({target: symbol, direction: "upstream"})`. Record the impact set
  explicitly — callers, interfaces, affected processes.
- **No GitNexus**: grep every reference (imports, call sites, re-exports)
  across the repo, and use the type-checker/compiler as the caller-contract
  oracle.

Any rewrite that changes a signature, return type, or side effect relied on by
anything in the set is **disqualified — no exceptions**. The graph may be stale
after mid-tournament edits: authoritative for *discovery*; the test suite is
authoritative for *correctness*.

## Rounds

Spawn each role as a distinct subagent with the actual code, the impact set,
and the invariant list pasted in. **Token discipline: at most 2–3 subagents
concurrently** (big fan-outs trip the session token cap); if context is tight,
run the roles inline sequentially instead. Keep snippets anonymous (A/B) when
they reach the Arbiter.

1. **Incumbent — Principal Systems Engineer.** Defend the existing code.
   Stability and predictability are paramount: why the current complexity may
   be load-bearing for edge cases (rounding, stub periods, PIK toggles, edge
   covenants), citing specific callers from the impact set that depend on
   current behavior. Why refactoring is risk. Writes NO new code.
2. **Challengers** (all three):
   - **2a Speed** — rewrite for minimum execution time.
   - **2b Memory** — rewrite for minimum allocation/space.
   - **2c Readability** — rewrite for fewest lines and maximum clarity.

   Each brutally critiques inefficiencies, anti-patterns, and cyclomatic
   complexity, then outputs a full refactored version in a fenced code block.
   Every rewrite must preserve exact semantics and honor the contract
   (signature, return type, side effects) for every caller in the impact set —
   no silent behavior changes.
3. **Arbiter — neutral Staff Engineer.** Judges only on (1) readability/
   conciseness, (2) time/space complexity, (3) maintainability. Ignores
   rhetoric that doesn't map to the actual code. Bracket: 2a vs 2b → winner vs
   2c → ultimate Challenger vs Incumbent. Each match: definitive winner
   (Snippet A or B) + 3-bullet justification.

## Orchestrator Verification (never delegated, never skipped)

You own correctness, not the agents. For the final winning candidate:

1. **Back up first**: copy the target file to the scratchpad (the working tree
   may hold parallel user WIP — never `git checkout`/stash to undo). Apply the
   candidate in-tree.
2. **Run the real focused tests**; report pass/fail with actual output. Never
   run two ecosystems' full suites concurrently (vitest + pytest overlap causes
   spurious flakes) — run the suite that covers the target.
3. **Spot-check one invariant** with a concrete case (one yield / day-count /
   waterfall calc, or the domain equivalent).
4. **Re-check every caller in the impact set** still compiles/type-checks and
   passes — this is where a "worse" rewrite gets caught.
5. **Re-run `git diff` yourself.** Subagent-reported diffs under-report real
   changes; trust the diff, not the prose.

Reject any winner that fails — even if the Arbiter favored it — restore the
backup, and fall back to the next bracket candidate (re-verify it). All
candidates fail → the Incumbent holds.

## Apply Policy

- **Post-edit mode**: apply the verified winner in place — it replaces your own
  just-written code and has already passed verification.
- **Explicit target / user-invoked**: present the winner; apply only if the
  user asked for the code to be changed (not just judged).

## Output

ALWAYS report exactly:

- **Winner**: Snippet A or B (or "Incumbent holds"), and the path/line range it
  replaces.
- **Justification**: 3 bullets.
- **Final code**: one fenced block.
- **Verification**: exact test command run + result; impact-set re-check
  result.
- If nothing beats the Incumbent on verified merits, say so and keep the
  original.

## Red Flags — stop and correct

- Accepting the Arbiter's winner without running tests ("it's clearly better")
- A challenger "cleaned up" a signature or dropped a side effect — disqualify
- Trusting a subagent's claimed diff instead of running `git diff`
- Tournamenting a trivial edit because the directive fired
- Spawning 4+ concurrent role agents in a long session
- Undoing a rejected candidate with `git checkout`/`git stash` (destroys
  parallel user WIP) instead of restoring your scratchpad backup
