"""Offline checks of the previous answer sent in a host retry bundle."""

import hashlib
import json
import sys

import pytest
from test_cpos_launch_host import asked_of, launch
from test_qa_host_codex_driver import FIXTURES, command_output, driver_cli, jsonl, output
from test_qa_host_codex_driver import case as driver_case

case = driver_case
PREVIOUS = (
    "## Attempt one\r\n\r\n" + "£ synthetic evidence\r\n" * 600,
    "## Attempt two\n\nSynthetic replacement answer.\n",
)
STOP_REPLY = {"answer": False, "exit": 1}


@pytest.fixture
def captured(case):
    executable = case.folder / "bin" / "codex"
    executable.rename(executable.with_name("reply.py"))
    executable.write_text(
        """#!/usr/bin/env python3
import json
import runpy
import sys
from pathlib import Path

bundle = Path(sys.argv[sys.argv.index("-C") + 1])
files = {p.relative_to(bundle).as_posix(): p.read_bytes().hex()
         for p in bundle.rglob("*") if p.is_file()}
with (Path(__file__).resolve().parents[1] / "bundles.jsonl").open("a") as log:
    log.write(json.dumps(files) + "\\n")
runpy.run_path(str(Path(__file__).with_name("reply.py")), run_name="__main__")
""",
        encoding="utf-8",
    )
    executable.chmod(0o755)
    return case


def prepare_retry(case, capsys, attempt):
    for prior in PREVIOUS[: attempt - 1]:
        step = launch(case.argv, capsys)
        assert step.code == 3, step.err
        asked_of(step, case.run).answer.write_bytes(prior.encode())
    step = launch(case.argv, capsys)
    assert step.code == 3, step.err
    ask = asked_of(step, case.run)
    assert (ask.module, ask.attempt) == ("CP-0", attempt)
    return ask


def assert_retry_bundle(bundle, ask):
    request = bytes.fromhex(bundle["REQUEST.md"]).decode()
    expected = PREVIOUS[ask.attempt - 2].encode()
    digest = hashlib.sha256(expected).hexdigest()
    assert f"Previous answer: {ask.attempt - 1}.response.md sha256 {digest} at" in request
    paths = [json.loads(line.strip()) for line in request.splitlines() if line.startswith('  "')]
    pages = [bytes.fromhex(bundle[path]) for path in paths if ".response" in path]
    assert len(pages) == (2 if ask.attempt == 2 else 1)
    assert all(len(page) <= 8192 for page in pages)
    assert b"".join(pages) == expected
    instructions = request.lower()
    assert "this is your previous answer" in instructions
    assert "correct every fault listed under feedback" in instructions
    assert "keep everything else exactly as it is" in instructions
    assert "return the complete corrected answer" in instructions
    assert "not a list of changes" in instructions
    assert [line for line in request.splitlines() if line.startswith("Feedback:")] == [
        line for line in ask.out.splitlines() if line.startswith("Feedback:")
    ]
    return digest


@pytest.mark.parametrize("attempt", [2, 3])
def test_retry_gets_the_immediately_previous_answer(captured, capsys, attempt):
    ask = prepare_retry(captured, capsys, attempt)
    result = captured.drive(replies=[STOP_REPLY])
    assert "Codex exit 1" in output(result)
    (bundle,) = jsonl(captured.folder / "bundles.jsonl")
    digest = assert_retry_bundle(bundle, ask)
    (record,) = captured.records
    assert record["previous_answer_sha256"] == digest


def test_first_attempt_bundle_is_unchanged(captured, capsys):
    ask = prepare_retry(captured, capsys, 1)
    result = captured.drive(replies=[STOP_REPLY])
    assert "Codex exit 1" in output(result)
    (bundle,) = jsonl(captured.folder / "bundles.jsonl")
    method = captured.run / "instructions/CP-0.md"
    expected = {"input-1/CP-0.md": method.read_bytes().hex()}
    lines = ["Answer needed: CP-0, attempt 1", "Method:", '  "input-1/CP-0.md"']
    for index, (name, digest, path) in enumerate(ask.sources, 2):
        local = f"input-{index}/{path.name}"
        expected[local] = path.read_bytes().hex()
        lines.extend((f"Source: {name} sha256 {digest} at", f'  "{local}"'))
    expected["REQUEST.md"] = ("\n".join(lines) + "\n").encode().hex()
    assert bundle == expected
    (record,) = captured.records
    assert "previous_answer_sha256" not in record


@pytest.mark.parametrize(
    ("defect", "reason"),
    [
        ("altered", "digest changed"),
        ("missing answer", "1.response.md"),
        ("missing review", "1.review.json"),
        ("no issues", "issues"),
        ("symlink", "symlink"),
        ("symlink review", "symlink"),
        ("other module", "1.response.md"),
        ("other fingerprint", "1.response.md"),
    ],
)
def test_unverified_previous_answer_stops_before_codex(captured, capsys, defect, reason):
    ask = prepare_retry(captured, capsys, 2)
    prior = ask.answer.with_name("1.response.md")
    review = ask.answer.with_name("1.review.json")
    if defect == "altered":
        prior.write_text("Altered synthetic answer.", encoding="utf-8")
    elif defect == "missing answer":
        prior.unlink()
    elif defect == "missing review":
        review.unlink()
    elif defect == "no issues":
        record = json.loads(review.read_bytes())
        review.write_text(json.dumps({**record, "issues": []}), encoding="utf-8")
    elif defect in {"symlink", "symlink review"}:
        path = review if defect == "symlink review" else prior
        target = path.rename(path.with_name("elsewhere"))
        path.symlink_to(target)
    else:
        folder = captured.run / "requests/CP-1" / prior.parent.name
        if defect == "other fingerprint":
            folder = prior.parent.with_name("0" * 64)
        folder.mkdir(parents=True)
        prior.rename(folder / prior.name)
        (folder / review.name).write_bytes(review.read_bytes())
    # Replay the real request block so the driver's own boundary is exercised even
    # where the launcher would reject a changed record before printing a request.
    launcher = captured.folder / "request.py"
    launcher.write_text(f"print({ask.out!r}, end='')\nraise SystemExit(3)\n", encoding="utf-8")
    pins = captured.folder / "pins.txt"
    pins.write_text("".join(f"{path}\n" for _, _, path in ask.sources), encoding="utf-8")
    result = driver_cli(
        "--pinned",
        str(pins),
        "--log-dir",
        str(captured.logs),
        "--",
        sys.executable,
        str(launcher),
        "--config",
        "host",
    )
    assert jsonl(captured.folder / "bundles.jsonl") == [], (
        f"driver started Codex with an unverified previous answer ({defect})"
    )
    assert result.returncode == 2, output(result)
    assert "previous answer" in output(result).lower()
    assert reason in output(result)
    assert not ask.answer.exists()


def test_truncated_read_retry_carries_the_same_previous_answer(captured, capsys):
    ask = prepare_retry(captured, capsys, 2)
    events = jsonl(FIXTURES / "bundle-read.jsonl")
    read = command_output(
        "item_2", f"cat input-{len(ask.sources) + 2}/1.response.p*.md", PREVIOUS[0]
    )
    events.insert(-1, read)
    result = captured.drive("--max-calls", "2", replies=[{"events": events}] * 2)
    assert "max calls (2) reached" in output(result)
    first, second = jsonl(captured.folder / "bundles.jsonl")
    digest = assert_retry_bundle(first, ask)
    assert first == second
    original, retry = captured.records
    assert "truncated read" in original["error"]
    assert retry["retry"] is True
    assert retry["truncated_unresolved"] is True
    assert original["previous_answer_sha256"] == retry["previous_answer_sha256"] == digest
