# P05-owners-cp3-6 — swarm loop sweep report

Section `P05-owners-cp3-6`, base `930f567249b07567f03f48ef0c69762736ffe98c`, branch `claude/swarm-p05`.
Owned: `src/deploy_workflow/owners/{cp3,cp3c,cp3d,cp4,cp4c,cp5,cp6}.py`.
Recorded start: 2026-12-02T20:36:46Z (8-hour wall clock ends 2026-12-03T04:36:46Z).
Section controller model: Opus (checked with `get_session`; not Fable).

## Setup

- `pip install uv==0.12.5`: installed, but the image's `~/.local/bin/uv` (0.11.32) shadowed it on PATH;
  the 0.11.32 binary was renamed aside and linked to 0.12.5. `uv --version` = 0.12.5.
- `uv sync --locked --group dev --extra work-pc`: exit 0. `npm --prefix web ci`: exit 0.
- `git rev-parse HEAD` = base.

## Baseline (untouched base)

| Command | Exit | Result |
|---|---|---|
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" tests/test_cp4c_page_unit.py tests/test_owner_display_precision.py tests/test_cpos_launch.py tests/test_cp4_legal_threshold.py tests/test_cp3_ev_metric_unit.py` | 0 | 1339 passed, 1 skipped (historical verification, env var not set), 206.85 s |
| `uv run python tools/quality_gate.py --checks code --base 930f567…` | 0 | 0 findings, 0 changed files |
| `uv run python tools/quality_gate.py --checks imports` | 0 | 0 findings |

No baseline reds; nothing registered from the baseline. Note: the section tests take ~207 s of the 300 s budget.

## Decisions and plan notes

- D-P05-01 (reversible, applied): the leases and `cases/*-owner/expected.json` cited by the module docstrings are absent from the
  repo and history, so they are not oracles. METHODOLOGY-REVIEW.md (an oracle) selects the method texts under
  `docs/reuse/selected-methods/skills/`; their prose and schema files are used as oracles (`METHODOLOGY-REVIEW-selected:`), their
  scripts are not.
- `/advisor` (mx-advisor) critiqued the plan once before dispatch; amendments adopted: figure-changing fixes need a documented
  oracle plus mx-adversary, else `decision`; mx-adversary for any change inside cp3c/cp3d/cp4c computation paths; byte-identical
  view/handoff output for refactoring and optimization commits; round sizes quality 4/3/4/3 and refactoring 4/2/4/2 (forced by
  the no-consecutive-repeat rule), CONFIRM inside the 4-round cap; per-kind budgets (quality <= 22 rows, until 00:40Z;
  refactoring <= 12 rows, until 02:40Z; optimization <= 6 rows, until 03:35Z; final tree after); the section suite is run as two
  invocations (`test_cpos_launch.py` alone, then the rest) only while no agent runs.
- GitHub reuse search: not applicable (the sweep adds no feature, tool or module; only tests and fixes).

## Quality

- Answer key built by one mx-feature, checked by a fresh mx-precise (verdict FIX-FIRST: overstated citations, N/A rows without
  reasons, register sets contradicting the selected method), corrected, frozen in this commit: 57 features, 5 exclusions,
  515 test rows (313 unrun, 185 N/A with reasons, 17 platform-only); unmapped entry points 0.
- D-P05-02 (reversible, applied): quality stops FIND after round 3. Rounds 1-3 each produced new valid rows; the register
  holds 19 rows before round 3's validation, and a fourth round would put the shared 40-row cap (a stop for all kinds) at
  risk. Quality is therefore reported Blocked (row budget: its share of the 40-row cap) and, as at the round cap, only the
  validated High and Medium rows are fixed; Low and Info rows are `deferred`.

### Quality: stop state Blocked (row budget, D-P05-02)

- Rounds: 3 FIND rounds (4 / 3 / 4 finders; round 2 forced to K=3), 3 validators. All 7 lenses ran. Every round produced new
  valid rows, so the kind cannot be Clean; no CONFIRM round was run (it would sit outside the row budget).
- Counts: 37 candidates returned -> 31 register rows (P05-Q01..Q31 incl. Q01X). Valid owned: 24 (6 Medium, 17 Low, 1 Info);
  cross-section 2 (Q01X business_context, Q31 pins); needs-decision 5 (Q07, Q09, Q10, Q29, Q30); not-a-defect 1 (Q11);
  duplicates merged at dedupe or validation 11 (incl. J2 -> Q08). New this kind: 31 rows. Fixed: 6 (all Medium: Q12, Q19,
  Q20, Q21, Q24, Q28). Deferred: 18 Low/Info (D-P05-02). Open High or Medium: 0.
- Unmapped entry points: 0 (answer key, checked by mx-precise before freeze).
- Fix rounds: Q21 and Q28 were reopened once (Medium, by the reviewers) and closed in round 2. No row reached round 3.
- KIND_START 4b19830526e02c73bbe1356c36a07ae4ccc8f7f1; quality diff 676 lines (cap 800).
- REGRESS on b4632125a (all commands run with no agent active):

| Command | Exit | Result |
|---|---|---|
| all 42 probes (`regress-probes-quality.txt`) | see file | fixed rows Q12/Q19/Q20/Q21 exit 0; Q24/Q28 exit 1 only at Q12's unit refusal (fixture facts unstamped; stamped copy exits 0, per mx-adversary); the six q2-test pin probes still exit 0 (no money-path change); deferred/decision probes still exit 1 |
| `pytest ... tests/test_cpos_launch.py` | 0 | 1140 passed, 1 skipped, 182.9 s |
| `pytest ...` four importer files + test_method_scripts_cp3d + four `test_sweep_p05_*` | 0 | 239 passed |
| `quality_gate.py --checks code --base 930f567…` | 0 | 0 findings, 8 files, 945 lines in scope |
| `quality_gate.py --checks imports` | 0 | 0 findings |
| `pytest tests/test_repo_rules.py` | 0 | 33 passed |
| `git diff BASE...HEAD -- docs/reuse .importlinter tests/known-failures.txt pyproject.toml uv.lock web/package-lock.json` | — | empty |

- Probe evidence note: Q12's strict refusal makes the Q05, Q24, Q28, Q29 and Q30 probes (hand-built CP-1 facts without
  currency/scale) stop at the unit refusal at HEAD. Their recorded hashes are from the trees in the register; the probes
  are frozen and were not edited.
- Display-affecting: Q21 (every cp3c MILLIONS cell and the T3D.9 trace now written with two places, "100" -> "100.00",
  0.425 -> "0.43"); browser/Impeccable evidence and a VERIFICATION.md fidelity entry are pending (coordinator, at merge).
- Owner dispositions requested: Q12 (refusal on a figure path: a CP-1/CP-2G amount not in run currency millions is now
  refused instead of composed), Q21 (number of written places for cp3c money), Q24 (period label on a copied figure).
  Decisions: D-P05-Q07, Q09, Q10, Q29, Q30; Q28 follow-ons (same statement on two locators; aggregate plus component).
- Cross-section for the coordinator: Q01X `src/deploy_vii/business_context.py:496` phrase guard whitespace; Q31
  `src/deploy_workflow/owners/pins.py:519` dash look-alikes. Shared helpers this section reads (not edited): blank, cp1a,
  cp2d, cp2g, period_basis, pins, owner_workflow, prompts/compose.
- Ledger lines:
  - P05-Q19 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
  - P05-Q20 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
  - P05-Q21 agent=mx-feature fix-rounds=2 gates-first-pass=n
  - P05-Q24 agent=mx-feature fix-rounds=1 gates-first-pass=y
  - P05-Q12 agent=mx-feature fix-rounds=1 gates-first-pass=y
  - P05-Q28 agent=mx-feature fix-rounds=2 gates-first-pass=y

## Refactoring

- KIND_START 121eebe8378fe41afa49de4a90b63e5912c33a82. Before-measurements on the owned files: ruff gate 45 findings
  (`uv run ruff check --config tools/ruff-gate.toml <owned>`; 29 E501, 11 PLR0913, 2 PLR0912, 2 PLR0915, 1 PLR0911; corrected from
  46 at 22:05Z: owned files, pyproject.toml and the gate config are identical between KIND_START and HEAD, and two validators
  and the controller each measured 45, so 46 was a recording error); jscpd 6 exact clones, 62 lines, 0.63% (threshold 3%);
  `quality_gate.py --checks imports` 0 findings.
- Rounds (rounds.md): round 1 (Ledger reconciliation, Defects, Duplicated truth, Dead and unreachable) and round 2 (Complexity,
  Boundaries). 6 candidates -> 5 valid root causes registered as 4 rows (R01-R04; the owned-only part of RB1 merged into
  R01), 2 invalid (RD1 duplication 0.63% < 3% target and unifying `_rows` would change refusal text; RB1 private-name imports:
  no project-tool measurement, not a contract target; its deploy_vii/pins parts would be cross-section). Counts: valid 5,
  new rows 4, fixed 2.
- FIX (all Low, run in parallel on disjoint files, each pin test committed before the product edit):
  - P05-R03 cp3c `submission_issues` -> `_path_issues` (pin de62a5a79, fix 32d67d378). After: PLR0912 gone.
  - P05-R04 cp3d `_observation_level` -> `_source_gate`/`_text_gate` (pin 1eea3b22a, fix a4ac89ef3). After: PLR0911 gone.
  - mx-precise review (both accept): old/new harness over 1,000 generated inputs byte-identical (`cmp` exit 0); pins pass on
    both trees; structure tests fail before and pass after; 522 consumer tests passed. Low notes only (Q-R04-1: two
    multi-fault pin cases stop at quote-not-found, so the leading-zero-before-label order is not pinned by any test;
    R03 test helper `_path(**extra)` ignores a mistyped keyword).
  - P05-R02 cp4c `_fulcrum_and_totals`/`_allocation` split (pin a767a461f, fix 2c3695c0d): byte-identical on two scenarios
    (cells and full result sha256 equal at both commits), probes exit 0, gate exit 0, 230 consumer tests passed. The size
    rule then measured the kind diff from KIND_START at 2,037 lines (cap 800; the pin test alone was 1,196 lines), so both
    commits were reverted (71ee76db9; tree equal to 32d67d378) and the kind is Blocked (PR size). The R02 brief did not
    state the size cap or a test-length budget: a controller brief gap. No mx-adversary review ran because the change was
    reverted. R01 (dead members) was not attempted.
- After-measurements on 71ee76db9: ruff gate 43 findings (29 E501, 11 PLR0913, 2 PLR0915, 1 PLR0912; the two removed
  findings are R03's PLR0912 and R04's PLR0911); jscpd unchanged (no clone touched); imports 0 findings. Kind diff from
  KIND_START: 494 lines (cp3c 55, cp3d 40, tests 399).
- REGRESS on 71ee76db9 (no agent active): `tests/test_cpos_launch.py` exit 0 (1140 passed, 1 skipped, 204.6 s); the other
  section files + `tests/test_sweep_p05_*.py` + `tests/test_method_scripts_cp3d.py` exit 0 (266 passed);
  `quality_gate.py --checks code --base BASE` 0 findings in 10 files; `--checks imports` 0 findings; `tests/test_repo_rules.py`
  33 passed; all 48 probes run, every quality probe exit unchanged from the quality REGRESS (`regress-probes-refactoring.txt`).
- CONFIRM round not run: the kind stopped on the size rule.
- Kind stop state: **Blocked (PR size)**. Rows: R03, R04 fixed; R02 deferred (reverted, before = after); R01 deferred (not
  attempted). Every row is final with before and after measurements.
- Ledger lines:
  - P05-R02 agent=mx-feature fix-rounds=1 gates-first-pass=y (reverted: PR size)
  - P05-R03 agent=mx-feature fix-rounds=1 gates-first-pass=y
  - P05-R04 agent=mx-feature fix-rounds=1 gates-first-pass=n

### Refactoring follow-up under the 1,200-line ruling (owner, 2026-12-03)

The coordinator relayed an owner ruling: the per-kind cap is now 1,200 changed lines. Under it, the rows the old cap held
back were fixed. No new FIND round ran in the stopped kind.

- **P05-R01 (Low), dead members.**
  - **First attempt (4357a69eb).** It removed all five members: outputs byte-identical, mx-precise accepted. The
    refactoring REGRESS then showed that frozen register reproducers read three of them:
    - `RUN/probes/q2-test-cp3c-compose.probe` (the P05-Q18 test-strength evidence) reads `Refinancing.base_resources` and
      `.total_principal`. It went from exit 0 to exit 1 with AttributeError.
    - `RUN/probes/q3-host-cp4c-multiple-zero.probe` (P05-Q29) reads `RestructuringResult.enterprise_values`.

    The dead-code search had covered src, tests, tools, proof and web/src, but not the RUN probes. The commit was reverted
    (7768a2bf5).
  - **Narrowed redo (963bfa346, mx-scaffold).** It removes only cp3d `_Composer.terms_refs` and the dead cp3d `_normalised`
    re-export, and corrects one cp4c comment. The cp3c and cp4c members stay, because register evidence reads them.
  - **Review.** mx-precise accepted it. cp3d outputs are byte-identical (sha ffba44e4…), all 48 probes give the same exit
    codes at the parent and the fix, and the new test fails on the parent and passes on the fix.
  - **Probe defect.** `r1-dead-dead-code.probe` checks for readers, not definitions, so it exits 1 after any correct
    removal. It is frozen and was not edited.
- **P05-R02 (Low), cp4c composer split, redone.**
  - Pin 22149ce5d is 201 lines; the reverted pin was 1,144. Fix 3e06bbc30 re-applies the reverted split.
  - Byte identity: cells sha is equal at the pin and the fix.
  - mx-precise accepted it: 1,854 differential cases byte-identical.
  - mx-adversary accepted it on the money path: 1,026 cases, including forced fulcrum-disagreement, missing-share and
    conservation raises. It raised two Low findings:
    - An empty valuation list no longer raises IndexError. The schema enforces `min_length=3`, so this is only reachable
      with `model_copy`.
    - The structure test ignores ruff's return code.
- **After-measurements on 963bfa346:**
  - ruff gate on the owned files: 40 findings (29 E501, 11 PLR0913). No PLR0911, PLR0912 or PLR0915 remains; there were 5
    at KIND_START.
  - jscpd unchanged: 6 clones, 0.63%.
  - imports: 0 findings.
  - Kind diff from KIND_START: 1,060 lines (cap 1,200).
- **REGRESS on 963bfa346 (no agent active):**

  | Check | Exit | Result |
  |---|---|---|
  | `tests/test_cpos_launch.py` | 0 | 1140 passed, 1 skipped, 218.8 s |
  | Other section files + `tests/test_sweep_p05_*.py` + `tests/test_method_scripts_cp3d.py` | 0 | 271 passed |
  | `--checks code --base BASE` | 0 | 0 findings in 12 files |
  | `--checks imports` | 0 | 0 findings |
  | `--checks security` | 0 | 0 findings |
  | `tests/test_repo_rules.py` | 0 | 33 passed |
  | All 48 probes | — | see `regress-probes-refactoring.txt` |

  Probe results: every quality probe has the same exit code as at the quality REGRESS; `r2-cx-*` exit 0; `r1-dead`
  exits 1 (probe defect); `r1-dup` and `r2-bound` exit 1 (invalid candidates).
- **Kind stop state, restated: Blocked (PR size).**
  - The kind stopped on the 800-line rule before any CONFIRM round.
  - Under the 1,200-line ruling, every registered row is now final: R01 fixed (narrowed), R02, R03 and R04 fixed.
  - No CONFIRM round has run, so the kind is not Clean.
  - No High or Medium is open.
- **Ledger lines (refactoring, final):**
  - P05-R01 agent=mx-scaffold fix-rounds=2 gates-first-pass=y (first attempt mx-feature 4357a69eb, reverted)
  - P05-R02 agent=mx-feature fix-rounds=2 gates-first-pass=y (first attempt reverted for size)
  - P05-R03 agent=mx-feature fix-rounds=1 gates-first-pass=y
  - P05-R04 agent=mx-feature fix-rounds=1 gates-first-pass=n

## Optimization

- KIND_START e6a3ce768 (final refactored tree; earlier baselines void). Row budget: 4 rows left under the 40 cap.
- Round 1 ran all four lenses in sequence (one finder measuring at a time, nothing else running): 0 candidates above the
  floor, so the loop broke (every lens run, 0 new). No validator ran because there was no reproducer to rerun; no row was
  registered, no fix made, no guard test needed.
  - Test critical path (o1-crit): the five section files took 202 s (1339 passed, 1 skipped); the 25 slowest tests
    (1.7-3.4 s) are all in `tests/test_cpos_launch.py`. cProfile of two of the slowest shows owned-code tottime and cumtime
    of 0: time sits in `redact._spans`, fsync, regex compile, pydantic and `method_specs` (outside OWNED). Best possible
    owned gain is under the 15% threshold.
  - Deterministic work counts (o1-work): below the floor: cp4c `_header` re-split (158 calls for 109 row checks, about 1.2 ms
    of a 1.84 s test; Impact 1, Risk 5, score 0.4); repeated `content_hash()` in the cp3c/cp3d report builders (not reached
    in-process; Confidence 1); `_parsed` double validation on the error path only. Large re.compile/re.sub counts come from
    shared helpers outside OWNED.
  - Offline latency (o1-lat): `cp4c.compute` median 5.0-5.3 ms (IQR 0.15-0.32 ms), `cp4c.content_issues` 0.69-0.74 ms,
    `cp3c.compute` 2.95 ms (IQR 0.50 ms) on minimal fixtures. A scratch trial skipping `model_copy` in `cp4c` `_Book.cells`
    (byte-identical output) gave 4.99 vs 4.76 ms then 4.99 vs 5.21 ms: no reproducible gain; lane not pursued.
  - Memory (o1-mem, tracemalloc): `cp4c.compute` retains about 464 KB (peak about 878 KB), 311 KiB of it from the
    `model_copy` at `_Book.cells`; this is the result's own cells, not a leak, and avoiding it needs a frozen-model change
    (Risk 5, Confidence 1, below floor). `cp3c.compute` retains 44.5-48.8 KB; `cp4c.context_block` 5.4 KB. No unbounded
    cache in any owned module.
- Kind stop state: **Clean** (every lens run, 0 new valid, no open High/Medium, no accepted row). Evidence gaps: cp3d and
  cp3/cp4/cp5/cp6 entry points, and every `view`/`view_body`/`report` path, were not timed or heap-measured (no in-process
  fixture built); measurements used minimal synthetic fixtures, not a production-size issuer pack.
- Ledger lines: none (no optimization fix).
- Note (2026-12-03): optimization was measured on e6a3ce768. The later refactoring fixes R01 and R02 (963bfa346) changed
  owned code after that measurement and were not re-measured, because the ruling allows no new FIND round in a stopped
  kind. Both are byte-identical helper extractions and deletions, so they are not expected to change the measurements;
  this is an evidence gap, not a measurement.

## Final tree

First run on e949e5226 (product tree as of 71ee76db9), sequentially, with no agent active (table below). After the
2026-12-03 ruling changed the tree (R01, R02), the final tree was re-run on 963bfa346: section tests exit 0 (1140 passed,
1 skipped; 271 passed), `--checks code`/`imports`/`security` exit 0 (0 findings), `tests/test_repo_rules.py` 33 passed,
forbidden-path diff empty, fast suite in 6 shards exit 0,1,1,0,1,1 (shard 0: 2605 passed; 1: 1 failed, 2691 passed;
2: 1 failed, 2697 passed; 3: 2616 passed; 4: 1 failed, 2632 passed; 5: 1 failed, 2771 passed), the same 4 platform-only
failures as below and no other.

First run (e949e5226):

| Command | Exit | Result |
|---|---|---|
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" tests/test_cpos_launch.py` | 0 | 1140 passed, 1 skipped, 202.6 s |
| same markers: `tests/test_cp4c_page_unit.py tests/test_owner_display_precision.py tests/test_cp4_legal_threshold.py tests/test_cp3_ev_metric_unit.py tests/test_sweep_p05_*.py` | 0 | 241 passed |
| `uv run python tools/quality_gate.py --checks code --base 930f567…` | 0 | 0 findings in 10 changed files, 1449 lines in scope |
| `uv run python tools/quality_gate.py --checks imports` | 0 | 0 findings |
| `uv run python tools/quality_gate.py --checks security` | 0 | 0 findings |
| `uv run pytest -q -p no:cacheprovider tests/test_repo_rules.py` | 0 | 33 passed |
| fast suite, 6 shards (`PYTEST_SHARD_INDEX=0..5 PYTEST_SHARD_TOTAL=6`, same markers, `tests proof/test_launcher.py`, the 2 ids in `tests/known-failures.txt` deselected) | 0,1,1,0,1,1 | shard 0: 2605 passed; 1: 1 failed, 2690 passed; 2: 1 failed, 2697 passed; 3: 2616 passed; 4: 1 failed, 2630 passed; 5: 1 failed, 2769 passed |
| `bash tools/gitleaks_tracked.sh` | — | not run: the `gitleaks` binary is not installed in the container |
| `git diff BASE...HEAD -- docs/reuse .importlinter tests/known-failures.txt pyproject.toml uv.lock web/package-lock.json` | — | empty |

The 4 shard failures are platform-only. Each also fails at BASE 930f567 (rerun on a detached worktree), and none of the
files they exercise changed on this branch:
- `tests/test_update_library.py::test_update_library_preserves_prior_refusal_when_staging_cleanup_fails` and
  `::test_remove_folder_handles_symlinks_files_and_propagates_errors`: the container runs as root (uid 0), so the
  permission-denied setups do not raise.
- `tests/test_http_base.py::test_ipv6_uncompressed_bind_accepts_canonical_host_header` and
  `::test_ipv6_server_serves_requests_and_keeps_class_address_family_af_inet`: `OSError: [Errno 97] Address family not
  supported by protocol` (no IPv6 in the container).

## Section result

| Kind | Stop state | Valid | New rows | Fixed | Deferred | Decision | Cross-section | Open High/Medium |
|---|---|---|---|---|---|---|---|---|
| quality | Blocked (row budget, D-P05-02) | 31 (24 owned + 2 cross-section + 5 decision) | 31 | 6 (all Medium) | 18 Low/Info | 5 | 2 | 0 |
| refactoring | Blocked (PR size; all rows final under the 2026-12-03 ruling, no CONFIRM round) | 5 root causes | 4 (R01-R04) | 4 (R01 narrowed, R02, R03, R04) | 0 | 0 | 0 (RB1's deploy_vii/pins parts noted below, not registered) | 0 |
| optimization | Clean | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

Register: 36 rows (cap 40). Diff since BASE (excluding RUN): owned code cp3c, cp3d, cp4 and cp4c, plus 8 new
`tests/test_sweep_p05_*.py` files.

Cross-section findings for the coordinator:
- Q01X: `src/deploy_vii/business_context.py:496`, phrase-guard whitespace.
- Q31: `src/deploy_workflow/owners/pins.py:519` `_normalised`, which does not fold dash look-alikes.
- Observation from refactoring RB1, not registered (no project-tool measurement): the owned files import private names
  from other modules:
  - `deploy_vii.cp3_relative_value._validate_step`, `cp5_integrity._validate_step` and `cp6_committee._validate_step`
  - `deploy_vii.live.submission._with_rules`
  - `pins._normalised` (used by cp4c)
  - the private module `deploy_vii.model._cells`
  Making these names public needs edits in those modules.
- Optimization observation, outside OWNED: the section's critical-path time sits in `redact._spans`, fsync, regex compile
  and pydantic.

Decisions for the owner:
- Disposition of Q12, Q21 and Q24.
- D-P05-Q07, Q09, Q10, Q29, Q30.
- The Q28 follow-ons.
- Q21 is display-affecting: it needs browser and Impeccable evidence and a VERIFICATION.md fidelity entry at merge.
- R01 and R02 were done under the 2026-12-03 ruling. Whether the cp3c/cp4c members kept by R01 (read only by register
  reproducers) should go once those rows close.

Evidence gaps:
- No CONFIRM round in any kind (row budget, PR size, or a Clean break).
- The leases and `expected.json` are absent (D-P05-01), so several pin literals are labelled characterisations of the
  pre-refactor output.
- Optimization did not measure cp3d, cp3/cp4/cp5/cp6 or the `view`/`report` paths, and used only minimal fixtures.
- The Q05/Q24/Q28/Q29/Q30 probes stop at Q12's unit refusal at HEAD.
- gitleaks did not run.
- The R02 brief stated no size cap: a controller gap that cost one reverted fix.

Ledger lines (all kinds):
- P05-Q19 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
- P05-Q20 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
- P05-Q21 agent=mx-feature fix-rounds=2 gates-first-pass=n
- P05-Q24 agent=mx-feature fix-rounds=1 gates-first-pass=y
- P05-Q12 agent=mx-feature fix-rounds=1 gates-first-pass=y
- P05-Q28 agent=mx-feature fix-rounds=2 gates-first-pass=y
- P05-R01 agent=mx-scaffold fix-rounds=2 gates-first-pass=y (first attempt mx-feature 4357a69eb, reverted)
- P05-R02 agent=mx-feature fix-rounds=2 gates-first-pass=y (first attempt reverted for size)
- P05-R03 agent=mx-feature fix-rounds=1 gates-first-pass=y
- P05-R04 agent=mx-feature fix-rounds=1 gates-first-pass=n

## Plain summary

This sweep covered the CP-3 to CP-6 owner modules.

Quality: six real defects were fixed, each starting from a test that failed for the reported cause.
- cp4c now refuses debt and EBITDA figures that are not in the run's currency millions, instead of mislabelling them.
- cp4c no longer counts the same statement line twice as two claims.
- cp4c labels a copied EBITDA decline with its true period.
- cp3c writes money with two decimal places, so 0.425 is no longer shown as "0".
- cp3d accepts third-party sources whose id contains a dot.
- cp4's same-definition check catches the "…thereto in the <Document>" wording.

Refactoring: three over-complex functions were split with identical outputs, two validators and the cp4c recovery
composer, and an unread cp3d property and re-export were removed. No complexity finding remains in the owned files. The
cp4c split was first reverted under the old 800-line cap and redone with a shorter test under the owner's 1,200-line
ruling. A wider dead-member removal was reverted because frozen register evidence reads those members.

Optimization: nothing was changed. These modules take about 0% of test time and a few milliseconds per run.

Nothing was merged, and no PR was opened.

Not verified:
- Not run in the cloud container (skills absent): confidence-review, rewrite-tournament and
  `/sweep refactoring discover changed-update`.
- Left to the coordinator at merge time: the mx-architect pre-merge review, `/code-review` and `/security-review`.
- Browser and Impeccable evidence for Q21.
- gitleaks (binary absent).
- Cloud loading of `.claude/commands/`.
- The weekly full suite, including slow, live and browser tests.
- The GitHub reuse search (no new feature, tool or module).
- Retained real issuer runs; all evidence is synthetic or fixture-scoped.
