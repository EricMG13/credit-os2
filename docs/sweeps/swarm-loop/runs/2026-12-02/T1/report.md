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

## Stop state per kind

| kind | stop state | KIND_START | size (changed lines, RUN and lockfiles excluded) |
|---|---|---|---|
| quality | **Blocked (row cap)**: the register reached 40 rows after round 3. Also blocked for size: 787 of 800 lines used, with 5 Medium rows still open | `930f567249b07567f03f48ef0c69762736ffe98c` | 787 / 800 |
| refactoring | **Not started**: the brief says a row cap stops later kinds | n/a | 0 |
| optimization | **Not started**: same cause | n/a | 0 |

## Counts (quality)

- Rounds run: 3 of 4 (round 4 not run because of the row cap).
- Valid: 16 + 18 + 6 = 40; all new. Needs-decision: 2 + 0 + 4 (Q3-E6 folded into T1-Q17). Rows: 18 + 13 (test-strength gaps grouped by module) + 9 = 40 (T1-Q01..Q40).
- Invalid: 4 + 1 + 0 (plus the partial-output part of Q3-E4). Duplicates: 3 + 0 + 1. Cross-section: 0.
- Severity (validator's): High 4, Medium 10, Low 20, Info 6.
- Fixed: 7 rows (T1-Q01, Q02, Q03, Q04 product fixes; T1-Q26, Q27, Q28 test-only). All 4 High rows are fixed.
- Open: 28 rows. Medium open: T1-Q29, Q30, Q35, Q36, Q37. Low/Info: the rest, kept open because the size budget is spent.
- Decision: 5 rows (T1-Q17, Q18, Q38, Q39, Q40), plus the no-exit decision recorded on T1-Q01.
- Entry points: every entry point in the brief maps to a feature row or a written exclusion in `features.csv` (53 feature rows). A confirm round, which would recheck this, was not run.

## Gates on the final tree (HEAD `f8f715504`)

| Command | Exit | Result |
|---|---|---|
| section tests, batch 1 (`tests/test_dev_{claude_activity,dashboard,dispatch,ledger}.py` + `tests/test_sweep_t1_*.py`) | 0 | 99 passed |
| section tests, batch 2 (`tests/test_dev_{meter,meter_gateway,observe,route}.py`) | 0 | 107 passed |
| `uv run python tools/quality_gate.py --checks code --base 930f5672…` | 0 | 0 findings |
| `uv run python tools/quality_gate.py --checks imports` | 0 | 0 findings |
| `uv run pytest -q -p no:cacheprovider tests/test_repo_rules.py` | 0 | 33 passed |
| `uv run python tools/quality_gate.py --checks security` | 0 | 0 findings |
| `bash tools/gitleaks_tracked.sh` | 127 | gitleaks is not installed in this image: not run |
| `git diff BASE...HEAD -- docs/reuse .importlinter tests/known-failures.txt pyproject.toml uv.lock web/package-lock.json` | 0 | empty |
| size check `git diff --numstat KIND_START...HEAD …` | 0 | 787 ≤ 800 |
| fast suite shard 0 (`PYTEST_SHARD_INDEX=0 PYTEST_SHARD_TOTAL=6 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" tests proof/test_launcher.py`, known-failures deselected) | 0 | 2611 passed, 1 skipped |
| shard 1 | 1 | 2686 passed, 4 skipped, 1 failed: `tests/test_update_library.py::test_update_library_preserves_prior_refusal_when_staging_cleanup_fails` |
| shard 2 | 1 | 2696 passed, 3 skipped, 1 failed: `tests/test_http_base.py::test_ipv6_uncompressed_bind_accepts_canonical_host_header` |
| shard 3 | 0 | 2613 passed, 2 skipped |
| shard 4 | 1 | 2635 passed, 4 skipped, 1 failed: `tests/test_update_library.py::test_remove_folder_handles_symlinks_files_and_propagates_errors` |
| shard 5 | 1 | 2774 passed, 1 failed: `tests/test_http_base.py::test_ipv6_server_serves_requests_and_keeps_class_address_family_af_inet` |

The four shard failures are platform-only. Each fails the same way on the untouched base (`930f5672…`, run in a detached worktree). They are outside T1's files, and none imports a module T1 changed:

- **The two `test_http_base` IPv6 tests:** `OSError: [Errno 97] Address family not supported by protocol`. The container has no IPv6.
- **The two `test_update_library` tests:** they rely on `chmod 0o555` blocking removal, which does not hold for the container's root user (uid 0). One expects a logged warning that never appears; the other expects an `OSError` that is never raised.

None of the four is in `tests/known-failures.txt`. They are reported here, not added to that file.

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

## Ledger lines

```
T1-Q01 agent=mx-feature fix-rounds=0 gates-first-pass=y
T1-Q02 agent=mx-feature fix-rounds=0 gates-first-pass=y
T1-Q03 agent=mx-feature fix-rounds=0 gates-first-pass=y
T1-Q04 agent=mx-feature fix-rounds=0 gates-first-pass=y
T1-Q26 agent=mx-feature fix-rounds=0 gates-first-pass=y
T1-Q27 agent=mx-feature fix-rounds=0 gates-first-pass=n
T1-Q28 agent=mx-feature fix-rounds=0 gates-first-pass=y
```

T1-Q27 failed the combined-tree section tests once: after T1-Q04 its framing test still assumed the old billable subset. An mx-feature integration repair re-derived the boundary from the forwarded body (dc763512a). The review Lows on T1-Q01, Q02 and Q03 were fixed by one mx-scaffold run and did not count as fix rounds.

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

## Evidence gaps

- No confirm round ran on the final tree, so the quality kind cannot be Clean.
- Two probes (`Q1F3-settle-ignores-metered-requests`, `Q1F3-set-budget-lowers-project-cap`) still exit 1 after their fix. They now stop on the fix's uncaught refusal before the defect state. The failing-first tests are the proof.
- The Q2F3 test-strength probes exit 1 by design, because they run a fixed list of own tests. The mutation kills against the new test files are the proof.
- gitleaks is not installed, so it did not run.
- Four fast-suite tests fail only in this container: no IPv6, and running as root. They fail identically on the base. Not verified on a non-root, IPv6-capable host.
- The analyst browser and Impeccable checks were not run: the section has no analyst-visible change (no dashboard file changed).
- The GitHub reuse search does not apply: no new feature, tool or module was created; fixes and tests went inside existing code.

## Plain summary

The quality sweep of the development tools found 40 problems, which filled the register's cap after three rounds. It fixed the four most serious:

- **T1-Q01:** settling a run could release money held for metered requests that were not yet accounted for.
- **T1-Q02:** a budget could be lowered below what was already committed.
- **T1-Q03:** a budget or deadline could not be changed twice.
- **T1-Q04:** the gateway's size limit ignored some forwarded fields.

It also added tests for three groups of guards that no test had covered (T1-Q26..Q28). Every change was reviewed with no serious finding.

Five medium-severity problems remain open because the size budget ran out:

- **T1-Q29:** the dashboard handler is untested.
- **T1-Q30:** the route-gate thresholds are untested.
- **T1-Q35:** pause then resume strands an attempt.
- **T1-Q36:** an export digest mismatch causes evidence to be re-applied.
- **T1-Q37:** a failed canary holds instead of stopping.

Six owner decisions are listed above. Refactoring and optimization were not started, because the row cap stops later kinds.

Not verified: confirm round on the final tree; the 4 platform-only shard failures on a non-root IPv6 host; gitleaks (not installed); browser and Impeccable checks (no analyst-visible change); the coordinator's confidence-review, rewrite-tournament, /sweep and pre-merge review; the GitHub reuse search (no new module); per-step fix-phase times.
