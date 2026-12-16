# Host mode may keep more than one module request waiting

by: user
date: 2026-12-16

This is a decision record. It lifts no pause: the paid-run pause stands, it carries no `lifts:` or
`configs:` line, and it does not satisfy the D1046 hold, which needs a paid Copilot trial. The
engine calls no provider in any part of this work, and `MODULE_WIDTH` stays 1.

**Takes effect at:** the merge SHA of the host launcher change (plan slice S3). S3 is not merged
yet; the coordinator records the SHA on this line when it merges, and this record is not merged
before then. Until that SHA host mode on `main` is one module at a time.

Spec: [`docs/superpowers/specs/2026-12-16-parallel-host-driver.md`](../superpowers/specs/2026-12-16-parallel-host-driver.md).
Plan: [`docs/superpowers/plans/2026-12-16-parallel-host-driver.md`](../superpowers/plans/2026-12-16-parallel-host-driver.md).

## The owner's choice (D1173)

The owner chose: "Plan a parallel host driver: let host mode emit several request blocks at once
and the Codex driver answer them concurrently (new feature, coordinator plan first)".

As the spec scopes it: CP-OS's start-when-ready scheduler
([`2026-12-14-start-when-ready.md`](2026-12-14-start-when-ready.md)) is tested with subscription
Codex CLI and no paid provider. Host mode may keep more than one module request waiting at once,
`tools/host_codex_driver.py` answers the waiting requests concurrently, and Codex CLI pathway
runs are made at width 1 and at width 2 or more and compared.

## Rules

- P1 R8 of `2026-12-14-start-when-ready.md` now reads: CP-8 runs last and alone; retained plans
  run one at a time; host mode runs one at a time by default and up to `MAX_MODULE_WIDTH` (4)
  with `--parallel-modules N` or `CREDIT_OS_PARALLEL_MODULES`.
- P2 Rule 6 of `docs/superpowers/specs/2026-12-03-host-mode-port.md` ("One module at a time.
  `CREDIT_OS_PARALLEL_MODULES` is not read.") is amended to P1, and `--parallel-modules` leaves
  that spec's list of refused options (its rule 4). Every other refusal there stands, as do three
  attempts, the unchanged checker, exit 3 with a request block and no provider call.
- P3 Behaviour change. A shell that already exports `CREDIT_OS_PARALLEL_MODULES` now affects host
  mode, and an invalid value (anything outside 1 to `MAX_MODULE_WIDTH`) is refused with exit 2
  before anything is written, where it was ignored before.
- P4 At width 1, and for a plan with retained handoffs or CP-5 hybrid audits, host mode's output,
  exit codes and files are unchanged. Every non-host execution (paid, replay, synthetic) is
  unchanged.
- P5 R1 to R7 and R9 of `2026-12-14-start-when-ready.md` are not changed. A module waiting for a
  host answer is neither a failure nor accepted: it keeps its slot and blocks only the modules
  that read from it.

## What a host run at width above 1 does not prove

R4 (cap and holds); R6 (interrupt, observer stop, budget stop, revocation); R7's ledger
precedence; R9 Resume (a host relaunch rechecks every answer; it is not the live Resume); and
`HandoffExecutor`'s concurrent provider sessions and shared budget. "More than one module at a
time has not been confirmed live" in `2026-12-14-start-when-ready.md` still holds for provider
runs.

## Decisions

The owner answered D1173, D1177, D1178, D1180 and D1182 by choosing the recommended option; the
quoted text is the option accepted, as the coordinator relayed it. D1184's quote is the owner's
own words. D1181 is a coordinator ruling.

| ID | By | Decision |
| :--- | :--- | :--- |
| D1173 | owner | Direction, quoted above. |
| D1182 | owner | "Approve and dispatch S1 and S2 now". The spec and plan (Rev 3) are approved. |
| D1181 | coordinator | The plan's recommended answers to Q3, Q4 and Q5 are taken. Q3: host mode reads `CREDIT_OS_PARALLEL_MODULES` (P3). Q4: the live set is Caesars `earnings_update` at widths 1, 2 and 4. Q5: the mutation-testing gap on `cpos.py` is accepted while Codespaces are blocked, named in the PR body, and run when a Codespace starts. |
| D1177 | owner | "Scoped exception: allow these three host runs on the Mac (one launcher process, at most 4 codex exec clients), recorded in the S1 ruling". This is an exception to [`2026-12-15-nothing-heavy-runs-locally.md`](2026-12-15-nothing-heavy-runs-locally.md) for the three live host runs of the plan's slice S5 only. Nothing else in that ruling changes: tests, gates, builds and every other heavy process still never run on the Mac. |
| D1178 | owner | "Main account from 2026-12-19, driver default gpt-6.2-sol medium ultrafast; ceiling 3 runs plus 1 spare, at most 108 Codex calls". Coordinator ruling: the two calls of the plan's two-process smoke test count inside the 108. |
| D1180 | owner | "Fix in S4b: add the driver's log folder as a deny entry in Codex's permission map (each call's own bundle stays readable)" (spec D-2b). |
| D1184 | owner, route by coordinator | "use gpt implementers". The coordinator's route for this plan's writers is Codex `gpt-6.2-sol`, high. |

Not verified: no test, gate or build was run for this record, and no run has been made with the
change. Whether one subscription allows four concurrent `codex exec` sessions is not known; the
plan's two-process smoke test answers it for two. How Codex on Linux resolves a nested `deny`
under a readable root was not checked.
