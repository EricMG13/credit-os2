"""Offline answer keys for concurrent host Codex calls (D1173, S4b-T0)."""

import json
import os
import re
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path

import pytest
from test_qa_host_codex_driver import case as driver_case
from test_qa_host_codex_driver import jsonl, long_read_events, output
from test_qa_host_codex_driver_blocks import launcher as driver_launcher
from test_qa_host_codex_driver_blocks import readiness, request_block, waiting_step

from tools import host_codex_driver as driver

case = driver_case
launcher = driver_launcher
FIRST = "CP-1"
SECOND = "CP-0"
OVERLAP = {FIRST: SECOND, SECOND: FIRST}
CAP_REFUSAL = r"max.calls|call (cap|limit)"
PARALLEL_BATCHES = [
    ["CP-0"],
    ["CP-1", "CP-1A"],
    ["CP-1B", "CP-1C"],
    ["CP-1D"],
    ["CP-2"],
    [],
]
SERIAL_BATCHES = [["CP-0"], ["CP-1"], ["CP-1A"], ["CP-1B"], ["CP-1C"], ["CP-1D"], ["CP-2"], []]


@pytest.fixture
def batch(case, launcher, monkeypatch):
    first_block, first_answer = request_block(case.run, FIRST)
    second_block, second_answer = request_block(case.run, SECOND)
    prefix = readiness(case.run, (FIRST, SECOND))
    pending = waiting_step(prefix, first_block, second_block)

    def drive(*, overlap=None, empty=(), limit=None, truncated=False, deliver=False):
        replies = {
            FIRST: {"answer": "# First answer\n"},
            SECOND: {"answer": "# Second answer\n"},
        }
        if truncated:
            replies[FIRST]["events"] = long_read_events(omit_middle=True)

        main = driver.main

        def configure(argv):
            # Extend the existing offline launcher adapter's fixture inputs before real main.
            path = case.folder / "replies.json"
            options = json.loads(path.read_text(encoding="utf-8"))
            options.update(overlap_with=overlap or {}, empty_reply_modules=empty)
            path.write_text(json.dumps(options), encoding="utf-8")
            if limit is not None:
                argv = ["--max-calls", str(limit), *argv]
            return main(argv)

        steps = [pending]
        if deliver:
            steps.append((0, prefix + f"Accepted: {FIRST}\nAccepted: {SECOND}\n"))
        with monkeypatch.context() as patch:
            patch.setattr(driver, "main", configure)
            return launcher(*steps, replies=replies)

    return drive, first_answer, second_answer


def launches(case):
    return jsonl(case.logs / "driver-launches.jsonl")


def call_bundle(call):
    argv = call["argv"]
    return Path(argv[argv.index("-C") + 1])


def assert_no_relaunch(case):
    (row,) = launches(case)
    assert (row["batch"], row["exit"], row["blocks"]) == (1, 3, [FIRST, SECOND])


def assert_module_error(stderr, module, reason):
    (error,) = [line for line in stderr.splitlines() if line.startswith("host Codex driver:")]
    assert error.startswith(f"host Codex driver: {module}:")
    assert re.search(reason, error, re.IGNORECASE)


def test_two_codex_processes_overlap_and_keep_their_events(case, batch, capsys):
    drive, first, second = batch

    assert drive(overlap=OVERLAP, deliver=True) == 0, capsys.readouterr()

    assert first.read_bytes() == b"# First answer\n"
    assert second.read_bytes() == b"# Second answer\n"
    assert all((case.folder / f"{module}.started").is_file() for module in OVERLAP)
    assert len(case.calls) == len(case.records) == 2
    records = {row["module"]: row for row in case.records}
    assert records.keys() == OVERLAP.keys()
    for module, row in records.items():
        event_name = f"{module}-1.events.jsonl"
        assert (row["batch"], row["attempt"], row["events_file"]) == (1, 1, event_name)
        assert jsonl(case.logs / event_name)
    assert {p.name for p in case.logs.glob("*.events.jsonl")} == {
        f"{module}-1.events.jsonl" for module in OVERLAP
    }
    assert max(row["started_at_seconds"] for row in records.values()) < min(
        row["ended_at_seconds"] for row in records.values()
    )
    bundles = {call_bundle(call) for call in case.calls}
    assert len(bundles) == 2
    assert all(bundle.is_relative_to(case.logs) and not bundle.exists() for bundle in bundles)
    assert [row["exit"] for row in launches(case)] == [3, 0]


def test_empty_reply_leaves_successful_sibling_answer_without_relaunch(case, batch, capsys):
    drive, first, second = batch

    assert drive(overlap=OVERLAP, empty=(FIRST,)) == 2

    assert len(case.calls) == 2
    assert case.answers == [second]
    assert not first.exists()
    assert second.read_bytes() == b"# Second answer\n"
    assert_module_error(capsys.readouterr().err, FIRST, "empty answer")
    assert_no_relaunch(case)


def test_call_cap_reserves_first_call_in_printed_order(case, batch, capsys):
    drive, first, second = batch

    assert drive(limit=1) == 2

    assert len(case.calls) == 1
    assert case.answers == [first]
    assert first.read_bytes() == b"# First answer\n"
    assert not second.exists()
    assert_module_error(capsys.readouterr().err, SECOND, CAP_REFUSAL)
    assert_no_relaunch(case)


def test_retry_refused_by_cap_leaves_sibling_answer_without_relaunch(case, batch, capsys):
    drive, first, second = batch

    assert drive(limit=2, truncated=True) == 2

    assert len(case.calls) == 2
    calls = [row for row in case.records if row.get("events_file")]
    assert len(calls) == 2
    assert {(row["module"], row["retry"]) for row in calls} == {(FIRST, False), (SECOND, False)}
    assert any("truncated read" in row.get("error", "").lower() for row in calls)
    assert not list(case.logs.glob("*.retry.events.jsonl"))
    assert case.answers == [second]
    assert not first.exists()
    assert second.read_bytes() == b"# Second answer\n"
    assert_module_error(capsys.readouterr().err, FIRST, CAP_REFUSAL)
    assert_no_relaunch(case)


def test_home_like_log_dir_is_denied_in_argv_with_bundle_override(case, monkeypatch):
    home = case.folder / "home" / "analyst"
    temp = home / "tmp"
    logs = home / "logs"
    temp.mkdir(parents=True)
    logs.mkdir()
    log_alias = home / "log-alias"
    log_alias.symlink_to(logs, target_is_directory=True)
    monkeypatch.setenv("TMPDIR", str(temp))
    case.argv[case.argv.index("layer1-cp2")] = "CP-1"

    result = case.drive("--max-calls", "1", "--log-dir", str(log_alias))

    assert result.returncode == 2, output(result)
    (answer,) = case.answers
    assert answer.relative_to(case.run).parts[1] == "CP-0"
    (call,) = case.calls
    argv = call["argv"]
    (setting,) = [arg for arg in argv if arg.startswith("permissions.bundle.filesystem=")]
    filesystem = tomllib.loads(setting)["permissions"]["bundle"]["filesystem"]
    bundle = call_bundle(call)
    assert bundle.is_relative_to(logs.resolve())
    assert not bundle.exists()
    assert filesystem[str(logs.resolve())] == "deny"
    assert filesystem[str(bundle)] == "read"
    assert filesystem[str(bundle / ".tmp")] == "write"
    assert re.search(CAP_REFUSAL, result.stderr, re.IGNORECASE)


def test_interrupt_stops_only_started_children_and_never_relaunches(case, batch, monkeypatch):
    drive, first, second = batch
    _, placed = request_block(case.run, "CP-2")
    placed.write_bytes(b"# Already placed\n")
    children = {}
    stopped = set()
    interrupted = False
    popen = subprocess.Popen
    kill = os.kill
    wait = threading.Condition.wait

    class ObservedProcess(popen):
        def __init__(self, argv, *args, **kwargs):
            assert Path(argv[0]).name == "codex"
            super().__init__(argv, *args, **kwargs)
            children[self.pid] = self

    def stop_child(pid, sig):
        assert pid in children, f"driver tried to signal unrelated pid {pid}"
        if sig:
            stopped.add(pid)
        kill(pid, sig)

    def reject_group_signal(*args, **kwargs):
        pytest.fail("driver tried to signal a process group")

    def interrupt_batch_wait(condition, timeout=None):
        nonlocal interrupted
        if threading.current_thread() is threading.main_thread() and not interrupted:
            caller = sys._getframe(1)
            if caller.f_globals.get("__name__") == "threading" and caller.f_code.co_name == "wait":
                caller = caller.f_back
            # Future.result waits directly. wait/as_completed wait through a threading.Event.
            module_name = caller.f_globals.get("__name__") if caller is not None else None
            if module_name == "concurrent.futures._base":
                deadline = time.monotonic() + 5
                for _ in range(250):
                    if all((case.folder / f"{module}.started").is_file() for module in OVERLAP):
                        assert len(children) == 2
                        assert all(child.poll() is None for child in children.values())
                        interrupted = True
                        raise KeyboardInterrupt
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    # Let the worker acquire the future's condition and start the child.
                    wait(condition, min(0.02, remaining))
                pytest.fail("driver entered the batch wait without starting both Codex children")
        return wait(condition, timeout)

    monkeypatch.setattr(subprocess, "Popen", ObservedProcess)
    monkeypatch.setattr(os, "kill", stop_child)
    monkeypatch.setattr(os, "killpg", reject_group_signal)
    monkeypatch.setattr(threading.Condition, "wait", interrupt_batch_wait)
    try:
        try:
            code = drive(overlap={FIRST: "unreleased", SECOND: "unreleased"})
        except KeyboardInterrupt:
            code = 130  # An uncaught KeyboardInterrupt also exits the CLI nonzero.
        assert interrupted and isinstance(code, int) and code != 0
        assert stopped == children.keys()
        assert all(child.returncode is not None for child in children.values())
        assert case.answers == [placed]
        assert placed.read_bytes() == b"# Already placed\n"
        for answer in (first, second):
            assert set(answer.parent.iterdir()) == {answer.with_name("1.request.json")}
        assert len(case.calls) == 2
        for call in case.calls:
            argv = call["argv"]
            assert not Path(argv[argv.index("-o") + 1]).exists()
            assert not call_bundle(call).exists()
        records = case.records
        assert len(records) == 2
        assert {row["module"] for row in records} == {FIRST, SECOND}
        assert all("interrupt" in row.get("error", "").lower() for row in records)
        assert_no_relaunch(case)
    finally:
        for child in children.values():
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)


@pytest.mark.parametrize("width, batches", [(1, SERIAL_BATCHES), (2, PARALLEL_BATCHES)])
def test_real_host_launcher_delivers_layer1_cp2(case, width, batches):
    # Scope the fixture's canned answer to the module in this bundle. Siblings may
    # both have unanswered requests on disk while the fake produces their replies.
    codex = case.folder / "bin" / "codex"
    script = codex.read_text(encoding="utf-8")
    lookup = 'for request in run.glob("requests/*/*/*.request.json"):'
    assert script.count(lookup) == 1
    codex.write_text(
        script.replace(
            lookup,
            'header = (bundle / "REQUEST.md").read_text(encoding="utf-8").splitlines()[0]\n'
            '        module = header.removeprefix("Answer needed: ").split(",", 1)[0]\n'
            '        for request in run.glob(f"requests/{module}/*/*.request.json"):',
        ),
        encoding="utf-8",
    )
    case.argv.extend(["--parallel-modules", str(width)])

    result = case.drive("--call-timeout", "20")

    assert result.returncode == 0, output(result)
    rows = launches(case)
    assert [row["batch"] for row in rows] == list(range(1, len(batches) + 1))
    assert [row["blocks"] for row in rows] == batches
    assert [row["exit"] for row in rows] == [3] * (len(batches) - 1) + [0]
    accepted = set()
    for row, waiting in zip(rows, batches, strict=True):
        assert set(row["accepted"]) == accepted
        accepted.update(waiting)
    assert len(case.calls) == len(case.answers) == 7
    assert {(row["module"], row["attempt"], row["batch"]) for row in case.records} == {
        (module, 1, batch_number)
        for batch_number, modules in enumerate(batches, 1)
        for module in modules
    }
    (completion,) = case.run.glob("completed-*.json")
    assert json.loads(completion.read_text(encoding="utf-8"))["execution"] == "host-session"
    (delivery,) = case.run.glob("delivery-*.json")
    assert set(json.loads(delivery.read_text(encoding="utf-8"))["handoffs"]) == accepted
