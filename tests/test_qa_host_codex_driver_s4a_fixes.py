"""Regression tests for the first S4a driver review."""

import hashlib
import json
import os
import subprocess
import time

import pytest
from test_qa_host_codex_driver import case as driver_case
from test_qa_host_codex_driver_blocks import CLOSING
from test_qa_host_codex_driver_blocks import launcher as driver_launcher
from test_qa_host_codex_driver_blocks import readiness, request_block, waiting_step

from tools import host_codex_driver as driver

case = driver_case
launcher = driver_launcher


def test_retry_bundles_previous_answer_after_interrupted_placement(case, launcher, capsys):
    block, answer = request_block(case.run, "CP-0", attempt=2)
    block = block.replace(CLOSING, f"Feedback: Revise the previous answer.\n{CLOSING}")
    previous = answer.with_name("1.response.md")
    content = b"# Previous answer\n"
    previous.write_bytes(content)
    leftover = answer.with_name(".1.answer.partial")
    os.link(previous, leftover)
    unrelated = answer.with_name(".notes.answer.partial")
    unrelated.write_bytes(b"Keep this file\n")
    previous.with_name("1.review.json").write_text(
        json.dumps({"response_sha256": hashlib.sha256(content).hexdigest()}), encoding="utf-8"
    )
    prefix = readiness(case.run, ("CP-0",))

    code = launcher(
        waiting_step(prefix, block),
        (0, prefix),
        replies={"CP-0": {"answer": "# Revised answer\n"}},
    )

    assert code == 0, capsys.readouterr()
    assert len(case.calls) == 1
    assert answer.read_bytes() == b"# Revised answer\n"
    assert previous.read_bytes() == content
    assert previous.stat().st_nlink == 1
    assert not leftover.exists()
    assert unrelated.read_bytes() == b"Keep this file\n"


def test_call_timestamps_exclude_bundle_preparation_and_event_audit(
    case, launcher, capsys, monkeypatch
):
    block, _ = request_block(case.run, "CP-0")
    prefix = readiness(case.run, ("CP-0",))
    call = driver.Driver.call
    build_bundle = driver._build_bundle
    scan_events = driver._scan_events
    times = {}

    def capture_start(self, *args, **kwargs):
        times["driver_start"] = self.started
        return call(self, *args, **kwargs)

    def slow_build(*args, **kwargs):
        time.sleep(0.03)
        build_bundle(*args, **kwargs)
        times["bundle_ready"] = time.monotonic()

    def slow_audit(*args, **kwargs):
        times["audit_started"] = time.monotonic()
        time.sleep(0.03)
        return scan_events(*args, **kwargs)

    monkeypatch.setattr(driver.Driver, "call", capture_start)
    monkeypatch.setattr(driver, "_build_bundle", slow_build)
    monkeypatch.setattr(driver, "_scan_events", slow_audit)

    code = launcher(waiting_step(prefix, block), (0, prefix))

    assert code == 0, capsys.readouterr()
    (record,) = case.records
    start, end = record["started_at_seconds"], record["ended_at_seconds"]
    assert times["bundle_ready"] - times["driver_start"] <= start <= end
    assert end <= times["audit_started"] - times["driver_start"]


@pytest.mark.parametrize("log_fails", [False, True])
def test_terminal_launch_prints_stdout_even_if_log_write_fails(
    case, launcher, capsys, monkeypatch, log_fails
):
    case.run.mkdir()
    prefix = readiness(case.run, ("CP-0",))
    terminal = prefix + "Accepted: CP-0\nRun complete.\n"

    def refuse_launch_log(path, record):
        if path.name == "driver-launches.jsonl":
            raise OSError("simulated full disk")

    if log_fails:
        monkeypatch.setattr(driver, "_log_record", refuse_launch_log)
    code = launcher((7, terminal))

    captured = capsys.readouterr()
    assert captured.out == terminal
    assert code == (2 if log_fails else 7)
    assert ("simulated full disk" in captured.err) is log_fails


def test_manifestless_launch_without_explicit_out_skips_log_write(case, capsys, monkeypatch):
    logs = case.run / "logs"
    pinned = case.folder / "pinned.txt"
    pinned.write_text("", encoding="utf-8")
    command = ["test-host-launcher", "--config", "host", "--prior", "none"]

    def refuse_before_manifest(argv, **options):
        assert argv == command
        return subprocess.CompletedProcess(argv, 7, "Refused.\n", "Launcher reason.\n")

    monkeypatch.setattr(driver.subprocess, "run", refuse_before_manifest)
    code = driver.main(["--pinned", str(pinned), "--log-dir", str(logs), "--", *command])

    assert code == 7
    assert not logs.exists()
    captured = capsys.readouterr()
    assert captured.out == "Refused.\n"
    assert "Launcher reason." in captured.err
    assert "Manifest:" in captured.err


@pytest.mark.parametrize("late", ["Modules:", "Manifest:"])
def test_request_blocks_require_readiness_lines_first(case, launcher, capsys, late):
    block, _ = request_block(case.run, "CP-0")
    fields = readiness(case.run, ("CP-0",)).splitlines()
    (early,) = [line for line in fields if not line.startswith(late)]
    (delayed,) = [line for line in fields if line.startswith(late)]
    stdout = f"{early}\n{block}\n{delayed}\n"

    code = launcher((3, stdout), (0, ""))

    assert code == 2, capsys.readouterr()
    assert not case.calls
    assert not case.answers
