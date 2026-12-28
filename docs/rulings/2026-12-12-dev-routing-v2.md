# Ruling: /dev routing v2

**Status:** approved by the owner 2026-12-12 with the "/dev routing v2" spec and plan. D636 and D637 are the owner's later answers to the coordinator's questions on that plan.
**Date:** 2026-12-12.
**By:** owner (D623–D629, D631–D637, D688); drafted in the S1 sub-session for the coordinator.
**Spec:** `docs/superpowers/specs/2026-11-27-dev-coordinator.md`, in particular [Model routes](../superpowers/specs/2026-11-27-dev-coordinator.md#model-routes).

Why: role-to-model routes were restated in several instruction files; this record puts one routing
table in the dev-coordinator spec, which the other files link to, removes xloop, gives every role a
fallback chain, and writes down the task-review pair, the PR review set, the fix rule and the
coordinator contract. The table is not restated here; the spec is its only copy.

This record changes no permission and no ceiling, authorises no paid run and no merge. Historical
records (rulings, plans, sweeps, work-PC packs, `VERIFICATION.md`) keep their xloop text and are
not edited. D630 was not issued to this plan and is not listed.

## Decisions

| ID | By | Decision |
|---|---|---|
| D623 | owner | Routing source: the routing table lives in the dev-coordinator spec ([Model routes](../superpowers/specs/2026-11-27-dev-coordinator.md#model-routes)); the instruction files and global rules point at it and restate no model for this repository. |
| D624 | owner | Launcher: xloop is deleted entirely (session question, skill, loop, config, runner, S8 per-role routing). Gemini becomes a third client of `tools/dev_dispatch.py` through `agy`. |
| D625 | owner | Task review: Sol xhigh ultrafast plus Neon xhigh in the `mx-precise` role; Opus high is the fallback only under the usage check (see [Usage check and switching](../superpowers/specs/2026-11-27-dev-coordinator.md#usage-check-and-switching)); any other Neon failure is a failed attempt, not a switch. `mx-invariants` moves to Neon high with Opus high as fallback. The Claude agent files stay as the Opus fallbacks. |
| D626 | owner | PR review: `/code-review` plus one combined code-and-security pass each from Astra high and Neon xhigh on every code PR; `/security-review` on sensitive PRs. See [Review fixes](../superpowers/specs/2026-11-27-dev-coordinator.md#review-fixes). |
| D627 | owner | Review fixes are applied without asking: every High and Medium, and Lows and nits inside the PR's own diff; older code goes to the end batch; the fix-round cap is unchanged. See [Review fixes](../superpowers/specs/2026-11-27-dev-coordinator.md#review-fixes). |
| D628 | owner | The PR manager cleans up after each merge, by exact path, archive first. |
| D629 | owner | Coordinator launch with `/goal`, and the coordinator contract (a)–(f). See [Coordinator launch and contract](../superpowers/specs/2026-11-27-dev-coordinator.md#coordinator-launch-and-contract). |
| D631 | owner | Cloud or local is asked once per plan, on the approval card. |
| D632 | owner | Usage check and switching: a switch happens only when remaining usage is under 10% of a window or on a recognised quota or capacity refusal (any other failure is a failed attempt); another account of the same model first. See [Usage check and switching](../superpowers/specs/2026-11-27-dev-coordinator.md#usage-check-and-switching). |
| D633 | owner | Every role has a fallback chain; a judging role never falls back to the writer's vendor. |
| D634 | owner | Writers never fall back to Astra or Fable. |
| D634/D635 | owner | Global settings symmetry: a script that only prints a diff; the stricter setting wins; agents never change a permission or hook setting. |
| D636 | owner (later answer) | The Astra-high and Neon-xhigh seats of the D539 pre-merge review are the same runs as combined passes 1 and 2. |
| D637 | owner (later answer) | Same-vendor fallback, in the owner's words: "if there is no usage from another provider. then same vendor is ok." |
| D688 | owner (later answer) | Combined pass 2 (the Neon seat of the D539 pre-merge review) has no Opus fallback: Neon xhigh, then Neon high, then none. When Neon high also fails, the seat has no route left and is a named gap in the PR body, per rule 6. |
