# Host mode may keep more than one module request waiting

by: user
date: 2026-12-16
amended: 2026-12-17 (D1313, owner, "apply width of 2"): host mode's default width is 2 (P6).

This is a decision record. It lifts no pause: the paid-run pause stands, it carries no `lifts:` or
`configs:` line, and it does not satisfy the D1046 hold, which needs a paid Copilot trial. The
engine calls no provider in any part of this work, and `MODULE_WIDTH` stays 1.

**Takes effect at** merge commit `ed6884481684c5ffa8a51083aeeb73a97bab3a5b` in
[#937](https://github.com/EricMG13/credit-os2/pull/937). It lands S2, S3, S4a, S4b, the width-2
default and this record from `claude/parallel-host-width2`. Before that commit, host mode on
`main` runs one module at a time.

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
  run one at a time; host mode runs up to 2 at once by default and up to `MAX_MODULE_WIDTH` (4)
  with `--parallel-modules N` or `CREDIT_OS_PARALLEL_MODULES`. (As first written on 2026-12-16
  the host default was one at a time; P6 changed it on 2026-12-17.)
- P2 Rule 6 of `docs/superpowers/specs/2026-12-03-host-mode-port.md` ("One module at a time.
  `CREDIT_OS_PARALLEL_MODULES` is not read.") is amended to P1, and `--parallel-modules` leaves
  that spec's list of refused options (its rule 4). Every other refusal there stands, as do three
  attempts, the unchanged checker, exit 3 with a request block and no provider call.
- P3 Behaviour change. A shell that already exports `CREDIT_OS_PARALLEL_MODULES` now affects host
  mode when no `--parallel-modules` flag is given: the flag is read first and, when given, the
  variable is not read at all. With no flag, an invalid exported value (anything outside 1 to
  `MAX_MODULE_WIDTH`) is refused with exit 2 before anything is written, where it was ignored
  before.
- P4 At width 1 host mode's output, exit codes and files are unchanged, and no `Parallel:` line
  is printed. Every non-host execution (paid, replay, synthetic) is unchanged.
- P4a A plan with retained handoffs, or with CP-5 hybrid audits, still runs one module at a time
  at every width. Asked for a width above 1 it prints the `Parallel:` line of the existing
  `parallel_line` like any other host launch, so its readiness output is not byte-identical to
  width 1; its requests, their order and its exit codes are the serial ones.
- P5 R1 to R7 and R9 of `2026-12-14-start-when-ready.md` are not changed. A module waiting for a
  host answer is neither a failure nor accepted: it keeps its slot and blocks only the modules
  that read from it.
- P6 Host mode's default width (D1313, owner, 2026-12-17: "apply width of 2"). Host mode
  (`--config host`) keeps 2 modules in flight when neither `--parallel-modules` nor
  `CREDIT_OS_PARALLEL_MODULES` is given. An explicit flag or the variable still wins, 1 included.
  Every other mode keeps the default of 1: `MODULE_WIDTH` stays 1 and the D1046 hold on non-host
  runs is unchanged. P4 and P4a hold as written for the width a launch actually uses, so a host
  launch with no flag and no variable now behaves as width 2 (several request blocks, the
  `Parallel:` line), where before P6 it behaved as width 1. P6 takes effect at the merge SHA of
  the single combined PR (its number is filled in at merge), not before; the coordinator records
  that SHA here when it merges.

  The owner's words came after the live Caesars `earnings_update` host runs, as the coordinator
  relayed them: width 1 took about 36 minutes, width 2 about 19 and width 4 about 16, and all
  three accepted 9 of 9 modules. The timings are recorded in
  [PR #937](https://github.com/EricMG13/credit-os2/pull/937). The summary in `VERIFICATION.md`
  lists live execution on the integrated head as not verified.

## What a host run at width above 1 does not prove

R4 (cap and holds); R6 (interrupt, observer stop, budget stop, revocation); R7's ledger
precedence; R9 Resume (a host relaunch rechecks every answer; it is not the live Resume); and
`HandoffExecutor`'s concurrent provider sessions and shared budget. "More than one module at a
time has not been confirmed live" in `2026-12-14-start-when-ready.md` still holds for provider
runs.

## Clarifications of the spec

The spec's text is approved as written and is not edited; where it and this section differ, this
section holds.

- C1 (S-2 and I-1) A waiting module is recognised only when the plan's `execution` is
  `"host-session"` and the exception is an `AnswerPending` or a `ValueError` whose text starts
  with `cpos_interrupted:`. Outside host mode an `AnswerPending` is an ordinary failure at every
  width (`_answer_pending` in `cpos.py`, pinned by
  `test_i1_non_host_answer_pending_is_raised_as_a_failure`, PR #862). I-1's condition "an
  `execute` that never raises `AnswerPending`" is superseded: I-1 holds for every non-host
  `execution` whatever `execute` raises.
- C2 The spec's header "Status: draft, awaiting the plan review and owner approval with the plan"
  is superseded: the plan review approved Rev 3 and the owner approved the plan (D1182).
- C3 (S-3's last bullet and H-5) On a host relaunch at width above 1, every module with an answer
  on disk starts before any module without one, and a module with no request on disk starts only
  if it leaves one slot free for each request that was unanswered at launch and has not yet
  started. This narrows "ready modules keep starting, in plan order, while a slot is free" and
  H-5's "freed slots start ready modules". I-3 is unchanged. Reason: otherwise a waiting module
  could take a slot ahead of a recheck, and an earlier answer would go unchecked on that launch,
  which spec 7.1 forbids (every launch rechecks every earlier answer). Source: the root-cause
  plan of PR #866's root-cause round (`mx-autonomous`), written after the Codex Astra review and
  `mx-invariants` both found that fix round 1 left a recheck unadmitted.
- C4 (D-6 and Section 8's scoring) The per-launch record (`kind: "launch"`, `batch`, `exit`,
  `blocks`, `accepted`, `at_seconds`) is written to its own file, `driver-launches.jsonl`, in the
  same log folder, and never to `driver-log.jsonl`. `driver-log.jsonl` keeps exactly one row per
  Codex call, which gains `batch`, `started_at_seconds` and `ended_at_seconds`. Reason: the
  existing driver tests, which the plan keeps unedited, read every row of `driver-log.jsonl` as a
  Codex call. The live-run scoring reads `blocks` and `accepted` from `driver-launches.jsonl` and
  the call intervals from `driver-log.jsonl`. Ruled by the coordinator during S4a-T0.
- C5 (D-2b and Section 8's "the unedited `tests/test_qa_host_codex_driver.py` passes") D-2b's
  resolved `--log-dir` `deny` entry supersedes the exact permission map expected by
  `tests/test_qa_host_codex_driver.py::test_d680_codex_argv_environment_and_bundle_cleanup`.
  S4b-T0 updates that one expected dictionary in place, adding the entry and keeping every other
  entry. This is the only edit S4b makes to that file; it narrows the spec's and the plan's
  statement that the file stays unedited. Ruled by the coordinator during S4b-T0.
- C6 (D-4b and Section 8's simulated interrupt) The driver waits for a launch's calls through one
  named module function, `_wait_batch`, in `tools/host_codex_driver.py`. It returns when every
  call of the batch has ended. The S4b answer key interrupts the driver by patching that function
  to raise `KeyboardInterrupt` once. Reason: D-4b does not fix how the driver waits, so a test
  that hooks library internals could fail on a correct driver. Ruled by the coordinator during
  S4b-T0.
  Extended (same ruling, D-3 and D-4): `_wait_batch` only waits and places no answer. Each call's
  own worker places that block's answer (D-3) as soon as its call succeeds, so a sibling's answer
  can be in place while other calls of the batch still run. D-4's "waits for every call of the
  launch to end. Successful answers are written" is read as: the driver does not relaunch, or
  report the batch, until every call has ended. Reason: the S4b interrupt case with an
  already-placed sibling answer, raised by the slot A re-review, needs placement outside the wait
  seam. D-4b's "writes no answer from a call that had not finished" and "Answers already placed
  stay" are unchanged.
- C7 (D1317 and D1318; P6 and the host answer keys) D1313 changes the host default width to 2.
  The S3 answer-key tests in `tests/test_cpos_launch_host.py`, and five older host answer-key
  tests (AK04, AK12, AK13, AK14, AK15), assumed the old host default of one request per launch.
  The owner chose (D1318, as the coordinator relayed it) that the two shared host test fixtures,
  `offline` in `tests/test_cpos_launch_host.py` and `case` in
  `tests/test_qa_host_codex_driver.py`, set `CREDIT_OS_PARALLEL_MODULES=1`, so every existing
  serial answer-key test keeps its assertions. For the three S3 tests first named under D1317:
  1. `test_s3_width_two_by_flag_matches_the_serial_fingerprints_and_answers`: its serial
     reference launch is covered by the fixture pin, with no edit of its own.
  2. `test_s3_serial_relaunch_refuses_two_waiting_requests`: sets `CREDIT_OS_PARALLEL_MODULES=1`
     explicitly.
  3. `test_s3_unbounded_default_width_is_refused_before_writing`: unsets the variable and
     patches both `MODULE_WIDTH` and `HOST_MODULE_WIDTH` to `None`.

  No assertion changes anywhere, and no other edit to the answer key is allowed. D1317 is the
  coordinator's ruling, following from the owner's D1313; D1318 is the owner's and replaces
  D1317's per-test edits where the two differ. Implemented in commit `ee057b0890` on branch
  `claude/parallel-host-width2`.
- C8 (D1327; D-4b) D-4b's interrupt path covers SIGTERM to the host driver as well as Ctrl-C
  (SIGINT). The driver installs one handler for both signals:
  - The single SIGINT/SIGTERM handler closes the interrupt gate in its first statement.
  - It raises `KeyboardInterrupt` for the first signal outside batch submission and the real
    wait loops, before cleanup or handler restoration begins. During submission and those waits,
    it records the signal and returns. The startup and completion loops check the gate and raise
    at a point where the main thread holds no lock. The startup loop uses a timed `Event.wait`.
  - A later signal (a second Ctrl-C, or any signal once cleanup has started) closes the gate, is
    recorded, and joins the cleanup already running.
  - The driver restores SIGINT first, then SIGTERM. If the restored SIGINT handler raises
    `KeyboardInterrupt` during the SIGTERM restore, the driver records the interrupt and retries
    that restore. A recorded signal ends the drive with exit 130 after both handlers are restored.
  - `_wait_batch` polls each future's `done()`. C6 still holds: `_wait_batch` is the only
    completion wait and places no answer.

  The four outcomes of the interrupt path are unchanged:
  - stop only the recorded child pids;
  - place no answer for an unfinished call;
  - leave no temporary bundle;
  - exit 130.

  Reason for the path: a plain kill used to orphan Codex calls for up to 45 minutes and leave
  copies of issuer inputs in temporary bundles (confidence-review CR-2), and a second Ctrl-C
  could skip the gate (CR-1). Reason for the handler's rules, amended after the root-cause round
  against fix round 1 (`4ee6c5040`): three Mediums against round 1, all from a handler that
  raised on every signal: a third signal could skip cleanup; a signal inside `wait()` left a
  lock held; a signal during the restore skipped the SIGTERM restore. Ruled by the coordinator.
  D1396 extends that fix to the condition locks acquired by `Future.done()` and `Event.wait()`
  and keeps the driver's SIGTERM handler installed until SIGINT has been restored.
  Implemented on branch `claude/parallel-host-s4b`.
- C9 (Codex reconnects and the terminal launch log) Ruled by the coordinator, following the
  owner's "Fix driver first" during live run L-W1:
  - The driver counts Codex "Reconnecting... n/m" error events as reconnects rather than failing
    on them, and requires a completed turn after the last reconnect.
  - Five reconnect tests added to `tests/test_qa_host_codex_driver.py` are a permitted addition
    to that answer-key file. They are pure insertions; no existing assertion changes.
  - This sits outside D-1, D-3 and D-6. It shipped in PR #898 (commits `f4e8e75540` and
    `6b8534065a`).
  - On a terminal launch, a failure to write the launch log makes the driver exit 2 even when the
    launcher exited 0. This is deliberate, and
    `test_terminal_launch_prints_stdout_even_if_log_write_fails` pins it. A wrapper must read
    exit 2 as possibly "delivered, launch log failed".

## Decisions

The owner answered D1173, D1177, D1178, D1180 and D1182 by choosing the recommended option; the
quoted text is the option accepted, as the coordinator relayed it. D1184's quote is the owner's
own words. D1181 is a coordinator ruling.

| ID | By | Decision |
| :--- | :--- | :--- |
| D1173 | owner | Direction, quoted above. |
| D1182 | owner | "Approve and dispatch S1 and S2 now". The spec and plan (Rev 3) are approved. |
| D1181 | coordinator | The plan's recommended answers to Q3, Q4 and Q5 are taken. Q3: host mode reads `CREDIT_OS_PARALLEL_MODULES` (P3). Q4: the live set is Caesars `earnings_update` at widths 1, 2 and 4. Q5: the mutation-testing gap on `cpos.py` is accepted while Codespaces are blocked, named in the PR body, and run when a Codespace starts. |
| D1177 | owner | "Scoped exception: allow these three host runs on the Mac (one launcher process, at most 4 codex exec clients), recorded in the S1 ruling". This is an exception to [`2026-12-15-nothing-heavy-runs-locally.md`](2026-12-15-nothing-heavy-runs-locally.md) for the three live host runs of the plan's slice S5 (L-W1, L-W2, L-W4) only. Coordinator rulings on its reach: the two-process smoke test (two `codex exec` calls on a trivial bundle with no issuer data, a step of the plan approved in D1182) is inside the exception; the spare run is not, and needs the owner's word before it runs on the Mac. L-W2 and L-W4 do not start until the smoke test has passed. Nothing else in that ruling changes: tests, gates, builds and every other heavy process still never run on the Mac. |
| D1178 | owner | "Main account from 2026-12-19, driver default gpt-6.2-sol medium ultrafast; ceiling 3 runs plus 1 spare, at most 108 Codex calls". Coordinator ruling: the smoke test's two calls count inside the 108. The spare is within this ceiling but still needs the owner's word under D1177. |
| D1180 | owner | "Fix in S4b: add the driver's log folder as a deny entry in Codex's permission map (each call's own bundle stays readable)" (spec D-2b). |
| D1313 | owner, 2026-12-17 | "apply width of 2". Rule P6. |
| D1184 | owner, route by coordinator | "use gpt implementers". The coordinator's route for this plan's writers is Codex `gpt-6.2-sol`, high. |

Not verified: no test, gate or build was run for this record, and no run has been made with the
change. Whether one subscription allows four concurrent `codex exec` sessions is not known; the
plan's two-process smoke test answers it for two. How Codex on Linux resolves a nested `deny`
under a readable root was not checked.
