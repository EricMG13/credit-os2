"""Run the quality gate and selected offline tests on an approved combined tree."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import math
import os
import re
import shlex
import shutil
import signal
import sys
import tempfile
from pathlib import Path
from types import FrameType
from typing import Literal, NamedTuple, Never, TypedDict
from xml.parsers import expat

MAIN_REF = "refs/heads/main"
PIN_REF = "refs/remotes/pr-check/main"
SHA = re.compile(r"[0-9a-fA-F]{40}")
REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+")
SYNC = ("uv", "sync", "--locked", "--offline", "--group", "dev", "--extra", "work-pc")
COMMAND_TIMEOUT = 300
OFFLINE_TESTS = "not live and not slow and not browser"


class RunError(Exception):
    """The combined check could not produce a verdict."""


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        self.print_usage(sys.stderr)
        raise RunError(message)


class Options(argparse.Namespace):
    candidate: str
    base: str
    repo: str
    tests: list[str]
    timeout: float


class TestCounts(TypedDict):
    passed: int
    failed: int
    skipped: int
    errors: int


class Report(TypedDict):
    base: str
    candidate: str
    tree: str | None
    gate: Literal["pass", "fail"] | None
    tests: TestCounts | None


class CommandResult(NamedTuple):
    returncode: int
    stdout: bytes


def parse_args(argv: list[str]) -> Options:
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("candidate")
    parser.add_argument("--base", required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--tests", nargs="+", action="extend", default=[])
    parser.add_argument("--timeout", type=float, default=COMMAND_TIMEOUT)
    options = Options()
    parser.parse_args(argv, namespace=options)
    if not SHA.fullmatch(options.candidate) or not SHA.fullmatch(options.base):
        parser.error("candidate and --base must be 40-hex SHAs")
    if not REPOSITORY.fullmatch(options.repo) or options.repo.split("/")[1] in (".", ".."):
        parser.error("--repo must be owner/name")
    if not math.isfinite(options.timeout) or options.timeout <= 0:
        parser.error("--timeout must be a positive finite number of seconds")
    return options


def kill_group(pid: int) -> None:
    with contextlib.suppress(ProcessLookupError):
        os.killpg(pid, signal.SIGKILL)


def command(
    args: tuple[str, ...],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    timeout: float = COMMAND_TIMEOUT,
    capture: bool = True,
) -> CommandResult:
    async def execute() -> CommandResult:
        child: asyncio.subprocess.Process | None = None
        interrupted: signal.Signals | None = None

        def interrupt(signum: int, _frame: FrameType | None) -> None:
            nonlocal interrupted
            if interrupted is None:
                interrupted = signal.Signals(signum)
                if child is not None:
                    kill_group(child.pid)

        with contextlib.ExitStack() as handlers:
            for signum in (signal.SIGINT, signal.SIGTERM):
                previous = signal.signal(signum, interrupt)
                handlers.callback(signal.signal, signum, previous)
            child = await asyncio.create_subprocess_exec(
                *args,
                cwd=cwd,
                env=env,
                stdout=asyncio.subprocess.PIPE if capture else sys.stderr,
                start_new_session=True,
            )
            # Finish launching before acting on a signal received during process creation.
            if interrupted is not None:
                kill_group(child.pid)
            try:
                stdout, _ = await asyncio.wait_for(child.communicate(), timeout)
            except TimeoutError as error:
                kill_group(child.pid)
                await asyncio.wait_for(child.wait(), 5)
                raise RunError(f"{shlex.join(args)} timed out after {timeout:g} seconds") from error
        if interrupted is not None:
            raise RunError(f"interrupted by {interrupted.name}")
        if child.returncode is None:
            raise RunError(f"{shlex.join(args)} has no exit status")
        return CommandResult(child.returncode, stdout or b"")

    return asyncio.run(execute())


def output(*args: str, cwd: Path | None = None, env: dict[str, str] | None = None) -> str:
    result = command(args, cwd=cwd, env=env)
    if result.returncode:
        raise RunError(f"{shlex.join(args)} exited {result.returncode}")
    return result.stdout.decode().removesuffix("\n")


def base_is_current(repository: str, base: str) -> bool:
    url = f"https://github.com/{repository}.git"
    lines = output("git", "ls-remote", url, MAIN_REF).split("\n")
    fields = lines[0].split() if len(lines) == 1 else []
    if len(fields) != 2 or not SHA.fullmatch(fields[0]) or fields[1] != MAIN_REF:
        raise RunError(f"git ls-remote must return exactly one SHA for {MAIN_REF}")
    if fields[0].lower() != base:
        return False
    output(
        "git",
        "-c",
        "maintenance.auto=false",
        "-c",
        "gc.auto=0",
        "fetch",
        "--no-tags",
        "--no-write-fetch-head",
        "--no-recurse-submodules",
        url,
        f"+{MAIN_REF}:{PIN_REF}",
    )
    return output("git", "rev-parse", "--verify", PIN_REF) == base


def checkout_head(base: str, candidate: str, tree: str, repo: Path, env: dict[str, str]) -> None:
    head = candidate
    ancestor = command(("git", "merge-base", "--is-ancestor", base, candidate), cwd=repo, env=env)
    if ancestor.returncode not in (0, 1):
        raise RunError(f"git merge-base --is-ancestor exited {ancestor.returncode}")
    if (
        ancestor.returncode
        or output("git", "rev-parse", f"{candidate}^{{tree}}", cwd=repo, env=env) != tree
    ):
        identity = {
            f"GIT_{role}_{key}": value
            for role in ("AUTHOR", "COMMITTER")
            for key, value in (
                ("NAME", "pr-combined-check"),
                ("EMAIL", "pr-combined-check@invalid"),
                ("DATE", "2000-01-01T00:00:00Z"),
            )
        }
        head = output(
            "git",
            "commit-tree",
            tree,
            "-p",
            base,
            "-p",
            candidate,
            "-m",
            "Combined tree check",
            cwd=repo,
            env={**env, **identity},
        )
    output("git", "checkout", "--detach", head, cwd=repo, env=env)
    verify_checkout(repo, env)


def verify_checkout(repo: Path, env: dict[str, str]) -> None:
    changes = output("git", "status", "--porcelain", "--untracked-files=no", cwd=repo, env=env)
    if changes:
        raise RunError(f"checkout does not match HEAD:\n{changes}")

    # Git can see a clean status when two case-colliding paths have identical contents.
    paths = command(("git", "ls-tree", "-rt", "--name-only", "-z", "HEAD"), cwd=repo, env=env)
    if paths.returncode:
        raise RunError(f"git ls-tree exited {paths.returncode}")
    entries: dict[Path, set[str]] = {}
    for name in os.fsdecode(paths.stdout).split("\0")[:-1]:
        path = Path(name)
        if path.parent not in entries:
            entries[path.parent] = set(os.listdir(repo / path.parent))
        if path.name not in entries[path.parent]:
            raise RunError(f"checkout does not match HEAD: missing path {name!r}")


def validate_selectors(selectors: list[str], repo: Path) -> None:
    root = repo.resolve()
    for selector in selectors:
        path_part = selector.split("::", 1)[0]
        path = Path(path_part)
        if (
            not path_part
            or path_part.startswith(("-", "@"))
            or path.is_absolute()
            or ".." in path.parts
            or not (root / path).resolve().is_relative_to(root)
        ):
            raise RunError(f"invalid test selector: {selector}")


def read_suite(report: Path) -> dict[str, str]:
    """Read the single suite written by pytest without retaining testcase data."""
    parser = expat.ParserCreate()
    depth = 0
    suite: dict[str, str] | None = None

    def start(name: str, attrs: dict[str, str]) -> None:
        nonlocal depth, suite
        if depth == 0 and name not in ("testsuites", "testsuite"):
            raise RunError("invalid JUnit root element")
        if depth <= 1 and name == "testsuite":
            if suite is not None:
                raise RunError("JUnit report has multiple suites")
            suite = attrs
        depth += 1

    def end(_name: str) -> None:
        nonlocal depth
        depth -= 1

    def reject_doctype(*_args: object) -> None:
        raise RunError("unexpected DOCTYPE in JUnit report")

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.StartDoctypeDeclHandler = reject_doctype
    with report.open("rb") as stream:
        parser.ParseFile(stream)
    if suite is None:
        raise RunError("JUnit report is missing a suite")
    return suite


def test_counts(report: Path, status: int) -> TestCounts:
    if status == 5:
        raise RunError("selected tests were not exercised (pytest exited 5)")
    if status not in (0, 1):
        raise RunError(f"pytest exited {status}")
    suite = read_suite(report)
    keys = ("tests", "failures", "skipped", "errors")
    if any(not re.fullmatch(r"[0-9]+", suite.get(key, "")) for key in keys):
        raise RunError("JUnit report has missing or invalid test counts")
    total, failed, skipped, errors = (int(suite[key]) for key in keys)
    passed = total - failed - skipped - errors
    if passed < 0:
        raise RunError("JUnit counts exceed the reported number of tests")
    if passed + failed + errors == 0:
        raise RunError("selected tests were not exercised")
    if bool(failed + errors) != (status == 1):
        raise RunError(f"JUnit counts contradict pytest exit {status}")
    return {"passed": passed, "failed": failed, "skipped": skipped, "errors": errors}


def run_checks(options: Options, repo: Path, env: dict[str, str], report: Report) -> int:
    try:
        env = {
            **env,
            "UV_CACHE_DIR": output("uv", "cache", "dir"),
            "UV_PYTHON_INSTALL_DIR": output("uv", "python", "dir"),
            "UV_OFFLINE": "1",
            "UV_PYTHON_DOWNLOADS": "never",
        }
        setup = command(SYNC, cwd=repo, env=env, capture=False)
        if setup.returncode:
            raise RunError(f"uv sync exited {setup.returncode}")
    except (RunError, OSError) as error:
        raise RunError(f"environment setup: {error}") from error

    python = str(repo / ".venv/bin/python")
    gate = command(
        (python, "tools/quality_gate.py", "--base", options.base), cwd=repo, env=env, capture=False
    )
    if gate.returncode not in (0, 1):
        raise RunError(f"quality gate exited {gate.returncode}")
    report["gate"] = "fail" if gate.returncode else "pass"
    if not options.tests:
        return gate.returncode
    junit = repo.parent / "junit.xml"
    tests = command(
        (
            python,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            f"--junitxml={junit}",
            "-m",
            OFFLINE_TESTS,
            "--",
            *options.tests,
        ),
        cwd=repo,
        env=env,
        timeout=options.timeout,
        capture=False,
    )
    report["tests"] = test_counts(junit, tests.returncode)
    return gate.returncode or tests.returncode


def check_clone(options: Options, common_dir: str, scratch: Path, report: Report) -> int:
    repo, home, child_temp = scratch / "repo", scratch / "home", scratch / "tmp"
    home.mkdir()
    child_temp.mkdir()
    env = {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(home), "TMPDIR": str(child_temp)}
    output("git", "clone", "--no-checkout", common_dir, str(repo), env=env)
    output("git", "remote", "remove", "origin", cwd=repo, env=env)
    base, candidate = options.base.lower(), options.candidate.lower()
    for sha in (base, candidate):
        if output("git", "cat-file", "-t", sha, cwd=repo, env=env) != "commit":
            raise RunError(f"{sha} is not a commit")
    merged = command(("git", "merge-tree", "--write-tree", base, candidate), cwd=repo, env=env)
    if merged.returncode == 1:
        sys.stderr.buffer.write(merged.stdout)
        return 2
    if merged.returncode:
        raise RunError(f"git merge-tree exited {merged.returncode}")
    tree = merged.stdout.decode().removesuffix("\n")
    if not SHA.fullmatch(tree):
        raise RunError("git merge-tree did not return a tree SHA")
    report["tree"] = tree
    checkout_head(base, candidate, tree, repo, env)
    validate_selectors(options.tests, repo)
    return run_checks(options, repo, env, report)


def run(options: Options, report: Report) -> int:
    if not base_is_current(options.repo, options.base.lower()):
        return 3
    common_dir = output("git", "rev-parse", "--path-format=absolute", "--git-common-dir")
    temp_root = os.environ.get("TMPDIR") or tempfile.gettempdir()
    scratch = Path(tempfile.mkdtemp(prefix="pr-combined-check-", dir=temp_root)).absolute()
    try:
        return check_clone(options, common_dir, scratch, report)
    finally:
        shutil.rmtree(scratch)


def main(argv: list[str]) -> int:
    try:
        options = parse_args(argv)
        report: Report = {
            "base": options.base,
            "candidate": options.candidate,
            "tree": None,
            "gate": None,
            "tests": None,
        }
        status = run(options, report)
    except (RunError, OSError, ValueError, expat.ExpatError) as error:
        print(f"pr-combined-check: {error}", file=sys.stderr)
        return 4
    print(json.dumps(report))
    return status


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
