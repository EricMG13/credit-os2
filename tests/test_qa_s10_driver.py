"""S10 driver fixes: sandbox pipe notice, parent check, blank feedback, /proc."""

import json
import shlex

import pytest
from test_qa_host_codex_driver import output
from test_qa_p637_fix1 import _check_saved_command

PIPE = "cat input-11/1.response.p{01,02}.md | diff -u - .tmp/answer.md"


def _run(tmp_path, notice, shell=PIPE):
    command = f"/bin/zsh -lc {shlex.quote(shell)}"
    return _check_saved_command(tmp_path, command, notice), command


def test_pipe_notice_for_stdin_dash_is_accepted(tmp_path):
    result, _ = _run(tmp_path, "diff: -: Operation not permitted\n")
    assert result.returncode == 0, output(result)
    assert json.loads(result.stdout) == {"unaudited_commands": [_run(tmp_path, "")[1]]}


@pytest.mark.parametrize(
    "notice",
    [
        "diff: /Users/x/a.txt: Operation not permitted",
        "diff: -: a.txt: Operation not permitted",
        "diff: - x: Operation not permitted",
        "/tmp/diff: -: Operation not permitted",
        "diff: --: Operation not permitted",
    ],
)
def test_pipe_notice_variants_still_fail(tmp_path, notice):
    result, _ = _run(tmp_path, notice)
    assert result.returncode == 2, output(result)


def test_host_guidance_follows_the_path_the_request_names():
    from deploy_workflow.owners.cpos_launch_host import HOST_READING

    assert "at the request's Answer path" not in HOST_READING
    assert "path your request names for the answer" in HOST_READING
