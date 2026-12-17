# A module starts when its upstream is accepted

by: user
date: 2026-12-14

This is a decision record. It does not lift the paid-run pause and carries no `lifts:` or `configs:`
line; paid execution still needs its own explicit action. No run has been made with this change, and
the build made no provider call.

The owner asked for modules to run together by default (D1034): "run them in parallel by default to
save time". Asked what that meant, the owner said: "i just mean the run order, modules with the same
upstream running at the same time etc." and "if upstream handoff is ready and passes, the module
should not be waiting". The scope below is what the build gives those words (approved as D1046).

## Rules

- R1 A module starts when every module it reads from is accepted. Plan order decides among the
  modules that are ready. Amended 2026-12-15 (`REM-D4`, `D1046` hold): the default on `main` is
  `MODULE_WIDTH = 1` (one at a time) until a live paid Copilot trial completes;
  `--parallel-modules N` on the launcher, or `CREDIT_OS_PARALLEL_MODULES=N` in the launching
  environment, opts into concurrent execution (`N` is 1 to `MAX_MODULE_WIDTH`, 4).
  `MODULE_WIDTH` and `MAX_MODULE_WIDTH` in `src/deploy_workflow/owners/cpos.py`.
- R2 A module is accepted when its own checks pass, not in plan order.
- R3 Its check reads its upstream chain only, at every setting, so unrelated modules may state the
  same limitation. The reuse re-check follows the same rule.
- R4 The cost gate (the full cost bound checked before overlapping) is gone. Caps and holds are
  unchanged; a call that would pass the cap only because another call is open waits for it.
- R5 After a failure nothing new starts. Modules already running finish and are accepted.
- R6 An interrupt, an observer stop, a budget stop and a Signal authority revocation halt everything
  in flight at its next call. On revocation each module verifies its own admitted set before asking
  about the halt, the purge checks every started module, not only accepted ones, and nothing more is
  accepted. An observer stop is one flag for the whole launch (the launcher's `observer_stopped`):
  once it is set nothing more is announced, though finished modules are still accepted. After a
  revocation a module that finished cleanly keeps its answer on disk, retained by its own thread
  whatever `_land` does, so the relaunch reuses it without a call.
- R7 The reported failure, in order of precedence: a revocation, then the module whose call stopped
  the ledger, then the plain failure earliest in plan order.
- R8 Unchanged: CP-8 runs last and alone; retained plans and host mode run one at a time. Amended
  2026-12-16 (D1173, [`2026-12-16-host-mode-parallel.md`](2026-12-16-host-mode-parallel.md)), from
  the merge SHA of the single combined PR recorded there: CP-8 runs last and alone; retained
  plans run one at a time; host mode runs up to 2 at once by default (D1313, owner, 2026-12-17, from
  the same merge) and up to `MAX_MODULE_WIDTH` with `--parallel-modules N` or
  `CREDIT_OS_PARALLEL_MODULES`.
- R9 Resume reuses every accepted module of the stopped run whose own upstream is also reused, and
  runs the rest (D1085). With modules overlapping, accepted modules can come after the one that
  failed. A withdrawn Signal item in any reused answer still refuses the Resume.

## Supersedes

In `2026-11-18-parallel-modules.md` this replaces: the opt-in default; start and acceptance in plan
order; the acceptance check reading every earlier handoff; the cost bound before overlap; the halt
of later modules after a plain failure; "a cap stop therefore preserves the modules that a serial
run would accept"; and the listing of modules left stranded after a failure. It also replaces that
ruling's statement that an observer's stop lets one module in flight be accepted on the call it
already has out: with start-when-ready the stop is one launch-wide flag, every finished module is
still accepted but none is announced after it. Retained plans still resume one at a time (R8).

It also narrows prose check 7 of `2026-11-11-reader-and-issuer-report.md` to the module's upstream
chain.

Still holding from it: a plan with retained handoffs runs serially, and more than one module at a
time has not been confirmed live.

## Owner's choices (approved as D1046)

- The default-on change is held (not merged) until one paid trial run.
- Unrelated modules may repeat a limitation.
- A revocation halts every running module.
- A part-finished host-mode folder from before the change has two possible outcomes on relaunch:
  it is refused with `cpos_feedback_changed`, or an earlier answer that was sent back only for a
  repeated limitation (prose check 7) is accepted and the modules that had read the later answer
  are asked again, quietly (no refusal, no message) and at no cost. Remedy: finish such runs
  before the change, or use a new run folder.
- A cap that is too small can end with fewer modules accepted.

## The build's choice, accepted by the owner

Running modules spend to their end after a failure (R5).

## Amendment (2026-12-15 — REM-D4 / D1046 hold)

Under the `D1046` hold (`REM-D4`), the owner ruled to revert the default on `main` back to
`MODULE_WIDTH = 1` (one module at a time) until a live paid Copilot trial completes, while preserving
opt-in `--parallel-modules N` and `CREDIT_OS_PARALLEL_MODULES=N` for concurrent execution.

In a layer-hybrid plan, a layer-end handoff quality check is ready when its last producer is accepted.
It takes one slot under R1, and downstream analysts start as soon as their own producers
are accepted. CP-5 waits for all audits and their producers. Retained plans and legacy
per-module hybrid plans run at width one. For eligible host launches, the host-mode
amendment below governs width. The D1046 hold remains in effect.

## Amendment (2026-12-16, D1173: host mode width)

[`2026-12-16-host-mode-parallel.md`](2026-12-16-host-mode-parallel.md) amends R8 for host mode only,
from the merge SHA of the single combined PR recorded there: host mode stays one module at a time
by default and may keep up to `MAX_MODULE_WIDTH` requests waiting with `--parallel-modules N` or
`CREDIT_OS_PARALLEL_MODULES`. CP-8 and retained plans are as before, R1 to R7 and R9 are not
changed, and the D1046 hold and the paid-run pause stand.

Owner, 2026-12-17 (D1313, "apply width of 2", rule P6 of that ruling), from the merge SHA of the same combined PR:
host mode keeps 2 modules in flight when neither the flag nor the variable is given; either still
wins, 1 included. Every other mode keeps R1's default of `MODULE_WIDTH = 1` under the D1046 hold.
