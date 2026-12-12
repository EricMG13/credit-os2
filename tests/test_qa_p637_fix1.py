"""D756 regressions for the offline Codex host driver."""

import hashlib
import json

import pytest
from library_fixtures import make_run
from test_cpos_launch_host import asked_of, launch
from test_qa_host_codex_driver import FIXTURES, command_output, jsonl, output
from test_qa_host_codex_driver import case as driver_case
from test_qa_s1a_fix1 import _answer_prerequisites, _seal_news_pack

from deploy_workflow import changes
from deploy_workflow.intel import news_pack
from tools import host_codex_driver as driver

case = driver_case


@pytest.mark.parametrize("module", ["CP-8", "CP-NEWS"])
def test_m1_launcher_derived_source_reaches_codex(case, capsys, module):
    selection = case.argv.index("--modules") + 1
    case.argv[selection : selection + 1] = ["CP-1"]
    if module == "CP-8":
        prior = make_run(
            case.folder / "workspace",
            "older",
            issuer_id="example",
            issuer_name="Example Synthetic Group",
            as_of="2024-12-31",
            case_kind="synthetic",
        )
        prior.rename(case.folder / "older")
        case.argv[case.argv.index("--prior") + 1] = "older"
        source = changes.PACK_NAME
    else:
        case.argv.insert(selection + 1, module)
        _seal_news_pack(case.folder)
        source = news_pack.NEWS_PACK_VIEW_NAME

    _answer_prerequisites(case.argv, case.run, capsys)
    step = launch(case.argv, capsys)
    assert step.code == 3, step.err
    ask = asked_of(step, case.run)
    assert ask.module == module
    assert source in {name for name, _, _ in ask.sources}

    # Only test the driver writing the printed answer. The real checker can reject it.
    reply = "## Request\n\nIncomplete answer.\n"
    prior_sources = [path for name, _, path in ask.sources if name.startswith("prior/")]
    result = case.drive(
        "--max-calls", "1", replies=[{"answer": reply}], pinned_answers=prior_sources
    )
    assert len(case.calls) == 1, output(result)
    assert ask.answer.read_text(encoding="utf-8") == reply
    assert driver.PACK_NAME == changes.PACK_NAME
    assert driver.NEWS_PACK_VIEW_NAME == news_pack.NEWS_PACK_VIEW_NAME


def _request_fixture(root, module, item, *, sources=None, handoffs=None):
    directory = root / "requests" / module / ("e" * 64)
    directory.mkdir(parents=True)
    retained = directory / "1.request.json"
    retained.write_text(
        json.dumps(
            {
                "module_id": module,
                "attempt": 1,
                "sources": sources or {},
                "handoffs": handoffs or {},
            }
        ),
        encoding="utf-8",
    )
    instructions = root / "instructions" / f"{module}.md"
    instructions.parent.mkdir(exist_ok=True)
    instructions.write_text("Read the evidence.\n", encoding="utf-8")
    answer = directory / "1.response.md"
    block = (
        f"Answer needed: {module}, attempt 1/3\n"
        f"Method: {instructions}\nRequest: {retained}\nAnswer: {answer}\n"
    )
    if item:
        block += f"{item.label}: {item.name} sha256 {item.digest} at {item.path}\n"
    return block, answer


def _assert_refused(root, monkeypatch, block, item, pinned):
    def unexpected_call(*args):
        pytest.fail("Codex was called with an inadmissible input")

    monkeypatch.setattr(driver, "call_codex", unexpected_call)
    logs = root / "logs"
    logs.mkdir()
    runner = driver.Driver(driver.CodexRoute("gpt-6.2-sol", "medium", "ultrafast", 5), logs, pinned)
    with pytest.raises(ValueError, match=item.path.name):
        runner.call(driver._request(block, root), retry=False)
    assert runner.calls == 0


@pytest.mark.parametrize("fault", ["record-digest", "path", "module", "missing"])
def test_m1_invalid_derived_source_cannot_use_pin_as_fallback(tmp_path, monkeypatch, fault):
    root = tmp_path.resolve()
    name = news_pack.NEWS_PACK_VIEW_NAME
    path = root / "inputs" / ("other.json" if fault == "path" else name)
    path.parent.mkdir()
    raw = b'{"items": []}'
    path.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    module = "CP-0" if fault == "module" else "CP-NEWS"
    sources = {} if fault == "missing" else {name: "0" * 64 if fault == "record-digest" else digest}
    item = driver.BundleInput("Source", path, name, digest)
    block, _ = _request_fixture(root, module, item, sources=sources)
    # The derived path may already exist and appear in the pin list after a restart.
    _assert_refused(root, monkeypatch, block, item, {path})


@pytest.mark.parametrize(
    "fault",
    ["workflow", "request-name", "request-digest", "other-folder", "rejected", "review-digest"],
)
def test_m2_handoff_requires_matching_request_path_and_acceptance(tmp_path, monkeypatch, fault):
    root = tmp_path.resolve()
    name = "CP-0"
    raw = b'{"sample": true}'
    digest = hashlib.sha256(raw).hexdigest()
    folder_name = "CP-3" if fault == "other-folder" else name
    folder = root / "requests" / folder_name / ("a" * 64)
    folder.mkdir(parents=True)
    path = root / "workflow.json" if fault == "workflow" else folder / "2.response.md"
    path.write_bytes(raw)
    review = {
        "response_sha256": "0" * 64 if fault == "review-digest" else digest,
        "issues": ["rejected"] if fault == "rejected" else [],
    }
    (folder / "2.review.json").write_text(json.dumps(review), encoding="utf-8")
    listed = "CP-3" if fault == "request-name" else name
    handoffs = {listed: "0" * 64 if fault == "request-digest" else digest}
    item = driver.BundleInput("Handoff", path, name, digest)
    block, _ = _request_fixture(root, "CP-1", item, handoffs=handoffs)
    _assert_refused(root, monkeypatch, block, item, set())


def _drive_reads(case, reads):
    events = jsonl(FIXTURES / "bundle-read.jsonl")
    before_usage = [
        command_output(f"read_{index}", command, content)
        for index, (command, content) in enumerate(reads)
    ]
    return case.drive(
        "--max-calls", "1", replies=[{"events": [*events[:-1], *before_usage, events[-1]]}]
    )


def test_m3_one_read_of_identical_line_leaves_other_occurrences_uncovered(case):
    line = "evidence " + "x" * 70 + "\n"
    result = _drive_reads(
        case, [("cat REQUEST.md", line * 1000), ('sed -n "100p" REQUEST.md', line)]
    )
    assert not case.answers, output(result)
    assert "truncated read" in case.records[0]["error"]


def test_m3_three_bounded_reads_cover_a_long_line_by_position(case):
    line = "".join(f"{index:05}abcde" for index in range(2000))
    result = _drive_reads(
        case,
        [
            ("cat REQUEST.md", line),
            ("head -c 6667 REQUEST.md", line[:6667]),
            ("tail -c +6668 REQUEST.md | head -c 6667", line[6667:13334] + "\n"),
            ("tail -c 6666 REQUEST.md", line[13334:]),
        ],
    )
    assert case.answers, case.records[0].get("error", output(result))


@pytest.mark.parametrize("model", [None, "reported-model"])
def test_l2_log_identifies_observed_route_source(case, model):
    events = jsonl(FIXTURES / "bundle-read.jsonl")
    if model:
        events[0]["model"] = model
    case.drive("--max-calls", "1", replies=[{"events": events}])
    (record,) = case.records
    assert "observed_route_source" in record
    assert record["observed_route_source"] == (
        "codex events" if model else "unknown: codex exec events carry no route"
    )
    assert record["observed_model"] == model
    assert record["observed_effort"] is None
    assert record["observed_tier"] is None


def test_l3_restart_preserves_events_and_stderr_from_the_failed_call(case):
    first = case.drive(replies=[{"answer": False, "exit": 7}])
    assert "Codex exit 7" in output(first)
    saved_events = case.logs / "CP-0-1.events.jsonl"
    saved_stderr = case.logs / "CP-0-1.stderr.log"
    original_events = saved_events.read_bytes()
    original_stderr = saved_stderr.read_bytes()

    second = case.drive("--max-calls", "1")
    assert len(case.calls) == 2, output(second)
    assert len(case.answers) == 1
    assert saved_events.read_bytes() == original_events
    assert saved_stderr.read_bytes() == original_stderr
    assert (case.logs / "CP-0-1.2.events.jsonl").is_file()
    assert (case.logs / "CP-0-1.2.stderr.log").is_file()


def test_l1_failed_answer_save_is_logged(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    block, answer = _request_fixture(root, "CP-0", None)
    answer.write_bytes(b"retained answer")
    monkeypatch.setattr(driver, "call_codex", lambda *args: b"new answer")
    logs = root / "logs"
    logs.mkdir()
    runner = driver.Driver(driver.CodexRoute("gpt-6.2-sol", "medium", "ultrafast", 5), logs, set())
    with pytest.raises(FileExistsError):
        runner.call(driver._request(block, root), retry=False)
    (record,) = jsonl(logs / "driver-log.jsonl")
    assert "error" in record
    assert "File exists" in record["error"]
    assert answer.read_bytes() == b"retained answer"
