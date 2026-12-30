"""S1b T0 for the approved host driver CLI. All Codex calls use the offline fixture."""

import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

import pytest
from test_cpos_launch_host import KEYS, SEVEN, asked_of, canned, host_argv, launch, snapshot

from tools import host_codex_driver as driver

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "tools/host_codex_driver.py"
FIXTURES = ROOT / "tests/fixtures/qa_root_cause/driver"
SCOPE = ROOT / "docs/reuse/selected-methods/CPOS_REGISTER_SCOPE.md"
PROVIDER_KEYS = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "CODEX_API_KEY")
LAUNCHER = (sys.executable, "-m", "deploy_workflow.owners.cpos_launch")
NO_NETWORK = """\
import socket

def reject_network(*args, **kwargs):
    raise RuntimeError("network disabled by the offline driver answer key")

socket.getaddrinfo = reject_network
socket.create_connection = reject_network
socket.socket.connect = reject_network
socket.socket.connect_ex = reject_network
"""


def jsonl(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def driver_cli(*args):
    assert DRIVER.is_file(), f"S1b T0 base has no driver at {DRIVER.relative_to(ROOT)}"
    return subprocess.run(
        [sys.executable, str(DRIVER), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )


def output(result):
    return result.stdout + result.stderr


@dataclass
class Case:
    folder: Path
    argv: list[str]

    @property
    def run(self):
        return self.folder / "out"

    @property
    def logs(self):
        return self.folder / "logs"

    @property
    def calls(self):
        return jsonl(self.folder / "calls.jsonl")

    @property
    def records(self):
        return jsonl(self.logs / "driver-log.jsonl")

    @property
    def answers(self):
        return list(self.run.glob("requests/*/*/*.response.md"))

    def drive(self, *options, replies=(), pinned_answers=(), excluded=None, split_source=None):
        drop = self.folder / "drop"
        pins = [self.folder / "context.json", *drop.iterdir()]
        pins.extend(self.run / "instructions" / f"{module}.md" for module in SEVEN)
        pins.extend(pinned_answers)
        pinned = self.folder / "pinned.txt"
        pinned.write_text(
            "".join(f"{path}\n" for path in pins if path != excluded), encoding="utf-8"
        )
        reply_path = self.folder / "replies.json"
        reply_path.write_text(
            json.dumps(
                {
                    "events": str(FIXTURES / "bundle-read.jsonl"),
                    "replies": replies,
                    "run": str(self.run),
                    "split_source": split_source,
                }
            ),
            encoding="utf-8",
        )
        return driver_cli(
            "--pinned",
            str(pinned),
            "--log-dir",
            str(self.logs),
            *options,
            "--",
            *LAUNCHER,
            *self.argv,
        )


@pytest.fixture
def case(tmp_path, monkeypatch):
    for key in (*KEYS, *PROVIDER_KEYS, "DEPLOY_WORKFLOW_PID_FILE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("CREDIT_OS_PARALLEL_MODULES", "1")

    def reject_network(*args, **kwargs):
        raise RuntimeError("network disabled by the offline driver answer key")

    for name in ("connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, name, reject_network)
    monkeypatch.setattr(socket, "getaddrinfo", reject_network)
    tmp_path = tmp_path.resolve()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    shutil.copyfile(FIXTURES / "codex", bin_dir / "codex").chmod(0o755)
    python = bin_dir / "python3"
    guard = tmp_path / "sitecustomize.py"
    guard.write_text(NO_NETWORK, encoding="utf-8")
    bootstrap = (
        "import runpy, sys; "
        f"sys.path[:0] = {[str(ROOT), str(ROOT / 'src')]!r}; "
        f"runpy.run_path({str(guard)!r}); "
        "sys.argv.pop(0); runpy.run_path(sys.argv[0], run_name='__main__')"
    )
    python.write_text(
        f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -c {shlex.quote(bootstrap)} "$@"\n',
        encoding="utf-8",
    )
    python.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.defpath)
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    python_path = (tmp_path, ROOT, ROOT / "src")
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(map(str, python_path)))
    return Case(tmp_path, host_argv(tmp_path, "--modules", "layer1-cp2", "--no-library"))


def reference_run(case, capsys):
    """Use the real launcher without a driver to identify its writes and answer paths."""
    files_at_asks = []
    asks = []
    for module in SEVEN:
        step = launch(case.argv, capsys)
        assert step.code == 3, step.err
        ask = asked_of(step, case.run)
        assert (ask.module, ask.attempt) == (module, 1)
        files_at_asks.append(sorted(snapshot(case.run)))
        asks.append(ask)
        ask.answer.write_text(canned(ask), encoding="utf-8")
    last = launch(case.argv, capsys)
    assert last.code == 0, last.err
    return asks, files_at_asks, set(snapshot(case.run))


def test_ak03_empty_codex_reply_leaves_the_printed_answer_unwritten(case):
    result = case.drive(replies=[{"answer": False, "events": []}])
    assert result.returncode != 0, output(result)
    assert len(case.calls) == 1
    assert not case.answers
    assert len(list(case.run.glob("requests/CP-0/*/1.request.json"))) == 1
    (record,) = case.records
    assert record["module"] == "CP-0"
    assert "empty answer" in json.dumps(record).lower()


def test_ak04_offline_canned_handoffs_reach_real_delivery(case, capsys):
    asks, files_at_asks, delivered_files = reference_run(case, capsys)
    case.run.rename(case.folder / "reference")
    expected_answers = {ask.answer for ask in asks}
    result = case.drive(pinned_answers=expected_answers)
    assert result.returncode == 0, output(result)
    assert set(case.answers) == expected_answers
    assert [call["run_files"] for call in case.calls] == files_at_asks
    assert set(snapshot(case.run)) == delivered_files
    (completion,) = case.run.glob("completed-*.json")
    assert json.loads(completion.read_text())["execution"] == "host-session"
    assert [(row["module"], row["attempt"]) for row in case.records] == [
        (module, 1) for module in SEVEN
    ]
    for record in case.records:
        assert record["requested_model"] == "gpt-6.2-sol"
        assert record["requested_effort"] == "medium"
        assert record["requested_tier"] == "ultrafast"
        # The retained event shapes contain no resolved route metadata.
        assert all(record[f"observed_{field}"] is None for field in ("model", "effort", "tier"))
        assert (record["tokens_in"], record["tokens_out"]) == (170, 45)
        events = case.logs / f"{record['module']}-{record['attempt']}.events.jsonl"
        assert jsonl(events) == jsonl(FIXTURES / "bundle-read.jsonl")


def test_ak05_non_host_launcher_is_refused_before_calling_codex(case):
    case.argv[case.argv.index("host")] = "copilot-sol-medium"
    result = case.drive()
    assert result.returncode != 0, output(result)
    assert "host" in output(result).lower()
    assert not case.calls
    assert not case.run.exists()


def test_ak47_source_missing_from_pinned_list_is_refused_before_call(case):
    (source,) = (case.folder / "drop").iterdir()
    result = case.drive(excluded=source)
    assert result.returncode != 0, output(result)
    assert not case.calls
    assert source.name in json.dumps(case.records)


@pytest.mark.parametrize("outside", [False, True], ids=["bundle-only", "outside-bundle"])
def test_ak48_check_events_guards_the_bundle_boundary(case, outside):
    bundle = case.folder / "bundle"
    bundle.mkdir()
    (bundle / "REQUEST.md").write_text("Synthetic test request\n", encoding="utf-8")
    events = FIXTURES / ("outside-read.jsonl" if outside else "bundle-read.jsonl")
    result = driver_cli("--check-events", str(events), "--bundle-root", str(bundle))
    if outside:
        assert result.returncode == 0, output(result)  # D822
        assert json.loads(result.stdout)["outside_path_suspects"] == ["/Users/x/other.txt"]  # D822
    else:
        assert result.returncode == 0, output(result)


@pytest.mark.parametrize("kind", ["context.compacted", "future.event"])
def test_ak54_compaction_is_recorded_and_unknown_events_fail_closed(case, kind):
    events = jsonl(FIXTURES / "bundle-read.jsonl")
    events.insert(2, {"type": kind})
    result = case.drive("--max-calls", "1", replies=[{"events": events}])
    assert len(case.calls) == 1
    if kind == "context.compacted":
        (record,) = case.records
        assert record["module"] == "CP-0"
        assert record["compacted"] is True
        assert (record["tokens_in"], record["tokens_out"]) == (170, 45)
    else:
        assert result.returncode != 0, output(result)
        assert kind in output(result) + json.dumps(case.records)
        assert not case.answers


def test_reconnect_notice_allows_a_completed_codex_call(case):
    events = jsonl(FIXTURES / "bundle-read.jsonl")
    events.insert(
        2,
        {
            "type": "error",
            "message": "Reconnecting... 1/5 (Selected model is at capacity. "
            "Please try a different model.)",
        },
    )
    result = case.drive("--max-calls", "1", replies=[{"events": events}])

    # The cap stops the next call after the launcher accepts CP-0's answer.
    assert "max calls (1) reached" in result.stderr, output(result)
    assert len(case.calls) == 1
    (answer,) = case.answers
    assert answer.parent.parent.name == "CP-0"
    (record,) = case.records
    assert record["reconnects"] == 1
    assert "error" not in record


@pytest.mark.parametrize("message", ["Model unavailable", None, "Failed: Reconnecting... 1/5"])
def test_other_codex_error_events_still_fail_closed(case, message):
    events = jsonl(FIXTURES / "bundle-read.jsonl")
    events.insert(2, {"type": "error", "message": message})
    result = case.drive("--max-calls", "1", replies=[{"events": events}])

    assert result.returncode == 2, output(result)
    assert "unknown Codex event type: error" in result.stderr
    assert not case.answers


def test_reconnect_notice_without_completed_turn_leaves_answer_unwritten(case):
    events = jsonl(FIXTURES / "bundle-read.jsonl")[:-1]
    events.insert(2, {"type": "error", "message": "Reconnecting... 1/5"})
    result = case.drive("--max-calls", "1", replies=[{"events": events}])

    assert result.returncode == 2, output(result)
    assert "Codex events have no completed turn usage" in result.stderr
    (record,) = case.records
    assert record["reconnects"] == 1
    assert not case.answers


def test_completed_turn_before_last_reconnect_leaves_answer_unwritten(case):
    events = jsonl(FIXTURES / "bundle-read.jsonl")
    events.append({"type": "error", "message": "Reconnecting... 1/5"})
    result = case.drive("--max-calls", "1", replies=[{"events": events}])

    assert result.returncode == 2, output(result)
    assert "no completed turn usage after the last reconnect" in result.stderr
    assert not case.answers


def test_unknown_event_with_reconnect_message_leaves_answer_unwritten(case):
    events = jsonl(FIXTURES / "bundle-read.jsonl")
    events.insert(
        2,
        {
            "type": "future.event",
            "message": "Reconnecting... 1/5 (Selected model is at capacity. "
            "Please try a different model.)",
        },
    )
    result = case.drive("--max-calls", "1", replies=[{"events": events}])

    assert result.returncode == 2, output(result)
    assert "unknown Codex event type: future.event" in result.stderr
    assert not case.answers


def _write_events(tmp_path, events):
    bundle = (tmp_path / "bundle").resolve()
    bundle.mkdir()
    (bundle / "REQUEST.md").write_text("Synthetic test request\n", encoding="utf-8")
    events_path = tmp_path / "events.jsonl"
    events_path.write_text("".join(f"{json.dumps(row)}\n" for row in events), encoding="utf-8")
    return events_path, bundle


def _tool_call_event(kind, tool, item_id="item_tc_1", **extra):
    return {"type": kind, "item": {"id": item_id, "type": "tool_call", "tool": tool, **extra}}


def _wrap_exec_events(events):
    return [
        *events[:2],
        _tool_call_event("item.started", "exec", "item_tc_1"),
        *events[2:-1],
        _tool_call_event("item.completed", "exec", "item_tc_1"),
        events[-1],
    ]


def test_tool_call_exec_and_wait_envelopes_pass_cleanly(tmp_path):
    events = _wrap_exec_events(jsonl(FIXTURES / "bundle-read.jsonl"))
    events[-1:-1] = [
        _tool_call_event("item.started", "wait", "item_tc_2"),
        _tool_call_event("item.completed", "wait", "item_tc_2"),
    ]
    events_path, bundle = _write_events(tmp_path, events)
    telemetry = driver.Telemetry()
    assert driver._scan_events(events_path, bundle, telemetry) is False
    assert (telemetry.tokens_in, telemetry.tokens_out) == (170, 45)
    assert telemetry.outside_path_suspects == []
    assert telemetry.blocked_read == []
    result = driver_cli("--check-events", str(events_path), "--bundle-root", str(bundle))
    assert result.returncode == 0, output(result)
    assert result.stdout == ""


def test_tool_call_exec_preserves_d822_outside_path_suspects(tmp_path):
    events = _wrap_exec_events(jsonl(FIXTURES / "outside-read.jsonl"))
    events_path, bundle = _write_events(tmp_path, events)
    result = driver_cli("--check-events", str(events_path), "--bundle-root", str(bundle))
    assert result.returncode == 0, output(result)
    assert json.loads(result.stdout)["outside_path_suspects"] == ["/Users/x/other.txt"]


@pytest.mark.parametrize("bad_field", ["cwd", "output"])
def test_tool_call_exec_preserves_outside_bundle_rejection(tmp_path, bad_field):
    events = jsonl(FIXTURES / "bundle-read.jsonl")
    for row in events:
        item = row.get("item")
        if isinstance(item, dict) and item.get("type") == "command_execution":
            if bad_field == "cwd":
                item["cwd"] = "../outside"
            elif row["type"] == "item.completed":
                item["aggregated_output"] = "/Users/x/secret.txt\n"
    events_path, bundle = _write_events(tmp_path, _wrap_exec_events(events))
    with pytest.raises(driver.OutsideBundle):
        driver._scan_events(events_path, bundle, driver.Telemetry())


@pytest.mark.parametrize("kind", ["item.started", "item.completed"])
@pytest.mark.parametrize(
    "tool_item",
    [
        {"id": "item_1", "type": "tool_call", "tool": "web_search"},
        {"id": "item_1", "type": "tool_call", "tool": "mcp"},
        {"id": "item_1", "type": "tool_call", "tool": "browser"},
        {"id": "item_1", "type": "tool_call", "tool": "write_stdin"},
        {"id": "item_1", "type": "tool_call", "tool": ""},
        {"id": "item_1", "type": "tool_call"},
        {"id": "item_1", "type": "tool_call", "tool": None},
        {"id": "item_1", "type": "tool_call", "tool": 123},
        {"id": "item_1", "type": "tool_call", "tool": ["exec"]},
        {"id": "item_1", "type": "tool_call", "tool": {"a": 1}},
    ],
)
def test_disallowed_or_invalid_tool_call_fails_closed(tmp_path, kind, tool_item):
    events = jsonl(FIXTURES / "bundle-read.jsonl")
    events.insert(2, {"type": kind, "item": tool_item})
    events_path, bundle = _write_events(tmp_path, events)
    with pytest.raises(ValueError, match="unknown Codex tool_call tool:"):
        driver._scan_events(events_path, bundle, driver.Telemetry())


@pytest.mark.parametrize("kind", ["item.started", "item.completed"])
@pytest.mark.parametrize(
    "extra_key",
    ["command", "arguments", "input", "output", "aggregated_output", "item"],
)
def test_tool_call_unexpected_keys_fail_closed(tmp_path, kind, extra_key):
    events = jsonl(FIXTURES / "bundle-read.jsonl")
    events.insert(2, _tool_call_event(kind, "exec", **{extra_key: "payload"}))
    events_path, bundle = _write_events(tmp_path, events)
    with pytest.raises(ValueError, match=f"unexpected Codex tool_call keys: {extra_key}"):
        driver._scan_events(events_path, bundle, driver.Telemetry())


def test_unknown_item_type_still_raises_value_error(tmp_path):
    events = jsonl(FIXTURES / "bundle-read.jsonl")
    events.insert(
        2,
        {"type": "item.completed", "item": {"id": "item_1", "type": "mcp_tool_call"}},
    )
    events_path, bundle = _write_events(tmp_path, events)
    with pytest.raises(ValueError, match="unknown Codex item type: mcp_tool_call"):
        driver._scan_events(events_path, bundle, driver.Telemetry())


@pytest.mark.parametrize("live", [False, True], ids=["host-override", "live-refusal"])
def test_ak55_no_cut_scope_is_run_local_and_host_only(case, live):
    original = SCOPE.read_bytes()
    context = case.folder / "context.json"
    data = json.loads(context.read_text())
    data["run"]["pathway"] = "deep_credit_assessment"
    context.write_text(json.dumps(data), encoding="utf-8")
    del case.argv[case.argv.index("--modules") : case.argv.index("--modules") + 2]
    if live:
        case.argv[case.argv.index("host")] = "copilot-sol-medium"
        case.argv.append("--live")

    result = case.drive("--restore-all-registers", replies=[{"answer": False, "exit": 1}])
    # Work order forbids git. The byte comparison checks the same immutability here.
    assert SCOPE.read_bytes() == original
    if live:
        assert result.returncode == 2, output(result)
        assert not case.calls
        assert not case.run.exists()
        return

    assert len(case.calls) == 1, output(result)
    expected_sections = set(re.findall(rb"^## (CP-[A-Z0-9]+)$", original, re.MULTILINE))
    local_scopes = []
    for candidate in case.run.rglob("*.md"):
        sections = set(re.findall(rb"^## (CP-[A-Z0-9]+)$", candidate.read_bytes(), re.MULTILINE))
        if expected_sections <= sections:
            local_scopes.append(candidate)
    (scope,) = local_scopes
    assert not scope_cuts(scope)
    instructions = {path.stem: path for path in (case.run / "instructions").glob("*.md")}
    assert {"CP-0", "CP-1A", "CP-2", "CP-2A", "CP-2E", "CP-2G", "CP-3", "CP-5", "CP-6"} <= (
        instructions.keys()
    )
    assert not [path for path in instructions.values() if scope_cuts(path)]


def scope_cuts(path):
    return re.search(
        rb"^Register scope in this transport: do not write\b", path.read_bytes(), re.MULTILINE
    )


def test_d679_a_splits_source_at_complete_lines_and_names_pages_in_request(case):
    source = case.folder / "drop" / "large source.txt"
    raw = "".join(f"{index:04}: {'£ credit evidence ' * 12}\n" for index in range(100)).encode()
    source.write_bytes(raw)
    result = case.drive(split_source=source.name, replies=[{"answer": False, "exit": 1}])
    (call,) = case.calls
    assert result.returncode != 0, output(result)
    assert call["whole_source"] is False
    pages = sorted((name, bytes.fromhex(data)) for name, data in call["pages"].items())
    assert len(pages) >= 2
    for index, (name, page) in enumerate(pages, 1):
        assert name == f"large source.p{index:02}.txt"
        assert name in call["request"]
        assert 0 < len(page) <= 8192
        assert page.endswith(b"\n")
    assert b"".join(page for _, page in pages) == raw


def command_output(item_id, command, text):
    return {
        "type": "item.completed",
        "item": {
            "id": item_id,
            "type": "command_execution",
            "command": f"/bin/zsh -lc '{command}'",
            "aggregated_output": text,
            "exit_code": 0,
            "status": "completed",
        },
    }


def long_read_events(*, omit_middle):
    # 80 bytes per line, so [4096:-4096] crosses two lines and contains many full lines.
    lines = [f"evidence row {index:04} " + "x" * 61 + "\n" for index in range(250)]
    reread = [line for index, line in enumerate(lines) if not (omit_middle and index == 125)]
    events = jsonl(FIXTURES / "bundle-read.jsonl")
    reads = [command_output("item_2", "cat REQUEST.md", "".join(lines))]
    for index in range(0, len(reread), 90):
        reads.append(
            command_output(
                f"item_{index + 3}",
                f'sed -n "{index + 1},{index + 90}p" REQUEST.md',
                "".join(reread[index : index + 90]),
            )
        )
    return [*events[:-1], *reads, events[-1]]


@pytest.mark.parametrize("omit_middle", [True, False], ids=["missing-line", "covered-span"])
def test_d679_b_retries_only_a_truncated_read_with_unseen_lines(case, omit_middle):
    events = long_read_events(omit_middle=omit_middle)
    allowed_calls = "2" if omit_middle else "1"
    result = case.drive("--max-calls", allowed_calls, replies=[{"events": events}] * 2)
    if omit_middle:
        # D812/D814: a retry that is truncated again is accepted and flagged;
        # the call cap (line 349) stops the next module.
        assert len(case.calls) == 2
        (answer,) = case.answers
        assert answer.relative_to(case.run).parts[1] == "CP-0"
        (retry_record,) = [record for record in case.records if record["retry"] is True]
        assert retry_record["truncated_unresolved"] is True
        assert "error" not in retry_record
    else:
        # The cap can stop the next module, after this call delivers its answer.
        (answer,) = case.answers
        assert answer.relative_to(case.run).parts[1] == "CP-0"
        assert len(case.calls) == 1, output(result)
        assert "truncated read" not in json.dumps(case.records).lower()


@pytest.mark.parametrize(
    "tier, codex_tier", [("ultrafast", "ultrafast"), ("fast", "priority"), ("default", None)]
)
def test_d680_codex_argv_environment_and_bundle_cleanup(case, monkeypatch, tier, codex_tier):
    for key in PROVIDER_KEYS:
        monkeypatch.setenv(key, "offline-test-placeholder")
    result = case.drive(
        "--model",
        "gpt-6.2-sol",
        "--effort",
        "high",
        "--tier",
        tier,
        replies=[{"answer": False, "exit": 1}],
    )
    (call,) = case.calls
    assert result.returncode != 0, output(result)
    argv = call["argv"]
    settings = [argv[index + 1] for index, arg in enumerate(argv) if arg == "-c"]
    settings.remove("model_reasoning_effort=high")
    configuration = tomllib.loads("\n".join(settings))
    bundle = Path(argv[argv.index("-C") + 1])
    answer = Path(argv[argv.index("-o") + 1])
    stripped = [arg for index, arg in enumerate(argv) if arg != "-c" and argv[index - 1] != "-c"]
    assert stripped == [
        "exec",
        "--ignore-user-config",
        "--ignore-rules",
        "-m",
        "gpt-6.2-sol",
        "--skip-git-repo-check",
        "--ephemeral",
        "--json",
        "-C",
        str(bundle),
        "-o",
        str(answer),
        "-",
    ]
    assert configuration.get("service_tier") == codex_tier
    assert configuration["approval_policy"] == "never"
    assert configuration["web_search"] == "disabled"
    assert configuration["features"] == {
        "apps": False,
        "plugins": False,
        "remote_plugin": False,
        "hooks": False,
        "browser_use": False,
        "browser_use_external": False,
        "computer_use": False,
        "multi_agent": False,
        "image_generation": False,
        "view_image": False,
        "goals": False,
        "in_app_browser": False,
        "in_app_local_automation": False,
        "tool_suggest": False,
        "skill_mcp_dependency_install": False,
        "workspace_dependencies": False,
    }
    assert configuration["default_permissions"] == "bundle"
    assert configuration["permissions"]["bundle"]["filesystem"] == {
        ":root": "read",
        "/Users": "deny",
        "/Volumes": "deny",
        "/private/tmp": "deny",
        "/tmp": "deny",
        "/private/var/folders": "deny",
        "/var/folders": "deny",
        # D-2b denies the log directory to isolate sibling bundles.
        str(case.logs.resolve()): "deny",
        str(bundle): "read",
        str(bundle / ".tmp"): "write",
    }
    assert call["stdin"].strip()
    assert call["xloop_child"] == "1"
    assert not set(PROVIDER_KEYS) & set(call["env_keys"])
    assert not bundle.is_relative_to(case.run)
    assert not answer.is_relative_to(case.run)
    assert not bundle.exists()


@pytest.mark.parametrize("explicit", [False, True], ids=["default-modules-times-three", "override"])
def test_caps_stop_before_starting_an_extra_call(case, capsys, explicit):
    case.argv[case.argv.index("layer1-cp2")] = "CP-1"
    first = launch(case.argv, capsys)
    assert first.code == 3, first.err
    ask = asked_of(first, case.run)
    assert (ask.module, ask.attempt) == ("CP-0", 1)
    case.run.rename(case.folder / "cap-reference")
    if explicit:
        result = case.drive("--max-calls", "1", pinned_answers=[ask.answer])
        expected = 1
    else:
        # CP-0 and CP-1 are the planned modules. CP-0 spends two calls per attempt
        # (a truncated read then its retry) and passes the launcher on its third attempt.
        truncated = {"events": long_read_events(omit_middle=True)}
        incomplete = {"answer": "# CP-0\n\nIncomplete handoff for the checker.\n"}
        result = case.drive(
            replies=[truncated, incomplete, truncated, incomplete, truncated, {}],
            pinned_answers=[ask.answer.with_name("3.response.md")],
        )
        expected = 6
    assert result.returncode != 0, output(result)
    assert len(case.calls) == expected, output(result)
    diagnostic = output(result) + json.dumps(case.records)
    assert re.search(r"max.calls|call (cap|limit)", diagnostic, re.IGNORECASE)
    assert list(case.run.glob("requests/CP-1/*/1.request.json"))
    assert not list(case.run.glob("requests/CP-1/*/*.response.md"))
