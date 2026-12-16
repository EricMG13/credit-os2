"""Offline answer keys for the S4a driver (D1173, D-1, D-3 and D-6)."""

import json
import os
import subprocess
import time
from pathlib import Path

import pytest
from test_cpos_launch_host import canned, launch, printed, waiting_blocks
from test_qa_host_codex_driver import FIXTURES
from test_qa_host_codex_driver import case as driver_case
from test_qa_host_codex_driver import jsonl

from deploy_workflow.owners import cpos
from tools import host_codex_driver as driver

CLOSING = "Write the answer as UTF-8 Markdown at the Answer path, then run the same command."
CASE_MODULES = ("CP-0", "CP-1", "CP-1A", "CP-1B", "CP-1C")
case = driver_case


@pytest.fixture
def launcher(case, monkeypatch):
    """Prescribe launcher stdout. The driver still starts the existing fake Codex executable."""
    real_run = subprocess.run
    command = ["test-host-launcher", "--config", "host", "--prior", "none", "--out", str(case.run)]
    pinned = case.folder / "pinned.txt"
    pinned.write_text("", encoding="utf-8")

    def drive(*steps, replies=()):
        (case.folder / "replies.json").write_text(
            json.dumps(
                {
                    "events": str(FIXTURES / "bundle-read.jsonl"),
                    "replies": [{"answer": answer} for answer in replies],
                    "run": str(case.run),
                    "split_source": None,
                }
            ),
            encoding="utf-8",
        )
        remaining = iter(steps)

        def run(argv, **options):
            if argv == command:
                step = next(remaining, None)
                assert step is not None, "unexpected launcher invocation"
                code, stdout = step
                return subprocess.CompletedProcess(argv, code, stdout, "")
            return real_run(argv, **options)

        monkeypatch.setattr(driver.subprocess, "run", run)
        options = ["--pinned", str(pinned), "--log-dir", str(case.logs), "--call-timeout", "10"]
        return driver.main([*options, "--", *command])

    return drive


def request_block(run, module, fingerprint="a" * 64):
    method = run / "instructions" / f"{module}.md"
    method.parent.mkdir(parents=True, exist_ok=True)
    method.write_text("# Synthetic method\n", encoding="utf-8")
    folder = run / "requests" / module / fingerprint
    folder.mkdir(parents=True)
    request = folder / "1.request.json"
    request.write_text(json.dumps({"module_id": module, "attempt": 1}), encoding="utf-8")
    answer = folder / "1.response.md"
    return (
        f"Answer needed: {module}, attempt 1/3\n"
        f"Method: {method}\nRequest: {request}\nAnswer: {answer}\n{CLOSING}",
        answer,
    )


def readiness(run, modules):
    manifest = run / "workflow.json"
    manifest.write_text(
        json.dumps({"instructions": {module: {} for module in modules}}), encoding="utf-8"
    )
    return f"Modules: {', '.join(modules)}\nManifest: {manifest}\n"


@pytest.mark.parametrize(
    "fault",
    [
        "no-block",
        "five-blocks",
        "no-closing",
        "trailing-text-after-closing",
        "same-module",
        "same-path",
        "cp8",
        "no-method",
    ],
)
def test_refuses_entire_launch_before_starting_codex(case, launcher, fault, capsys):
    first, first_answer = request_block(case.run, "CP-0")
    second, second_answer = request_block(case.run, "CP-1")
    modules = CASE_MODULES if fault == "five-blocks" else ("CP-0", "CP-1")
    prefix = readiness(case.run, modules)
    blocks = [first, second]
    if fault == "no-block":
        blocks = []
    elif fault == "five-blocks":
        blocks.extend(request_block(case.run, module)[0] for module in CASE_MODULES[2:])
    elif fault == "no-closing":
        blocks = [first.removesuffix(CLOSING)]
    elif fault == "trailing-text-after-closing":
        blocks[1] = second.removesuffix(CLOSING) + CLOSING + " extra text"
    elif fault == "same-module":
        blocks[1], _ = request_block(case.run, "CP-0", "b" * 64)
    elif fault == "same-path":
        blocks[1] = second.replace(f"Answer: {second_answer}\n", f"Answer: {first_answer}\n")
    elif fault == "cp8":
        # Keep CP-8 out of the command and the Modules line to exercise the block check.
        blocks[1], _ = request_block(case.run, "CP-8")
    else:
        blocks[1] = "\n".join(
            line for line in second.splitlines() if not line.startswith("Method:")
        )

    code = launcher((3, prefix + "\n\n".join(blocks) + "\n"), replies=("Unexpected answer.\n",))

    assert code == 2, capsys.readouterr()
    assert not case.calls
    assert not case.answers


def test_driver_block_limit_matches_scheduler():
    assert driver.MAX_BLOCKS == cpos.MAX_MODULE_WIDTH == 4


@pytest.mark.parametrize("modules", [("CP-0",), ("CP-0", "CP-1")], ids=["single", "two"])
def test_answers_each_block_in_printed_order_and_logs_each_launch(case, launcher, modules, capsys):
    blocks, answers = zip(*(request_block(case.run, module) for module in modules), strict=True)
    prefix = readiness(case.run, modules)
    replies = tuple(f"# Answer for {module}\n\nSynthetic text.\n" for module in modules)
    terminal = prefix + "".join(f"Accepted: {module}\n" for module in reversed(modules))

    started = time.monotonic()
    code = launcher((3, prefix + "\n\n".join(blocks) + "\n"), (0, terminal), replies=replies)
    elapsed = time.monotonic() - started

    assert code == 0, capsys.readouterr()
    assert set(case.answers) == set(answers)
    previous_answers = set()
    response_files = {str(answer.relative_to(case.run)) for answer in answers}
    for answer, reply, call in zip(answers, replies, case.calls, strict=True):
        assert set(call["run_files"]) & response_files == previous_answers
        assert answer.read_bytes() == reply.encode("utf-8")
        previous_answers.add(str(answer.relative_to(case.run)))

    first, last = jsonl(case.logs / "driver-launches.jsonl")
    assert first["kind"] == last["kind"] == "launch"
    launches = [
        (row["batch"], row["exit"], row["blocks"], set(row["accepted"])) for row in (first, last)
    ]
    assert launches == [
        (1, 3, list(modules), set()),
        (2, 0, [], set(modules)),
    ]
    calls = case.records
    assert all(row.get("kind") != "launch" for row in calls)
    assert [(row["batch"], row["module"]) for row in calls] == [(1, module) for module in modules]
    assert 0 <= first["at_seconds"] <= last["at_seconds"] <= elapsed
    previous_end = first["at_seconds"]
    for call in calls:
        assert previous_end <= call["started_at_seconds"] <= call["ended_at_seconds"]
        previous_end = call["ended_at_seconds"]
    assert previous_end <= last["at_seconds"]
    assert not case.logs.is_relative_to(case.run)
    assert {path.name for path in case.logs.glob("*.events.jsonl")} == {
        f"{module}-1.events.jsonl" for module in modules
    }
    assert not list(case.run.rglob("driver-log.jsonl"))
    assert not list(case.run.rglob("*.events.jsonl"))


def test_answer_placement_links_complete_bytes_exclusively(tmp_path, monkeypatch):
    tmp_path = tmp_path.resolve()
    answer = tmp_path / "1.response.md"
    next_answer = tmp_path / "2.response.md"
    reply = "# Complete answer\n\n£ evidence\n".encode()
    original = b"Already retained\n"
    sources = []
    real_link = os.link

    def link(source, target, **options):
        source, target = Path(source), Path(target)
        assert target in (answer, next_answer)
        assert source.parent == target.parent
        assert source.name.startswith(".")
        assert not source.match("*.response.md")
        assert not source.match("*.request.json")
        assert source.read_bytes() == reply
        assert not target.exists()
        if len(sources) == 1:
            # Insert the competing answer after the temporary file is complete.
            target.write_bytes(original)
        sources.append(source)
        real_link(source, target, **options)

    monkeypatch.setattr(os, "link", link)
    driver._save_answer(answer, reply)
    assert list(tmp_path.iterdir()) == [answer]
    assert answer.read_bytes() == reply
    answer.unlink()

    with pytest.raises(FileExistsError):
        driver._save_answer(answer, reply)

    first, second = sources
    assert first == second
    assert list(tmp_path.iterdir()) == [answer]
    assert answer.read_bytes() == original

    driver._save_answer(next_answer, reply)
    assert set(tmp_path.iterdir()) == {answer, next_answer}
    assert next_answer.read_bytes() == reply
    assert sources[-1] != first


def test_leftover_temporary_answer_is_ignored_on_relaunch(case, capsys, monkeypatch):
    argv = [*case.argv, "--parallel-modules", "2"]
    (cp0,) = waiting_blocks(launch(argv, capsys), case.run, ("CP-0",))
    cp0.answer.write_text(canned(cp0), encoding="utf-8")
    before = launch(argv, capsys)
    cp1, _ = waiting_blocks(before, case.run, ("CP-1", "CP-1A"))

    real_link = os.link
    sources = []

    def record_link(source, target, **options):
        sources.append(Path(source))
        real_link(source, target, **options)

    content = canned(cp1).encode("utf-8")
    with monkeypatch.context() as patch:
        patch.setattr(os, "link", record_link)
        driver._save_answer(cp1.answer, content)
    (temporary,) = sources
    # Recreate the state immediately before the link using the driver's actual temporary name.
    cp1.answer.rename(temporary)

    after = launch(argv, capsys)

    waiting_blocks(after, case.run, ("CP-1", "CP-1A"))
    assert after.code == before.code == 3
    assert set(printed(after.out, "Accepted:")) == set(printed(before.out, "Accepted:")) == {"CP-0"}
    assert after.out[after.out.index("Answer needed:") :] == before.out[
        before.out.index("Answer needed:") :
    ]
    assert temporary.read_bytes() == content
    replacement = b"# Replacement answer\n"
    driver._save_answer(cp1.answer, replacement)
    assert cp1.answer.read_bytes() == replacement
    assert not temporary.exists()
