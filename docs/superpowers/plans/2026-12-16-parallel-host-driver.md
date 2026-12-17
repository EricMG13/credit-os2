# Implementation plan: parallel host driver (D1173)

> **For agentic workers:** REQUIRED SUB-SKILL: use `superpowers:subagent-driven-development` to
> execute this plan task by task. Steps use checkbox (`- [ ]`) syntax for tracking. The
> coordinator dispatches and writes no code.

**Date:** 2026-12-16 (Rev 3: plan review findings M1 to M6 and L7 to L11, and re-review findings N1 to N3, applied). **Author:** `mx-architect`. **Base:** `main` `11cf5fa61`.
**Spec:** [`docs/superpowers/specs/2026-12-16-parallel-host-driver.md`](../specs/2026-12-16-parallel-host-driver.md).
**Briefs:** `.superpowers/sdd/parallel-host-driver/` (gitignored, never committed).

**Goal:** let `--config host` keep up to `--parallel-modules N` requests waiting, have
`tools/host_codex_driver.py` answer them concurrently, and compare Codex CLI pathway runs at
width 1 and above.

**Architecture:** a module waiting for a host answer becomes a "parked" state of
`_ModuleLoop._in_flight` (not a failure, keeps its slot); the loop ends with `ModulesParked`;
the host launcher prints one block per parked module; the driver runs one `codex exec` per block.
Width 1 and every non-host execution are unchanged.

**Tech stack:** Python 3.13, stdlib `threading` and `concurrent.futures`, pytest. No new
dependency.

## 0. Rules stated in every brief and reviewer prompt

- No stub or fake value standing in for real behaviour. The fake `codex` executable exists only
  at the test seam (`tests/fixtures/`), never in `src/` or `tools/`.
- No catch-all hiding a failure unless the fail-open is documented and logged.
- The task's answer key (spec Section 7 and the `T0` tests) is not edited by the implementer,
  and its comparison is not weakened.
- A code fix starts with a test that fails for the reported cause.
- Nothing heavy runs on the owner's Mac (`docs/rulings/2026-12-15-nothing-heavy-runs-locally.md`):
  no test, gate, build or mutation run locally. Reading, editing, `git` and `gh` only. Tests run
  through `gh workflow run fast-tests.yml -f sha=<40-char SHA>`; `checks.yml` runs the quality
  gate (`uv run python tools/quality_gate.py --base origin/main`, `docs/QUALITY-GATE.md`) and the
  security checks on the PR. Briefs also name `--checks security`; no `assert` in `src/`.
- No test or probe approaches an OS limit: at most 4 threads or child processes; every wait is
  bounded and fails on timeout. Writers stop only their own processes by pid, never `pkill -f`.
- New tests carry no slow, live or browser mark.
- Before each commit the coordinator runs GitNexus `detect_changes` (where the repo is indexed)
  and the task report records its result; where it is not indexed the report says so.
- Every report lists commands with exit codes and ends with a `Not verified:` line.
- PR size at most 800 changed lines.

## 1. Pre-flight (coordinator)

- [ ] Prior-art search: skipped. Every change is inside existing modules (`cpos.py`,
  `cpos_launch_host.py`, `cpos_launch.py`, `tools/host_codex_driver.py`) and their tests; the
  CLAUDE.md exemption for changes inside existing code applies. No new tool, gate or module.
- [ ] No public-library API new to the repo is used (`threading`, `concurrent.futures` are
  stdlib and already used in `cpos.py`); no doc fetch is needed.
- [ ] Diff the spec's Section 2 line references against the tip of `main` at dispatch time; if
  `cpos.py`, `cpos_launch_host.py`, `cpos_launch.py` or the driver moved, correct the briefs.
- [ ] `gitnexus status`; where indexed, run `impact` on `_ModuleLoop._in_flight`, `_has_slot`,
  `_report`, `_failure`, `run_host`, `_print_request`, `_refuse_host_options`, `Driver.call`,
  `_request`, `_drive` and put the blast radius in each brief.
- [ ] Plan review route (`docs/superpowers/specs/2026-11-27-dev-coordinator.md#model-routes`)
  once on this revision; answer the open questions of Section 6 first and have them applied.
- [ ] Present spec, plan, slices, ceiling and routes to the owner for approval before dispatch.

## 2. Slices

One coordinator session, sub-agents, sequential (S3 needs S2's exceptions; S4b's end-to-end test
needs S3's blocks). Four stacked code PRs plus one docs PR; none is its own sub-session. S1
merges together with S3 or after it, never before.

| Slice | PR | Content | Sensitive |
| :--- | :--- | :--- | :--- |
| S1 | docs, merged with or after S3 | Decision record and the amended lines | no (docs-only review) |
| S2 | code | Scheduler parking in `cpos.py` | yes: ordering/concurrency |
| S3 | code, on S2 | Host launcher width and multi-block exit | no |
| S4a | code, on S3 | Driver: multi-block parsing, refusals, log fields, atomic answer placement; still one call at a time | yes: data boundary (D668) |
| S4b | code, on S4a | Driver: concurrent calls, lock, cap reservation, interrupt, log-dir rule | yes: concurrency, data boundary |
| S5 | none | Live Codex CLI runs and comparison | owner-gated: D1177 and D1178, both open |

Task review for every code task is the slot A plus slot B pair (Model routes rules 3 and 4).
S2 and S4b add `mx-invariants` (interleaving) and `mx-adversary` (ordering/concurrency); S4a
and S4b add `mx-adversary` on the bundle and answer-path boundary. Reviewers save each probe as a script named in the finding;
the fixer runs the probes and reports exit codes. Fix rounds: round 1, then the root-cause round
(`mx-autonomous` plan, fresh writer), then the owner.

### S1: decision record (route: `mx-architect`, Documents)

**Files:** create `docs/rulings/2026-12-16-host-mode-parallel.md`; modify
`docs/rulings/2026-12-14-start-when-ready.md` (an amendment section and a pointer on R8),
`docs/superpowers/specs/2026-12-03-host-mode-port.md` (rule 6),
`docs/superpowers/specs/2026-12-12-qa-root-cause.md` (the "one module at a time" words of
"Codex host harness (S1)").

- [ ] Write the ruling: `by: user`, date, D1173 and the owner's choice; R8 amended to "CP-8 runs
  last and alone; retained plans run one at a time; host mode runs one at a time by default and
  up to `MAX_MODULE_WIDTH` with `--parallel-modules N` or `CREDIT_OS_PARALLEL_MODULES`"; spec
  H-7's behaviour change; spec Section 6's "does not prove" list; a line that it lifts no pause,
  carries no `lifts:` or `configs:` line and does not satisfy the D1046 hold; and a line that
  it takes effect at S3's merge SHA (the coordinator fills the SHA in when S3 merges; the PR is
  not merged before then).
- [ ] Amend the three other files with one dated line each pointing at the ruling.
- [ ] Answer key: every sentence of the ruling is traceable to the spec or to D1173; links
  resolve; `tests/test_repo_rules.py` expectations for ruling files hold (read it first).
- [ ] Review: one batched review by a vendor that did not write it. Commit.

### S2: scheduler parking

**Files:** modify `src/deploy_workflow/owners/cpos.py` (`AnswerPending`, `ModulesParked`,
`_ModuleLoop._flown`, `_failure`, `_cause`, `_has_slot`, `_in_flight`, class docstring);
modify `src/deploy_workflow/owners/cpos_launch_host.py` only to make `HostAnswerNeeded` subclass
`cpos.AnswerPending`; create `tests/test_cpos_host_parallel.py`.

- [ ] **S2-T0 answer-key tests (route: `mx-feature`).** Write `tests/test_cpos_host_parallel.py`
  from spec Sections 3 and 7.1 only, calling `run_handoffs` with a host-session plan and an
  `execute` that raises `cpos.AnswerPending`. Build the `earnings_update` plan with the existing
  offline helper pattern: `host_prepare` (`tests/test_cpos_launch_host.py:191`) with
  `modules=None` and the `earnings_update` context built as `tests/test_cpos_launch.py`'s
  `context_file` and `issuer_folder` do (host mode accepts every `earnings_update` module,
  D-A12). If prepare refuses, build the plan by hand from the dependency table of spec 7.1 and
  say in the report which route was used; the key is never weakened to fit. One test per key:
  the 7.1 table at widths 1, 2, 3, 4 (a literal in the test, copied from the spec, not computed
  from `registry`) with the newly accepted and full `Accepted` sets per launch compared as sets;
  K-partial; K-retry; K-R5a and K-R5b launch by launch as the spec writes them, landing order
  forced inside `check` with bounded waits (answered modules never call `execute`), K-R5a's
  event set by a watched `_ModuleLoop._report` as in `tests/test_cpos_parallel.py:542`; K-R3;
  K-same; I-1 (non-host `cpos_interrupted` at width 2 is a failure and no `ModulesParked`); I-2
  and I-3 at every launch end; and the `hypothesis` property test of spec Section 8, which drives
  `_ModuleLoop` directly with a hand-built producers map and a fake `execute` and `check` (not
  `run_handoffs`): random acyclic graphs of at most 8 modules, widths 1 to 4, landing order
  forced by gates and never by sleeps, at most 4 threads, a bounded example count. Expected: the file fails on `main` (import of
  `AnswerPending`/`ModulesParked`). Commit.
- [ ] **S2-T1 implementation (route: `mx-feature`, a different writer run from T0).** Implement
  spec S-1 to S-6. Leave the static method `_ModuleLoop._report(board, module_id, error)`
  unchanged in signature and body (`tests/test_cpos_parallel.py:542` patches it): the pending
  check goes in `_flown` before the call to `_report`, in `_failure`, and in the first loop of
  `_cause`, nowhere else. Do not touch `_one_at_a_time`, `_Board`, `_cause`'s ranking or
  `_prepare_attempt_response`. Do not edit T0's tests. Push; run `fast-tests.yml` on the SHA;
  expected: `tests/test_cpos_host_parallel.py` and the unchanged `tests/test_cpos_parallel.py`
  and `tests/test_cpos_launch_host*.py` pass. Commit.
- [ ] **S2 review.** Pair, `mx-invariants` against I-1 to I-5, `mx-adversary` on the diff.
  Mutation testing of the changed lines needs a Codespace: record as a gap while HTTP 402 stands.

### S3: host launcher

**Files:** modify `src/deploy_workflow/owners/cpos_launch.py` (`_refuse_host_options`,
`_main_host`, the `--parallel-modules` help text), `src/deploy_workflow/owners/cpos_launch_host.py`
(`run_host(width=...)`, multi-block printing beside the unchanged `_print_request`),
`tests/test_cpos_launch_host.py`.

- [ ] **S3-T0 answer-key tests (route: `mx-feature`).** From spec Section 4 and 7.2: width 2 by
  flag and by environment gives the six launches of 7.2; flag beats environment; `0`, `5`, `x`
  by flag or environment exit 2 with nothing written; blocks in plan order, one empty line
  between, each with its own `Method:`, `Request:`, `Answer:` and closing sentence; no
  `Parallel:` line at width 1 and one at width 2; H-3 refusal (an extra unanswered request the
  scheduler did not park) and H-4 refusal (width 1 relaunch with two waiting), both exit 1
  `cpos_host_state`; K-same at launcher level; `Accepted:` lines of a launch compared as sets, never as an order. Superseded expectations, changed in place and
  named in the report: the `parallel-modules` parameter of `test_ak07_...` is removed, and
  `test_ak10_...` no longer sets `CREDIT_OS_PARALLEL_MODULES=not-a-number`. Every other existing
  test stays byte-identical. Commit.
- [ ] **S3-T1 implementation (route: `mx-scaffold`; the spec is complete and `module_width`,
  `parallel_line` and `host_request` are the code to reuse).** Implement H-1 to H-8. Move to
  `mx-feature` only if a gate fails or the agent reports BLOCKED. Push; `fast-tests.yml`. Commit.
- [ ] **S3 review.** Pair only.

### S4a: driver, several blocks, one call at a time

**Files:** modify `tools/host_codex_driver.py` (`_request` split into block parsing, `_drive`,
`_save_answer`, log records), create `tests/test_qa_host_codex_driver_blocks.py`.

- [ ] **S4a-T0 answer-key tests (route: `mx-feature`).** From spec D-1, D-3 and D-6: each D-1
  refusal happens before any fake-Codex start; the block bound equals `cpos.MAX_MODULE_WIDTH`;
  two printed blocks are answered one after the other, each answer only at its own path; an
  answer is placed through a temporary file in the same folder and an exclusive link, an existing
  answer is never replaced and no temporary file remains; the temporary name is fixed,
  dot-prefixed and matches neither `*.response.md` nor `*.request.json`, and one test shows a
  leftover temporary file leaves the next launch's blocks, `Accepted:` set and exit unchanged; `batch`, `started_at_seconds`,
  `ended_at_seconds` and the `launch` record (its `accepted` list compared as a set). The
  existing `tests/test_qa_host_codex_driver.py` stays unedited and passing. Commit.
- [ ] **S4a-T1 implementation (route: `mx-feature`).** Implement D-1, D-3 and D-6 with calls
  still made one at a time. Push; `fast-tests.yml`. Commit.
- [ ] **S4a review.** Pair, `mx-adversary` (answer written only to its own path; pinned-set and
  D668 refusals unchanged per block; no placeholder on any failure path).

### S4b: driver, concurrent calls

**Files:** modify `tools/host_codex_driver.py` (`Driver`, `_drive`),
`tests/fixtures/qa_root_cause/driver/codex` (fake CLI: an overlap marker and a per-module
empty-reply switch, test seam only), create `tests/test_qa_host_codex_driver_parallel.py`.

- [ ] **S4b-T0 answer-key tests (route: `mx-feature`).** From spec D-2, D-2b, D-4, D-4b, D-5 and
  Section 8: two blocks give two fake-Codex processes whose lifetimes overlap (each waits,
  bounded at 10 seconds, for the other's start marker); `<module>-<attempt>.events.jsonl` per
  call; one empty reply of two leaves that path absent, writes the other, exits 2 and launches no
  more; `--max-calls 1` with two blocks starts exactly the first printed block; one test where a
  truncated-read retry is refused by the cap and its block fails while the sibling's answer is
  written (L9); the Codex argv's permission map holds the resolved `--log-dir` as `deny` and
  the call's own bundle as `read`, and one test runs a call with `TMPDIR` and `--log-dir` under
  a home-like folder (the unedited `tests/test_qa_host_codex_driver.py` must also pass there); the simulated interrupt of spec D-4b (the wait patched to raise `KeyboardInterrupt`
  once, no signal sent to a process group, at most 4 threads): only the driver's own child pids
  are stopped, no answer or temporary file is left for the unfinished call, no relaunch; the
  end-to-end run at width 2 on `layer1-cp2` delivers in 6 launches and at width 1 in 8. Commit.
- [ ] **S4b-T1 implementation (route: `mx-feature`).** Implement D-2, D-2b (a `deny` entry in `_codex_argv`'s permission map, no `--log-dir` refusal), D-4, D-4b and D-5.
  Push; `fast-tests.yml`. Commit.
- [ ] **S4b review.** Pair, `mx-invariants` (call counter and retry reservation under one lock,
  log append, write-after-success order, interrupt), `mx-adversary` with a saved probe in which
  a real `codex exec` call under the driver's permission profile tries to read its sibling's
  bundle and must be refused (run on the Mac only if D1177 allows; otherwise named as a gap).
  Linux behaviour of the nested deny goes under `Not verified:`. The single-bundle exposure that
  predates this work is open owner decision D1180; this plan recommends the permission-map deny
  and fixes nothing else for it.

### S5: live Codex CLI runs (no PR)

S5 depends on two open owner decisions: **D1177** (where the live runs execute) and **D1178**
(account, route and ceiling). Until both are ruled, S5 is reported as not run, and S2 to S4b are
built and offline-proven only.

- [ ] Run L-W1 of spec Section 8 (Caesars `earnings_update`, `--prior none`, a new folder under
  `~/cos-live/parallel-host/`, logs outside the run folder).
- [ ] Two-process smoke test before L-W2: two `codex exec` calls started together on a trivial
  bundle with no issuer data, same account, model, effort and tier. Record the result. If it
  fails for a concurrency or account reason, the width above 1 live runs stop and the question
  goes to the owner.
- [ ] Run L-W2, then L-W4, same model, effort and tier as L-W1.
- [ ] A reviewer who did not build S2 to S4b scores each run from `driver-log.jsonl` and the run
  folder against spec 7.1 and Section 8 (`blocks` exact while no answer was sent back,
  `accepted` as sets), and runs `--check-events` on every call's events.
- [ ] The coordinator records base, candidate, scope (one issuer, one pathway, host session,
  no provider call), launches, wall time and gaps in `VERIFICATION.md`. A live result is claimed
  only with the retained Codex responses and the delivery they produced.

## 3. Finish, per code PR

Quality gate on the PR; then, once on the branch diff, `confidence-review`, `rewrite-tournament`
(execution ordering is in scope) and `/sweep refactoring discover changed-update`, fixes to
`mx-feature`; `/code-review`, combined passes 1 and 2, and `/security-review` for S2, S4a and S4b; the
pre-merge review (D539). A scoped pre-merge checklist goes in each PR body. Merges are the PR
manager's, on the owner's word naming PR, candidate and base.

## 4. Ledger

The coordinator writes, at merge, one line per task (`S1`, `S2-T0`, `S2-T1`, `S3-T0`, `S3-T1`,
`S4a-T0`, `S4a-T1`, `S4b-T0`, `S4b-T1`):
`task=<id> agent=<name> route=<client>/<model>/<effort>/<tier> fix-rounds=<n> gates-first-pass=<y|n|n/a>`.
A line above 2 fix rounds goes to the owner.

## 5. Ceiling

Subscription only, USD 0 metered. Development: 9 tasks, at most 2 fix rounds each. Live (proposed,
D1178 open): 3 runs plus 1 spare, at most 108 Codex host calls, plus the two-call smoke test. No paid provider, no issuer run through a provider.

## 6. Open questions for the coordinator and owner

| # | Question | Recommended answer |
| :--- | :--- | :--- |
| Q1 (D1177, open) | Where do the live runs execute? Sources and the Codex login are on the Mac only; Codespaces are HTTP 402; the 2026-12-15 ruling forbids the Mac. | Owner decision. Recommend an explicit, scoped exception for these three host runs on the Mac (one launcher process and at most four `codex exec` clients; analysis happens at the vendor), recorded in the S1 ruling. Otherwise S5 waits for Codespace billing, a Codex login there and an owner ruling on copying the Caesars sources. |
| Q2 (D1178, open) | Which Codex account, route and ceiling? | Owner decision. Recommend the driver default (`gpt-6.2-sol`, medium, ultrafast) on the main account from 2026-12-19, or the owner extends `~/.codex-b` (D932) to this run. |
| Q3 | Should host mode read `CREDIT_OS_PARALLEL_MODULES` (H-7 changes what an already-exported value does)? | Yes, as the brief states; the ruling records the change. |
| Q4 | Is Caesars `earnings_update` at widths 1, 2 and 4 the right live set? | Yes: smallest D670 case, exact key in spec 7.1. TDG deep can follow once this passes. |
| Q6 (D1180, open) | Is more needed for the single-bundle exposure that predates this work? | Owner decision. Recommend the permission-map deny of spec D-2b and nothing further in this plan. |
| Q5 | Accept the mutation-testing gap on `cpos.py` while Codespaces are blocked? | Yes, named in the PR body; run it when a Codespace starts. |

Not verified: no test, gate, build or GitNexus query was run for this plan. File and function
names were read at `11cf5fa61` and may move before dispatch (pre-flight step 3). Whether the
helpers of `tests/test_cpos_parallel.py` can build a host-session plan for the `earnings_update`
modules, whether `tests/test_repo_rules.py` constrains ruling files, whether `fast-tests.yml`
picks up new test files without a shard-list edit, and whether the 800-line cap holds for S2,
S4a and S4b as sliced, how Codex on Linux resolves a nested `deny` under `:root` `read`
with a `read` override beneath it, and whether `host_prepare` accepts `modules=None` with an
`earnings_update` context offline (S2-T0 has the hand-built fallback) were not checked.
