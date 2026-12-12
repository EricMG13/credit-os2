"""The revision 4 done-gate answer key, at the CLI and command boundaries."""

from __future__ import annotations

import argparse
import contextlib
import errno
import fcntl
import hashlib
import io
import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from select import select
from threading import Event
from typing import Any, TypedDict, Unpack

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
        identity = ["--session", options.get("session", SESSION), "--agent-type", ROLE]
        if (external := options.get("external")) is not None:
            identity = ["--external", external]
        return self.cli(
            "arm",
            "--run",
            self.run,
            "--attempt",
            attempt,
            "--worktree",
            str(options.get("root", self.root)),
            "--base",
            options.get("base", self.base),
            *identity,
            *(("--pytest", *tests) if tests else ()),
            *(("--vitest", *web) if web else ()),
        )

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

    def result(self, status: str, attempt: str = "A", claim: int = 1) -> dict[str, Any]:
        result = read(self.file("result", attempt))
        assert (result["status"], result["run"], result["attempt"], result["claim"]) == (
            status,
            self.run,
            attempt,
            claim,
        )
        manifest = read(self.file("manifest", attempt))
        for name in ("worktree", "base", "pytest", "vitest", "skip"):
            assert result[name] == manifest[name]
        assert result["writer"] == manifest["external"]
        binding = self.file("bound", attempt)
        assert result["agent_id"] == (read(binding)["agent_id"] if binding.exists() else None)
        assert isinstance(result["tail"], str) and len(result["tail"]) <= 4000
        if status == "passed":
            assert result["reason"] is None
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
                        run=self.run, id=attempt, expected_revision=1, reserve=0, spec="s", plan="p"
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
    assert not out.out or "decision" not in json.loads(out.out)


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


def snapshot(fx: Fixture) -> tuple[str, str, str]:
    with pytest.MonkeyPatch.context() as patch:
        idx = fx.tmp / "oracle-index"
        idx.unlink(missing_ok=True)
        patch.setenv("GIT_INDEX_FILE", str(idx))
        git(fx.root, "read-tree", "HEAD")
        git(fx.root, "add", "-A", "--", ".")
        tree = git(fx.root, "write-tree")
    return (
        git(fx.root, "rev-parse", "HEAD"),
        tree,
        hashlib.sha256(fx.file("manifest").read_bytes()).hexdigest(),
    )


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
    result = fx.result("error")
    assert "uv" in out.err and "uv" in result["reason"]
    assert_idle(result)
    assert attempts == [(command(fx, "G", None)["argv"], fx.root)]


def test_k2_10_deadline_kills_process_group(fx: Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
    fx.write(PYTEST_FILE)
    fresh_web(fx, WEB_A)
    assert fx.arm(tests=(PYTEST_NODE,), web=(WEB_A,)) == 0
    allowed(fx.call("Start"))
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

    def timeout(deadline: float) -> float:
        nonlocal now
        now = [40.0, 440.0][len(processes)]
        return real_timeout(deadline)

    monkeypatch.setattr(gate, "monotonic", lambda: now)
    monkeypatch.setattr(gate, "command_timeout", timeout)
    monkeypatch.setattr(subprocess, "Popen", spawn)
    monkeypatch.setattr(os, "killpg", lambda pid, sig: killed.append((pid, sig)))
    out = fx.call("Stop")
    allowed(out)
    result = fx.result("error")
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
    result = fx.result("passed")
    expected = [command(fx, "G", 0)]
    if mixed:
        expected.append(command(fx, "P", 0, frame=result["commands"][1], tests=ids))
    expected.append(command(fx, "V", 0, frame=result["commands"][-1], tests=(WEB_A,)))
    assert result["commands"] == expected
    assert calls == [(row["argv"], Path(row["cwd"])) for row in expected]
    suffixes = [".xml", ".json"] if mixed else [".json"]
    assert [Path(path).suffix for path in result["reports"]] == suffixes
    assert result["cases"] == dict.fromkeys((*ids, WEB_A), P1)
    assert_snapshot(result, snapshot(fx))
    with fx.lock().open("rb") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)


def test_k2_16_duplicate_stop(fx: Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
    fx.reserve("A")
    assert fx.bind("A") == 0
    assert fx.arm() == 0
    allowed(fx.call("Start"))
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
            assert fx.events() == [start_event("A", "agent-A")]
        finally:
            finish.set()
        assert first.result(TIMEOUT) == 0
    allowed(fx.capsys.readouterr())
    assert calls == [(command(fx, "G", 0)["argv"], fx.root)]
    assert fx.result("passed")["commands"] == [command(fx, "G", 0)]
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


def test_k2_21_child_lock_and_ledger_recovery(fx: Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
    mirror = fx.db.with_name("mirror.sqlite")
    fx.reserve("A", "B")
    fx.reserve("A", "B", db=mirror)
    original_mirror = mirror.read_bytes()
    assert fx.bind("A") == 0 and fx.arm() == 0
    allowed(fx.call("Start"))
    assert_initial_binding(fx)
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
        assert fx.cli(*release) != 0 and fx.arm("B", session="other-session") != 0
        assert fx.evidence_bytes() == before
        assert fx.db.read_bytes() == ledger_bytes and mirror.read_bytes() == original_mirror
    finally:
        if child is not None:
            child.communicate(input=b"x", timeout=TIMEOUT)
    assert fx.arm("B") != 0 and fx.bind("B") != 0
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
    with contextlib.closing(connect(fx.db)) as db:
        assert tuple(db.execute("SELECT state,settled FROM attempts WHERE id='A'").fetchone()) == (
            "settled",
            0,
        )
        row = db.execute(
            "SELECT result FROM events WHERE kind='settle' AND id='settle:A'"
        ).fetchone()
        assert json.loads(row[0]) == {"actual": 0}
    assert fx.bind("B") == 0 and fx.arm("B") == 0
    allowed(fx.call("Start", "agent-B"))
    calls = fake_commands(monkeypatch)
    allowed(fx.call("Stop", "agent-B"))
    assert fx.result("passed", "B")["commands"] == [command(fx, "G", 0)]
    assert calls == [(command(fx, "G", 0)["argv"], fx.root)]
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
        assert snapshot(fx)[1] == tree
        allowed(fx.call("Start", agent))
        calls.clear()
        out = fx.call("Stop", agent)
        result = fx.result("blocked" if code else "passed")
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
            assert len(result["reports"]) == 1 and Path(result["reports"][0]).is_file()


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
    real = gate.run_command
    calls = []

    def execute(*args: Any) -> tuple[int, str]:
        calls.append(args[0])
        if args[0][2] == "pytest":
            return real(*args)
        return 0, ""

    monkeypatch.setattr(gate, "run_command", execute)
    out = fx.call("Stop")
    result = fx.result("blocked")
    blocked(out, result, f"named test not run: {slow}")
    g, p = result["commands"]
    assert [g, p] == [command(fx, "G", 0), command(fx, "P", 0, frame=p, tests=(fast, slow))]
    assert calls == [g["argv"], p["argv"]]
    assert result["cases"][fast] == P1 and result["cases"].get(slow, ZERO) == ZERO
    from xml.etree import ElementTree

    report = ElementTree.parse(result["reports"][0])
    assert [(case.get("file"), case.get("name")) for case in report.findall(".//testcase")] == [
        (path, "test_fast")
    ]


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
    calls = fake_commands(monkeypatch, junit=report)
    out = fx.call("Stop")
    if counts in (P1, P2):
        allowed(out)
        result = fx.result("passed")
    else:
        result = fx.result("blocked")
        blocked(out, result, f"named test not run: {node}")
    assert result["cases"] == ({} if counts is None else {node: counts})
    g, p = result["commands"]
    assert [g, p] == [command(fx, "G", 0), command(fx, "P", 0, frame=p, tests=(node,))]
    assert calls == [(row["argv"], Path(row["cwd"])) for row in (g, p)]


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
    assert read(added)
    assert {key: after[key] for key in before} == before and calls == []

    def fail_write(path: Path, *args: Any, **kwargs: Any) -> None:
        assert path.parent == fx.evidence / "diagnostics"
        raise PermissionError(errno.EACCES, "fixture evidence unwritable")

    original_write = gate.write_json
    monkeypatch.setattr(gate, "write_json", fail_write)
    out = fx.call("Start", "agent-C")
    allowed(out)
    assert "fixture evidence unwritable" in out.err
    assert fx.evidence_bytes() == after and calls == []
    monkeypatch.setattr(gate, "write_json", original_write)
    assert (
        gate.handle_hook(fx.db, io.StringIO(json.dumps(payload("Start", "invalid agent id")))) == 0
    )
    out = fx.capsys.readouterr()
    allowed(out)
    assert "identity" in out.err and calls == [(payload("Start", "invalid agent id"), fx.db)]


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

    fake_commands(monkeypatch, hold=hold)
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
    assert fx.result("passed")["commands"] == [command(fx, "G", 0)]


def test_k2_29_interruption_after_publication(fx: Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
    assert fx.arm() == 0
    allowed(fx.call("Start"))
    fake_commands(monkeypatch)
    write = gate.write_json

    def interrupt(path: Path, data: dict[str, Any], **options: Any) -> None:
        write(path, data, **options)
        if path == fx.file("result"):
            raise Interrupted

    monkeypatch.setattr(gate, "write_json", interrupt)
    with pytest.raises(Interrupted):
        fx.hook("Stop")
    prior = fx.file("result").read_bytes()
    assert fx.result("passed")["commands"] == [command(fx, "G", 0)]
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
    calls = fake_commands(monkeypatch, web=vitest(fx.root, row, (WEB_B, "passed")))
    out = fx.call("Stop")
    if count == P1:
        allowed(out)
        result = fx.result("passed")
    else:
        result = fx.result("blocked")
        blocked(out, result, f"named test not run: {WEB_A}")
    assert result["cases"].get(WEB_A, ZERO) == count and result["cases"][WEB_B] == P1
    g, v = result["commands"]
    assert [g, v] == [command(fx, "G", 0), command(fx, "V", 0, frame=v, tests=files)]
    assert calls == [(record["argv"], Path(record["cwd"])) for record in (g, v)]


def test_k2_31_pytest_identity_includes_file(fx: Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
    other = "tests/test_a/TestInner.py"
    ids = (SAME, other + "::test_same")
    fx.write(PYTEST_FILE)
    fx.write(other)
    assert fx.arm(tests=ids) == 0
    allowed(fx.call("Start"))
    spy = fake_commands(
        monkeypatch,
        junit=xml(
            '<testcase file="tests/test_a/TestInner.py" '
            'classname="tests.test_a.TestInner" name="test_same"/>'
        ),
    )
    out = fx.call("Stop")
    result = fx.result("blocked")
    blocked(out, result, f"named test not run: {SAME}")
    g, p = result["commands"]
    assert [g, p] == [command(fx, "G", 0), command(fx, "P", 0, frame=p, tests=ids)]
    assert spy == [(row["argv"], Path(row["cwd"])) for row in (g, p)]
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
    fake_commands(monkeypatch, junit=xml(XML_OK), web_exit=1)

    def report_path(claim: int, suffix: str, extension: str) -> Path:
        return fx.evidence / "reports" / f"{digest(fx.run, 'A')}-{claim}-{suffix}.{extension}"

    first_xml = report_path(1, "a1", "xml")
    first_json = report_path(1, "a1", "json")
    second_xml = report_path(2, "b2", "xml")
    second_json = report_path(2, "b2", "json")
    first = fx.call("Stop")
    result = fx.result("blocked")
    blocked(first, result, "fixture vitest failed")
    g, p, v = result["commands"]
    assert [g, p, v] == [
        command(fx, "G", 0),
        command(fx, "P", 0, frame=p, tests=(PYTEST_NODE,)),
        command(fx, "V", 1, frame=v, tests=(WEB_A,)),
    ]
    assert f"--junitxml={first_xml}" in p["argv"] and f"--outputFile={first_json}" in v["argv"]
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
    allowed(fx.call("Stop"))
    result = fx.result("GATE FAILED", claim=2)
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
    fake_commands(monkeypatch)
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
    assert fx.result("passed")["commands"] == [command(fx, "G", 0)]
    assert calls == [(payload("Start"), fx.db), (payload("Stop"), fx.db)]
    assert fx.events() == [start_event("A", "agent-A"), stop_event("A")]
    fx.returned("A")


@pytest.mark.parametrize("bound", [True, False])
def test_k2_35_interrupted_start(fx: Fixture, monkeypatch: pytest.MonkeyPatch, bound: bool) -> None:
    if bound:
        fx.reserve("A")
        assert fx.bind("A") == 0 and fx.arm() == 0
    write = gate.write_json
    calls = []
    real = gate.activity.record_hook

    def capture(body: object, db: Path) -> None:
        calls.append((body, db))
        real(body, db)

    stop_at = fx.file("bound") if bound else fx.index("agent-A")

    def interrupt(path: Path, data: dict[str, Any], **opts: Any) -> None:
        write(path, data, **opts)
        if path == stop_at:
            raise Interrupted

    monkeypatch.setattr(gate.activity, "record_hook", capture)
    with monkeypatch.context() as patch:
        patch.setattr(gate, "write_json", interrupt)
        with pytest.raises(Interrupted):
            fx.hook("Start")
    prior = stop_at.read_bytes()
    assert calls == [] and not fx.file("result").exists()
    fake_commands(monkeypatch)
    if bound:
        assert read(stop_at) == {
            "run": fx.run,
            "attempt": "A",
            "session": SESSION,
            "agent_id": "agent-A",
        }
        assert not fx.index("agent-A").exists()
        allowed(fx.call("Start", "agent-B"))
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
    allowed(fx.call("Stop", winner))
    assert fx.result("passed")["commands"] == [command(fx, "G", 0)]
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
    calls = fake_commands(monkeypatch)
    allowed(fx.call("Stop", "agent-genuine"))
    assert fx.result("passed", "B")["commands"] == [command(fx, "G", 0)]
    assert calls == [(command(fx, "G", 0)["argv"], fx.root)]
    assert fx.events() == [started, stop_event("B")]
    fx.returned("B")
