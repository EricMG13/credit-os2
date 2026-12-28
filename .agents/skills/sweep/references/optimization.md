# Optimization sweep method

Use with [the entrypoint](../SKILL.md) and [shared contract/register fields](refactoring.md). Find measured costs, explain their causes, and retain only gains that pass comparable measurements and behavior checks.

## Measurement contract

Record the actual applicable dimensions: latency, throughput, memory, I/O, network round trips, bytes, external spend, rendering/build size, test/CI critical path, or project-specific costs. Set one primary metric per item and protect every other contract dimension. A local work-count gain does not establish live latency or spend savings.

For every dimension record:

- Exact tree/dirty input identity, harness version, dataset/seed/scale, configuration, runtime/tool versions, machine/resource state and external-service mode.
- Baseline and after samples, repetition count, warm-up, aggregation, units, direction of improvement, threshold and allowed regression criterion.
- A defined run-to-run noise statistic in the metric's units (for example repeated comparable-run spread), calculated by the same method for before and after. Define this before evaluating gains; do not select a favorable noise method afterward.
- Budget/permission for live profiling and external actions; local fixture/fake boundaries; unavailable dimensions recorded as **unmeasured**, never zero.

Use available project profilers and harnesses. Do not install dependencies or invoke paid/live services without authorization. Isolate datasets, databases, ports and resources; avoid misleading timing from concurrent suites or changed environments. Baseline/after must be repeatedly measured under comparable conditions. Retain raw sample identities, not merely an optimistic summary.

## Profile-driven discovery

1. At the final actual refactoring tree for `both`, build or select a harness in permitted scratch and measure each available dimension. Mark unavailable dimensions and the dependent decisions. Missing live permission does not block independent offline work.
2. Read profiles/traces first to identify hot paths, then inspect full code, callers and error paths to explain the cost. Code reading alone produces a hypothesis, not a proven gain. Record sibling paths and the invariants a proposed shortcut could break.
3. Reproduce the before metric. Where feasible and authorized, use an isolated owned trial patch to measure the candidate gain and run behavior checks. Respect discovery's scratch-only boundary; production landing belongs to launch.
4. Register each root cause, its measurements and evidence gaps. Classify threshold misses, unreproduced costs or forbidden behavior trades explicitly. An opportunity needing a decision remains dependent on that decision.

## Rank impact × confidence ÷ risk

The contract fixes metric-specific impact bands and a score floor before selection:

- **Impact 1–5:** measured cost removed, weighted by frequency/user path/critical path. Define numeric bands for this project's metric; do not imply a universal percentage threshold.
- **Confidence 1–3:** 1 code-reading hypothesis; 2 reproducible profile attributes the cost to work the change would remove; 3 comparable trial patch measured the gain and retained behavior.
- **Risk 1–5:** 1 isolated leaf; 2 well-pinned read path; 3 shared helper/query; 4 caching/schema/concurrency seam; 5 money/ordering/security or critical invariant. Include the actual affected invariant and checks, rather than relying on the number alone.

Score = impact × confidence / risk; ties favor lower risk. Only rows with confidence at least 2 and score at or above the contract floor are implementation candidates. This ranking is a prioritization tool; every landed item still needs measured acceptance. If bands/floor are missing, define them in prepare rather than fabricate a ranking.

## Launch and acceptance

Recheck baseline/harness/environment and permissions before each item; remeasure when upstream work or the tree changed. Implement one bounded cause at a time under live local worker policy. A confirmed correctness defect discovered along the way goes to the refactoring register or backlog; do not conceal it inside a claimed speed-up.

A retained change must satisfy all of these:

1. Repeated comparable before/after measurements show a primary gain that clears the contract threshold **and twice the defined run-to-run noise**. Report sample count, aggregation and noise values. Below-threshold gains are not accepted merely because the code looks simpler.
2. All other protected dimensions stay within their contract regression/noise criteria; any unmeasured required dimension prevents a full no-regression claim.
3. Behavior, outputs, refusal/error cases, precision, ordering, identity isolation and relevant safety/source invariants remain protected. A changed timing contract, retry count, schema, dependency, pin or behavior requires its actual authorization; do not relabel it an optimization.
4. Applicable functional and retained branch checks pass. Never raise budgets, alter goldens, suppress failures or weaken tests to accept a candidate.
5. Leave deterministic work-count regression guards where appropriate (calls, queries, rows, bytes, allocations or renders); wall-clock observations alone are fragile CI guards. Use a timing assertion only when timing is itself a project-specified observable contract and its harness is designed for it.

If acceptance fails, revert only the candidate's owned changes when safe, retain evidence and defer/escalate strictly within contract bounds. Stop at per-item retry or overall item/time cap. Consecutive failures to reproduce indicate a stale baseline: stop that lane and refresh profiling rather than continuing speculative edits.

After the final accepted tree, remeasure all contract dimensions whose evidence changed, compare protected behavior and run remaining retained gates. Reuse matching evidence only with explicit identities/rationale. Report actual gain per row, rejected/deferred candidates, score/risk, guard and check evidence. State local versus live/platform limits and end with `Not verified:`.
