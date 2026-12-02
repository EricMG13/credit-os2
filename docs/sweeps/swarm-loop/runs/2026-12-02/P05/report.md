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
  46 at 22:15Z: owned files, pyproject.toml and the gate config are identical between KIND_START and HEAD, and two validators
  and the controller each measured 45, so 46 was a recording error); jscpd 6 exact clones, 62 lines, 0.63% (threshold 3%);
  `quality_gate.py --checks imports` 0 findings.
