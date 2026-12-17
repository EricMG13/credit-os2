"""Offline answer keys for the S4a driver (D1173, D-1, D-3 and D-6)."""

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

import pytest
from test_cpos_launch_host import canned, launch, printed, waiting_blocks
from test_qa_host_codex_driver import FIXTURES, jsonl
from test_qa_host_codex_driver import case as driver_case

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

    # Keep the fixture's event and exit controls, but select replies by the bundle's module.
    codex = case.folder / "bin" / "codex"
    script = codex.read_text(encoding="utf-8")
    indexed_reply = (
        'index = len(calls.read_text(encoding="utf-8").splitlines()) if calls.exists() else 0\n'
        'replies = options["replies"]\n'
        "reply = replies[index] if index < len(replies) else {}\n"
    )
    assert indexed_reply in script
    codex.write_text(
        script.replace(
            indexed_reply,
            'header = (bundle / "REQUEST.md").read_text(encoding="utf-8").splitlines()[0]\n'
            'module = header.removeprefix("Answer needed: ").split(",", 1)[0]\n'
            'reply = options["replies"].get(module, {"answer": "Unexpected answer.\\n"})\n',
            1,
        ),
        encoding="utf-8",
    )

    def drive(*steps, replies=None):
        (case.folder / "replies.json").write_text(
            json.dumps(
                {
                    "events": str(FIXTURES / "bundle-read.jsonl"),
                    "replies": {} if replies is None else replies,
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


def request_block(run, module, fingerprint="a" * 64, *, attempt=1):
    method = run / "instructions" / f"{module}.md"
    method.parent.mkdir(parents=True, exist_ok=True)
    method.write_text("# Synthetic method\n", encoding="utf-8")
    folder = run / "requests" / module / fingerprint
    folder.mkdir(parents=True)
    request = folder / f"{attempt}.request.json"
    request.write_text(json.dumps({"module_id": module, "attempt": attempt}), encoding="utf-8")
    answer = folder / f"{attempt}.response.md"
    return (
        (
            f"Answer needed: {module}, attempt {attempt}/3\n"
            f"Method: {method}\nRequest: {request}\nAnswer: {answer}\n{CLOSING}"
        ),
        answer,
    )


def readiness(run, modules):
    manifest = run / "workflow.json"
    manifest.write_text(
        json.dumps({"instructions": {module: {} for module in modules}}), encoding="utf-8"
    )
    return f"Modules: {', '.join(modules)}\nManifest: {manifest}\n"


def waiting_step(prefix, *blocks):
    return 3, prefix + "\n\n".join(blocks) + "\n"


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

    code = launcher(waiting_step(prefix, *blocks))

    assert code == 2, capsys.readouterr()
    assert not case.calls
    assert not case.answers


@pytest.mark.parametrize("fault", ["wrong-module", "wrong-attempt", "missing-feedback"])
def test_refuses_invalid_later_request_before_starting_codex(case, launcher, fault, capsys):
    first, _ = request_block(case.run, "CP-0")
    attempt = 2 if fault == "missing-feedback" else 1
    second, answer = request_block(case.run, "CP-1", attempt=attempt)
    prior_answers = set()
    if fault == "missing-feedback":
        prior = answer.with_name("1.response.md")
        content = b"# Rejected answer\n"
        prior.write_bytes(content)
        prior_answers.add(prior)
        review = {"response_sha256": hashlib.sha256(content).hexdigest(), "issues": ["revise"]}
        prior.with_name("1.review.json").write_text(json.dumps(review), encoding="utf-8")
    else:
        answer.with_name("1.request.json").write_text(
            json.dumps(
                {
                    "module_id": "CP-0" if fault == "wrong-module" else "CP-1",
                    "attempt": 2 if fault == "wrong-attempt" else 1,
                }
            ),
            encoding="utf-8",
        )
    prefix = readiness(case.run, ("CP-0", "CP-1"))

    code = launcher(waiting_step(prefix, first, second))

    assert code == 2, capsys.readouterr()
    assert not case.calls
    assert set(case.answers) == prior_answers


def test_driver_block_limit_matches_scheduler():
    assert driver.MAX_BLOCKS == cpos.MAX_MODULE_WIDTH == 4


@pytest.mark.parametrize(
    "first_batch",
    [("CP-0",), ("CP-1A", "CP-0"), ("CP-1B", "CP-0", "CP-1A", "CP-1")],
    ids=["single", "two", "four"],
)
def test_answers_each_block_and_logs_each_launch(case, launcher, first_batch, capsys):
    second_batch = ("CP-1C",)
    modules = first_batch + second_batch
    blocks, answers = zip(*(request_block(case.run, module) for module in modules), strict=True)
    prefix = readiness(case.run, modules)
    expected = {module: f"# Answer for {module}\n\nSynthetic text.\n" for module in modules}
    replies = {module: {"answer": reply} for module, reply in expected.items()}
    accepted_first = prefix + "".join(f"Accepted: {module}\n" for module in reversed(first_batch))
    terminal = prefix + "".join(f"Accepted: {module}\n" for module in reversed(modules))

    started = time.monotonic()
    code = launcher(
        waiting_step(prefix, *blocks[:-1]),
        waiting_step(accepted_first, blocks[-1]),
        (0, terminal),
        replies=replies,
    )
    elapsed = time.monotonic() - started

    assert code == 0, capsys.readouterr()
    assert set(case.answers) == set(answers)
    for module, answer in zip(modules, answers, strict=True):
        assert answer.read_bytes() == expected[module].encode("utf-8")

    launch_rows = jsonl(case.logs / "driver-launches.jsonl")
    assert all(row["kind"] == "launch" for row in launch_rows)
    launches = [
        (row["batch"], row["exit"], row["blocks"], set(row["accepted"])) for row in launch_rows
    ]
    assert launches == [
        (1, 3, list(first_batch), set()),
        (2, 3, list(second_batch), set(first_batch)),
        (3, 0, [], set(modules)),
    ]
    calls = case.records
    assert len(case.calls) == len(calls) == len(modules)
    assert all(row.get("kind") != "launch" for row in calls)
    assert {(row["batch"], row["module"]) for row in calls} == {
        (batch, module)
        for batch, waiting in enumerate((first_batch, second_batch), 1)
        for module in waiting
    }
    launch_times = [row["at_seconds"] for row in launch_rows]
    assert 0 <= launch_times[0] <= launch_times[1] <= launch_times[2] <= elapsed
    for call in calls:
        batch = call["batch"]
        start, end = launch_times[batch - 1 : batch + 1]
        assert start <= call["started_at_seconds"] <= call["ended_at_seconds"] <= end
    assert not case.logs.is_relative_to(case.run)
    assert {path.name for path in case.logs.glob("*.events.jsonl")} == {
        f"{module}-1.events.jsonl" for module in modules
    }
    assert not list(case.run.rglob("driver-log.jsonl"))
    assert not list(case.run.rglob("*.events.jsonl"))


def test_s4a_calls_run_one_at_a_time(case, launcher, capsys):
    modules = ("CP-0", "CP-1")
    blocks = [request_block(case.run, module)[0] for module in modules]
    prefix = readiness(case.run, modules)
    replies = {module: {"answer": "# Answer\n"} for module in modules}

    code = launcher(waiting_step(prefix, *blocks), (0, prefix), replies=replies)

    assert code == 0, capsys.readouterr()
    # S4a only: S4b-T0 supersedes this test in place (D-2).
    first, second = sorted(case.records, key=lambda row: row["started_at_seconds"])
    assert first["ended_at_seconds"] <= second["started_at_seconds"]


def test_codex_failure_leaves_only_the_successful_answer(case, launcher, capsys):
    first, first_answer = request_block(case.run, "CP-0")
    second, second_answer = request_block(case.run, "CP-1")
    prefix = readiness(case.run, ("CP-0", "CP-1"))
    replies = {
        "CP-0": {"answer": "# Complete answer\n"},
        "CP-1": {"answer": "# Reply from a failed call\n", "exit": 7},
    }

    code = launcher(waiting_step(prefix, first, second), replies=replies)

    assert code == 2, capsys.readouterr()
    assert {row["module"]: row["exit"] for row in case.records} == {"CP-0": 0, "CP-1": 7}
    assert len(case.calls) == 2
    assert case.answers == [first_answer]
    assert first_answer.read_bytes() == b"# Complete answer\n"
    assert set(first_answer.parent.iterdir()) == {
        first_answer,
        first_answer.with_name("1.request.json"),
    }
    assert set(second_answer.parent.iterdir()) == {second_answer.with_name("1.request.json")}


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
    after_blocks = after.out[after.out.index("Answer needed:") :]
    before_blocks = before.out[before.out.index("Answer needed:") :]
    assert after_blocks == before_blocks
    assert temporary.read_bytes() == content
    replacement = b"# Replacement answer\n"
    driver._save_answer(cp1.answer, replacement)
    assert cp1.answer.read_bytes() == replacement
    assert not temporary.exists()
