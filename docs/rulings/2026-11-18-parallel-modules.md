# Independent modules may run in parallel

by: user
date: 2026-11-18
amended: 2026-12-14 (D1046): a module's check reads its upstream chain only, no longer every earlier handoff, so the write_handoff result no longer waits for earlier modules; the cost bound before overlapping is removed, and with it the serial Copilot Opus and Copilot Sol routes it caused and the promise that a cap stop keeps the modules a serial run would accept.

Superseded in part by `2026-12-14-start-when-ready.md` (start when ready, no limit by default).

This is a decision record. It does not lift the paid-run pause and carries no `lifts:` or `configs:`
line; paid execution still needs its own explicit action. No run has been made with this change, and
the build made no provider call.

Independent analytical modules of one run may be in flight at the same time (owner, 2026-11-18:
"Parallel modules permitted."). That sentence is the whole of the owner's ruling as this build
received it, relayed by the session coordinating the build. The scope below is what this build
gives the permission; each point is the build's choice, not the owner's.

## Scope this build gives it

- Opt-in. A run keeps one module at a time unless it is asked otherwise: `--parallel-modules N` on
  the launcher, or `CREDIT_OS_PARALLEL_MODULES=N` in the launching environment (the run start
  service passes no flag). `N` is 1 to 4; unset, it is 1, and a run behaves as it did before this
  change. `MODULE_WIDTH` and `MAX_MODULE_WIDTH` in `src/deploy_workflow/owners/cpos.py`.
- CP-OS stays the only orchestrator. A module starts once every producer it is sent is accepted
  and a slot is free, plan order deciding among the ready ones, and is accepted the moment its own
  checks pass, whatever else is running, so the order of starts and acceptances is not the plan's.
  A module's acceptance check reads the handoffs of its upstream chain only, so which handoffs are
  accepted and their bytes do not depend on which module finishes first. CP-8 still runs last.
- The requested width bounds active module exchanges. A completed Copilot module's session
  can remain open while its context is being compacted or its runtime is shutting down in the
  background. Before overlapping modules, CP-OS checks the locked
  ledger's settled spend plus the full cost bound for all unfinished modules and the proposed
  start against the pathway cap (`2026-11-15-pathway-tiers-and-caps.md`). It prices each module's
  configured turns and attempts at the full-context hold and adds its maximum hosted search fees
  where applicable. If the cap cannot cover them together, the next start waits. Routes without
  a flat context-priced ceiling, including Copilot Opus, run one module at a time. Copilot Sol's
  32-turn launcher default also makes overlap exceed the pathway caps.
- A module running alone keeps the usual per-call holds. For the same successful bounded replies,
  a cap stop therefore preserves the modules that a serial run would accept. Unknown charges and
  reservation overruns still stop the shared ledger.
- A plan with retained handoffs runs one at a time whatever is asked.

## Not yet run live

A width above 1 has not been run against a live provider. Not checked: two Copilot sessions of one
run on one seat and the seat's rate limits; a module's `write_handoff` result that waits, possibly
for minutes, until the modules before it are accepted (a handler the runtime drops ends as an
unknown charge, which stops the run); and the Windows runtime. The first live run at a width above
1 is a separately authorized paid run.

## Known differences from one at a time, at a width above 1

- A failure stops new starts at once: the failing module's thread reports it as soon as the
  reply is known bad, before it settles, logs or cleans up, and from that report nothing starts.
  A module started before the report was already running and may be charged for the calls it
  goes on to make; one at a time it would not have started.
- A plain failure halts no module in flight: each finishes and is accepted, so repairing the failed
  module alone is enough and the relaunch reuses their answers. A module halted by one of the stops
  below is left stranded: it keeps its request and no answer, so after the repair the relaunch stops
  at it with `cpos_interrupted: response not retained for <module>`, where a one-at-a-time folder,
  in which it never started, goes on. Nothing is sent for it again and nothing is charged twice.
  Remedy: repair each module the launch names in turn exactly as the failed one is repaired (a
  changed instruction gives it a new request), or start a new run folder. It is not resumed
  automatically: the executor never sends again an exchange whose folder already exists, and that
  rule was left as it is.
- When a Signal authority revocation is reported, every module in flight is refused its next call
  and nothing more is accepted or announced, a module that finishes afterwards and an earlier
  module included (`_Board.report` and `_land` in `src/deploy_workflow/owners/cpos.py`); one at a
  time an earlier one would have finished first. When any module's call stops the run (an unknown
  charge or an overrun), every module in flight is likewise refused its next call
  (`_Board.report`, `_Board.proceed`), but a module whose last call was
  already out settles, and `_land` accepts it in this launch if its answer is complete, since
  only a revocation blocks acceptance. The module whose own call stopped
  the ledger ends with that failure and keeps no answer. The run's recorded reason is the stop
  itself. On a relaunch a module so refused is stranded as above.
- When an observer stops the run for review, a module in flight may be accepted on the call it
  already has out and sends no other. If that call brought an accepted handoff the run resumes as
  one at a time; if the module needed another call it is stranded as above.
- Ctrl-C stops new work and waits for the active module workers to finish. A second Ctrl-C
  ends the scheduler's wait for those workers. A paid Copilot launch still drains pending
  compaction records and runs its bounded adapter shutdown. An outstanding call can settle
  during shutdown or leave an open hold. A relaunch reads the durable reservation and settlement
  records and stops on an open hold or unanswered request. A serial Copilot launch runs the same
  adapter shutdown on the calling thread. A terminated or killed process ends at once at any width.
- The event log, the call log and the library's copy of the call log are in the order things
  happened, so their line order differs between widths. The call log's contents are the same. The
  event log's are the same except two fields: each launch's `launch_started` states the width, and
  each `turn` event's `spent_usd` is the settled spend at that moment, which depends on which other
  module's call had settled by then.
