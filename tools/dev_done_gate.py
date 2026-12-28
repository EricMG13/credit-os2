"""Gate a Claude subagent stop or an external writer's returned worktree."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import secrets
import signal
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from contextlib import AbstractContextManager, ExitStack, contextmanager, suppress
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory, TemporaryFile
from time import monotonic
from typing import IO, Any, TextIO, TypedDict, TypeGuard, Unpack
from xml.etree import ElementTree

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import dev_claude_activity as activity

REPO = Path(__file__).resolve().parents[1]
BUILDER_TYPES = ("mx-scaffold", "mx-feature")
TOKEN = re.compile(r"[A-Za-z0-9._-]{1,80}")
SHA = re.compile(r"[0-9a-f]{40}")
SEGMENT = re.compile(r"[A-Za-z0-9._-]+")
TERMINAL = ("passed", "GATE FAILED", "skipped", "error", "released")
TAIL_LIMIT = 4000
GATE_SECONDS = 540
Json = dict[str, Any]


class GateFailure(Exception):
    """A gate step failed and may be retried once."""


class Deadline(Exception):
    """The gate ran out of time."""


class EvidenceError(ValueError):
    """Persisted gate input does not match the evidence contract."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest(*parts: str) -> str:
    return sha256(json.dumps(parts, separators=(",", ":"), ensure_ascii=True).encode())


def read_json(path: Path) -> Json:
    return decode_json(path.read_bytes(), path.name)


def decode_json(raw: bytes, name: str) -> Json:
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise EvidenceError(f"expected an evidence object in {name}")
    return data


def read_optional(path: Path) -> Json | None:
    try:
        return read_json(path)
    except FileNotFoundError:
        return None


@contextmanager
def publish_text(path: Path, *, exclusive: bool = False) -> Iterator[IO[str]]:
    with NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False) as stream:
        temp = Path(stream.name)
        try:
            yield stream.file
            stream.close()
            if exclusive:
                os.link(temp, path)
            else:
                temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def write_json(path: Path, data: Json, *, exclusive: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with publish_text(path, exclusive=exclusive) as stream:
        json.dump(data, stream, ensure_ascii=True)
        stream.write("\n")


@contextmanager
def locked(path: Path, mode: int) -> Iterator[int]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as stream:
        fcntl.flock(stream, mode)
        # Closing, without LOCK_UN, lets a child retain the worktree lock.
        yield stream.fileno()


def global_lock(path: Path) -> AbstractContextManager[int]:
    return locked(path, fcntl.LOCK_EX)


@dataclass(frozen=True)
class Key:
    evidence: Path
    run: str
    attempt: str

    def __post_init__(self) -> None:
        if not all(TOKEN.fullmatch(value) for value in (self.run, self.attempt)):
            raise ValueError("run and attempt must each match [A-Za-z0-9._-]{1,80}")

    @property
    def digest(self) -> str:
        return digest(self.run, self.attempt)

    @property
    def identity(self) -> Json:
        return {"run": self.run, "attempt": self.attempt}

    def path(self, kind: str) -> Path:
        return self.evidence / f"{self.digest}.{kind}.json"

    def read(self, kind: str) -> Json | None:
        data = read_optional(self.path(kind))
        if data is not None:
            self.verify(kind, data)
        return data

    def verify(self, kind: str, data: Json) -> None:
        if (data.get("run"), data.get("attempt")) != (self.run, self.attempt):
            raise ValueError(f"{kind} evidence identity mismatch")

    def result(self) -> Json | None:
        data = self.read("result")
        if data is None:
            return None
        if data.get("status") in TERMINAL:
            # An ancillary schema defect cannot reopen a same-key terminal result.
            try:
                validate_result(data)
            except EvidenceError as exc:
                log(f"terminal result left unchanged: {exc}")
        else:
            validate_result(data)
        return data

    def publish(self, result: Json, *, repair_corrupt: bool = False) -> None:
        try:
            previous = self.result()
        except ValueError:
            if not repair_corrupt:
                raise
            previous = None
        if is_terminal(previous):
            raise ValueError("attempt already has a terminal result")
        self.verify("result", result)
        validate_result(result)
        write_json(self.path("result"), result)

    @classmethod
    def from_file(cls, path: Path, kind: str, data: Json) -> Key:
        run, attempt = data.get("run"), data.get("attempt")
        if not isinstance(run, str) or not isinstance(attempt, str):
            raise EvidenceError(f"invalid {kind} evidence identity")
        key = cls(path.parent, run, attempt)
        if key.path(kind) != path:
            raise ValueError(f"{kind} evidence identity mismatch")
        return key


def validate_binding(binding: Json) -> None:
    if not all(activity.hook_token(binding.get(field)) for field in ("session", "agent_id")):
        raise EvidenceError("invalid bound evidence identity")


def text_list(value: object) -> TypeGuard[list[str]]:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def valid_command(row: object) -> bool:
    return (
        isinstance(row, dict)
        and text_list(row.get("argv"))
        and isinstance(row.get("cwd"), str)
        and row.get("status") in ("ran", "not run", "timeout")
        and "exit_code" in row
        and (row["exit_code"] is None or type(row["exit_code"]) is int)
    )


def valid_counts(counts: object) -> bool:
    return (
        isinstance(counts, dict)
        and set(counts) == {"passed", "failed", "skipped"}
        and all(type(count) is int and count >= 0 for count in counts.values())
    )


def validate_result(data: Json) -> None:
    optional = (
        "agent_id",
        "writer",
        "worktree",
        "base",
        "head",
        "candidate_tree",
        "manifest_sha256",
        "skip",
        "reason",
    )
    if any(
        field not in data or not isinstance(data[field], (str, type(None))) for field in optional
    ):
        raise EvidenceError("malformed result text fields")
    if data.get("status") not in ("blocked", *TERMINAL):
        raise EvidenceError("malformed result status")
    claim = data.get("claim")
    tail = data.get("tail")
    if (
        type(claim) is not int
        or claim not in (1, 2)
        or not isinstance(tail, str)
        or len(tail) > TAIL_LIMIT
    ):
        raise EvidenceError("malformed result claim or tail")
    if not all(text_list(data.get(field)) for field in ("pytest", "vitest", "reports")):
        raise EvidenceError("malformed result test or report lists")
    commands, cases = data.get("commands"), data.get("cases")
    if not isinstance(commands, list) or not all(valid_command(row) for row in commands):
        raise EvidenceError("malformed result commands")
    if not isinstance(cases, dict) or not all(valid_counts(counts) for counts in cases.values()):
        raise EvidenceError("malformed result cases")


def is_terminal(result: Json | None) -> bool:
    return result is not None and result["status"] in TERMINAL


def worktree_lock(evidence: Path, root: Path) -> Path:
    return evidence / "worktrees" / f"{sha256(str(root).encode())}.lock"


def manifest_root(manifest: Json) -> Path:
    raw = manifest.get("worktree")
    if not isinstance(raw, str) or not Path(raw).is_absolute():
        raise ValueError("malformed manifest worktree")
    return Path(raw)


def test_entries(ids: object, *, web: bool) -> list[str]:
    if not isinstance(ids, list):
        raise EvidenceError("malformed manifest test list")
    validated: list[str] = []
    for entry in ids:
        if not isinstance(entry, str) or not valid_test(entry, web=web):
            raise EvidenceError("invalid manifest test path or node syntax")
        validated.append(entry)
    return validated


def valid_test(entry: str, *, web: bool) -> bool:
    file, separator, node = entry.partition("::")
    parts = file.split("/")
    if not all(SEGMENT.fullmatch(part) and part not in (".", "..") for part in parts):
        return False
    if web:
        return (
            not separator
            and len(parts) >= 3
            and parts[:2] == ["web", "src"]
            and re.fullmatch(r".+\.test\.tsx?", parts[-1]) is not None
        )
    return (
        len(parts) >= 2
        and parts[0] in ("tests", "proof")
        and file.endswith(".py")
        and (not separator or re.fullmatch(r"[!-~]+", node) is not None)
    )


def environment() -> dict[str, str]:
    return {name: os.environ[name] for name in ("PATH", "HOME", "TMPDIR") if name in os.environ}


def command_timeout(deadline: float, *, reserve: float = 20) -> float:
    remaining = deadline - monotonic() - reserve
    if remaining <= 0:
        raise Deadline("deadline")
    return min(300, remaining)


class LaunchOptions(TypedDict):
    cwd: Path
    env: dict[str, str]
    pass_fds: tuple[int, ...]


def execute(
    argv: list[str],
    timeout: float,
    *,
    stdout: IO[bytes] | None = None,
    **launch: Unpack[LaunchOptions],
) -> tuple[int, str]:
    with TemporaryFile() as output:
        child = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=output if stdout is None else stdout,
            stderr=output,
            start_new_session=True,
            **launch,
        )
        try:
            code = child.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            with suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGKILL)
            child.wait(timeout=10)
            raise
        length = output.tell()
        output.seek(max(0, length - TAIL_LIMIT))
        return code, output.read().decode("utf-8", errors="replace")


def run_command(
    argv: list[str], cwd: Path, env: dict[str, str], fd: int, timeout: float
) -> tuple[int, str]:
    return execute(argv, timeout, cwd=cwd, env=env, pass_fds=(fd,))


@dataclass(frozen=True)
class Git:
    root: Path
    deadline: float
    fd: int | None = None

    def run(
        self, *args: str, index: Path | None = None, stdout: IO[bytes] | None = None
    ) -> tuple[int, str]:
        env = environment()
        if index is not None:
            env["GIT_INDEX_FILE"] = str(index)
        fds = () if self.fd is None else (self.fd,)
        try:
            return execute(
                ["git", *args],
                command_timeout(self.deadline, reserve=0),
                stdout=stdout,
                cwd=self.root,
                env=env,
                pass_fds=fds,
            )
        except subprocess.TimeoutExpired as exc:
            raise Deadline("deadline") from exc

    def output(self, *args: str, index: Path | None = None) -> str:
        with TemporaryFile() as stdout:
            code, stderr = self.run(*args, index=index, stdout=stdout)
            if code:
                raise GateFailure(f"git {' '.join(args)} failed: {stderr.strip()}")
            stdout.seek(0)
            return stdout.read().decode("utf-8", errors="replace").rstrip("\n")

    def path(self, flag: str) -> Path:
        return Path(self.output("rev-parse", "--path-format=absolute", flag)).resolve()

    def snapshot(self, manifest: Path) -> tuple[str, str, str]:
        head = self.output("rev-parse", "HEAD")
        with TemporaryDirectory(dir=manifest.parent, prefix="done-gate-index-") as directory:
            index = Path(directory) / "index"
            self.output("read-tree", head, index=index)
            self.output("add", "-A", "--", ".", index=index)
            tree = self.output("write-tree", index=index)
        return head, tree, sha256(manifest.read_bytes())


def arm_manifest(args: argparse.Namespace, key: Key, database: Path) -> Json:
    path = Path(args.worktree)
    if not path.is_absolute():
        raise ValueError("worktree must be an absolute path")
    root = path.resolve()
    deadline = monotonic() + GATE_SECONDS
    git = Git(root, deadline)
    git_dir = git.path("--git-dir")
    common = git.path("--git-common-dir")
    if (
        root != git.path("--show-toplevel")
        or git_dir == common
        or common != Git(REPO, deadline).path("--git-common-dir")
        or any(location.resolve().is_relative_to(root) for location in (database, key.evidence))
    ):
        raise ValueError(
            "worktree must be a separate linked worktree of the coordinator repository"
        )
    if not SHA.fullmatch(args.base) or git.output("cat-file", "-t", args.base) != "commit":
        raise ValueError("base must be a full 40-character commit SHA")
    if args.session is not None:
        if not activity.hook_token(args.session) or args.agent_type not in BUILDER_TYPES:
            raise ValueError("use the exact Claude session ID and builder agent type")
    elif args.agent_type is not None or not args.external.strip():
        raise ValueError("use --external with a writer label, or --session with --agent-type")
    pytest_ids = test_entries(args.pytest, web=False)
    vitest_files = test_entries(args.vitest, web=True)
    if args.skip is not None and (pytest_ids or vitest_files or not args.skip.strip()):
        raise ValueError("--skip requires a reason and cannot accompany named tests")
    return key.identity | {
        "worktree": str(root),
        "git_dir": str(git_dir),
        "nonce": secrets.token_hex(16),
        "base": args.base,
        "pytest": pytest_ids,
        "vitest": vitest_files,
        "skip": args.skip,
        "session": args.session,
        "agent_type": args.agent_type,
        "external": args.external,
    }


def scanned_manifests(evidence: Path) -> Iterator[tuple[Path, Json]]:
    for path in evidence.glob("*.manifest.json"):
        try:
            manifest = read_json(path)
        except ValueError as exc:
            diagnostic(evidence, EvidenceError(f"skipping undecodable manifest {path.name}: {exc}"))
            continue
        yield path, manifest


def available_for_arm(key: Key, manifest: Json) -> None:
    if any(key.path(kind).exists() for kind in ("manifest", "bound", "result")):
        raise ValueError("run and attempt key already used")
    for path, other in scanned_manifests(key.evidence):
        same_session = manifest["session"] is not None and (
            other.get("session"),
            other.get("agent_type"),
        ) == (manifest["session"], manifest["agent_type"])
        same_root = other.get("worktree") == manifest["worktree"]
        if (same_session or same_root) and not is_terminal(
            Key.from_file(path, "manifest", other).result()
        ):
            raise ValueError("session and agent type or worktree has an unfinished manifest")


def arm(args: argparse.Namespace, key: Key, database: Path) -> None:
    manifest = arm_manifest(args, key, database)
    with (
        global_lock(key.evidence / "lock"),
        locked(worktree_lock(key.evidence, manifest_root(manifest)), fcntl.LOCK_EX | fcntl.LOCK_NB),
    ):
        available_for_arm(key, manifest)
        nonce = Path(manifest["git_dir"]) / f"done-gate-{key.digest}"
        # An earlier arm can die after writing a nonce and before publishing its manifest.
        # With both locks held and the key unused, replacing that nonce is safe.
        with publish_text(nonce) as stream:
            stream.write(manifest["nonce"])
        write_json(key.path("manifest"), manifest, exclusive=True)


@dataclass(frozen=True)
class Identity:
    session: str
    role: str
    agent: str

    @property
    def fields(self) -> Json:
        return {"session": self.session, "agent_id": self.agent}

    @property
    def digest(self) -> str:
        return digest(self.session, self.agent)

    def matches(self, manifest: Json) -> bool:
        return (manifest.get("session"), manifest.get("agent_type")) == (self.session, self.role)

    def owns(self, binding: Json) -> bool:
        return (binding.get("session"), binding.get("agent_id")) == (self.session, self.agent)


def unfinished(evidence: Path, identity: Identity) -> Iterator[Key]:
    for path, manifest in scanned_manifests(evidence):
        if identity.matches(manifest):
            key = Key.from_file(path, "manifest", manifest)
            if not is_terminal(key.result()):
                yield key


def seen(index: Path, identity: Identity) -> bool:
    entry = read_optional(index)
    if entry is None:
        return False
    if not identity.owns(entry):
        raise ValueError("agent index evidence identity mismatch")
    return True


def start(evidence: Path, identity: Identity) -> str | None:
    index = evidence / "agents" / f"{identity.digest}.json"
    with global_lock(evidence / "lock"):
        if seen(index, identity):
            return None
        existing = selected_binding(evidence, identity)
        if existing is not None:
            return reconcile_start(existing, identity, index)
        key = next(unfinished(evidence, identity), None)
        if key is None:
            write_json(index, identity.fields | {"key": None})
            return identity.role
        if key.read("bound") is not None:
            write_json(index, identity.fields | {"key": None})
            return None
        write_json(key.path("bound"), key.identity | identity.fields, exclusive=True)
        write_json(index, identity.fields | {"key": key.digest})
        return identity.role


@dataclass(frozen=True)
class Binding:
    key: Key
    fault: ValueError | None = None


def recover_binding_key(path: Path, session: str) -> Key:
    sibling = path.with_name(path.name.removesuffix(".bound.json") + ".manifest.json")
    manifest = read_json(sibling)
    key = Key.from_file(sibling, "manifest", manifest)
    native_role(manifest, session)
    return key


def binding_from_file(path: Path, data: Json, identity: Identity) -> Binding:
    try:
        return Binding(Key.from_file(path, "bound", data))
    except ValueError as fault:
        try:
            key = recover_binding_key(path, identity.session)
        except (OSError, ValueError) as unverified:
            raise fault from unverified
        return Binding(key, fault)


def selected_binding(evidence: Path, identity: Identity) -> Binding | None:
    selected = None
    for path in evidence.glob("*.bound.json"):
        try:
            data = read_json(path)
        except ValueError as exc:
            log(f"skipping undecodable binding {path.name}: {exc}")
            continue
        if not identity.owns(data):
            continue
        if selected is not None:
            raise EvidenceError("multiple stored bindings for the same hook identity")
        selected = binding_from_file(path, data, identity)
    return selected


def optional_text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def result_tests(value: object) -> list[str]:
    return value if text_list(value) else []


def initial_result(key: Key, manifest: Json, claim: int, agent: str | None = None) -> Json:
    return key.identity | {
        "status": "error",
        "agent_id": agent,
        "writer": optional_text(manifest.get("external")),
        "worktree": optional_text(manifest.get("worktree")),
        "base": optional_text(manifest.get("base")),
        "head": None,
        "candidate_tree": None,
        "manifest_sha256": None,
        "pytest": result_tests(manifest.get("pytest")),
        "vitest": result_tests(manifest.get("vitest")),
        "skip": optional_text(manifest.get("skip")),
        "claim": claim,
        "reports": [],
        "cases": {},
        "commands": [],
        "reason": None,
        "tail": "",
    }


def validate_manifest(manifest: Json) -> tuple[list[str], list[str]]:
    git_dir, nonce, base = (manifest.get(name) for name in ("git_dir", "nonce", "base"))
    if (
        not isinstance(git_dir, str)
        or not Path(git_dir).is_absolute()
        or not isinstance(nonce, str)
        or re.fullmatch(r"[0-9a-f]{32}", nonce) is None
        or not isinstance(base, str)
        or SHA.fullmatch(base) is None
    ):
        raise ValueError("malformed manifest Git identity or base")
    pytest_ids = test_entries(manifest.get("pytest"), web=False)
    vitest_files = test_entries(manifest.get("vitest"), web=True)
    skip = manifest.get("skip")
    if "skip" not in manifest or (
        skip is not None
        and (not isinstance(skip, str) or not skip.strip() or pytest_ids or vitest_files)
    ):
        raise ValueError("malformed manifest skip")
    validate_manifest_writer(manifest)
    return pytest_ids, vitest_files


def validate_manifest_writer(manifest: Json) -> None:
    if not {"session", "agent_type", "external"}.issubset(manifest):
        raise ValueError("malformed manifest writer")
    session, role, external = (manifest[name] for name in ("session", "agent_type", "external"))
    if session is None and role is None and isinstance(external, str) and external.strip():
        return
    if activity.hook_token(session) and role in BUILDER_TYPES and external is None:
        return
    raise ValueError("malformed manifest writer")


def native_role(manifest: Json, session: str) -> str:
    validate_manifest_writer(manifest)
    role = manifest["agent_type"]
    if manifest["session"] != session or not isinstance(role, str):
        raise EvidenceError("bound manifest session or writer mismatch")
    return role


def verify_identity(git: Git, key: Key, manifest: Json) -> None:
    try:
        git_dir = git.path("--git-dir")
        nonce = git_dir / f"done-gate-{key.digest}"
        if (
            git.root == git.path("--show-toplevel")
            and str(git_dir) == manifest["git_dir"]
            and nonce.read_text(encoding="utf-8") == manifest["nonce"]
        ):
            return
    except (FileNotFoundError, GateFailure, UnicodeError) as exc:
        raise GateFailure("worktree changed since arm") from exc
    raise GateFailure("worktree changed since arm")


def verify_named(root: Path, entries: list[str]) -> None:
    for entry in entries:
        name = entry.partition("::")[0]
        path = (root / name).resolve()
        if not path.is_relative_to(root):
            raise GateFailure(f"named test outside worktree: {name}")
        if not path.is_file():
            raise GateFailure(f"named test missing: {name}")


@dataclass(frozen=True)
class Step:
    argv: list[str]
    cwd: Path
    report: Path | None = None
    named: tuple[str, ...] = ()

    def record(self) -> Json:
        return {"argv": self.argv, "cwd": str(self.cwd), "status": "not run", "exit_code": None}


def report_suffix() -> str:
    return secrets.token_hex(16)


def steps_for(
    key: Key, root: Path, result: Json, pytest_ids: list[str], vitest_files: list[str]
) -> list[Step]:
    steps = [
        Step(
            [
                "uv",
                "run",
                "python",
                "tools/quality_gate.py",
                "--checks",
                "code",
                "--base",
                result["base"],
            ],
            root,
        )
    ]
    if not (pytest_ids or vitest_files):
        return steps
    base = key.evidence / "reports" / f"{key.digest}-{result['claim']}-{report_suffix()}"
    base.parent.mkdir(parents=True, exist_ok=True)
    if pytest_ids:
        xml = base.with_suffix(".xml")
        steps.append(
            Step(
                [
                    "uv",
                    "run",
                    "pytest",
                    "-q",
                    "-m",
                    "not live and not slow",
                    "-o",
                    "junit_family=xunit1",
                    f"--junitxml={xml}",
                    *pytest_ids,
                ],
                root,
                xml,
                tuple(pytest_ids),
            )
        )
    if vitest_files:
        report = base.with_suffix(".json")
        steps.append(
            Step(
                [
                    "npx",
                    "--no-install",
                    "vitest",
                    "run",
                    "--reporter=json",
                    f"--outputFile={report}",
                    *(name.removeprefix("web/") for name in vitest_files),
                ],
                root / "web",
                report,
                tuple(vitest_files),
            )
        )
    return steps


def pytest_node_matches(case: ElementTree.Element, item: str) -> bool:
    name, bracket, parameters = item.partition("[")
    file, *pieces = name.split("::")
    if case.get("file") != file:
        return False
    if not pieces:
        return True
    classname = ".".join([file.removesuffix(".py").replace("/", "."), *pieces[:-1]])
    expected = pieces[-1]
    actual = case.get("name", "")
    if case.get("classname") != classname:
        return False
    if bracket:
        return actual == expected + bracket + parameters
    return actual == expected or (actual.startswith(expected + "[") and actual.endswith("]"))


def junit_status(case: ElementTree.Element) -> str:
    if any(child.tag in ("failure", "error") for child in case):
        return "failed"
    return "skipped" if case.find("skipped") is not None else "passed"


def count_statuses(statuses: Iterator[str]) -> dict[str, int]:
    counts = {"passed": 0, "failed": 0, "skipped": 0}
    for status in statuses:
        counts[status if status in ("passed", "failed") else "skipped"] += 1
    return counts


def pytest_cases(path: Path, named: tuple[str, ...]) -> dict[str, dict[str, int]]:
    cases = ElementTree.parse(path).findall(".//testcase")
    return {
        item: count_statuses(
            junit_status(case) for case in cases if pytest_node_matches(case, item)
        )
        for item in named
    }


def vitest_assertions(test: object, cwd: Path) -> tuple[Path, list[str]]:
    if not isinstance(test, dict) or not isinstance(test.get("name"), str):
        raise EvidenceError("malformed Vitest test result")
    assertions = test.get("assertionResults")
    if not isinstance(assertions, list):
        raise EvidenceError("malformed Vitest assertions")
    statuses = []
    for assertion in assertions:
        if not isinstance(assertion, dict) or not isinstance(
            status := assertion.get("status"), str
        ):
            raise EvidenceError("malformed Vitest assertion status")
        statuses.append(status)
    return (cwd / test["name"]).resolve(), statuses


def vitest_cases(path: Path, step: Step) -> dict[str, dict[str, int]]:
    rows = read_json(path).get("testResults")
    if not isinstance(rows, list):
        raise EvidenceError("malformed Vitest test results")
    by_path: dict[Path, list[str]] = {}
    for row in rows:
        filename, statuses = vitest_assertions(row, step.cwd)
        by_path.setdefault(filename, []).extend(statuses)
    return {
        item: count_statuses(iter(by_path.get((step.cwd.parent / item).resolve(), [])))
        for item in step.named
    }


def require_report(step: Step, report: Path, result: Json) -> None:
    try:
        if report.suffix == ".xml":
            cases = pytest_cases(report, step.named)
        else:
            cases = vitest_cases(report, step)
    except (OSError, ValueError, ElementTree.ParseError) as exc:
        raise GateFailure(f"named test not run: {step.named[0]}") from exc
    result["reports"].append(str(report))
    result["cases"].update(cases)
    for name, counts in cases.items():
        must_pass_all = report.suffix == ".xml" and "::" in name
        if not counts["passed"] or counts["failed"] or (must_pass_all and counts["skipped"]):
            raise GateFailure(f"named test not run: {name}")


def run_step(step: Step, row: Json, result: Json, git: Git) -> None:
    report = step.report
    if report is not None and os.path.lexists(report):
        raise GateFailure(f"named test not run: {step.named[0]}")
    if git.fd is None:
        raise ValueError("gate command requires a held worktree lock")
    timeout = command_timeout(git.deadline)
    try:
        code, output = run_command(step.argv, step.cwd, environment(), git.fd, timeout)
    except subprocess.TimeoutExpired as exc:
        row["status"] = "timeout"
        raise Deadline("deadline") from exc
    row.update(status="ran", exit_code=code)
    result["tail"] = (result["tail"] + output)[-TAIL_LIMIT:]
    if code:
        raise GateFailure(output.strip() or f"{step.argv[0]} exited {code}")
    if report is not None:
        require_report(step, report, result)


def final_check(git: Git, key: Key, manifest: Json, before: tuple[str, str, str]) -> None:
    try:
        verify_identity(git, key, manifest)
        if git.snapshot(key.path("manifest")) == before:
            return
    except (FileNotFoundError, GateFailure) as exc:
        raise GateFailure("worktree changed during gate") from exc
    raise GateFailure("worktree changed during gate")


def gate_steps(claim: Claim, result: Json, git: Git, named: tuple[list[str], list[str]]) -> None:
    key, manifest = claim.key, claim.manifest
    pytest_ids, vitest_files = named
    verify_identity(git, key, manifest)
    code, _ = git.run("merge-base", "--is-ancestor", manifest["base"], "HEAD")
    if code:
        raise GateFailure("base not an ancestor of HEAD")
    verify_named(git.root, pytest_ids + vitest_files)
    before = git.snapshot(key.path("manifest"))
    result["head"], result["candidate_tree"], result["manifest_sha256"] = before
    if before[2] != claim.manifest_hash:
        raise GateFailure("worktree changed during gate")
    if vitest_files and not (git.root / "web/node_modules").is_dir():
        raise ValueError("web/node_modules absent for named vitest tests")
    steps = steps_for(key, git.root, result, pytest_ids, vitest_files)
    rows = [step.record() for step in steps]
    result["commands"] = rows
    try:
        for step, row in zip(steps, rows, strict=True):
            run_step(step, row, result, git)
    except GateFailure:
        final_check(git, key, manifest, before)
        raise
    final_check(git, key, manifest, before)


def log(reason: str) -> None:
    print(f"Done gate: {reason}", file=sys.stderr)


def error_result(result: Json, error: Exception) -> None:
    result.update(status="error", reason=str(error))
    log(result["reason"])


@dataclass(frozen=True)
class Claim:
    key: Key
    manifest: Json
    manifest_hash: str
    previous: Json | None
    root: Path | None
    fault: ValueError | None
    corrupt_result: bool

    def result(self, agent: str | None) -> Json:
        return initial_result(self.key, self.manifest, 1 if self.previous is None else 2, agent)

    def publish(self, result: Json) -> None:
        self.key.publish(result, repair_corrupt=self.corrupt_result)


def read_claim(key: Key) -> Claim:
    manifest: Json = {}
    previous = root = fault = None
    corrupt_result = False
    manifest_hash = ""
    try:
        previous = key.result()
    except ValueError as exc:
        fault, corrupt_result = exc, True
    try:
        path = key.path("manifest")
        raw = path.read_bytes()
        manifest = decode_json(raw, path.name)
        root = manifest_root(manifest)
        key.verify("manifest", manifest)
        manifest_hash = sha256(raw)
    except (FileNotFoundError, ValueError) as exc:
        fault = EvidenceError(f"malformed manifest: {exc}")
    return Claim(key, manifest, manifest_hash, previous, root, fault, corrupt_result)


def read_bound_claim(binding: Binding, identity: Identity) -> tuple[Claim, str]:
    claim = read_claim(binding.key)
    try:
        role = native_role(claim.manifest, identity.session)
    except ValueError as fault:
        return replace(claim, fault=binding.fault or claim.fault or fault), identity.role
    return replace(claim, fault=binding.fault or claim.fault), role


def reconcile_start(binding: Binding, identity: Identity, index: Path) -> str | None:
    claim, role = read_bound_claim(binding, identity)
    if is_terminal(claim.previous):
        return None
    if claim.fault is not None:
        if claim.root is None:
            publish_claim_error(claim, identity.agent)
        else:
            with locked(
                worktree_lock(binding.key.evidence, claim.root), fcntl.LOCK_EX | fcntl.LOCK_NB
            ):
                publish_claim_error(claim, identity.agent)
        return None
    write_json(index, identity.fields | {"key": binding.key.digest})
    return role


def run_gate(claim: Claim, result: Json, git: Git, active: bool) -> None:
    try:
        if claim.fault is not None:
            raise claim.fault
        named = validate_manifest(claim.manifest)
        if claim.manifest["skip"] is not None:
            result.update(status="skipped", reason=claim.manifest["skip"])
            return
        gate_steps(claim, result, git, named)
    except GateFailure as exc:
        status = "blocked" if not active and result["claim"] == 1 else "GATE FAILED"
        result.update(status=status, reason=str(exc))
    except (OSError, ValueError, Deadline) as exc:
        error_result(result, exc)
    else:
        result["status"] = "passed"


def finish_claim(claim: Claim, git: Git, *, agent: str | None = None, active: bool = False) -> Json:
    result = claim.result(agent)
    run_gate(claim, result, git, active)
    with global_lock(claim.key.evidence / "lock"):
        claim.publish(result)
    return result


def publish_claim_error(claim: Claim, agent: str | None = None) -> Json:
    result = claim.result(agent)
    error_result(result, claim.fault or EvidenceError("malformed manifest worktree"))
    claim.publish(result)
    return result


def claim_fd(resources: ExitStack, evidence: Path, root: Path) -> int:
    return resources.enter_context(
        locked(worktree_lock(evidence, root), fcntl.LOCK_EX | fcntl.LOCK_NB)
    )


def unarmed(evidence: Path, identity: Identity) -> bool:
    log("builder stop has no done-gate binding")
    write_json(evidence / "unarmed" / f"{identity.digest}.json", identity.fields)
    return next(unfinished(evidence, identity), None) is None


def stop(evidence: Path, identity: Identity, active: bool, deadline: float) -> str | None:
    with ExitStack() as worktree:
        with global_lock(evidence / "lock"):
            binding = selected_binding(evidence, identity)
            if binding is None:
                return identity.role if unarmed(evidence, identity) else None
            claim, role = read_bound_claim(binding, identity)
            if is_terminal(claim.previous):
                return None
            root = claim.root
            if root is None:
                publish_claim_error(claim, identity.agent)
                return role
            try:
                fd = claim_fd(worktree, evidence, root)
            except BlockingIOError:
                return None
        result = finish_claim(claim, Git(root, deadline, fd), agent=identity.agent, active=active)
    if result["status"] == "blocked":
        print(json.dumps({"decision": "block", "reason": result["reason"]}))
        return None
    return role


def check(key: Key, deadline: float) -> Json:
    with ExitStack() as worktree:
        with global_lock(key.evidence / "lock"):
            if not key.path("manifest").exists():
                raise ValueError("manifest does not exist")
            claim = read_claim(key)
            if claim.manifest.get("session") is not None or key.path("bound").exists():
                raise ValueError("check requires an external manifest")
            if claim.previous is not None and is_terminal(claim.previous):
                validate_result(claim.previous)
                return claim.previous
            root = claim.root
            if root is None:
                return publish_claim_error(claim)
            fd = claim_fd(worktree, key.evidence, root)
        return finish_claim(claim, Git(root, deadline, fd))


def release(key: Key, reason: str) -> None:
    with global_lock(key.evidence / "lock"):
        manifest = key.read("manifest")
        if manifest is None or is_terminal(key.result()):
            raise ValueError("release requires an unfinished manifest")
        with locked(
            worktree_lock(key.evidence, manifest_root(manifest)), fcntl.LOCK_EX | fcntl.LOCK_NB
        ):
            agent_id = None
            try:
                binding = key.read("bound")
                if binding is not None:
                    validate_binding(binding)
                    agent_id = binding["agent_id"]
            except ValueError as exc:
                log(f"releasing without agent identity: {exc}")
            result = initial_result(key, manifest, 1, agent_id)
            result.update(status="released", reason=reason)
            key.publish(result)


def diagnostic(evidence: Path, cause: Exception) -> None:
    log(str(cause))
    try:
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
        write_json(
            evidence / "diagnostics" / f"{timestamp}-{os.getpid()}.json", {"reason": str(cause)}
        )
    except OSError as exc:
        log(str(exc))


def forward(database: Path, payload: object) -> None:
    try:
        activity.record_hook(payload, database)
    except (OSError, ValueError, sqlite3.Error) as exc:
        log(f"Development activity unavailable: {exc}")


def handle_hook(database: Path, stream: TextIO, deadline: float | None = None) -> int:
    if deadline is None:
        deadline = monotonic() + GATE_SECONDS
    evidence = database.parent / "done-gate"
    try:
        payload = json.load(stream)
    except (OSError, ValueError) as exc:
        diagnostic(evidence, exc)
        return 0
    body = payload if isinstance(payload, dict) else {}
    event = body.get("hook_event_name")
    identity = Identity(
        *(activity.hook_token(body.get(name)) for name in ("session_id", "agent_type", "agent_id"))
    )
    if not all((identity.session, identity.role, identity.agent)):
        diagnostic(evidence, ValueError("invalid hook identity"))
        forward(database, payload)
    elif identity.role not in BUILDER_TYPES or event not in ("SubagentStart", "SubagentStop"):
        forward(database, payload)
    else:
        try:
            if event == "SubagentStart":
                agreed = start(evidence, identity)
            else:
                agreed = stop(evidence, identity, body.get("stop_hook_active") is True, deadline)
        except (OSError, ValueError) as exc:
            diagnostic(evidence, exc)
        else:
            if agreed is not None:
                forward(database, body | {"agent_type": agreed})
    return 0


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("hook")
    arm_args = commands.add_parser("arm")
    check_args = commands.add_parser("check")
    release_args = commands.add_parser("release")
    for command in (arm_args, check_args, release_args):
        command.add_argument("--run", required=True)
        command.add_argument("--attempt", required=True)
    arm_args.add_argument("--worktree", required=True)
    arm_args.add_argument("--base", required=True)
    arm_args.add_argument("--pytest", nargs="+", action="extend", default=[])
    arm_args.add_argument("--vitest", nargs="+", action="extend", default=[])
    arm_args.add_argument("--skip")
    context = arm_args.add_mutually_exclusive_group(required=True)
    context.add_argument("--session")
    context.add_argument("--external")
    arm_args.add_argument("--agent-type", choices=BUILDER_TYPES)
    release_args.add_argument("--reason", required=True)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    deadline = monotonic() + GATE_SECONDS
    args = parse_args(argv)
    try:
        database = activity.hook_database(args.db).resolve()
        if args.command == "hook":
            return handle_hook(database, sys.stdin, deadline)
        key = Key(database.parent / "done-gate", args.run, args.attempt)
        if args.command == "arm":
            arm(args, key, database)
        elif args.command == "release":
            release(key, args.reason)
        else:
            result = check(key, deadline)
            if result["reason"]:
                log(result["reason"])
            return {"passed": 0, "blocked": 1, "GATE FAILED": 1}.get(result["status"], 2)
    except (OSError, ValueError, subprocess.CalledProcessError, GateFailure, Deadline) as exc:
        log(str(exc))
        return 0 if args.command == "hook" else 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
