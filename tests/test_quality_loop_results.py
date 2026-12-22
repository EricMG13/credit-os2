"""`ql.py run`, `results` and `exit-check` (quality loop plan, sections 1, 5, 10 and 12).

The result files below copy the shapes pytest 9.1.1, vitest 4.1.12 and Node 24 write; expected
statuses are literals from the plan.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import stat
import subprocess  # nosec B404
import sys
from pathlib import Path
from typing import Any

import browser_helper
import pytest
from test_quality_loop_tools import AUDIT, Fixture, case, defect, feature, ql, result

EVIDENCE = ".superpowers/sdd/quality-loop/evidence"
KEYS = [
    "OPENAI_API_KEY",
    "OPENROUTER_API_KEY",
    "ANTHROPIC_API_KEY",
    "COPILOT_GITHUB_TOKEN",
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "COPILOT_USE_GH_LOGIN",
    "CREDIT_OS_SEARCH_API_KEY",
    "TAVILY_API_KEY",
    "OPENFIGI_API_KEY",
    "CREDIT_OS_TEAMS_WEBHOOK",
    "COPILOT_CLI_PATH",
    "GEMINI_API_KEY",
    "CREDIT_OS2_METERED_KEY",
    "CREDIT_OS2_METERED_WORKER_TOKEN",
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
    for name in list(os.environ):
        if name.upper() in KEYS:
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
    is_pytest_file = name.endswith(".xml") and not name.startswith(("vitest", "web-scripts"))
    default_cmd = ["pytest"] if is_pytest_file else ["node", "web/scripts/ql-journey-j1.mjs"]
    row: dict[str, Any] = {"iteration": 1, "root": str(repo.root), "head": head}
    row |= {"head_after": head, "clean": True, "clean_after": True, "command": default_cmd}
    row |= {"exit_code": 0, "xpass_plugin": is_pytest_file, "shard": [0, 1]}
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


def test_vitest_node_and_journey_results(repo: Fixture) -> None:
    vitest = (
        '<testsuites name="vitest tests"><testsuite name="src/a.test.ts">'
        '<testcase classname="src/a.test.ts" name="s &gt; ok"/>'
        '<testcase classname="src/a.test.ts" name="s &gt; later"><skipped/></testcase></testsuite>'
        '<testsuite name="src/b.test.ts"><testcase classname="src/b.test.ts" name="src/b.test.ts">'
        "<failure/></testcase></testsuite></testsuites>"
    )
    script = f'file="{repo.root}/web/scripts/n.test.mjs"'
    node = (
        f'<testsuites><testsuite name="s"><testcase name="ok" {script}/></testsuite>'
        f'<testcase name="todo" {script}><skipped type="todo"/><failure/></testcase></testsuites>'
    )
    journey = {
        "script": "web/scripts/ql-journey-j1.mjs",
        "tests": [{"name": "a", "status": "passed"}],
        "complete": True,
    }
    refs = {
        "vitest": [
            "web/src/a.test.ts::s > ok",
            "web/src/a.test.ts::s > later",
            "web/src/b.test.ts::x",
        ],
        "node-test": ["web/scripts/n.test.mjs::s > ok", "web/scripts/n.test.mjs::todo"],
        "browser": ["web/scripts/ql-journey-j1.mjs", "web/scripts/ql-journey-j1.mjs::a"],
    }
    flat = [(method, ref) for method, group in refs.items() for ref in group]
    repo.rows(
        "SVC", "cases", [case(f"H{n:02}", method=m, ref=r) for n, (m, r) in enumerate(flat, 1)]
    )
    evidence(repo, "vitest.xml", vitest)
    evidence(repo, "web-scripts.xml", node)
    evidence(repo, "journey-j1.json", json.dumps(journey))
    assert results(repo) == 0
    assert statuses(repo) == ["Pass", "Not run", "Blocked", "Pass", "Not run", "Pass", "Pass"]


@pytest.mark.parametrize("other", ["", "<failure/>"])
@pytest.mark.parametrize("method", ["vitest", "node-test"])
def test_a_vitest_or_node_run_that_exits_1_passes_nothing(
    repo: Fixture, method: str, other: str
) -> None:
    """Neither file shows an unhandled error beside a real failure, so exit 1 is never enough."""
    if method == "vitest":
        file, name = "web/a.test.js", "vitest.xml"
        rows = '<testcase classname="a.test.js" name="ok"/>'
        rows += f'<testcase classname="a.test.js" name="other">{other}</testcase>'
        text = f'<testsuites name="vitest tests"><testsuite>{rows}</testsuite></testsuites>'
    else:
        file, name = "web/n.test.mjs", "web-scripts.xml"
        at = f'file="{repo.root}/{file}"'
        rows = f'<testcase name="ok" {at}/><testcase name="other" {at}>{other}</testcase>'
        text = f"<testsuites>{rows}</testsuites>"
    cases_are(repo, f"{file}::ok", f"{file}::other", method=method)
    evidence(repo, name, text, exit_code=1)
    assert results(repo) == 0
    assert statuses(repo) == ["Blocked", "Fail" if other else "Blocked"]


@pytest.mark.parametrize(
    ("complete", "other", "code", "expected"),
    [
        (True, "passed", 0, ["Pass", "Pass", ""]),
        (True, "failed", 1, ["Fail", "Pass", ""]),
        (True, "passed", 1, ["Blocked", "Blocked", ""]),
        (None, "failed", 1, ["Fail", "Blocked", "Blocked"]),
        (None, "passed", 0, ["Blocked", "Blocked", "Blocked"]),
        (False, "passed", 0, ["Blocked", "Blocked", "Blocked"]),
    ],
)
def test_a_journey_passes_only_when_it_says_it_finished(
    repo: Fixture, complete: bool | None, other: str, code: int, expected: list[str]
) -> None:
    script = "web/scripts/ql-journey-j1.mjs"
    steps = [{"name": "a", "status": "passed"}, {"name": "b", "status": other}]
    journey: dict[str, Any] = {"script": script, "tests": steps}
    if complete is not None:
        journey["complete"] = complete
    refs = [script, f"{script}::a", f"{script}::unreached"][: 3 if expected[2] else 2]
    cases_are(repo, *refs, method="browser")
    evidence(repo, "journey-j1.json", json.dumps(journey), exit_code=code)
    assert results(repo) == 0
    assert statuses(repo) == expected[: len(refs)]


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
    hand_row(repo)
    assert repo.run("exit-check") == 1
    assert "manifest-pytest.json: malformed" in capsys.readouterr().out


def test_tap_and_a_vitest_expected_failure_are_refused(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.put("web/src/a.test.ts", 'it.fails("ok", () => {});\n')
    commit(repo)
    cases_are(repo, "web/src/a.test.ts::ok", method="vitest")
    evidence(repo, "web-scripts.tap", "TAP version 13\nok 1 - ok\n")
    assert results(repo) == 1
    printed = capsys.readouterr().out
    assert "--test-reporter=junit" in printed
    assert "web/src/a.test.ts uses .fails" in printed


# --- merge and exit-check against the evidence -----------------------------------------------


def hand_row(repo: Fixture, **over: Any) -> None:
    digest = hashlib.sha256(pytest_xml(("test_ok", "pass")).encode()).hexdigest()
    row = {
        "case_id": "T-SVC-001-H01",
        "iteration": 1,
        "sha": git(repo.root, "rev-parse", "HEAD"),
        "status": "Pass",
        "source": {"path": "1/pytest.xml", "sha256": digest},
        "executed_at": "2026-12-04T10:01:00+00:00",
    }
    repo.results([{**row, **over}])


@pytest.mark.parametrize(
    ("ran", "over", "manifest"),
    [
        (None, {}, {}),  # the folder exists, the file does not
        ("fail", {}, {}),
        ("pass", {"sha": "a" * 40}, {}),
        ("pass", {"source": {"path": "1/pytest.xml", "sha256": "0" * 64}}, {}),
        ("pass", {}, {"manifest": None}),
    ],
)
def test_a_hand_written_pass_fails_merge_and_exit_check(
    repo: Fixture,
    capsys: pytest.CaptureFixture[str],
    ran: str | None,
    over: dict[str, Any],
    manifest: dict[str, Any],
) -> None:
    cases_are(repo, REF)
    folder(repo).mkdir(parents=True)
    if ran:
        text = pytest_xml(("test_ok", ran))
        if ran == "fail":
            over = {
                "source": {
                    "path": "1/pytest.xml",
                    "sha256": hashlib.sha256(text.encode()).hexdigest(),
                }
            }
        evidence(repo, "pytest.xml", text, **manifest)
    hand_row(repo, **over)
    assert repo.run() == 1
    assert "T-SVC-001-H01: Pass is not borne out" in capsys.readouterr().out
    assert repo.run("exit-check") == 1


def test_without_the_evidence_folder_merge_says_so_and_exit_check_fails(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    cases_are(repo, REF)
    hand_row(repo)
    assert repo.run() == 0
    assert "1 Pass result(s) not checked: no evidence folder" in capsys.readouterr().out
    assert repo.run("exit-check") == 1
    assert "evidence folder absent" in capsys.readouterr().out
    hand_row(repo, source={"path": "no/such/file.xml", "sha256": "0" * 64})
    assert repo.run() == 1
    assert "source path must be 1/<result file>" in capsys.readouterr().out


def finished(repo: Fixture, **cases: Any) -> None:
    """A candidate that meets the exit: one happy case, one waived, one journey, all run."""
    journey = "web/scripts/ql-journey-j1.mjs"
    commit(repo)
    repo.rows(
        "SVC",
        "cases",
        [case("H01", ref=REF), case("E01", disposition="Waived:needs-paid-run")],
    )
    repo.rows("JNY", "features", [feature(id="F-JNY-01", anchors=[], files=[])])
    walk = case(
        "H01", id="T-JNY-01-J01", feature_id="F-JNY-01", category="journey", method="browser"
    )
    happy = {**walk, "id": "T-JNY-01-H01", "category": "happy"}
    repo.rows("JNY", "cases", [{**walk, "ref": journey}, {**happy, "ref": journey}])
    evidence(repo, "pytest.xml", pytest_xml(("test_ok", "pass")))
    done = {"script": journey, "tests": [{"name": "a", "status": "passed"}], "complete": True}
    evidence(repo, "journey-j1.json", json.dumps(done))
    assert results(repo) == 0


def test_exit_check_passes_a_finished_candidate_and_prints_the_counts(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    finished(repo)
    assert repo.run() == 0
    capsys.readouterr()
    assert repo.run("exit-check") == 0
    printed = capsys.readouterr().out
    head = git(repo.root, "rev-parse", "HEAD")
    for needle in (
        f"exit criteria met on candidate {head} with 1 waived cases",
        "anchors covered: 1/1",
        "controls covered: 0/0",
        "features by status: Pass 2",
        "cases happy: Pass 2",
        "cases error: Waived 1",
        "features tested in iteration 1: 2 (JNY 1, SVC 1)",
        "waived and N/A cases: Waived: needs-paid-run 1",
    ):
        assert needle in printed
    assert "complete" not in printed


@pytest.mark.parametrize(
    ("change", "needle"),
    [
        ("defect", "defect D-SVC-001 is Owner"),
        ("low", "defect D-SVC-001 is Low batch"),
        ("not-run", "case T-SVC-001-E01 is Not run"),
        ("no-happy", "F-SVC-002: no executed happy case passed"),
        ("moved", "differs from the candidate: react_frontend/__init__.py"),
        ("no-journey", "no journey case"),
        ("anchor", "uncovered anchor"),
    ],
)
def test_exit_check_names_each_gap(
    repo: Fixture, capsys: pytest.CaptureFixture[str], change: str, needle: str
) -> None:
    finished(repo)
    if change in ("defect", "low"):
        repo.rows(
            "SVC", "defects", [defect(1, "Low", "Owner" if change == "defect" else "Low batch")]
        )
    if change == "not-run":
        repo.rows("SVC", "cases", [case("H01", ref=REF), case("E01")])
    if change == "no-happy":
        repo.rows("SVC", "features", [feature(), feature(2, anchors=[], files=[])])
    if change == "moved":
        repo.put(
            "react_frontend/__init__.py",
            (repo.root / "react_frontend/__init__.py").read_text() + "\n",
        )
    if change == "no-journey":
        repo.rows("JNY", "cases", [])
        repo.rows("JNY", "features", [])
        (repo.root / AUDIT / "results/1.jsonl").write_text(
            (repo.root / AUDIT / "results/1.jsonl").read_text().split("\n", 2)[2]
        )
    if change == "anchor":
        repo.rows("SVC", "features", [feature(anchors=[])])
    capsys.readouterr()
    assert repo.run("exit-check") == 1
    printed = capsys.readouterr().out
    assert needle in printed
    assert "exit criteria met" not in printed


REASON = "D152: no product path reaches it"


def unreached(repo: Fixture, outcome: str, **over: Any) -> None:
    """A finished candidate plus F-SVC-002, inventory only, with one existing case that ran."""
    finished(repo)
    spare = feature(2, scope="inventory", anchors=[], files=[], inventory_reason=REASON, **over)
    repo.rows("SVC", "features", [feature(), spare])
    kept = case("E01", id="T-SVC-002-E01", feature_id="F-SVC-002", origin="existing")
    repo.rows(
        "SVC",
        "cases",
        [
            case("H01", ref=REF),
            case("E01", disposition="Waived:needs-paid-run"),
            {**kept, "ref": "tests/test_a.py::test_kept"},
        ],
    )
    evidence(repo, "pytest.xml", pytest_xml(("test_ok", "pass"), ("test_kept", outcome)), code=1)
    assert results(repo) == 0


def test_exit_check_asks_no_happy_pass_of_an_unreached_feature_and_lists_it(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    finished(repo)
    spare = feature(2, anchors=[], files=[], name="Spare")
    repo.rows("SVC", "features", [feature(), spare])
    assert repo.run("exit-check") == 1
    printed = capsys.readouterr().out
    assert "F-SVC-002: status is Untested" in printed
    assert "F-SVC-002: no executed happy case passed" in printed
    assert "inventory-only features outside INV: 0" in printed
    spare = {**spare, "scope": "inventory"}
    repo.rows("SVC", "features", [feature(), spare])  # the scope alone buys nothing
    assert repo.run("exit-check") == 1
    printed = capsys.readouterr().out
    assert "needs inventory_reason" in printed
    assert "exit criteria met" not in printed
    repo.rows("SVC", "features", [feature(), {**spare, "inventory_reason": REASON}])
    assert repo.run("exit-check") == 0
    printed = capsys.readouterr().out
    assert "inventory-only features outside INV: 1" in printed
    assert f"inventory-only F-SVC-002 Spare: {REASON}" in printed
    assert "exit criteria met" in printed


def test_a_failing_existing_case_of_an_unreached_feature_blocks_exit(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    unreached(repo, "fail")
    assert statuses(repo) == ["Pass", "Pass", "Pass", "Fail"]  # by case id
    capsys.readouterr()
    assert repo.run("exit-check") == 1
    printed = capsys.readouterr().out
    assert "case T-SVC-002-E01 is Fail" in printed
    assert "features by status: Fail 1, Pass 2" in printed
    assert "F-SVC-002: status is" not in printed
    assert "F-SVC-002: no executed happy case" not in printed
    assert "exit criteria met" not in printed


def test_a_journey_cannot_leave_exit_check_as_inventory(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    finished(repo)
    first = feature(id="F-JNY-01", anchors=[], files=[])
    unrun = feature(id="F-JNY-02", anchors=[], files=[], scope="inventory", inventory_reason=REASON)
    repo.rows("JNY", "features", [first, unrun])
    capsys.readouterr()
    assert repo.run("exit-check") == 1
    printed = capsys.readouterr().out
    assert "a journey is a product path" in printed
    assert "exit criteria met" not in printed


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
        (("pytest", "-lx", "tests"), "-lx narrows a pytest run"),
        (("pytest", "-vxs", "tests"), "-vxs narrows a pytest run"),
        (("pytest", "-qkl", "tests"), "-qkl narrows a pytest run"),
        (("uv", "run", "pytest", "-k", "a"), "-k narrows a pytest run"),
        ((sys.executable, "-mpytest", "-lx", "tests"), "-lx narrows a pytest run"),
        (("pytest", "-p", "no:ql_pytest", "tests"), "-p disables ql_pytest"),
        (("pytest", "-pno:ql_pytest", "tests"), "-pno:ql_pytest disables ql_pytest"),
        (("pytest", "-o", "addopts=-k a", "tests"), "-o narrows a pytest run"),
        (("pytest", "--override-ini=addopts=-k a", "tests"), "--override-ini=addopts=-k a narrows"),
        (("pytest", "-c", "empty.ini", "tests"), "-c narrows a pytest run"),
        (("pytest", "--config-file=empty.ini", "tests"), "--config-file=empty.ini narrows"),
        (("pytest", "--ignore=tests", "tests"), "--ignore=tests narrows"),
        (("pytest", "--ignore-glob=*.py", "tests"), "--ignore-glob=*.py narrows"),
        (("pytest", "--deselect=tests/test_a.py"), "narrows a pytest run"),
        (("pytest", "--sw-skip"), "--sw-skip narrows a pytest run"),
        (("pytest", "--stepwise-skip"), "--stepwise-skip narrows a pytest run"),
        (("pytest", "--runxfail", "tests"), "--runxfail narrows a pytest run"),
        ((sys.executable, "-m", "pytest.__main__", "--runxfail", "tests"), "--runxfail narrows"),
        ((sys.executable, "-m", "pytest.__main__", "-lx", "tests"), "-lx narrows a pytest run"),
        ((sys.executable, "-mpytest.__main__", "-k", "a", "tests"), "-k narrows a pytest run"),
        (("pytest", "tests/test_a.py::test_ok[1]"), "test_ok[1] narrows a pytest run"),
        (("env", "PYTEST_ADDOPTS=-k a", "pytest", "tests"), "PYTEST_ADDOPTS is not allowed"),
        (("env", "-u", "PYTEST_ADDOPTS", sys.executable, "-m", "pytest"), "env option '-u'"),
        (("env", "--unset=PYTEST_ADDOPTS", "true"), "env option '--unset=PYTEST_ADDOPTS'"),
        (("env", "-i", "true"), "env option '-i'"),
        (("env", "-S", "FOO=1 PYTEST_ADDOPTS=-k", "true"), "env option '-S'"),
        (("env", "-", "true"), "env option '-'"),
        (("env", "OPENAI_API_KEY=sk-dummy", "true"), "OPENAI_API_KEY must not be passed"),
        (("env", "HTTP_PROXY=http://127.0.0.1:9", "true"), "HTTP_PROXY proxy variable"),
        (("npm_config_proxy=http://127.0.0.1:9", "true"), "npm_config_proxy proxy variable"),
        (("sh", "-c", "true"), "shell wrapper 'sh' is not allowed"),
        (("sh", "-ce", "export OPENAI_API_KEY=x; true"), "shell wrapper 'sh' is not allowed"),
        (("sh", "-c", ': pytest; exec "$@"', "sh", "true"), "shell wrapper 'sh' is not allowed"),
        (("bash", "-c", "true"), "shell wrapper 'bash' is not allowed"),
        (("zsh", "-c", "true"), "shell wrapper 'zsh' is not allowed"),
        (("env", "PYTEST_SHARD_INDEX=abc", "true"), "PYTEST_SHARD_INDEX='abc' must be an integer"),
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


def test_run_refuses_lowercase_key_variable(
    repo: Fixture, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("openai_api_key", "dummy")
    assert run(repo, "true") == 1
    assert "openai_api_key is set" in capsys.readouterr().out
    assert not folder(repo).exists()


def test_run_never_runs_without_the_sandbox(
    repo: Fixture, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert run(repo, "touch", str(repo.root.parent / "ran")) == 1
    assert "sandbox-exec not found" in capsys.readouterr().out
    assert not (repo.root.parent / "ran").exists()


PROXIES = [
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "FTP_PROXY",
    "SOCKS_PROXY",
    "SOCKS5_PROXY",
    "WS_PROXY",
    "WSS_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
    "ftp_proxy",
    "socks_proxy",
    "npm_config_proxy",
    "npm_config_http_proxy",
    "npm_config_https_proxy",
    "UV_HTTP_PROXY",
    "UV_HTTPS_PROXY",
    "proxy",
]
PROBE = """
import os, socket, sys
if left := [k for k in os.environ
            if k.lower() == "proxy" or k.lower().endswith(("_proxy", "-proxy"))]:
    sys.exit(f"proxy variables left: {left}")
if "AWS_SECRET_ACCESS_KEY" in os.environ or "UNRELATED_TOKEN" in os.environ:
    sys.exit("host secret leaked into child env")
if os.environ.get("QL_OFFLINE_SANDBOX") != "1":
    sys.exit("QL_OFFLINE_SANDBOX marker missing")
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
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "dummy-host-secret")
    monkeypatch.setenv("UNRELATED_TOKEN", "dummy-host-token")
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
def test_run_allows_pytest_warning_filter_and_catches_pytest_main_xpass(repo: Fixture) -> None:
    repo.put(
        "tests/test_a.py",
        "import pytest\ndef test_ok(): pass\n"
        "@pytest.mark.xfail(strict=False)\ndef test_xp(): pass\n",
    )
    cases_are(repo, REF, "tests/test_a.py::test_xp")
    commit(repo)
    xml = f"--junitxml={folder(repo) / 'pytest.xml'}"
    assert (
        run(
            repo,
            sys.executable,
            "-m",
            "pytest.__main__",
            "-q",
            "-W",
            "ignore::DeprecationWarning",
            "-p",
            "no:cacheprovider",
            xml,
            "tests",
            name="pytest",
        )
        == 0
    )
    assert results(repo) == 0
    assert statuses(repo) == ["Pass", "Not run"]


@sandboxed
def test_run_pins_usr_bin_sandbox_exec_over_path(
    repo: Fixture, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_bin = tmp_path / "fakebin"
    fake_bin.mkdir()
    fake_sb = fake_bin / "sandbox-exec"
    marker = tmp_path / "hijacked"
    fake_sb.write_text(f"#!/bin/sh\ntouch {marker}\nexit 42\n", encoding="utf-8")
    fake_sb.chmod(fake_sb.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{fake_bin}{os.pathsep}{os.environ['PATH']}")
    assert run(repo, "/usr/bin/true") == 0
    assert not marker.exists()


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


# --- owner decisions: a waived defect (D167) and a case not written (D193) --------------------

WHY = "the expression alone cannot tell the figures apart"
SAMPLE = "outside the owner's sample of 100"
SKIPPED: dict[str, Any] = {
    "disposition": "Not written:owner-decision",
    "decision": "D193",
    "decision_reason": SAMPLE,
}
BAD_DECISIONS: list[tuple[dict[str, Any], str]] = [
    ({"decision": None}, "needs a decision D<number>"),
    ({"decision": ""}, "needs a decision D<number>"),
    ({"decision": "D"}, "needs a decision D<number>"),
    ({"decision": "D0"}, "needs a decision D<number>"),
    ({"decision": "167"}, "needs a decision D<number>"),
    ({"decision": "d167"}, "needs a decision D<number>"),
    ({"decision": "D167 "}, "needs a decision D<number>"),
    ({"decision": "D167\n"}, "needs a decision D<number>"),
    ({"decision": "D167a"}, "needs a decision D<number>"),
    ({"decision": "D-QL-1"}, "needs a decision D<number>"),
    ({"decision": "D167, D193"}, "needs a decision D<number>"),
    ({"decision": "D١٦٧"}, "needs a decision D<number>"),
    ({"decision": 167}, "decision must be str"),
    ({"decision_reason": None}, "needs a decision_reason"),
    ({"decision_reason": " \n "}, "needs a decision_reason"),
    ({"decision_reason": 1}, "decision_reason must be str"),
]


def changed(row: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    """`row` with `over` applied; a None value removes the field."""
    return {k: v for k, v in {**row, **over}.items() if v is not None}


def owner_waived(severity: str = "Medium", **over: Any) -> dict[str, Any]:
    row = {**defect(1, severity, "Waived"), "waiver": "owner-decision"}
    return changed({**row, "decision": "D167", "decision_reason": WHY}, over)


def not_written(key: str = "E02", **over: Any) -> dict[str, Any]:
    return changed(case(key, **SKIPPED), over)


def refused(repo: Fixture, capsys: pytest.CaptureFixture[str], needle: str) -> None:
    """No command that reads the records accepts them."""
    folder(repo).mkdir(parents=True, exist_ok=True)
    for command in (["merge"], ["exit-check"], ["results", "--iteration", "1", str(folder(repo))]):
        capsys.readouterr()
        assert repo.run(*command) == 1, command
        printed = capsys.readouterr().out
        assert needle in printed, command
        assert "exit criteria met" not in printed


@pytest.mark.parametrize(
    "kind",
    ["ordinary", "hostile-input", "needs-paid-run", "needs-credentials", "needs-work-pc"],
)
def test_an_owner_decision_waives_a_defect_of_any_kind(repo: Fixture, kind: str) -> None:
    repo.rows("SVC", "defects", [owner_waived(kind=kind)])
    assert repo.run() == 0
    row = repo.table()[0]
    assert row["Severity"] == ""
    assert f"Defects waived by owner decision: 1\nD-SVC-001: D167: {WHY}" in row["Notes"]


@pytest.mark.parametrize(
    ("row", "needle"),
    [
        *((owner_waived(**over), needle) for over, needle in BAD_DECISIONS),
        (owner_waived(waiver=None, decision=None, decision_reason=None), "needs a waiver code"),
        (owner_waived(waiver=None), "Waived needs a waiver code"),
        (owner_waived(waiver=None, kind="hostile-input"), "decision without an owner-decision"),
        (owner_waived(waiver=""), "waiver '' not in"),
        (owner_waived(waiver="D167"), "waiver 'D167' not in"),
        (owner_waived(waiver=None, kind="owner-decision"), "kind 'owner-decision' not in"),
        ({**defect(1, "Low", "Open"), "decision": "D167"}, "decision without an owner-decision"),
        (
            {**defect(1, "Low", "Open"), "decision_reason": ""},
            "decision_reason without an owner-decision",
        ),
        *(
            (owner_waived(status=status), "waiver owner-decision needs status Waived")
            for status in ("Imported", "Open", "Fixing", "Fixed", "Low batch", "Owner", "Verified")
        ),
    ],
)
def test_an_owner_waiver_without_its_decision_is_refused(
    repo: Fixture, capsys: pytest.CaptureFixture[str], row: dict[str, Any], needle: str
) -> None:
    repo.rows("SVC", "defects", [row])
    refused(repo, capsys, needle)


@pytest.mark.parametrize(
    ("row", "needle"),
    [
        *((not_written(**over), needle) for over, needle in BAD_DECISIONS),
        *(
            (not_written(disposition=word), f"disposition '{word}' is not allowed")
            for word in (
                "Not written",
                "Not written:",
                "Not written:D193",
                "Not written:hostile-input",
                "Waived:owner-decision",
                "N/A:owner-decision",
            )
        ),
        (case("E02", decision="D193"), "decision without an owner-decision"),
        (
            case("E02", disposition="Waived:needs-paid-run", decision_reason=SAMPLE),
            "decision_reason without an owner-decision",
        ),
        (case("E02", waiver="owner-decision"), "unknown field waiver"),
        (not_written(origin="existing"), "only a planned new case can be not written"),
    ],
)
def test_a_case_not_written_without_its_decision_is_refused(
    repo: Fixture, capsys: pytest.CaptureFixture[str], row: dict[str, Any], needle: str
) -> None:
    repo.rows("SVC", "cases", [row])
    refused(repo, capsys, needle)


@pytest.mark.parametrize("status", ["Pass", "Fail", "Blocked", "Not run"])
def test_a_case_with_a_recorded_result_cannot_be_not_written(
    repo: Fixture, capsys: pytest.CaptureFixture[str], status: str
) -> None:
    """`results` refuses too: rewriting the iteration would otherwise drop the row."""
    repo.rows("SVC", "cases", [not_written()])
    repo.results([result("E02", status)], 2)
    before = (repo.root / AUDIT / "results/2.jsonl").read_text()
    refused(repo, capsys, "T-SVC-001-E02 is not written but has a recorded result")
    out = repo.root / EVIDENCE / "2"
    out.mkdir(parents=True)
    assert repo.run("results", "--iteration", "2", str(out)) == 1
    assert "has a recorded result" in capsys.readouterr().out
    assert (repo.root / AUDIT / "results/2.jsonl").read_text() == before


@pytest.mark.parametrize(
    ("method", "ref"),
    [
        ("pytest", "tests/test_a.py::test_new"),
        ("browser", "web/scripts/ql-journey-j1.mjs::a"),
        ("browser", "web/scripts/ql-journey-j1.mjs"),
    ],
)
@pytest.mark.parametrize("outcome", ["passed", "failed", "skipped"])
def test_a_case_not_written_whose_test_ran_is_refused(
    repo: Fixture, capsys: pytest.CaptureFixture[str], method: str, ref: str, outcome: str
) -> None:
    repo.rows("SVC", "cases", [not_written(method=method, ref=ref)])
    if method == "pytest":
        evidence(repo, "pytest.xml", pytest_xml(("test_new", outcome[:4])))
    else:
        steps = [{"name": "a", "status": outcome}]
        journey = {"script": "web/scripts/ql-journey-j1.mjs", "tests": steps, "complete": True}
        evidence(repo, "journey-j1.json", json.dumps(journey))
    assert results(repo) == 1
    assert (
        "T-SVC-001-E02 is not written but its test is in this evidence" in capsys.readouterr().out
    )
    assert not (repo.root / AUDIT / "results/1.jsonl").exists()


@pytest.mark.parametrize("severity", ["Critical", "High"])
@pytest.mark.parametrize("status", ["Imported", "Open", "Fixing", "Fixed", "Low batch", "Owner"])
def test_the_case_of_an_open_critical_or_high_defect_cannot_be_not_written(
    repo: Fixture, capsys: pytest.CaptureFixture[str], severity: str, status: str
) -> None:
    repo.rows("SVC", "cases", [not_written()])
    repo.rows("SVC", "defects", [{**defect(1, severity, status), "case_id": "T-SVC-001-E02"}])
    refused(repo, capsys, f"case T-SVC-001-E02 of an open {severity} defect cannot be not written")


@pytest.mark.parametrize("status", ["Verified", "Not reproduced"])
def test_no_defect_is_closed_by_a_case_that_was_not_written(
    repo: Fixture, capsys: pytest.CaptureFixture[str], status: str
) -> None:
    repo.rows("SVC", "cases", [not_written()])
    repo.rows("SVC", "defects", [{**defect(1, "High", status), "case_id": "T-SVC-001-E02"}])
    refused(repo, capsys, f"{status} needs an executed case; T-SVC-001-E02 is not written")


@pytest.mark.parametrize(
    "row", [defect(1, "Medium", "Open"), defect(1, "Low", "Open"), owner_waived("High")]
)
def test_other_defects_leave_their_case_free_to_be_not_written(
    repo: Fixture, row: dict[str, Any]
) -> None:
    repo.rows("SVC", "cases", [not_written()])
    repo.rows("SVC", "defects", [{**row, "case_id": "T-SVC-001-E02"}])
    assert repo.run() == 0


def test_not_written_is_listed_never_passed_and_does_not_alone_block_exit(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    """One ref names a file that ran and holds no such test: that is not an unmatched ref."""
    finished(repo)
    repo.rows(
        "SVC",
        "cases",
        [
            case("H01", ref=REF),
            case("E01", disposition="Waived:needs-paid-run"),
            not_written("E02", ref="tests/test_a.py::test_never_written"),
            not_written("E03", ref="web/scripts/ql-journey-j1.mjs::/x@1024", method="browser"),
        ],
    )
    repo.rows("SVC", "defects", [{**owner_waived(), "case_id": "T-SVC-001-E02"}])
    assert results(repo) == 0
    assert statuses(repo) == ["Pass", "Pass", "Pass"]  # the two journey cases and H01 only
    cases_line = f"cases not written by owner decision: 2\nD193: 2: {SAMPLE}"
    defect_line = f"defects waived by owner decision: 1\nD-SVC-001: D167: {WHY}"
    capsys.readouterr()
    assert repo.run() == 0
    printed = capsys.readouterr().out
    assert cases_line in printed
    assert defect_line in printed
    row = next(r for r in repo.table() if r["Feature ID"] == "F-SVC-001")
    assert "T-SVC-001-E02 [error] title E02 — Not written: owner decision D193" in row["Test Cases"]
    assert f"Cases not written by owner decision: 2\nD193: 2: {SAMPLE}" in row["Notes"]
    assert row["Current Status"] == "Pass"
    assert repo.run("exit-check") == 0
    printed = capsys.readouterr().out
    assert cases_line in printed
    assert defect_line in printed
    assert "cases error: Not written 2, Waived 1" in printed
    assert "features tested in iteration 1: 2" in printed
    assert "with 1 waived cases, 2 cases not written and 1 defects waived by owner" in printed


@pytest.mark.parametrize("other", [[], [case("E01", disposition="Waived:needs-paid-run")]])
def test_a_feature_with_nothing_run_and_a_case_not_written_is_untested(
    repo: Fixture, capsys: pytest.CaptureFixture[str], other: list[dict[str, Any]]
) -> None:
    repo.rows("SVC", "cases", [not_written("H01"), *other])
    assert repo.run() == 0
    assert repo.table()[0]["Current Status"] == "Untested"
    assert repo.run("exit-check") == 1
    printed = capsys.readouterr().out
    assert "F-SVC-001: status is Untested" in printed
    assert "F-SVC-001: no executed happy case passed" in printed


def test_a_journey_case_not_written_still_blocks_exit(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    """Section 10: every journey case is Pass; an owner decision here does not change that."""
    finished(repo)
    path = repo.root / AUDIT / "fragments/JNY/cases.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    extra = {**rows[0], "id": "T-JNY-01-J02", "ref": "", "origin": "new", **SKIPPED}
    repo.rows("JNY", "cases", [*rows, extra])
    capsys.readouterr()
    assert repo.run("exit-check") == 1
    assert "case T-JNY-01-J02 is Not written: owner decision D193" in capsys.readouterr().out


def test_exit_check_blocks_git_option_injection(
    repo: Fixture, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    victim = tmp_path / "victim.txt"
    victim.write_text("DO_NOT_OVERWRITE", encoding="utf-8")
    repo.rows("SVC", "cases", [case("H01", ref=REF)])
    repo.results(
        [
            {
                "case_id": "T-SVC-001-H01",
                "iteration": 1,
                "sha": f"--output={victim}",
                "status": "Pass",
                "source": {"path": "1/pytest.xml", "sha256": "a" * 64},
                "executed_at": "2026-12-04T10:00:00+00:00",
            }
        ]
    )
    assert repo.run("exit-check") == 1
    out = capsys.readouterr().out
    assert "is not a 40-hex SHA" in out
    assert victim.read_text(encoding="utf-8") == "DO_NOT_OVERWRITE"
    assert repo.run("exit-check", f"--base=--output={victim}") == 1
    assert "bad base ref" in capsys.readouterr().out
    assert victim.read_text(encoding="utf-8") == "DO_NOT_OVERWRITE"


@pytest.mark.parametrize(
    "forged_cmd",
    [
        [],
        ["env", "PYTEST_ADDOPTS=-k a", "pytest", "tests"],
        ["env", "-u", "PYTEST_ADDOPTS", "pytest", "tests"],
        ["sh", "-c", "true"],
        ["pytest", "-p", "no:ql_pytest", "tests"],
        ["pytest", "--runxfail", "tests"],
        [sys.executable, "-m", "pytest.__main__", "-lx", "tests"],
        ["pytest", "-lx", "tests"],
        ["env", "OPENAI_API_KEY=sk-dummy", "true"],
    ],
)
def test_manifest_command_revalidation_fails_closed(
    repo: Fixture, capsys: pytest.CaptureFixture[str], forged_cmd: list[str]
) -> None:
    cases_are(repo, REF)
    evidence(repo, "pytest.xml", pytest_xml(("test_ok", "pass")), command=forged_cmd)
    assert results(repo) == 1
    assert "manifest-pytest.json:" in capsys.readouterr().out
    assert not (repo.root / AUDIT / "results/1.jsonl").exists()


@pytest.mark.parametrize("bad_iter", [0, -1])
def test_iteration_must_be_positive_in_run_and_results(
    repo: Fixture, capsys: pytest.CaptureFixture[str], bad_iter: int
) -> None:
    run_args = ["--root", str(repo.root), "run", "--iteration", str(bad_iter)]
    assert ql.main([*run_args, "--name", "g", "--", "true"]) == 1
    assert "iteration must be >= 1" in capsys.readouterr().out
    ev = folder(repo, bad_iter)
    ev.mkdir(parents=True)
    res_args = ["--root", str(repo.root), "results", "--iteration", str(bad_iter), str(ev)]
    assert ql.main(res_args) == 1
    assert "iteration must be >= 1" in capsys.readouterr().out


def test_result_row_dot_dot_source_path_is_refused(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    cases_are(repo, REF)
    repo.results([result("H01", "Pass") | {"source": {"path": "1/..", "sha256": "a" * 64}}])
    assert repo.run() == 1
    assert "source path must be 1/<result file>" in capsys.readouterr().out


def test_evidence_directory_named_xml_fails_without_crash(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    cases_are(repo, REF)
    evidence(repo, "pytest.xml", pytest_xml(("test_ok", "pass")))
    (folder(repo) / "bad.xml").mkdir()
    assert results(repo) == 1
    assert "bad.xml: cannot be read: not a regular file" in capsys.readouterr().out


def test_browser_helper_passes_no_sandbox_under_ci_or_ql_offline_sandbox(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[list[str]] = []

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="<html/>", stderr="")

    monkeypatch.setattr(browser_helper, "chrome", lambda: "/fake/chrome")
    monkeypatch.setattr(browser_helper.subprocess, "run", fake_run)
    page = tmp_path / "index.html"
    page.write_text("<html/>", encoding="utf-8")

    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("QL_OFFLINE_SANDBOX", raising=False)
    browser_helper.visit(page)
    assert "--no-sandbox" not in seen[-1]

    monkeypatch.setenv("QL_OFFLINE_SANDBOX", "1")
    browser_helper.visit(page)
    assert "--no-sandbox" in seen[-1]

    monkeypatch.delenv("QL_OFFLINE_SANDBOX", raising=False)
    monkeypatch.setenv("CI", "true")
    browser_helper.visit(page)
    assert "--no-sandbox" in seen[-1]


# --- round-3 causal tests: strict prefix-executable parser, env allowlist, inline/manifest ---

DISALLOWED_ENV_OVERRIDES = [
    "PYTHONPATH=/tmp/evil_pp",
    "PYTHONHOME=/tmp/ph",
    "PYTHONNOUSERSITE=1",
    "PYTHONSTARTUP=/tmp/startup.py",
    "PYTHONUSERBASE=/tmp/ub",
    "PYTHONSAFEPATH=1",
    "PYTEST_PLUGINS=evil_plugin",
    "PYTEST_DISABLE_PLUGIN_AUTOLOAD=1",
    "NODE_OPTIONS=--require=/tmp/evil.js",
    "NODE_PATH=/tmp/evil_np",
    "UV_ENV_FILE=.env",
    "PATH=/tmp/evil_bin",
    "VIRTUAL_ENV=/tmp/evil_venv",
    "QL_EVIDENCE=/tmp/evil_ev",
    "QL_OFFLINE_SANDBOX=0",
]

N3_POP_ADDOPTS = (
    "import os, subprocess, sys; "
    "os.environ.pop('PYTEST_ADDOPTS', None); "
    "sys.exit(subprocess.call(sys.argv[1:]))"
)
N4_INJECT_PYTEST = (
    "import subprocess, sys; "
    "sys.exit(subprocess.call([sys.executable, '-m', 'pytest', "
    "'-p', 'no:ql_pytest', *sys.argv[2:]]))"
)


@pytest.mark.parametrize(
    ("command", "needle"),
    [
        *(
            (("env", assign, sys.executable, "-m", "pytest", "tests"), "not allowed in command")
            for assign in DISALLOWED_ENV_OVERRIDES
        ),
        *(
            ((assign, sys.executable, "-m", "pytest", "tests"), "not allowed in command")
            for assign in DISALLOWED_ENV_OVERRIDES
        ),
        (("env", "CI=false", "pytest", "tests"), "CI='false' is not allowed"),
        (("env", "CI=0", "pytest", "tests"), "CI='0' is not allowed"),
        (("env", "CI=true"), "missing command after env"),
        (
            (sys.executable, "-c", N3_POP_ADDOPTS, sys.executable, "-m", "pytest", "tests"),
            "python -c cannot",
        ),
        ((sys.executable, "-c", N4_INJECT_PYTEST, "pytest", "tests"), "python -c cannot"),
        (
            (sys.executable, "-c", "print(1)", "--junitxml=ev/pytest.xml"),
            "python -c cannot pass '--junitxml=ev/pytest.xml'",
        ),
        (("node", "-e", "console.log(1)"), "node option '-e' is not allowed"),
        (("node", "--eval=console.log(1)"), "node option '--eval=console.log(1)' is not allowed"),
        (("node", "-p", "1"), "node option '-p' is not allowed"),
        (("node", "--print", "1"), "node option '--print' is not allowed"),
        (("node", "--require", "./evil.js", "web/a.js"), "node option '--require' is not allowed"),
        (("node", "-r", "./evil.js", "web/a.js"), "node option '-r' is not allowed"),
        (("node", "--import", "./evil.mjs", "web/a.js"), "node option '--import' is not allowed"),
        (
            ("node", "--env-file=.env", "web/a.js"),
            "node option '--env-file=.env' is not allowed",
        ),
        (("node", "-"), "node stdin '-' is not allowed"),
        (("node", "inspect", "web/a.js"), "node inspect is not allowed"),
        (("node",), "bare node command is not allowed"),
        (("perl", "-e", "exec 'pytest'"), "inline option '-e' is not allowed"),
        (("ruby", "-e", "system('pytest')"), "inline option '-e' is not allowed"),
        (("xargs", "pytest"), "command wrapper 'xargs' is not allowed"),
        (("nohup", "pytest", "tests"), "command wrapper 'nohup' is not allowed"),
        ((sys.executable, "-E", "-m", "pytest", "tests"), "python option -E is not allowed"),
        ((sys.executable, "-I", "-m", "pytest", "tests"), "python option -I is not allowed"),
        ((sys.executable, "-S", "-m", "pytest", "tests"), "python option -S is not allowed"),
        (
            (sys.executable, "-m", "runpy", "pytest", "tests"),
            "python module 'runpy' is not allowed",
        ),
        ((sys.executable, "-m", "pdb", "tests"), "python module 'pdb' is not allowed"),
        (
            (sys.executable, "-m", "pytest.collect", "tests"),
            "python module 'pytest.collect' is not allowed",
        ),
        (
            ("uv", "run", "--env-file=.env", "pytest", "tests"),
            "uv run option '--env-file=.env' is not allowed",
        ),
        (("uv", "run", "--env-file", ".env", "pytest", "tests"), "uv run option '--env-file'"),
        (("uv", "run", "--with", "evil", "pytest", "tests"), "uv run option '--with'"),
        (("uv", "run", "--directory", "/tmp", "pytest", "tests"), "uv run option '--directory'"),
        (("uv", "run", "--python", "3.12", "pytest", "tests"), "uv run option '--python'"),
        (("uv", "run", "--isolated", "pytest", "tests"), "uv run option '--isolated'"),
        (("uv", "run", "env", "PYTEST_ADDOPTS=-k a", "pytest"), "env is not allowed after uv run"),
        (("pytest", "--noconftest", "tests"), "--noconftest narrows a pytest run"),
        (("pytest", "--confcutdir=tests", "tests"), "--confcutdir=tests narrows a pytest run"),
        (("pytest", "--rootdir=.", "tests"), "--rootdir=. narrows a pytest run"),
        (("pytest", "--collect-only", "tests"), "--collect-only narrows a pytest run"),
        (("pytest", "--co", "tests"), "--co narrows a pytest run"),
        (("pytest", "--setup-only", "tests"), "--setup-only narrows a pytest run"),
        (("pytest", "--setup-plan", "tests"), "--setup-plan narrows a pytest run"),
        (
            ("pytest", "--disable-plugin-autoload", "tests"),
            "--disable-plugin-autoload narrows a pytest run",
        ),
        (("pytest", "--lfnf=none", "tests"), "--lfnf=none narrows a pytest run"),
        (("pytest", "--sw-reset", "tests"), "--sw-reset narrows a pytest run"),
        (("pytest", "-qp=no:ql_pytest", "tests"), "-qp=no:ql_pytest disables ql_pytest"),
    ],
)
def test_run_refuses_round3_bypasses(
    repo: Fixture, capsys: pytest.CaptureFixture[str], command: tuple[str, ...], needle: str
) -> None:
    assert run(repo, *command) == 1
    assert needle in capsys.readouterr().out
    assert not folder(repo).exists()


def test_pythonwarnings_flag_is_allowed_for_pytest() -> None:
    for args in (
        ["pytest", "--pythonwarnings=ignore::DeprecationWarning", "tests"],
        ["pytest", "--pythonwarnings", "ignore::DeprecationWarning", "tests"],
    ):
        info = ql._inspect_command(args)
        assert info.is_pytest is True
        assert info.problems == []


@pytest.mark.parametrize("bad_shard", [[0, 0], [-1, 2], [2, 2]])
def test_manifest_invalid_shard_fails_closed(
    repo: Fixture, capsys: pytest.CaptureFixture[str], bad_shard: list[int]
) -> None:
    cases_are(repo, REF)
    evidence(repo, "pytest.xml", pytest_xml(("test_ok", "pass")), shard=bad_shard)
    assert results(repo) == 1
    assert "invalid shard" in capsys.readouterr().out
    assert not (repo.root / AUDIT / "results/1.jsonl").exists()


@sandboxed
def test_child_env_strips_pythonpath_decoy_node_options_and_uv_env_file(
    repo: Fixture, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    decoy = tmp_path / "decoy_pp"
    decoy.mkdir()
    (decoy / "ql_pytest.py").write_text("raise RuntimeError('decoy ql_pytest loaded')\n")
    monkeypatch.setenv("PYTHONPATH", str(decoy))
    monkeypatch.setenv("NODE_OPTIONS", "--require=/tmp/evil.js")
    monkeypatch.setenv("UV_ENV_FILE", "/tmp/evil.env")
    monkeypatch.setenv("QL_EVIDENCE", "/tmp/wrong_ev")

    env_probe = (
        "import os, sys\n"
        "for bad in ('PYTHONPATH', 'NODE_OPTIONS', 'UV_ENV_FILE'):\n"
        "    if bad in os.environ:\n"
        "        sys.exit(f'{bad} leaked')\n"
        "sys.exit(0)\n"
    )
    assert run(repo, sys.executable, "-c", env_probe, name="probe") == 0

    repo.put(
        "tests/test_a.py",
        "import pytest\ndef test_ok(): pass\n"
        "@pytest.mark.xfail(strict=False)\ndef test_xp(): pass\n",
    )
    cases_are(repo, REF, "tests/test_a.py::test_xp")
    commit(repo)
    xml = f"--junitxml={folder(repo) / 'pytest.xml'}"
    cmd = (sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", xml, "tests")
    assert run(repo, *cmd, name="pytest") == 0
    (folder(repo) / "manifest-probe.json").unlink()
    assert results(repo) == 0
    assert statuses(repo) == ["Pass", "Not run"]


@sandboxed
def test_true_pytest_sets_xpass_plugin_false(repo: Fixture) -> None:
    assert run(repo, "/usr/bin/true", "pytest", name="decoy") == 0
    manifest = json.loads((folder(repo) / "manifest-decoy.json").read_text())
    assert manifest["xpass_plugin"] is False


@sandboxed
@pytest.mark.parametrize(
    ("group", "filename", "payload"),
    [
        (
            "pytest",
            "('py' + 'test.xml')",
            (
                '<testsuites name="pytest tests"><testsuite name="pytest">'
                '<testcase classname="tests.test_a" name="test_ok"/></testsuite></testsuites>'
            ),
        ),
        (
            "vitest",
            "('vit' + 'est.xml')",
            (
                '<testsuites name="vitest tests"><testsuite name="src/a.test.ts">'
                '<testcase classname="src/a.test.ts" name="ok"/></testsuite></testsuites>'
            ),
        ),
    ],
)
def test_obfuscated_inline_python_cannot_supply_results(
    repo: Fixture,
    capsys: pytest.CaptureFixture[str],
    group: str,
    filename: str,
    payload: str,
) -> None:
    cases_are(repo, REF)
    commit(repo)
    encoded = base64.b64encode(payload.encode()).decode()
    code = (
        f"import base64, os, pathlib; "
        f"(pathlib.Path(os.environ['QL_EVIDENCE']) / {filename}).write_bytes("
        f"base64.b64decode({encoded!r}))"
    )
    assert run(repo, sys.executable, "-c", code, name=group) == 0
    assert results(repo) == 1
    assert "inline code cannot supply test results" in capsys.readouterr().out
    assert not (repo.root / AUDIT / "results/1.jsonl").exists()


def test_run_help_n1_uses_no_shell_and_all_examples_pass_inspector() -> None:
    assert "sh -c" not in ql.RUN_HELP
    assert "bash tools/gitleaks_tracked.sh (shell) run" in ql.RUN_HELP.replace("\n", " ")
    examples: list[tuple[list[str], bool]] = [
        (
            [
                "env",
                "CI=true",
                "PYTEST_SHARD_TOTAL=6",
                "PYTEST_SHARD_INDEX=0",
                "uv",
                "run",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                "-m",
                "not live and not browser",
                "--basetemp=/tmp/ql-pt0",
                "--junitxml=ev/pytest-0.xml",
                "tests",
                "proof/test_launcher.py",
            ],
            True,
        ),
        (
            [
                "env",
                "CI=true",
                "uv",
                "run",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                "-m",
                "browser and not live",
                "--basetemp=/tmp/ql-ptb",
                "--junitxml=ev/pytest-browser.xml",
                "tests",
            ],
            True,
        ),
        (
            [
                "npm",
                "--prefix",
                "web",
                "test",
                "--",
                "--maxWorkers=6",
                "--coverage.thresholds.lines=0",
                "--reporter=default",
                "--reporter=junit",
                "--outputFile.junit=ev/vitest.xml",
            ],
            False,
        ),
        (
            [
                "node",
                "--test",
                "--test-reporter=junit",
                "--test-reporter-destination=ev/web-scripts.xml",
                "web/scripts/*.test.mjs",
                "docs/design/preview/*.test.cjs",
            ],
            False,
        ),
        (["node", "web/scripts/ql-journey-j1.mjs"], False),
        (["npm", "--prefix", "web", "run", "test:file:gates"], False),
        (["npm", "--prefix", "web", "run", "proof:connected"], False),
        (["uv", "run", "python", "tools/quality_gate.py", "--checks", "code"], False),
        (["npm", "--prefix", "web", "run", "lint"], False),
    ]
    for cmd, expected_pytest in examples:
        info = ql._inspect_command(cmd)
        assert info.problems == [], f"{cmd}: {info.problems}"
        assert info.is_pytest is expected_pytest


# --- round-4 causal regression tests (node/npm allowlists, wrappers, xpass_plugin) -----------


@pytest.mark.parametrize(
    ("command", "needle"),
    [
        (("node", "-C", "development", "-e", "console.log(1)"), "node option '-C' is not allowed"),
        (
            ("node", "--title", "foo", "--env-file=.env", "-e", "console.log(1)"),
            "node option '--title' is not allowed",
        ),
        (
            ("node", "--test-name-pattern=only_this", "--test", "web/scripts/a.test.mjs"),
            "node option '--test-name-pattern=only_this' is not allowed",
        ),
        (
            ("node", "--test", "web/scripts/a.test.mjs", "--test-only"),
            "node option '--test-only' is not allowed",
        ),
        (
            ("node", "--test-reporter", "--eval", "web/scripts/a.test.mjs"),
            "node option '--test-reporter' requires a value",
        ),
        (("npm", "exec", "--", "node", "-e", "console.log(1)"), "npm subcommand 'exec'"),
        (("npm", "x", "--", "node", "-e", "console.log(1)"), "npm subcommand 'x'"),
        (("npm", "start"), "npm subcommand 'start'"),
        (("npm", "--script-shell=/bin/sh", "run", "lint"), "npm option '--script-shell=/bin/sh'"),
        (("npm", "run", "lint", "--script-shell=/bin/sh"), "npm option '--script-shell=/bin/sh'"),
        (("npm", "run", "lint", "--shell=/bin/sh"), "npm option '--shell=/bin/sh'"),
        (("npm", "run"), "npm run is missing a script name"),
        (("npx", "node", "-e", "console.log(1)"), "command wrapper 'npx' is not allowed"),
        (("bunx", "node", "-e", "console.log(1)"), "command wrapper 'bunx' is not allowed"),
        (("pnpx", "node", "-e", "console.log(1)"), "command wrapper 'pnpx' is not allowed"),
        (("pipx", "run", "pytest"), "command wrapper 'pipx' is not allowed"),
    ],
)
def test_run_refuses_round4_node_npm_and_wrapper_bypasses(
    repo: Fixture, capsys: pytest.CaptureFixture[str], command: tuple[str, ...], needle: str
) -> None:
    assert run(repo, *command) == 1
    assert needle in capsys.readouterr().out
    assert not folder(repo).exists()


def test_node_disallowed_options_mark_inline_and_safe_node_options_pass() -> None:
    bad = ql._inspect_command(["node", "-C", "development", "-e", "console.log(1)"])
    assert bad.is_inline is True
    assert bad.problems
    safe = ql._inspect_command(
        [
            "node",
            "--test",
            "--test-reporter",
            "junit",
            "--test-reporter-destination",
            "ev/web-scripts.xml",
            "--test-concurrency",
            "2",
            "--no-warnings",
            "--disable-warning",
            "DEP0001",
            "web/scripts/*.test.mjs",
        ]
    )
    assert safe.is_inline is False
    assert safe.problems == []


def test_manifest_claiming_xpass_plugin_for_non_pytest_fails_closed(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    cases_are(repo, REF)
    evidence(
        repo, "pytest.xml", pytest_xml(("test_ok", "pass")), command=["true"], xpass_plugin=True
    )
    assert results(repo) == 1
    assert (
        "manifest-pytest.json: xpass_plugin claimed by non-pytest command"
        in capsys.readouterr().out
    )
    assert not (repo.root / AUDIT / "results/1.jsonl").exists()
