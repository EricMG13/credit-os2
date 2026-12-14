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


def test_read_regular_refuses_a_missing_file_under_a_symlinked_parent(tmp_path):
    from tools.host_codex_driver import _read_regular

    real = tmp_path / "real"
    real.mkdir()
    (tmp_path / "link").symlink_to(real)
    with pytest.raises(ValueError, match="cannot use symlinks"):
        _read_regular(tmp_path / "link" / "absent.md", "Answer")


@pytest.mark.parametrize("line", ["Feedback:", "Feedback:  ", "Feedback: \\t", "Feedback:\\t \\t"])
def test_escaped_tab_only_feedback_is_blank(tmp_path, line):
    from tools.host_codex_driver import _feedback_text

    assert not _feedback_text(line)


def test_text_feedback_is_not_blank():
    from tools.host_codex_driver import _feedback_text

    assert _feedback_text("Feedback: \\tfix the table")


def test_proc_descriptor_is_refused(tmp_path, monkeypatch):
    from pathlib import Path

    from tools.host_codex_driver import _allowed_absolute

    # On Linux /proc/self/fd/3 resolves to the open file inside the bundle.
    monkeypatch.setattr(Path, "resolve", lambda self: tmp_path / "a.md")
    assert not _allowed_absolute("/proc/self/fd/3", tmp_path)


@pytest.mark.parametrize(
    "extra",
    [
        ["--approved-preset-modules", "CP-1", "CP-8"],
        ["--modules", "CP-1", "--approved-preset-modules", "CP-8"],
    ],
)
def test_approved_preset_with_cp8_is_refused_naming_prior_none(extra):
    from tools.host_codex_driver import _launcher_options

    with pytest.raises(ValueError, match="--prior none"):
        _launcher_options(["--config", "host", *extra])


def test_s3_reads_the_scored_attempts_own_method_checks(tmp_path):
    import importlib.util
    import shutil
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "qa_signature_scan_s10", Path(__file__).parents[1] / "tools/qa_signature_scan.py"
    )
    scan = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scan)
    run = tmp_path / "run"
    shutil.copytree(Path(__file__).parent / "fixtures/qa_root_cause/scan/run", run)
    before = scan.scan_run(run)["CP-2"]["S3_method_checks"]
    # the scored attempt's own file really was read (four checks), not nothing
    assert before == {
        "agreed_by_value": 1,
        "agreed_presence_only": 1,
        "not_calculable": 1,
        "not_checked": 1,
    }
    own = next(run.glob("requests/CP-2/*/*.method-checks.json"))
    stray = own.with_name("9.method-checks.json")
    stray.write_text(json.dumps({"checks": [{"status": "not checked"}]}), encoding="utf-8")
    assert scan.scan_run(run)["CP-2"]["S3_method_checks"] == before


@pytest.mark.parametrize(
    ("shell", "notice"),
    [
        ("cp - .tmp/out; cat input-11/a.p{01,02}.md", "cp: -: Operation not permitted"),
        ("ls -; cat input-11/a.p{01,02}.md", "ls: -: Operation not permitted"),
        ("cat input-11/a.p{01,02}.md | ls -", "cat: -: Operation not permitted"),
        ("cat input-11/a.p{01,02}.md | diff -u a b", "diff: -: Operation not permitted"),
        (
            "diff -u - .tmp/answer.md; cat input-11/a.p{01,02}.md",
            "diff: -: Operation not permitted",
        ),
        ("cat input-11/a.p{01,02}.md | cat '-'", "cat: -: Operation not permitted"),
        ("cat input-11/a.p{01,02}.md | cat > -", "cat: -: Operation not permitted"),
    ],
)
def test_dash_notice_without_a_pipe_into_that_tool_still_fails(tmp_path, shell, notice):
    result, _ = _run(tmp_path, notice + "\n", shell)
    assert result.returncode == 2, output(result)


def test_dash_notice_accepted_for_a_later_pipe_stage(tmp_path):
    shell = "cat input-11/a.p{01,02}.md | sort | diff -u - .tmp/answer.md"
    result, _ = _run(tmp_path, "diff: -: Operation not permitted\n", shell)
    assert result.returncode == 0, output(result)


@pytest.mark.parametrize("token", ["//proc/self/fd/3", "/tmp/../proc/self/fd/3", "//dev/fd/3"])
def test_proc_and_dev_fd_are_refused_after_normalising(tmp_path, monkeypatch, token):
    from pathlib import Path

    from tools.host_codex_driver import _allowed_absolute

    monkeypatch.setattr(Path, "resolve", lambda self: tmp_path / "a.md")
    assert not _allowed_absolute(token, tmp_path)


def test_a_repeated_approved_preset_modules_still_names_the_earlier_cp8():
    from tools.host_codex_driver import _launcher_options

    with pytest.raises(ValueError, match="--prior none"):
        _launcher_options(
            [
                "--config",
                "host",
                "--approved-preset-modules",
                "CP-8",
                "--approved-preset-modules",
                "CP-1",
            ]
        )


@pytest.mark.parametrize(
    ("shell", "notice"),
    [
        ("cp - .tmp/out; cat input-11/a.p{01,02}.md | cp - .tmp/x", "cp"),
        ("diff -u - a; cat input-11/b.p{01,02}.md | diff -u - c", "diff"),
        ("cat - input-11/a.p{01,02}.md | cat -", "cat"),
        ("cat input-11/a.p{01,02}.md | ls -", "ls"),
        ("cat input-11/a.p{01,02}.md | head -", "head"),
        ("cat input-11/a.p{01,02}.md | tail -", "tail"),
        ("cat input-11/a.p{01,02}.md | wc -", "wc"),
        ("cat input-11/a.p{01,02}.md | cp - .tmp/x", "cp"),
        ("eval 'diff - b'; cat input-11/a.p{01,02}.md | diff - c", "diff"),
        ("diff - a; sh -c 'cat input-11/b.p{01,02}.md | diff - c'", "diff"),
    ],
)
def test_dash_notice_needs_one_standalone_dash_in_a_named_tool(tmp_path, shell, notice):
    result, _ = _run(tmp_path, f"{notice}: -: Operation not permitted\n", shell)
    assert result.returncode == 2, output(result)


def test_dash_notice_accepted_for_one_dash_in_a_nested_pipe(tmp_path):
    shell = "sh -c 'cat input-11/a.p{01,02}.md | diff -u - b'"
    result, _ = _run(tmp_path, "diff: -: Operation not permitted\n", shell)
    assert result.returncode == 0, output(result)
