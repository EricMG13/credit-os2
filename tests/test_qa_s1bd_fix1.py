"""Offline regressions for the S1b/S1d review findings."""

import json
import shlex
import subprocess
from pathlib import Path

import pytest
from test_qa_host_codex_driver import (
    FIXTURES,
    SCOPE,
    command_output,
    driver_cli,
    jsonl,
    output,
    reference_run,
)
from test_qa_host_codex_driver import case as driver_case
from test_qa_s1d_register_scope import _deep_argv

from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.owners import cpos, cpos_launch, cpos_launch_methods
from tools import host_codex_driver as driver

case = driver_case


@pytest.mark.parametrize(
    "warning", ["ignored", "falling back", "cannot both be set", "failed to load"]
)
def test_permission_warning_is_logged_and_refuses_answer(tmp_path, monkeypatch, warning):
    message = f"Configuration warning: {warning}"
    events = tmp_path / "call.events.jsonl"

    def reply(argv, *, stdout, **_kwargs):
        stdout.write((FIXTURES / "bundle-read.jsonl").read_bytes())
        Path(argv[argv.index("-o") + 1]).write_text("Synthetic answer.", encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, stderr=(message + "\n").encode())

    monkeypatch.setattr(driver.subprocess, "run", reply)
    route = driver.CodexRoute("example", "medium", "default", 10)
    with pytest.raises(ValueError, match=message):
        driver.call_codex(route, tmp_path, events, driver.Telemetry())
    assert (tmp_path / "call.stderr.log").read_text() == message + "\n"


@pytest.mark.parametrize(
    ("command", "stdout", "diagnostic"),
    [
        ("cat REQUEST.md", "Listed file: /Users/example/other.txt\n", "/Users/example/other.txt"),
    ],
)
def test_saved_events_refuse_unverified_paths(tmp_path, command, stdout, diagnostic):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    event = command_output("item_2", command, stdout)
    event["item"]["command"] = command
    path = tmp_path / "events.jsonl"
    path.write_text(json.dumps(event) + "\n", encoding="utf-8")
    result = driver_cli("--check-events", str(path), "--bundle-root", str(bundle))
    assert result.returncode != 0, output(result)
    assert diagnostic in output(result)


@pytest.mark.parametrize(
    ("command", "suspect"),
    [
        ("bash -lc 'cat /Users/example/other.txt'", "/Users/example/other.txt"),  # D822
        ("sh -c 'cat /Users/example/other.txt'", "/Users/example/other.txt"),  # D822
        ("cat ~/report.txt", "~/report.txt"),  # D822
        ("cd", "cd"),  # D822
        ("/bin/zsh -lc 'builtin cd; cat REQUEST.md'", "cd"),  # D822
        ("/bin/zsh -lc '{ cd; cat REQUEST.md; }'", "cd"),  # D822
        ("/bin/zsh -lc 'if true; then cd; fi; cat REQUEST.md'", "cd"),  # D822
        ("/bin/zsh -lc 'grep -f/Users/x/p input-1/a.md'", "/Users/x/p"),  # D822
    ],
)
def test_saved_events_report_command_text_suspects(tmp_path, command, suspect):
    event = command_output("item_2", command, "")
    event["item"]["command"] = command
    path = tmp_path / "events.jsonl"
    path.write_text(json.dumps(event) + "\n", encoding="utf-8")
    result = driver_cli("--check-events", str(path), "--bundle-root", str(tmp_path))
    assert result.returncode == 0, output(result)  # D822
    assert suspect in json.loads(result.stdout)["outside_path_suspects"]  # D822


# D792/D798: unverifiable construct is logged as unaudited, not a failure
@pytest.mark.parametrize("command", ["cat ${DOCUMENT}/report.txt"])
def test_saved_events_report_unaudited_paths(tmp_path, command):
    event = command_output("item_2", command, "")
    event["item"]["command"] = command
    path = tmp_path / "events.jsonl"
    path.write_text(json.dumps(event) + "\n", encoding="utf-8")
    result = driver_cli("--check-events", str(path), "--bundle-root", str(tmp_path))
    assert result.returncode == 0, output(result)
    assert json.loads(result.stdout)["unaudited_commands"] == [command]


def test_denied_read_is_distinct_from_successful_outside_read(case):
    events = jsonl(FIXTURES / "bundle-read.jsonl")
    denied = command_output(
        "item_2",
        "cat /Users/example/other.txt",
        "cat: /Users/example/other.txt: Operation not permitted\n",
    )
    denied["item"]["exit_code"] = 1
    started = json.loads(json.dumps(denied))
    started["type"] = "item.started"
    started["item"].update(exit_code=None, aggregated_output="", status="in_progress")
    events[-1:-1] = [started, denied]
    result = case.drive("--max-calls", "1", replies=[{"events": events}])
    (record,) = case.records
    assert record["blocked_read"], output(result)
    assert case.answers


def test_event_check_refuses_compacted_calls(tmp_path):
    events = tmp_path / "events.jsonl"
    events.write_text('{"type":"context.compacted"}\n', encoding="utf-8")
    result = driver_cli("--check-events", str(events), "--bundle-root", str(tmp_path))
    assert result.returncode != 0 and "compacted" in output(result)


def test_saved_denied_read_emits_a_blocked_read_record(tmp_path):
    events = tmp_path / "events.jsonl"
    denied = command_output(
        "item_2",
        "cat /Users/example/other.txt",
        "cat: /Users/example/other.txt: Operation not permitted\n",
    )
    denied["item"]["exit_code"] = 1
    events.write_text(json.dumps(denied) + "\n", encoding="utf-8")

    result = driver_cli("--check-events", str(events), "--bundle-root", str(tmp_path))
    assert result.returncode == 0, output(result)
    assert "/Users/example/other.txt" in json.loads(result.stdout)["blocked_read"][0]


@pytest.mark.parametrize(
    ("command", "stdout", "diagnostic"),
    [
        ("cat ./REQUEST.md", "Brent US$/bbl and EUR €/MWh", ""),
        ("find . -name '*.md'", "./REQUEST.md\n./input-1/a.p01.md\n", ""),
        ("cat input-1/a.md", "<td>4.2x</td> /s/ Jane Doe /EBITDA", ""),
        ("sed -n '/Revenue/,/EBITDA/p' input-1/a.md", "", ""),
        ("awk '{print $NF}' input-1/a.md", "", ""),
        ('for f in input-1/*.md; do wc -l "$f"; done', "", ""),
        # D792/D798: unverifiable construct is logged as unaudited, not a failure
        (r"cat $'\x2fUsers\x2fx'", "", ""),
        # D792/D798: unverifiable construct is logged as unaudited, not a failure
        (r"cat $(printf '\057Users\057x')", "", ""),
        (
            r"cat $(printf '\057Users\057x')",
            "cat: /Users/x: Operation not permitted",
            "/Users/x: Operation not permitted",
        ),
        ("cat REQUEST.md", "error at /private/var/db/x\n", "/private/var/db/x"),
        ("cat /Users/x/y", "Operation not permitted", "/Users/x/y"),
        (
            "cat /Users/e/readable /private/tmp/denied",
            "cat: /private/tmp/denied: Operation not permitted\n",
            "/Users/e/readable",
        ),
    ],
)
def test_event_audit_matches_shell_paths_and_denials(tmp_path, command, stdout, diagnostic):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    events = tmp_path / "events.jsonl"
    event = command_output("item_2", command, stdout)
    event["item"]["command"] = "/bin/zsh -lc " + shlex.quote(command)
    if stdout.startswith(("error", "Operation", "cat:")):
        event["item"]["exit_code"] = 1
    events.write_text(json.dumps(event) + "\n", encoding="utf-8")
    result = driver_cli("--check-events", str(events), "--bundle-root", str(bundle))
    if diagnostic:
        assert result.returncode != 0, output(result)
        assert diagnostic in output(result)
    else:
        assert result.returncode == 0, output(result)
        if command in (r"cat $'\x2fUsers\x2fx'", r"cat $(printf '\057Users\057x')"):
            assert json.loads(result.stdout)["unaudited_commands"] == [event["item"]["command"]]


@pytest.mark.parametrize(
    ("command", "suspect"),
    [
        ("cat //Volumes/Example/file.txt", "/Volumes/Example/file.txt"),  # D822
        ("grep -f//Volumes/Example/patterns REQUEST.md", "/Volumes/Example/patterns"),  # D822
        ("INPUT=///Volumes/Example/file.txt cat REQUEST.md", "/Volumes/Example/file.txt"),  # D822
        ("cat < //Volumes/Example/file.txt", "/Volumes/Example/file.txt"),  # D822
        ("ls //", "/"),  # D822
        ("cat /V*/Example/file.txt", "/V*/Example/file.txt"),  # D822
        ("cat /[V]olumes/Example/file.txt", "/[V]olumes/Example/file.txt"),  # D822
        ("cat /?olumes/Example/file.txt", "/?olumes/Example/file.txt"),  # D822
        ("nice sh -ce 'cd / && cat example.txt'", "/"),  # D822
        ("cat file:///Volumes/Example/file.txt", "file:///Volumes/Example/file.txt"),  # D822
    ],
)
def test_operand_audit_reports_path_suspects(tmp_path, command, suspect):
    item = command_output("item_2", command, "")["item"]  # D822
    item["command"] = command  # D822
    record = driver.Telemetry()  # D822
    driver._audit_item(item, tmp_path, record, completed=True)  # D822
    assert suspect in record.outside_path_suspects  # D822


def test_operand_audit_reports_unaudited_path(tmp_path):
    # D792/D798: unverifiable construct is logged as unaudited, not a failure
    command = "sh -c 'cat .?/.?/example.txt'"
    unaudited = []
    blocked = driver._check_command(command, "", tmp_path, tmp_path, unaudited_commands=unaudited)
    assert blocked == []
    assert unaudited == [command]


def test_compound_command_cannot_credit_a_denial_in_merged_output(tmp_path):
    path = "/Volumes/Example/file.txt"
    denial = f"cat: {path}: Operation not permitted"
    command = f"cat {path}; echo {shlex.quote(denial)}"
    with pytest.raises(driver.OutsideBundle, match=path):
        driver._check_command(command, denial, tmp_path, tmp_path)


@pytest.mark.parametrize(
    ("tool", "denial"),
    [
        ("cat", "cat: /Users/Example/QA Files/[input].md: Operation not permitted"),
        (
            "rg -n Revenue",
            "rg: /Users/Example/QA Files/[input].md: Operation not permitted (os error 1)",
        ),
        ("wc -l", "wc: /Users/Example/QA Files/[input].md: open: Operation not permitted"),
        ("cat", "zsh:1: operation not permitted: /Users/Example/QA Files/[input].md"),
    ],
)
def test_denial_attributes_the_complete_normalised_operand(tmp_path, tool, denial):
    command = f"{tool} '//Users/Example/QA Files/./[input].md'"
    assert driver._check_command(command, denial, tmp_path, tmp_path) == [
        "/Users/Example/QA Files/[input].md"
    ]


def test_output_accepts_exact_spaced_bundle_path(tmp_path):
    bundle = (tmp_path / "QA Runs" / "bundle").resolve()
    bundle.mkdir(parents=True)
    assert driver._check_command("pwd", f"{bundle}\n", bundle, bundle) == []
    for line in (f"{bundle}-other\n", f"{bundle}\n/Users/Example/outside.md\n"):
        with pytest.raises(driver.OutsideBundle, match="outside the bundle"):
            driver._check_command("pwd", line, bundle, bundle)


def test_error_item_refuses_answer(tmp_path, monkeypatch):
    message = "Configured filesystem path will be ignored."

    def reply(argv, *, stdout, **_kwargs):
        event = {"type": "item.completed", "item": {"type": "error", "message": message}}
        stdout.write(json.dumps(event).encode() + b"\n")
        stdout.write((FIXTURES / "bundle-read.jsonl").read_bytes())
        Path(argv[argv.index("-o") + 1]).write_text("Synthetic answer.", encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, stderr=b"")

    monkeypatch.setattr(driver.subprocess, "run", reply)
    route = driver.CodexRoute("example", "medium", "default", 10)
    with pytest.raises(ValueError, match="Codex error item: " + message):
        driver.call_codex(route, tmp_path, tmp_path / "call.events.jsonl", driver.Telemetry())


def test_pinned_symlink_is_refused(case):
    drop = case.folder / "drop"
    (source,) = drop.iterdir()
    alias = drop / "alias.txt"
    alias.symlink_to(source)
    result = case.drive()
    assert result.returncode != 0
    assert "alias.txt" in output(result)
    assert not case.calls


def test_fresh_handoffs_need_no_hypothetical_pins(case, capsys):
    asks, _, _ = reference_run(case, capsys)
    first = asks[0].answer.read_text()
    case.run.rename(case.folder / "reference")
    result = case.drive(replies=[{"answer": first + "\n\n"}])
    assert result.returncode == 0, output(result)
    assert len(case.answers) == len(asks)
    assert {ask.answer for ask in asks} != set(case.answers)


def test_long_utf8_source_line_is_paged_and_indexed(case):
    source = case.folder / "drop" / "capture.txt"
    raw = ("x" + "𐐀" * 10_000 + "\n").encode()
    source.write_bytes(raw)
    result = case.drive(split_source=source.name, replies=[{"answer": False, "exit": 1}])
    assert result.returncode != 0
    (call,) = case.calls
    pages = [bytes.fromhex(value) for _, value in sorted(call["pages"].items())]
    assert len(pages) == 5 and all(0 < len(page) <= 8192 for page in pages)
    assert "".join(page.decode() for page in pages).encode() == raw
    assert call["request"].lower().count("continuation") == len(pages) - 1


def test_checker_uses_pinned_scope_after_prepare_and_reopen(tmp_path):
    argv = _deep_argv(tmp_path)
    run = tmp_path.resolve() / "out"
    scope = driver._restore_scope(run)
    assert "T2.7" not in cpos_launch.required_registers("CP-2", "deep_credit_assessment")
    with cpos_launch_methods.register_scope_override(scope, run, read_bytes=Path.read_bytes):
        assert "T2.7" in cpos_launch.required_registers("CP-2", "deep_credit_assessment")
    assert "T2.7" not in cpos_launch.required_registers("CP-2", "deep_credit_assessment")

    for override in (scope, None):
        prepared = cpos_launch.prepare(
            argv[argv.index("--context") + 1],
            argv[argv.index("--sources") + 1],
            run,
            config="host",
            cap=None,
            prior="none",
            register_scope_path=override,
        )
        task = HandoffTask(
            prepared.plan.run, "CP-2", (run / "instructions/CP-2.md").read_bytes(), {}, {}, 1, ()
        )
        issues = cpos_launch._method_issues(task, "## Request\n")
        assert any(issue.startswith("Missing registers:") and "T2.7" in issue for issue in issues)


@pytest.mark.parametrize("retained", [False, True], ids=["acceptance", "evidence"])
def test_shared_completeness_uses_scope_pinned_before_reopen(tmp_path, retained):
    argv = _deep_argv(tmp_path)
    run = tmp_path.resolve() / "out"
    scope = driver._restore_scope(run)

    def prepare(override):
        return cpos_launch.prepare(
            argv[argv.index("--context") + 1],
            argv[argv.index("--sources") + 1],
            run,
            config="host",
            cap=None,
            prior="none",
            register_scope_path=override,
        )

    prepare(scope)
    prepared = prepare(None)
    task = HandoffTask(
        prepared.plan.run, "CP-2", (run / "instructions/CP-2.md").read_bytes(), {}, {}, 1, ()
    )
    response = "### T2.7 Financial Profile Scorecard\n\n| Other |\n| --- |\n| Example |\n"
    if retained:
        record = tmp_path / "checks.json"
        cpos._retain_method_checks(record, task, response.encode())
        checks = json.loads(record.read_bytes())["checks"]
        assert any(row["register"] == "T2.7" and row["status"] == "missing" for row in checks)
    else:
        issues = cpos_launch._shared_method_issues(task, response, ())
        assert any("T2.7" in issue and "column" in issue for issue in issues)


def test_writer_label_is_logged_without_changing_launcher_args(case):
    result = case.drive("--writer", "Declared writer", "--max-calls", "1")
    (record,) = case.records
    assert record["writer"] == "Declared writer", output(result)
    assert case.answers


def test_no_cut_variant_keeps_routing_exclusions(tmp_path):
    restored = driver._restore_scope(tmp_path).read_text()
    for line in SCOPE.read_text().splitlines():
        if line.startswith("Register scope in this transport: do not write"):
            assert line.split(". Any figure", 1)[1] in restored


def test_child_environment_excludes_test_configuration(case, monkeypatch):
    monkeypatch.setenv("QA_DRIVER_CALLS", "fixture-only")
    monkeypatch.setenv("QA_DRIVER_REPLIES", "fixture-only")
    route = driver.CodexRoute("example", "medium", "default", 10)

    def reply(argv, *, env, **_kwargs):
        assert not {"PYTHONPATH", "QA_DRIVER_CALLS", "QA_DRIVER_REPLIES"} & env.keys()
        return subprocess.CompletedProcess(argv, 1, stderr=b"")

    monkeypatch.setattr(driver.subprocess, "run", reply)
    with pytest.raises(ValueError, match="exit 1"):
        driver.call_codex(route, case.folder, case.folder / "call.events.jsonl", driver.Telemetry())
