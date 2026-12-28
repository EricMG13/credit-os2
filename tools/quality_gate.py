"""Quality gate for changed Python code: readability, maintainability, complexity, types.

    uv run python tools/quality_gate.py [--base origin/main] [--json]
        [--checks all|code|imports|security] [--write-bandit-baseline]

Compares the working tree with ``--base`` and checks only the code that changed:
every changed line, plus the whole body of every function a changed line falls in.
New files are checked whole; a moved file is compared with the file it was moved from, and
lines moved verbatim out of another file into a new file are not changed lines. Code that
only moved is still checked for names that no longer resolve.
The checks are ``ruff check`` with the rules in
``tools/ruff-gate.toml``, ``ruff format``, and strict ``mypy`` (tests excluded from
mypy). A finding outside the changed code is not reported, so the gate holds new
work to the standard without a rewrite of the existing code. A separate step runs
``lint-imports`` on the contracts in ``.importlinter``: the import direction is a property
of the whole tree, so that step is not limited to the changed code. Exit status 1 when a
finding remains, 2 when the gate itself could not run. Standard library only.
--checks security (bandit floor and ratchet, pip-audit, npm audit; whole tree, network) is
not part of all; --write-bandit-baseline regenerates tools/bandit-baseline.json.
"""

from __future__ import annotations

import argparse
import ast
import difflib
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
GATE_CONFIG = ROOT / "tools" / "ruff-gate.toml"
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
MYPY_LINE = re.compile(r"^(?P<path>[^:\n]+):(?P<line>\d+):(?:\d+:)? error: (?P<message>.*)$")
DUPLICATE_MODULE = ("Duplicate module named", "Source file found twice")
FILE_LEVEL_CODES = frozenset({"E902", "E999", "invalid-syntax", "syntax"})
IMPORT_CONTRACTS = ".importlinter"
BROKEN = re.compile(r"^(?P<name>.+) BROKEN(?: \(\d+ ignored imports?\))?$", re.MULTILINE)
LINT_IMPORTS = "import sys; from importlinter.cli import lint_imports_command as c; sys.exit(c())"
MOVED_RUN = 3  # fewest consecutive lines, the same in both files, that count as a moved block
# The method archive: byte copies of predecessor methods' scripts, each pinned by its sha256 in
# the archive's manifest.json and never edited (AGENTS.md), so not code this gate can change.
ARCHIVE = "docs/reuse/selected-methods/"
BANDIT_ROOTS = ("src", "react_frontend", "apps", "tools")
BANDIT_BASELINE = "tools/bandit-baseline.json"
REGENERATE = "uv run python tools/quality_gate.py --write-bandit-baseline"
LOCK = "uv.lock"
NPM_LOCK = "web/package-lock.json"
RUNTIME = "apps/issuer-library/packaging/runtime.py"
BANDIT_TESTS = re.compile(r"^\t(B\d{3})\t", re.MULTILINE)
# A requirement line of the uv export is ``name==version ; marker \`` (marker and trailing
# backslash optional); its hash lines are indented and its comments start with ``#``.
MARKER = re.compile(r"^(?P<req>[^\s#;][^;]*?)\s+;[^\\]*?(?P<cont>\s\\)?$")
PIN = re.compile(r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?==(?P<version>[^\s;\\]+)")


@dataclass(frozen=True)
class Finding:
    tool: str
    path: str
    line: int
    code: str
    message: str
    end_line: int = 0  # last line of a ruff finding's range; 0 or below ``line`` means one line

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: {self.tool} {self.code} {self.message}"


class GateError(Exception):
    """The gate could not run (bad base ref, tool missing)."""


def _run(
    command: list[str], cwd: Path, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as error:
        raise GateError(f"cannot run {command[0]}: {error}") from error


def git(root: Path, *args: str) -> str:
    done = _run(["git", *args], root)
    if done.returncode != 0:
        raise GateError(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout


def resolve_base(root: Path, base: str) -> str:
    """Common ancestor of ``base`` and ``HEAD``, falling back to ``base`` only for valid
    commits without a common ancestor (e.g., unborn ``HEAD`` or unrelated history)."""
    done = _run(["git", "merge-base", base, "HEAD"], root)
    if done.returncode == 0:
        return done.stdout.strip()
    git(root, "rev-parse", "--verify", f"{base}^{{commit}}")
    return base


def changed_files(root: Path, base: str) -> list[str]:
    """Python files that differ from ``base`` in the working tree, plus untracked ones."""
    # -z: names end in NUL and are not quoted, so a space or an accent does not lose a file.
    tracked = git(root, "diff", "--name-only", "-z", "--diff-filter=ACMR", base, "--", "*.py")
    untracked = git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", "*.py")
    names = set((tracked + untracked).split("\0")) - {""}
    return sorted(n for n in names if (root / n).is_file() and not n.startswith(ARCHIVE))


def _parse_hunks(diff: str) -> list[tuple[int, int, int, int]]:
    hunks: list[tuple[int, int, int, int]] = []
    for header in diff.splitlines():
        match = HUNK.match(header)
        if match is None:
            continue
        hunks.append(
            (
                int(match[1]),
                1 if match[2] is None else int(match[2]),
                int(match[3]),
                1 if match[4] is None else int(match[4]),
            )
        )
    return hunks


def hunk_lines(diff: str, side: int) -> set[int]:
    """Line numbers a unified diff touches on one side (1 = old, 3 = new).

    A pure deletion or insertion marks the line it sits next to on that side, so a
    function that only lost lines still counts as touched.
    """
    lines: set[int] = set()
    index = 0 if side == 1 else 2
    for hunk in _parse_hunks(diff):
        start, count = hunk[index], hunk[index + 1]
        lines.update(range(start, start + count) if count else {max(start, 1)})
    return lines


def _map_anchor(
    anchor: int, hunks: list[tuple[int, int, int, int]], new_line_count: int
) -> int | None:
    if any(os_ <= anchor <= os_ + oc - 1 for os_, oc, _, _ in hunks if oc > 0):
        return None
    delta = sum(
        nc - oc for os_, oc, _, nc in hunks if os_ + oc - 1 < anchor and (oc > 0 or os_ < anchor)
    )
    mapped = anchor + delta
    return mapped if 1 <= mapped <= new_line_count else None


def _deleted_function_continuations(diff: str, base_source: str, new_line_count: int) -> set[int]:
    """New-side surviving lines of base functions touched by a deletion or replacement hunk."""
    hunks = _parse_hunks(diff)
    deletion_hunks = [(os_, os_ + oc - 1) for os_, oc, _, _ in hunks if oc > 0]
    if not deletion_hunks:
        return set()
    triples = _function_triples(base_source)
    if not triples:
        return set()
    continued: set[int] = set()
    for old_s, old_end in deletion_hunks:
        for first, def_line, last in triples:
            if first <= old_end < last and old_s <= last:
                anchor = max(old_end + 1, def_line) if old_end < def_line <= last else old_end + 1
                mapped = _map_anchor(anchor, hunks, new_line_count)
                if mapped is not None:
                    continued.add(mapped)
    return continued


def changed_lines(root: Path, base: str, path: str) -> set[int] | None:
    """New-side line numbers that differ from ``base``; ``None`` means the whole file."""
    if not git(root, "ls-files", "--", path).strip():
        return None
    diff = git(root, "diff", "-a", "-U0", base, "--", path)
    lines = hunk_lines(diff, side=3)
    if any(oc > 0 for _, oc, _, _ in _parse_hunks(diff)):
        base_source = git(root, "show", f"{base}:{path}")
        new_text = (root / path).read_text(encoding="utf-8", errors="replace")
        lines |= _deleted_function_continuations(diff, base_source, len(new_text.splitlines()))
    return lines


def moved_sources(root: Path, base: str) -> dict[str, str]:
    """``{path: path in base}`` for the files git reports moved since ``base``.

    ``-B -M``: a rename, or a copy whose source was rewritten (a file whose content moved and
    whose old name now holds something else, such as an alias). A copy of a file that stays as
    it was is not moved; it is new code and is checked whole.
    """
    status = git(root, "diff", "--name-status", "-z", "-B", "-M", "--diff-filter=RC", base)
    fields = status.split("\0")
    # -z: each entry is the status, then the old and the new name, NUL separated.
    return {fields[i + 2]: fields[i + 1] for i in range(0, len(fields) - 2, 3) if fields[i]}


def moved_lines(root: Path, base: str, source: str, path: str) -> set[int]:
    """Line numbers of ``path`` that differ from ``source`` as it was in ``base``."""
    base_text = git(root, "show", f"{base}:{source}")
    before = base_text.splitlines(keepends=True)
    after = (root / path).read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    diff = "\n".join(
        line for line in difflib.unified_diff(before, after, n=0) if line.startswith("@@")
    )
    lines = hunk_lines(diff, side=3)
    lines |= _deleted_function_continuations(diff, base_text, len(after))
    return lines


def removed_blocks(root: Path, base: str) -> dict[str, dict[int, str]]:
    """``{path: {line in base: text}}`` for the lines each Python file lost since ``base``."""
    names = git(root, "diff", "--name-only", "-z", "--diff-filter=MD", base, "--", "*.py")
    blocks = {}
    for name in filter(None, names.split("\0")):
        before = git(root, "show", f"{base}:{name}").split("\n")  # git's lines, as ast counts
        lost: dict[int, str] = {}
        for header in git(root, "diff", "-U0", base, "--", name).splitlines():
            match = HUNK.match(header)
            count = 0 if match is None else int(match[2] or 1)
            for number in range(int(match[1]), int(match[1]) + count) if match else ():
                lost[number] = before[number - 1]
        if lost:
            blocks[name] = lost
    return blocks


def lost_places(lost: dict[int, str]) -> dict[str, list[int]]:
    """``{line text: its line numbers}`` among the lines one file lost."""
    places: dict[str, list[int]] = {}
    for number, text in lost.items():
        places.setdefault(text, []).append(number)
    return places


def split_lines(source: str, changed: set[int], places: dict[str, list[int]]) -> set[int]:
    """The changed lines of ``source`` that were not moved out of one other file.

    A line is moved when it sits in a run of at least ``MOVED_RUN`` non-blank changed lines that
    stands, line for line and in the same order, among consecutive lines lost by that file
    (``places``, from ``lost_places``). Such a run is existing code in a new place, as a renamed
    file is: an edit inside it is still a changed line, and so brings the whole function it falls
    in into scope.
    """
    moved: set[int] = set()
    runs: dict[int, tuple[int, int]] = {}  # lost line -> (total length, non-blank length)
    for number, text in enumerate(source.split("\n"), 1):
        found = places.get(text, []) if number in changed else []
        non_blank = int(bool(text.strip()))
        runs = {
            place: (
                runs.get(place - 1, (0, 0))[0] + 1,
                runs.get(place - 1, (0, 0))[1] + non_blank,
            )
            for place in found
        }
        longest = max((total for total, nb in runs.values() if nb >= MOVED_RUN), default=0)
        if longest:
            moved.update(range(number - longest + 1, number + 1))
    return changed - moved


def added_files(root: Path, base: str) -> set[str]:
    """Python files that are not in ``base``: added since, or not yet tracked."""
    tracked = git(root, "diff", "--name-only", "-z", "--diff-filter=A", base, "--", "*.py")
    untracked = git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", "*.py")
    return set((tracked + untracked).split("\0")) - {""}


def scopes(
    root: Path, base: str, files: list[str]
) -> tuple[dict[str, set[int]], dict[str, set[int]]]:
    """``(owned, context)`` line numbers per file.

    ``owned`` is the changed code every check applies to. ``context`` adds the code the two move
    rules took out of it: a renamed file's unchanged lines, and the lines moved verbatim into a
    new file. Moving code can break it without changing a line of it (an import left behind), so
    the checks for names that do not resolve still apply there (``in_scope``).
    """
    moved = moved_sources(root, base)
    added = added_files(root, base)
    places = {name: lost_places(lost) for name, lost in removed_blocks(root, base).items()}
    owned, context = {}, {}
    for name in files:
        source = (root / name).read_text(encoding="utf-8", errors="replace")
        every = set(range(1, source.count("\n") + 2))
        if name in moved:
            changed, before = moved_lines(root, base, moved[name], name), every
        elif name in added:  # a new file: every line, less what was moved into it
            changed = before = every
            for other in places.keys() - {name}:
                changed = split_lines(source, changed, places[other])
        else:
            found = changed_lines(root, base, name)
            changed = before = every if found is None else found
        owned[name] = owned_lines(source, changed)
        context[name] = owned[name] | owned_lines(source, before)
    return owned, context


def in_scope(finding: Finding, owned: dict[str, set[int]], context: dict[str, set[int]]) -> bool:
    """A finding in the changed code, or an unresolved-name finding (ruff's F rules) in code that
    only moved."""
    file_level = finding.line <= 0 or (finding.tool == "ruff" and finding.code in FILE_LEVEL_CODES)
    if file_level and owned.get(finding.path):
        return True
    mine = owned.get(finding.path, set())
    last = finding.end_line if finding.tool == "ruff" else 0
    if any(line in mine for line in range(finding.line, max(last, finding.line) + 1)):
        return True
    unresolved = finding.tool == "ruff" and finding.code.startswith("F")
    return unresolved and finding.line in context.get(finding.path, set())


def _function_triples(source: str) -> list[tuple[int, int, int]] | None:
    """``(first, def_line, last)`` line of every function/method, or ``None`` on ``SyntaxError``."""
    try:
        tree = ast.parse(source.removeprefix("\ufeff"))
    except SyntaxError:
        return None
    triples = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            triples.append((first, node.lineno, node.end_lineno or node.lineno))
    return triples


def _parsed_function_spans(source: str) -> list[tuple[int, int]] | None:
    """``(first, last)`` line of every function/method, or ``None`` on ``SyntaxError``."""
    triples = _function_triples(source)
    return None if triples is None else [(first, last) for first, _, last in triples]


def function_spans(source: str) -> list[tuple[int, int]]:
    """(first, last) line of every function and method, decorators included."""
    return _parsed_function_spans(source) or []


def owned_lines(source: str, changed: set[int] | None) -> set[int]:
    """The changed lines plus every line of each function a changed line falls in."""
    total = source.count("\n") + 1
    if changed is None:
        return set(range(1, total + 1))
    spans = _parsed_function_spans(source)
    if spans is None:
        return set(range(1, total + 1))
    owned = set(changed)
    for first, last in spans:
        if any(first <= line <= last for line in changed):
            owned.update(range(first, last + 1))
    return owned


def ruff_findings(root: Path, python: str, files: list[str]) -> list[Finding]:
    command = [python, "-m", "ruff", "check", "--config", str(GATE_CONFIG)]
    done = _run([*command, "--output-format", "json", "--exit-zero", *files], root)
    if done.returncode != 0:
        raise GateError(f"ruff check failed: {done.stderr.strip()}")
    return [
        Finding(
            "ruff",
            _relative(root, row["filename"]),
            row["location"]["row"],
            row.get("code") or "syntax",
            row["message"],
            _range_end(row),
        )
        for row in json.loads(done.stdout)
    ]


def _range_end(row: dict[str, Any]) -> int:
    """Last line a ruff finding covers; a range ending at column 1 stops on the line before."""
    end = row.get("end_location") or {}
    if not end.get("row"):
        where = f"{row.get('filename')} line {row.get('location', {}).get('row')}"
        raise GateError(f"ruff row for {where} has no end_location.row")
    last = int(end["row"])
    if last > row["location"]["row"] and end.get("column") == 1:
        last -= 1
    return last


def format_lines(root: Path, python: str, path: str) -> set[int]:
    """Current line numbers ``ruff format`` would change in ``path``."""
    command = [python, "-m", "ruff", "format", "--config", str(GATE_CONFIG), "--diff", path]
    done = _run(command, root)
    if done.returncode not in (0, 1):
        raise GateError(f"ruff format failed on {path}: {done.stderr.strip()}")
    lines: set[int] = set()
    current = 0  # 0 until the first hunk header; the file headers above it are skipped
    replacing = False
    last_old_line = 0
    for text in done.stdout.splitlines():
        match = HUNK.match(text)
        if match is not None:
            start = int(match[1])
            count = int(match[2] or 1)
            current = max(start, 1)
            last_old_line = max(current, start + count - 1)
            replacing = False
        elif current and text.startswith("-"):
            lines.add(current)
            current += 1
            replacing = True
        elif current and text.startswith("+") and not replacing:
            # A pure insertion belongs to the next input line, or the last at EOF.
            lines.add(min(current, last_old_line))
        elif current and text.startswith(" "):
            current += 1
            replacing = False
    return lines


def _in_scope_syntax_crash(
    root: Path, done: subprocess.CompletedProcess[str], unparsable: frozenset[str]
) -> bool:
    if done.returncode != 2 or not unparsable:
        return False
    syntax_paths: list[str] = []
    for line in done.stdout.splitlines():
        match = MYPY_LINE.match(line)
        if match is not None and match["message"].endswith("  [syntax]"):
            try:
                syntax_paths.append(_relative(root, match["path"]))
            except ValueError:
                return False
    return bool(syntax_paths) and all(path in unparsable for path in syntax_paths)


def _mypy_lines(
    root: Path, python: str, files: list[str], unparsable: frozenset[str] = frozenset()
) -> str:
    command = [python, "-m", "mypy", "--follow-imports=silent", "--no-error-summary", *files]
    done = _run(command, root)
    # Two changed files with one module name (two builder/build.py) or an in-scope syntax error
    # stop mypy with exit 2 before it checks other files; each file is then checked on its own.
    is_syntax_crash = _in_scope_syntax_crash(root, done, unparsable)
    if len(files) > 1 and (
        any(text in done.stdout for text in DUPLICATE_MODULE) or is_syntax_crash
    ):
        return "".join(_mypy_lines(root, python, [name], unparsable) for name in files)
    if done.returncode not in (0, 1) and not is_syntax_crash:
        raise GateError(f"mypy failed: {done.stderr.strip() or done.stdout.strip()}")
    return done.stdout


def mypy_findings(
    root: Path, python: str, files: list[str], unparsable: frozenset[str] = frozenset()
) -> list[Finding]:
    """Strict mypy errors in the non-test files; tests are typed by convention only."""
    sources = [name for name in files if not is_test(name)]
    if not sources:
        return []
    findings = []
    for text in _mypy_lines(root, python, sources, unparsable).splitlines():
        match = MYPY_LINE.match(text)
        if match is not None:
            path, message = _relative(root, match["path"]), match["message"]
            code = message.rsplit("  [", 1)[1].rstrip("]") if "  [" in message else "error"
            findings.append(Finding("mypy", path, int(match["line"]), code, message))
    return findings


def is_test(path: str) -> bool:
    parts = Path(path).parts
    return parts[0] == "tests" or parts[-1].startswith(("test_", "conftest"))


def _relative(root: Path, name: str) -> str:
    path = Path(name)
    if path.is_absolute():
        return path.resolve().relative_to(root.resolve()).as_posix()
    return path.as_posix()


def import_findings(root: Path, python: str) -> tuple[str, list[Finding]]:
    """One finding per broken contract of ``.importlinter``, and lint-imports' report of them."""
    command = [python, "-c", LINT_IMPORTS, "--config", IMPORT_CONTRACTS, "--no-cache", "--no-logo"]
    done = _run(command, root, env={**os.environ, "COLUMNS": "1000"})  # one contract a line
    if done.returncode == 0:
        return "", []
    names = [match["name"] for match in BROKEN.finditer(done.stdout)]
    if not names:
        raise GateError(f"lint-imports failed: {(done.stderr or done.stdout).strip()}")
    lines = (root / IMPORT_CONTRACTS).read_text(encoding="utf-8").splitlines()
    return done.stdout, [
        Finding("imports", IMPORT_CONTRACTS, _line_of(lines, f"name = {name}"), "BROKEN", name)
        for name in names
    ]


def _line_of(lines: list[str], text: str) -> int:
    return next((number for number, line in enumerate(lines, 1) if line == text), 0)


@dataclass(frozen=True)
class GateResult:
    files: list[str]
    owned: int
    findings: list[Finding]
    imports: str = ""  # lint-imports' report when a contract is broken


def run_gate(
    root: Path, base: str, python: str = sys.executable, checks: str = "all"
) -> GateResult:
    """The findings of the selected checks: ``code`` (in the changed code), ``imports``
    (``.importlinter``, whole tree) or ``all``."""
    if checks == "security":
        return GateResult([], 0, security_findings(root, python))
    result = code_gate(root, base, python) if checks != "imports" else GateResult([], 0, [])
    if checks == "code":
        return result
    report, broken = import_findings(root, python)
    return GateResult(result.files, result.owned, [*result.findings, *broken], report)


def _parse_error(root: Path, path: str) -> Finding | None:
    try:
        source = (root / path).read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as error:
        return Finding("python", path, 1, "encoding", str(error))
    try:
        ast.parse(source)
    except SyntaxError as error:
        return Finding("python", path, error.lineno or 1, "syntax", error.msg)
    return None


def code_gate(root: Path, base: str, python: str = sys.executable) -> GateResult:
    """Every finding of every code check that falls inside the changed code."""
    resolved = resolve_base(root, base)
    files = changed_files(root, resolved)
    owned, context = scopes(root, resolved, files)
    findings: list[Finding] = []
    parse_errors: dict[str, Finding] = {}
    if files:
        for name in files:
            if (err := _parse_error(root, name)) is not None:
                parse_errors[name] = err
        parsable = [name for name in files if name not in parse_errors]
        unparsable = frozenset(parse_errors)
        findings += ruff_findings(root, python, files)
        findings += mypy_findings(root, python, parsable, unparsable)
        for name in parsable:
            for line in sorted(format_lines(root, python, name)):
                findings.append(Finding("format", name, line, "FMT", "ruff format would change"))
    kept = [f for f in findings if in_scope(f, owned, context)]
    kept_paths = {f.path for f in kept}
    kept.extend(
        err for name, err in parse_errors.items() if owned.get(name) and name not in kept_paths
    )
    kept.sort(key=lambda f: (f.path, f.line, f.tool, f.code))
    return GateResult(files, sum(len(lines) for lines in owned.values()), kept)


def load_report(path: Path, tool: str) -> dict[str, Any]:
    """A tool's JSON report as a dict; a missing or unreadable one is a ``GateError``."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise GateError(f"{tool} report unreadable: {error}") from error
    if not isinstance(data, dict):
        raise GateError(f"{tool} report is not a JSON object")
    return data


def _read_report(path: Path, tool: str, done: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    """``load_report`` for a report written by a tool run, with the run's exit code and stderr."""
    try:
        return load_report(path, tool)
    except GateError as error:
        raise GateError(f"{error} (exit {done.returncode}: {done.stderr.strip()})") from error


def _require_keys(report: dict[str, Any], tool: str, *keys: str) -> None:
    missing = [key for key in keys if key not in report]
    if missing:
        raise GateError(f"{tool} report lacks {', '.join(missing)}")


def bandit_targets(root: Path) -> list[str]:
    """The tracked Python files under ``BANDIT_ROOTS``, from git so a stray file is not scanned."""
    names = git(root, "ls-files", "-z", "--", *(f"{top}/*.py" for top in BANDIT_ROOTS))
    targets = sorted(name for name in names.split("\0") if name)
    if not targets:
        raise GateError(f"no tracked Python file under {', '.join(BANDIT_ROOTS)}")
    return targets


def normalise_bandit(report: dict[str, Any]) -> dict[str, Any]:
    """The report with every path in ``posixpath.normpath`` form: bandit prefixes ``./`` to the
    paths of the files it is given. The one place paths are normalised."""
    norm = posixpath.normpath
    return {
        **report,
        "metrics": {
            (key if key == "_totals" else norm(key)): value
            for key, value in report["metrics"].items()
        },
        "results": [{**row, "filename": norm(row["filename"])} for row in report["results"]],
        "errors": [{**row, "filename": norm(row["filename"])} for row in report["errors"]],
    }


def bandit_report(root: Path, python: str, targets: list[str]) -> dict[str, Any]:
    """bandit's JSON report over ``targets``, paths normalised, with the loaded test IDs under
    ``tests``. Exit 0 or 1 is a report."""
    with tempfile.TemporaryDirectory() as tmp:
        out = str(Path(tmp) / "bandit.json")
        done = _run([python, "-P", "-m", "bandit", "-q", "-f", "json", "-o", out, *targets], root)
        if done.returncode not in (0, 1):
            raise GateError(f"bandit failed (exit {done.returncode}): {done.stderr.strip()}")
        if done.stderr.strip():  # bandit logs a plugin crash here and still exits 0
            raise GateError(f"bandit wrote to stderr under -q: {done.stderr.strip()}")
        report = _read_report(Path(out), "bandit", done)
    _require_keys(report, "bandit", "metrics", "results", "errors")
    return normalise_bandit({**report, "tests": bandit_test_ids(root, python)})


def bandit_test_ids(root: Path, python: str) -> list[str]:
    """The test IDs bandit loaded in ``python``, from its ``--help`` list."""
    done = _run([python, "-P", "-m", "bandit", "--help"], root)
    ids = sorted(set(BANDIT_TESTS.findall(done.stdout)))
    if done.returncode != 0 or not ids:
        raise GateError(f"bandit lists no loaded test (exit {done.returncode}): {done.stderr}")
    return ids


def bandit_tests_findings(ids: list[str], baseline: dict[str, Any]) -> list[Finding]:
    """``FLOOR`` when the loaded tests differ from the baseline's list: a dropped plugin."""
    known = set(baseline.get("tests", []))
    missing, extra = sorted(known - set(ids)), sorted(set(ids) - known)
    if not missing and not extra:
        return []
    message = f"loaded tests differ: missing {', '.join(missing)}; extra {', '.join(extra)}"
    return [Finding("bandit", BANDIT_BASELINE, 0, "FLOOR", message)]


def bandit_baseline(report: dict[str, Any], tests: list[str]) -> dict[str, Any]:
    """The committed form of a report: suppression totals, the loaded test IDs and result counts
    per file and test."""
    found = Counter((row["filename"], row["test_id"]) for row in report["results"])
    counts: dict[str, dict[str, int]] = {}
    for (name, test), number in sorted(found.items()):
        counts.setdefault(name, {})[test] = number
    totals = report["metrics"]["_totals"]
    return {
        "nosec": totals["nosec"],
        "skipped_tests": totals["skipped_tests"],
        "tests": tests,
        "counts": counts,
    }


def render_baseline(baseline: dict[str, Any]) -> str:
    """Deterministic text of a baseline: one line per file, so a diff shows what changed."""
    rows = ",\n".join(
        f"    {json.dumps(name)}: {json.dumps(tests, sort_keys=True)}"
        for name, tests in baseline["counts"].items()
    )
    return (
        f'{{\n  "nosec": {baseline["nosec"]},\n  "skipped_tests": {baseline["skipped_tests"]},\n'
        f'  "tests": {json.dumps(baseline["tests"])},\n'
        f'  "counts": {{\n{rows}\n  }}\n}}\n'
    )


def _bandit_floor(report: dict[str, Any], targets: list[str]) -> list[Finding]:
    scanned = set(report["metrics"]) - {"_totals"}
    floor = [Finding("bandit", n, 0, "FLOOR", "not scanned") for n in set(targets) - scanned]
    floor += [
        Finding("bandit", n, 0, "FLOOR", "not a tracked target") for n in scanned - set(targets)
    ]
    return floor + [
        Finding("bandit", row["filename"], 0, "ERROR", str(row.get("reason", "")))
        for row in report["errors"]
    ]


def _bandit_ratchet(report: dict[str, Any], baseline: dict[str, Any]) -> list[Finding]:
    lines: dict[tuple[str, str], list[int]] = {}
    for row in report["results"]:
        lines.setdefault((row["filename"], row["test_id"]), []).append(row["line_number"])
    was = {(n, t): c for n, tests in baseline["counts"].items() for t, c in tests.items()}
    findings = []
    for key in sorted(lines.keys() | was.keys()):
        now, before = len(lines.get(key, [])), was.get(key, 0)
        if now > before:
            where = ", ".join(str(line) for line in sorted(lines[key]))
            message = f"new: {now} found, {before} in the baseline (lines {where})"
        elif now < before:
            message = f"stale: {now} found, {before} in the baseline; run {REGENERATE}"
        else:
            continue
        findings.append(Finding("bandit", key[0], 0, key[1], message))
    return findings


def _bandit_suppressions(report: dict[str, Any], baseline: dict[str, Any]) -> list[Finding]:
    totals = report["metrics"]["_totals"]
    findings = []
    for field, code in (("nosec", "NOSEC"), ("skipped_tests", "SKIPPED")):
        now, before = totals[field], baseline[field]
        if now != before:
            kind = "new" if now > before else f"stale (run {REGENERATE})"
            message = f"{kind}: {field} is {now}, the baseline holds {before}"
            findings.append(Finding("bandit", BANDIT_BASELINE, 0, code, message))
    return findings


def bandit_findings(
    report: dict[str, Any], baseline: dict[str, Any], targets: list[str]
) -> list[Finding]:
    """The floor, ``errors``, the count ratchet and the suppression totals, sorted."""
    _require_keys(report["metrics"], "bandit metrics", "_totals")
    _require_keys(report, "bandit", "tests")
    findings = [
        *_bandit_floor(report, targets),
        *bandit_tests_findings(report["tests"], baseline),
        *_bandit_ratchet(report, baseline),
        *_bandit_suppressions(report, baseline),
    ]
    return sorted(findings, key=lambda f: (f.path, f.code))


def _canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def strip_markers(text: str) -> str:
    """The export with each requirement's ``; <marker>`` removed, so pip-audit, which skips a
    requirement whose marker is false on this runner, audits every locked package."""
    lines = []
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        match = MARKER.match(body)
        lines.append(
            line if match is None else match["req"] + (match["cont"] or "") + line[len(body) :]
        )
    return "".join(lines)


def export_pins(text: str) -> set[tuple[str, str]]:
    """``(canonical name, version)`` of each ``name==version`` requirement of the export."""
    matches = (PIN.match(line) for line in text.splitlines())
    return {(_canonical(m["name"]), m["version"]) for m in matches if m is not None}


def audit_findings(report: dict[str, Any], pins: set[tuple[str, str]]) -> list[Finding]:
    """One finding per vulnerability, and a ``FLOOR`` finding for every difference between the
    audited set and the export's."""
    findings = []
    audited: set[tuple[str, str]] = set()
    for dep in report["dependencies"]:
        if "skip_reason" in dep:  # defence: with markers stripped pip-audit skips nothing
            findings.append(
                Finding("pip-audit", LOCK, 0, "SKIPPED", f"{dep['name']}: {dep['skip_reason']}")
            )
            continue
        _require_keys(dep, "pip-audit dependency", "name", "version")
        audited.add((_canonical(dep["name"]), dep["version"]))
        for vuln in dep.get("vulns", []):
            fix = ", ".join(vuln.get("fix_versions") or []) or "no fixed version"
            message = f"{dep['name']} {dep['version']}: fixed in {fix}"
            findings.append(Finding("pip-audit", LOCK, 0, vuln["id"], message))
    findings += [
        Finding("pip-audit", LOCK, 0, "FLOOR", f"{n}=={v} not audited")
        for n, v in sorted(pins - audited)
    ]
    findings += [
        Finding("pip-audit", LOCK, 0, "FLOOR", f"{n}=={v} not in the export")
        for n, v in sorted(audited - pins)
    ]
    return sorted(findings, key=lambda f: (f.path, f.code, f.message))


def _pins_node(tree: ast.Module) -> ast.expr:
    for node in reversed(tree.body):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "PINS" for t in node.targets
        ):
            return node.value
        if (
            isinstance(node, ast.AnnAssign)
            and getattr(node.target, "id", "") == "PINS"
            and node.value
        ):
            return node.value
    raise ValueError("no top-level PINS")


def runtime_pins(root: Path) -> set[tuple[str, str]]:
    """``(canonical name, version)`` of the packaged runtime's ``PINS``, read without running it."""
    try:
        tree = ast.parse((root / RUNTIME).read_text(encoding="utf-8"))
        pins = ast.literal_eval(_pins_node(tree))
        pairs = {(_canonical(name), version) for name, version in pins.items()}
        if not all(isinstance(x, str) for pair in pairs for x in pair):
            raise TypeError("PINS holds a non-string")
    except (OSError, SyntaxError, ValueError, TypeError, AttributeError) as error:
        raise GateError(f"{RUNTIME}: PINS unreadable: {error!r}") from error
    return pairs


def runtime_findings(runtime: set[tuple[str, str]], pins: set[tuple[str, str]]) -> list[Finding]:
    """``FLOOR`` for each packaged-runtime pin the export (so the audit) does not hold."""
    return [
        Finding("pip-audit", RUNTIME, 0, "FLOOR", f"{n}=={v} not in the export (uv.lock)")
        for n, v in sorted(runtime - pins)
    ]


def pip_audit_report(root: Path, python: str) -> tuple[dict[str, Any], set[tuple[str, str]]]:
    """pip-audit's report on the locked export (markers stripped), and the export's pins."""
    uv = shutil.which("uv")
    if uv is None:
        raise GateError("uv is not on PATH")
    with tempfile.TemporaryDirectory() as tmp:
        raw, req, out = (str(Path(tmp) / name) for name in ("raw.txt", "req.txt", "audit.json"))
        export = [uv, "export", "--locked", "--all-extras", "--all-groups", "--no-emit-project"]
        done = _run([*export, "--format", "requirements-txt", "-q", "-o", raw], root)
        if done.returncode != 0:
            raise GateError(f"uv export failed: {done.stderr.strip()}")
        text = Path(raw).read_text(encoding="utf-8")
        Path(req).write_text(strip_markers(text), encoding="utf-8")
        audit = [python, "-P", "-m", "pip_audit", "--strict", "--disable-pip", "--require-hashes"]
        done = _run([*audit, "--progress-spinner", "off", "-f", "json", "-o", out, "-r", req], root)
        if done.returncode not in (0, 1):
            raise GateError(f"pip-audit failed (exit {done.returncode}): {done.stderr.strip()}")
        report = _read_report(Path(out), "pip-audit", done)
    _require_keys(report, "pip-audit", "dependencies")
    if done.returncode == 1 and not any(
        dep.get("vulns") or "skip_reason" in dep for dep in report["dependencies"]
    ):
        raise GateError(f"pip-audit exited 1 with nothing to report: {done.stderr.strip()}")
    return report, export_pins(text)


def npm_lock_count(root: Path) -> int:
    """Lockfile packages, not the root, not dev-only: what ``--omit=dev`` audits."""
    packages = load_report(root / NPM_LOCK, "npm lockfile").get("packages")
    if not isinstance(packages, dict):
        raise GateError(f"{NPM_LOCK} holds no packages object")
    return sum(1 for key, entry in packages.items() if key and entry.get("dev") is not True)


def npm_findings(report: dict[str, Any]) -> list[Finding]:
    """One finding per vulnerable production package, or ``FLOOR`` when the lockfile holds no
    non-dev package or npm's non-dev count (total minus dev; neither counts the root) is not the
    lockfile's."""
    if "error" in report:
        raise GateError(f"npm audit error: {report['error']}")
    metadata = report.get("metadata", {})
    if not isinstance(metadata, dict):
        raise GateError("npm audit metadata is not an object")
    deps = metadata.get("dependencies", {})
    total, dev = deps.get("total"), deps.get("dev")
    covered = total - dev if isinstance(total, int) and isinstance(dev, int) else None
    _require_keys(report, "npm audit", "lockfilePackages")
    locked = report["lockfilePackages"]
    if locked == 0 or covered != locked:
        message = f"audit covers {covered} non-dev packages ({total} total, {dev} dev)"
        return [Finding("npm-audit", NPM_LOCK, 0, "FLOOR", f"{message}; lockfile has {locked}")]
    _require_keys(report, "npm audit", "vulnerabilities")
    return [
        Finding(
            "npm-audit", NPM_LOCK, 0, entry["severity"], f"{name} {entry.get('range', '')}".strip()
        )
        for name, entry in sorted(report["vulnerabilities"].items())
    ]


def npm_report(root: Path) -> dict[str, Any]:
    """``npm audit --omit=dev --offline=false --package-lock=true --json`` over
    ``web/package-lock.json`` (no install needed). ``--offline=false`` overrides offline from the
    environment or an ``.npmrc``, under which npm makes no request and reports nothing;
    ``--package-lock=true`` makes npm read the lockfile even if an ``.npmrc`` or the environment
    turns it off, else npm resolves a fresh tree from package.json ranges."""
    npm = shutil.which("npm")
    if npm is None:
        raise GateError("npm is not on PATH")
    done = _run(
        [
            npm,
            "--prefix",
            "web",
            "audit",
            "--omit=dev",
            "--offline=false",
            "--package-lock=true",
            "--json",
        ],
        root,
    )
    if done.returncode not in (0, 1):
        raise GateError(f"npm audit failed (exit {done.returncode}): {done.stderr.strip()}")
    try:
        report = json.loads(done.stdout)
    except ValueError as error:
        raise GateError(f"npm audit output is not JSON: {error}") from error
    if not isinstance(report, dict):
        raise GateError("npm audit output is not a JSON object")
    if done.returncode == 1 and not report.get("vulnerabilities") and "error" not in report:
        raise GateError(f"npm audit exited 1 with nothing to report: {done.stderr.strip()}")
    return {**report, "lockfilePackages": npm_lock_count(root)}


def security_preflight(root: Path, python: str) -> None:
    """Every tool the security check needs is present, before any of them is run."""
    hint = "run `uv sync --locked --group dev`"
    for tool in ("uv", "npm"):
        if shutil.which(tool) is None:
            raise GateError(f"{tool} is not on PATH")
    for module in ("bandit", "pip_audit"):
        if _run([python, "-P", "-m", module, "--version"], root).returncode != 0:
            raise GateError(f"{module} is not installed for {python}: {hint}")


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    if len({key for key, _ in pairs}) != len(pairs):
        raise ValueError("duplicate key")
    return dict(pairs)


def load_baseline(root: Path) -> dict[str, Any]:
    """The committed baseline: no duplicate key, and exactly ``render_baseline``'s text."""
    try:
        text = (root / BANDIT_BASELINE).read_text(encoding="utf-8")
        baseline = json.loads(text, object_pairs_hook=_no_duplicates)
    except (OSError, ValueError) as error:
        raise GateError(f"bandit baseline unreadable: {error}") from error
    if not isinstance(baseline, dict):
        raise GateError("bandit baseline is not a JSON object")
    _require_keys(baseline, "bandit baseline", "nosec", "skipped_tests", "tests", "counts")
    if text != render_baseline(baseline):
        raise GateError(f"bandit baseline is not in the committed form; run {REGENERATE}")
    return baseline


def security_findings(root: Path, python: str) -> list[Finding]:
    """bandit (floor, ratchet), pip-audit and npm audit over the whole tree."""
    security_preflight(root, python)
    targets = bandit_targets(root)
    baseline = load_baseline(root)
    findings = bandit_findings(bandit_report(root, python, targets), baseline, targets)
    report, pins = pip_audit_report(root, python)
    findings += audit_findings(report, pins)
    findings += runtime_findings(runtime_pins(root), pins)
    return findings + npm_findings(npm_report(root))


def write_bandit_baseline(root: Path, python: str) -> list[Finding]:
    """Write the baseline from a scan; an unscanned target, a scanned file that is not a tracked
    target, or a bandit error writes nothing.
    The loaded test IDs are recorded as found."""
    targets = bandit_targets(root)
    report = bandit_report(root, python, targets)
    baseline = bandit_baseline(report, report["tests"])
    broken = [f for f in bandit_findings(report, baseline, targets) if f.code in ("FLOOR", "ERROR")]
    if not broken:
        (root / BANDIT_BASELINE).write_text(render_baseline(baseline), encoding="utf-8")
    return broken


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    parser.add_argument("--base", default="origin/main", help="ref to compare with")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--checks", choices=("all", "code", "imports", "security"), default="all")
    parser.add_argument(
        "--write-bandit-baseline", action="store_true", help=f"rewrite {BANDIT_BASELINE}"
    )
    arguments = parser.parse_args(argv)
    try:
        if arguments.write_bandit_baseline:
            broken = write_bandit_baseline(arguments.root, sys.executable)
            for finding in broken:
                print(finding)
            if not broken:
                print(f"wrote {BANDIT_BASELINE}")
            return 1 if broken else 0
        result = run_gate(arguments.root, arguments.base, checks=arguments.checks)
    except GateError as error:
        print(f"quality gate could not run: {error}", file=sys.stderr)
        return 2
    if arguments.json:
        print(json.dumps({**asdict(result), "findings": [asdict(f) for f in result.findings]}))
    else:
        print(result.imports, end="")
        for finding in result.findings:
            print(finding)
        scope = (
            ""
            if arguments.checks == "security"
            else f" in {len(result.files)} changed file(s), {result.owned} line(s) in scope"
        )
        print(f"quality gate: {len(result.findings)} finding(s){scope}")
    return 1 if result.findings else 0


if __name__ == "__main__":
    sys.exit(main())
