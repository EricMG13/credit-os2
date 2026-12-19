"""Guards in tools/dev_done_gate.py that no other test notices losing (HARNESS-Q-015)."""

from __future__ import annotations

import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.test_dev_done_gate import (
    PYTEST_FILE,
    REPO,
    Fixture,
    allowed,
    blocked,
    fake_commands,
    git,
    snapshot,
    xml,
)


@pytest.fixture
def fx(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Iterator[Fixture]:
    fixture = Fixture(tmp_path.resolve(), capsys)
    try:
        yield fixture
    finally:
        for path in reversed(fixture.roots):
            git(REPO, "worktree", "remove", "--force", str(path))


def stop_blocked(fx: Fixture, reason: str) -> None:
    allowed(fx.call("Start"))
    out = fx.call("Stop")
    blocked(out, fx.result("blocked"), reason)


def test_base_must_be_an_ancestor_of_head(fx: Fixture, monkeypatch: pytest.MonkeyPatch) -> None:
    fx.write(PYTEST_FILE)
    tree = subprocess.check_output(
        ["git", "rev-parse", "HEAD^{tree}"], cwd=fx.root, text=True, timeout=30
    ).strip()
    orphan = subprocess.check_output(
        ["git", "commit-tree", tree, "-m", "unrelated base"],
        cwd=fx.root,
        text=True,
        timeout=30,
        env={
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.invalid",
            "PATH": "/usr/bin:/bin:/usr/local/bin",
        },
    ).strip()
    assert fx.arm(tests=(PYTEST_FILE,), base=orphan) == 0
    fake_commands(monkeypatch, junit=xml())
    stop_blocked(fx, "base not an ancestor of HEAD")


def test_named_test_reached_through_a_symlink_out_of_the_worktree_is_refused(
    fx: Fixture, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "test_x.py").write_text("def test_ok():\n    pass\n")
    (fx.root / "tests").mkdir(exist_ok=True)
    (fx.root / "tests/escape").symlink_to(outside, target_is_directory=True)
    assert fx.arm(tests=("tests/escape/test_x.py",)) == 0
    fake_commands(monkeypatch, junit=xml())
    stop_blocked(fx, "named test outside worktree: tests/escape/test_x.py")


def test_named_test_file_missing_is_refused_before_any_command(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert fx.arm(tests=("tests/test_not_there.py",)) == 0
    calls = fake_commands(monkeypatch, junit=xml())
    stop_blocked(fx, "named test missing: tests/test_not_there.py")
    assert calls == []


def test_named_node_with_one_skipped_parametrisation_fails(
    fx: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    node = PYTEST_FILE + "::test_p"
    fx.write(PYTEST_FILE)
    assert fx.arm(tests=(node,)) == 0
    allowed(fx.call("Start"))
    proof = snapshot(fx)
    case = '<testcase file="tests/test_a.py" classname="tests.test_a" name="test_p[{}]"'
    fake_commands(
        monkeypatch,
        junit=xml(case.format("a") + "/>", case.format("b") + '><skipped message="s"/></testcase>'),
    )
    out = fx.call("Stop")
    result = fx.result("blocked", snapshot=proof)
    blocked(out, result, f"named test not run: {node}")
    assert result["cases"][node] == {"passed": 1, "failed": 0, "skipped": 1}
