# Refactoring and shared sweep method

Use with [the entrypoint](../SKILL.md). A refactoring sweep reconciles known findings, repairs reproducible defects and reduces measured structural costs. It has an end point fixed by scope, targets and caps, not architectural satisfaction.

## Contract

Keep the contract proportionate to the project. Record these concrete fields, preserving live project requirements rather than importing another project's thresholds:

| Field | Required content |
|---|---|
| Authority | Applicable rules/amendments and source identities; retained gates; retired requirements excluded. |
| Base and comparison | Exact starting commit/tree, comparison base/range and why selected; staged/unstaged diffs and relevant untracked content identities; snapshot manifest for non-Git. |
| Scope and ownership | Changed-update files plus actual caller/import impact, or explicit whole-repo scope/exclusions; protected user work, other writers and resources. |
| Decisions and permissions | Existing owner decisions; behavior, dependency, pin and external-action permissions; real budget or “not authorized”; unanswered dependencies. |
| Protected behavior | Invariants, source/provenance safeguards, pinned assets and observable outputs/errors; checks that establish each. |
| Gates and baseline | Exact applicable commands, working directories, environment and acceptance criteria from declared project/CI rules; baseline failures registered. No invented stack defaults. |
| Targets | Measured structural costs and bounded targets; for performance, dimensions, harness/data, thresholds, noise definition and ranking bands/floor. |
| Runtime | Available worker roles under local policy, delegation constraints, tools and missing capabilities; no assumed model/session runner. |
| Stop conditions | Finite per-item attempts and total item/time cap; escalation allowed by policy and only on concrete failure; criteria for deferral or decision. |
| State and evidence | Paths for `knowledge.md`, `progress.md`, `register.md`, raw logs/probes, contract and `goal.txt`; input identities and freshness rules. |
| Completion | Required final checks, register disposition, protected-asset comparison and readiness criteria; explicit unresolved/platform limitations. |

If existing rules leave numeric caps open, propose proportionate finite caps in the contract and execute only within already authorized effort/resources. Do not turn missing external permission into a zero measurement. Keep `goal.txt` a concise pointer to the contract, identities, bounds, completion evidence and resume paths; it is usable as ordinary text without a special runner.

Git identity includes both the starting HEAD/tree and relevant local differences, with file ownership. Preserve patch bytes/content hashes in protected scratch where needed, without exposing secrets. A commit hash alone does not identify a dirty tree. Recheck scope/rules/input identities at step boundaries and before writing or committing. A new writer's changes invalidate overlapping work; do not incorporate them silently.

## Discover

1. Reconcile existing decisions, findings, backlog and blockers against the actual selected tree. Follow caller/import boundaries and error paths; use a fresh graph only if available. Absence of a ledger does not require inventing ledger IDs.
2. For each suspected defect, construct the causal input/state and run a scoped reproducer. Explain expected versus observed behavior, shared root cause and sibling paths. An unreproduced suspicion remains an evidence gap, never a confirmed defect. Previously fixed rows need actual fix/test evidence at base.
3. For structural debt, measure the cost with available project tools: duplicated sources of truth, unused reachable code, complexity at named functions, dependency cycles or another contract metric. Read all callers before deletion or interface change. Record before value, target, behavior protection and estimated risk. Code-reading preference alone does not qualify.
4. Consolidate by root cause and rank using the project's severity/group order. Keep out-of-scope findings as explicit backlog/deferred rows. A missing decision or external resource blocks only its dependent rows.

## Register

One row per root cause, mapping every relevant existing ledger ID to it. Without ledgers, use local row identifiers. Include severity, source/file, reproducer and actual output identity, base identity, disposition, owned paths, dependency/decision, fix commit or patch identity, and check evidence.

Use these statuses consistently:

| Status | Meaning |
|---|---|
| fixed-at-base | Already repaired on the selected tree, with fix and verifying evidence. |
| open | Confirmed, actionable and unresolved within scope. |
| fixed | This run repaired it and recorded the verifying checks. |
| duplicate | Maps to the root-cause row that owns its disposition. |
| deferred | Names backlog destination/reason and any missing evidence. |
| decision | Names the specific owner choice required and dependent work. |
| not-a-defect | Expected/decided behavior, with authoritative rationale. |
| platform-only | Requires a named live/platform check; local evidence cannot settle it. |

Performance rows additionally carry dimension, baseline/after metrics, repetition/noise data, gain, impact/confidence/risk/score, acceptance verdict and guard. Below-threshold or unreproduced opportunities are deferred with that reason, never reported fixed.

## Launch loop

1. Freeze and verify the start identities. Run missing applicable baseline gates; record red baselines as rows. A pre-existing failure is not permission to weaken a check or claim final success.
2. Work confirmed defects in risk order. For code defects, first obtain a causal failing test at the selected base; apply the smallest shared-cause repair and examine siblings. Run affected checks including sensitive-path mutations and deterministic properties where the project's retained rules require them.
3. Refactor only contract-listed measured costs. Compare before/after using the same metric; protect observable behavior and other invariants. Do not add features or redesign by taste. Targets that cannot be met within bounds become deferred rows.
4. Run confidence review on modifications as specified by the entrypoint. Apply any independent review only if current project policy requires it; retired review/tournament stages are not gates.
5. Keep progress/register/evidence current after each bounded unit. Commits are optional unless authorized and required by the contract; record exact patch/tree identities when uncommitted. If a unit fails its gates, use only allowed retries, revert its owned patch when safe, and retain cause/evidence/disposition.
6. Check readiness using the project's shipped artifact and real relevant journeys where available and authorized. Name stand-ins and their validation gaps. Run all retained final checks on the actual final inputs, reusing only evidence whose identities still match.

## Completion and resume

Resume from progress, register and actual tree/snapshot, never from an assumed clean branch. Reconcile drift before mutation. Report target metrics before/after, checks with commands/exits, protected bytes, register disposition, decisions and blockers. Baseline red checks, unavailable resources or exhausted caps remain visible; completion cannot be manufactured by reclassifying an unresolved acceptance condition.

End the standalone handoff with `Not verified:`; proposed commands are not evidence that they ran.
