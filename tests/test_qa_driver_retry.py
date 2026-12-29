"""Offline checks of the previous answer sent in a host retry bundle."""

import hashlib
import json
import sys
from pathlib import Path

import pytest
from test_cpos_launch_host import asked_of, canned, launch, printed
from test_qa_host_codex_driver import FIXTURES, command_output, driver_cli, jsonl, output
from test_qa_host_codex_driver import case as driver_case

case = driver_case
PREVIOUS = (
    "## Attempt one\r\n\r\n" + "£ synthetic evidence\r\n" * 600,
    "## Attempt two\n\nSynthetic replacement answer.\n",
)
STOP_REPLY = {"answer": False, "exit": 1}
CORRECTED = "# Corrected synthetic answer\r\n\r\n" + "£ synthetic evidence\r\n" * 6000


@pytest.fixture
def captured(case):
    executable = case.folder / "bin" / "codex"
    executable.rename(executable.with_name("reply.py"))
    executable.write_text(
        """#!/usr/bin/env python3
import json
import os
import runpy
import sys
from pathlib import Path

bundle = Path(sys.argv[sys.argv.index("-C") + 1])
files = {p.relative_to(bundle).as_posix(): p.read_bytes().hex()
         for p in bundle.rglob("*") if p.is_file()}
folder = Path(__file__).resolve().parents[1]
captures = folder / "bundles.jsonl"
index = len(captures.read_text().splitlines()) if captures.exists() else 0
with captures.open("a") as log:
    log.write(json.dumps(files) + "\\n")
replies = json.loads((folder / "replies.json").read_text())["replies"]
reply = replies[index] if index < len(replies) else {}
answer = bundle / ".tmp" / "answer.md"
artifact = reply.get("artifact")
if artifact == "symlink":
    answer.symlink_to(folder / "outside.md")
elif artifact == "symlink directory":
    answer.parent.rmdir()
    answer.parent.symlink_to(folder / "outside", target_is_directory=True)
elif artifact == "hard link":
    os.link(folder / "outside.md", answer)
elif artifact == "FIFO":
    os.mkfifo(answer)
elif artifact == "invalid UTF-8":
    answer.write_bytes(bytes([255]))
elif artifact is not None:
    answer.write_bytes(artifact.encode())
try:
    runpy.run_path(str(Path(__file__).with_name("reply.py")), run_name="__main__")
finally:
    if reply.get("link"):
        message = Path(sys.argv[sys.argv.index("-o") + 1])
        message.write_text(f"[Complete corrected CP-0 answer]({answer})")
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
    filenames = (
        ["1.response.p01.md", "1.response.p02.md"] if ask.attempt == 2 else ["2.response.md"]
    )
    paths = expected_paths(bundle, ask, filenames)
    assert set(bundle) == {"REQUEST.md", "PAGE_INDEX.json", *paths}
    assert listed_paths(request) == paths
    pages = [bytes.fromhex(bundle[path]) for path in paths if ".response" in path]
    assert len(pages) == (2 if ask.attempt == 2 else 1)
    assert all(len(page) <= 8192 for page in pages)
    assert b"".join(pages) == expected
    instructions = request.lower()
    assert "this is your previous answer" in instructions
    assert "read every page of it, one page at a time" in instructions
    assert "correct every fault listed under feedback" in instructions
    assert "keep everything else exactly as it is" in instructions
    assert "return the complete corrected answer" in instructions
    assert "not a list of changes" in instructions
    assert "editing a copy with a script" in instructions
    assert "write it to `.tmp/answer.md` in this bundle and reply `done.`" in instructions
    assert [line for line in request.splitlines() if line.startswith("Feedback:")] == [
        line for line in ask.out.splitlines() if line.startswith("Feedback:")
    ]
    return digest


def listed_paths(request):
    decoder = json.JSONDecoder()
    lines = (line for line in request.splitlines() if line.startswith('  "'))
    return [decoder.raw_decode(line.strip())[0] for line in lines]


def indexed_method(bundle, method):
    raw = bytes.fromhex(bundle["PAGE_INDEX.json"])
    assert len(raw) <= 8192
    index = json.loads(raw)
    assert (index["version"], index["page_bytes"], index["output_bytes"]) == (1, 8192, 9728)
    entries = {entry["logical_path"]: entry for entry in index["files"]}
    assert list(entries) == sorted(entries)
    assert set(entries) == {"input-1/CP-0.md"} | {
        path.replace(".p01.md", ".md") for path in bundle if path.endswith(".response.p01.md")
    }
    for logical, entry in entries.items():
        assert logical not in bundle
        assert entry["page_count"] == len(entry["pages"]) >= 2
        chunks = []
        offset = 0
        for number, page in enumerate(entry["pages"], 1):
            if logical == "input-1/CP-0.md":
                assert page["path"] == f"input-1/CP-0.p{number:02d}.md"
            chunk = bytes.fromhex(bundle[page["path"]])
            assert 0 < len(chunk) <= 8192
            assert page["page"] == number
            assert (page["byte_start"], page["byte_end"]) == (offset, offset + len(chunk))
            assert page["bytes"] == len(chunk)
            chunks.append(chunk)
            offset += len(chunk)
        data = b"".join(chunks)
        assert entry["total_bytes"] == len(data)
        assert entry["sha256"] == hashlib.sha256(data).hexdigest()
        if logical == "input-1/CP-0.md":
            assert data == method.read_bytes()
    return entries["input-1/CP-0.md"]["pages"]


def expected_paths(bundle, ask, previous_names):
    (method,) = printed(ask.out, "Method:")
    inputs = [Path(method), *(path for _, _, path in [*ask.sources, *ask.handoffs])]
    paths = [page["path"] for page in indexed_method(bundle, inputs[0])]
    paths.extend(f"input-{index}/{path.name}" for index, path in enumerate(inputs[1:], 2))
    return paths + [f"input-{len(inputs) + 1}/{name}" for name in previous_names]


@pytest.mark.parametrize("attempt", [2, 3])
def test_retry_gets_the_immediately_previous_answer(captured, capsys, attempt):
    ask = prepare_retry(captured, capsys, attempt)
    result = captured.drive(replies=[STOP_REPLY])
    assert "Codex exit 1" in output(result)
    (bundle,) = jsonl(captured.folder / "bundles.jsonl")
    digest = assert_retry_bundle(bundle, ask)
    (record,) = captured.records
    assert record["previous_answer_sha256"] == digest


def test_retry_uses_feedback_from_a_tightened_check_on_resume(captured, capsys):
    first = prepare_retry(captured, capsys, 1)
    previous = canned(first).encode()
    first.answer.write_bytes(previous)
    accepted = launch(captured.argv, capsys)
    assert accepted.code == 3, accepted.err
    downstream = asked_of(accepted, captured.run)
    assert downstream.module == "CP-1"
    downstream.answer.write_text(canned(downstream), encoding="utf-8")
    review = first.answer.with_name("1.review.json")
    original = review.read_bytes()
    assert json.loads(original)["issues"] == []

    feedback = "Add the Synthetic issuer summary heading."
    launcher = captured.folder / "tightened_launcher.py"
    launcher.write_text(
        "from deploy_workflow.owners import cpos_launch\n"
        "from unittest.mock import patch\n\n"
        "original_checker = cpos_launch.checker\n\n"
        "def tightened(layout):\n"
        "    original = original_checker(layout)\n"
        "    def check(task, raw):\n"
        "        issues = original(task, raw)\n"
        "        if task.module_id == 'CP-0' and b'## Synthetic issuer summary' not in raw:\n"
        f"            return (*issues, {feedback!r})\n"
        "        return issues\n"
        "    return check\n\n"
        "with patch.object(cpos_launch, 'checker', tightened):\n"
        "    raise SystemExit(cpos_launch.main())\n",
        encoding="utf-8",
    )
    pins = captured.folder / "pins.txt"
    pins.write_text("".join(f"{path}\n" for _, _, path in first.sources), encoding="utf-8")
    (captured.folder / "replies.json").write_text(
        json.dumps(
            {
                "events": str(FIXTURES / "bundle-read.jsonl"),
                "replies": [STOP_REPLY],
                "run": str(captured.run),
                "split_source": None,
            }
        ),
        encoding="utf-8",
    )
    result = driver_cli(
        "--pinned",
        str(pins),
        "--log-dir",
        str(captured.logs),
        "--",
        sys.executable,
        str(launcher),
        *captured.argv,
    )

    assert review.read_bytes() == original
    (recheck,) = review.parent.glob("1.review-*.json")
    assert json.loads(recheck.read_bytes())["issues"] == [feedback]
    assert "Codex exit 1" in output(result), output(result)
    (bundle,) = jsonl(captured.folder / "bundles.jsonl")
    request = bytes.fromhex(bundle["REQUEST.md"]).decode()
    paths = expected_paths(bundle, first, ["1.response.md"])
    assert set(bundle) == {"REQUEST.md", "PAGE_INDEX.json", *paths}
    assert listed_paths(request) == paths
    assert request.startswith("Answer needed: CP-0, attempt 2\n")
    assert f"Feedback: {feedback}\n" in request
    (prior_path,) = (path for path in bundle if path.endswith("/1.response.md"))
    assert bytes.fromhex(bundle[prior_path]) == previous


def test_first_attempt_bundle_is_unchanged(captured, capsys):
    ask = prepare_retry(captured, capsys, 1)
    result = captured.drive(replies=[STOP_REPLY])
    assert "Codex exit 1" in output(result)
    (bundle,) = jsonl(captured.folder / "bundles.jsonl")
    method = captured.run / "instructions/CP-0.md"
    pages = indexed_method(bundle, method)
    expected = {"PAGE_INDEX.json": bundle["PAGE_INDEX.json"]}
    lines = ["Answer needed: CP-0, attempt 1", "Method:"]
    lines.append(f"  {len(pages)} pages, {method.stat().st_size} bytes total")
    for number, page in enumerate(pages, 1):
        path = f"input-1/CP-0.p{number:02d}.md"
        expected[path] = bundle[path]
        note = " (continuation of preceding source line)" if page["continuation"] else ""
        lines.append(f'  "{path}"{note}')
    for index, (name, digest, path) in enumerate(ask.sources, 2):
        local = f"input-{index}/{path.name}"
        expected[local] = path.read_bytes().hex()
        lines.extend((f"Source: {name} sha256 {digest} at", f'  "{local}"'))
    lines.extend(("", "See PAGE_INDEX.json. Read each indexed page individually in order."))
    expected["REQUEST.md"] = ("\n".join(lines) + "\n").encode().hex()
    assert bundle == expected
    (record,) = captured.records
    assert "previous_answer_sha256" not in record


def test_retry_saves_the_complete_file_when_codex_replies_with_a_link(captured, capsys):
    ask = prepare_retry(captured, capsys, 2)
    result = captured.drive("--max-calls", "1", replies=[{"artifact": CORRECTED, "link": True}])
    assert "max calls (1) reached" in output(result)
    assert ask.answer.read_bytes() == CORRECTED.encode()
    (call,) = captured.calls
    assert call["stdin"] == (
        "Open REQUEST.md in this bundle. Follow its method and use only the named evidence and "
        "handoffs. Read source pages individually and keep each command output under 9.5 KiB. "
        "Write the complete corrected UTF-8 Markdown answer to `.tmp/answer.md` and reply `Done.`."
    )
    (record,) = captured.records
    assert record["answer_source"] == "file"


@pytest.mark.parametrize("attempt", [1, 2])
def test_message_is_used_without_a_retry_file(captured, capsys, attempt):
    ask = prepare_retry(captured, capsys, attempt)
    message = "# Synthetic answer from the final message\n"
    reply = {"answer": message}
    if attempt == 1:
        reply["artifact"] = CORRECTED
    result = captured.drive("--max-calls", "1", replies=[reply])
    assert "max calls (1) reached" in output(result)
    assert ask.answer.read_bytes() == message.encode()
    (record,) = captured.records
    assert record["answer_source"] == "message"
    if attempt == 1:
        (call,) = captured.calls
        assert call["stdin"] == (
            "Open REQUEST.md in this bundle. Follow its method and use only the named evidence and "
            "handoffs. Read source pages individually and keep each command output under 9.5 KiB. "
            "Return only the requested UTF-8 Markdown answer as your final message."
        )


@pytest.mark.parametrize(
    ("artifact", "reason"),
    [
        ("symlink", "cannot use symlinks"),
        ("symlink directory", "cannot use symlinks"),
        ("hard link", "hard links"),
        ("FIFO", "not a regular file"),
        ("invalid UTF-8", "invalid UTF-8"),
        (" \r\n\t", "empty answer from Codex"),
    ],
)
def test_retry_refuses_an_invalid_file_even_with_a_message(captured, capsys, artifact, reason):
    ask = prepare_retry(captured, capsys, 2)
    (captured.folder / "outside.md").write_text("Synthetic outside file.", encoding="utf-8")
    outside = captured.folder / "outside"
    outside.mkdir()
    (outside / "answer.md").write_text("Synthetic outside answer.", encoding="utf-8")
    result = captured.drive("--max-calls", "1", replies=[{"artifact": artifact, "answer": "Done."}])
    assert result.returncode == 2, output(result)
    assert reason in output(result)
    assert not ask.answer.exists()
    (record,) = captured.records
    assert reason in record["error"]
    assert not Path(record["bundle_root"]).exists()


@pytest.mark.parametrize(
    ("defect", "reason"),
    [
        ("missing answer", "Previous answer is missing:"),
        ("missing review", "Previous answer review is missing:"),
        ("missing feedback", "launcher Feedback:"),
        ("blank feedback", "launcher Feedback:"),
        ("symlink answer", "Previous answer path must be resolved"),
        ("symlink review", "Previous answer review path must be resolved"),
        ("hard-linked answer", "Previous answer cannot use hard links"),
        ("hard-linked review", "Previous answer review cannot use hard links"),
        ("other module", "Previous answer digest changed:"),
        ("symlink request folder", "invalid launcher Answer: path"),
    ],
)
def test_unverified_previous_answer_stops_before_codex(captured, capsys, defect, reason):
    ask = prepare_retry(captured, capsys, 2)
    prior = ask.answer.with_name("1.response.md")
    review = ask.answer.with_name("1.review.json")
    request_block = ask.out
    if defect == "missing answer":
        prior.unlink()
    elif defect == "missing review":
        review.unlink()
    elif defect in {"missing feedback", "blank feedback"}:
        request_block = "\n".join(
            line for line in ask.out.splitlines() if not line.startswith("Feedback:")
        )
        if defect == "blank feedback":
            request_block += "\nFeedback:  \t\n"
    elif defect in {"symlink answer", "symlink review"}:
        path = review if defect == "symlink review" else prior
        target = path.rename(path.with_name("elsewhere"))
        path.symlink_to(target)
    elif defect in {"hard-linked answer", "hard-linked review"}:
        path = review if defect == "hard-linked review" else prior
        path.with_name("second-link").hardlink_to(path)
    elif defect == "other module":
        folder = captured.run / "requests" / "CP-1" / prior.parent.name
        folder.mkdir(parents=True)
        other = folder / prior.name
        other.write_text("# CP-1\n\nSynthetic answer for another module.\n", encoding="utf-8")
        prior.write_bytes(other.read_bytes())
    else:
        folder = captured.folder / "other-run" / prior.parent.relative_to(captured.run)
        folder.parent.mkdir(parents=True)
        prior.parent.rename(folder)
        prior.parent.symlink_to(folder, target_is_directory=True)
    # Replay the real request block so the driver's own boundary is exercised even
    # where the launcher would reject a changed record before printing a request.
    launcher = captured.folder / "request.py"
    launcher.write_text(
        f"print({request_block!r}, end='')\nraise SystemExit(3)\n", encoding="utf-8"
    )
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
    assert reason in output(result)
    assert not ask.answer.exists()


def test_truncated_read_retry_carries_the_same_previous_answer(captured, capsys):
    ask = prepare_retry(captured, capsys, 2)
    events = jsonl(FIXTURES / "bundle-read.jsonl")
    read = command_output(
        "item_2", f"cat input-{len(ask.sources) + 2}/1.response.p*.md", PREVIOUS[0]
    )
    events.insert(-1, read)
    replies = [
        {"events": events, "artifact": response, "answer": "Done."}
        for response in ("Unrecovered first reply.\n", CORRECTED)
    ]
    result = captured.drive("--max-calls", "2", replies=replies)
    assert "max calls (2) reached" in output(result)
    assert ask.answer.read_bytes() == CORRECTED.encode()
    first, second = jsonl(captured.folder / "bundles.jsonl")
    digest = assert_retry_bundle(first, ask)
    assert first == second
    original, retry = captured.records
    assert "truncated read" in original["error"]
    assert retry["retry"] is True
    assert retry["truncated_unresolved"] is True
    assert original["previous_answer_sha256"] == retry["previous_answer_sha256"] == digest
    assert original["answer_source"] == retry["answer_source"] == "file"
