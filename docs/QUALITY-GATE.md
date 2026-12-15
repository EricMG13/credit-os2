# Quality gate for changed code

`tools/quality_gate.py` holds new and changed Python code to a readability,
maintainability, complexity and typing standard without requiring a rewrite of the
existing code. It runs on pull requests (`.github/workflows/checks.yml`), by hand
("Run workflow": off a PR it checks the last commit, `HEAD~1`), and in a cloud sub-session or
Codespace (never on the owner's Mac; [ruling](rulings/2026-12-15-nothing-heavy-runs-locally.md)):

```bash
uv run python tools/quality_gate.py            # compares with origin/main
uv run python tools/quality_gate.py --base main --json
uv run python tools/quality_gate.py --checks code      # or imports; all is the default
uv run python tools/quality_gate.py --checks security  # whole tree; network; not in all
```

## Scope: changed code, not changed files

The gate diffs the working tree against `--base`. In scope are every changed line and
the whole body of every function (decorators included) that a changed line falls in.
A new file is in scope whole. A moved file (git `diff -B -M`: a rename, or a copy whose old
name now holds something else, such as an alias) is compared with the file it was moved from, so
moving legacy code does not put all of it in scope; a plain copy is new code. Findings outside
that scope are dropped, so a one-line
edit in a 60-branch legacy function reports the function's complexity, while an edit
elsewhere in the same file does not. Standard library only (`ast`, `subprocess`,
`git diff -U0`); the checkers are the dev dependencies the repo already pins.
Lines moved verbatim out of another file into a new file are not changed lines either: a run
of at least three lines that stands, line for line and in order, among the consecutive lines
another file lost. Splitting a file therefore brings only the new files' imports and any edited
function into scope; an edit inside a moved function still brings that whole function in, and the
same text pasted into a file that already existed is an edit of that file. Code that only moved
(by either rule) is still checked for names that no longer resolve (ruff's `F` rules), because a
move can break code without changing a line of it.

## Checks and thresholds

| Check | Threshold | Source of the threshold |
|---|---|---|
| `ruff check` with `tools/ruff-gate.toml` | the repo's rule set plus E501 (100 columns), C901, PLR0911, PLR0912, PLR0913, PLR0915 | repo `pyproject.toml`; pylint design limits at ruff's defaults (returns 6, branches 12, arguments 5, statements 50) |
| McCabe complexity (C901) | 15 | pydantic-ai (`mccabe max-complexity = 15`); ruff's default 10 is exceeded by 180 existing functions, Home Assistant uses 25 |
| `ruff format` | no change in scope | repo formatter settings |
| `mypy` | strict, errors in scope; `tests/` excluded | repo `[tool.mypy] strict = true`; tests are typed by convention only |

Comparable projects read for the thresholds: pydantic-ai (C90 at 15, mypy and pyright
strict), Home Assistant (PL and C selected, complexity 25, PLR09xx ignored), OpenBB
(PLR selected, max-args 8, max-branches 26, max-returns 9), LangChain core (`ALL`
minus C90 and PLR09), Code Climate defaults (complexity 5, 25-line methods, 4 arguments),
SonarQube S3776 cognitive complexity 15.

## Import direction (whole tree)

A second step runs `lint-imports` (import-linter, a dev dependency) on the contracts in
`.importlinter`. Import direction is a property of the whole tree, so this step is not limited
to the changed code; it reports one finding per broken contract, with lint-imports' report of the
offending import chains. Every import counts: module level, inside a function and under
`TYPE_CHECKING`. In CI it is its own step of the `changed-code` job.

- `deploy_vii`, the engine, imports neither `deploy_workflow` nor `credit_os` (no exceptions).
  A module the engine needs moves down into `deploy_vii`; its old `deploy_workflow` name stays as
  an alias of the moved module, so existing imports and monkeypatches keep working.
- `deploy_workflow` is layered, top to bottom: services (`run_start`, `inbox`, `signal`);
  orchestration (`owners.cpos_launch`, `owners.cpos`);
  delivery (library index, changes, Markdown and handoff delivery, rendering, `owners.cpos_cp1_check`);
  analytical (`owner_workflow`, `earnings*`, `financial_workflow`, the module owners, and the
  runtime they share in one import cycle: `host`, `workflow`, `model`, `prompts`, `research`,
  `tools`, `run_inputs`, `run_events`); engine (context, platform, text, series and period helpers,
  `owners.pins`). The layers come from the import graph, not from a target design.
- The contract is exhaustive: a new module of `deploy_workflow` or of `deploy_workflow.owners`
  fails until it is listed in a layer (for owners, in both contracts;
  `tests/test_quality_gate.py` checks that they agree).
- Ignored imports are debt. Each is listed in `.importlinter` with what would remove it; the list
  may only shrink.
- Not covered: the declared run-time cycle between `deploy_workflow` and the issuer library.

## Security (whole tree, on request and in CI)

`uv run python tools/quality_gate.py --checks security` runs three tools over the whole tree.
It reads live advisory data, so it needs network and npm, and `all` (`code` plus `imports`)
does not include it. In CI it is the `security` job ("bandit (floor, ratchet), pip-audit and
npm audit") of `checks.yml`. Exit 1 when a finding remains, 2 when a tool is missing, a report
cannot be read or a tool exits with a code it does not document. Rationale:
`docs/rulings/2026-12-01-security-gates.md`.

- **bandit** scans the tracked Python files under `src`, `react_frontend`, `apps` and `tools`,
  passed as an explicit list from `git ls-files` so a stray file is not scanned (bandit prefixes
  `./` to such paths; the gate normalises them once). `python -P -m bandit -q -f json -o <file>`
  exits 0 or 1 with a report; any other code, or any stderr, is exit 2 (a crashing plugin only
  logs there). `-P` (also on pip-audit and the preflight) keeps a repo-root `bandit/` package from
  shadowing the tool.
- **pip-audit** runs `--strict --disable-pip --require-hashes` over
  `uv export --locked --all-extras --all-groups --no-emit-project`. pip-audit skips a requirement
  whose environment marker is false on the runner (the Windows-only `colorama` was never audited),
  so the gate strips each requirement's `; <marker>` first and keeps the hashes.
- **npm audit** is `npm --prefix web audit --omit=dev --offline=false --package-lock=true --json`
  over `web/package-lock.json`; no `npm ci` is needed. `--offline=false` overrides `offline` set in
  the environment or an `.npmrc`, under which npm sends no request and reports nothing;
  `--package-lock=true` reads the lockfile even when an `.npmrc` or the environment sets
  `package-lock=false`.

Floors, so that an empty scan cannot pass (caos-databricks once had a bandit/interpreter
mismatch that skipped every file and exited 0):

- bandit's scanned set equals the tracked targets, and its `errors` list is empty;
- pip-audit's audited (name, version) set equals the export's;
- the test IDs bandit loads (`python -P -m bandit --help`) equal `tests` in the baseline, so a
  plugin that fails to load is a `FLOOR` finding naming it;
- every `PINS` entry of `apps/issuer-library/packaging/runtime.py` (read with `ast.literal_eval`,
  never imported; missing or unreadable is exit 2) is in the export, so the packaged runtime's
  wheels are audited; a stale pin is a `FLOOR` finding;
- npm audits at least one production dependency: the lockfile's non-root, non-`dev` entries
  (`web/package-lock.json`) number at least 1 and equal npm's `total` minus its `dev` count (neither counts the root; npm's
  `prod` leaves out optional and peer packages, which `--omit=dev` still audits), else `FLOOR`.

Count baseline and ratchet: `tools/bandit-baseline.json` holds, per file and test id, the number
of findings accepted today, the loaded `tests`, and the `nosec` and `skipped_tests` totals (a blanket `# nosec` and a
test-scoped `# nosec B101` respectively). A count above the baseline is a new finding. A count
below it is stale and also fails, so the baseline only tightens. Regenerate with
`uv run python tools/quality_gate.py --write-bandit-baseline`, which refuses to write while a
target is unscanned, bandit scans a file that is not a tracked target (a `FLOOR`), or bandit
reports an error. It records the test IDs bandit loads as it finds
them, so the loaded-tests floor cannot stop it: check the `tests` line of the diff, where a
missing ID is a plugin that failed to load. The file must be exactly the regenerated text (no duplicate key, no hand layout), or
the gate exits 2. A raised count is justified in the PR description, as a `noqa` is. Suppression
totals may only fall.

The ratchet's blind spot: it counts, so it cannot see one finding swapped for another of the
same test in the same file. Review the diff, not the count.

A new advisory against a locked package fails every open PR until its pin is bumped to the fixed
version (one small PR; there is no ignore list). A registry outage shows as exit 2: re-run.

Known limits:

- `optional=false` in an `.npmrc` drops optional packages from what npm audits, as it drops them
  from `npm ci` (documented, not closed).
- pip-audit and npm audit trust the endpoints the local configuration names (`PIP_AUDIT_*`,
  the npm registry); a mirror that answers with nothing passes. pip-audit also reuses PyPI
  answers cached up to 900 s (`cache-control: max-age=900`).
- The pip-audit floor compares the audit with `uv export`, not with `uv.lock` itself. The bandit
  target list uses git's glob pathspec, which `GIT_LITERAL_PATHSPECS` in the environment would
  change (environment only; parked).
- `main` has no branch protection, so the `security` job is advisory until the owner makes it a
  required check.
- Not scanned: Python outside `src`, `react_frontend`, `apps` and `tools` (`proof/*.py`, the
  hook scripts in `.agents/hooks` and `.claude/hooks`, `conftest.py`, `tests`, `docs`, and the
  web fixture builder `web/src/pages/connected/report/leads/fixtures/build_fixtures.py`).

## Baseline this gate does not try to clear

Measured in EricMG13/final-workflow, from which this repository's engine was copied.

Measured at `a313b50` on `src`, `apps` and `workflow.py`: 180 functions above
complexity 10 (62 above 15, 15 above 25); 160 with more than 5 arguments, 94 with
more than 12 branches, 56 with more than 50 statements, 33 with more than 6 returns;
356 lines over 100 columns; 46 files `ruff format` would change (27 of them in `src`);
mypy strict reports 33 errors in `src` and 110 with `apps/issuer-library/engine`.
That is why the gate is scoped to changed code. Reducing the baseline is separate work.

## Reading a report

```
src/x.py:120: ruff C901 `f` is too complex (17 > 15)
src/x.py:131: mypy return-value Incompatible return value type ...  [return-value]
src/x.py:140: format FMT ruff format would change
quality gate: 3 finding(s) in 2 changed file(s), 212 line(s) in scope
```

Exit 1 while findings remain, 2 when the gate itself could not run (unknown base ref,
tool missing). A `# noqa` or `# type: ignore[...]` with a reason is the escape hatch, and
the reviewer sees it in the diff.

## Targeted tests while working, and CI checks

While working in a cloud sub-session or Codespace (never on the owner's Mac; [ruling](rulings/2026-12-15-nothing-heavy-runs-locally.md)), run the targeted tests for what changed, each run within a few minutes
(`timeout 300`), for example:

```bash
uv run pytest tests/test_library_index.py tests/test_update_library.py tests/test_cpos_launch.py -q
npm --prefix web test
```

- `checks.yml` does not run the fast tests ([ruling](rulings/2026-12-15-fast-tests-outside-ci.md)), and the owner removed every pre-merge fast-test requirement ([no fast-test gate](rulings/2026-12-15-no-fast-test-gate.md)): a PR no longer needs a fast-test run on its head SHA before it merges, and its body records none. The on-demand `fast-tests.yml` workflow (`gh workflow run fast-tests.yml -f sha=<head sha>`, workflow_dispatch only, no secrets) and `tools/fast_tests.sh` stay available for on-demand cloud or Codespace runs, never on the owner's Mac ([ruling](rulings/2026-12-15-nothing-heavy-runs-locally.md)). They run the tests marked `not live and not browser and not slow` over `tests proof/test_launcher.py`, with `tests/known-failures.txt` deselected, the connected server's, the synthetic end-to-end run and Signal's included, in 10 parallel shards by default (`FAST_TESTS_SHARDS` overrides), needing `npm --prefix web ci` first.
- `checks.yml`, on every pull request and by hand: the changed-code gate and the import
  direction above. The connected
  application's gates from `web/package.json` run in `web-static` (lint, format, types, unused code,
  duplication, the build, the script tests), in `web-browser` (the browser proofs, one job each for
  Chrome and Edge, each building the application it proves) and in four parallel `web-tests`
  shards (the component tests). "connected application checks (lint, types, build, browser)"
  passes only when the static job and both browser jobs did. The `web` job, "connected application (lint, types, tests, build)",
  passes only when all of them did and the merged coverage meets the threshold. The pinned Fallow check verifies that
  the Coverage source is in its file list before running `dead-code --root web`.
  Its configuration keeps type exports used in their declaring file and accounts for `jscpd`'s
  direct invocation via `web/scripts/duplication.mjs`. `npm audit --omit=dev` runs in the
  `security` job (see Security); the browser file check runs in a cloud sub-session or Codespace (`npm --prefix web run gates`), never on the owner's Mac ([ruling](rulings/2026-12-15-nothing-heavy-runs-locally.md)).
- On a pull request, `tools/ci_scope.py` skips the web suite when every changed file is documentation; anything else or a rename runs it, as does the merge group or a manual run.
- On the owner's Mac nothing here runs ([ruling](rulings/2026-12-15-nothing-heavy-runs-locally.md)); every command in this file is for a cloud sub-session or Codespace.
- Recommended skips: once the `web` job has passed on your latest commit, do not repeat its
  steps. Run only `npm --prefix web run gates:local` (audit, then the browser file
  check, which builds first). While working, run only the affected test files. A cloud-worker pass never
  replaces a CI job.
- `weekly-tests.yml`, every Sunday at 01:00 UTC and by hand: the whole suite, slow files
  included, with the same markers and deselections and the web dependencies installed (as for the
  fast tests, for the Signal reader check). A failure there that is not in
  `tests/known-failures.txt` is new.
- `npm --prefix web run proof:connected` exercises the synthetic desktop workflow.
  Pass `-- --include-mobile` to include the narrower diagnostic checks. It drives Chrome and Edge;
  `CREDIT_OS_PROOF_BROWSER=chrome` or `msedge` names one, as each CI browser job does.
- Paid provider runs are never part of CI. They are an explicit command with a ruling
  (`docs/COPILOT.md`, `README.md`).
