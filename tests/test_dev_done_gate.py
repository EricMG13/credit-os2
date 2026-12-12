"""White-box done-gate cases. The black-box cases are frozen probes in the answer-key folder."""

from __future__ import annotations

import argparse
import contextlib
import errno
import fcntl
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from select import select
from threading import Event
from typing import Any, TypedDict, Unpack
from xml.etree import ElementTree

import pytest

from tools import dev_done_gate as gate
from tools.dev_dashboard import dashboard
from tools.dev_ledger import connect, launch_run, start_run

REPO = Path(__file__).resolve().parents[1]
SESSION = "session-fixture"
ROLE = "mx-feature"
PYTEST_FILE = "tests/test_a.py"
PYTEST_NODE = PYTEST_FILE + "::test_ok"
WEB_A = "web/src/x/A.test.ts"
WEB_B = "web/src/x/B.test.ts"
P1 = {"passed": 1, "failed": 0, "skipped": 0}
P2 = {"passed": 2, "failed": 0, "skipped": 0}
S1 = {"passed": 0, "failed": 0, "skipped": 1}
ZERO = {"passed": 0, "failed": 0, "skipped": 0}
XML_OK = '<testcase file="tests/test_a.py" classname="tests.test_a" name="test_ok"/>'
TIMEOUT = 30


def git(root: Path, *args: str, env: dict[str, str] | None = None) -> str:
    return subprocess.check_output(
        ["git", *args], cwd=root, env=env, text=True, timeout=TIMEOUT
    ).strip()


def digest(*parts: str) -> str:
    return hashlib.sha256(
        json.dumps(list(parts), separators=(",", ":"), ensure_ascii=True).encode()
    ).hexdigest()


def read(path: Path) -> dict[str, Any]:
    return dict(json.loads(path.read_bytes()))


def payload(event: str, agent: str = "agent-A", **extra: Any) -> dict[str, Any]:
    return {
        "hook_event_name": "Subagent" + event,
        "session_id": SESSION,
        "agent_type": ROLE,
        "agent_id": agent,
        "cwd": str(REPO),
        "stop_hook_active": False,
        "agent_transcript_path": "/private/transcript",
        "last_assistant_message": "private content",
        "background_tasks": [],
        "session_crons": [],
    } | extra


class ArmOptions(TypedDict, total=False):
    root: Path
    base: str
    session: str
    external: str
    role: str
    skip: str


class ResultOptions(TypedDict, total=False):
    agent: str | None
    snapshot: tuple[str, str, str]


class Fixture:
    def __init__(self, tmp: Path, capsys: pytest.CaptureFixture[str]) -> None:
        self.tmp = tmp
        self.db = tmp / "ledger" / "custom.sqlite"
        self.evidence = self.db.parent / "done-gate"
        self.base = git(REPO, "rev-parse", "HEAD")
        self.capsys = capsys
        self.roots: list[Path] = []
        self.root = self.worktree("builder")
        self.run = "fixture"
        self.inputs: dict[tuple[str, str], dict[str, Any]] = {}

    def worktree(self, name: str) -> Path:
        root = (self.tmp / name).resolve()
        git(REPO, "worktree", "add", "--detach", str(root), self.base)
        self.roots.append(root)
        return root

    def cli(self, *args: str) -> int:
        return gate.main(["--db", str(self.db), *args])

    def arm(
        self,
        attempt: str = "A",
        *,
        tests: tuple[str, ...] = (),
        web: tuple[str, ...] = (),
        **options: Unpack[ArmOptions],
    ) -> int:
        external, skip = options.get("external"), options.get("skip")
        root, base = options.get("root", self.root), options.get("base", self.base)
        session, role = options.get("session", SESSION), options.get("role", ROLE)
        identity = (
            ["--external", external] if external else ["--session", session, "--agent-type", role]
        )
        code = self.cli(
            "arm",
            "--run",
            self.run,
            "--attempt",
            attempt,
            "--worktree",
            str(root),
            "--base",
            base,
            *identity,
            *(("--pytest", *tests) if tests else ()),
            *(("--vitest", *web) if web else ()),
            *(("--skip", skip) if skip is not None else ()),
        )
        if code == 0:
            self.inputs[self.run, attempt] = {
                "worktree": str(root),
                "base": base,
                "pytest": list(tests),
                "vitest": list(web),
                "skip": skip,
                "writer": external,
            }
        return code

    def hook(self, event: str, agent: str = "agent-A", **extra: Any) -> int:
        return gate.handle_hook(self.db, io.StringIO(json.dumps(payload(event, agent, **extra))))

    def call(self, event: str, agent: str = "agent-A", **extra: Any) -> pytest.CaptureResult[str]:
        assert self.hook(event, agent, **extra) == 0
        return self.capsys.readouterr()

    def file(self, kind: str, attempt: str = "A") -> Path:
        return self.evidence / f"{digest(self.run, attempt)}.{kind}.json"

    def index(self, agent: str, directory: str = "agents", session: str = SESSION) -> Path:
        return self.evidence / directory / f"{digest(session, agent)}.json"

    def lock(self, root: Path | None = None) -> Path:
        ident = hashlib.sha256(str(root or self.root).encode()).hexdigest()
        return self.evidence / "worktrees" / f"{ident}.lock"

    def result(
        self, status: str, attempt: str = "A", claim: int = 1, **options: Unpack[ResultOptions]
    ) -> dict[str, Any]:
        result = read(self.file("result", attempt))
        expected = self.inputs[self.run, attempt] | {
            "status": status,
            "run": self.run,
            "attempt": attempt,
            "claim": claim,
            "agent_id": options.get("agent", "agent-A"),
        }
        assert {name: result[name] for name in expected} == expected
        assert type(result["claim"]) is int
        assert isinstance(result["tail"], str) and len(result["tail"]) <= 4000
        if status == "passed":
            assert result["reason"] is None
        if "snapshot" in options:
            assert_snapshot(result, options["snapshot"])
        return result

    def write(self, path: str, body: str = "") -> Path:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
        return target

    def evidence_bytes(self) -> dict[Path, bytes]:
        return {path: path.read_bytes() for path in self.evidence.rglob("*.json")}

    def reserve(self, *attempts: str, db: Path | None = None) -> None:
        path = db or self.db
        path.parent.mkdir(parents=True, exist_ok=True)
        with (
            contextlib.closing(connect(path)) as ledger,
            ledger,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            start_run(
                ledger, argparse.Namespace(run=self.run, spec="s", plan="p", cap=0, workers=2)
            )
            ledger.execute(
                "INSERT INTO dispatch_policies VALUES(?,?)", (self.run, '{"client":"claude"}')
            )
            for attempt in attempts:
                launch_run(
                    ledger,
                    argparse.Namespace(
                        run=self.run,
                        id=attempt,
                        expected_revision=1,
                        reserve=0,
                        spec="s",
                        plan="p",
                        role="builder",
                    ),
                )

    def ledger_cli(self, script: str, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(REPO / "tools" / script), "--db", str(self.db), *args],
            cwd=REPO,
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            check=False,
        )

    def bind(self, attempt: str) -> int:
        return self.ledger_cli(
            "dev_claude_activity.py", "bind", self.run, attempt, SESSION, ROLE
        ).returncode

    def events(self) -> list[tuple[str, str, dict[str, Any]]]:
        with contextlib.closing(connect(self.db)) as db:
            return [
                (row["kind"], row["id"], json.loads(row["result"]))
                for row in db.execute(
                    "SELECT kind,id,result FROM events WHERE run=? "
                    "AND kind IN ('claude-start','claude-stop') ORDER BY rowid",
                    (self.run,),
                )
            ]

    def returned(self, attempt: str) -> None:
        code, page = dashboard(self.db, "/view/", {"run": [self.run]})
        assert code == 200
        assert f"<h4>{attempt}</h4><b>Awaiting verification</b>".encode() in page
        assert f"{attempt} · Claude agent returned".encode() in page
        assert b"Agent time" in page


@pytest.fixture
def fx(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Iterator[Fixture]:
    fixture = Fixture(tmp_path.resolve(), capsys)
    try:
        yield fixture
    finally:
        for path in reversed(fixture.roots):
            git(REPO, "worktree", "remove", "--force", str(path))


def start_event(attempt: str, agent: str) -> tuple[str, str, dict[str, str]]:
    return ("claude-start", f"claude-start:{attempt}", {"session": SESSION, "agent": agent})


def stop_event(attempt: str) -> tuple[str, str, dict[str, str]]:
    return ("claude-stop", f"claude-stop:{attempt}", {})


def allowed(out: pytest.CaptureResult[str]) -> None:
    if out.out:
        body = json.loads(out.out)
        assert isinstance(body, dict) and "decision" not in body


def blocked(out: pytest.CaptureResult[str], result: dict[str, Any], reason: str) -> None:
    assert reason in result["reason"]
    assert json.loads(out.out) == {"decision": "block", "reason": result["reason"]}


class CommandOptions(TypedDict, total=False):
    frame: dict[str, Any]
    status: str
    tests: tuple[str, ...]
    base: str


def command(
    fx: Fixture, tool: str, code: int | None, **options: Unpack[CommandOptions]
) -> dict[str, Any]:
    cwd = fx.root
    tests = options.get("tests", ())
    if tool == "G":
        argv = [
            "uv",
            "run",
            "python",
            "tools/quality_gate.py",
            "--checks",
            "code",
            "--base",
            options.get("base", fx.base),
        ]
    else:
        frame = options["frame"]
        report = next(
            Path(arg.split("=", 1)[1])
            for arg in frame["argv"]
            if arg.startswith(("--junitxml=", "--outputFile="))
        )
        assert report.parent == fx.evidence / "reports"
        if tool == "P":
            argv = [
                "uv",
                "run",
                "pytest",
                "-q",
                "-m",
                "not live and not slow",
                "-o",
                "junit_family=xunit1",
                f"--junitxml={report}",
                *tests,
            ]
        else:
            cwd /= "web"
            argv = [
                "npx",
                "--no-install",
                "vitest",
                "run",
                "--reporter=json",
                f"--outputFile={report}",
                *(str(Path(test).relative_to("web")) for test in tests),
            ]
    return {
        "argv": argv,
        "cwd": str(cwd),
        "status": options.get("status", "ran"),
        "exit_code": code,
    }


def assert_reports(fx: Fixture, result: dict[str, Any], *argv: list[str]) -> list[Path]:
    reports = []
    key = digest(fx.run, result["attempt"])
    for args in argv:
        flag, suffix = ("--junitxml=", "xml") if args[0] == "uv" else ("--outputFile=", "json")
        (value,) = (arg.removeprefix(flag) for arg in args if arg.startswith(flag))
        report = Path(value)
        assert report.parent == fx.evidence / "reports"
        assert re.fullmatch(rf"{key}-{result['claim']}-[0-9a-f]+\.{suffix}", report.name)
        if suffix == "xml":
            assert ElementTree.parse(report).getroot().tag == "testsuites"
        else:
            assert isinstance(read(report)["testResults"], list)
        reports.append(report)
    assert result["reports"] == [str(report) for report in reports]
    return reports


def assert_junit_node(report: Path, file: str, name: str) -> None:
    (case,) = ElementTree.parse(report).findall(".//testcase")
    assert (case.get("file"), case.get("classname"), case.get("name")) == (
        file,
        file.removesuffix(".py").replace("/", "."),
        name,
    )
    assert not {"failure", "error", "skipped"} & {child.tag for child in case}


def assert_gate_launch(
    fx: Fixture, result: dict[str, Any], calls: list[tuple[list[str], Path]]
) -> None:
    expected = command(fx, "G", 0)
    assert result["commands"] == [expected]
    assert calls == [(expected["argv"], fx.root)]


def activity_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> list[tuple[object, Path]]:
    calls: list[tuple[object, Path]] = []
    original = gate.activity.record_hook

    def observe(body: object, db: Path) -> None:
        calls.append((body, db))
        original(body, db)

    monkeypatch.setattr(gate.activity, "record_hook", observe)
    return calls


def xml(*cases: str) -> str:
    return "<testsuites><testsuite name='pytest'>" + "".join(cases) + "</testsuite></testsuites>"


def vitest(root: Path, *rows: tuple[str, str]) -> str:
    return json.dumps(
        {
            "testResults": [
                {
                    "name": str((root / path).resolve()),
                    "status": "passed",
                    "assertionResults": [
                        {
                            "status": status,
                            "title": "fixture assertion",
                            "fullName": "fixture assertion",
                            "ancestorTitles": [],
                            "failureMessages": [],
                        }
                    ],
                }
                for path, status in rows
            ]
        }
    )


def fake_commands(
    monkeypatch: pytest.MonkeyPatch,
    *,
    junit: str | None = None,
    web: str | None = None,
    hold: Callable[[], None] | None = None,
    web_exit: int = 0,
) -> list[tuple[list[str], Path]]:
    calls = []

    def execute(
        argv: list[str],
        cwd: Path,
        env: dict[str, str],
        fd: int,
        timeout: float,
    ) -> tuple[int, str]:
        calls.append((argv, cwd))
        for arg in argv:
            if arg.startswith("--junitxml=") and junit is not None:
                Path(arg.split("=", 1)[1]).write_text(junit, encoding="utf-8")
            if arg.startswith("--outputFile=") and web is not None:
                Path(arg.split("=", 1)[1]).write_text(web, encoding="utf-8")
        if argv[2:3] == ["python"] and hold is not None:
            hold()
        if argv[0] == "npx" and web_exit:
            return web_exit, "fixture vitest failed"
        return 0, ""

    monkeypatch.setattr(gate, "run_command", execute)
    return calls


def fresh_web(fx: Fixture, *paths: str) -> None:
    for path in paths:
        fx.write(path)
    (fx.root / "web/node_modules").mkdir(exist_ok=True)


def snapshot(fx: Fixture, attempt: str = "A") -> tuple[str, str, str]:
    index = fx.tmp / "oracle-index"
    index.unlink(missing_ok=True)
    env = dict(os.environ, GIT_INDEX_FILE=str(index))
    head = git(fx.root, "rev-parse", "HEAD")
    git(fx.root, "read-tree", head, env=env)
    git(fx.root, "add", "-A", "--", ".", env=env)
    tree = git(fx.root, "write-tree", env=env)
    return head, tree, hashlib.sha256(fx.file("manifest", attempt).read_bytes()).hexdigest()


def assert_snapshot(result: dict[str, Any], expected: tuple[str, str, str]) -> None:
    assert (result["head"], result["candidate_tree"], result["manifest_sha256"]) == expected


def assert_idle(result: dict[str, Any]) -> None:
    assert result["reports"] == [] and result["cases"] == {}
    assert all(
        row["status"] == "not run" and row["exit_code"] is None for row in result["commands"]
    )


def assert_locked(path: Path) -> None:
    with path.open("rb") as stream, pytest.raises(BlockingIOError):
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)


def test_k2_04_reviewers_only_forward_activity(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    fx.reserve("A")
    called = []
    real = gate.activity.record_hook

    def record(body: object, database: Path) -> None:
        called.append((body, database))
        real(body, database)

    monkeypatch.setattr(gate.activity, "record_hook", record)
    runs = fake_commands(monkeypatch)
    extra = {"agent_type": "mx-precise"}
    allowed(fx.call("Start", **extra))
    allowed(fx.call("Stop", **extra))
    assert called == [(payload(event, **extra), fx.db) for event in ("Start", "Stop")]
    assert not runs and not fx.evidence.exists() and fx.events() == []


def test_k2_06_missing_uv(fx: Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
    assert fx.arm() == 0
    allowed(fx.call("Start"))
    proof = snapshot(fx)
    attempts = []
    real = subprocess.Popen

    def spawn(argv: list[str], **kwargs: Any) -> Any:
        if argv[0] == "uv":
            attempts.append((argv, kwargs["cwd"]))
            raise FileNotFoundError(2, "No such file or directory", "uv")
        return real(argv, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", spawn)
    out = fx.call("Stop")
    allowed(out)
    result = fx.result("error", snapshot=proof)
    assert "uv" in out.err and "uv" in result["reason"]
    assert_idle(result)
    assert attempts == [(command(fx, "G", None)["argv"], fx.root)]


def test_k2_10_deadline_kills_process_group(fx: Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
    fx.write(PYTEST_FILE)
    fresh_web(fx, WEB_A)
    assert fx.arm(tests=(PYTEST_NODE,), web=(WEB_A,)) == 0
    allowed(fx.call("Start"))
    proof = snapshot(fx)
    now = 0.0
    timeouts = []
    processes = []
    killed = []
    real = subprocess.Popen

    class Process:
        def __init__(self, argv: list[str]) -> None:
            self.argv = argv
            self.pid = 122 if argv[2] == "pytest" else 121
            self.reaped = False

        def wait(self, timeout: float) -> int:
            timeouts.append((self.argv[2], timeout))
            if self.pid == 122 and not killed:
                raise subprocess.TimeoutExpired(self.argv, timeout)
            self.reaped = True
            return 0

    def spawn(argv: list[str], **kwargs: Any) -> Any:
        if argv[0] not in ("uv", "npx"):
            return real(argv, **kwargs)
        assert kwargs["start_new_session"] is True
        process = Process(argv)
        processes.append(process)
        return process

    real_timeout = gate.command_timeout

    def timeout(deadline: float, *, reserve: float = 20) -> float:
        nonlocal now
        if reserve:
            now = [40.0, 440.0][len(processes)]
        return real_timeout(deadline, reserve=reserve)

    monkeypatch.setattr(gate, "monotonic", lambda: now)
    monkeypatch.setattr(gate, "command_timeout", timeout)
    monkeypatch.setattr(subprocess, "Popen", spawn)
    monkeypatch.setattr(os, "killpg", lambda pid, sig: killed.append((pid, sig)))
    out = fx.call("Stop")
    allowed(out)
    result = fx.result("error", snapshot=proof)
    assert "deadline" in out.err and "deadline" in result["reason"]
    g, p, v = result["commands"]
    assert g == command(fx, "G", 0)
    assert p == command(fx, "P", None, frame=p, status="timeout", tests=(PYTEST_NODE,))
    assert v == command(fx, "V", None, frame=v, status="not run", tests=(WEB_A,))
    assert [process.argv for process in processes] == [g["argv"], p["argv"]]
    assert timeouts[:2] == [("python", 300), ("pytest", 80)]
    assert len(timeouts) == 3 and 0 < timeouts[-1][1] <= 20
    assert killed == [(122, 9)] and all(process.reaped for process in processes)
    assert result["reports"] == [] and result["cases"] == {}


@pytest.mark.parametrize("mixed", [False, True])
def test_k2_14_exact_argv_and_lock(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch, mixed: bool
) -> None:
    fresh_web(fx, WEB_A)
    fx.write(PYTEST_FILE)
    ids = (PYTEST_NODE,) if mixed else ()
    assert fx.arm(tests=ids, web=(WEB_A,)) == 0
    allowed(fx.call("Start"))
    proof = snapshot(fx)
    calls = []
    monkeypatch.setenv("TMPDIR", str(fx.tmp))
    fixture_env = {name: os.environ[name] for name in ("PATH", "HOME", "TMPDIR")}
    monkeypatch.setenv("EXTRA_PROVIDER_KEY", "private-fixture")
    real = subprocess.Popen

    class Process:
        def wait(self, timeout: float) -> int:
            return 0

    def spawn(argv: list[str], **kwargs: Any) -> Any:
        if argv[0] not in ("uv", "npx"):
            return real(argv, **kwargs)
        assert kwargs["env"] == fixture_env
        (fd,) = kwargs["pass_fds"]
        stat = fx.lock().stat()
        held = os.fstat(fd)
        assert (held.st_dev, held.st_ino) == (stat.st_dev, stat.st_ino)
        assert_locked(fx.lock())
        calls.append((argv, kwargs["cwd"]))
        for arg in argv:
            if arg.startswith("--junitxml="):
                Path(arg.split("=", 1)[1]).write_text(xml(XML_OK), encoding="utf-8")
            if arg.startswith("--outputFile="):
                report = vitest(fx.root, (WEB_A, "passed"))
                Path(arg.split("=", 1)[1]).write_text(report, encoding="utf-8")
        return Process()

    monkeypatch.setattr(subprocess, "Popen", spawn)
    allowed(fx.call("Stop"))
    result = fx.result("passed", snapshot=proof)
    expected = [command(fx, "G", 0)]
    if mixed:
        expected.append(command(fx, "P", 0, frame=result["commands"][1], tests=ids))
    expected.append(command(fx, "V", 0, frame=result["commands"][-1], tests=(WEB_A,)))
    assert result["commands"] == expected
    assert calls == [(row["argv"], Path(row["cwd"])) for row in expected]
    *junit, web = assert_reports(fx, result, *(argv for argv, _ in calls[1:]))
    assert read(web) == json.loads(vitest(fx.root, (WEB_A, "passed")))
    if mixed:
        assert_junit_node(junit[0], PYTEST_FILE, "test_ok")
    assert result["cases"] == dict.fromkeys((*ids, WEB_A), P1)
    with fx.lock().open("rb") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)


def test_k2_16_duplicate_stop(fx: Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
    forwarded = activity_calls(monkeypatch)
    fx.reserve("A")
    assert fx.bind("A") == 0
    assert fx.arm() == 0
    allowed(fx.call("Start"))
    proof = snapshot(fx)
    entered, finish = Event(), Event()

    def hold() -> None:
        entered.set()
        assert finish.wait(TIMEOUT)

    calls = fake_commands(monkeypatch, hold=hold)
    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(fx.hook, "Stop")
        try:
            assert entered.wait(TIMEOUT)
            before = fx.evidence_bytes()
            second = workers.submit(fx.hook, "Stop")
            assert second.result(TIMEOUT) == 0
            assert fx.capsys.readouterr().out == ""
            assert fx.evidence_bytes() == before
            assert forwarded == [(payload("Start"), fx.db)], "duplicate stop forwarded"
            assert fx.events() == [start_event("A", "agent-A")]
        finally:
            finish.set()
        assert first.result(TIMEOUT) == 0
    allowed(fx.capsys.readouterr())
    assert_gate_launch(fx, fx.result("passed", snapshot=proof), calls)
    assert forwarded == [(payload(event), fx.db) for event in ("Start", "Stop")]
    assert list(fx.evidence.glob("*.result.json")) == [fx.file("result")]
    assert fx.events() == [start_event("A", "agent-A"), stop_event("A")]


class Interrupted(BaseException):
    """Simulated hook termination that must escape the hook's error handler."""


def assert_initial_binding(fx: Fixture) -> None:
    assert fx.events() == [start_event("A", "agent-A")]
    assert read(fx.file("bound")) == {
        "run": fx.run,
        "attempt": "A",
        "session": SESSION,
        "agent_id": "agent-A",
    }
    assert read(fx.index("agent-A")) == {
        "session": SESSION,
        "agent_id": "agent-A",
        "key": digest(fx.run, "A"),
    }
    assert not fx.file("result").exists()


def prepare_recovery_ledgers(fx: Fixture) -> tuple[Path, bytes]:
    mirror = fx.db.with_name("mirror.sqlite")
    fx.reserve("A", "B")
    fx.reserve("A", "B", db=mirror)
    original = mirror.read_bytes()
    assert fx.bind("A") == 0
    assert mirror.read_bytes() == original
    assert fx.arm() == 0
    assert mirror.read_bytes() == original
    allowed(fx.call("Start"))
    assert_initial_binding(fx)
    assert mirror.read_bytes() == original
    return mirror, original


def test_k2_21_child_lock_and_ledger_recovery(fx: Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
    mirror, original_mirror = prepare_recovery_ledgers(fx)
    child: subprocess.Popen[bytes] | None = None

    real = subprocess.Popen

    def interrupt(argv: list[str], **kwargs: Any) -> Any:
        nonlocal child
        if argv[0] != "uv":
            return real(argv, **kwargs)
        assert argv == command(fx, "G", 0)["argv"] and kwargs["cwd"] == fx.root
        (fd,) = kwargs["pass_fds"]
        ready, ready_writer = os.pipe()
        try:
            child = real(
                [
                    sys.executable,
                    "-c",
                    (
                        "import os, sys; os.fstat(int(sys.argv[1])); "
                        "os.write(int(sys.argv[2]), b'R'); sys.stdin.buffer.read(1)"
                    ),
                    str(fd),
                    str(ready_writer),
                ],
                pass_fds=(fd, ready_writer),
                stdin=subprocess.PIPE,
            )
        finally:
            os.close(ready_writer)
        try:
            readable, _, _ = select([ready], [], [], TIMEOUT)
            assert readable and os.read(ready, 1) == b"R"
        finally:
            os.close(ready)
        raise Interrupted

    reason = "interrupted gate; operator recovery"
    release = ("release", "--run", fx.run, "--attempt", "A", "--reason", reason)
    before = fx.evidence_bytes()
    ledger_bytes = fx.db.read_bytes()
    try:
        with monkeypatch.context() as patch, pytest.raises(Interrupted):
            patch.setattr(subprocess, "Popen", interrupt)
            fx.hook("Stop")
        assert child is not None and child.poll() is None
        assert fx.cli(*release) != 0
        assert mirror.read_bytes() == original_mirror
        assert fx.arm("B", session="other-session") != 0
        assert fx.evidence_bytes() == before
        assert fx.db.read_bytes() == ledger_bytes and mirror.read_bytes() == original_mirror
    finally:
        if child is not None:
            child.communicate(input=b"x", timeout=TIMEOUT)
    other = fx.worktree("same-session")
    assert fx.arm("B", root=other) != 0
    assert mirror.read_bytes() == original_mirror
    assert fx.bind("B") != 0
    assert mirror.read_bytes() == original_mirror
    assert fx.cli(*release) == 0
    released = fx.result("released")
    assert released["reason"] == reason
    assert_idle(released)
    assert fx.db.read_bytes() == ledger_bytes and mirror.read_bytes() == original_mirror
    finish_recovery(fx, mirror, original_mirror, monkeypatch)


def finish_recovery(
    fx: Fixture, mirror: Path, original_mirror: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    reason = "interrupted gate; operator recovery"
    settle = fx.ledger_cli("dev_ledger.py", "settle", fx.run, "A", "0")
    assert settle.returncode == 0 and json.loads(settle.stdout) == {
        "ok": True,
        "attempt": "A",
        "actual": 0,
    }
    assert mirror.read_bytes() == original_mirror
    with contextlib.closing(connect(fx.db)) as db:
        assert tuple(db.execute("SELECT state,settled FROM attempts WHERE id='A'").fetchone()) == (
            "settled",
            0,
        )
        row = db.execute(
            "SELECT result FROM events WHERE kind='settle' AND id='settle:A'"
        ).fetchone()
        assert json.loads(row[0]) == {"actual": 0}
    assert fx.bind("B") == 0
    assert mirror.read_bytes() == original_mirror
    assert fx.arm("B") == 0
    assert mirror.read_bytes() == original_mirror
    allowed(fx.call("Start", "agent-B"))
    assert mirror.read_bytes() == original_mirror
    assert fx.events() == [start_event("A", "agent-A"), start_event("B", "agent-B")]
    proof = snapshot(fx, "B")
    calls = fake_commands(monkeypatch)
    allowed(fx.call("Stop", "agent-B"))
    assert mirror.read_bytes() == original_mirror
    assert_gate_launch(fx, fx.result("passed", "B", agent="agent-B", snapshot=proof), calls)
    assert fx.events() == [
        start_event("A", "agent-A"),
        start_event("B", "agent-B"),
        stop_event("B"),
    ]
    fx.returned("B")
    original = fx.file("result", "B").read_bytes()
    assert fx.cli("release", "--run", fx.run, "--attempt", "B", "--reason", reason) != 0
    assert fx.file("result", "B").read_bytes() == original
    assert mirror.read_bytes() == original_mirror


@pytest.mark.parametrize("commit", [False, True])
def test_k2_22_final_check(fx: Fixture, monkeypatch: pytest.MonkeyPatch, commit: bool) -> None:
    assert fx.arm() == 0
    allowed(fx.call("Start"))
    original = snapshot(fx)
    entered, finish = Event(), Event()

    def hold() -> None:
        entered.set()
        assert finish.wait(TIMEOUT)

    calls = fake_commands(monkeypatch, hold=hold)
    with ThreadPoolExecutor(max_workers=1) as workers:
        worker = workers.submit(fx.hook, "Stop")
        try:
            assert entered.wait(TIMEOUT)
            if commit:
                git(
                    fx.root,
                    "-c",
                    "user.name=Fixture",
                    "-c",
                    "user.email=fixture@example.org",
                    "commit",
                    "--allow-empty",
                    "-m",
                    "Change HEAD",
                )
            else:
                path = fx.root / "README.md"
                path.write_bytes(path.read_bytes() + b"\nfixture mutation\n")
            changed = snapshot(fx)
            assert (changed[0] != original[0], changed[1] != original[1]) == (commit, not commit)
        finally:
            finish.set()
        assert worker.result(TIMEOUT) == 0
    result = fx.result("blocked")
    blocked(fx.capsys.readouterr(), result, "worktree changed during gate")
    assert_snapshot(result, original)
    assert result["commands"] == [command(fx, "G", 0)]
    assert calls == [(command(fx, "G", 0)["argv"], fx.root)]
    with fx.lock().open("rb") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    before = fx.evidence_bytes()
    assert fx.arm("B", external="codex") != 0 and fx.arm("B", session="other-session") != 0
    assert fx.evidence_bytes() == before


def test_k2_23_unchanged_tree_runs_real_commands(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = "tests/test_done_gate_fixture.py"
    fx.write(
        name,
        "def test_pass():\n    assert 2 + 2 == 4\n\n\ndef test_fail():\n    assert 2 + 2 == 5\n",
    )
    git(fx.root, "add", name)
    git(
        fx.root,
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=fixture@example.org",
        "commit",
        "-m",
        "Test fixture",
    )
    base = git(fx.root, "rev-parse", "HEAD")
    tree = git(fx.root, "rev-parse", "HEAD^{tree}")
    real = gate.run_command
    calls = []

    def observe(*args: Any) -> tuple[int, str]:
        done = real(*args)
        calls.append((args[0], args[1], done[0]))
        return done

    monkeypatch.setattr(gate, "run_command", observe)
    for leaf, code, reason in (
        ("test_missing", 4, f"not found: {fx.root / name}::test_missing"),
        ("test_fail", 1, "assert (2 + 2) == 5"),
        ("test_pass", 0, None),
    ):
        fx.run = leaf
        agent = "agent-" + leaf
        node = f"{name}::{leaf}"
        assert git(fx.root, "status", "--porcelain") == ""
        assert fx.arm(base=base, tests=(node,)) == 0
        proof = snapshot(fx)
        assert proof[1] == tree
        allowed(fx.call("Start", agent))
        calls.clear()
        out = fx.call("Stop", agent)
        result = fx.result("blocked" if code else "passed", agent=agent, snapshot=proof)
        g, p = result["commands"]
        assert g == command(fx, "G", 0, base=base)
        assert p == command(fx, "P", code, frame=p, tests=(node,))
        assert calls == [(row["argv"], Path(row["cwd"]), row["exit_code"]) for row in (g, p)]
        assert result["candidate_tree"] == tree
        if reason is not None:
            blocked(out, result, reason)
            assert fx.cli("release", "--run", fx.run, "--attempt", "A", "--reason", "fixture") == 0
        else:
            allowed(out)
            assert result["cases"] == {node: P1}
            (report,) = assert_reports(fx, result, calls[1][0])
            assert_junit_node(report, name, leaf)


def test_k2_24_pytest_deselection(fx: Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
    path = "tests/test_done_gate_fixture.py"
    fx.write(
        path,
        "import pytest\n\ndef test_fast():\n    assert True\n\n"
        "@pytest.mark.slow\ndef test_slow():\n    assert True\n",
    )
    fast, slow = f"{path}::test_fast", f"{path}::test_slow"
    assert fx.arm(tests=(fast, slow)) == 0
    allowed(fx.call("Start"))
    proof = snapshot(fx)
    real = gate.run_command
    calls = []

    def execute(*args: Any) -> tuple[int, str]:
        calls.append(args[0])
        if args[0][2] == "pytest":
            return real(*args)
        return 0, ""

    monkeypatch.setattr(gate, "run_command", execute)
    out = fx.call("Stop")
    result = fx.result("blocked", snapshot=proof)
    blocked(out, result, f"named test not run: {slow}")
    g, p = result["commands"]
    assert [g, p] == [command(fx, "G", 0), command(fx, "P", 0, frame=p, tests=(fast, slow))]
    assert calls == [g["argv"], p["argv"]]
    assert result["cases"][fast] == P1 and result["cases"].get(slow, ZERO) == ZERO
    (report,) = assert_reports(fx, result, calls[1])
    assert_junit_node(report, path, "test_fast")


SAME = PYTEST_FILE + "::TestInner::test_same"
PARAM_XML = xml(
    '<testcase file="tests/test_a.py" classname="tests.test_a.TestInner" name="test_same[x]"/>',
    '<testcase file="tests/test_a.py" classname="tests.test_a.TestInner" name="test_same[y]"/>',
)


@pytest.mark.parametrize(
    ("node", "report", "counts"),
    [
        (PYTEST_FILE, xml(XML_OK[:-2] + '><skipped message="fixture skip"/></testcase>'), S1),
        (SAME, PARAM_XML, P2),
        (SAME + "[x]", PARAM_XML, P1),
        (PYTEST_NODE, None, None),
    ],
)
def test_k2_24_pytest_report(
    fx: Fixture,
    monkeypatch: pytest.MonkeyPatch,
    node: str,
    report: str | None,
    counts: dict[str, int] | None,
) -> None:
    fx.write(PYTEST_FILE)
    assert fx.arm(tests=(node,)) == 0
    allowed(fx.call("Start"))
    proof = snapshot(fx)
    calls = fake_commands(monkeypatch, junit=report)
    out = fx.call("Stop")
    if counts in (P1, P2):
        allowed(out)
        result = fx.result("passed", snapshot=proof)
    else:
        result = fx.result("blocked", snapshot=proof)
        blocked(out, result, f"named test not run: {node}")
    assert result["cases"] == ({} if counts is None else {node: counts})
    g, p = result["commands"]
    assert [g, p] == [command(fx, "G", 0), command(fx, "P", 0, frame=p, tests=(node,))]
    assert calls == [(row["argv"], Path(row["cwd"])) for row in (g, p)]
    if report is None:
        assert result["reports"] == []
        assert not Path(p["argv"][8].removeprefix("--junitxml=")).exists()
    else:
        (retained,) = assert_reports(fx, result, calls[1][0])
        assert retained.read_text(encoding="utf-8") == report


def test_k2_27_lock_error_and_unwritable_evidence(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert fx.arm() == 0
    allowed(fx.call("Start"))
    before = fx.evidence_bytes()
    real = gate.activity.record_hook
    calls = []

    def record(body: object, db: Path) -> None:
        calls.append((body, db))
        real(body, db)

    def fail_lock(path: Path) -> Any:
        assert path == fx.evidence / "lock"
        raise OSError(errno.EIO, "fixture global lock unavailable")

    monkeypatch.setattr(gate.activity, "record_hook", record)
    monkeypatch.setattr(gate, "global_lock", fail_lock)
    out = fx.call("Start", "agent-B")
    allowed(out)
    assert "fixture global lock unavailable" in out.err
    after = fx.evidence_bytes()
    (added,) = set(after) - set(before)
    assert added.parent == fx.evidence / "diagnostics" and added.name.endswith(
        f"-{os.getpid()}.json"
    )
    stamp = added.name.removesuffix(f"-{os.getpid()}.json")
    datetime.strptime(stamp, "%Y%m%dT%H%M%S.%fZ")
    assert "fixture global lock unavailable" in read(added)["reason"]
    assert {key: after[key] for key in before} == before and calls == []

    assert (
        gate.handle_hook(fx.db, io.StringIO(json.dumps(payload("Start", "invalid agent id")))) == 0
    )
    out = fx.capsys.readouterr()
    allowed(out)
    assert "identity" in out.err and calls == [(payload("Start", "invalid agent id"), fx.db)]


def test_k2_27_first_evidence_access_is_denied(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = Path.mkdir
    accesses = []
    forwarded = activity_calls(monkeypatch)

    def fail_mkdir(path: Path, *args: Any, **kwargs: Any) -> None:
        if path == fx.evidence or fx.evidence in path.parents:
            accesses.append(path)
            raise PermissionError(errno.EACCES, "fixture evidence unwritable")
        original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", fail_mkdir)
    out = fx.call("Start")
    allowed(out)
    assert "fixture evidence unwritable" in out.err
    assert accesses == [fx.evidence, fx.evidence / "diagnostics"]
    assert not fx.evidence.exists() and forwarded == []


def test_k2_29_other_worktree_binds_while_gate_runs(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = fx.worktree("other")
    other_session = "other-session"
    assert fx.arm() == 0 and fx.arm("B", root=other, session=other_session) == 0
    allowed(fx.call("Start"))
    entered, finish = Event(), Event()

    def hold() -> None:
        entered.set()
        assert finish.wait(TIMEOUT)

    proof = snapshot(fx)
    calls_to_gate = fake_commands(monkeypatch, hold=hold)
    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(fx.hook, "Stop")
        try:
            assert entered.wait(TIMEOUT)
            assert_locked(fx.lock())
            second = workers.submit(fx.hook, "Start", "agent-B", session_id=other_session)
            assert second.result(TIMEOUT) == 0
            allowed(fx.capsys.readouterr())
            assert read(fx.file("bound", "B")) == {
                "run": fx.run,
                "attempt": "B",
                "session": other_session,
                "agent_id": "agent-B",
            }
            assert read(fx.index("agent-B", session=other_session)) == {
                "session": other_session,
                "agent_id": "agent-B",
                "key": digest(fx.run, "B"),
            }
            assert not fx.file("result", "B").exists() and not first.done()
        finally:
            finish.set()
        assert first.result(TIMEOUT) == 0
    allowed(fx.capsys.readouterr())
    assert_gate_launch(fx, fx.result("passed", snapshot=proof), calls_to_gate)


def test_k2_29_interruption_after_publication(fx: Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
    assert fx.arm() == 0
    allowed(fx.call("Start"))
    proof = snapshot(fx)
    calls_to_gate = fake_commands(monkeypatch)
    write = gate.write_json

    def interrupt(path: Path, data: dict[str, Any], **options: Any) -> None:
        write(path, data, **options)
        if path == fx.file("result"):
            raise Interrupted

    monkeypatch.setattr(gate, "write_json", interrupt)
    with pytest.raises(Interrupted):
        fx.hook("Stop")
    prior = fx.file("result").read_bytes()
    assert_gate_launch(fx, fx.result("passed", snapshot=proof), calls_to_gate)
    assert fx.arm("B") == 0 and fx.file("result").read_bytes() == prior
    assert {path.relative_to(fx.evidence) for path in fx.evidence.rglob("*") if path.is_file()} == {
        fx.file(kind).relative_to(fx.evidence) for kind in ("manifest", "bound", "result")
    } | {
        fx.file("manifest", "B").relative_to(fx.evidence),
        fx.index("agent-A").relative_to(fx.evidence),
        Path("lock"),
        fx.lock().relative_to(fx.evidence),
    }


@pytest.mark.parametrize(
    ("row", "count"),
    [((WEB_A, "pending"), S1), ((WEB_A + "x", "passed"), ZERO), ((WEB_A, "passed"), P1)],
)
def test_k2_30_vitest_verifies_each_file(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch, row: tuple[str, str], count: dict[str, int]
) -> None:
    files = (WEB_A, WEB_B)
    fresh_web(fx, *files, WEB_A + "x")
    assert fx.arm(web=files) == 0
    allowed(fx.call("Start"))
    proof = snapshot(fx)
    expected_report = vitest(fx.root, row, (WEB_B, "passed"))
    calls = fake_commands(monkeypatch, web=expected_report)
    out = fx.call("Stop")
    if count == P1:
        allowed(out)
        result = fx.result("passed", snapshot=proof)
    else:
        result = fx.result("blocked", snapshot=proof)
        blocked(out, result, f"named test not run: {WEB_A}")
    assert result["cases"].get(WEB_A, ZERO) == count and result["cases"][WEB_B] == P1
    g, v = result["commands"]
    assert [g, v] == [command(fx, "G", 0), command(fx, "V", 0, frame=v, tests=files)]
    assert calls == [(record["argv"], Path(record["cwd"])) for record in (g, v)]
    (report,) = assert_reports(fx, result, calls[1][0])
    assert read(report) == json.loads(expected_report)


def test_k2_31_pytest_identity_includes_file(fx: Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
    other = "tests/test_a/TestInner.py"
    ids = (SAME, other + "::test_same")
    fx.write(PYTEST_FILE)
    fx.write(other)
    assert fx.arm(tests=ids) == 0
    allowed(fx.call("Start"))
    proof = snapshot(fx)
    spy = fake_commands(
        monkeypatch,
        junit=xml(
            '<testcase file="tests/test_a/TestInner.py" '
            'classname="tests.test_a.TestInner" name="test_same"/>'
        ),
    )
    out = fx.call("Stop")
    result = fx.result("blocked", snapshot=proof)
    blocked(out, result, f"named test not run: {SAME}")
    g, p = result["commands"]
    assert [g, p] == [command(fx, "G", 0), command(fx, "P", 0, frame=p, tests=ids)]
    assert spy == [(row["argv"], Path(row["cwd"])) for row in (g, p)]
    (report,) = assert_reports(fx, result, spy[1][0])
    (case,) = ElementTree.parse(report).findall(".//testcase")
    assert (case.get("file"), case.get("classname"), case.get("name")) == (
        other,
        "tests.test_a.TestInner",
        "test_same",
    )
    assert result["cases"].get(SAME, ZERO) == ZERO and result["cases"][ids[1]] == P1


@pytest.mark.parametrize("preplant", [False, True])
def test_k2_32_retry_uses_fresh_reports(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch, preplant: bool
) -> None:
    fx.write(PYTEST_FILE)
    fresh_web(fx, WEB_A)
    assert fx.arm(tests=(PYTEST_NODE,), web=(WEB_A,)) == 0
    allowed(fx.call("Start"))
    suffixes = iter(("a1", "b2"))
    monkeypatch.setattr(gate, "report_suffix", lambda: next(suffixes))
    first_calls = fake_commands(monkeypatch, junit=xml(XML_OK), web_exit=1)

    def report_path(claim: int, suffix: str, extension: str) -> Path:
        return fx.evidence / "reports" / f"{digest(fx.run, 'A')}-{claim}-{suffix}.{extension}"

    first_xml = report_path(1, "a1", "xml")
    first_json = report_path(1, "a1", "json")
    second_xml = report_path(2, "b2", "xml")
    second_json = report_path(2, "b2", "json")
    first_proof = snapshot(fx)
    first = fx.call("Stop")
    result = fx.result("blocked", snapshot=first_proof)
    blocked(first, result, "fixture vitest failed")
    g, p, v = result["commands"]
    assert [g, p, v] == [
        command(fx, "G", 0),
        command(fx, "P", 0, frame=p, tests=(PYTEST_NODE,)),
        command(fx, "V", 1, frame=v, tests=(WEB_A,)),
    ]
    assert f"--junitxml={first_xml}" in p["argv"] and f"--outputFile={first_json}" in v["argv"]
    assert first_calls == [(row["argv"], Path(row["cwd"])) for row in (g, p, v)]
    assert assert_reports(fx, result, first_calls[1][0]) == [first_xml]
    assert_junit_node(first_xml, PYTEST_FILE, "test_ok")
    assert result["cases"] == {PYTEST_NODE: P1}
    previous = first_xml.read_bytes()
    reads = []
    parse = gate.ElementTree.parse

    def spy(source: Path, *args: Any, **kwargs: Any) -> Any:
        reads.append(source)
        return parse(source, *args, **kwargs)

    monkeypatch.setattr(gate.ElementTree, "parse", spy)

    def plant() -> None:
        if preplant:
            second_xml.write_text(xml(XML_OK), encoding="utf-8")

    calls = fake_commands(monkeypatch, hold=plant)
    second_proof = snapshot(fx)
    allowed(fx.call("Stop"))
    result = fx.result("GATE FAILED", claim=2, snapshot=second_proof)
    assert result["reports"] == []
    assert result["reason"] == f"named test not run: {PYTEST_NODE}"
    g, p, v = result["commands"]
    assert g == command(fx, "G", 0)
    assert p == command(
        fx,
        "P",
        None if preplant else 0,
        frame=p,
        status="not run" if preplant else "ran",
        tests=(PYTEST_NODE,),
    )
    assert v == command(fx, "V", None, frame=v, status="not run", tests=(WEB_A,))
    assert f"--junitxml={second_xml}" in p["argv"] and f"--outputFile={second_json}" in v["argv"]
    assert calls == [(row["argv"], Path(row["cwd"])) for row in ((g,) if preplant else (g, p))]
    assert first_xml.read_bytes() == previous and result["cases"] == {}
    assert first_xml not in reads and (not preplant or second_xml not in reads)


def test_k2_34_gate_and_ledger_agree(fx: Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
    fx.reserve("A")
    assert fx.bind("A") == 0 and fx.arm() == 0
    entered, finish = Event(), Event()
    real = gate.activity.record_hook
    calls = []

    def capture(body: dict[str, Any], db: Path) -> None:
        if body == payload("Start"):
            entered.set()
            assert finish.wait(TIMEOUT)
        calls.append((body, db))
        real(body, db)

    monkeypatch.setattr(gate.activity, "record_hook", capture)
    proof = snapshot(fx)
    calls_to_gate = fake_commands(monkeypatch)
    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(fx.hook, "Start")
        try:
            assert entered.wait(TIMEOUT)
            second = workers.submit(fx.hook, "Start", "agent-B")
            assert second.result(TIMEOUT) == 0
            assert read(fx.index("agent-B")) == {
                "session": SESSION,
                "agent_id": "agent-B",
                "key": None,
            }
            assert read(fx.file("bound"))["agent_id"] == "agent-A"
            assert len(list(fx.evidence.glob("*.bound.json"))) == 1
            assert calls == [] and fx.events() == []
        finally:
            finish.set()
        assert first.result(TIMEOUT) == 0
    allowed(fx.capsys.readouterr())
    assert calls == [(payload("Start"), fx.db)]
    assert fx.events() == [start_event("A", "agent-A")]
    before = fx.evidence_bytes()
    allowed(fx.call("Stop", "agent-B"))
    after = fx.evidence_bytes()
    assert set(after) - set(before) == {fx.index("agent-B", "unarmed")}
    assert {path: after[path] for path in before} == before
    assert fx.events() == [start_event("A", "agent-A")]
    allowed(fx.call("Stop"))
    assert_gate_launch(fx, fx.result("passed", snapshot=proof), calls_to_gate)
    assert calls == [(payload("Start"), fx.db), (payload("Stop"), fx.db)]
    assert fx.events() == [start_event("A", "agent-A"), stop_event("A")]
    fx.returned("A")


def assert_evidence_addition(fx: Fixture, before: dict[Path, bytes], addition: Path) -> None:
    after = fx.evidence_bytes()
    assert set(after) - set(before) == {addition}
    assert {path: after[path] for path in before} == before


@pytest.mark.parametrize("bound", [True, False])
def test_k2_35_interrupted_start(fx: Fixture, monkeypatch: pytest.MonkeyPatch, bound: bool) -> None:
    if bound:
        fx.reserve("A")
        assert fx.bind("A") == 0 and fx.arm() == 0
    write = gate.write_json
    calls = activity_calls(monkeypatch)

    stop_at = fx.file("bound") if bound else fx.index("agent-A")

    def interrupt(path: Path, data: dict[str, Any], **opts: Any) -> None:
        write(path, data, **opts)
        if path == stop_at:
            raise Interrupted

    with monkeypatch.context() as patch:
        patch.setattr(gate, "write_json", interrupt)
        with pytest.raises(Interrupted):
            fx.hook("Start")
    prior = stop_at.read_bytes()
    assert calls == [] and not fx.file("result").exists()
    calls_to_gate = fake_commands(monkeypatch)
    if bound:
        assert read(stop_at) == {
            "run": fx.run,
            "attempt": "A",
            "session": SESSION,
            "agent_id": "agent-A",
        }
        assert not fx.index("agent-A").exists()
        before = fx.evidence_bytes()
        allowed(fx.call("Start", "agent-B"))
        assert_evidence_addition(fx, before, fx.index("agent-B"))
        assert read(fx.index("agent-B")) == {"session": SESSION, "agent_id": "agent-B", "key": None}
        assert not fx.index("agent-A").exists() and calls == []
        winner = "agent-A"
    else:
        assert read(stop_at) == {"session": SESSION, "agent_id": "agent-A", "key": None}
        fx.reserve("A")
        assert fx.bind("A") == 0 and fx.arm() == 0
        before = fx.evidence_bytes()
        allowed(fx.call("Stop"))
        after = fx.evidence_bytes()
        assert set(after) - set(before) == {fx.index("agent-A", "unarmed")}
        assert {key: after[key] for key in before} == before
        assert not fx.file("bound").exists() and calls == []
        winner = "agent-B"
    allowed(fx.call("Start", winner))
    assert stop_at.read_bytes() == prior
    assert read(fx.index(winner)) == {
        "session": SESSION,
        "agent_id": winner,
        "key": digest(fx.run, "A"),
    }
    assert calls == [(payload("Start", winner), fx.db)]
    assert read(fx.file("bound")) == {
        "run": fx.run,
        "attempt": "A",
        "session": SESSION,
        "agent_id": winner,
    }
    proof = snapshot(fx)
    allowed(fx.call("Stop", winner))
    assert_gate_launch(fx, fx.result("passed", agent=winner, snapshot=proof), calls_to_gate)
    assert calls == [(payload("Start", winner), fx.db), (payload("Stop", winner), fx.db)]
    assert fx.events() == [start_event("A", winner), stop_event("A")]


def test_bound_corrupt_manifest_is_a_terminal_error(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    fx.reserve("A")
    assert fx.bind("A") == 0 and fx.arm() == 0
    allowed(fx.call("Start"))
    manifest = fx.file("manifest")
    manifest.write_bytes(b"{")
    calls = fake_commands(monkeypatch)
    out = fx.call("Stop")
    allowed(out)
    result = read(fx.file("result"))
    assert (result["run"], result["attempt"], result["agent_id"], result["status"]) == (
        fx.run,
        "A",
        "agent-A",
        "error",
    )
    assert "manifest" in out.err and "manifest" in result["reason"]
    assert_idle(result)
    assert manifest.read_bytes() == b"{" and not calls
    assert fx.events() == [start_event("A", "agent-A"), stop_event("A")]
    before = fx.evidence_bytes()
    assert fx.call("Stop").out == "" and fx.evidence_bytes() == before


def test_manifest_edit_before_snapshot_cannot_validate_old_inputs(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert fx.arm() == 0
    allowed(fx.call("Start"))
    calls = fake_commands(monkeypatch)
    snapshot_gate = gate.Git.snapshot

    def edit(git: gate.Git, manifest: Path) -> tuple[str, str, str]:
        revised = read(manifest) | {"pytest": ["tests/test_dev_claude_activity.py"]}
        manifest.write_text(json.dumps(revised), encoding="utf-8")
        return snapshot_gate(git, manifest)

    monkeypatch.setattr(gate.Git, "snapshot", edit)
    out = fx.call("Stop")
    result = read(fx.file("result"))
    blocked(out, result, "worktree changed during gate")
    assert result["pytest"] == [] and not calls


def test_k2_13_unarmed_replay_cannot_bind_later_attempt(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    allowed(fx.call("Start", "agent-unbound"))
    assert read(fx.index("agent-unbound")) == {
        "session": SESSION,
        "agent_id": "agent-unbound",
        "key": None,
    }
    allowed(fx.call("Stop", "agent-unbound"))
    assert fx.index("agent-unbound", "unarmed").is_file()
    fx.reserve("B")
    assert fx.bind("B") == 0 and fx.arm("B") == 0
    before = fx.evidence_bytes()
    allowed(fx.call("Start", "agent-unbound"))
    assert fx.evidence_bytes() == before and not fx.file("bound", "B").exists()
    assert fx.events() == []
    allowed(fx.call("Start", "agent-genuine"))
    assert read(fx.file("bound", "B")) == {
        "run": fx.run,
        "attempt": "B",
        "session": SESSION,
        "agent_id": "agent-genuine",
    }
    assert read(fx.index("agent-genuine"))["key"] == digest(fx.run, "B")
    started = start_event("B", "agent-genuine")
    assert fx.events() == [started]
    proof = snapshot(fx, "B")
    calls = fake_commands(monkeypatch)
    allowed(fx.call("Stop", "agent-genuine"))
    result = fx.result("passed", "B", agent="agent-genuine", snapshot=proof)
    assert_gate_launch(fx, result, calls)
    assert fx.events() == [started, stop_event("B")]
    fx.returned("B")


@pytest.mark.parametrize("event", ["Start", "Stop"])
def test_review_role_override_uses_existing_binding(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch, event: str
) -> None:
    forwarded = activity_calls(monkeypatch)
    other = fx.worktree("scaffold")
    for attempt, root, role in (("A", fx.root, ROLE), ("B", other, "mx-scaffold")):
        assert (
            fx.cli(
                "arm",
                "--run",
                fx.run,
                "--attempt",
                attempt,
                "--worktree",
                str(root),
                "--base",
                fx.base,
                "--session",
                SESSION,
                "--agent-type",
                role,
                "--skip",
                "review",
            )
            == 0
        )
    allowed(fx.call("Start"))
    if event == "Start":
        fx.index("agent-A").unlink()
    before = fx.evidence_bytes()
    allowed(fx.call(event, agent_type="mx-scaffold", cwd=str(other)))
    after = fx.evidence_bytes()
    expected = fx.index("agent-A") if event == "Start" else fx.file("result")
    assert set(after) - set(before) == {expected}
    assert {path: after[path] for path in before} == before
    assert forwarded == [(payload("Start"), fx.db), (payload(event, cwd=str(other)), fx.db)]
    if event == "Start":
        assert read(expected) == {
            "session": SESSION,
            "agent_id": "agent-A",
            "key": digest(fx.run, "A"),
        }
    else:
        result = read(expected)
        assert (result["status"], result["run"], result["attempt"]) == ("skipped", fx.run, "A")
        assert_idle(result)


@pytest.mark.parametrize("field", ["attempt", "pytest", "vitest", "tail"])
def test_review_corrupt_evidence_has_typed_keyed_error(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch, field: str
) -> None:
    assert fx.arm() == 0
    allowed(fx.call("Start"))
    kind = {"attempt": "bound", "tail": "result"}.get(field, "manifest")
    path = fx.file(kind)
    calls = fake_commands(monkeypatch)
    if kind == "result":
        run = gate.run_command

        def fail(*args: Any) -> tuple[int, str]:
            run(*args)
            return 1, "fixture gate failure"

        monkeypatch.setattr(gate, "run_command", fail)
        blocked(fx.call("Stop"), read(path), "fixture gate failure")
        calls = fake_commands(monkeypatch)
    damaged = read(path)
    damaged[field] = "different-attempt" if field == "attempt" else {"unexpected": "object"}
    path.write_text(json.dumps(damaged), encoding="utf-8")
    outcome = fx.call("Stop")
    allowed(outcome)
    reason = {
        "attempt": "bound evidence identity mismatch",
        "tail": "malformed result",
    }.get(field, "malformed manifest test list")
    assert reason in outcome.err
    result = read(fx.file("result"))
    assert (result["status"], result["run"], result["attempt"], result["claim"]) == (
        "error",
        fx.run,
        "A",
        1,
    )
    assert result["pytest"] == [] and result["vitest"] == []
    assert isinstance(result["tail"], str) and reason in result["reason"]
    assert_idle(result)
    assert not calls and not (fx.evidence / "diagnostics").exists()
    if kind != "result":
        assert read(path) == damaged


def test_review_ambiguous_binding_emits_diagnostic(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert fx.arm() == 0
    allowed(fx.call("Start"))
    binding = fx.file("bound")
    binding.write_text(
        json.dumps(read(binding) | {"attempt": "different-attempt"}), encoding="utf-8"
    )
    manifest = fx.file("manifest")
    manifest.write_text(json.dumps(read(manifest) | {"run": "different-run"}), encoding="utf-8")
    before = fx.evidence_bytes()
    calls = fake_commands(monkeypatch)
    outcome = fx.call("Stop")
    allowed(outcome)
    assert "evidence identity mismatch" in outcome.err and not calls
    after = fx.evidence_bytes()
    (added,) = set(after) - set(before)
    assert added.parent == fx.evidence / "diagnostics"
    assert {path: after[path] for path in before} == before


@pytest.mark.parametrize("stdout", ["[]", '"ok"'])
def test_review_oracle_rejects_non_object_stdout(
    stdout: str, capsys: pytest.CaptureFixture[str]
) -> None:
    print(stdout, end="")
    with pytest.raises(AssertionError):
        allowed(capsys.readouterr())


def test_review_oracle_rejects_consistently_wrong_inputs(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert fx.arm() == 0
    allowed(fx.call("Start"))
    fake_commands(monkeypatch)
    allowed(fx.call("Stop"))
    wrong = "a" * 40
    for kind in ("manifest", "result"):
        path = fx.file(kind)
        path.write_text(json.dumps(read(path) | {"base": wrong}), encoding="utf-8")
    with pytest.raises(AssertionError):
        fx.result("passed")


def test_review_oracle_detects_duplicate_activity(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = gate.handle_hook

    def duplicate(db: Path, stream: io.StringIO, deadline: float | None = None) -> int:
        body = json.loads(stream.getvalue())
        result = original(db, stream, deadline)
        if body["hook_event_name"] == "SubagentStop" and not fx.file("result").exists():
            gate.activity.record_hook(body | {"agent_type": "mx-scaffold"}, db)
        return result

    monkeypatch.setattr(gate, "handle_hook", duplicate)
    with pytest.raises(AssertionError, match="duplicate stop forwarded"):
        test_k2_16_duplicate_stop(fx, monkeypatch)


def test_review_interrupted_arm_retries_unused_key(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = gate.write_json

    def interrupt(path: Path, data: dict[str, Any], **options: Any) -> None:
        if path == fx.file("manifest"):
            raise Interrupted
        original(path, data, **options)

    with monkeypatch.context() as patch, pytest.raises(Interrupted):
        patch.setattr(gate, "write_json", interrupt)
        fx.arm(external="reviewer")
    nonce = (
        Path(git(fx.root, "rev-parse", "--absolute-git-dir")) / f"done-gate-{digest(fx.run, 'A')}"
    )
    assert nonce.is_file() and not fx.file("manifest").exists()
    assert fx.arm(external="reviewer") == 0
    actual = read(fx.file("manifest"))
    assert actual["nonce"] == nonce.read_text()
    assert (actual["run"], actual["attempt"], actual["external"]) == (fx.run, "A", "reviewer")


def damage_terminal_tail(fx: Fixture) -> bytes:
    path = fx.file("result")
    result = read(path)
    assert result["status"] == "skipped"
    damaged = json.dumps(result | {"tail": {"unexpected": "object"}}).encode()
    path.write_bytes(damaged)
    return damaged


@pytest.mark.parametrize("event", ["Stop", "Start"], ids=["duplicate-stop", "replayed-start"])
def test_rootcause_hook_preserves_damaged_terminal_result(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch, event: str
) -> None:
    forwarded = activity_calls(monkeypatch)
    assert fx.arm(skip="review") == 0
    allowed(fx.call("Start"))
    if event == "Start":
        fx.index("agent-A").unlink()
    allowed(fx.call("Stop"))
    damage_terminal_tail(fx)
    before = fx.evidence_bytes()
    forwarded.clear()

    outcome = fx.call(event)

    assert fx.evidence_bytes() == before
    assert outcome.out == "" and "malformed result claim or tail" in outcome.err
    assert forwarded == []


def test_rootcause_check_rejects_damaged_terminal_result(fx: Fixture) -> None:
    assert fx.arm(external="reviewer", skip="review") == 0
    args = ("check", "--run", fx.run, "--attempt", "A")
    fx.cli(*args)
    fx.capsys.readouterr()
    damage_terminal_tail(fx)
    before = fx.evidence_bytes()

    code = fx.cli(*args)

    assert fx.evidence_bytes() == before
    assert code == 2
    outcome = fx.capsys.readouterr()
    assert outcome.out == "" and "malformed result claim or tail" in outcome.err


@pytest.mark.parametrize("arm_first", [False, True], ids=["arm", "start"])
def test_rootcause_old_damaged_terminal_allows_new_attempt(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch, arm_first: bool
) -> None:
    assert fx.arm(skip="review") == 0
    allowed(fx.call("Start"))
    allowed(fx.call("Stop"))
    other = fx.worktree("next-attempt")
    if arm_first:
        assert fx.arm("B", root=other, skip="review") == 0
    damaged = damage_terminal_tail(fx)

    if arm_first:
        glob = gate.Path.glob
        old = fx.file("manifest")

        def old_first(path: Path, pattern: str, **kwargs: Any) -> Iterator[Path]:
            entries = glob(path, pattern, **kwargs)
            if path == fx.evidence and pattern == "*.manifest.json":
                return iter(sorted(entries, key=lambda entry: entry != old))
            return entries

        monkeypatch.setattr(gate.Path, "glob", old_first)
        allowed(fx.call("Start", "agent-B", cwd=str(other)))
        assert fx.file("bound", "B").is_file()
        assert read(fx.file("bound", "B")) == {
            "run": fx.run,
            "attempt": "B",
            "session": SESSION,
            "agent_id": "agent-B",
        }
    else:
        assert fx.arm("B", root=other, skip="review") == 0
    assert fx.file("result").read_bytes() == damaged
    assert not (fx.evidence / "diagnostics").exists()


def damage_binding(binding: Path, broken_json: bool) -> bytes:
    damaged = (
        b"{not json"
        if broken_json
        else json.dumps(read(binding) | {"agent_id": "invalid agent id"}).encode()
    )
    binding.write_bytes(damaged)
    return damaged


@pytest.mark.parametrize("broken_json", [False, True], ids=["invalid-agent", "undecodable"])
@pytest.mark.parametrize("event", ["Start", "Stop"], ids=["start", "stop"])
def test_rootcause_foreign_binding_damage_isolated(
    fx: Fixture, broken_json: bool, event: str
) -> None:
    assert fx.arm(skip="review") == 0
    allowed(fx.call("Start"))
    allowed(fx.call("Stop"))
    other = fx.worktree("independent")
    session = "independent-session"
    assert fx.arm("B", root=other, session=session, skip="review") == 0
    if event == "Stop":
        allowed(fx.call("Start", "agent-B", session_id=session))
    binding = fx.file("bound")
    damaged = damage_binding(binding, broken_json)

    outcome = fx.call(event, "agent-B", session_id=session)

    allowed(outcome)
    if event == "Start":
        assert fx.file("bound", "B").is_file(), outcome.err
        assert read(fx.file("bound", "B")) == {
            "run": fx.run,
            "attempt": "B",
            "session": session,
            "agent_id": "agent-B",
        }
        allowed(fx.call("Stop", "agent-B", session_id=session))
    assert fx.file("result", "B").is_file(), outcome.err
    assert_idle(fx.result("skipped", "B", agent="agent-B"))
    assert binding.read_bytes() == damaged
    assert not (fx.evidence / "diagnostics").exists()
    if broken_json:
        assert binding.name in outcome.err


@pytest.mark.parametrize("broken_json", [False, True], ids=["invalid-agent", "undecodable"])
def test_rootcause_release_recovers_damaged_own_binding(fx: Fixture, broken_json: bool) -> None:
    assert fx.arm(skip="review") == 0
    allowed(fx.call("Start"))
    damage_binding(fx.file("bound"), broken_json)
    before = fx.evidence_bytes()

    code = fx.cli("release", "--run", fx.run, "--attempt", "A", "--reason", "operator recovery")
    outcome = fx.capsys.readouterr()

    assert code == 0, outcome.err
    assert outcome.out == ""
    cause = "Expecting property name" if broken_json else "invalid bound evidence identity"
    assert cause in outcome.err
    result = fx.result("released", agent=None)
    assert result["reason"] == "operator recovery"
    assert_idle(result)
    assert_evidence_addition(fx, before, fx.file("result"))


@pytest.mark.parametrize("damage", [b"{not json", b"[]"], ids=["undecodable", "non-object"])
@pytest.mark.parametrize("terminal", [True, False], ids=["terminal", "unfinished"])
@pytest.mark.parametrize("arm_first", [False, True], ids=["arm-after-damage", "start-after-damage"])
def test_review_foreign_manifest_damage_isolated(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch, damage: bytes, terminal: bool, arm_first: bool
) -> None:
    old_root = fx.worktree("old-builder")
    assert fx.arm(root=old_root, skip="review") == 0
    allowed(fx.call("Start"))
    if terminal:
        allowed(fx.call("Stop"))
        assert_idle(fx.result("skipped"))
    session = "independent-session"
    if arm_first:
        assert fx.arm("B", session=session) == 0
    old = fx.file("manifest")
    old.write_bytes(damage)
    old_evidence = {
        file: file.read_bytes() for file in fx.evidence.glob(f"{digest(fx.run, 'A')}.*")
    }
    glob = Path.glob

    def old_first(path: Path, pattern: str, **kwargs: Any) -> Iterator[Path]:
        entries = glob(path, pattern, **kwargs)
        if path == fx.evidence and pattern == "*.manifest.json":
            return iter(sorted(entries, key=lambda entry: entry != old))
        return entries

    monkeypatch.setattr(Path, "glob", old_first)
    diagnostics = fx.evidence / "diagnostics"
    if not arm_first:
        code = fx.arm("B", session=session)
        outcome = fx.capsys.readouterr()
        assert code == 0, outcome.err
        (diagnostic,) = diagnostics.glob("*.json")
        assert old.name in read(diagnostic)["reason"] in outcome.err
    before = set(diagnostics.glob("*.json"))
    outcome = fx.call("Start", "agent-B", session_id=session)
    allowed(outcome)
    bound = fx.file("bound", "B")
    assert bound.is_file(), outcome.err
    assert read(bound) == {"run": fx.run, "attempt": "B", "session": session, "agent_id": "agent-B"}
    (diagnostic,) = set(diagnostics.glob("*.json")) - before
    reason = read(diagnostic)["reason"]
    assert old.name in reason in outcome.err

    calls = fake_commands(monkeypatch)
    proof = snapshot(fx, "B")
    allowed(fx.call("Stop", "agent-B", session_id=session))
    assert_gate_launch(fx, fx.result("passed", "B", agent="agent-B", snapshot=proof), calls)

    assert fx.arm(root=old_root, skip="review") != 0
    assert "run and attempt key already used" in fx.capsys.readouterr().err
    assert fx.cli("release", "--run", fx.run, "--attempt", "A", "--reason", "review") != 0
    assert {file: file.read_bytes() for file in old_evidence} == old_evidence
    assert fx.file("result").exists() is terminal


def test_review_git_warnings_leave_parsed_stdout_intact(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_git = shutil.which("git")
    assert real_git is not None
    wrapper = fx.tmp / "git"
    warning = "fixture git warning"
    wrapper.write_text(
        f'#!/bin/sh\nprintf "%s\\n" {shlex.quote(warning)} >&2\n'
        f'exec {shlex.quote(real_git)} "$@"\n',
        encoding="utf-8",
    )
    wrapper.chmod(0o700)
    fx.write("snapshot-marker", "working tree content")
    git_dir = git(fx.root, "rev-parse", "--path-format=absolute", "--git-dir")
    with monkeypatch.context() as patch:
        patch.setenv("PATH", str(fx.tmp), prepend=os.pathsep)
        code = fx.arm()
    outcome = fx.capsys.readouterr()
    assert code == 0, outcome.err
    assert outcome.err == ""
    assert read(fx.file("manifest"))["git_dir"] == git_dir

    proof = snapshot(fx)
    calls = fake_commands(monkeypatch)
    with monkeypatch.context() as patch:
        patch.setenv("PATH", str(fx.tmp), prepend=os.pathsep)
        allowed(fx.call("Start"))
        outcome = fx.call("Stop")
    allowed(outcome)
    assert outcome.err == ""
    assert_gate_launch(fx, fx.result("passed", snapshot=proof), calls)


@pytest.mark.parametrize(
    ("runner", "entries"),
    [
        ("pytest", ["tests/a.py", "tests/b.py"]),
        ("vitest", ["web/src/x.test.ts", "web/src/y.test.ts"]),
    ],
)
def test_arm_repeated_test_flags_preserve_manifest_order(
    fx: Fixture, runner: str, entries: list[str]
) -> None:
    flag = f"--{runner}"
    assert (
        fx.cli(
            "arm",
            "--run",
            fx.run,
            "--attempt",
            "A",
            "--worktree",
            str(fx.root),
            "--base",
            fx.base,
            "--external",
            "writer",
            flag,
            entries[0],
            flag,
            entries[1],
        )
        == 0
    )
    assert read(fx.file("manifest"))[runner] == entries


def test_git_can_use_time_reserved_by_gate_commands(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gate, "monotonic", lambda: 100.0)
    marker = fx.tmp / "command-started"
    step = gate.Step(["touch", str(marker)], fx.root)
    row = step.record()
    with (fx.tmp / "worktree.lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        git_runner = gate.Git(fx.root, 110.0, lock.fileno())
        with pytest.raises(gate.Deadline, match="^deadline$"):
            gate.run_step(step, row, {"tail": ""}, git_runner)
        assert row == step.record()
        assert not marker.exists()
        with pytest.raises(gate.Deadline, match="^deadline$"):
            gate.Git(fx.root, 100.0, lock.fileno()).run("rev-parse", "HEAD")
        assert git_runner.output("rev-parse", "HEAD") == fx.base
