"""`ql.py run` and `results` (quality loop plan, sections 5 and 12).

The result files below copy the shapes pytest 9.1.1, vitest 4.1.12 and Node 24 write; expected
statuses are literals from the plan.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess  # nosec B404
import sys
from pathlib import Path
from typing import Any

import pytest
from test_quality_loop_tools import AUDIT, Fixture, case, ql

EVIDENCE = ".superpowers/sdd/quality-loop/evidence"
KEYS = [
    "OPENAI_API_KEY",
    "OPENROUTER_API_KEY",
    "ANTHROPIC_API_KEY",
    "COPILOT_GITHUB_TOKEN",
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "COPILOT_USE_GH_LOGIN",
]
SANDBOX = shutil.which("sandbox-exec")
# A sandbox cannot be applied inside another one (as in a suite that `ql run` itself started).
sandboxed = pytest.mark.skipif(
    not SANDBOX
    or subprocess.run(  # nosec B603
        [SANDBOX, "-p", "(version 1)(allow default)", "/usr/bin/true"],
        capture_output=True,
        check=False,
    ).returncode
    != 0,
    reason="needs a macOS sandbox-exec that can apply a profile here",
)
REF = "tests/test_a.py::test_ok"


def git(root: Path, *args: str) -> str:
    identity = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")
    done = subprocess.run(  # nosec B603 B607
        ["git", "-C", str(root), *identity, *args], check=True, capture_output=True, text=True
    )
    return done.stdout.strip()


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Fixture:
    for name in KEYS:
        monkeypatch.delenv(name, raising=False)
    made = Fixture(tmp_path / "repo")
    made.put(".gitignore", ".superpowers/\n__pycache__/\n")
    commit(made)
    return made


def commit(repo: Fixture) -> str:
    git(repo.root, "add", "-A")
    git(repo.root, "commit", "-q", "--allow-empty", "-m", "c")
    return git(repo.root, "rev-parse", "HEAD")


def folder(repo: Fixture, iteration: int = 1) -> Path:
    return repo.root / EVIDENCE / str(iteration)


def evidence(repo: Fixture, name: str, text: str, **manifest: Any) -> None:
    """One result file and the manifest of the run that wrote it (`manifest=None`: no manifest)."""
    out = folder(repo)
    out.mkdir(parents=True, exist_ok=True)
    (out / name).write_text(text, encoding="utf-8")
    if manifest.get("manifest", True) is None:
        return
    head = git(repo.root, "rev-parse", "HEAD")
    row: dict[str, Any] = {"iteration": 1, "root": str(repo.root), "head": head}
    row |= {"head_after": head, "clean": True, "clean_after": True, "command": ["x"]}
    row |= {"exit_code": 0, "xpass_plugin": True, "shard": [0, 1]}
    row |= {"started": "2026-12-04T10:00:00+00:00", "ended": "2026-12-04T10:01:00+00:00"}
    row["results"] = {name: hashlib.sha256(text.encode()).hexdigest()}
    row.update(manifest)
    (out / f"manifest-{Path(name).stem}.json").write_text(json.dumps(row), encoding="utf-8")


def pytest_xml(*cases: tuple[str, str], module: str = "tests.test_a") -> str:
    body = {"pass": "", "fail": "<failure/>", "skip": "<skipped/>", "error": "<error/>"}
    rows = "".join(
        f'<testcase classname="{module}" name="{name}">{body[state]}</testcase>'
        for name, state in cases
    )
    return (
        f'<testsuites name="pytest tests"><testsuite name="pytest">{rows}</testsuite></testsuites>'
    )


COLLECTION = (
    '<testsuites name="pytest tests"><testsuite name="pytest"><testcase classname="" '
    'name="tests.test_a"><error message="collection failure"/></testcase></testsuite></testsuites>'
)


def cases_are(repo: Fixture, *refs: str, **over: Any) -> None:
    rows = [case(f"H{n:02}", ref=ref, **over) for n, ref in enumerate(refs, 1)]
    repo.rows("SVC", "cases", rows)


def results(repo: Fixture) -> int:
    return repo.run("results", "--iteration", "1", str(folder(repo)))


def statuses(repo: Fixture) -> list[str]:
    path = repo.root / AUDIT / "results/1.jsonl"
    return [json.loads(line)["status"] for line in path.read_text().splitlines()]


@pytest.mark.parametrize(
    ("ran", "status"),
    [
        ([("test_ok", "pass")], "Pass"),
        ([("test_ok[a]", "pass"), ("test_ok[b::c]", "pass")], "Pass"),
        ([("test_ok[a]", "pass"), ("test_ok[b]", "fail")], "Fail"),
        ([("test_ok[a]", "pass"), ("test_ok[b]", "skip")], "Not run"),
        ([("test_ok", "pass"), ("test_ok", "error")], "Fail"),
        ([("test_ok", "skip")], "Not run"),
    ],
)
def test_pytest_results_are_derived(repo: Fixture, ran: list[tuple[str, str]], status: str) -> None:
    cases_are(repo, REF)
    evidence(repo, "pytest.xml", pytest_xml(*ran, ("test_okay", "fail")))
    assert results(repo) == 0
    assert statuses(repo) == [status]
    row = json.loads((repo.root / AUDIT / "results/1.jsonl").read_text())
    assert row["sha"] == git(repo.root, "rev-parse", "HEAD")
    assert row["source"]["path"] == "1/pytest.xml"
    digest = hashlib.sha256((folder(repo) / "pytest.xml").read_bytes()).hexdigest()
    assert row["source"]["sha256"] == digest


def test_a_ref_that_matches_nothing_in_a_file_that_ran_is_an_error(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    cases_are(repo, "tests/test_a.py::TestX::test_gone")
    evidence(repo, "pytest.xml", pytest_xml(("test_ok", "pass")))
    assert results(repo) == 1
    assert "matches no testcase in tests/test_a.py, which ran" in capsys.readouterr().out
    assert not (repo.root / AUDIT / "results/1.jsonl").exists()


@pytest.mark.parametrize(
    ("text", "manifest", "status"),
    [
        (pytest_xml(("test_x", "pass"), module="tests.test_b"), {}, "Not run"),
        (COLLECTION, {"exit_code": 2}, "Blocked"),
        (pytest_xml(("test_ok", "pass")), {"manifest": None}, "Blocked"),
        (pytest_xml(("test_ok", "pass")), {"exit_code": 2}, "Blocked"),
        (pytest_xml(("test_ok", "pass")), {"exit_code": 1}, "Blocked"),
        (pytest_xml(("test_ok", "pass"), ("test_x", "fail")), {"exit_code": 1}, "Pass"),
        (pytest_xml(("test_ok[a]", "pass")), {"shard": [0, 2]}, "Blocked"),
        (pytest_xml(("test_x", "pass")), {"shard": [0, 2]}, "Blocked"),
        (pytest_xml(("test_ok", "pass")), {"shard": [0, 2]}, "Pass"),
    ],
)
def test_incomplete_evidence_never_passes(
    repo: Fixture, text: str, manifest: dict[str, Any], status: str
) -> None:
    cases_are(repo, REF)
    evidence(repo, "other.xml", pytest_xml(("test_y", "pass"), module="tests.test_c"))
    evidence(repo, "pytest.xml", text, **manifest)
    assert results(repo) == 0
    assert statuses(repo) == [status]


@pytest.mark.parametrize(
    ("manifest", "needle"),
    [
        ({"head": "b" * 40, "head_after": "b" * 40}, "name more than one HEAD"),
        ({"clean": False}, "not a clean tree"),
        ({"clean_after": False}, "not a clean tree"),
        ({"head_after": "b" * 40}, "not a clean tree"),
        ({"results": {"pytest.xml": "0" * 64}}, "pytest.xml is not the file its run wrote"),
        ({"results": {}}, "pytest.xml is not the file its run wrote"),
        ({"xpass_plugin": False}, "xpass"),
        ({"iteration": 2}, "iteration 2"),
    ],
)
def test_bad_manifests_write_nothing(
    repo: Fixture, capsys: pytest.CaptureFixture[str], manifest: dict[str, Any], needle: str
) -> None:
    cases_are(repo, REF)
    evidence(repo, "other.xml", pytest_xml(("test_y", "pass"), module="tests.test_c"))
    evidence(repo, "pytest.xml", pytest_xml(("test_ok", "pass")), **manifest)
    assert results(repo) == 1
    assert needle in capsys.readouterr().out
    assert not (repo.root / AUDIT / "results/1.jsonl").exists()


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        '{"head": 1}',
        (
            '{"iteration": 1, "root": "r", "head": "h", "head_after": "h", "clean": true, '
            '"clean_after": true, "command": [], "exit_code": 0, "shard": "x", "results": {}, '
            '"ended": "e"}'
        ),
    ],
)
def test_a_malformed_manifest_is_a_listed_problem(
    repo: Fixture, capsys: pytest.CaptureFixture[str], text: str
) -> None:
    cases_are(repo, REF)
    evidence(repo, "pytest.xml", pytest_xml(("test_ok", "pass")))
    (folder(repo) / "manifest-pytest.json").write_text(text)
    assert results(repo) == 1
    assert "manifest-pytest.json: malformed" in capsys.readouterr().out


def test_there_is_no_sha_argument(repo: Fixture) -> None:
    with pytest.raises(SystemExit):
        ql.main(["results", "--iteration", "1", "--sha", "a" * 40, "x"])


# --- run -------------------------------------------------------------------------------------


def run(repo: Fixture, *command: str, name: str = "g") -> int:
    args = ["--root", str(repo.root), "run", "--iteration", "1", "--name", name, "--", *command]
    return int(ql.main(args))


@pytest.mark.parametrize("key", KEYS)
def test_run_aborts_before_running_with_a_key_set(
    repo: Fixture, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], key: str
) -> None:
    monkeypatch.setenv(key, "")
    assert run(repo, "touch", str(repo.root.parent / "ran")) == 1
    assert f"{key} is set" in capsys.readouterr().out
    assert not (repo.root.parent / "ran").exists()
    assert not folder(repo).exists()


@pytest.mark.parametrize(
    ("command", "needle"),
    [
        (("pytest", "-qx", "tests"), "-qx narrows a pytest run"),
        (("uv", "run", "pytest", "-k", "a"), "-k narrows a pytest run"),
        (("pytest", "--deselect=tests/test_a.py"), "narrows a pytest run"),
        (("pytest", "--sw-skip"), "--sw-skip narrows a pytest run"),
        (("pytest", "--stepwise-skip"), "--stepwise-skip narrows a pytest run"),
        (("pytest", "tests/test_a.py::test_ok[1]"), "test_ok[1] narrows a pytest run"),
        (("true",), "working tree is not clean"),
    ],
)
def test_run_refuses(
    repo: Fixture, capsys: pytest.CaptureFixture[str], command: tuple[str, ...], needle: str
) -> None:
    if command == ("true",):
        repo.put("loose.txt", "x")
    assert run(repo, *command) == 1
    assert needle in capsys.readouterr().out
    assert not folder(repo).exists()


def test_run_never_runs_without_the_sandbox(
    repo: Fixture, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert run(repo, "touch", str(repo.root.parent / "ran")) == 1
    assert "sandbox-exec not found" in capsys.readouterr().out
    assert not (repo.root.parent / "ran").exists()


PROXIES = ["HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"]
PROBE = """
import os, socket, sys
if left := [k for k in os.environ if k.upper() in
            ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")]:
    sys.exit(f"proxy variables left: {left}")
server = socket.create_server(("127.0.0.1", 0))
socket.create_connection(server.getsockname(), timeout=1).close()
for family, address in ((socket.AF_INET, ("192.0.2.1", 9)),
                        (socket.AF_UNIX, "/private/var/run/mDNSResponder")):
    with socket.socket(family) as out:
        out.settimeout(1)
        try:
            out.connect(address)
        except PermissionError:
            continue
        sys.exit(f"not denied: {address}")
sys.exit(7)
"""


@sandboxed
def test_run_is_offline_and_records_what_it_ran(
    repo: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in PROXIES:
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    folder(repo).mkdir(parents=True)
    (folder(repo) / "g.xml").write_text("left from an earlier run")
    assert run(repo, sys.executable, "-c", PROBE) == 7
    manifest = json.loads((folder(repo) / "manifest-g.json").read_text())
    head = git(repo.root, "rev-parse", "HEAD")
    assert (manifest["head"], manifest["head_after"]) == (head, head)
    assert (manifest["clean"], manifest["clean_after"], manifest["exit_code"]) == (True, True, 7)
    assert manifest["command"] == [sys.executable, "-c", PROBE]
    assert manifest["results"] == {}
    assert manifest["started"] <= manifest["ended"]
    assert not (folder(repo) / "g.xml").exists()


@sandboxed
def test_a_real_pytest_run_end_to_end(repo: Fixture) -> None:
    repo.put(
        "tests/test_a.py",
        "import pytest\n"
        "@pytest.mark.parametrize('v', [1, 2])\ndef test_ok(v): pass\n"
        "@pytest.mark.xfail\ndef test_xpass(): pass\n"
        "@pytest.mark.xfail(strict=False)\ndef test_loose(): pass\n"
        "class TestC:\n    def test_in(self): assert 0\n",
    )
    cases_are(
        repo,
        REF,
        *(f"tests/test_a.py::{n}" for n in ("test_xpass", "test_loose", "TestC::test_in")),
    )
    commit(repo)
    xml = f"--junitxml={folder(repo) / 'pytest.xml'}"
    command = (sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", xml, "tests")
    assert run(repo, "env", "PYTEST_SHARD_TOTAL=1", *command, name="pytest") == 1
    assert results(repo) == 0
    assert statuses(repo) == ["Pass", "Not run", "Not run", "Fail"]
    assert repo.run() == 0
