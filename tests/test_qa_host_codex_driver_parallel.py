"""Offline answer keys for concurrent host Codex calls (D1173, S4b-T0)."""

import json
import os
import re
import signal
import subprocess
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

    def drive(*, overlap=None, empty=(), limit=None, truncated=False, on_relaunch=None):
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
            if on_relaunch is not None:
                run = subprocess.run
                launched = False

                def observe_launch(command, **kwargs):
                    nonlocal launched
                    if command[0] == "test-host-launcher":
                        if launched:
                            on_relaunch()
                        launched = True
                    return run(command, **kwargs)

                patch.setattr(subprocess, "run", observe_launch)
            return main(argv)

        steps = [pending]
        if on_relaunch is not None:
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


@pytest.fixture
def codex_children(monkeypatch):
    children = {}
    popen = subprocess.Popen

    class ObservedProcess(popen):
        def __init__(self, argv, *args, **kwargs):
            assert Path(argv[0]).name == "codex"
            bundle = Path(argv[argv.index("-C") + 1])
            header = (bundle / "REQUEST.md").read_text(encoding="utf-8").splitlines()[0]
            module = header.removeprefix("Answer needed: ").split(",", 1)[0]
            super().__init__(argv, *args, **kwargs)
            children[module] = self

    monkeypatch.setattr(subprocess, "Popen", ObservedProcess)
    try:
        yield children
    finally:
        for child in tuple(children.values()):
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)


def wait_until(predicate, failure):
    deadline = time.monotonic() + 5
    for _ in range(250):
        if predicate():
            return
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(0.02, remaining))
    pytest.fail(failure)


def both_started(case, children):
    return children.keys() == OVERLAP.keys() and all(
        (case.folder / f"{module}.started").is_file() for module in children
    )


def assert_no_relaunch(case):
    (row,) = launches(case)
    assert (row["batch"], row["exit"], row["blocks"]) == (1, 3, [FIRST, SECOND])


def assert_module_error(stderr, module, reason):
    (error,) = [line for line in stderr.splitlines() if line.startswith("host Codex driver:")]
    assert error.startswith(f"host Codex driver: {module}:")
    assert re.search(reason, error, re.IGNORECASE)


def test_two_codex_processes_overlap_and_keep_their_events(
    case, batch, capsys, codex_children, monkeypatch
):
    drive, first, second = batch
    relaunches = []
    wait_batch = driver._wait_batch

    def release_sibling_then_wait(*args, **kwargs):
        wait_until(
            lambda: both_started(case, codex_children) and codex_children[FIRST].poll() == 0,
            "first Codex child did not finish while its sibling was held",
        )
        assert codex_children[SECOND].poll() is None
        assert not second.exists()
        (case.folder / "release.started").touch()
        return wait_batch(*args, **kwargs)

    def observe_relaunch():
        assert {module: child.poll() for module, child in codex_children.items()} == {
            FIRST: 0,
            SECOND: 0,
        }
        relaunches.append((first.read_bytes(), second.read_bytes()))

    monkeypatch.setattr(driver, "_wait_batch", release_sibling_then_wait)
    code = drive(overlap={FIRST: SECOND, SECOND: "release"}, on_relaunch=observe_relaunch)

    assert code == 0, capsys.readouterr()
    assert relaunches == [(b"# First answer\n", b"# Second answer\n")]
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

    result = case.drive("--max-calls", "1", "--log-dir", str(log_alias), "--call-timeout", "10")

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


def assert_interrupt_call_files_removed(case):
    assert len(case.calls) == 2
    for call in case.calls:
        argv = call["argv"]
        assert not Path(argv[argv.index("-o") + 1]).exists()
        assert not call_bundle(call).exists()


def assert_interrupt_outcome(case, answers, placed_sibling, unfinished):
    """The answer files, records and relaunch state left behind by the interrupted batch."""
    first, second, placed = answers
    expected = {placed}
    if placed_sibling:
        expected.add(first)
        assert first.read_bytes() == b"# First answer\n"
    assert set(case.answers) == expected
    assert placed.read_bytes() == b"# Already placed\n"
    for answer in (first, second):
        expected_files = {answer.with_name("1.request.json")}
        if answer in expected:
            expected_files.add(answer)
        assert set(answer.parent.iterdir()) == expected_files
    assert_interrupt_call_files_removed(case)
    records = case.records
    assert len(records) == 2
    assert {row["module"] for row in records} == {FIRST, SECOND}
    assert all(row.get("error") for row in records if row["module"] in unfinished)
    assert_no_relaunch(case)


@pytest.mark.parametrize("placed_sibling", [False, True], ids=["both-running", "one-answer-placed"])
def test_interrupt_stops_only_started_children_and_never_relaunches(
    case, batch, monkeypatch, codex_children, placed_sibling
):
    """Raise once at the driver's _wait_batch seam after both fake children start."""
    drive, first, second = batch
    _, placed = request_block(case.run, "CP-2")
    placed.write_bytes(b"# Already placed\n")
    stopped = set()
    interrupted = False
    kill = os.kill
    wait_batch = driver._wait_batch
    unfinished = {SECOND} if placed_sibling else {FIRST, SECOND}

    def stop_child(pid, sig):
        assert pid in {child.pid for child in codex_children.values()}, (
            f"driver tried to signal unrelated pid {pid}"
        )
        if sig:
            stopped.add(pid)
        kill(pid, sig)

    real_killpg = os.killpg
    group_kills = set()

    def child_group_signal(pgid, sig):
        assert pgid in {child.pid for child in codex_children.values()}, (
            f"driver tried to signal group {pgid}, not a Codex child's own"
        )
        assert pgid != os.getpgrp()
        group_kills.add(pgid)
        try:
            real_killpg(pgid, sig)
        except (ProcessLookupError, PermissionError):
            # Runs on each killpg call: ProcessLookupError when the group is gone/reaped,
            # or PermissionError on macOS when the leader is an unreaped zombie group.
            pass

    def interrupt_batch_wait(*args, **kwargs):
        nonlocal interrupted
        if interrupted:
            return wait_batch(*args, **kwargs)
        wait_until(
            lambda: both_started(case, codex_children) and (not placed_sibling or first.is_file()),
            "Codex children did not start and reach the expected answer state before interrupt",
        )
        assert all(codex_children[module].poll() is None for module in unfinished)
        interrupted = True
        raise KeyboardInterrupt

    monkeypatch.setattr(os, "kill", stop_child)
    monkeypatch.setattr(os, "killpg", child_group_signal)
    monkeypatch.setattr(driver, "_wait_batch", interrupt_batch_wait)
    first_peer = SECOND if placed_sibling else "unreleased"
    try:
        code = drive(overlap={FIRST: first_peer, SECOND: "unreleased"})
    except KeyboardInterrupt:
        code = 130  # An uncaught KeyboardInterrupt also exits the CLI nonzero.

    assert interrupted and isinstance(code, int) and code != 0
    assert stopped == {codex_children[module].pid for module in unfinished}
    assert group_kills == {codex_children[module].pid for module in unfinished}
    assert all(child.returncode is not None for child in codex_children.values())
    assert_interrupt_outcome(case, (first, second, placed), placed_sibling, unfinished)


def test_sigterm_uses_the_interrupt_cleanup_path(case, batch, monkeypatch, codex_children):
    drive, first, second = batch
    previous_term = signal.getsignal(signal.SIGTERM)
    previous_int = signal.getsignal(signal.SIGINT)
    wait_batch = driver._wait_batch
    interrupted = False
    gate_before_cleanup = []
    stop_batch = driver.Driver._stop_batch

    def observe_cleanup(state, futures):
        gate_before_cleanup.append(state._interrupted)
        stop_batch(state, futures)

    def interrupt_with_sigterm(*args, **kwargs):
        nonlocal interrupted
        if interrupted:
            return wait_batch(*args, **kwargs)
        interrupted = True
        wait_until(
            lambda: both_started(case, codex_children),
            "both offline Codex children did not reach their pending calls",
        )
        handler = signal.getsignal(signal.SIGTERM)
        assert callable(handler) and handler is not previous_term
        assert handler == signal.getsignal(signal.SIGINT)
        handler(signal.SIGTERM, None)
        pytest.fail("the SIGTERM handler returned without interrupting the driver")

    monkeypatch.setattr(driver, "_wait_batch", interrupt_with_sigterm)
    monkeypatch.setattr(driver.Driver, "_stop_batch", observe_cleanup)
    assert drive(overlap={FIRST: "unreleased", SECOND: "unreleased"}) == 130
    assert interrupted
    assert gate_before_cleanup == [True]
    assert signal.getsignal(signal.SIGTERM) == previous_term
    assert signal.getsignal(signal.SIGINT) == previous_int
    assert all(child.returncode is not None for child in codex_children.values())
    assert not first.exists() and not second.exists()
    assert len(case.calls) == 2
    assert all(not call_bundle(call).exists() for call in case.calls)
    assert_no_relaunch(case)


@pytest.mark.parametrize("width, batches", [(1, SERIAL_BATCHES), (2, PARALLEL_BATCHES)])
def test_real_host_launcher_delivers_layer1_cp2(case, width, batches):
    # Scope the fixture's canned answer to the module in this bundle. Siblings may
    # both have unanswered requests on disk while the fake produces their replies.
    codex = case.folder / "bin" / "codex"
    script = codex.read_text(encoding="utf-8")
    if width == 2:
        # Each fake must start before its sibling can reply, even on a busy runner.
        peers = {}
        for waiting in batches:
            if len(waiting) == 2:
                left, right = waiting
                peers.update({left: right, right: left})
        overlap_setting = 'overlap_with = options.get("overlap_with", {})'
        assert script.count(overlap_setting) == 1
        script = script.replace(overlap_setting, f"overlap_with = {peers!r}")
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

    result = case.drive("--call-timeout", "10")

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
    records = case.records
    assert {(row["module"], row["attempt"], row["batch"]) for row in records} == {
        (module, 1, batch_number)
        for batch_number, modules in enumerate(batches, 1)
        for module in modules
    }
    for batch_number, waiting in enumerate(batches, 1):
        if len(waiting) == 2:
            siblings = [row for row in records if row["batch"] == batch_number]
            assert max(row["started_at_seconds"] for row in siblings) < min(
                row["ended_at_seconds"] for row in siblings
            )
    (completion,) = case.run.glob("completed-*.json")
    assert json.loads(completion.read_text(encoding="utf-8"))["execution"] == "host-session"
    (delivery,) = case.run.glob("delivery-*.json")
    assert set(json.loads(delivery.read_text(encoding="utf-8"))["handoffs"]) == accepted
