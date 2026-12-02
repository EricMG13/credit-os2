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
