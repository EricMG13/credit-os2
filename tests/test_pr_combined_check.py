"""Focused tests for the combined-tree runner's input and result boundaries."""

import json
import os
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import pr_combined_check as runner


def test_sync_matches_the_fast_tests_job():
    workflow = yaml.safe_load((ROOT / ".github/workflows/checks.yml").read_text())
    steps = workflow["jobs"]["fast-tests-shard"]["steps"]
    (sync,) = [
        shlex.split(step["run"]) for step in steps if step.get("run", "").startswith("uv sync ")
    ]
    assert [arg for arg in runner.SYNC if arg != "--offline"] == sync
    assert runner.SYNC.count("--offline") == 1


@pytest.mark.parametrize(
    "overrides", [["--timeout", "nan"], ["--timeout", "0"], ["--repo", "a/.."]]
)
def test_argument_errors_exit_four_without_json(overrides, capsys):
    args = ["0" * 40, "--base", "1" * 40, "--repo", "owner/project", *overrides]
    assert runner.main(args) == 4
    captured = capsys.readouterr()
    assert captured.out == ""
    assert f"{overrides[0]} must be" in captured.err


def test_selectors_validate_the_path_before_its_node_id(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    test_file = root / "test_example.py"
    test_file.touch()
    (root / "local.py").symlink_to(test_file)
    (root / "outside.py").symlink_to(tmp_path / "different_file.py")

    runner.validate_selectors(["./local.py::test_param[../value]"], root)
    for selector in ("outside.py", "inside/../test_example.py", "@options", "-k"):
        with pytest.raises(runner.RunError) as raised:
            runner.validate_selectors([selector], root)
        assert str(raised.value) == f"invalid test selector: {selector}"


def test_junit_counts_distinguish_failures_and_errors(tmp_path):
    report = tmp_path / "junit.xml"
    report.write_text(
        '<testsuites><testsuite tests="8" failures="2" skipped="1" errors="3"/></testsuites>'
    )
    assert runner.test_counts(report, 1) == {"passed": 2, "failed": 2, "skipped": 1, "errors": 3}
    with pytest.raises(runner.RunError, match="contradict pytest exit 0"):
        runner.test_counts(report, 0)


@pytest.mark.parametrize(
    ("xml", "diagnostic"),
    [
        ('<testsuite tests="2" failures="0" skipped="2" errors="0"/>', "not exercised"),
        ('<testsuite tests="2" failures="0" skipped="3" errors="0"/>', "counts exceed"),
        ('<testsuite tests="2" failures="0" skipped="0"/>', "missing or invalid test counts"),
        ('<!DOCTYPE testsuite><testsuite tests="1"/>', "unexpected DOCTYPE"),
    ],
)
def test_junit_refuses_unusable_counts(tmp_path, xml, diagnostic):
    report = tmp_path / "junit.xml"
    report.write_text(xml)
    with pytest.raises(runner.RunError, match=diagnostic):
        runner.test_counts(report, 0)


def test_pytest_exit_five_precedes_reading_a_missing_junit_file(tmp_path):
    with pytest.raises(runner.RunError, match="not exercised"):
        runner.test_counts(tmp_path / "missing.xml", 5)


def prepare_runner_fixture(tmp_path, monkeypatch, gate_source):
    def run(*args):
        return subprocess.check_output(args, cwd=repo, text=True, timeout=15).strip()

    repo = tmp_path / "owner" / "project.git"
    repo.mkdir(parents=True)
    run("git", "init", "--initial-branch=main")
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "cleanup-fixture"\nversion = "0.1.0"\n'
        'requires-python = ">=3.11"\n[project.optional-dependencies]\nwork-pc = []\n'
        "[dependency-groups]\ndev = []\n"
    )
    (repo / "tools").mkdir()
    (repo / "tools/quality_gate.py").write_text(gate_source)
    home = tmp_path / "home"
    home.mkdir()
    (home / ".gitconfig").write_text(
        f'[url "{tmp_path.as_uri()}/"]\n\tinsteadOf = https://github.com/\n'
        "[user]\n\tname = Test\n\temail = test@example.invalid\n"
    )
    python_bin = tmp_path / "bin"
    python_bin.mkdir()
    (python_bin / "python3").symlink_to(Path(sys.executable).resolve())
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", f"{python_bin}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("UV_CACHE_DIR", str(tmp_path / "uv-cache"))
    run("uv", "lock", "--offline", "--python", sys.executable)
    run("git", "add", "pyproject.toml", "uv.lock", "tools/quality_gate.py")
    run("git", "commit", "-m", "Cleanup fixture")
    base = run("git", "rev-parse", "HEAD")
    caller_tmp = tmp_path / "caller-temp"
    caller_tmp.mkdir()
    monkeypatch.setenv("TMPDIR", str(caller_tmp))
    monkeypatch.chdir(repo)
    return base, caller_tmp


@pytest.mark.parametrize("same_contents", [False, True])
def test_runner_refuses_case_colliding_checkout(tmp_path, monkeypatch, capfd, same_contents):
    case_check = tmp_path / "case_check"
    case_check.touch()
    if not case_check.with_name("CASE_CHECK").exists():
        pytest.skip("checkout filesystem is case-sensitive")

    base, _ = prepare_runner_fixture(tmp_path, monkeypatch, "")

    def git(*args, input=None):
        return subprocess.check_output(["git", *args], input=input, text=True, timeout=15).strip()

    lower_path = "tests/test_x.py"
    upper_path = "tests/test_X.py"
    passing = "def test_x():\n    assert True\n"
    failing = "def test_x():\n    assert False\n"
    Path("tests").mkdir()
    Path(lower_path).write_text(passing)
    git("add", lower_path)
    blob = git("hash-object", "-w", "--stdin", input=passing if same_contents else failing)
    git(
        "-c",
        "core.ignorecase=false",
        "update-index",
        "--add",
        "--cacheinfo",
        f"100644,{blob},{upper_path}",
    )
    git("checkout", "-b", "candidate")
    git("commit", "-m", "Candidate with two case-distinct paths")
    candidate = git("rev-parse", "HEAD")

    status = runner.main([candidate, "--base", base, "--repo", "owner/project"])

    captured = capfd.readouterr()
    assert status == 4, captured
    assert captured.out == ""
    assert "checkout does not match HEAD" in captured.err
    assert lower_path in captured.err or upper_path in captured.err
    assert "uv sync" not in captured.err


def test_runner_refuses_tracked_file_removed_during_checkout(tmp_path, monkeypatch, capfd):
    base, _ = prepare_runner_fixture(tmp_path, monkeypatch, "")
    original_output = runner.output

    def remove_after_checkout(*args, cwd=None, env=None):
        result = original_output(*args, cwd=cwd, env=env)
        if args[:3] == ("git", "checkout", "--detach"):
            (cwd / "pyproject.toml").unlink()
        return result

    monkeypatch.setattr(runner, "output", remove_after_checkout)

    status = runner.main([base, "--base", base, "--repo", "owner/project"])

    captured = capfd.readouterr()
    assert status == 4, captured
    assert captured.out == ""
    assert "checkout does not match HEAD" in captured.err
    assert "pyproject.toml" in captured.err
    assert "uv sync" not in captured.err


def test_runner_cleans_child_temp_files_without_touching_caller_files(tmp_path, monkeypatch, capfd):
    base, caller_tmp = prepare_runner_fixture(
        tmp_path,
        monkeypatch,
        "import os\nfrom pathlib import Path\n"
        '(Path(os.environ["TMPDIR"]) / "gate-temporary-file").touch()\n',
    )
    keep = caller_tmp / "caller-owned-file"
    keep.write_text("preserve me")

    status = runner.main([base, "--base", base, "--repo", "owner/project"])

    captured = capfd.readouterr()
    assert status == 0, captured.err
    assert json.loads(captured.out)["gate"] == "pass"
    assert not list(caller_tmp.glob("uv-*.lock"))
    assert not (caller_tmp / "gate-temporary-file").exists()
    assert not list(caller_tmp.glob("pr-combined-check-*"))
    assert keep.read_text() == "preserve me"


@pytest.mark.parametrize("stop_signal", [signal.SIGINT, signal.SIGTERM])
def test_interrupted_runner_cleans_up_the_gate_process_group(tmp_path, monkeypatch, stop_signal):
    started = tmp_path / "grandchild-started"
    finished = tmp_path / "grandchild-finished"
    grandchild = (
        "import time\nfrom pathlib import Path\n"
        f"Path({str(started)!r}).touch()\n"
        "time.sleep(2)\n"
        f"Path({str(finished)!r}).touch()\n"
    )
    base, caller_tmp = prepare_runner_fixture(
        tmp_path,
        monkeypatch,
        "import subprocess, sys\n"
        f"subprocess.run([sys.executable, '-c', {grandchild!r}], check=True, timeout=5)\n",
    )
    with subprocess.Popen(
        [sys.executable, "-I", runner.__file__, base, "--base", base, "--repo", "owner/project"],
        start_new_session=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as process:
        try:
            deadline = time.monotonic() + 10
            while not started.exists() and process.poll() is None and time.monotonic() < deadline:
                time.sleep(0.02)
            assert started.exists(), "the gate's child never started"
            process.send_signal(stop_signal)
            stdout, stderr = process.communicate(timeout=8)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=3)

    assert process.returncode != 0, stderr
    assert stdout == b""
    assert not finished.exists(), "the gate's child survived the interruption"
    assert not list(caller_tmp.glob("pr-combined-check-*")), "the interrupted run left its clone"
