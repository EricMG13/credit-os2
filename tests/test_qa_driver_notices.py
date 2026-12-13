"""Saved-event regressions for narrowly scoped sandbox diagnostics."""

import json
import shlex

import pytest
from test_qa_host_codex_driver import output
from test_qa_p637_fix1 import _check_saved_command

NICE = "zsh:1: nice(5) failed: operation not permitted"
FD = "diff: /dev/fd/11: Operation not permitted"
BACKGROUND = 'cat "$INPUT" &'
SUBSTITUTION = "diff <(cat a.md) b.md"
OUTSIDE = "/Users/x/a.txt"


@pytest.mark.parametrize(
    ("shell", "notice"),
    [
        (BACKGROUND, NICE),
        (BACKGROUND, NICE.replace("zsh:1:", "zsh:27:")),
        (SUBSTITUTION, FD),
        (SUBSTITUTION, "diff.tool_2+-: /dev/fd/47: Operation not permitted"),
    ],
)
def test_saved_command_accepts_only_the_sandbox_notice(tmp_path, shell, notice):
    command = f"/bin/zsh -lc {shlex.quote(shell)}"
    result = _check_saved_command(tmp_path, command, notice)
    assert result.returncode == 0, output(result)
    assert json.loads(result.stdout) == {"unaudited_commands": [command]}


@pytest.mark.parametrize(
    ("notice", "denial"),
    [
        (NICE, f"cat: {OUTSIDE}: Operation not permitted"),
        (FD, f"cat: {OUTSIDE}: Operation not permitted"),
        ("", f"{NICE}: {OUTSIDE}"),
        ("", f"cat: {NICE}"),
        ("", "diff: /dev/fd/../../etc/passwd: Operation not permitted"),
        ("", "diff: /dev/fd/11/x: Operation not permitted"),
        ("", "diff: /dev/disk0: Operation not permitted"),
        ("", "/tmp/diff: /dev/fd/11: Operation not permitted"),
        ("", f"diff: /dev/fd/11: {OUTSIDE}: Operation not permitted"),
    ],
    ids=[
        "after-nice",
        "after-fd",
        "nice-path",
        "nice-prefix",
        "fd-traversal",
        "fd-child",
        "disk",
        "tool-path",
        "fd-extra-path",
    ],
)
def test_saved_command_still_refuses_other_denials(tmp_path, notice, denial):
    command = f"/bin/zsh -lc {shlex.quote(SUBSTITUTION)}"
    stdout = f"{notice}\n{denial}" if notice else denial
    result = _check_saved_command(tmp_path, command, stdout)
    assert result.returncode == 2, output(result)
    assert f"unaudited command reports a denied read: {denial}" in output(result)


@pytest.mark.parametrize("notice", [NICE, FD], ids=["nice", "fd"])
def test_notice_preserves_the_outside_command_path_audit(tmp_path, notice):
    command = f"/bin/zsh -lc {shlex.quote(f'diff <(cat {OUTSIDE}) b.md')}"
    result = _check_saved_command(tmp_path, command, notice)
    assert result.returncode == 0, output(result)
    assert json.loads(result.stdout) == {
        "unaudited_commands": [command],
        "outside_path_suspects": [OUTSIDE],
    }
