# Security gates in CI: bandit, pip-audit, npm audit and SHA-pinned actions

by: coordinator
date: 2026-12-01

This is a decision record for new CI tools and a dependency bump. It carries no `lifts:` or
`configs:` line, and no provider was called in writing it.

## Basis

- The owner's global standard (`~/.claude/CLAUDE.md` §3, Security row) requires `bandit -r` with
  a scan floor, `pip-audit --strict` and `gitleaks` in CI.
- Gitleaks already runs (the `secrets` job). Bandit and pip-audit did not, and
  `npm audit --omit=dev` ran only locally.
- The scope was set by the requesting session's task, a user-requested, scoped change, and
  that task is its approval. The coordinator rules the open decisions here. Paid runs,
  credentials and merge stay with the owner.
- Pinning actions by commit is a supply-chain measure. In March 2026 the tags of
  `aquasecurity/trivy-action` were force-pushed to malicious commits, so every workflow that
  referenced the action by tag ran the attacker's code (CVE-2026-33634, GHSA-69fq-xp46-6x23,
  "Trivy ecosystem supply chain was briefly compromised", published 2026-03-24). A tag can
  move; a commit SHA cannot.

## Decision

### Actions are pinned by commit

- Every `uses:` in `.github/workflows/*.yml` is pinned to a full commit SHA, with the exact
  version as a comment: `uses: owner/repo@<40 hex> # vX.Y.Z`.
- The SHAs are the commits the major tags pointed to on 2026-12-01: `actions/checkout`
  v4.4.0, `astral-sh/setup-uv` v5.4.2, `actions/setup-node` v4.4.0, `actions/upload-artifact`
  v4.6.2, `actions/setup-python` v5.6.0. The pins change no behaviour.
- `tests/test_repo_rules.py` fails on any unpinned `uses:`. Local `./` actions and
  `docker://…@sha256:` images are exempt.

### A security check, run on request and in CI

`tools/quality_gate.py --checks security` runs on request and in a new `security` job in
`.github/workflows/checks.yml` on every pull request. It is not part of the default `all`
(`code` + `imports`, unchanged), because it reads the whole tree and needs network access and
npm. The completion command in AGENTS.md therefore works offline as before. The check has
three parts.

1. **bandit** scans the tracked Python files of `src`, `react_frontend`, `apps` and `tools`,
   passed as an explicit list from `git ls-files`. Paths are normalised once (bandit prefixes
   `./` to explicit arguments). It has three controls:
   - **Floor:** the files bandit reports equal the files passed to it, and its `errors` list
     is empty.
   - **Count ratchet** against `tools/bandit-baseline.json`, per file and test id. A rise is a
     new finding and fails. A fall fails as a stale baseline until the baseline is regenerated
     with `--write-bandit-baseline`, which refuses to write while the floor fails.
   - **Suppressions:** the same ratchet applies to the `nosec` and `skipped_tests` totals (a
     test-scoped `# nosec B101` is counted in `skipped_tests`). Suppressions may only fall.
   - **Known limit:** a count cannot see one finding swapped for another of the same test in
     the same file. Diff review covers that case.
2. **pip-audit** runs over `uv export --locked --all-extras --all-groups --no-emit-project`:
   - Each requirement's ` ; <marker>` is stripped first, with the hashes kept. Without that,
     pip-audit skips any requirement whose marker is false on the runner (measured: the
     Windows-only `colorama` was never audited).
   - It runs with `--strict --disable-pip --require-hashes`.
   - **Floor:** the audited (name, version) set must equal the export's set.
3. **`npm --prefix web audit --omit=dev`** reads `web/package-lock.json` without an install.
   **Floor:** at least one production dependency must be audited.

A missing tool, an unreadable report or an exit code outside a tool's documented set exits 2,
never 0.

### Dependencies

- `bandit==1.9.4` and `pip-audit==2.10.1` join the `dev` dependency group, exactly pinned and
  hashed in `uv.lock`, and are listed in the dev inventory of
  `docs/work-pc/WORK-PC-INIT-PROMPT.md`.
- They bring about 35 transitive packages into the dev group, never the runtime. The work PC's
  `uv sync --locked` installs them, so a restricted network there must allow them.
- `pypdf` moves from 6.21.2 to 6.21.4, in `pyproject.toml` and in the packaged issuer-library
  engine's `PINS` (`apps/issuer-library/packaging/runtime.py`). This amends only the version in
  `docs/rulings/2026-11-29-work-pc-pdf-stack.md`. pypdf keeps its role there as the fallback
  and cover/preparation extractor.

## Options considered

1. **bandit's own `-b` baseline, or a count baseline (chosen).**
   - bandit 1.9.4 compares results with the baseline by list membership. `Issue.__eq__`
     ignores line numbers, so a second identical issue in a file that already has one passes
     unnoticed.
   - A load error falls back to an empty baseline with a warning.
   - The baseline must be a full JSON report of thousands of lines.
   - The count baseline is about one line per file with findings, catches the second
     identical issue, and makes any fall a required regeneration, so the ratchet only tightens.
2. **dev group, or `uvx`/`pipx` at run time (dev group chosen).** The dev group puts both
   tools and their dependencies in `uv.lock` with hashes. CI's `uv sync --locked` then installs
   verified artifacts, and pip-audit audits its own tree. A `uvx` pin names a version but
   carries no hash, and resolves dependencies afresh each run. The cost is the larger work-PC
   dev sync above.
3. **zizmor or pinact, or a repo-rules test (test chosen).** zizmor's `unpinned-uses` audit
   and pinact's rewriter cover the pins, but each adds a tool to install and pin for one rule.
   A ten-line check in `tests/test_repo_rules.py` enforces it with no new dependency. The pins
   were resolved once with `gh api repos/<repo>/commits/<tag>`. zizmor remains an option if
   workflow audits beyond pinning are wanted.
4. **Scan `src` only, or all non-test code (all chosen).** `react_frontend` holds the HTTP
   server's sign-in and session code, a trust boundary. Adding it, `apps` and `tools` adds 51
   files and 63 low or medium findings (none high) to the baseline.
5. **Security in the default `all`, or on request (on request chosen).** Including it would
   make every local completion run depend on network and npm, and would change the meaning of
   the default gate that AGENTS.md, GEMINI.md and the sweep contract call. The CI job enforces
   it on every pull request either way.

## Licence and source

- `bandit` 1.9.4 (PyPI, released 2026-02-25), Apache-2.0, https://github.com/PyCQA/bandit.
  Licence read with `gh api repos/PyCQA/bandit/license`.
- `pip-audit` 2.10.1 (PyPI, released 2026-06-10), Apache-2.0, https://github.com/pypa/pip-audit.
  Licence read with `gh api repos/pypa/pip-audit/license`; the PyPI licence field is empty.
- `pypdf` 6.21.4 (released 2026-10-28, more than 30 days old), BSD-3-Clause,
  https://github.com/py-pdf/pypdf. Its single `py3-none-any` wheel serves the packaged Windows
  engine. 7.x is a major version and was not taken.

## The pypdf vulnerabilities fixed by the bump

pip-audit 2.10.1 found these against pypdf 6.21.2 on 2026-12-01. Each lets a crafted PDF cause
an infinite loop, or large runtime or memory use (denial of service).

| ID | Alias | Fixed in |
|---|---|---|
| CVE-2026-119203 | GHSA-5849-834g-hvw5 | 6.21.4 |
| CVE-2026-119204 | GHSA-cggf-277g-3q54 | 6.21.4 |
| CVE-2026-119205 | GHSA-mfr5-77xh-9j7h | 6.21.4 |
| CVE-2026-119206 | GHSA-42gh-23hr-vphw | 6.21.3 |
| CVE-2026-119207 | GHSA-4vqv-7265-gm2w | 6.21.3 |
| CVE-2026-119208 | GHSA-62m5-6wh8-28x7 | 6.21.3 |
| CVE-2026-119209 | GHSA-x3rh-gjgm-fmqc | 6.21.3 |

The work PC applies the bump with `uv sync --locked` after this merge's change pack. An
issuer-library bundle built before the bump keeps 6.21.2 until it is rebuilt.
