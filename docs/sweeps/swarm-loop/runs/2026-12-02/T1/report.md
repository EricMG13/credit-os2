# T1-dev-tools swarm loop sweep report

- Section: `T1-dev-tools`
- Base: `930f567249b07567f03f48ef0c69762736ffe98c`
- Branch: `claude/swarm-t1` (accepted by the cloud remote)
- Start (UTC): 2026-12-02T20:12:08Z; wall-clock cap 2026-12-03T04:12:08Z
- Controller route: Opus (not Fable)
- Environment note: the image's `uv` was 0.11.32; the project pins `==0.12.5`. `pip install uv==0.12.5` was used and `~/.local/bin/uv` pointed at it. No lockfile or pin changed.

## Baseline (untouched base)

| Command | Exit | Result |
|---|---|---|
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" tests/test_dev_claude_activity.py tests/test_dev_dashboard.py tests/test_dev_dispatch.py tests/test_dev_ledger.py` | 0 | 49 passed |
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" tests/test_dev_meter.py tests/test_dev_meter_gateway.py tests/test_dev_observe.py tests/test_dev_route.py` | 0 | 107 passed |
| `uv run python tools/quality_gate.py --checks code --base 930f567249b07567f03f48ef0c69762736ffe98c` | 0 | 0 findings, 0 changed files |

Baseline reds: none.

## Owner ruling, 2026-12-03 (relayed by the coordinator)

The per-kind size cap rose from 800 to 1,200 changed lines; the row (40), round (4) and 8-hour caps are unchanged. Under it, the five Medium rows held back for size were fixed: T1-Q29, Q30, Q35, Q36, Q37. No new find round ran, nothing new was registered, and refactoring and optimization stay stopped by the row cap. Low/Info rows stay open: the brief fixes them in one final batch, and the 18 lines left cannot hold 23 rows.

## Stop state per kind

| kind | stop state | KIND_START | size (changed lines, RUN and lockfiles excluded) |
|---|---|---|---|
| quality | **Blocked (row cap)**: the register reached 40 rows after round 3, so round 4 and the confirm round did not run. After the 2026-12-03 ruling no High or Medium row is open; it is not Clean because no confirm round ran | `930f567249b07567f03f48ef0c69762736ffe98c` | 1,182 / 1,200 |
| refactoring | **Not started**: the brief says a row cap stops later kinds | n/a | 0 |
| optimization | **Not started**: same cause | n/a | 0 |

## Counts (quality)

- Rounds run: 3 of 4 (round 4 not run because of the row cap).
- Valid: 16 + 18 + 6 = 40; all new. Needs-decision: 2 + 0 + 4 (Q3-E6 folded into T1-Q17). Rows: 18 + 13 (test-strength gaps grouped by module) + 9 = 40 (T1-Q01..Q40).
- Invalid: 4 + 1 + 0 (plus the partial-output part of Q3-E4). Duplicates: 3 + 0 + 1. Cross-section: 0.
- Severity (validator's): High 4, Medium 10, Low 20, Info 6.
- Fixed: 12 rows. All 4 High: T1-Q01 (product), Q26, Q27, Q28 (test-only). 8 of 10 Medium: T1-Q02, Q03, Q04, Q35, Q36, Q37 (product), Q29, Q30 (test-only).
- Decision: 5 rows (T1-Q17, Q18, Q38, Q39, Q40; Medium: Q38, Q39), plus the no-exit decision recorded on T1-Q01.
- Open: 23 rows, all Low or Info.
- Entry points: every entry point in the brief maps to a feature row or a written exclusion in `features.csv` (53 feature rows). A confirm round, which would recheck this, was not run.

## Gates on the final tree (HEAD `2133e63ab`)

| Command | Exit | Result |
|---|---|---|
| section tests, batch 1 (`tests/test_dev_{claude_activity,dashboard,dispatch,ledger}.py` + `tests/test_sweep_t1_*.py`) | 0 | 137 passed |
| section tests, batch 2 (`tests/test_dev_{meter,meter_gateway,observe,route}.py`) | 0 | 107 passed |
| `uv run python tools/quality_gate.py --checks code --base 930f5672…` | 0 | 0 findings (15 changed files) |
| `uv run python tools/quality_gate.py --checks imports` | 0 | 0 findings |
| `uv run pytest -q -p no:cacheprovider tests/test_repo_rules.py` | 0 | 33 passed |
| `uv run python tools/quality_gate.py --checks security` | 0 | 0 findings |
| `bash tools/gitleaks_tracked.sh` | 127 | gitleaks is not installed in this image: not run |
| `git diff BASE...HEAD -- docs/reuse .importlinter tests/known-failures.txt pyproject.toml uv.lock web/package-lock.json` | 0 | empty |
| size check `git diff --numstat KIND_START...HEAD …` (cap 1,200 per the 2026-12-03 ruling) | 0 | 1,182 |
| Q3F3 probes for T1-Q35, Q36, Q37 | 0 | all three exit 0 |
| fast suite shard 0 | 0 | 2620 passed, 1 skipped |
| fast suite shard 1 | 1 | 1 failed, 2695 passed, 4 skipped: `tests/test_update_library.py::test_update_library_preserves_prior_refusal_when_staging_cleanup_fails` |
| fast suite shard 2 | 1 | 1 failed, 2700 passed, 3 skipped: `tests/test_http_base.py::test_ipv6_uncompressed_bind_accepts_canonical_host_header` |
| fast suite shard 3 | 0 | 2618 passed, 2 skipped |
| fast suite shard 4 | 1 | 1 failed, 2640 passed, 4 skipped: `tests/test_update_library.py::test_remove_folder_handles_symlinks_files_and_propagates_errors` |
| fast suite shard 5 | 1 | 1 failed, 2780 passed: `tests/test_http_base.py::test_ipv6_server_serves_requests_and_keeps_class_address_family_af_inet` |

The six shards ran on `7aee67fe7` (`PYTEST_SHARD_INDEX=0..5 PYTEST_SHARD_TOTAL=6 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" tests proof/test_launcher.py`, known-failures deselected). The only later commit, `2133e63ab` (T1-Q35 round 1), changes `tools/dev_ledger.py` and `tests/test_sweep_t1_pause_resume.py`; both section batches, the code, imports and security gates, and the repo rules were re-run on `2133e63ab` (above). The four shard failures are the same platform-only tests as on the earlier tree, and each fails identically on the untouched base:

- **The two `test_http_base` IPv6 tests:** `OSError: [Errno 97] Address family not supported by protocol`. The container has no IPv6.
- **The two `test_update_library` tests:** they rely on `chmod 0o555` blocking removal, which does not hold for the container's root user (uid 0).

None is in `tests/known-failures.txt`. They are reported here, not added to that file.

## Per-fix evidence

| row | fix commits | failing-first test | probe after fix | review |
|---|---|---|---|---|
| T1-Q01 | eabbaec05, 46166566f | `tests/test_sweep_t1_settle_metered.py`: 4 fail on parent | exits 1 on the new refusal (the defect state is never reached) | mx-precise, mx-adversary, mx-invariants: no High/Medium; race probe 0 violations in 600 trials (parent: 103 in 200) |
| T1-Q02 | 149e79928, 197af6fb6 | `tests/test_sweep_t1_budget_deadline.py` | budget-below-reserved 0; set-budget-lowers-project-cap exits 1 on the new refusal | mx-precise, mx-adversary: no High/Medium; 960 racing operations, 0 violations |
| T1-Q03 | 651bfaf4a, f8f715504 | same file: 3 fail on parent (UNIQUE error) | budget-twice 0, deadline-twice 0 | mx-precise, mx-adversary: no High/Medium |
| T1-Q04 | d5fdb246d | `tests/test_sweep_t1_gateway_input_bound.py` | 0 | mx-precise, mx-adversary: no High/Medium |
| T1-Q26 | 06d2393ec | test-only | 8/8 mutations killed | mx-precise: no High/Medium |
| T1-Q27 | 9139d6474, dc763512a | test-only | 7/7 mutations killed | mx-precise: no High/Medium |
| T1-Q28 | f7eff7891 | test-only | 7/7 mutations killed | mx-precise: no High/Medium |
| T1-Q29 | 17f3c7980; round 1 7aee67fe7 | test-only `tests/test_sweep_t1_dashboard_handler.py` | 5/5 probe mutations killed, plus the path-prefix-guard mutation (round 1) | mx-precise: Medium (wrong-path case never reached the prefix guard) + Low (oracle label), fixed in round 1; re-review: one Low (docstring says the spec names the refusal; it is inferred) |
| T1-Q30 | 6304221ae; round 1 f99f36519 | test-only `tests/test_sweep_t1_route_gates.py` | 6/6 probe mutations killed | mx-precise: Medium (owner-reason expectation cited a spec line about ledger redirects; it is code-only), relabelled in round 1; re-review: no High/Medium |
| T1-Q35 | e919d3ef5; round 1 2133e63ab | `tests/test_sweep_t1_pause_resume.py`: fails on parent ("attempt 'a1' is ineligible or duplicated") | 0 | mx-precise: no findings; mx-adversary: Medium (a pause/resume carrying `supersedes`/`choice` became transparent), fixed in round 1 with a failing test first; adversary re-review: no High/Medium; race 60 x 2, 0 violations |
| T1-Q36 | c36a5d39d; round 1 556355617 | `tests/test_sweep_t1_export_digest.py`: fails on parent ("a bounded canary is already active") | 0 | mx-precise: Medium (legacy-digest fallback untested), test added in round 1, fallback-removal mutation killed; re-review: no High/Medium |
| T1-Q37 | 6a4f5e737; round 1 310a34397 | `tests/test_sweep_t1_canary_failure.py`: fails on parent (hold-incomplete-canary) | 0 | mx-precise: Medium (an attempt past the deadline still held), fixed in round 1 (101 fails first; 100 eligible); re-review: no High/Medium |

## Ledger lines

```
T1-Q01 agent=mx-feature fix-rounds=0 gates-first-pass=y
T1-Q02 agent=mx-feature fix-rounds=0 gates-first-pass=y
T1-Q03 agent=mx-feature fix-rounds=0 gates-first-pass=y
T1-Q04 agent=mx-feature fix-rounds=0 gates-first-pass=y
T1-Q26 agent=mx-feature fix-rounds=0 gates-first-pass=y
T1-Q27 agent=mx-feature fix-rounds=0 gates-first-pass=n
T1-Q28 agent=mx-feature fix-rounds=0 gates-first-pass=y
T1-Q29 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
T1-Q30 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
T1-Q35 agent=mx-feature fix-rounds=1 gates-first-pass=y
T1-Q36 agent=mx-feature fix-rounds=1 gates-first-pass=y
T1-Q37 agent=mx-feature fix-rounds=1 gates-first-pass=y
```

T1-Q27 failed the combined-tree section tests once: after T1-Q04 its framing test still assumed the old billable subset. An mx-feature integration repair re-derived the boundary from the forwarded body (dc763512a). The review Lows on T1-Q01, Q02 and Q03 were fixed by one mx-scaffold run and did not count as fix rounds. For T1-Q29, Q30, Q35, Q36 and Q37 each round 1 fixed a Medium review finding, so it counts; the round-1 implementers were mx-scaffold (Q29, Q30, Q36, Q37) and mx-feature (Q35). No row reached a second round.

## Cross-section findings

None.

## Decisions for the owner

- **T1-Q01 (no exit):** a metered request with unknown usage, or usage above its maximum, now blocks settle with no way out. Choose an owner-entered actual with a reason, or charging at `max_cost`.
- **T1-Q17:** should approve require a dispatch policy, and should it enforce the 4-worker ceiling? (Q3-E6 is folded in here.)
- **T1-Q18:** should a second manual rollback toggle, or walk back through the history?
- **T1-Q38:** should a metered policy priced at zero for both input and output be accepted?
- **T1-Q39:** should the route registry store an expiry and sample counts?
- **T1-Q40:** should the gateway worker token be mandatory, or should it check Origin instead?

## Found but not registered (row cap reached)

- **Medium, pre-existing (from the T1-Q04 adversary review):** the gateway forwards server-side context outside the input bound, for example `prompt {id}`, `prompt.variables` input_file, and typeless input items `{id}` (`tools/dev_meter_gateway.py`, `_refusal` / `_prepare_request`). This needs a register row in the next sweep.
- **Observation:** the non-Sol branch forwards `background`, `context_management` and `prompt_cache_retention`. Whether these are priced by the approved policy is unchecked.

- **Medium, pre-existing (from the T1-Q35 adversary review):** a `note` can carry `supersedes`/`choice` without advancing the revision, so work superseded that way is accepted with no revalidation (`tools/dev_ledger.py` note path, ~556-560). Reproducer: `start r1 s p 1000 4`; `decision r1 D-05 1 '{"kind":"owner","choice":"calendar periods"}'`; `launch r1 a1 2 10 s p`; `note r1 D-06 2 '{"kind":"applied","choice":"fiscal","supersedes":"D-05"}'`; `settle r1 a1 5`; `accept r1 a1 2` exits 0 on base and HEAD. Oracle: spec step 2 ("Record each redirect with its expected revision and a fresh decision ID ... `supersedes`"; "A note preserves the current writer revision") and line 54. Needs a register row in the next sweep.
- **Low, pre-existing (from the T1-Q36 review):** `dev_route.apply_trial` checks only the newline digest, so a manual apply of a trial the observer applied before T1-Q36 is caught only by the "bounded canary is already active" check (`tools/dev_route.py` ~497-504).
- **Low (T1-Q35 adversary re-review):** no test that a decision with another `action` (e.g. cancel) still supersedes work, and no test for the `choice`-only half of the new rule; both mutants survive. The code fails closed.
- **Low (T1-Q30 review):** `rollback_route` accepts a blank reason while `owner_route` refuses one; no oracle names either.

## Evidence gaps

- No confirm round ran on the final tree, so the quality kind cannot be Clean.
- The six shards ran on `7aee67fe7`, one commit before the final tree; the last commit (T1-Q35 round 1) was covered by the section batches and gates re-run on `2133e63ab`.
- T1-Q29's 404 status and header values, and T1-Q30's blank-owner-reason refusal, are code-only expectations (no spec or ruling names them).
- Two probes (`Q1F3-settle-ignores-metered-requests`, `Q1F3-set-budget-lowers-project-cap`) still exit 1 after their fix. They now stop on the fix's uncaught refusal before the defect state. The failing-first tests are the proof.
- The Q2F3 test-strength probes exit 1 by design, because they run a fixed list of own tests. The mutation kills against the new test files are the proof.
- gitleaks is not installed, so it did not run.
- Four fast-suite tests fail only in this container: no IPv6, and running as root. They fail identically on the base. Not verified on a non-root, IPv6-capable host.
- The analyst browser and Impeccable checks were not run: the section has no analyst-visible change (no dashboard file changed).
- The GitHub reuse search does not apply: no new feature, tool or module was created; fixes and tests went inside existing code.

## Plain summary

The quality sweep of the development tools registered 40 problems, filling the register's cap after three rounds. After the owner raised the size cap to 1,200 lines on 3 Dec, every High and Medium row that was not an owner decision is fixed (12 rows):

- money and spend: settling could release held metered spend (T1-Q01); budgets could drop below committed spend (T1-Q02) or change only once (T1-Q03); the gateway's size limit skipped forwarded fields (T1-Q04);
- run control: an attempt launched before a pause and resume could never be integrated (T1-Q35); a canary with a failed or late attempt held forever instead of stopping (T1-Q37); the observer re-applied route evidence a person had already applied (T1-Q36);
- tests: five groups of guards no test covered now have tests that catch deliberate breaks (T1-Q26..Q30).

Every fix started with a failing test (or, for test-only rows, a mutation it now catches) and was reviewed; each review Medium was fixed in one round and re-reviewed clean. 23 Low/Info rows remain open, six owner decisions are listed above, and several further problems (two of them Medium, listed under "Found but not registered") could not be registered because of the row cap. Refactoring and optimization were not started.

Not verified: confirm round on the final tree; the six shards on the final commit (they ran one commit earlier); the 4 platform-only shard failures on a non-root IPv6 host; gitleaks (not installed); browser and Impeccable checks (no analyst-visible change); the coordinator's confidence-review, rewrite-tournament, /sweep and pre-merge review; the GitHub reuse search (no new module); per-step fix-phase times.
