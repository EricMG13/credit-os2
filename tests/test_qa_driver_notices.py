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
        ("cat a.md >(cat)", "2diff: /dev/fd/47: Operation not permitted"),
    ],
)
def test_saved_command_accepts_only_the_sandbox_notice(tmp_path, shell, notice):
    command = f"/bin/zsh -lc {shlex.quote(shell)}"
    result = _check_saved_command(tmp_path, command, notice)
    assert result.returncode == 0, output(result)
    assert json.loads(result.stdout) == {"unaudited_commands": [command]}


@pytest.mark.parametrize(
    ("shell", "descriptor", "reason"),
    [
        (f"cat /dev/fd/11 11<{OUTSIDE}", 11, f"event names a path outside the bundle: {OUTSIDE}"),
        (
            f"cat /dev/fd/11 11<{OUTSIDE} <(cat a.md)",
            11,
            "unaudited command reports a denied read",
        ),
        ("for i in 3 4 5; do cat /dev/fd/$i; done", 3, "unaudited command reports a denied read"),
        (BACKGROUND, 11, "unaudited command reports a denied read"),
        (f"cat {OUTSIDE} '<('", 11, f"event names a path outside the bundle: {OUTSIDE}"),
    ],
    ids=[
        "redirected-file",
        "redirected-file-with-substitution",
        "loop",
        "no-substitution",
        "audited",
    ],
)
def test_descriptor_denial_keeps_normal_command_handling(tmp_path, shell, descriptor, reason):
    command = f"/bin/zsh -lc {shlex.quote(shell)}"
    denial = f"cat: /dev/fd/{descriptor}: Operation not permitted"
    result = _check_saved_command(tmp_path, command, denial)
    assert result.returncode == 2, output(result)
    assert reason in output(result)


def test_audited_descriptor_denial_is_recorded_as_blocked_read(tmp_path):
    denial = "cat: /dev/fd/3: Operation not permitted"
    result = _check_saved_command(tmp_path, "cat /dev/fd/3", denial)
    assert result.returncode == 0, output(result)
    assert json.loads(result.stdout) == {"blocked_read": ["/dev/fd/3"]}


def test_saved_process_substitution_with_heredoc_accepts_descriptor_notice(tmp_path):
    shell = (
        "diff -u <(cat input-11/1.response.p{01,02}.md) .tmp/answer.md\n"
        "python3 - <<'PY'\nprint('check passed')\nPY"
    )
    command = f"/bin/zsh -lc {shlex.quote(shell)}"
    result = _check_saved_command(tmp_path, command, f"{FD}\ncheck passed\n")
    assert result.returncode == 0, output(result)
    assert json.loads(result.stdout) == {"unaudited_commands": [command]}


@pytest.mark.parametrize(
    ("notice", "denial"),
    [
        (NICE, f"cat: {OUTSIDE}: Operation not permitted"),
        (FD, f"cat: {OUTSIDE}: Operation not permitted"),
        ("", f"{NICE}: {OUTSIDE}"),
        ("", f"cat: {NICE}"),
        ("", NICE.replace("nice(5)", "nice(0)")),
        ("", f"cat: {FD}"),
        ("", "diff: /dev/fd/: Operation not permitted"),
        ("", f".{FD}"),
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
        "nice-zero",
        "fd-prefix",
        "fd-no-number",
        "tool-leading-punctuation",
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


def test_descriptor_notice_does_not_hide_bare_outside_path(tmp_path):
    command = f"/bin/zsh -lc {shlex.quote(SUBSTITUTION)}"
    result = _check_saved_command(tmp_path, command, f"{FD}\n{OUTSIDE}\n")
    assert result.returncode == 2, output(result)
    assert f"output names a path outside the bundle: {OUTSIDE}" in output(result)


@pytest.mark.parametrize("notice", [NICE, FD], ids=["nice", "fd"])
def test_notice_preserves_the_outside_command_path_audit(tmp_path, notice):
    command = f"/bin/zsh -lc {shlex.quote(f'diff <(cat {OUTSIDE}) b.md')}"
    result = _check_saved_command(tmp_path, command, notice)
    assert result.returncode == 0, output(result)
    assert json.loads(result.stdout) == {
        "unaudited_commands": [command],
        "outside_path_suspects": [OUTSIDE],
    }
