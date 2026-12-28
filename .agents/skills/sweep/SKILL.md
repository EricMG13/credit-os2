---
name: sweep
description: Prepare, discover, execute or report bounded refactoring and optimization sweeps, with project-specific contracts, measured improvements and verifiable handoffs.
---

# Sweep

Close an update or phase through a bounded, evidence-driven pass. Repair confirmed defects, reduce measured structural debt, or prove performance improvements while preserving protected behavior. A sweep invocation authorizes only the requested step and existing scope; discovery of this skill alone does not authorize running a sweep.

Read [refactoring](references/refactoring.md) for contract, register and repair details; read [optimization](references/optimization.md) for profiling, scoring and acceptance. For `both`, read both.

## Invocation

Interpret arguments as intent, without requiring a parser:

- Kind: `refactoring` (default), `optimization`, `both`.
- Step: `prepare` (default), `discover`, `launch`, `status`.
- Scope: `changed-update` (default), `whole-repo`.

Examples: Claude `/sweep refactoring prepare`, `/sweep optimization discover whole-repo`; Codex `$sweep both launch changed-update` or “Use $sweep to report status.” Infer the project root, active work and branch from invocation context. If a changed-update comparison base is genuinely ambiguous, resolve that missing identity with the user; never silently substitute default-branch HEAD. A commit used as the starting tree and the comparison base are separate identities.

## Refresh before each step

Inspect applicable project/global rules and owner amendments, current work and dirty files, manifests/locks, actual CI commands and gate definitions, existing contracts, and decision/backlog/blocker files where present. Current project overrides take precedence over conflicting global conventions. Do not resurrect retired independent reviews or rewrite tournaments. Use the actual runtime's permitted roles/models; missing memory, agents, code graphs, GitHub CLI, documentation connectors or goal runners are not universal prerequisites. Trace callers and imports with available search when no graph exists.

Record local facts as local; remote state is unverified unless actually checked. No hidden fetch, automatic integration merge or network prerequisite. Consult external versioned documentation when a tool/API assumption requires it and access is authorized; missing access blocks only the dependent claim or work.

Compare the saved identities for base/range, tree and dirty inputs, rules, contract, datasets/harness and environment with current facts. Refresh only affected planning/evidence before mutation; for status, report drift without changing anything. Never treat evidence for a different tree as current.

## Steps

**Prepare:** Create or refresh a concrete contract and concise goal using the [shared contract fields](references/refactoring.md#contract). Prefer existing project paths; otherwise use `docs/sweeps/<kind>/CONTRACT.md` and `goal.txt`. Keep knowledge, progress, register, probes and raw evidence in the project's existing run area or ignored/external scratch, with their locations recorded. Do not modify ignore rules without scope to do so. Preparation requires no commit. Preserve prior authorization and proceed on authorized decisions; only genuinely missing decisions block their dependent actions. A blank default never grants new spend, external actions or changes to behavior, dependencies or pins.

**Discover:** Use the chosen reference to reproduce suspected defects, measure structural debt or profile costs, explain causes and sibling paths, and register evidence gaps. Classify only what the evidence supports. Discovery may use scoped scratch probes; it does not authorize production repairs. Separate independent review stages apply only when live project rules require them.

**Launch:** Recheck freshness, permissions, file ownership, contract caps and available worker roles, then execute the authorized bounded work in the current runtime. A goal/session runner is optional: report an unsupported runner truthfully and work inline when permitted. If local rules require delegation and no compliant worker exists, record that specific blocker; do not silently implement against policy. Do not merely hand back launch commands when execution is available and authorized.

For `both`, finish refactoring first. Refresh optimization planning and take a new baseline on its actual final tree, including any owned dirty patch identity; prior optimization measurements are invalidated by refactoring. Proceed with optimization only after that refresh.

**Status:** Read only: inspect saved state and current identities, exact base versus HEAD (or snapshot), comparison range, checks, measurements, unresolved rows, blockers and evidence identities. Do not launch, fetch, re-index, refresh files or execute gates from a status request.

## Execution boundaries

- Respect user dirty changes and concurrent writers. Record owned files and initial dirty identities. Use a dedicated branch/worktree where local rules and tools permit; a worktree does not include dirty input automatically. Do not switch/reset/revert over others' work or merge integrations to assemble a base. If isolation cannot preserve required inputs, pause only the conflicting work.
- No `git add -A`. Commit only when authorized, staging explicit owned paths after a foreign-change check. No automatic push, merge or publication. Revert only owned patches; preserve pre-existing bytes. Do not assume a main branch exists.
- For non-Git projects, record a reproducible content snapshot/manifest and explicit local scope; branch, range and commit operations are inapplicable. Keep owned outputs distinct from snapshot inputs.
- Confirmed code defects require a causal test that fails before the fix. Preserve tests, goldens, pinned bytes, source integrity and explicit error/limitation behavior; no lowered gates, new suppressions or weakened tests to pass.
- Always run confidence review on modifications: rank doubts, inspect callers/error paths, try to refute suspected failures, patch confirmed causes and record remaining unknowns. Use the available skill or perform that method directly if it is unavailable.
- Run affected checks and all retained final branch/corpus gates exactly as applicable. Missing or failed gates remain explicit. Reuse evidence only with matching input/tree/environment identity and rationale; rerun evidence invalidated by subsequent changes. Record real commands, exits and output locations, separate from proposed checks.
- Use contract/project per-item retry and overall item/time caps. Set finite bounds in prepare if absent; limits do not grant new execution/spend permission. On exhaustion, record disposition and stop the affected work. No endless retry or arbitrary expensive-model escalation.

## Handoff

Provide a concise standalone report: changes and exact base/final identities, actual checks and measurements, register counts/open rows, decisions/blockers and evidence paths. Distinguish fixtures and local mocks from live/platform evidence. State completion only against the contract's retained gates and scope. End with `Not verified:` and the specific untested claims.
