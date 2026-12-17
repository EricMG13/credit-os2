# Spec: parallel host driver (D1173)

**Date:** 2026-12-16 (Rev 3: plan review findings M1 to M6 and L7 to L11, and re-review findings N1 to N3, applied). **Author:** `mx-architect`. **Base:** `main` `11cf5fa61`.
**Plan:** [`docs/superpowers/plans/2026-12-16-parallel-host-driver.md`](../plans/2026-12-16-parallel-host-driver.md).
**Status:** draft, awaiting the plan review and owner approval with the plan.

## 1. Outcome

The owner chose (D1173) to test CP-OS's start-when-ready scheduler
(`docs/rulings/2026-12-14-start-when-ready.md`) with subscription Codex CLI and no paid provider.
Host mode may keep more than one module request waiting at once, `tools/host_codex_driver.py`
answers the waiting requests concurrently, and Codex CLI pathway runs are made at width 1 and at
width 2 or more and compared.

Nothing here lifts the paid-run pause or the D1046 hold. `MODULE_WIDTH` stays 1. No provider is
called by the engine in any part of this work.

## 2. Facts read at `11cf5fa61`

| # | Fact | Where |
| :--- | :--- | :--- |
| F1 | `run_host` calls `run_handoffs(..., execute=_ask_host, width=1)`. `_ask_host` raises `HostAnswerNeeded`; `_print_request` prints one waiting request and refuses any other count as `cpos_host_state`. A relaunch with no answer raises `ValueError("cpos_interrupted: ...")` from `_prepare_attempt_response`, which `run_host` recognises by prefix and also prints. | `cpos_launch_host.py:447-548`, `cpos.py:744-746` |
| F2 | `_main_host` refuses `--parallel-modules` (`_refuse_host_options`) and does not read `CREDIT_OS_PARALLEL_MODULES`. | `cpos_launch.py:4186-4232` |
| F3 | `run_handoffs` runs `modules.run(1 if request.retained_handoffs or audits else width)`: a plan with retained handoffs, or CP-5 hybrid audits, is serial whatever is asked. `CP5_HYBRID_PATHWAYS` is empty. | `cpos.py:2171`, `registry.py:34` |
| F4 | CP-8's producers are every other analytical module, so it starts only when all are accepted and nothing else can be in flight. | `registry.py:107-108` |
| F5 | The driver parses exactly one `Answer needed:` block (`_request`), makes one `codex exec` per launch, counts calls in `Driver.calls` with no lock, appends to one `driver-log.jsonl`, and relaunches. It refuses CP-8 (D780). | `tools/host_codex_driver.py:399-431, 1655-1746, 1814-1852` |
| F6 | Existing tests pin today's behaviour: `test_ak07_...[parallel-modules]` (flag refused in host) and `test_ak10_...` (sets `CREDIT_OS_PARALLEL_MODULES=not-a-number` and expects it ignored). | `tests/test_cpos_launch_host.py:304, 364` |

### The central question: is `HostAnswerNeeded` an R5 failure? Yes.

At width above 1 a module runs on its own thread through `_ModuleLoop._flown`. Any `Exception`
that is not `ModuleHalted` goes to `_Board.report` and, on the scheduler's side, into
`self.failures` through `_note_failures`; `_start` returns as soon as `self.failures` is not
empty. `HostAnswerNeeded` is a plain `Exception` and the relaunch's `cpos_interrupted` is a plain
`ValueError`; both rank as a plain failure (`_failure_rank` 1). So if `run_host` only passed
`width=N` today:

- The first `_start` pass does start every ready module up to the width, because the board is
  held for the whole pass and a worker's report waits for it. Each writes its request.
- After that, the first module that parks stops every later start (R5). On a relaunch with some
  answers present, an unanswered sibling fails at once with `cpos_interrupted`, usually before the
  answered ones finish their checks, so their downstream modules do not start. The run would
  advance about one dependency step per launch with an unpredictable number of blocks, and
  `_cause` would raise the earliest failure, not a request to print.

The scheduler therefore needs one new, narrow notion: a module that **waits for a host answer**
is neither a failure nor accepted. Section 3 defines it.

## 3. Scheduler contract (`src/deploy_workflow/owners/cpos.py`)

S-1. Two exception types are added in `cpos.py`:

- `AnswerPending(Exception)`: raised by an `execute` to say the module's request is retained and
  its answer will be supplied after this process exits. `HostAnswerNeeded` becomes a subclass
  (it must stay not a `ValueError`).
- `ModulesParked(Exception)` with `modules: tuple[str, ...]`, the waiting modules in plan order.
  Raised only by `_ModuleLoop._in_flight`.

S-2. A module's end is **pending** when its exception is an `AnswerPending`, or the plan's
`execution` is `"host-session"` and the exception is a `ValueError` whose text starts with
`cpos_interrupted:` (the same prefix `run_host` already keys on; in host mode a request with no
response is by definition a waiting request). For every other `execution` the predicate is false
for every exception, so the paid, replay and synthetic paths are unchanged.

S-3. In `_in_flight` a pending module (a "parked" module):

- is not reported to the board, is not a failure and is never the cause. The pending check sits
  in three places only: in `_flown`, before it calls `_report`; in `_failure`; and in the first
  loop of `_cause`. The static method `_ModuleLoop._report(board, module_id, error)` is not
  changed in signature or body (`tests/test_cpos_parallel.py:542` patches it);
- is not accepted and blocks its own consumers only, as any unaccepted module does;
- **keeps its slot**: `_has_slot` counts unfinished modules plus parked ones, so the number of
  unfinished plus parked modules never exceeds the width;
- does not stop other starts: ready modules keep starting, in plan order, while a slot is free.

S-4. When the loop ends: a failure is raised first, exactly as today (`_cause`, R7). Otherwise,
if any module is parked, `ModulesParked` is raised with them in plan order, before the
`cpos_plan` completeness check. Otherwise the run delivers.

S-5. `_one_at_a_time` is not changed. At width 1, and for a plan forced serial by F3, the
exceptions, request files and their order are today's, byte for byte.

S-6. R5 and R6 are not changed: after a real failure (for example `cpos_module_failed` on a third
rejected answer) nothing new starts, modules whose checks are running finish and are accepted,
and the launch raises the failure. Parked modules stay parked on disk.

Invariants for the `mx-invariants` review:

- I-1 For `execution != "host-session"` and an `execute` that never raises `AnswerPending`, the
  loop's starts, acceptances, failures and raised cause are identical to `11cf5fa61`.
- I-2 unfinished + parked <= width at every moment the board is not held.
- I-3 Work-conserving: when the loop ends with `ModulesParked`, either parked == width or no
  unstarted module has every producer accepted.
- I-4 A parked module's request file and fingerprint are the serial loop's for the same accepted
  upstream bytes (the class already promises this for what a module is sent).
- I-5 A module is parked at most once per launch and is never both parked and in `failures`
  unless a graver end replaces the pending one (then it is a failure).

## 4. Host launcher contract

H-1. `--config host` accepts `--parallel-modules N` and reads `CREDIT_OS_PARALLEL_MODULES`
through the existing `module_width` (flag, else environment, else `MODULE_WIDTH`; 1 to
`MAX_MODULE_WIDTH`; anything else is exit 2 before anything is written). `--parallel-modules`
leaves `_refuse_host_options`; every other refusal there stands. `run_host` gains a `width`
parameter passed to `run_handoffs`.

H-2. At width 1 stdout, stderr, exit codes and files are unchanged. No `Parallel:` line is
printed at width 1. At width above 1 the readiness block gains one line from the existing
`parallel_line(width, retained)`.

H-3. Exit protocol at width above 1. On `ModulesParked`:

- The unanswered requests on disk (`_unanswered`) must be exactly one per parked module and no
  others, and their count between 1 and the width. Any other state is exit 1 with
  `cpos_host_state:` naming the count, the width and the folder. Nothing is guessed.
- One block per parked module is printed by the unchanged `host_request`, in plan order (the
  order of `ModulesParked.modules`), with exactly one empty line between blocks. Each block is
  self-contained: its own `Answer needed:` header, `Method:`, `Request:`, `Answer:`, `Source:`,
  `Handoff:` and `Feedback:` lines and the closing sentence. Exit status 3.
- If any block cannot be built, no block is printed and the launch is exit 1 `cpos_host_state`.

H-4. The serial exits (`HostAnswerNeeded` or `cpos_interrupted` reaching `run_host` directly)
keep the exactly-one rule. So a relaunch at a lower width than the number of waiting requests is
refused with `cpos_host_state`; the remedy is to answer them or relaunch at the starting width.

H-5. A relaunch with only some answers written: each answered module is checked; an accepted one
lands and prints `Accepted: <module>`; a rejected one writes its next attempt's request and
parks; an unanswered one parks again on its existing request; freed slots start ready modules.
The launch ends as H-3 with the then-waiting set.

H-6. Retained-handoff plans and CP-5 hybrid plans stay serial (F3); CP-8 stays last and alone
(F4). Three attempts, the unchanged checker, exit 3 with a request block and no provider call
(`docs/superpowers/specs/2026-12-03-host-mode-port.md`) all stand. That spec's rule 6 ("One
module at a time. `CREDIT_OS_PARALLEL_MODULES` is not read.") is amended by the decision record.

H-7. Behaviour change to record in the ruling: a shell that already exports
`CREDIT_OS_PARALLEL_MODULES` now affects host mode, and an invalid value is refused instead of
ignored (supersedes the expectation in `test_ak10`).

H-8. The decision record amending R8 takes effect at the merge SHA of the launcher change (plan
slice S3), not before: until then host mode on `main` is one module at a time.

## 5. Driver contract (`tools/host_codex_driver.py`)

D-1. Parsing. The launcher's stdout holds one `Modules:` and one `Manifest:` line, then 1 to 4
blocks. A block runs from a line that fully matches `HEADER` to the first later line equal to the
closing sentence. Before any Codex call the driver refuses (exit 2): no block; more than 4
blocks; a block with no closing sentence; two blocks naming the same module or the same `Answer:`
path; any block naming CP-8 (D780); any block failing today's `_request` checks. The bound 4 is a
named constant with a test asserting it equals `cpos.MAX_MODULE_WIDTH`.

D-2. Calls. One `codex exec` per block, all blocks of a launch started together, each in its own
temporary bundle (today's `_build_bundle`, pinned-set refusal and D668 data rule unchanged), each
with its own `<module>-<attempt>[.retry].events.jsonl`. A truncated-read retry stays inside its
own block's worker. `Driver.calls` and the append to `driver-log.jsonl` are guarded by one lock.
The call cap is reserved in printed order before a call starts; a truncated-read retry reserves
under the same lock; a block whose first call or retry the cap refuses counts as a failed block.

D-2b. Bundle isolation. Bundles are created under `--log-dir`. `_codex_argv`'s permission map
gains the resolved `--log-dir` as a `deny` entry, and keeps the existing `read` entry on the
call's own bundle and `write` on its `.tmp`. A call can therefore read its own bundle and no
sibling's, wherever the logs live (a Codespace's `/home` or `/workspaces` included); no
`--log-dir` location is refused for this reason. Whether the single-bundle exposure that predates
this work needs more than this is open owner decision D1180; this spec recommends the
permission-map deny and changes nothing else for it.

D-3. Writes. Each answer is written only to its own block's `Answer:` path, only after that
block's Codex call succeeded with a non-empty reply. No placeholder is ever written. The bytes
go to a temporary file in the same folder and are then placed atomically and exclusively
(`os.link` to the `Answer:` path, which fails if it exists, then the temporary file is
unlinked), so a reader never sees a part-written answer and an existing answer is never replaced.
The temporary file has one fixed, dot-prefixed name per attempt that cannot match
`*.response.md` or `*.request.json` (for example `.<attempt>.answer.partial`), so a leftover
from a killed driver is never read as an answer or a request and does not change what the next
launch prints or accepts; the next write of that attempt replaces it.

D-4. Failure. The driver waits for every call of the launch to end. Successful answers are
written. If any block failed, the driver prints one `host Codex driver: <module>: <error>` line
per failed block to stderr, does not relaunch, and exits 2.

D-4b. Interrupt. On an interrupt of the driver it stops only its own `codex` children, each by
the pid it started (never by name or pattern), waits for them to end, writes no answer from a
call that had not finished, removes its temporary files, logs each interrupted call with its
error, and exits non-zero without relaunching. Answers already placed stay.

D-5. Relaunch. Only when every call of the launch has ended and none failed, the same command is
run again. The driver adds no width option: width is the launcher's flag or environment, passed
through unchanged.

D-6. Log. Each call record gains `batch` (the launch number, from 1) and `started_at_seconds` and
`ended_at_seconds` (monotonic, from driver start). One record per launcher invocation is added:
`kind: "launch"`, `batch`, `exit`, `blocks` (modules in printed order), `accepted` (the modules
on that launch's `Accepted:` lines, in the order seen; scoring reads it as a set), `at_seconds`.
Logs stay outside the run folder.

## 6. What a host run at width above 1 proves, and what it does not

Proves, on the real scheduler and checker: a module starts when its producers are accepted and a
slot is free, plan order deciding (R1); acceptance happens as each check passes, not in plan
order (R2); a check reads its upstream chain only (R3); a failed module stops new starts while
running checks finish and are accepted (R5); the width bound; the delivery is assembled correctly
from modules accepted out of plan order; the checker is safe to call from several threads.

Does not prove: R4 (cap and holds), R6 (interrupt, observer stop, budget stop, revocation), R7's
ledger precedence, R9 Resume (a host relaunch rechecks every answer; it is not the live Resume),
or `HandoffExecutor`'s concurrent provider sessions and shared budget. It does not satisfy the
D1046 hold, which needs a paid Copilot trial.

## 7. Answer keys (written by hand from the catalog, not from the scheduler)

Source: `src/deploy_vii/methodology.json` `required`/`optional` and `_PRESETS` in
`src/deploy_vii/contracts.py`, read at `11cf5fa61`. CP-MODEL is not an analytical handoff and is
left out. Implementers do not edit these tables or the tests that carry them.

### 7.1 `earnings_update` (Caesars case)

Plan order: CP-0, CP-1, CP-1A, CP-1B, CP-DR, CP-NEWS, CP-2E, CP-1D, CP-5.

| Module | Reads (selected producers) | Upstream chain (R3) |
| :--- | :--- | :--- |
| CP-0 | none | none |
| CP-1 | CP-0 | CP-0 |
| CP-1A | CP-0 | CP-0 |
| CP-1B | CP-0, CP-1 | CP-0, CP-1 |
| CP-DR | CP-0, CP-1 | CP-0, CP-1 |
| CP-NEWS | CP-0, CP-1 | CP-0, CP-1 |
| CP-2E | CP-0, CP-1, CP-1A | CP-0, CP-1, CP-1A |
| CP-1D | CP-0, CP-1, CP-1B | CP-0, CP-1, CP-1B |
| CP-5 | all eight others | all eight others |

Waiting set printed by each launch when every answer is accepted on its first attempt (the last
launch delivers, exit 0):

| Launch | Width 1 | Width 2 | Width 3 | Width 4 |
| :--- | :--- | :--- | :--- | :--- |
| 1 | CP-0 | CP-0 | CP-0 | CP-0 |
| 2 | CP-1 | CP-1, CP-1A | CP-1, CP-1A | CP-1, CP-1A |
| 3 | CP-1A | CP-1B, CP-DR | CP-1B, CP-DR, CP-NEWS | CP-1B, CP-DR, CP-NEWS, CP-2E |
| 4 | CP-1B | CP-NEWS, CP-2E | CP-2E, CP-1D | CP-1D |
| 5 | CP-DR | CP-1D | CP-5 | CP-5 |
| 6 | CP-NEWS | CP-5 | delivery | delivery |
| 7 | CP-2E | delivery | | |
| 8 | CP-1D | | | |
| 9 | CP-5 | | | |
| 10 | delivery | | | |

These sets do not depend on which check finishes first (checked by hand for both landing orders
at each step). Blocks print in plan order, so width 3 launch 4 prints CP-2E then CP-1D.

`Accepted:` lines. Every launch rechecks every earlier answer and prints `Accepted: <module>`
for each again; at width above 1 the lines come in check-finish order, which is not fixed. The
key is therefore two **sets** per launch, never an order: the modules newly accepted on launch
n are the waiting set of launch n-1 (when no answer is sent back), and the full set of
`Accepted:` lines of launch n is the union of the waiting sets of launches 1 to n-1. Tests and
live scoring compare `Accepted:` lines as sets, rechecked modules included.

Further keys on this pathway at width 2:

- K-partial: after launch 3, answer CP-DR only. On launch 4 the newly accepted set is {CP-DR},
  the full `Accepted:` set is {CP-0, CP-1, CP-1A, CP-DR}, and the launch waits on CP-1B (its
  existing attempt 1 request) and CP-NEWS.
- K-retry: at launch 3 CP-1's answer is rejected and CP-1A's accepted. The launch waits on CP-1
  alone, `attempt 2/3`, with a `Feedback:` line; no request exists for any other module.
- K-R5 set-up, launch by launch (a third rejection needs three launches after the first
  request, so CP-1 is held unanswered meanwhile). Launch 1 waits on CP-0; answer it. Launch 2
  waits on CP-1 and CP-1A; write a bad CP-1A answer only. Launch 3: CP-1 parks again on its
  attempt 1 request, CP-1A attempt 1 is rejected and its attempt 2 request parks; waiting set
  {CP-1 attempt 1, CP-1A attempt 2}, exit 3; write a bad CP-1A attempt 2 answer only. Launch 4:
  waiting set {CP-1 attempt 1, CP-1A attempt 3}, exit 3. Before launch 5 write CP-1's good
  answer and a bad CP-1A attempt 3 answer together. On launch 5 both modules start in one
  scheduler pass; neither calls `execute` (answered modules never do), so the landing order is
  controlled inside `check`, with bounded waits.
- K-R5a (failure first): CP-1's check waits until CP-1A's failure has been reported (an event
  set by a watched `_ModuleLoop._report`, the pattern of `tests/test_cpos_parallel.py:542`).
  Result of launch 5: CP-1 is accepted; no request exists for CP-1B, CP-DR, CP-NEWS, CP-2E,
  CP-1D or CP-5; the launch raises `cpos_module_failed: CP-1A` (host exit 1), not
  `ModulesParked`.
- K-R5b (landing first): CP-1A's third check waits until CP-1B's request file exists (CP-1 has
  landed and CP-1B has started and parked in the freed slot). Result of launch 5: CP-1 is
  accepted; a request exists for CP-1B and for no other new module; the launch still raises
  `cpos_module_failed: CP-1A`.
- K-R3: the `accepted` mapping CP-2E's check receives has exactly the keys CP-0, CP-1, CP-1A, in
  that order, also when CP-1B and CP-DR are already accepted.
- K-same: with the same canned answers, the width 2 run's request fingerprints (folder names) and
  accepted response sha256 per module equal the width 1 run's.

### 7.2 `layer1-cp2` (the host launcher tests' module set)

Plan order: CP-0, CP-1, CP-1A, CP-1B, CP-1C, CP-1D, CP-2. Reads: CP-1 and CP-1A read CP-0; CP-1B
and CP-1C read CP-0, CP-1; CP-1D reads CP-0, CP-1, CP-1B; CP-2 reads all six others.

Widths 2, 3 and 4 give the same launches: CP-0; CP-1, CP-1A; CP-1B, CP-1C; CP-1D; CP-2;
delivery (6 launches). Width 1: seven single-block launches in plan order, then delivery (8).

### 7.3 Any other pathway

No exact table is claimed. The key is I-2, I-3, "every printed module had all its producers
accepted on an earlier launch", and CP-8 alone.

## 8. Tests

Offline (Section 7 keys). The only stand-in is a fake `codex` executable on `PATH` at the test
seam (`tests/fixtures/qa_root_cause/driver/codex`, extended); no production code contains a stub,
fake value or silent catch-all. Thread and process counts stay at 4 or fewer. Any wait in a test
is bounded and fails on timeout. New tests carry no slow, live or browser mark, so the fast
suite collects them. All tests run in GitHub Actions (`fast-tests.yml` on the
candidate SHA; `checks.yml` on the PR), never on the owner's Mac.

| Layer | Proves |
| :--- | :--- |
| Scheduler (`run_handoffs`, host-session plan, widths 1 to 4) | 7.1 table and its `Accepted` sets, K-partial, K-retry, K-R5a/b (order forced inside `check`), K-R3, I-1 (a `cpos_interrupted` at width 2 with a non-host `execution` is still a failure), I-2, I-3; a `hypothesis` property test that drives `_ModuleLoop` directly (not `run_handoffs`) with a hand-built producers map for a random acyclic graph of at most 8 modules and a fake `execute` and `check`, widths 1 to 4, the landing order forced by gates and never by sleeps, asserting I-2, I-3 and "started only after its producers were accepted" |
| Launcher (`cpos_launch.main`) | 7.2 at width 2 by flag and by environment; flag beats environment; 0, 5 and non-numeric refused with exit 2 and nothing written; block order, one blank line, self-contained blocks; width 1 output unchanged; H-3 and H-4 refusals; K-same |
| Driver, parsing (one call at a time) | D-1 refusals before any call; several blocks answered one after another, each answer at its own path; `batch` and `launch` records; atomic exclusive placement (D-3); a leftover temporary answer file leaves the next launch's blocks, `Accepted:` set and exit status unchanged; single-block behaviour unchanged |
| Driver, concurrency | two blocks give two overlapping Codex processes; per-call event files; one empty reply of two: the other answer is written, the empty one's path is absent, exit 2, no relaunch; cap reserved in printed order; a retry the cap refuses fails its block (D-2); D-2b: the Codex argv carries the resolved `--log-dir` as `deny` and the call's own bundle as `read`, and the unedited `tests/test_qa_host_codex_driver.py` passes, with one added test that runs a call with `TMPDIR` and `--log-dir` under a home-like folder; D-4b by a simulated interrupt (the wait is patched to raise `KeyboardInterrupt` once; no signal is sent to a process group): only the driver's own child pids are stopped, no answer or temporary file is left for the unfinished call, no relaunch |
| End to end, offline | driver plus real host launcher at width 2 with canned answers reaches delivery in 6 launches for `layer1-cp2` (8 at width 1) |

Live Codex CLI runs (after the offline PRs are merged or on the stacked candidate): Caesars
`earnings_update` (D670 case; sources under
`~/Documents/final-workflow/cases/czr-2026q2-earnings-update/documents/`, read-only, copied into
the run bundle by the driver as today). It is the smallest D670 case (9 modules) and its key is
7.1. Runs: L-W1 at width 1, L-W2 at width 2, L-W4 at width 4, each in a new folder under
`~/cos-live/parallel-host/`, same model, effort and tier. TDG and ARCC are not run in this plan.

Scored from `driver-log.jsonl` and the run folders, against 7.1 and Section 3:

- each launch's `blocks` equals the 7.1 table for its width while no answer was sent back, and
  its `accepted` set equals the union of the earlier launches' `blocks`; after any rejected
  answer, I-2, I-3 and "producers accepted earlier" must still hold;
- within a batch of two or more, the call intervals overlap;
- the set of accepted modules, and each module's delivery presence, is the same at every width
  (answers are model-written, so bytes and attempt counts are reported, not required equal);
- wall time from first launch to delivery, and launches made, per width, side by side;
- `--check-events` passes on every call's events (D668 data rule); no call compacted.

Before L-W2, a two-process smoke test: two `codex exec` calls started together on a trivial
bundle that holds no issuer data, same account, model, effort and tier as the runs. The result
is recorded. If either call fails for a concurrency or account reason, the width above 1 live
runs stop and the question goes to the owner; L-W1 is unaffected.

Ceiling proposed: 3 runs plus 1 spare for a driver or Codex failure, at most 27 Codex calls per
run (9 modules, 3 attempts), 108 calls in all, subscription only.

## 9. Gaps and open decisions

- G-1 (open owner decision D1177) Where the live runs execute. The sources and a Codex login are on the owner's Mac only.
  Codespaces return HTTP 402, and no Codespace holds the sources or a Codex login.
  `docs/rulings/2026-12-15-nothing-heavy-runs-locally.md` forbids falling back to the Mac. The
  live runs are therefore **not run** until the owner rules (see the plan's open questions).
- G-2 (open owner decision D1178: account, route and ceiling) Which Codex account the live runs use (the main account is reported out until 2026-12-19;
  `~/.codex-b` was approved for the QA root-cause work only).
- G-3 Whether one subscription allows four concurrent `codex exec` sessions is not known; the
  smoke test of Section 8 answers it for two.
- G-4 Mutation testing of the changed scheduler lines needs a Codespace and is a named gap while
  HTTP 402 stands.

Not verified: no test, gate or build was run for this spec. Section 2 and Section 7 were read
and derived by hand from the files at `11cf5fa61`; the 7.1 and 7.2 tables were not executed.
How Codex on Linux resolves a nested `deny` under `:root` `read` with a `read` override
beneath it was not checked; the sibling-read probe proves it on macOS only. Host-mode preparation of `earnings_update` for the Caesars sources (CP-DR and CP-NEWS inputs
included) was not tried. Codex CLI behaviour under concurrent sessions was not checked.
